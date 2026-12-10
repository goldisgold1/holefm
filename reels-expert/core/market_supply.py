"""market_supply (supply-1112, Vincent 2026-11-12: "i need the market to show supply and demand across face / body and persona").

Read only. Supply and demand per desire and per format:
  supply = how many competitors sit in it; demand = the median of their typical views per Reel (state/competitors.json "baseline",
  MEASURED per creator); verdict = the medians rule in _verdict.
poscards-1122 (Task 7): persona and face / body are NO LONGER guessed here. The keyword buckets on free read text (and the
ethnicity dimension they held) are gone: persona x face · build comes only from checked card fields (codebook keys) in
core/market_poscards (state/market_poscards.json, GET /api/market/v1/poscards). build() returns grid None + a "moved" note;
our models are placed by their saved codebook picks (look_save -> state/model_looks.json "codes"), never by words.
Sources (no second home): state/competitors.json (followers, baseline, face score, format), the Positioning studio's market
(core/market_workshop.market(): desire per creator, taken_by), state/market_poscards.json (counted cards, cells)."""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
_MEMO: dict = {}
TTL = 900

# poscards-1122: no keyword dimensions left (persona / face / body come from checked cards in core/market_poscards).
DIMS: list = []
MOVED = "/api/market/v1/poscards"


def _verdict(n: int, demand, med_n, med_d) -> str:
    """spectrum-1112, per our niche docs: saturation = proven demand; an empty or one-creator lane is the risk."""
    if not n:
        return "empty"
    if n < 2 or demand is None:
        return "unproven"
    if demand >= med_d:
        return "proven, saturated" if n > med_n else "proven"
    return "weak"


def build(people: list, desires: dict | None = None, ours: dict | None = None) -> dict:
    """Pure. people = [{handle, views, followers, desire, fmt, face, us_fit, persona_key, look, hero}], desires = {desire label:
    [our model names]} (taken_by). persona_key / look are set only for creators whose v2 card COUNTS (core/market_poscards); free
    read text is never read here. -> {read, total, dims: [desire, format], grid: None, moved}."""
    seen, rows_all = set(), []
    for p in people or []:
        h = str(p.get("handle") or "").lower()
        if not h or h in seen:
            continue
        seen.add(h)
        rows_all.append(p)
    read = [p for p in rows_all if p.get("persona_key")]
    dims = []
    for key, label in (("desire", "Desire"), ("format", "Format")):
        groups: dict = {}
        for p in rows_all:
            names = ([p["desire"]] if p.get("desire") else []) if key == "desire" else ([FMT.get(p.get("fmt"), p.get("fmt"))] if p.get("fmt") else [])
            for t in names:
                groups.setdefault(t, []).append(p)
        stats = []
        for t, ps in groups.items():
            vs = [float(x["views"]) for x in ps if isinstance(x.get("views"), (int, float)) and x["views"] > 0]
            fs = [float(x["followers"]) for x in ps if isinstance(x.get("followers"), (int, float)) and x["followers"] > 0]
            us = [float(x["views"]) * float(x["us_fit"]) / 100 for x in ps   # supply-1112b: US-likely views (content US-fit score)
                  if isinstance(x.get("views"), (int, float)) and x["views"] > 0 and isinstance(x.get("us_fit"), (int, float))]
            stats.append({"trait": t, "supply": len(ps), "demand": statistics.median(vs) if vs else None, "demand_n": len(vs),
                          "demand_us": statistics.median(us) if us else None, "demand_us_n": len(us),
                          "followers": statistics.median(fs) if fs else None,
                          "top": [x["handle"] for x in sorted(ps, key=lambda x: -(x.get("views") or 0))[:3]]})
        judged = [s for s in stats if s["supply"] >= 2 and s["demand"] is not None]
        med_n = statistics.median([s["supply"] for s in judged]) if judged else 0
        med_d = statistics.median([s["demand"] for s in judged]) if judged else 0
        for s in stats:
            s["verdict"] = _verdict(s["supply"], s["demand"], med_n, med_d)
            s["ours"] = ((desires or {}).get(s["trait"]) if key == "desire" else ((ours or {}).get(key) or {}).get(s["trait"])) or []
        order = {"proven": 0, "proven, saturated": 1, "unproven": 2, "weak": 3, "empty": 4}
        stats.sort(key=lambda s: (order[s["verdict"]], -(s["demand"] or 0)))
        if stats:
            dims.append({"key": key, "label": label, "rows": stats, "median_supply": med_n, "median_demand": med_d})
    return {"total": len(rows_all), "read": len(read), "dims": dims, "combos": [], "map": [],
            "spectrum": spectrum(rows_all), "grid": None, "moved": MOVED,
            "note": "persona x face / body: only checked cards (codebook keys), see " + MOVED}


