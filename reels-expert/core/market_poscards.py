"""market_poscards (poscards-1122, Task 7): the market map from CHECKED card fields only + the drill-down to the Reels.

A watched creator enters a cell (desire -> persona x face · build) only when her v2+ card (core/market_bot.card_save) has
checks.counted true AND each field the cell is made of (persona, face, build) counts on its own: fix1201 (Vincent Dec 1 2026),
the cards agree with his gold labels on 80%+ of 8+ gold creators for that field (positioning_gold.field_scores_pure); the row
is her desire only when the desire field counts, else "no_desire". Callers that pass no fields keep the old whole-card stamp
(saved while the gold gate was open); the live build always passes them. Every other card is
listed in not_counted with the reason; it is never guessed into a cell. The map reads codebook KEYS only, never free text
(a "black dress" or "Asian fusion cafe" in a note can never make a cell). v1 cards are all "not re-read yet".
Our models sit on the map by their saved codebook picks (state/model_looks.json "codes", market_supply.look_save), never by words.
Loop back (read only): our per-cluster results (market_map.cluster_states + pull_states) show as "Ours?" in the drill-down.

Built every 15 minutes by core/market_cache.build (root) into state/market_poscards.json; the dashboard only reads that file:
  GET /api/market/v1/poscards                              the map (desires, cells, not_counted, pending, shares, gate, ours)
  GET /api/market/v1/poscard?handle=                       one creator's card (cites with stored frame urls)
  GET /api/market/v1/drill?desire=&persona=&look=[&lane=]  the clusters of the creators in one cell (+ "Ours?"); lane=reel|carousel
  GET /api/market/v1/drill?cluster=                        that cluster's Reels, by views, stored frames only, outliers marked
  GET /api/market/v1/codebook                              the codebook values + rules + the cluster bank
api_get(path, query) serves all five (read only)."""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.append(str(CORE))

import positioning_codebook as PC  # noqa: E402

STATE = ROOT / "state"
OUT = STATE / "market_poscards.json"
OUTLIER = 3.0          # market_trends.OUTLIER (a Reel at 3x+ her usual views)
REELS_CAP = 200        # Reels kept per cluster in the drill file (sorted by views)
NO_DESIRE = "no_desire"
ROUTES = ("/api/market/v1/poscards", "/api/market/v1/poscard", "/api/market/v1/drill", "/api/market/v1/codebook")


def _h(x) -> str:
    return str(x or "").strip().lstrip("@").lower()


def _val(card: dict, *path) -> str:
    cur = card
    for k in path:
        cur = (cur or {}).get(k) if isinstance(cur, dict) else None
    return str(cur or "")


def _label(book: dict, dim: str, key: str) -> str:
    return str((((book.get("dims") or {}).get(dim) or {}).get("values") or {}).get(key, {}).get("label") or key)


def _state(book: dict, dim: str, key: str) -> str:
    return str((((book.get("dims") or {}).get(dim) or {}).get("values") or {}).get(key, {}).get("state") or "fixed")


def look_of(card: dict) -> str | None:
    """'<face> · <build>' (codebook keys) or None when either is cant_tell / missing."""
    f, b = _val(card, "face_body", "face", "value"), _val(card, "face_body", "build", "value")
    if not f or not b or PC.ALWAYS["face"] in (f, b):
        return None
    return f"{f} · {b}"


def _look_label(book: dict, look: str) -> str:
    f, _, b = look.partition(" · ")
    return f"{_label(book, 'face', f)} · {_label(book, 'build', b)}"


def why_not(card: dict, book: dict, fields: dict | None = None) -> list[str]:
    """[] when the card enters a cell; else the plain reasons. fields = positioning_gold.field_scores_pure (fix1201: each field
    the cell is made of counts on its own measured agreement); None = the old whole-card stamp (gate_open)."""
    if int((card or {}).get("v") or 1) < 2:   # fix1201: a v3 card is a re-read too (it carries the same persona + face_body)
        return ["not re-read yet"]
    ch = card.get("checks") or {}
    why = [] if ch.get("counted") is True else list(ch.get("why_not") or ["not counted"])
    if not why:
        p = _val(card, "persona", "value")
        if p not in PC.values(book, "persona") or p == PC.ALWAYS["persona"]:
            why.append(f"persona {p or 'missing'} not in the codebook (rolled back?): re-read due")
        for dim in ("face", "build"):
            v = _val(card, "face_body", dim, "value")
            if v == PC.ALWAYS[dim] or not v:
                why.append(f"{dim} can't tell")
            elif v not in PC.values(book, dim):
                why.append(f"{dim} {v} not in the codebook (rolled back?): re-read due")
    if fields is None:
        if card.get("gate_open") is not True:
            why.append(f"gold check under {PC.rule(book, 'gold_min_agree_pct')}%")
    else:
        why += [w for w in (field_why(f, fields.get(f)) for f in MAP_FIELDS) if w]
    return why


