"""market_space (Market Machine Plan 1, Task 6; Vincent Nov 26: "no boxes, think of a new one if needed and merge any similar one
like how we do with cluster", "macro thinking not micro").

The measured market map. Reels (kind="reel") and watched creators (kind="creator") are placed by their fingerprints
(core/fingerprints) and grouped by distance at two zoom levels: fine (a style) and family (fine groups grouped again).
  birth   a group is LIVE only at the birth bar: Reels = upstream_switches.birth_bar((3, 2)) (R-CLUSTER-BIRTH: 5 Reels / 3 creators
          once live); creators = 3 creators. Smaller groups are "forming".
  ids     stable between rebuilds by member overlap with the previous map (state/market_space.json.prev).
  merge   two previous groups whose members now mostly sit in one group -> one group; the older id stays, the other is an alias.
  split   a previous group whose members now sit in two groups -> the bigger part keeps the id, the other gets a new one.
  names   follow the id (set by the Analyst or Vincent; Task 7). Vincent's name is never overwritten by a bot.
SHADOW: nothing outside core/market_space_report reads this while the market_space switch is off (upstream_switches).
Owner of state/market_space.json (+ .prev) and state/market_space.npz (centroids). Runs from .venv-embed (scikit-learn).
"""
from __future__ import annotations

import json
import os
import shutil
from collections import Counter
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
T_FINE, T_FAMILY = 0.40, 0.40     # tuned Nov 26 on 2,051 live Reels: 0.40 -> 32 live groups (5 Reels / 3 creators) covering 34%, biggest 151; 0.25 split C2/C5 into 1,600 crumbs; family 0.40 on centroids -> 23 desire families, largest 15% (0.55 made one family of 878 Reels) (MEASURED)
T_LOOK_FINE, T_LOOK_FAMILY = 0.10, 0.15   # tuned Nov 26 on 49 creators: 0.10 -> 6 live look groups covering 37, largest 11; 0.06 crumbled, 0.20 made one group of 36 (MEASURED)
T_CREATOR_FINE, T_CREATOR_FAMILY = 0.15, 0.22   # creator vectors are averages, so they sit closer (MEASURED Nov 26: median pair 0.225); provisional until profiles + person crops (Plan 4)
OVERLAP = 0.5                     # a previous group "lives on" in a new one holding >= half its members (GUESS)
CREATOR_BIRTH = 3                 # a persona group is live at 3+ creators (codebook auto_min_creators)
VECTORS_HOOK = None               # tests: fn(kind) -> (ids, matrix[n, d], {id: creator})


def is_on() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("market_space"))
    except Exception:  # noqa: BLE001
        return False


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _combine(img, txt) -> np.ndarray | None:
    parts = [np.asarray(x, dtype=np.float32) for x in (img, txt) if x is not None]
    if not parts:
        return None
    di = len(img) if img is not None else 512
    dt = len(txt) if txt is not None else 384
    v = np.concatenate([np.asarray(img, np.float32) if img is not None else np.zeros(di, np.float32),
                        np.asarray(txt, np.float32) if txt is not None else np.zeros(dt, np.float32)])
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else None


def both_halves_only() -> bool:
    """AUDIT_ENG fix 2 (Nov 30) setting: state/upstream.json settings.market_map_both_halves (absent = off = the map as before).
    On: only Reels with BOTH a picture and a text fingerprint enter the Reel map, so Reels never group by which half is missing
    (_combine fills a missing half with zeros). Off: report only (the build stores the input mix in reel.inputs)."""
    d = _read(STATE / "upstream.json", {}) or {}
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get("market_map_both_halves") is True


def _halves(v: dict) -> str | None:
    img, txt = (v or {}).get("img") is not None, (v or {}).get("txt") is not None
    return "both" if img and txt else "pictures_only" if img else "text_only" if txt else None


LAST_INPUTS: dict = {}   # the last vectors("reel") input mix, stored on the build as reel.inputs


def _reel_rows(store_vec: dict, reels: dict, both_only: bool):
    """Pure. (ids, rows, creators, inputs) for the Reel map. inputs = {both, pictures_only, text_only, kept_out, both_halves_only}:
    kept_out = Reels with one half only that were kept off the map (0 while the setting is off)."""
    ids, rows, cr = [], [], {}
    inputs = {"both": 0, "pictures_only": 0, "text_only": 0, "kept_out": 0, "both_halves_only": bool(both_only)}
    for code, v in store_vec.items():
        if code not in reels:
            continue
        h = _halves(v)
        if h is None:
            continue
        inputs[h] += 1
        if both_only and h != "both":
            inputs["kept_out"] += 1
            continue
        c = _combine(v.get("img"), v.get("txt"))
        if c is not None:
            ids.append(code); rows.append(c); cr[code] = str(reels[code].get("creator") or "").lower()
    return ids, rows, cr, inputs