def _poscards() -> dict | None:
    try:
        import market_poscards as MPC
        return MPC.read()
    except Exception:  # noqa: BLE001
        return None


def _people_live() -> tuple[list, dict]:
    comps = (json.loads((STATE / "competitors.json").read_text(encoding="utf-8")).get("accounts") or {})
    desire_of, taken = {}, {}
    try:
        import market_workshop as W
        m = W.market() or W._market_live()
        for d in m.get("desires") or []:
            if d.get("taken_by"):
                taken[d.get("label")] = [str(x.get("name") if isinstance(x, dict) else x) for x in d["taken_by"]] if isinstance(d["taken_by"], list) else [str(d["taken_by"])]
            for c in d.get("competitors") or []:
                h = str(c.get("handle") or "").lower()
                desire_of.setdefault(h, d.get("label"))
    except Exception:  # noqa: BLE001
        pass
    counted = {}   # poscards-1122: the checked card (codebook keys) of every creator whose card counts on the map
    for h, c in ((_poscards() or {}).get("cards") or {}).items():
        if (c or {}).get("counted"):
            counted["@" + str(h).lstrip("@").lower()] = ((c.get("persona") or {}).get("value"), c.get("look"))
    people = []
    try:   # ownskip-1112: our own accounts (live or retired) are never rivals, even when listed as competitors
        import models as _MO
        ours = {"@" + str(x.get("handle") or "").lstrip("@").lower() for x in _MO.accounts(_MO.load(), include_archived=True)}
    except Exception:  # noqa: BLE001
        ours = set()
    for h, r in comps.items():
        hh = "@" + str(h).lstrip("@").lower()
        if hh in ours:
            continue
        lab = r.get("niche") or {}
        pk, look = counted.get(hh, (None, None))
        people.append({"handle": hh, "views": r.get("baseline"), "followers": r.get("followers"), "persona_key": pk, "look": look,
                       "desire": desire_of.get(hh), "us_fit": lab.get("us_fit_avg"),
                       "face": lab.get("face_convert_avg"), "fmt": lab.get("primary_format") or (lab.get("dominant_niche") or {}).get("content_format"),
                       "hero": ("/frames/" + "/".join(str(lab["hero_frame"]).split("/")[1::2])) if str(lab.get("hero_frame") or "").startswith("competitors/") else None})
    return people, taken


