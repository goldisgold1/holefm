"""market_space_report (Market Machine Plan 1, Task 8): the shadow evidence Vincent judges before the measured map is switched on.

Reads state/market_space.json (JSON only, runs in the main .venv) next to today's labels:
  clusters        each live cluster -> the fine map group holding most of its Reels + agreement % ("not measured" when none)
  duplicates      live clusters whose Reels mostly land in the same group (likely the same structure twice, e.g. NC21 / NC24)
  new_candidates  live fine groups where under 30% of members carry a cluster: candidate new clusters, size + outlier rate (x >= 3)
  personas        creator groups vs today's persona labels (positioning cards): how the 16 boxes split across measured groups
  tuning          group counts per distance setting (from the nightly build)
Vincent only: Elle never sees positioning. The only module allowed to read market_space while its switch is off.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
UNCOVERED = 0.3
DESIRE_MIN_CREATORS = 3   # a desire is a market-level want: 3+ creators (same bar as persona groups)
OUTLIER = 3.0
CLUSTER_HOOK = LIVE_HOOK = PERSONA_HOOK = X_HOOK = REEL_HOOK = NOW_HOOK = None   # tests


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ctx():
    if CLUSTER_HOOK:
        return CLUSTER_HOOK, LIVE_HOOK(), PERSONA_HOOK, X_HOOK
    import market_trends as MT
    import source_video_fit as SVF
    labels = (_read(ROOT / "state" / "reel_labels.json", {}) or {}).get("labels") or {}
    reels = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
    try:
        import market_poscards as MPC
        cards = MPC._cards_live() or {}
    except Exception:  # noqa: BLE001
        cards = {}
    pers = lambda h: ((cards.get(h) or cards.get("@" + h) or {}).get("persona") or {}).get("value")
    return (lambda c: MT.cluster_truth(c, labels.get(c))), set(SVF.judge_ids()), pers, (lambda c: (reels.get(c) or {}).get("x"))


WATCH_FULL = 150   # watch list "full enough" = GUESS


def _gate_cfg() -> dict:
    """ap1128 G1 (D4: the rule table wins): the volume gate numbers are R-BANK-GATE's, read through cluster_bank.gate_cfg (the rule's
    value once it is live, the bank's own numbers until then). No number lives here."""
    import cluster_bank as CB
    return CB.gate_cfg()


OUR_MIN_JUDGED = 3   # H32-fix: a model's own Reel results weigh a group only from this many judged Reels (never on 1 Reel)


def our_factor(proof: dict | None, model: str | None) -> float:
    """H32-fix: 0.5 + the model's own pass rate on the group (0.5 all failed .. 1.5 all passed); 1.0 under OUR_MIN_JUDGED judged
    Reels or without a model (a fail is that model's only: Vincent Nov 25, never global)."""
    t = (proof or {}).get(model) if model else None
    n = int((t or {}).get("tested") or 0)
    if n < OUR_MIN_JUDGED:
        return 1.0
    return round(0.5 + int(t.get("passed") or 0) / n, 3)


def gate_rank(cands: list, scores: dict, watched: int, cfg: dict | None = None, model: str | None = None) -> list:
    """stagea-gate-1126: the volume gate first (R-BANK-GATE: usable sources, new a week, creators), then hit rate x supply x trend;
    never hit rate alone (a 3-Reel 100% fluke must not top the list). Adds gate, why, bank_overlap_pct, supply_undercounted."""
    g = cfg or _gate_cfg()
    GATE_SOURCES, GATE_WEEK, GATE_CREATORS = int(g["usable"]), float(g["new_per_week"]), int(g["creators"])
    out = []
    for c in cands:
        s = scores.get(c.get("group")) or {}
        wk = float(s.get("weekly_supply") or 0); n = int(c.get("size") or 0); cr = int(c.get("creators") or 0)
        miss = [w for ok, w in ((n >= GATE_SOURCES, f"{n} sources (needs {GATE_SOURCES}+)"),
                                (wk >= GATE_WEEK, f"{wk:g} new a week (needs {GATE_WEEK:g}+ new a week)"),
                                (cr >= GATE_CREATORS, f"{cr} creators (needs {GATE_CREATORS}+)")) if not ok]
        trend = {"rising": 1.2, "fading": 0.8}.get(s.get("trend"), 1.0)
        reach = min(1.0, n / GATE_SOURCES) * min(1.0, wk / GATE_WEEK) * min(1.0, cr / GATE_CREATORS)
        our = s.get("our_proof")
        f = our_factor(our, model)
        out.append({**c, "gate": not miss, "why": "passes the volume gate" if not miss else "; ".join(miss),
                    "weekly_supply": wk, "trend": s.get("trend"), "bank_overlap_pct": round(100 * float(c.get("covered") or 0)),
                    "supply_undercounted": watched < WATCH_FULL, "our_proof": our, "our_factor": f,
                    "score": round((c.get("outlier_rate") or 0) * reach * trend * f, 4)})
    out.sort(key=lambda c: (not c["gate"], -c["score"], -(c.get("size") or 0)))
    return out