MAP_FIELDS = ("persona", "face", "build")      # fix1201: the card fields a cell is made of (the desire field picks the row)
FIELD_WORD = {"persona": "persona", "face": "face", "build": "body build", "desire": "desire"}


def field_why(field: str, s: dict | None) -> str | None:
    """None when the field counts; else the plain reason. Every reason says "gold" (line_live counts those)."""
    s = s or {}
    if s.get("counts") is True:
        return None
    w = FIELD_WORD.get(field, field)
    if s.get("error"):
        return f"{w}: {s['error']} (the gold check fails closed)"
    need, n = int(s.get("min_items") or 8), int(s.get("n") or 0)
    if not n:
        return f"{w}: no gold labels in his research yet (needs {need} to count)"
    if n < need:
        return f"{w}: only {n} gold labels in his research (needs {need} to count)"
    return f"{w}: {s.get('agree')} of {n} agree with his research ({s.get('pct')}%), gold bar {s.get('bar')}%"


def desire_of(card: dict, fields: dict | None = None) -> str:
    """The row a card sits in: her desire group, or no_desire when the desire field does not count (fix1201)."""
    if fields is not None and ((fields.get("desire") or {}).get("counts") is not True):
        return NO_DESIRE
    return str((card or {}).get("group_key") or NO_DESIRE)


def _verdict(n: int, demand, med_n, med_d) -> str:
    """The existing medians rule (market_supply._verdict): saturation = proven demand; an empty or one-creator lane is the risk."""
    if not n:
        return "empty"
    if n < 2 or demand is None:
        return "unproven"
    if demand >= med_d:
        return "proven, saturated" if n > med_n else "proven"
    return "weak"


def _views(people: dict, h: str):
    v = (people.get(h) or {}).get("views")
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def _ours_key(o: dict) -> tuple[str | None, str | None]:
    cd = o.get("codes") or {}
    p, f, b = cd.get("persona"), cd.get("face"), cd.get("build")
    if not p or p == PC.ALWAYS["persona"] or not f or not b or PC.ALWAYS["face"] in (f, b):
        return None, None
    return p, f"{f} · {b}"


def shares(cards: dict, book: dict) -> dict:
    """Of the v2 cards: how many could not be placed (unclear persona, can't-tell face, pending value); the alarm level."""
    v2 = [c for c in (cards or {}).values() if (c or {}).get("v") == 2]
    n = len(v2)
    pct = lambda k: round(100.0 * k / n, 1) if n else 0.0  # noqa: E731
    un = sum(1 for c in v2 if _val(c, "persona", "value") in ("", PC.ALWAYS["persona"]))
    ct = sum(1 for c in v2 if _val(c, "face_body", "face", "value") in ("", PC.ALWAYS["face"]))
    pe = sum(1 for c in v2 if (c.get("checks") or {}).get("persona") == "pending")
    out = {"n": n, "unclear_pct": pct(un), "cant_tell_pct": pct(ct), "pending_pct": pct(pe), "level": "green"}
    if n >= PC.rule(book, "alarm_min_cards"):
        top = max(out["unclear_pct"], out["cant_tell_pct"], out["pending_pct"])
        out["level"] = "red" if top >= PC.rule(book, "alarm_red_pct") else "yellow" if top >= PC.rule(book, "alarm_yellow_pct") else "green"
    return out