def view() -> dict:
    hit = _MEMO.get("v")
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    people, taken = _people_live()
    v = build(people, taken)
    try:   # poscards-1122: the checked map's cells (placement of our models, the cockpit's proven cells)
        import market_poscards as MPC
        v["cells"] = MPC.cells_flat(_poscards())
    except Exception:  # noqa: BLE001
        v["cells"] = []
    try:   # supply-1112b: our own buyers, mapped back to desire
        import market_desire as MD
        rows = MD.desire_rows()
        cmap = {str(c).upper(): rr.get("label") or k for k, rr in rows.items() for c in (rr.get("clusters_confirmed") or [])}
        fans = (json.loads((STATE / "stacked_net.json").read_text(encoding="utf-8")) or {}).get("fans") or []
        v["buyers"] = buyers_by_desire(fans, cmap)
    except Exception:  # noqa: BLE001
        v["buyers"] = None
    try:   # supply-1112f: our models on the market
        import models as MO
        v["models"] = place_models(MO.load().get("models") or {}, v)
    except Exception:  # noqa: BLE001
        v["models"] = []
    try:   # mappos-1112: each model's trail + moves (state/market_positions.json, written by reels-market-cache)
        import datetime as _dt
        _pos = json.loads(POS.read_text(encoding="utf-8")) if POS.exists() else {}
        _today = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=7))).date().isoformat()
        for _m in v.get("models") or []:
            _m["trail"], _m["moves"] = trail(_pos, _m.get("id")), moves(_pos, _m.get("id"), _today)
    except Exception:  # noqa: BLE001
        pass
    try:   # supply-1112e: frames of each combo competitor's best Reels
        want = {h for c in v.get("cells") or [] for h in c.get("who") or []}
        v["pics"] = pics_for(want, _reels_live())
    except Exception:  # noqa: BLE001
        v["pics"] = {}
    v["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _MEMO["v"] = (time.time(), v)
    return v


def buyers_by_desire(fans: list, cluster_desire: dict) -> dict:
    """supply-1112b. Pure. Paying fans (net > 0) -> desire through the clusters their spend is credited to (shares). A fan that cannot
    be mapped is counted by why: 'no cluster' = came in through an account with no Test (Facebook / bonus), 'untraced' = no link."""
    out, why, total = {}, {}, 0
    for f in fans or []:
        net = float(f.get("net") or 0)
        if net <= 0:
            continue
        total += 1
        cl = {str(k).upper(): float(v or 0) for k, v in (f.get("clusters") or {}).items()}
        mapped = {c: w for c, w in cl.items() if cluster_desire.get(c)}
        if not mapped:
            reason = "no cluster (Facebook or an account with no Test)" if cl else "untraced (no link)"
            why[reason] = why.get(reason, 0) + 1
            continue
        tw = sum(mapped.values()) or 1
        for c, w in mapped.items():
            d = cluster_desire[c]
            row = out.setdefault(d, {"desire": d, "buyers": 0.0, "net": 0.0})
            row["buyers"] += w / tw
            row["net"] += net * w / tw
    rows = sorted(({**r, "buyers": round(r["buyers"], 2), "net": round(r["net"], 2)} for r in out.values()), key=lambda r: -r["net"])
    return {"paying_fans": total, "mapped": rows, "unmapped": why}


def _walk_reels(o, out: list, depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(o, dict):
        if o.get("handle") and o.get("url") and (o.get("frames") or o.get("thumb")):
            out.append(o)
            return
        for x in o.values():
            _walk_reels(x, out, depth + 1)
    elif isinstance(o, list):
        for x in o:
            _walk_reels(x, out, depth + 1)


def _reels_live() -> list:
    out: list = []
    try:
        _walk_reels((json.loads((STATE / "market_board_cache.json").read_text(encoding="utf-8")) or {}).get("market") or {}, out)
    except (OSError, ValueError):
        pass
    try:   # the studio's grid thumbs for competitors the market build has no frames for
        import market_workshop as W
        for p in W._pool_live():
            for g in p.get("grid") or []:
                out.append({"handle": p.get("handle"), "url": f"https://www.instagram.com/reel/{g.get('code')}/", "thumb": g.get("thumb"), "multiplier": None})
    except Exception:  # noqa: BLE001
        pass
    return out


def pics_for(handles: set, reels: list, n: int = 3) -> dict:
    """supply-1112e. Pure. {handle: [{img, url, x}]}: up to n Reels per handle, best outlier multiplier first, one per Reel; the image is
    a frame from the middle of the Reel when there are several (the first frame is often a title card), else the grid thumb."""
    want = {str(h).lower() for h in handles or []}
    by: dict = {}
    for r in reels or []:
        h = "@" + str(r.get("handle") or "").lstrip("@").lower()
        if h not in want:
            continue
        fr = [f for f in (r.get("frames") or []) if isinstance(f, str)]
        img = fr[len(fr) // 2] if fr else r.get("thumb")
        if not img:
            continue
        lst = by.setdefault(h, {})
        url = str(r.get("url"))
        if url not in lst:
            lst[url] = {"img": img, "url": url, "x": r.get("multiplier")}
    return {h: sorted(d.values(), key=lambda z: -(z["x"] or 0))[:n] for h, d in by.items()}


def place(name: str, w: dict, codes: dict, v: dict) -> dict:
    """supply-1112f, poscards-1122. Pure. One model on the market from her saved CODEBOOK picks (codes = {persona, face, build,
    chest, ...} from look_save), never from words. v = view() output with "cells" (market_poscards.cells_flat) and "dims"."""
    desire = ((w.get("desire") or {}).get("label") if isinstance(w.get("desire"), dict) else w.get("desire")) or ""
    out = {"name": name, "desire": desire, "face": (w.get("_face") or {}).get("face_convert"), "face_band": (w.get("_face") or {}).get("face_band"),
           "face_src": "1 picture, not comparable" if (w.get("_face") or {}).get("image") else None}
    out["desires_held"] = [r for d in v.get("dims") or [] if d.get("key") == "desire" for r in d.get("rows") or [] if name in (r.get("ours") or [])]
    codes = dict(codes or {})
    persona, face, build_ = codes.get("persona"), codes.get("face"), codes.get("build")
    out["traits"] = {k: codes.get(k) for k in ("persona", "face", "build", "chest", "hair_colour", "hair_length")}
    out["fill"] = [lab for k, lab in (("persona", "Persona (codebook)"), ("face", "Face (codebook)"), ("build", "Build (codebook)"))
                   if not codes.get(k) or codes.get(k) in ("unclear", "cant_tell")]
    if out["fill"]:
        return {**out, "placed": False, "combo": None, "row": None}
    look = f"{face} · {build_}"
    combo = f"{persona}|{look}"
    out["combo"], out["look"] = combo, look
    cells = v.get("cells") or []
    dkey = ((w.get("desire") or {}).get("key") if isinstance(w.get("desire"), dict) else None)
    mine = [c for c in cells if c.get("key") == combo]
    row = next((c for c in mine if dkey and c.get("desire") == dkey), None) or (max(mine, key=lambda c: c.get("supply") or 0) if mine else None)
    out["row"] = row or {"combo": combo, "supply": 0, "demand": None, "demand_us": None, "verdict": "empty"}
    judged = [c for c in cells if c.get("supply", 0) >= 2 and c.get("demand")]
    md = statistics.median([c["demand"] for c in judged]) if judged else None
    ms = statistics.median([c["supply"] for c in judged]) if judged else None
    if row and row.get("demand") and md and ms:
        out["lane_score"] = round((row["demand"] / md) / (row["supply"] / ms), 2)
    base = (row or {}).get("demand") or 0
    same = [c for c in cells if c.get("look") == look and c.get("persona") != persona and (c.get("demand") or 0) > base]
    out["same_look"] = [{"combo": c["key"], "persona": c.get("persona"), "persona_label": c.get("persona_label"), "desire": c.get("desire"),
                         "supply": c.get("supply"), "demand": c.get("demand")} for c in sorted(same, key=lambda c: -c["demand"])[:3]]
    out["desire_row"] = next((r for d in v.get("dims") or [] if d.get("key") == "desire" for r in d.get("rows") or [] if r.get("trait") == desire), None)
    out["placed"] = True
    return out


def place_models(models: dict, v: dict) -> list:
    try:
        faces = json.loads((STATE / "model_faces.json").read_text(encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        faces = {}
    try:   # poscards-1122: her codebook picks (look_save); rows saved before Nov 22 hold words only and do not place her
        looks = json.loads((STATE / "model_looks.json").read_text(encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        looks = {}
    out = []
    for mid, m in (models or {}).items():
        if m.get("status") in ("retired", "archived"):
            continue
        w = dict(m.get("workshop") or {}, _face=faces.get(mid))   # spectrum-1112: her face score (state/model_faces.json)
        out.append({"id": mid, **place(m.get("name") or mid, w, (looks.get(mid) or {}).get("codes") or {}, v)})
    return out


# ------------------------------------------------------------------ mappos-1112: where each model sits, day by day
POS = STATE / "market_positions.json"
POS_DAYS = 180


def pos_row(m: dict) -> dict:
    """Pure. The part of a placed model that is worth remembering for a day."""
    r = m.get("row") or {}
    return {"name": m.get("name"), "placed": bool(m.get("placed")), "combo": m.get("combo"), "verdict": r.get("verdict"),
            "supply": r.get("supply"), "demand": r.get("demand"), "demand_us": r.get("demand_us"), "lane_score": m.get("lane_score"),
            "desires": [{"trait": d.get("trait"), "verdict": d.get("verdict"), "supply": d.get("supply"), "demand": d.get("demand")}
                        for d in m.get("desires_held") or []]}


def snapshot(v: dict, now: float | None = None, path=None) -> dict:
    """Write today's row (ICT day) for every model; earlier days are never rewritten. Returns the file."""
    import datetime as _dt
    path = path or POS
    t = _dt.datetime.fromtimestamp(now or time.time(), _dt.timezone(_dt.timedelta(hours=7))).date().isoformat()
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {"days": {}}
    d.setdefault("days", {})[t] = {m["id"]: pos_row(m) for m in v.get("models") or [] if m.get("id")}
    d["days"] = dict(sorted(d["days"].items())[-POS_DAYS:])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, default=str), encoding="utf-8")
    tmp.replace(path)
    return d


def _coded(combo):
    """poscards-1122: only a codebook combo ('<persona>|<face> · <build>') is shown; rows before Nov 22 held keyword combos
    (with ethnicity words) and are never served."""
    return combo if combo and "|" in str(combo) else None


def trail(pos: dict, mid: str, n: int = 30) -> list:
    """Pure. [{day, combo, supply, y}] for one model, last n days, a point only when her place changed."""
    out = []
    for day, rows in sorted((pos or {}).get("days", {}).items())[-n:]:
        r = (rows or {}).get(mid) or {}
        if not r.get("placed") or not _coded(r.get("combo")):
            continue
        pt = {"day": day, "combo": r.get("combo"), "supply": r.get("supply"), "y": r.get("demand_us") or r.get("demand")}
        if not out or (out[-1]["combo"], out[-1]["supply"], out[-1]["y"]) != (pt["combo"], pt["supply"], pt["y"]):
            out.append(pt)
    return out


def moves(pos: dict, mid: str, today: str, back: int = 7) -> list:
    """Pure. What changed for one model since the row `back` days ago (or her first row after it): plain lines, newest facts."""
    import datetime as _dt
    days = sorted((pos or {}).get("days", {}))
    if not days:
        return []
    cut = (_dt.date.fromisoformat(today) - _dt.timedelta(days=back)).isoformat()
    old_day = next((d for d in days if d >= cut and mid in (pos["days"][d] or {})), None)
    new_day = days[-1]
    if not old_day or old_day == new_day:
        return []
    a, b = pos["days"][old_day][mid], (pos["days"][new_day] or {}).get(mid) or {}
    out = []
    if _coded(a.get("combo")) != _coded(b.get("combo")):
        out.append(f"combo: {_coded(a.get('combo')) or 'not placed'} → {_coded(b.get('combo')) or 'not placed'}")
    elif a.get("verdict") != b.get("verdict") and b.get("verdict"):
        out.append(f"lane: {a.get('verdict')} → {b.get('verdict')}")
    da, db = {x["trait"]: x for x in a.get("desires") or []}, {x["trait"]: x for x in b.get("desires") or []}
    out += [f"+ desire: {k} ({db[k].get('verdict')})" for k in db if k not in da]
    out += [f"− desire: {k}" for k in da if k not in db]
    out += [f"desire {k}: {da[k].get('verdict')} → {db[k].get('verdict')}" for k in db if k in da and da[k].get("verdict") != db[k].get("verdict")]
    la, lb = a.get("lane_score"), b.get("lane_score")
    if isinstance(la, (int, float)) and isinstance(lb, (int, float)) and abs(lb - la) >= 0.1:
        out.append(f"lane score {la} → {lb}")
    return [f"since {old_day[5:]}: " + x for x in out]


# ------------------------------------------------------------------ spectrum-1112: the Facial Spectrum map + the niche grid
FMT = {"talking_head": "Talking head", "thirst_trap": "Thirst trap", "viral": "Viral", "captioned_movement": "Captioned movement"}


def spectrum(people: list) -> list:
    """Pure. One point per competitor with a face score: x = face (100 feminine-youthful .. 0 masculine-striking), y = views.
    poscards-1122: persona / look only from a counted card (codebook keys); "not read" otherwise."""
    out = []
    for p in people or []:
        if not isinstance(p.get("face"), (int, float)) or not p.get("views"):
            continue
        us = p["views"] * p["us_fit"] / 100 if isinstance(p.get("us_fit"), (int, float)) else None
        out.append({"handle": p["handle"], "face": p["face"], "views": p["views"], "us": us, "persona": p.get("persona_key") or "not read",
                    "format": FMT.get(p.get("fmt"), p.get("fmt") or "Other"), "followers": p.get("followers"), "look": p.get("look"), "hero": p.get("hero"),
                    "desire": p.get("desire")})   # rivals-1112: the desire from the competitor card (fallback when no Reel is labelled)
    return out


# ------------------------------------------------------------------ cockpit-1112: the positioning cockpit (5 panels)
import re as _re
_CL = _re.compile(r"\b(V-\d+|N?C\d+)\b", _re.I)


def cluster_id(text) -> str | None:
    m = _CL.search(str(text or ""))
    return m.group(1).upper() if m else None


def cockpit(v: dict, trends: dict, boards: dict, bank: dict, cluster_desire: dict, now=None) -> dict:
    """Pure. The 5 panels (panel 4's Test side is joined in the dashboard from the Tests report: said_vs_got)."""
    cells = v.get("cells") or []   # poscards-1122: checked cells only (market_poscards)
    proven = sorted((dict(c) for c in cells if c.get("verdict") in ("proven", "proven, saturated")),
                    key=lambda c: -(c.get("demand_us") or c.get("demand") or 0))[:5]
    dims = (trends or {}).get("dims") or {}
    def mv(dim):
        out = []
        for it in (dims.get(dim) or {}).get("items") or []:
            if it.get("enough") and (it.get("direction") in ("rising", "falling") or (it.get("direction") == "new" and (it.get("lift") or 0) >= 1)):
                out.append({"dim": dim, "label": it.get("label") or it.get("key"), "direction": it.get("direction"), "lift": it.get("lift"),
                            "prev_lift": it.get("prev_lift"), "creators": it.get("creators")})
        return sorted(out, key=lambda x: (x["direction"] not in ("rising", "new"), -(x["lift"] or 0)))
    moving = mv("desire") + mv("format")
    market = {}
    for it in (dims.get("desire") or {}).get("items") or []:
        market[it.get("label") or it.get("key")] = {"key": it.get("key"), "lift": it.get("lift"), "creators": it.get("creators"),
                                                     "direction": it.get("direction"), "enough": bool(it.get("enough"))}
    rising_fmt = [x["label"] for x in mv("format") if x["direction"] in ("rising", "new")]
    us = []
    for m in v.get("models") or []:
        r = m.get("row") or {}
        better = [{"kind": "persona", "text": f"same look, {c.get('persona_label') or c.get('persona')}: {round(c['demand'])} views, {c['supply']} creators"} for c in (m.get("same_look") or [])[:2]]
        better += [{"kind": "format", "text": f"same face + persona, {f} is rising"} for f in rising_fmt[:1]]
        us.append({"id": m.get("id"), "name": m.get("name"), "placed": m.get("placed"), "combo": m.get("combo"), "verdict": r.get("verdict"),
                   "face": m.get("face"), "face_band": m.get("face_band"), "face_src": m.get("face_src"), "lane_score": m.get("lane_score"),
                   "desires": [{"trait": d.get("trait"), "verdict": d.get("verdict")} for d in m.get("desires_held") or []],
                   "moves": m.get("moves") or [], "better": better, "fill": m.get("fill") or []})
    proposals, acct_model = [], {}
    for name, b in (boards or {}).items():
        for l in (b or {}).get("lanes") or []:
            if l.get("handle"):
                acct_model[str(l["handle"]).lower()] = name
            pk = l.get("pick") or {}
            if pk.get("source") in ("system", "strategist") and pk.get("cluster_id"):
                d = cluster_desire.get(str(pk["cluster_id"]).upper()) or pk.get("desire")
                ms = market.get(d) or {}
                proposals.append({"kind": "stage_a", "model": name, "model_id": (b.get("model") or {}).get("id") if isinstance(b.get("model"), dict) else b.get("model"),
                                  "profile_id": l.get("profile_id"), "handle": l.get("handle"), "cluster": pk["cluster_id"],
                                  "label": str(pk.get("label") or pk["cluster_id"]).split(" × ")[0][:60], "desire": d, "by": pk.get("source"),
                                  "starts": l.get("starts"), "axis": "desire", "market": ms,
                                  "alternatives": [a.get("cluster_id") for a in (l.get("alternatives") or []) if a.get("cluster_id")][:2]})
    if (bank or {}).get("proposal"):
        proposals.append({"kind": "desire_bank", "label": "Desire bank update proposed", "axis": "desire", "link": "#workshop"})
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "proven": proven, "moving": moving[:8], "market": market, "us": us,
            "proposals": proposals, "acct_model": acct_model, "cluster_desire": cluster_desire,
            "coverage": {"read": v.get("read"), "total": v.get("total"), "spectrum": len(v.get("spectrum") or [])}}


def _sample(nums: list) -> tuple:
    for n in nums or []:
        if n.get("key") == "reels":
            m = _re.search(r"(\d+)\s*of\s*(\d+)", str(n.get("text") or ""))
            if m:
                return int(m.group(1)), int(m.group(2))
    return None, None


def said_vs_got(rows: list, ck: dict) -> list:
    """Pure. Panel 4: one line per Test (Stage A / Production / repairs), market side vs our verdict. Never raw views."""
    out = []
    for r in rows or []:
        if r.get("stage") not in ("stage_a", "production", "stage_b", "usr_repair", "pvr_repair", "c2"):
            continue
        cid = cluster_id(r.get("cluster"))
        d = (ck.get("cluster_desire") or {}).get(cid) if cid else None
        ms = (ck.get("market") or {}).get(d) or {}
        got, need = _sample(r.get("nums"))
        enough_us = got is not None and need and got >= need
        enough_mkt = (ms.get("creators") or 0) >= 2 and ms.get("enough")
        proven = enough_mkt and (ms.get("lift") or 0) >= 1
        v = r.get("verdict")
        if not d:
            cls, why = "no desire yet", "this cluster is not on the desire bank"
        elif not enough_us or v == "not_yet":
            cls, why = "not enough data yet", f"{got if got is not None else 0} of {need or '?'} Reels read"
        elif not enough_mkt:
            cls, why = "not enough market data", "fewer than 2 competitors read for this desire"
        elif v == "working":
            cls, why = ("scale", "market-proven and we passed") if proven else ("edge", "we passed where the market is not proven")
        else:
            cls, why = ("execution gap", "market-proven but we failed: fix how we make it (face, Reel quality, US fit), not the desire") if proven \
                else ("drop", "market not proven and we failed")
        out.append({"test": r.get("label"), "account": r.get("account"), "model": (ck.get("acct_model") or {}).get(str(r.get("account") or "").lower()),
                    "stage": r.get("stage_label") or r.get("stage"), "cluster": cid, "desire": d, "format": r.get("format"),
                    "ours": r.get("verdict_word") or v, "sample": f"{got if got is not None else 0} of {need or '?'}",
                    "market": {"lift": ms.get("lift"), "creators": ms.get("creators"), "direction": ms.get("direction")}, "class": cls, "why": why})
    order = {"execution gap": 0, "scale": 1, "edge": 2, "drop": 3, "not enough data yet": 4, "not enough market data": 5, "no desire yet": 6}
    return sorted(out, key=lambda x: order.get(x["class"], 9))


def cockpit_live() -> dict:
    v = view()
    try:
        import market_trends as MT
        trends = MT.load()
    except Exception:  # noqa: BLE001
        trends = {}
    boards, bank, cd = {}, {}, {}
    try:
        import models as MO
        import tests_board as TB
        for mid, m in (MO.load().get("models") or {}).items():
            if m.get("status") in ("live", "launching"):
                b = TB.peek(mid)
                if b:
                    boards[m.get("name") or mid] = b
    except Exception:  # noqa: BLE001
        pass
    try:
        import market_desire as MD
        bank = MD.load().get("bank_list") or {}
        rows = MD.desire_rows()
        cd = {str(c).upper(): r.get("label") or k for k, r in rows.items() for c in (r.get("clusters_confirmed") or [])}
    except Exception:  # noqa: BLE001
        pass
    return cockpit(v, trends, boards, bank, cd)


def cockpit_write(path=None) -> dict:
    path = path or (STATE / "market_cockpit.json")
    ck = cockpit_live()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ck, default=str), encoding="utf-8")
    tmp.replace(path)
    return ck


# ------------------------------------------------------------------ plans-1112: saved battle-map dots
PLANS = STATE / "positioning_plans.json"
PLANS_MAX = 40


def plans_load(path=None) -> dict:
    try:
        return json.loads((path or PLANS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"plans": []}


def plan_clean(body: dict) -> dict:
    """Pure. Validates one plan from the page. Raises ValueError with a plain reason."""
    name = str(body.get("name") or "").strip()[:40]
    if len(name) < 2:
        raise ValueError("Give the plan a short name.")
    try:
        face = int(round(float(body.get("face"))))
        y = float(body.get("y"))
    except (TypeError, ValueError):
        raise ValueError("The plan has no place on the map.") from None
    if not 0 <= face <= 100 or not 0 < y < 1e9:
        raise ValueError("The plan is off the map.")
    t = lambda k, n=80: str(body.get(k) or "").strip()[:n]
    return {"name": name, "model": t("model", 12) or "new", "face": face, "y": round(y), "look": t("look"), "persona": t("persona"),
            "format": t("format", 40), "note": t("note", 200)}


def plan_save(person: str | None, body: dict, path=None, now: str | None = None) -> dict:
    if person not in ("Vincent", "Elle"):
        raise PermissionError("Only Vincent or Elle save a plan.")
    import uuid
    path = path or PLANS
    d = plans_load(path)
    act = str(body.get("action") or "add")
    if act == "to_draft":   # todraft-1112: a live model's plan goes to the positioning steps (the Strategist drafts POS-02)
        pl = next((x for x in d["plans"] if x.get("id") == body.get("id")), None)
        if not pl:
            raise ValueError("That plan is not there any more.")
        if pl.get("model") in (None, "", "new"):
            raise ValueError("A new-model plan goes to Craft, not to a position draft.")
        if pl.get("status") != "drafting":
            pl.update(status="drafting", draft_by=person, draft_at=now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            try:
                card = (body.get("_card") or __import__("auto_verdict")._card)
                card("custom", "strategist", f"Draft a new position version from {person}'s battle-map plan: {pl['name']}"[:200],
                     f"{person} saved a plan on the Positioning studio's battle map for model {pl['model']} and asked for a position draft. "
                     f"Keep her face and body (never changed). Change: persona -> {pl.get('persona') or '?'}; format -> {pl.get('format') or '?'}. "
                     f"Draft POS-02 with your tool (2-6 clusters that say this persona + a hypothesis + bio / grid / Stories); Vincent decides in "
                     f"Versions. One axis at a time: the persona; clusters follow it.", "", f"plan2pos-{pl['id']}", True, links_ok=False)
            except Exception:  # noqa: BLE001  the plan is marked either way; the Versions view shows it
                pl["card_error"] = True
    elif act == "delete":
        before = len(d["plans"])
        d["plans"] = [x for x in d["plans"] if x.get("id") != body.get("id")]
        if len(d["plans"]) == before:
            raise ValueError("That plan is not there any more.")
    else:
        if len(d["plans"]) >= PLANS_MAX:
            raise ValueError(f"{PLANS_MAX} plans already: delete an old one first.")
        d["plans"].append({"id": uuid.uuid4().hex[:8], **plan_clean(body), "by": person,
                           "at": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(path)
    return {"ok": True, "plans": d["plans"]}


# ------------------------------------------------------------------ look-1112: her description from the Battle map
LOOKS = STATE / "model_looks.json"


LOOK_DIMS = ("persona", "face", "build", "chest")
LOOK_OPTIONAL = ("hair_colour", "hair_length")
LOOK_NEVER = ("ethnicity", "race", "nationality", "age", "age_look")


def look_clean(body: dict) -> dict:
    """poscards-1122 Task 8 (write point). Pure. Her picks as CODEBOOK keys: persona, face, build, chest (+ hair_colour,
    hair_length optional). Ethnicity / race / nationality / age are refused, never stored. Raises ValueError (PC.Refused)."""
    import positioning_codebook as PC
    body = body or {}
    bad = [k for k in LOOK_NEVER if k in body]
    if bad:
        raise PC.Refused(f"{', '.join(bad)} refused: ethnicity, nationality and age are never recorded. Pick persona, face, build and chest from the codebook.")
    book = PC.load()
    out = {}
    for dim in LOOK_DIMS:
        if not str(body.get(dim) or "").strip():
            raise PC.Refused(f"Pick her {dim} from the codebook (allowed: {', '.join(sorted(PC.values(book, dim)))}).")
        out[dim] = PC.check_value(book, dim, body[dim])
    for dim in LOOK_OPTIONAL:
        if str(body.get(dim) or "").strip():
            out[dim] = PC.check_value(book, dim, body[dim])
    if out["persona"] == PC.ALWAYS["persona"]:
        raise PC.Refused("Pick her persona: 'unclear' is for competitors we cannot read, not for our own model.")
    hits = PC.banned(str(body.get("words") or ""))
    if hits:
        raise PC.Refused(f"Her note holds banned word(s) {', '.join(hits)}: ethnicity, nationality and age are never recorded.")
    return out


def look_combo(codes: dict) -> str | None:
    """'<persona>|<face> · <build>' (the poscards cell key) or None when a part is unclear / cant_tell."""
    p, f, b = (codes or {}).get("persona"), (codes or {}).get("face"), (codes or {}).get("build")
    if not p or not f or not b or p == "unclear" or "cant_tell" in (f, b):
        return None
    return f"{p}|{f} · {b}"


def look_save(person: str, mid: str, body: dict, path=None) -> dict:
    """Vincent / Elle pick her persona + face / build / chest from the codebook (poscards-1122: keys, never free words); the row in
    force moves to history (the map shows it as a ghost dot) and the market places her again from the new picks."""
    import models as M
    if person not in M.PEOPLE:
        raise PermissionError("Only Vincent or Elle describe a model.")
    codes = look_clean(body)
    path = path or LOOKS
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {"models": {}}
    combo = look_combo(codes)
    ms = d.setdefault("models", {})
    cur = ms.get(mid)
    hist = list((cur or {}).get("history") or [])
    if cur:
        if cur.get("codes"):
            hist.append({k: v for k, v in cur.items() if k != "history"})
        else:   # a row from before Nov 22 holds free words (incl. ethnicity): kept only as "who / when", never its words
            hist.append({"at": cur.get("at"), "by": cur.get("by"), "source": cur.get("source"), "combo": None, "words_dropped": True})
    hist = [h if h.get("codes") or h.get("words_dropped") else {"at": h.get("at"), "by": h.get("by"), "source": h.get("source"),
                                                                "combo": None, "words_dropped": True} for h in hist]
    note = str(body.get("words") or "").strip()[:300]
    ms[mid] = {"codes": codes, "combo": combo, "by": person, "words": note,
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": "Battle map codebook picks", "history": hist[-10:]}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    _MEMO.clear()
    return {"ok": True, "combo": combo, "codes": codes, "history": [h.get("combo") for h in hist[-10:] if h.get("combo")]}


def look_history(mid: str, path=None) -> list:
    """Her earlier codebook picks (rows of words from before Nov 22 are not shown: they could hold ethnicity words)."""
    try:
        d = json.loads((path or LOOKS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cur = (d.get("models") or {}).get(mid) or {}
    out = []
    for h in cur.get("history") or []:
        c = h.get("combo") if h.get("codes") else None
        if c:
            out.append({"combo": c, "at": h.get("at"), "by": h.get("by")})
    return out


if __name__ == "__main__":
    import sys
    sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
    print(json.dumps(view(), indent=1, default=str)[:4000])