def vectors(kind: str):
    """(ids, matrix, creators) for the map: Reels with any fingerprint (both halves only when the setting is on), or watched creators
    with a creator vector."""
    if VECTORS_HOOK:
        return VECTORS_HOOK(kind)
    import fingerprints as FP
    src = FP._sources(fresh=True)
    reels = src["sourcing"].get("reels") or {}
    ids, rows, cr = [], [], {}
    if kind == "look":   # Plan 4: allowed look traits only (core/looks), one vector per watched creator
        import looks as LK
        for h, r in (src["sourcing"].get("handles") or {}).items():
            if (r or {}).get("removed_at"):
                continue
            v = LK.creator_vector(h)
            if v is not None:
                ids.append(h); rows.append(np.asarray(v, np.float32)); cr[h] = h
    elif kind == "reel":
        st = FP._load_store()["vec"]
        ids, rows, cr, inp = _reel_rows(st, reels, both_halves_only())
        LAST_INPUTS.clear(); LAST_INPUTS.update(inp)
    else:
        FP._STORE_MEMO.clear()
        for h, r in (src["sourcing"].get("handles") or {}).items():
            if (r or {}).get("removed_at"):
                continue
            cv = FP.creator_vector(h)
            c = _combine(cv.get("img"), cv.get("txt")) if cv else None
            if c is not None:
                ids.append(h); rows.append(c); cr[h] = h
    if not rows:
        return [], np.zeros((0, 1), np.float32), {}
    d = max(len(r) for r in rows)
    m = np.stack([np.pad(r, (0, d - len(r))) for r in rows])
    return ids, m, cr


def _group(m: np.ndarray, t: float) -> np.ndarray:
    if len(m) == 0:
        return np.zeros(0, dtype=int)
    if len(m) == 1:
        return np.zeros(1, dtype=int)
    from sklearn.cluster import AgglomerativeClustering
    return AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average", distance_threshold=t).fit_predict(m)


def _unit_rows(m):
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


def _match(new: dict, prev: dict, prefix: str, counter: dict, events: list, now: str) -> dict:
    """new: {tmp_key: members(set)}; prev: {gid: row}. Returns {gid: {members, aliases, born_at, name...}} with stable ids."""
    prev_sets = {g: set(r.get("members") or []) for g, r in prev.items()}
    claims: dict = {}   # prev gid -> [(overlap, tmp)]
    assign: dict = {}
    for k, mem in new.items():
        contained = [g for g, s in prev_sets.items() if s and len(s & mem) / len(s) >= OVERLAP]
        if len(contained) >= 2:
            keep = min(contained, key=lambda g: (prev[g].get("born_at") or "", g))
            assign[k] = (keep, [g for g in contained if g != keep])
            events.append({"type": "merged", "into": keep, "from": sorted(g for g in contained if g != keep), "at": now})
            continue
        best = contained[0] if contained else None
        if best is None:
            js = [(len(s & mem) / len(s | mem), g) for g, s in prev_sets.items() if s]
            js = [x for x in js if x[0] >= OVERLAP]
            best = max(js)[1] if js else None
        if best is not None:
            claims.setdefault(best, []).append((len(prev_sets[best] & mem), k))
        assign[k] = (best, [])
    for g, cl in claims.items():
        if len(cl) > 1:
            cl.sort(reverse=True)
            for _, k in cl[1:]:
                assign[k] = (None, [])
            events.append({"type": "split", "from": g, "at": now, "parts": len(cl)})
    out = {}
    for k, mem in new.items():
        gid, aliases = assign[k]
        if gid is None or gid in out:
            counter["n"] += 1
            gid = f"{prefix}{counter['n']}"
        old = prev.get(gid) or {}
        al = sorted(set(old.get("aliases") or []) | set(aliases) | {a2 for a in aliases for a2 in (prev.get(a) or {}).get("aliases") or []})
        out[gid] = {"members": sorted(mem), "aliases": al, "born_at": old.get("born_at") or now, "name": old.get("name"),
                    "name_by": old.get("name_by"), "premise": old.get("premise"), "prev_status": old.get("status")}
        for a in aliases:   # a merged group's name survives on the keeper when the keeper has none
            if not out[gid]["name"] and (prev.get(a) or {}).get("name"):
                out[gid].update(name=prev[a]["name"], name_by=prev[a].get("name_by"))
    return out


