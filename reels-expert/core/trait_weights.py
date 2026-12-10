"""trait_weights (Market Machine Plan 5): which look traits show up more in outliers than in the other Reels.

Per live content group (fine) and for the whole market: for each allowed look trait value (core/looks: face, build, chest, hair colour,
hair length, outfit; never ethnicity, nationality or age), share among outliers (x >= 3) vs share among the others; ratio = outlier
share / other share (+ both n). Nothing under 10 outliers or 10 other Reels. A lift is a LEAD for a one-variable test, never proof (R-PERSONA-TEST
decides with US share held). One owner of state/trait_weights.json. Vincent only.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
OUTLIER, MIN_OUTLIERS, MIN_OTHERS, MIN_RATIO = 3.0, 10, 10, 1.5
REELS_HOOK = TOPS_HOOK = None   # tests
NEVER = ("ethnic", "ethnicity", "nationality", "age")   # ap1128: fixed traits that are never reported as a lift (the rule above)


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _tops() -> dict:
    if TOPS_HOOK:
        return TOPS_HOOK()
    rows = (_read(ROOT / "state" / "fingerprints" / "looks.json", {}) or {}).get("reels") or {}
    out = {}
    for c, r in rows.items():
        lk = (r or {}).get("look")
        if lk:
            out[c] = {dim: max(v, key=v.get) for dim, v in lk.items()}
    return out


def lifts(codes: list, reels: dict, tops: dict) -> dict:
    rows = [(c, reels.get(c) or {}) for c in codes if c in tops and (reels.get(c) or {}).get("x") is not None]
    outl = [c for c, r in rows if float(r["x"]) >= OUTLIER]
    other = [c for c, r in rows if float(r["x"]) < OUTLIER]
    if len(outl) < MIN_OUTLIERS or len(other) < MIN_OTHERS:   # a lift against a handful of Reels means nothing
        return {"outliers_n": len(outl), "others_n": len(other), "traits": []}
    traits = []
    # ap1128 Task 0.5: the trait list is the union over every row (old look rows have no `ethnic`: KeyError every night since Nov 27)
    dims = sorted({d for c in outl + other for d in (tops[c] or {})} - set(NEVER))
    for dim in dims:
        for val in sorted({tops[c].get(dim) for c in outl} - {None}, key=str):
            so = sum(1 for c in outl if tops[c].get(dim) == val) / len(outl)
            sx = sum(1 for c in other if tops[c].get(dim) == val) / len(other)
            ratio = round(so / sx, 2) if sx else None   # None = seen only in outliers (shown as "outliers only")
            if (ratio is None and so >= 0.3) or (ratio is not None and ratio >= MIN_RATIO and so >= 0.2):
                traits.append({"trait": dim, "value": val, "outlier_share": round(so, 2), "other_share": round(sx, 2),
                               "ratio": ratio if ratio is not None else 99.0, "outliers_n": len(outl), "others_n": len(other)})
    traits.sort(key=lambda t: -t["ratio"])
    return {"outliers_n": len(outl), "others_n": len(other), "traits": traits[:8]}


def build() -> dict:
    reels = REELS_HOOK() if REELS_HOOK else ((_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {})
    tops = _tops()
    space = _read(STATE / "market_space.json", {}) or {}
    out = {"groups": {}, "market": lifts(list(reels), reels, tops)}
    for g, r in ((space.get("reel") or {}).get("groups") or {}).items():
        if r.get("level") == "fine" and r.get("status") == "live":
            res = lifts(r.get("members") or [], reels, tops)
            if res["traits"]:
                out["groups"][g] = {**res, "name": r.get("name")}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tw-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "trait_weights.json")
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        o = build()
        print(json.dumps({"groups": len(o["groups"]), "market": o["market"]["traits"][:5]}))
