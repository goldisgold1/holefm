"""conquest (Market Machine Plan 5): where to attack, and what the $200K path needs.

Position cell = look group x persona group x desire family (Vincent Nov 26). Each watched creator sits in one cell: her live look group,
her persona group, and the desire family her Reels are most over-represented in vs the market (lift; 2+ of her Reels). Per cell: creators, crowding (creators / all
watched), the desire's demand, outlier rate and trend (core/market_scores), our proof (None until our reads exist) and a verdict:
  attack  the desire's outlier rate >= 1.25x the market's, not fading, and the cell holds <= 2 creators (open), and the cell is not thin
  thin    fix1201 (owner Dec 1 2026): a cell resting on THIN_CREATORS creator(s) is marked thin and is never "attack" (it reads "watch";
          her own pass there does not make it "attack for her" either). Dec 1: 28 of 36 cells were one creator, the only attack cell too
  avoid   fading desire under 0.75x the market's outlier rate
  hold    4+ creators in the cell (crowded)
  watch   everything else
The cut-offs are a GUESS: our own proof (profile visits, US share, money) re-ranks the cells once it flows (Insights phone).
Money: per R-POLARIS month target, views needed = target / IG-traced money per 1M views (state/capacity_check.json) and Reels needed
at our median views per Reel. One owner of state/conquest.json. Shadow: nothing acts on it.
"""
from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
REELS_HOOK = CREATORS_HOOK = CAPACITY_HOOK = TARGETS_HOOK = NOW_HOOK = OUR_PROOF_HOOK = None   # tests
THIN_CREATORS = 1   # fix1201 (owner Dec 1 2026): a cell with this many creators or fewer is thin: never "attack"


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def month_targets() -> dict:
    if TARGETS_HOOK:
        return TARGETS_HOOK()
    out = {}
    for g in (_read(ROOT / "state" / "goals_plan.json", {}) or {}).get("goals") or []:
        gid = str((g or {}).get("id") or "")
        if gid.startswith("net-20") and len(gid) == 11 and g.get("target"):
            out[gid[4:]] = float(g["target"])
    return dict(sorted(out.items()))


def _verdict(d: dict, n: int, base: float) -> str:
    """Relative to the market's own outlier rate (Nov 26: real desires sit at 10-23% outliers; a fixed 30% bar marked nothing)."""
    orate, trend = d.get("outlier_rate") or 0, d.get("trend")
    if trend == "fading" and orate < 0.75 * base:
        return "avoid"
    if orate >= 1.25 * base and trend != "fading" and n <= 2:
        return "attack" if n > THIN_CREATORS else "watch"   # fix1201: a thin cell is never attack
    if n >= 4:
        return "hold"
    return "watch"


def _verdict_for(verdict: str, our, thin: bool = False) -> dict:
    """ap1128 6.4: {model name: verdict} for models with proof on this cell (desire or look). Her fail -> avoid FOR HER, her pass ->
    attack FOR HER, a split result keeps the global verdict. The global verdict never moves on one model's result (Vincent Nov 25)."""
    out = {}
    for name, t in (our or {}).items():
        if not isinstance(t, dict):
            continue
        ts = [x for x in (t, t.get("look")) if isinstance(x, dict) and x.get("tested")]
        p = sum(int(x.get("passed") or 0) for x in ts)
        f = sum(int(x.get("failed") or 0) for x in ts)
        if not ts:
            continue
        v = "attack" if p and not f else "avoid" if f and not p else verdict
        out[name] = verdict if (v == "attack" and thin) else v   # fix1201: a thin cell is never attack, not even for her
    return out