def grid(cards: dict, people: dict, book: dict, ours: list, pending: list, gate: dict, fields: dict | None = None) -> dict:
    """Pure. Persona x face · build per desire, from counted cards only. cards = {handle (no @): card record}.
    fields = the per-field gold agreement (fix1201); None = the old whole-card stamp."""
    by: dict = {}
    not_counted = []
    for h in sorted(cards or {}):
        card = cards[h] or {}
        desire = desire_of(card, fields)
        why = why_not(card, book, fields)
        if why:
            not_counted.append({"handle": "@" + _h(h), "why": why, "desire": desire})
            continue
        key = f"{_val(card, 'persona', 'value')}|{look_of(card)}"
        by.setdefault(desire, {}).setdefault(key, []).append(_h(h))
    cells_all = []
    desires = {}
    for desire, groups in sorted(by.items()):
        cells = {}
        for key, hs in groups.items():
            persona, look = key.split("|", 1)
            hs = sorted(hs, key=lambda x: -(_views(people, x) or 0))
            vs = [v for v in (_views(people, x) for x in hs) if v is not None]
            f, _, b = look.partition(" · ")
            cell = {"supply": len(hs), "demand": statistics.median(vs) if vs else None, "demand_n": len(vs),
                    "who": ["@" + x for x in hs],
                    "faces": [(people.get(x) or {}).get("hero") for x in hs if (people.get(x) or {}).get("hero")][:3],
                    "provisional": any(_state(book, d, k) == "provisional" for d, k in (("persona", persona), ("face", f), ("build", b))),
                    "ours": []}
            for o in ours or []:
                op, ol = _ours_key(o)
                if (op, ol) == (persona, look) and (not o.get("desire") or o.get("desire") == desire):
                    cell["ours"].append(str(o.get("name") or o.get("id")))
            cells[key] = cell
            cells_all.append(cell)
        tot = lambda i: lambda x: -sum(c["supply"] for k, c in cells.items() if k.split("|")[i] == x)  # noqa: E731
        desires[desire] = {"personas": sorted({k.split("|")[0] for k in cells}, key=tot(0)),
                           "looks": sorted({k.split("|")[1] for k in cells}, key=tot(1)), "cells": cells}
    judged = [c for c in cells_all if c["supply"] >= 2 and c["demand"] is not None]
    med_n = statistics.median([c["supply"] for c in judged]) if judged else 0
    med_d = statistics.median([c["demand"] for c in judged]) if judged else 0
    for c in cells_all:
        c["verdict"] = _verdict(c["supply"], c["demand"], med_n, med_d)
    placed = []
    for o in ours or []:
        op, ol = _ours_key(o)
        hit = [d for d, row in desires.items() if f"{op}|{ol}" in row["cells"] and (not o.get("desire") or o.get("desire") == d)] if op else []
        placed.append({"id": o.get("id"), "name": o.get("name"), "persona": op, "look": ol, "desires": hit,
                       "placed": bool(op), "why": None if op else "no codebook picks saved yet (persona, face, build)"})
    labels = {"persona": {k: _label(book, "persona", k) for row in desires.values() for k in row["personas"]},
              "look": {k: _look_label(book, k) for row in desires.values() for k in row["looks"]}}
    out = {"desires": desires, "not_counted": not_counted, "pending": list(pending or []), "shares": shares(cards, book),
           "gate": dict(gate or {}), "ours": placed, "labels": labels,
           "rule": {"median_supply": med_n, "median_demand": med_d,
                    "counts": ("checks.counted AND saved while the gold gate was open; codebook keys only, never free text" if fields is None
                               else "checks.counted AND each field of the cell (persona, face, build) at the gold bar on its own "
                                    "(8+ gold creators, 80%+ agree); desire row only when the desire field does; codebook keys only")}}
    if fields is not None:
        out["field_gate"] = fields
    return out


def _counted_in(cards: dict, book: dict, desire: str, persona: str, look: str, fields: dict | None = None) -> list[str]:
    out = []
    for h, card in (cards or {}).items():
        if why_not(card, book, fields):
            continue
        if desire_of(card, fields) == desire and _val(card, "persona", "value") == persona and look_of(card) == look:
            out.append(_h(h))
    return sorted(out)


_BANK: dict = {}


def _bank() -> dict:
    if "b" not in _BANK:
        try:
            _BANK["b"] = PC.clusters()
        except Exception:  # noqa: BLE001  names are nice to have; ids are enough
            _BANK["b"] = {}
    return _BANK["b"]


def lane_of(cl: dict) -> str:
    """poscards-1122 T13: a cluster row's lane (rows saved before the lane existed: CC ids are carousel, the rest reel)."""
    ln = str((cl or {}).get("lane") or "")
    if ln in ("reel", "carousel"):
        return ln
    return "carousel" if PC.CC_RE.match(str((cl or {}).get("id") or "").upper()) else "reel"


