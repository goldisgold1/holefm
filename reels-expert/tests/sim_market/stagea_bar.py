"""ap1129 STG: market-simulator experiment "stagea_bar": today's Stage A rule vs the per-model bar (R-STAGEA-LIFT draft).

  nice -n 15 .venv/bin/python tests/sim_market/stagea_bar.py --runs N --out FILE [--seed S] [--workers 2] [--weeks 26]

A clusters-only world: one model, 2 qualified accounts, the market's real clusters (world.load_market), her hidden fit per cluster
(world.draw_model), our measured spread, the R-PACE pace at the measured factory yield, and the engine's own views formula (engine.py
_post_day, same terms). No persona or profile steps: this isolates Stage A and the slots. Pure local computation, no state writes.

Policy per row (policy.py):
  today      R-STAGEA re-stated (policy.stage_a_verdict: median views >= the account baseline, US gate); a pass takes a free slot;
             no Stage A opens while her 3 slots are full (R-NEXT-CLUSTER "fewer than 3").
  bar xF     today's verdict AND lift >= F x her best running cluster's CURRENT lift (last 6 Reels), policy.stage_a_lift_verdict; first
             cluster (nothing running with a lift) = today; a pass with her slots full replaces her weakest running cluster (lowest
             current lift; benched, not failed). 'challenge' = a Stage A also opens while her slots are full (the owner's replace
             design needs it); 'no challenge' = R-NEXT-CLUSTER's opening rule as today.
Truth (what the policy cannot see): a cluster's true quality for her = copy_beta x its market mean log pull + her fit + its fade at t.
Metrics: passes; a pass that is truly worse than her best / weakest running cluster; a fail of a cluster truly at least as good as her
best running one; weeks to 3 slots; weeks to 3 GOOD slots (each in the true top third of the clusters at that time); her portfolio
at the end as a share of the best 3 possible (true views a Reel); Stage A batches spent.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E   # noqa: E402
import policy as P   # noqa: E402
import world as W    # noqa: E402

SLOTS = 3
MK = None


def _q(ms, mk, c, t):
    """True expected log views (up to the shared constant) of cluster c for her at day t."""
    return ms.a.copy_beta * float(mk["clusters"][c]["logx"].mean()) + float(ms.tr.fit[c]) + max(float(ms.slope[c]) * t / 30.0, -1.0)


def _views(ms, mk, rng, cls, t):
    """engine.ModelSim._post_day's views line, verbatim terms (grow = 0 in the base set)."""
    cls = np.asarray(cls, dtype=np.int64)
    off, nb = mk["_off"], mk["_n"]
    lx = mk["_bank"][off[cls] + (rng.random(len(cls)) * nb[cls]).astype(np.int64)]
    age_m = t / 30.0
    grow = math.log1p(ms.a.views_growth_month) * min(age_m, 12)
    lv = ms.log_base + ms.a.copy_beta * lx + ms.tr.fit[cls] + rng.normal(0, ms.resid, size=len(cls)) + \
        np.maximum(ms.slope[cls] * age_m, -1.0) + grow
    return np.exp(lv)