def build() -> dict:
    if REELS_HOOK:
        reels, creators = REELS_HOOK(), CREATORS_HOOK()
    else:
        src = _read(ROOT / "state" / "sourcing.json", {}) or {}
        reels = src.get("reels") or {}
        creators = [h for h, r in (src.get("handles") or {}).items() if not (r or {}).get("removed_at")]
    cap = CAPACITY_HOOK() if CAPACITY_HOOK else (_read(ROOT / "state" / "capacity_check.json", {}) or {})
    space = _read(STATE / "market_space.json", {}) or {}
    scores = (_read(STATE / "market_scores.json", {}) or {}).get("reel") or {}
    fam = {g: r for g, r in ((space.get("reel") or {}).get("groups") or {}).items() if r.get("level") == "family" and r.get("status") == "live"}
    dmap = _read(STATE / "desire_map.json", {}) or {}
    if dmap.get("desires"):   # Vincent Nov 26: desires = what the Reel sells (desire reads), not how it looks -> desire_map wins
        fam = {d["key"]: {"members": d["members"], "name": d["name"]} for d in dmap["desires"]}
        scores = {d["key"]: d for d in dmap["desires"]}
    fine_of = lambda kind: {h: g for g, r in ((space.get(kind) or {}).get("groups") or {}).items()
                            if r.get("level") == "fine" and r.get("status") == "live" for h in r.get("members") or []}
    look_of, persona_of = fine_of("look"), fine_of("creator")
    home: dict = {}
    for g, r in fam.items():
        for c in r.get("members") or []:
            h = str((reels.get(c) or {}).get("creator") or "").lower()
            if h:
                v = home.setdefault(h, {}).setdefault(g, [0, 0])
                v[0] += 1
                v[1] += int((reels.get(c) or {}).get("views") or 0)
    tot_members = sum(len(r.get("members") or []) for r in fam.values()) or 1
    fam_share = {g: len(r.get("members") or []) / tot_members for g, r in fam.items()}
    cells: dict = {}
    for h in creators:
        fams = home.get(h)
        if not fams:
            continue
        mine = sum(v[0] for v in fams.values())
        # her desire = the family her Reels are most over-represented in vs the market (lift), not simply the biggest family:
        # "most Reels" put every creator in the one giant family (Nov 26 live run); ties -> more of her Reels, then views
        lift = lambda k: (fams[k][0] / mine) / (fam_share.get(k) or 1e-9)
        cand = [k for k in fams if fams[k][0] >= min(2, mine)] or list(fams)
        f = max(cand, key=lambda k: (round(lift(k), 3), fams[k][0], fams[k][1]))
        cells.setdefault((look_of.get(h), persona_of.get(h), f), []).append(h)
    names = lambda kind: {g: r.get("name") for g, r in ((space.get(kind) or {}).get("groups") or {}).items()}
    ln, pn, dn = names("look"), names("creator"), names("reel")
    dn.update({g: r.get("name") for g, r in fam.items() if r.get("name")})
    _tot = [(len((fam.get(g) or {}).get("members") or []), (scores.get(g) or {}).get("outlier_rate")) for g in fam]
    _n = sum(k for k, r in _tot if r is not None)
    base = (sum(k * r for k, r in _tot if r is not None) / _n) if _n else 0.2
    out_cells = []
    for (lk, ps, de), hs in cells.items():
        d = scores.get(de) or {}
        if OUR_PROOF_HOOK:
            our = OUR_PROOF_HOOK((lk, ps, de))
        else:   # write-back-1126: our own results per model on this desire (core/our_proof.py), None until a model tested it
            try:
                import our_proof as _OP
                our = _OP.cell_proof((lk, ps, de))
            except Exception:  # noqa: BLE001
                our = None
        out_cells.append({"look": lk, "persona": ps, "desire": de, "look_name": ln.get(lk), "persona_name": pn.get(ps),
                          "desire_name": dn.get(de), "creators": sorted(hs), "crowding": round(len(hs) / len(creators), 2) if creators else None,
                          "demand": d.get("demand"), "outlier_rate": d.get("outlier_rate"), "trend": d.get("trend"),
                          "our_proof": our, "verdict": _verdict(d, len(hs), base), "thin": len(hs) <= THIN_CREATORS})
        out_cells[-1]["verdict_for"] = _verdict_for(out_cells[-1]["verdict"], our, out_cells[-1]["thin"])
    order = {"attack": 0, "watch": 1, "hold": 2, "avoid": 3}
    out_cells.sort(key=lambda c: (order[c["verdict"]], -(c["demand"] or 0)))
    # ap1128 6.4: each model with proof gets its own order of the same cells (her pass up, her fail down); the global order stays
    rank_for = {}
    for name in sorted({n for c in out_cells for n in c["verdict_for"]}):
        rk = sorted(out_cells, key=lambda c: (order[c["verdict_for"].get(name, c["verdict"])], -(c["demand"] or 0)))
        rank_for[name] = [{"look": c["look"], "persona": c["persona"], "desire": c["desire"],
                           "verdict": c["verdict_for"].get(name, c["verdict"])} for c in rk]
    per_m = float(cap.get("net_per_1m_views_traced") or 0)
    med = float(cap.get("median_views_per_reel") or 0)
    money = {}
    for mo, tgt in month_targets().items():
        vn = round(tgt / per_m * 1e6) if per_m else None
        money[mo] = {"target": tgt, "views_needed": vn, "reels_needed": round(vn / med) if vn and med else None}
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"at": now, "cells": out_cells, "money": money, "basis": {"net_per_1m_views_traced": per_m or None, "median_views_per_reel": med or None},
           "verdicts": dict(Counter(c["verdict"] for c in out_cells)), "base_outlier_rate": round(base, 3), "rank_for": rank_for,
           "thin": sum(1 for c in out_cells if c["thin"])}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".cq-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "conquest.json")
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        o = build()
        print(json.dumps({"cells": len(o["cells"]), "verdicts": o["verdicts"], "money": o["money"]}))