def drill_cell(cards, reels, labels, truth, persona, look, desire, frames_of, ours_state, bank: dict | None = None,
               book: dict | None = None, lane: str | None = None, cars: dict | None = None, fields: dict | None = None) -> list[dict]:
    """Pure (bank / book passed in). The clusters of the counted creators in one cell: who, how many of their Reels (or carousels,
    lane carousel), median views (carousels: likes), and our own state on that cluster ("Ours?"). lane = reel | carousel | None (both)."""
    book = book or PC.load()
    bank = _bank() if bank is None else bank
    rows: dict = {}
    for h in _counted_in(cards, book, desire, persona, look, fields):
        for cl in (cards.get(h) or cards.get("@" + h) or {}).get("clusters") or []:
            cid = str(cl.get("id") or "")
            ln = lane_of(cl)
            if not cid or (lane and ln != lane):
                continue
            r = rows.setdefault(cid, {"creators": [], "codes": set(), "lane": ln})
            r["creators"].append("@" + h)
            if ln == "carousel":
                r["codes"] |= set(cl.get("posts") or [])
                continue
            r["codes"] |= set(cl.get("reels") or [])
            for code, rr in (reels or {}).items():
                if _h(rr.get("creator")) == h:
                    try:
                        if truth(code, (labels or {}).get(code)) == cid:
                            r["codes"].add(code)
                    except Exception:  # noqa: BLE001
                        pass
    out = []
    for cid, r in rows.items():
        src, key = ((cars or {}), "likes") if r["lane"] == "carousel" else ((reels or {}), "views")
        vs = [float(src.get(c, {}).get(key)) for c in r["codes"] if isinstance(src.get(c, {}).get(key), (int, float))]
        b = bank.get(cid) or {}
        out.append({"cluster": cid, "lane": r["lane"], "name": b.get("name") or cid, "state": b.get("state") or "live",
                    "creators": sorted(r["creators"]), "reels": len(r["codes"]), "n": len(r["codes"]),
                    "median_views": statistics.median(vs) if vs and key == "views" else None,
                    "median_likes": statistics.median(vs) if vs and key == "likes" else None,
                    "ours": (ours_state or {}).get(cid) or "not tested"})
    out.sort(key=lambda x: (-len(x["creators"]), -x["reels"], x["cluster"]))
    return out


def _frame_url(h: str, code: str, n: int) -> str | None:
    try:
        import proof_frames as PF
        return PF.url(h, code, n)
    except Exception:  # noqa: BLE001
        return f"/frames/{h}/{code}_{int(n)}.jpg" if h.replace("_", "").replace(".", "").isalnum() else None


def _slide_url(h: str, code: str, n: int) -> str | None:
    try:
        import proof_frames as PF
        return PF.slide_url(h, code, n)
    except Exception:  # noqa: BLE001
        return None


def _drill_carousels(cluster_id, cards, cars, ctruth, slides_of, bank, book, fields: dict | None = None) -> dict:
    """poscards-1122 T13: a carousel cluster's source carousels (the Analyst's score, else the automatic carousel label), most likes
    first; the picture is a STORED slide only (the cover slide we kept); none = no_frame."""
    rows, who = [], {}
    for code, r in (cars or {}).items():
        try:
            cid = ctruth(code)
        except Exception:  # noqa: BLE001
            cid = None
        if cid != cluster_id:
            continue
        h = _h(r.get("creator"))
        try:
            sl = sorted(slides_of(h, code) or [])
        except Exception:  # noqa: BLE001
            sl = []
        x = r.get("x")
        rows.append({"code": code, "handle": "@" + h, "img": _slide_url(h, code, sl[0]) if sl else None,
                     "url": r.get("url") or f"https://www.instagram.com/p/{code}/", "likes": r.get("likes"), "views": r.get("views"),
                     "slides": r.get("slides"), "x": x, "outlier": isinstance(x, (int, float)) and x >= OUTLIER})
        who[h] = who.get(h, 0) + 1
    rows.sort(key=lambda z: -(z["likes"] or 0))
    creators = []
    for h, n in sorted(who.items(), key=lambda kv: -kv[1]):
        card = (cards or {}).get(h) or {}
        creators.append({"handle": "@" + h, "posts": n, "counted": bool(card) and not why_not(card, book, fields),
                         "persona": _val(card, "persona", "value") or None, "look": look_of(card) if card.get("v") == 2 else None})
    b = bank.get(cluster_id) or {}
    return {"cluster": cluster_id, "lane": "carousel", "name": b.get("name") or cluster_id, "state": b.get("state") or "live",
            "creators": creators, "reels": rows[:REELS_CAP], "reels_total": len(rows), "no_frame": sum(1 for z in rows if not z["img"]),
            "outliers": sum(1 for z in rows if z["outlier"])}