def build(kind: str = "reel", now: str | None = None) -> dict:
    now = now or _now_iso()
    ids, m, cr = vectors(kind)
    doc = _read(STATE / "market_space.json", {}) or {}
    prev_all = (doc.get(kind) or {}).get("groups") or {}
    counter = {"n": int((doc.get(kind) or {}).get("counter") or 0)}
    events: list = []
    if len(ids) == 0:
        res = {"groups": {}, "events": [{"type": "faded", "gid": g, "at": now} for g, r in prev_all.items() if r.get("status") == "live"],
               "at": now, "counter": counter["n"]}
        _save(kind, res, {})
        return res
    m = _unit_rows(np.asarray(m, dtype=np.float32))
    t_fine, t_fam = {"reel": (T_FINE, T_FAMILY), "look": (T_LOOK_FINE, T_LOOK_FAMILY)}.get(kind, (T_CREATOR_FINE, T_CREATOR_FAMILY))
    lab = _group(m, t_fine)
    fine_new = {}
    for i, l in enumerate(lab):
        fine_new.setdefault(int(l), set()).add(ids[i])
    prefix = {"reel": "MR", "look": "ML"}.get(kind, "MC")
    prev_fine = {g: r for g, r in prev_all.items() if r.get("level") == "fine"}
    prev_fam = {g: r for g, r in prev_all.items() if r.get("level") == "family"}
    fine = _match(fine_new, prev_fine, prefix, counter, events, now)
    for e in events:
        e.setdefault("level", "fine")
    idx = {c: i for i, c in enumerate(ids)}
    cents = {g: m[[idx[c] for c in r["members"]]].mean(axis=0) for g, r in fine.items()}
    gids = list(fine)
    flab = _group(_unit_rows(np.stack([cents[g] for g in gids])), t_fam) if gids else []
    fam_new = {}
    for g, l in zip(gids, flab):
        fam_new.setdefault(int(l), set()).update(fine[g]["members"])
    fam_ev: list = []
    fam = _match(fam_new, prev_fam, prefix + "F", counter, fam_ev, now)
    events += [dict(e, level="family") for e in fam_ev]
    mr, mh = (3, 2)
    if kind == "reel":
        try:
            import upstream_switches as US
            mr, mh = US.birth_bar((3, 2))
        except Exception:  # noqa: BLE001
            pass
    groups = {}
    for level, gs in (("fine", fine), ("family", fam)):
        for g, r in gs.items():
            creators = len({cr.get(c) for c in r["members"]} - {None, ""})
            live = (creators >= CREATOR_BIRTH) if kind in ("creator", "look") else (len(r["members"]) >= mr and creators >= mh)
            st = "live" if live else "forming"
            row = {k: v for k, v in r.items() if k != "prev_status"}
            row.update(level=level, status=st, creators=creators, size=len(r["members"]))
            if st == "live" and r.get("prev_status") != "live":
                events.append({"type": "born", "gid": g, "level": level, "at": now})
            groups[g] = row
    for g in fine:
        fam_of = next((f for f, r in fam.items() if set(fine[g]["members"]) <= set(r["members"])), None)
        groups[g]["parent"] = fam_of
    for g, r in prev_all.items():
        if r.get("status") == "live" and (g not in groups or groups[g]["status"] != "live") and \
                not any(g in (groups.get(x) or {}).get("aliases", []) for x in groups):
            events.append({"type": "faded", "gid": g, "at": now})
    tuning = {}   # plan1 T8: how many fine groups (size >= 3) each distance setting gives, for the shadow report
    for t in {"reel": (0.35, 0.40, 0.45), "look": (0.08, 0.10, 0.12)}.get(kind, (0.12, 0.15, 0.20)):
        lt = lab if t == t_fine else _group(m, t)
        tuning[str(t)] = sum(1 for v in Counter(int(x) for x in lt).values() if v >= 3)
    res = {"groups": groups, "events": events, "at": now, "counter": counter["n"], "tuning": tuning}
    if kind == "reel" and LAST_INPUTS and not VECTORS_HOOK:
        res["inputs"] = dict(LAST_INPUTS)   # AUDIT_ENG fix 2: the input mix behind this map (kept_out = one-half Reels kept off)
    _save(kind, res, {g: cents[g] for g in fine})
    return res


