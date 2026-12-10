"""model_after (upbank-1125 Task 5.3, Vincent Nov 25): "model after" = CANDIDATES TO TEST for one half of a persona iteration.

Ranked only on what we can observe about a creator (each reason carries its number): her usual views, her outlier rate, her
followers, how clearly her persona reads on the half being iterated (card v3 clarity: cites + surfaces), how many counted creators
share her persona x look cell, and whether WE have tried that cell (untried cells first). Our own persona-version reads move the
rank (a cell we kept ranks up, a cell we went back from ranks down, with the count shown). Never claimed: her profile visits, her
link taps, her page numbers, "winner", "proven", "wins" (we cannot see them; only our own tests decide).
Same face band as the model (face / body is fixed for a live model); same persona when iterating inside it, neighbours on request.

Options flow: Vincent asks (request, Vincent only) -> the Market bot drafts 2-3 options for that half through the existing
marketing_market_options_save with desire "model:<id>:<half>" (no new tool) -> the server checks them here (only that half's
fields; no copied bio: 60%+ shared words refused; no Stacked link) -> the Persona step shows them with "Use this" (fills the form,
never saves) -> Vincent's Save makes the version (market_workshop) with modeled_after. Nothing here writes the model record.
Store: state/model_after.json (requests + options; this module only).
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("MODEL_AFTER_FILE") or ROOT / "state" / "model_after.json")
REEL_FIELDS = ("wardrobe", "hair_ref", "hairstyle")
PROFILE_FIELDS = ("bio", "bio_cta", "avatar", "highlights", "grid", "pinned", "stories")
COPY_SHARE = 0.60
MIN_CELL = 2
WORDING = "candidates to test"
_STOP = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "my", "me", "i", "is", "for", "with", "who", "you", "your", "it", "at", "too"}


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _h(h) -> str:
    return "@" + str(h or "").strip().lstrip("@").lower()


def _words(t) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", str(t or "").lower()) if w not in _STOP and len(w) > 1}


def _counted(c: dict) -> bool:
    return bool((c.get("checks") or {}).get("counted")) and c.get("gate_open") is not False


def _cell(c: dict) -> str:
    return f"{(c.get('persona') or {}).get('value') or 'unclear'}|{((c.get('face_body') or {}).get('face') or {}).get('value') or 'cant_tell'}"


def _clarity(c: dict, half: str) -> tuple[int, int]:
    cl = c.get("clarity") or {}
    if cl:
        return int(cl.get(half) or 0), int(cl.get("surfaces") or 0)
    pc = (c.get("persona") or {}).get("cites") or []   # a v2 card: Reel cites only, no profile half read
    return (sum(1 for x in pc if x.get("surface") == "reel") if half == "reel" else 0), len({x.get("surface") for x in pc})


def learn(versions: list) -> dict:
    """{cell|half: {tried, kept, back}} from our persona versions that were modeled after a cell and read."""
    out: dict = {}
    for v in versions or []:
        cell, half = ((v.get("modeled_after") or {}).get("cell")), v.get("half")
        if not cell or half not in ("reel", "profile") or not (v.get("outcome") or (v.get("read") or {}).get("verdict")):
            continue
        r = out.setdefault(f"{cell}|{half}", {"tried": 0, "kept": 0, "back": 0})
        r["tried"] += 1
        r["kept"] += 1 if v.get("outcome") == "kept" or (v.get("outcome") is None and (v.get("read") or {}).get("verdict") == "pass") else 0
        r["back"] += 1 if v.get("outcome") == "go back" else 0
    return out


def score(c: dict, half: str, ours: dict) -> float:
    return float(c.get("_score") or 0)


def candidates(model: dict, half: str, cards: dict, people: dict, ours: dict | None = None, n: int = 3, mode: str = "same") -> dict:
    """Pure. mode same = her persona only; new = neighbouring personas too (Vincent asks for a new persona)."""
    if half not in ("reel", "profile"):
        raise ValueError("half is reel or profile")
    ours = ours or {}
    codes = (model or {}).get("codes") or {}
    face, persona = codes.get("face"), codes.get("persona")
    pool = {k.lstrip("@").lower(): c for k, c in (cards or {}).items() if isinstance(c, dict) and _counted(c)}
    breadth: dict = {}
    for c in pool.values():
        breadth[_cell(c)] = breadth.get(_cell(c), 0) + 1
    rows = []
    for h, c in pool.items():
        cf = ((c.get("face_body") or {}).get("face") or {}).get("value")
        if face and cf != face:
            continue
        pv = (c.get("persona") or {}).get("value")
        if mode == "same" and persona and pv != persona:
            continue
        p = (people or {}).get(h) or {}
        views, fol = _num(p.get("median_views")) or 0, _num(p.get("followers")) or 0
        outl, reels = _num(p.get("outliers")), _num(p.get("reels"))
        rate = (outl / reels) if outl is not None and reels else 0.0
        cl, surf = _clarity(c, half)
        cell = _cell(c)
        lr = ours.get(f"{cell}|{half}")
        sc = 2.0 * cl + 0.5 * math.log10(views + 1) + 2.0 * rate + 0.2 * math.log10(fol + 1) + 0.3 * min(breadth.get(cell, 0), 5)
        why = [f"her {'Reels' if half == 'reel' else 'profile'} read clearly: {cl} cites over {surf} surfaces",
               f"usual views {int(views):,}"]
        if reels:
            why.append(f"outliers: {int(outl or 0)} of her last {int(reels)} Reels")
        if fol:
            why.append(f"followers {int(fol):,}")
        why.append(f"{breadth.get(cell, 0)} counted creator{'s' if breadth.get(cell, 0) != 1 else ''} share this cell")
        if not lr:
            sc += 1.0
            why.append("we have not tried this cell yet")
        else:
            sc += 1.5 * lr["kept"] / lr["tried"] - 1.0 * lr["back"] / lr["tried"]
            if lr["kept"]:
                why.append(f"kept in {lr['kept']} of {lr['tried']} of our tests")
            if lr["back"]:
                why.append(f"we went back from it in {lr['back']} of {lr['tried']} of our tests")
        rows.append({"handle": _h(h), "cell": cell, "persona": pv, "why": why, "_score": round(sc, 3),
                     "seen": {"views": int(views), "followers": int(fol), "clarity": cl, "surfaces": surf}})
    rows.sort(key=lambda r: (-r["_score"], r["handle"]))
    top = rows[:max(1, int(n))]
    thin = [r for r in top if breadth.get(r["cell"], 0) < MIN_CELL]
    note = ("not enough creators here to model after: add creators in this niche" if (not top or thin) else
            "candidates to test: only our own reads decide")
    for r in top:
        r["score"] = r.pop("_score")
    return {"half": half, "candidates": top, "note": note, "wording": WORDING}


def gaps(cards: dict) -> list:
    """Persona cells with fewer than MIN_CELL counted creators -> 'add creators in this niche' (feeds the weekly 20)."""
    by: dict = {}
    for c in (cards or {}).values():
        if isinstance(c, dict) and _counted(c):
            by.setdefault((c.get("persona") or {}).get("value") or "unclear", 0)
            by[(c.get("persona") or {}).get("value") or "unclear"] += 1
    return [{"persona": p, "counted": k, "ask": f"add creators in this niche ({k} counted)"} for p, k in sorted(by.items()) if k < MIN_CELL]


def prefill_pack(model: dict, half: str, handles: list, packs: dict, cards: dict) -> dict:
    """The evidence the Market bot drafts options from: per creator only the half being iterated."""
    out = []
    for h in handles or []:
        k = str(h).lstrip("@").lower()
        c, p = (cards or {}).get(k) or {}, (packs or {}).get(k) or {}
        if half == "reel":
            out.append({"handle": _h(k), "outfit": ((c.get("reel_side") or {}).get("outfit") or {}).get("value"),
                        "hair": (c.get("reel_side") or {}).get("hair") or ((c.get("face_body") or {}).get("hair")),
                        "frames": [u for r in (p.get("outliers") or []) + (p.get("recent") or []) for u in r.get("frame_urls") or []][:8]})
        else:
            out.append({"handle": _h(k), "profile_side": c.get("profile_side"), "profile": p.get("profile")})
    return {"model": (model or {}).get("id"), "half": half, "creators": out, "wording": WORDING}


def check_options(half: str, options: list, source_bios: list, handles: list | None = None, packs: dict | None = None) -> list:
    """Pure: the server check of drafted options for one half. Raises ValueError with the plain reason."""
    allowed = set(REEL_FIELDS if half == "reel" else PROFILE_FIELDS) | {"why"}
    if not isinstance(options, list) or not 1 <= len(options) <= 3:
        raise ValueError("options: 1-3")
    pics = []
    if half == "reel":
        for h in handles or []:
            p = (packs or {}).get(str(h).lstrip("@").lower()) or {}
            pics += [u for r in (p.get("outliers") or []) + (p.get("recent") or []) for u in r.get("frame_urls") or []]
    out = []
    for o in options:
        if not isinstance(o, dict):
            raise ValueError("each option is an object")
        bad = sorted(set(o) - allowed)
        if bad:
            raise ValueError(f"this is a {'Reel look' if half == 'reel' else 'profile'} option: {', '.join(bad)} belong to the other half "
                             "(one half changes, the other is held)")
        row = {k: " ".join(str(v or "").split())[:400] for k, v in o.items()}
        if any(re.search(r"stacked\.com", v, re.I) for v in row.values()):
            raise ValueError("the bio and stickers carry only her bridge link (never a Stacked link)")
        if row.get("bio"):
            mine = _words(row["bio"])
            for b in source_bios or []:
                if mine and len(mine & _words(b)) / len(mine) >= COPY_SHARE:
                    raise ValueError("write her own: copy the idea, not the line (60%+ of the bio's words are a source creator's)")
        if half == "reel" and pics:
            row["pictures"] = pics[:6]   # picture candidates for the look store; uploading stays Vincent's tick
        out.append(row)
    return out


# ------------------------------------------------------------------ requests + options store
def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    import fcntl
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(str(STORE) + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        tmp = STORE.with_name("." + STORE.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, STORE)


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def request_options(mid: str, half: str, handles: list, person: str | None, now: str | None = None) -> dict:
    if person != "Vincent":
        raise PermissionError("Only Vincent asks for options to model her after (persona versions are his call).")
    if half not in ("reel", "profile") or not re.match(r"^M\d{1,3}$", str(mid or "")):
        raise ValueError("model M<n> and half reel or profile")
    hs = [_h(h) for h in (handles or [])][:3]
    if len(hs) < 1:
        raise ValueError("pick 1-3 creators to model her after")
    d = _load()
    d.setdefault("requests", {})[f"{mid}:{half}"] = {"model": mid, "half": half, "handles": hs, "by": person, "at": now or _now(), "open": True}
    _save(d)
    return d["requests"][f"{mid}:{half}"]


def due_items() -> list:
    return [{"kind": "options_model", "key": f"market:options:{r['model']}:persona:{r['half']}", "model": r["model"], "half": r["half"],
             "handles": r.get("handles") or []} for r in (_load().get("requests") or {}).values() if r.get("open")]


def save_options(mid: str, half: str, options: list, *, by: str, request_id: str, source_bios: list | None = None,
                 packs: dict | None = None) -> dict:
    d = _load()
    rq = (d.get("requests") or {}).get(f"{mid}:{half}")
    if not rq or not rq.get("open"):
        raise ValueError(f"no open request for {mid} {half}: Vincent asks first")
    clean = check_options(half, options, source_bios or [], rq.get("handles"), packs)
    d.setdefault("options", {})[f"{mid}:{half}"] = {"options": clean, "by": by, "request_id": request_id, "at": _now(),
                                                    "handles": rq.get("handles")}
    rq["open"], rq["answered_at"] = False, _now()
    _save(d)
    return {"saved": True, "options": len(clean)}


# ------------------------------------------------------------------ live inputs + route
def _live(mid: str) -> tuple:
    import models as M
    md = M.load()
    m = (md.get("models") or {}).get(mid)
    if not m:
        raise KeyError(mid)
    try:
        looks = json.loads((ROOT / "state" / "model_looks.json").read_text(encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        looks = {}
    codes = ((looks.get(mid) or {}).get("codes")) or {}
    import market_bot as MB
    cards = MB.view().get("cards") or {}
    try:
        src = json.loads((ROOT / "state" / "sourcing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        src = {}
    import time
    month = time.time() - 30 * 86400
    people: dict = {}
    for code, r in (src.get("reels") or {}).items():
        h = r.get("creator")
        if not h:
            continue
        p = people.setdefault(h, {"reels": 0, "outliers": 0})
        p["reels"] += 1
        if isinstance(r.get("x"), (int, float)) and r["x"] >= 3:
            p["outliers"] += 1
    for h, row in (src.get("handles") or {}).items():
        people.setdefault(h, {}).update(median_views=row.get("median_views"), followers=row.get("followers"))
    import persona_reads as PRD
    vers = []
    for k, mm in (md.get("models") or {}).items():
        vers += (PRD.with_reads(k, mm).get("workshop") or {}).get("persona_versions") or []
    return {"id": mid, "codes": codes, "name": m.get("name")}, cards, people, learn(vers)


def api_get(q: dict, person: str | None) -> tuple[dict, int]:
    if person != "Vincent":
        return {"ok": False, "error": "Only Vincent sees who to model her after."}, 403
    g = lambda k: str(((q or {}).get(k)[0] if isinstance((q or {}).get(k), list) else (q or {}).get(k)) or "")  # noqa: E731
    mid, half, mode = g("model"), g("half") or "reel", g("mode") or "same"
    try:
        model, cards, people, ours = _live(mid)
    except KeyError:
        return {"ok": False, "error": "No such model."}, 404
    try:
        out = candidates(model, half, cards, people, ours, mode=mode)
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400
    st = _load()
    out.update(ok=True, model=mid, request=(st.get("requests") or {}).get(f"{mid}:{half}"),
               options=(st.get("options") or {}).get(f"{mid}:{half}"), gaps=gaps(cards))
    return out, 200


def api_post(body: dict, person: str | None) -> tuple[dict, int]:
    try:
        r = request_options(str(body.get("model") or ""), str(body.get("half") or ""), body.get("handles") or [], person)
    except PermissionError as e:
        return {"ok": False, "error": str(e)}, 403
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400
    return {"ok": True, "request": r}, 200