def run_one(seed, mk, a, mode, factor=None, challenge=True, horizon=182):
    rng = np.random.default_rng(seed)
    tr = W.draw_model(rng, mk, a)
    ms = E.ModelSim(rng, mk, a, tr, E.Cfg(), n_acc=2)
    nC = len(mk["clusters"])
    acc_u = list(ms.acc_u)
    # the account baseline: the engine's rolling median of her last 30 Reels, seeded with 6 Qualification Reels (random clusters)
    base_hist = list(_views(ms, mk, rng, rng.integers(0, nC, size=6), 0))
    prod, prod_reels = [], {}
    tried, sa = set(), None
    ev = {"passes": 0, "fails": 0, "noresult": 0, "batches": 0, "worse_best": 0, "worse_weak": 0, "worse_replaced": 0,
          "refused_good": 0, "judged_with_running": 0, "fails_with_running": 0, "passes_with_running": 0, "replaced": 0}
    t_full = t_good = None
    for t in range(horizon):
        if t % 7 == 0:
            ms.uses += ms.weekly_uses
        n = int(rng.poisson(a.pace * a.factory_yield * 2))
        # open a Stage A
        if sa is None and (len(prod) < SLOTS or (mode == "bar" and challenge)):
            nxt = next((c for c in ms.rank if c not in tried and c not in prod and ms.uses[c] >= P.STAGEA_REELS), None)
            if nxt is not None:
                tried.add(nxt)
                sa = {"c": nxt, "views": [], "us_n": 0.0, "us_d": 0.0, "last": None, "accs": set()}
        n_sa = min(n, P.STAGEA_REELS - len(sa["views"])) if sa else 0
        cls = [sa["c"]] * n_sa if n_sa else []
        if prod and n - n_sa > 0:
            cls += list(np.asarray(prod)[rng.integers(0, len(prod), size=n - n_sa)])
        cls = [c for c in cls if ms.uses[c] >= 1]
        if cls:
            for c in cls:
                ms.uses[c] -= 1
            v = _views(ms, mk, rng, cls, t)
            accs = rng.integers(0, len(acc_u), size=len(cls))
            reach = np.maximum(1, np.round(v * a.reach_per_view)).astype(np.int64)
            us_n = rng.binomial(reach, np.asarray(acc_u)[accs])
            base_hist = (base_hist + v.tolist())[-30:]
            for j, c in enumerate(cls):
                if sa and c == sa["c"] and len(sa["views"]) < P.STAGEA_REELS:
                    sa["views"].append(float(v[j]))
                    sa["us_n"] += float(us_n[j])
                    sa["us_d"] += float(reach[j])
                    sa["accs"].add(int(accs[j]))
                    sa["last"] = t
                elif c in prod_reels:
                    prod_reels[c] = (prod_reels[c] + [float(v[j])])[-P.STAGEA_REELS:]
        for p_ in list(prod):           # a production cluster whose sources ran out leaves its slot (engine._post_day, same move)
            if ms.uses[p_] < 1:
                prod.remove(p_)
                prod_reels.pop(p_, None)
        # read the Stage A 48 h after its last Reel
        if sa and len(sa["views"]) >= P.STAGEA_REELS and t >= sa["last"] + P.STAGEA_READ_DAYS:
            ev["batches"] += 1
            base = float(np.median(base_hist))
            us = 100.0 * sa["us_n"] / sa["us_d"] if sa["us_d"] else None
            c = sa["c"]
            lifts = {p: float(np.median(prod_reels[p])) / base for p in prod if len(prod_reels.get(p) or []) >= P.STAGEA_REELS}
            bar = (factor * max(lifts.values())) if (mode == "bar" and lifts) else None
            verdict, st = P.stage_a_lift_verdict(sa["views"], base, us, bar)
            qn = _q(ms, mk, c, t)
            qs = [_q(ms, mk, p, t) for p in prod]
            if verdict in ("pass", "fail") and prod:
                ev["judged_with_running"] += 1
            if verdict == "pass":
                ev["passes"] += 1
                if prod:
                    ev["passes_with_running"] += 1
                    ev["worse_best"] += qn < max(qs)
                    ev["worse_weak"] += qn < min(qs)
                if len(prod) >= SLOTS:   # only reachable in "bar" mode with challenge
                    weak = min(prod, key=lambda p: lifts.get(p, float("inf")))
                    ev["replaced"] += 1
                    ev["worse_replaced"] += qn < _q(ms, mk, weak, t)
                    prod.remove(weak)
                    prod_reels.pop(weak, None)
                prod.append(c)
                prod_reels[c] = list(sa["views"])
                sa = None
            elif verdict == "fail":
                ev["fails"] += 1
                if prod:
                    ev["fails_with_running"] += 1
                    ev["refused_good"] += qn >= max(qs)
                sa = None
            elif st == "unknown":
                ev["noresult"] += 1
                sa = None
            else:                       # US under the line: fix the cues, run it again (engine._stage_a_tick, same move)
                for i in sa["accs"]:
                    acc_u[i] = min(0.95, acc_u[i] + a.us_fix_gain)
                sa = dict(sa, views=[], us_n=0.0, us_d=0.0, last=None, accs=set())
        # truth: slots filled / filled with good clusters
        if len(prod) >= SLOTS and t_full is None:
            t_full = t
        if len(prod) >= SLOTS and t_good is None:
            allq = sorted((_q(ms, mk, x, t) for x in range(nC)), reverse=True)
            cut = allq[max(0, nC // 3 - 1)]
            if all(_q(ms, mk, p, t) >= cut for p in prod):
                t_good = t
    T = horizon - 1
    allq = sorted((math.exp(_q(ms, mk, x, T)) for x in range(nC)), reverse=True)
    port = (sum(math.exp(_q(ms, mk, p, T)) for p in prod) / max(len(prod), 1)) / (sum(allq[:SLOTS]) / SLOTS) if prod else 0.0
    return {**ev, "t_full": t_full, "t_good": t_good, "port": port, "n_prod": len(prod)}


def _init(data):
    global MK
    MK = W.load_market(data)


def _job(args):
    seed, akw, row = args
    a = W.assume("base", **akw)
    return run_one(seed, MK, a, row["mode"], row.get("factor"), row.get("challenge", True), row.get("horizon", 182))


ROWS = [("today: median >= account baseline; no Stage A while 3 slots full", {"mode": "today"}),
        ("no bar (x0), challenge while full + replace her weakest: isolates the replace part", {"mode": "bar", "factor": 0.0, "challenge": True}),
        ("bar x1.0 (at or above her best), challenge while full", {"mode": "bar", "factor": 1.0, "challenge": True}),
        (f"bar x{P.LIFT_FACTOR:g} (the draft's words), challenge while full", {"mode": "bar", "factor": P.LIFT_FACTOR, "challenge": True}),
        (f"bar x{P.LIFT_FACTOR:g}, no Stage A while 3 slots full (R-NEXT-CLUSTER as today)",
         {"mode": "bar", "factor": P.LIFT_FACTOR, "challenge": False})]


def summarise(rs, horizon):
    n = len(rs)
    S = lambda k: sum(r[k] for r in rs)  # noqa: E731
    wk = lambda xs: (round(float(np.median(xs)) / 7, 1) if xs else None)  # noqa: E731
    full = [r["t_full"] for r in rs if r["t_full"] is not None]
    good = [r["t_good"] for r in rs if r["t_good"] is not None]
    pw = S("passes_with_running")
    fw = S("fails_with_running")
    return {"runs": n, "passes_per_run": round(S("passes") / n, 2), "batches_per_run": round(S("batches") / n, 2),
            "pass_rate": round(S("passes") / max(S("passes") + S("fails"), 1), 3),
            "worse_than_best_running_share_of_passes": round(S("worse_best") / max(pw, 1), 3),
            "worse_than_weakest_running_share_of_passes": round(S("worse_weak") / max(pw, 1), 3),
            "replacements_per_run": round(S("replaced") / n, 2),
            "replacement_truly_worse_share": round(S("worse_replaced") / max(S("replaced"), 1), 3),
            "equal_or_better_refused_share_of_fails": round(S("refused_good") / max(fw, 1), 3),
            "equal_or_better_refused_per_run": round(S("refused_good") / n, 2),
            "share_3_slots_filled": round(len(full) / n, 3), "weeks_to_3_slots_median": wk(full),
            "share_3_good_slots": round(len(good) / n, 3), "weeks_to_3_good_slots_median": wk(good),
            "portfolio_vs_best_possible_end": round(float(np.mean([r["port"] for r in rs])), 3), "horizon_weeks": horizon // 7}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=400)
    ap.add_argument("--seed", type=int, default=1129)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--weeks", type=int, default=26)
    ap.add_argument("--out", default="/tmp/stagea_bar.json")
    ap.add_argument("--data", default=W.DATA_DEFAULT)
    a = ap.parse_args()
    horizon = a.weeks * 7
    res = {"experiment": "stagea_bar", "runs_per_row": a.runs, "seed": a.seed, "weeks": a.weeks, "rows": {}}
    t0 = time.time()
    ctx = get_context("fork")
    with ctx.Pool(a.workers, initializer=_init, initargs=(a.data,)) as pool:
        for traffic, bv in (("today_views", 146.5), ("target_views", 3194.0)):
            for label, row in ROWS:
                t = time.time()
                jobs = [(a.seed + i, {"base_views": bv}, {**row, "horizon": horizon}) for i in range(a.runs)]
                rs = pool.map(_job, jobs, chunksize=max(1, a.runs // (a.workers * 8)))
                s = summarise(rs, horizon)
                s["seconds"] = round(time.time() - t, 1)
                res["rows"].setdefault(traffic, []).append({"setting": label, "cfg": row, **s})
                print(traffic, "|", label, "|", json.dumps(s), flush=True)
                Path(a.out).write_text(json.dumps(res, indent=1))
    res["seconds"] = round(time.time() - t0, 1)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print("total", res["seconds"], "s")


if __name__ == "__main__":
    main()