def _save(kind: str, res: dict, cents: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    p = STATE / "market_space.json"
    doc = _read(p, {}) or {}
    if p.exists():
        shutil.copy(p, str(p) + ".prev")
    doc[kind] = res
    doc["schema"] = "market-space.v1"
    fd, tmp = tempfile.mkstemp(prefix=".ms-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)
    if cents:
        fd, tmp = tempfile.mkstemp(prefix=".msc-", suffix=".npz", dir=str(STATE))
        os.close(fd)
        np.savez(tmp, ids=np.array(list(cents)), c=np.stack(list(cents.values())))
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATE / f"market_space_{kind}.npz")


def load(kind: str = "reel") -> dict:
    return ((_read(STATE / "market_space.json", {}) or {}).get(kind) or {"groups": {}, "events": []})


# ------------------------------------------------------------------ names (plan1 T7 ruling: draft names now; Analyst naming in Plan 4)
TEXT_HOOK = None   # tests: fn(code) -> text
_STOP = set("""a an the and or but of to in on at for with from by as is are was were be been being it its this that these those she
her he his him they them their you your i me my we our us who what when where how not no so very just then than there here up down out
over about into after before again more most some any all both each few other such only own same too can will would should could do
does did has have had having one two three day while also like get gets got make makes made""".split())


def _text(code: str) -> str:
    if TEXT_HOOK:
        return TEXT_HOOK(code) or ""
    try:
        import fingerprints as FP
        return FP.reel_inputs(code).get("text") or ""
    except Exception:  # noqa: BLE001
        return ""


def _words(members: list, kind: str):
    import re
    from collections import Counter
    words = Counter()
    for c in members[:60]:
        t = _text(c) if kind == "reel" else " ".join(_text(x) for x in _creator_codes(c)[:10])
        words.update(w for w in re.findall(r"[a-z]{3,}", t.lower()) if w not in _STOP)
    return words


def _draft(members: list, kind: str, df=None, n_groups: int = 1) -> str | None:
    """The 3 words that set this group apart: count in the group x log(groups / groups using the word), so words every group
    shares ("woman", "camera") drop out (Nov 26: plain counts gave "woman · camera · looking" everywhere)."""
    import math
    words = _words(members, kind)
    if not words:
        return None
    df = df or {}
    score = {w: n * (math.log((1 + n_groups) / (1 + df.get(w, 0))) + 1.0) for w, n in words.items()}   # smoothed idf
    top = [w for w, v in sorted(score.items(), key=lambda t: (-t[1], t[0])) if v > 0][:3]
    return " · ".join(top) if top else None


def _creator_codes(handle: str) -> list:
    try:
        import fingerprints as FP
        reels = FP._sources().get("sourcing", {}).get("reels") or {}
        return [c for c, r in reels.items() if str((r or {}).get("creator") or "").lower() == handle]
    except Exception:  # noqa: BLE001
        return []


def draft_names(kind: str = "reel", refresh: bool = False) -> int:
    """Give every LIVE group with no name a plain draft name from what sets its members apart (name_by="draft"). refresh=True
    also redoes earlier drafts. Never touches a name a person or bot set."""
    from collections import Counter
    p = STATE / "market_space.json"
    doc = _read(p, {}) or {}
    groups = (doc.get(kind) or {}).get("groups") or {}
    live = {g: r for g, r in groups.items() if r.get("status") == "live"}
    bags = {g: _words(r.get("members") or [], kind) for g, r in live.items()}
    df, nlev = {}, Counter(r.get("level") for r in live.values())   # words are compared within one zoom level
    for g, b in bags.items():
        lv = live[g].get("level")
        for w in b:
            df.setdefault(lv, Counter())[w] += 1
    n = 0
    for g, r in live.items():
        if r.get("name") and not (refresh and r.get("name_by") == "draft"):
            continue
        if kind == "look":   # a look group is named by its members' top trait values, never by words
            import looks as LK
            vals = [LK.creator_look(h) for h in r.get("members") or []]
            m = LK._mean([v["look"] for v in vals if v])
            nm = LK.look_name({"top": LK._top(m)}) if m else None
        else:
            nm = _draft(r.get("members") or [], kind, df.get(r.get("level")) or {}, nlev[r.get("level")])
        if nm and nm != r.get("name"):
            r.update(name=nm, name_by="draft")
            n += 1
    if n:
        _write_doc(doc)
    return n


def save_name(kind: str, gid: str, name: str, by: str) -> dict:
    """Rename a group. Vincent's name always wins: anyone else is refused on a group Vincent named."""
    doc = _read(STATE / "market_space.json", {}) or {}
    groups = (doc.get(kind) or {}).get("groups") or {}
    if gid not in groups:
        raise KeyError(f"no {kind} group {gid}")
    r = groups[gid]
    if r.get("name_by") == "Vincent" and by != "Vincent":
        raise PermissionError("Vincent named this group; only Vincent can rename it")
    r.update(name=str(name).strip()[:80], name_by=by)
    _write_doc(doc)
    return r


def _write_doc(doc: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".ms-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "market_space.json")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        out = {k: build(k) for k in ("reel", "creator")}
        print(json.dumps({k: {"groups": len(v["groups"]), "live": sum(1 for g in v["groups"].values() if g["status"] == "live"),
                              "events": len(v["events"])} for k, v in out.items()}))