def drill_cluster(cluster_id, cards, reels, labels, truth, frames_of, bank: dict | None = None, book: dict | None = None,
                  cars: dict | None = None, ctruth=None, slides_of=None, fields: dict | None = None) -> dict:
    """Pure (bank / book passed in). That cluster's Reels (by the Analyst pipeline's labels), most views first. The picture is a
    STORED frame only (the middle one); a Reel without one is listed without a picture and counted in no_frame.
    A CC id (lane carousel, poscards-1122 T13): its carousels from cars / ctruth(code) / slides_of(handle, code) instead."""
    book = book or PC.load()
    bank = _bank() if bank is None else bank
    if PC.CC_RE.match(str(cluster_id or "").upper()):
        return _drill_carousels(cluster_id, cards, cars, ctruth or (lambda c: None), slides_of or (lambda h, c: []), bank, book, fields)
    rows, who = [], {}
    for code, r in (reels or {}).items():
        try:
            cid = truth(code, (labels or {}).get(code))
        except Exception:  # noqa: BLE001  a broken label is in no cluster
            cid = None
        if cid != cluster_id:
            continue
        h = _h(r.get("creator"))
        try:
            fr = list(frames_of(h, code) or [])
        except Exception:  # noqa: BLE001
            fr = []
        x = r.get("x")
        rows.append({"code": code, "handle": "@" + h, "img": _frame_url(h, code, fr[len(fr) // 2]) if fr else None,
                     "url": r.get("url") or f"https://www.instagram.com/reel/{code}/", "views": r.get("views"), "x": x,
                     "outlier": isinstance(x, (int, float)) and x >= OUTLIER})
        who[h] = who.get(h, 0) + 1
    rows.sort(key=lambda z: -(z["views"] or 0))
    creators = []
    for h, n in sorted(who.items(), key=lambda kv: -kv[1]):
        card = (cards or {}).get(h) or {}
        creators.append({"handle": "@" + h, "reels": n, "counted": bool(card) and not why_not(card, book, fields),
                         "persona": _val(card, "persona", "value") or None, "look": look_of(card) if card.get("v") == 2 else None})
    b = bank.get(cluster_id) or {}
    return {"cluster": cluster_id, "lane": "reel", "name": b.get("name") or cluster_id, "state": b.get("state") or "live", "creators": creators,
            "reels": rows[:REELS_CAP], "reels_total": len(rows), "no_frame": sum(1 for z in rows if not z["img"]),
            "outliers": sum(1 for z in rows if z["outlier"])}


def ours_words(states: dict, pull: dict) -> dict:
    """Pure. market_map.cluster_states (+ pull_states) -> the plain "Ours?" word per cluster."""
    out = {}
    for cid, s in (states or {}).items():
        st = (s or {}).get("state")
        if st == "live":
            p = ((pull or {}).get(cid) or {}).get("pull")
            out[cid] = {"fortress": "fortress", "no_pull": "views no pull"}.get(p, "in production")
        elif st == "testing":
            out[cid] = "in test"
        elif st in ("passed", "failed"):
            out[cid] = st
    return out


def card_view(h: str, card: dict, book: dict, bank: dict, fields: dict | None = None) -> dict:
    """One creator's card for the drill / card panel: values with labels, cites with stored frame urls, why not counted."""
    if (card or {}).get("v") != 2:
        return {"handle": "@" + h, "v": card.get("v") or 1, "at": card.get("at"), "counted": False, "why": ["not re-read yet"],
                "desire": card.get("group_key")}

    def cites(raw):
        out = []
        for c in raw or []:
            cid = str(c.get("id") or "")
            url = None
            try:
                import proof_frames as PF
                url = PF.evidence_url(h, cid)          # T13: car:<code>#<slide> -> the stored slide
            except Exception:  # noqa: BLE001
                pass
            out.append({"id": cid, "surface": c.get("surface"), "note": c.get("note"), "img": url})
        return out
    p = card.get("persona") or {}
    fb = card.get("face_body") or {}
    why = why_not(card, book, fields)
    return {"handle": "@" + h, "v": 2, "at": card.get("at"), "by": card.get("by"), "desire": card.get("group_key"),
            "desire_pending": bool(card.get("group_pending")), "counted": not why, "why": why,
            "gate_open": card.get("gate_open"), "gate_why": card.get("gate_why"),
            "persona": {"value": p.get("value"), "label": _label(book, "persona", str(p.get("value") or "")),
                        "cites": cites(p.get("cites")), "candidates": p.get("candidates") or [], "proposed": p.get("proposed")},
            "face_body": {k: ({"colour": (fb.get(k) or {}).get("colour"), "length": (fb.get(k) or {}).get("length"),
                               "label": " · ".join(_label(book, d, str((fb.get(k) or {}).get(s) or "")) for d, s in (("hair_colour", "colour"), ("hair_length", "length"))),
                               "cites": cites((fb.get(k) or {}).get("cites"))} if k == "hair" else
                              {"value": (fb.get(k) or {}).get("value"), "label": _label(book, k, str((fb.get(k) or {}).get("value") or "")),
                               "cites": cites((fb.get(k) or {}).get("cites"))})
                          for k in ("face", "build", "chest", "hair")},
            "look": look_of(card),
            "clusters": [dict(cl, lane=lane_of(cl), name=(bank.get(str(cl.get("id"))) or {}).get("name") or cl.get("id"))
                         for cl in card.get("clusters") or []],
            "outside_patterns": card.get("outside_patterns") or [], "checks": card.get("checks") or {}}


def codebook_view(book: dict, bank: dict) -> dict:
    dims = {}
    for d in PC.DIMS:
        blk = (book.get("dims") or {}).get(d) or {}
        dims[d] = {"label": blk.get("label") or d,
                   "values": {k: {x: v.get(x) for x in ("label", "definition", "must_see", "never", "examples", "state", "until") if v.get(x) is not None}
                              for k, v in (blk.get("values") or {}).items()}}
    return {"version": book.get("version"), "dims": dims, "rules": book.get("rules") or {}, "surfaces": book.get("surfaces") or [],
            "clusters": bank, "md": "state/playbooks/codebook.md"}


# ------------------------------------------------------------------ live sources (root: market_cache.build)
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _cards_live() -> dict:
    import market_desire as MD
    if hasattr(MD, "readable") and not MD.readable():
        raise PermissionError(f"cannot read {MD.STORE} as uid {os.getuid()}: the map is not rebuilt (never an empty map)")
    return ((MD.load().get("market") or {}).get("cards")) or {}


def _people_live() -> dict:
    comps = (_read(STATE / "competitors.json", {}) or {}).get("accounts") or {}
    src = (_read(STATE / "sourcing.json", {}) or {}).get("handles") or {}
    out = {}
    for h, r in comps.items():
        lab = (r or {}).get("niche") or {}
        hero = str(lab.get("hero_frame") or "")
        out[_h(h)] = {"views": r.get("baseline"), "followers": r.get("followers"),
                      "hero": ("/frames/" + "/".join(hero.split("/")[1::2])) if hero.startswith("competitors/") else None}
    for h, r in src.items():
        p = out.setdefault(_h(h), {"views": None, "followers": None, "hero": None})
        if not isinstance(p.get("views"), (int, float)) or not p["views"]:
            p["views"] = r.get("median_views")
        if not p.get("followers"):
            p["followers"] = r.get("followers")
    return out


def _reels_live() -> dict:
    out = {}
    for r in ((_read(STATE / "sourcing.json", {}) or {}).get("reels") or {}).values():
        if isinstance(r, dict) and r.get("code"):
            out[str(r["code"])] = {"code": r["code"], "creator": r.get("creator"), "views": r.get("views"), "x": r.get("x"), "url": r.get("url")}
    return out


def _ours_live() -> list:
    import models as M
    looks = (_read(STATE / "model_looks.json", {}) or {}).get("models") or {}
    out = []
    for mid, m in (M.load().get("models") or {}).items():
        if m.get("status") in ("retired", "archived"):
            continue
        out.append({"id": mid, "name": m.get("name") or mid, "codes": (looks.get(mid) or {}).get("codes") or {}})
    return out


def _ours_state_live() -> dict:
    import market_map as MM
    import models as M
    import next_test as NT
    import state as S
    d = M.load()
    mine = {str(a.get("profile_id")) for a in M.accounts(d) if a.get("platform") == "instagram"}
    tests = S.get_campaigns() or []
    verdicts = (MM._load("auto_verdict.json", {}) or {}).get("tests") or {}
    try:
        import tests_board as TB
        ongoing = {r.get("id") for r in (TB._tests_report().get("ongoing") or []) if r.get("id")}
    except Exception:  # noqa: BLE001
        ongoing = None
    states = MM.cluster_states(tests, verdicts, mine, NT._cluster_id, ongoing)
    pvr, pc = {}, {}
    try:
        import market_desire as MD
        import pos_confirm as PCF
        for r in MD.desire_rows().values():
            for x in ((r.get("rollup") or {}).get("pvr_passing") or []):
                if x.get("pvr_prod") is not None:
                    pvr[x.get("cluster")] = x["pvr_prod"]
        pc = {c: PCF.status(c) for c in states}
    except Exception:  # noqa: BLE001  unreadable = "in production" (never a false fortress)
        pass
    return ours_words(states, MM.pull_states(states, pvr, lambda c: pc.get(c, "pending")))


def _pending_live() -> list:
    try:
        import positioning_values as PV
    except Exception:  # noqa: BLE001  Task 8 not deployed yet
        return []
    try:
        props = PV.proposals() if callable(getattr(PV, "proposals", None)) else (PV.load().get("proposals") or {})
    except Exception:  # noqa: BLE001
        return []
    out = []
    for p in (props.values() if isinstance(props, dict) else props or []):
        if not isinstance(p, dict) or p.get("state") in ("added", "merged", "applied", "rolled_back", "promoted", "refused"):
            continue
        cr = p.get("creators")
        out.append({"dim": p.get("dim"), "label": p.get("label"), "creators": len(cr) if isinstance(cr, list) else int(cr or 0)})
    return out


def _gate_live() -> dict:
    try:
        import positioning_gold as PG
        return PG.gate() or {}
    except Exception as e:  # noqa: BLE001
        return {"counting": False, "why": f"gold file unreadable ({type(e).__name__})"}


def _fields_live(cards: dict, book: dict) -> dict:
    """fix1201: per-field agreement of the live cards with Vincent's gold labels. Fails closed: an unreadable gold file gives
    every field counts False with the reason."""
    try:
        import positioning_gold as PG
        return PG.field_scores_pure(PG.load().get("creators") or {}, cards, book, bar=PC.rule(book, "gold_min_agree_pct"))
    except Exception as e:  # noqa: BLE001
        return {f: {"agree": 0, "n": 0, "pct": None, "counts": False, "error": f"gold file unreadable ({type(e).__name__})"}
                for f in MAP_FIELDS + ("desire",)}


def build_live() -> dict:
    import market_trends as MT
    book = PC.load()
    bank = _bank()
    cards = {_h(h): c for h, c in _cards_live().items()}
    people, reels = _people_live(), _reels_live()
    labels = ((_read(STATE / "reel_labels.json", {}) or {}).get("labels")) or {}
    tmap = {}
    for code in reels:
        try:
            tmap[code] = MT.cluster_truth(code, labels.get(code))
        except Exception:  # noqa: BLE001
            tmap[code] = None
    truth = lambda code, lab: tmap.get(code)  # noqa: E731
    try:
        import proof_frames as PF
        frames_of = PF.have
    except Exception:  # noqa: BLE001
        frames_of = lambda h, c: []  # noqa: E731
    try:
        ours = _ours_live()
    except Exception:  # noqa: BLE001
        ours = []
    try:
        ours_state = _ours_state_live()
    except Exception:  # noqa: BLE001
        ours_state = {}
    cars, ctmap = {}, {}
    try:   # poscards-1122 T13: the carousel lane (source carousels + the Analyst's score / the automatic carousel label)
        import carousel_labels as CL
        cars, ctmap = CL.drill_inputs()
    except Exception:  # noqa: BLE001  the Reel lane never waits for the carousel lane
        pass
    try:
        import proof_frames as PF
        slides_of = PF.have_slides
    except Exception:  # noqa: BLE001
        slides_of = lambda h, c: []  # noqa: E731
    fields = _fields_live(cards, book)
    g = grid(cards, people, book, ours, _pending_live(), _gate_live(), fields=fields)
    cells = {}
    for desire, row in g["desires"].items():
        for key in row["cells"]:
            persona, look = key.split("|", 1)
            cells[f"{desire}|{key}"] = drill_cell(cards, reels, labels, truth, persona, look, desire, frames_of, ours_state, bank, book,
                                                  cars=cars, fields=fields)
    cids = set(bank) | {str(cl.get("id")) for c in cards.values() for cl in (c.get("clusters") or []) if cl.get("id")}
    clusters = {cid: dict(drill_cluster(cid, cards, reels, labels, truth, frames_of, bank, book, cars=cars, ctruth=ctmap.get,
                                        slides_of=slides_of, fields=fields), ours=ours_state.get(cid) or "not tested")
                for cid in sorted(cids)}
    g.update(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), built_at=time.time(), ours_state=ours_state,
             cards={h: card_view(h, c, book, bank, fields=fields) for h, c in sorted(cards.items())},
             drill={"cells": cells, "clusters": clusters}, codebook=codebook_view(book, bank),
             totals={"cards": len(cards), "v2": sum(1 for c in cards.values() if c.get("v") == 2), "not_counted": len(g["not_counted"]),
                     "counted": len(cards) - len(g["not_counted"]), "cells": sum(len(r["cells"]) for r in g["desires"].values())})
    return g


def write(path: Path | None = None) -> dict:
    """Build and write state/market_poscards.json atomically (0644). Raises when the card store cannot be read (the old file stays)."""
    path = Path(path or OUT)
    g = build_live()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(g, default=str, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return {"ok": True, **g["totals"], "bytes": path.stat().st_size}


def read(path: Path | None = None) -> dict | None:
    d = _read(Path(path or OUT), None)
    return d if isinstance(d, dict) else None


def cells_flat(f: dict | None) -> list[dict]:
    """[{desire, persona, look, key, ...cell}] for market_supply (placement of our models, the cockpit's proven cells)."""
    out = []
    for desire, row in ((f or {}).get("desires") or {}).items():
        for key, c in (row.get("cells") or {}).items():
            persona, look = key.split("|", 1)
            out.append(dict(c, desire=desire, persona=persona, look=look, key=key,
                            persona_label=((f.get("labels") or {}).get("persona") or {}).get(persona, persona),
                            look_label=((f.get("labels") or {}).get("look") or {}).get(look, look)))
    return out


def _q(q: dict, k: str) -> str:
    v = (q or {}).get(k)
    return str((v[0] if isinstance(v, list) and v else v) or "").strip()


def api_get(path: str, q: dict, f: dict | None = None) -> tuple[dict, int]:
    """The five read-only routes (see the module text). f = the built file (read when None)."""
    f = f if f is not None else read()
    if not f:
        return {"error": "The positioning map is still being built (every 15 minutes). Open it again in a minute."}, 503
    if path == "/api/market/v1/poscards":
        return {k: v for k, v in f.items() if k not in ("drill", "cards", "codebook")}, 200
    if path == "/api/market/v1/poscard":
        h = _h(_q(q, "handle"))
        c = (f.get("cards") or {}).get(h)
        return ({"ok": True, "card": c}, 200) if c else ({"error": "No card for that creator."}, 404)
    if path == "/api/market/v1/drill":
        cid = _q(q, "cluster").upper()
        if cid:
            c = ((f.get("drill") or {}).get("clusters") or {}).get(cid)
            return (c, 200) if c else ({"error": "No such cluster on the map."}, 404)
        desire, persona, look = _q(q, "desire"), _q(q, "persona"), _q(q, "look")
        rows = ((f.get("drill") or {}).get("cells") or {}).get(f"{desire}|{persona}|{look}")
        if rows is None:
            return {"error": "That cell is empty on the map."}, 404
        lane = _q(q, "lane").lower()          # poscards-1122 T13: &lane=reel|carousel (none = both lanes)
        if lane in ("reel", "carousel"):
            rows = [r for r in rows if lane_of({"id": r.get("cluster"), "lane": r.get("lane")}) == lane]
        return {"desire": desire, "persona": persona, "look": look, "lane": lane or None, "rows": rows}, 200
    if path == "/api/market/v1/codebook":
        return f.get("codebook") or {}, 200
    return {"error": "unknown route"}, 404


if __name__ == "__main__":
    print(write())