def report(person: str = "Vincent", model: str | None = None) -> dict:
    if person != "Vincent":
        raise PermissionError("the market map report is Vincent's (positioning)")
    cl_of, live, pers, x_of = _ctx()
    doc = _read(STATE / "market_space.json", {}) or {}
    rg = {g: r for g, r in ((doc.get("reel") or {}).get("groups") or {}).items() if r.get("level") == "fine"}
    cg = {g: r for g, r in ((doc.get("creator") or {}).get("groups") or {}).items() if r.get("level") == "fine"}
    where: dict = {}
    per_group: dict = {}
    for g, r in rg.items():
        cs = [cl_of(c) for c in r.get("members") or []]
        per_group[g] = cs
        for c in cs:
            if c:
                where.setdefault(c, Counter())[g] += 1
    clusters = []
    for c in sorted(live):
        cnt = where.get(c)
        if not cnt:
            clusters.append({"cluster": c, "group": None, "agree_pct": None, "reels": 0, "note": "not measured"})
            continue
        g, n = cnt.most_common(1)[0]
        clusters.append({"cluster": c, "group": g, "group_name": rg[g].get("name"), "agree_pct": round(100 * n / sum(cnt.values())),
                         "reels": sum(cnt.values()), "note": ""})
    homes: dict = {}
    for r in clusters:
        if r["group"]:
            homes.setdefault(r["group"], []).append(r["cluster"])
    dups = [{"group": g, "group_name": rg[g].get("name"), "clusters": sorted(cs)} for g, cs in homes.items() if len(cs) > 1]
    new = []
    for g, r in rg.items():
        mem = r.get("members") or []
        if r.get("status") != "live" or not mem:
            continue
        covered = sum(1 for c in per_group[g] if c) / len(mem)
        if covered < UNCOVERED:
            xs = [x_of(c) for c in mem]
            xs = [float(x) for x in xs if x is not None]
            new.append({"group": g, "name": r.get("name"), "size": len(mem), "creators": r.get("creators"),
                        "outlier_rate": round(sum(1 for x in xs if x >= OUTLIER) / len(xs), 2) if xs else None, "covered": covered,
                        # ap1128 G1: the live clusters whose Reels mostly land here (a group that is a cluster's home is that cluster)
                        "home_of": sorted(homes.get(g) or [])})
    sc = ((_read(STATE / "market_scores.json", {}) or {}).get("reel") or {})
    hs = (_read(STATE / "sourcing.json", {}) or {}).get("handles") or []
    new = gate_rank(new, sc, watched=len(hs), model=model)   # H32-fix: model = whose own results weigh the order
    personas = []
    for g, r in cg.items():
        labs = Counter(p for p in (pers(h) for h in r.get("members") or []) if p)
        personas.append({"group": g, "name": r.get("name"), "creators": len(r.get("members") or []), "status": r.get("status"),
                         "labels": dict(labs)})
    fam = {g: r for g, r in ((doc.get("reel") or {}).get("groups") or {}).items() if r.get("level") == "family"}
    desires, positions = _desires_positions(fam, cg)
    return {"clusters": clusters, "duplicates": dups, "new_candidates": new, "personas": personas, "desires": desires,
            "positions": positions, "tuning": (doc.get("reel") or {}).get("tuning") or {}, "at": (doc.get("reel") or {}).get("at")}


def _reel_of():
    if REEL_HOOK:
        return REEL_HOOK
    reels = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
    return lambda c: reels.get(c)


def _days_ago(iso, now_ts):
    from datetime import datetime
    try:
        return (now_ts - datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()) / 86400
    except (TypeError, ValueError):
        return None


def _desires_positions(fam: dict, cg: dict):
    """Vincent Nov 26: desires are mapped from the content (live Reel families, each with a demand score), and a position is the
    cell persona group x the desire family her Reels mostly sit in (crowding = creators in the cell). Look groups join with Plan 4."""
    from datetime import datetime, timezone
    import market_scores as SC
    reel_of = _reel_of()
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # fix1201: trends only on the weeks this week's scores found fully scraped (else "unknown", never "fading")
    basis = SC.basis(datetime.fromisoformat(now.replace("Z", "+00:00")).timestamp())
    desires, home = [], {}
    for g, r in fam.items():
        if r.get("status") != "live" or int(r.get("creators") or 0) < DESIRE_MIN_CREATORS:
            continue
        rows = [(c, reel_of(c) or {}) for c in r.get("members") or []]
        views = sum(int(x.get("views") or 0) for _, x in rows)
        xs = [float(x["x"]) for _, x in rows if x.get("x") is not None]
        orate = round(sum(1 for v in xs if v >= OUTLIER) / len(xs), 2) if xs else None
        trend = SC.trend_of([x for _, x in rows], basis)
        desires.append({"family": g, "name": r.get("name"), "reels": len(rows), "creators": r.get("creators"), "views": views,
                        "outlier_rate": orate, "trend": trend, "demand": round(views * (0.5 + (orate or 0)))})
        for c, x in rows:
            h = str(x.get("creator") or "").lower()
            if h:
                home.setdefault(h, {}).setdefault(g, [0, 0])
                home[h][g][0] += 1
                home[h][g][1] += int(x.get("views") or 0)
    desires.sort(key=lambda d: -d["demand"])
    names = {d["family"]: d["name"] for d in desires}
    cells: dict = {}
    for g, r in cg.items():
        for h in r.get("members") or []:
            fams = home.get(str(h).lower())
            if not fams:
                continue
            f = max(fams, key=lambda k: (fams[k][0], fams[k][1]))   # most of her Reels; a tie goes to the family with more views
            cells.setdefault((g, f), []).append(h)
    positions = [{"persona_group": g, "persona_name": cg[g].get("name"), "desire": f, "desire_name": names.get(f),
                  "name": f"{cg[g].get('name') or 'unnamed persona'} × {names.get(f) or 'unnamed desire'}",
                  "creators": len(hs), "members": sorted(hs)} for (g, f), hs in cells.items()]
    positions.sort(key=lambda p: (-p["creators"], p["name"]))
    return desires, positions


def write() -> dict:
    rep = report("Vincent")
    p = STATE / "market_space_report.json"
    p.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    os.chmod(p, 0o644)
    return rep


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "write":
        r = write()
        print(json.dumps({"clusters": len(r["clusters"]), "duplicates": len(r["duplicates"]), "new": len(r["new_candidates"]),
                          "persona_groups": len(r["personas"])}))
