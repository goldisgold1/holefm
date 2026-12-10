"""Market and growth simulator: experiments a-e.

  .venv/bin/python tests/sim_market/run.py --experiment a|b|c|d|e|sanity|all --runs N --seed S [--out DIR] [--data market_data.json]

Pure local computation: no network, no state writes, no model or API spend. Results go to --out (default /tmp/mkt_sim, copied to
/root/ap1129/MKT by the operator). At most 2 worker processes.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E      # noqa: E402
import policy as P      # noqa: E402
import portfolio as PF  # noqa: E402
import world as W       # noqa: E402

TODAY_VIEWS = 146.5      # MEASURED 30-day median views per Reel
MEAN_OVER_MEDIAN = 25598 / 36 / 143   # MEASURED capacity_check.json: 30-day views / Reels / median = 4.97
TARGET_VIEWS = 3194      # capacity_check.json views_per_reel_goal for Dec (the machine's own target)
MK = None


def _init(data):
    global MK
    MK = W.load_market(data)


def _pmf_job(args):
    seed, akw, ckw, viable, horizon = args
    a = W.assume(akw.pop("_set", "base"), **akw)
    o = E.run_pmf(seed, MK, a, E.Cfg(**ckw), viable=viable, horizon_days=horizon)
    t = o["totals"]
    return {"fit": o["fit_day"], "drop": o["drop_day"], "verdict": o["verdict_day"], "ok": o["fit_true_ok"], "phase": o["phase"],
            "looks": o["looks"], "reels": t["reels"], "credits": t["credits"], "views": t["views"], "pv": t["pv"],
            "hold": o["no_rule_hold"], "cards": o["cards"],
            "by_money": o["persona_by"] == "money" or o["fit_by"] == "money"}


def _pf_job(args):
    seed, akw, ckw, constrained, failures, horizon = args
    a = W.assume(akw.pop("_set", "base"), **akw)
    p = PF.Portfolio(seed, MK, a, E.Cfg(**ckw), constrained=constrained, failures=failures, horizon_days=horizon).run()
    return {"months": [{k: v for k, v in r.items() if k != "views_month"} for r in p.month_res],
            "reached": {str(k): v["month"] for k, v in p.reached.items()}, "scale_cards": p.scale_cards,
            "models_total": len(p.models), "dropped": len([m for m in p.models if m.dead]),
            "fit": len([m for m in p.models if m.phase == "fit"])}


def pool_map(fn, jobs, data, workers=2):
    ctx = get_context("fork")
    with ctx.Pool(workers, initializer=_init, initargs=(data,)) as pool:
        return pool.map(fn, jobs, chunksize=max(1, len(jobs) // (workers * 8)))


def q(xs, p):
    xs = [x for x in xs if x is not None]
    return float(np.percentile(xs, p)) if xs else None


def wk(d):
    return None if d is None else round(d / 7.0, 1)


# ------------------------------------------------------------------------------------------------ experiment a / b
def pmf_summary(rows_v, rows_n):
    n_v, n_n = len(rows_v), len(rows_n)
    found = [r for r in rows_v if r["fit"] is not None]
    true_found = [r for r in found if r["ok"]]
    s = {"runs_viable": n_v, "runs_nonviable": n_n,
         "find_rate": len(true_found) / n_v, "declared_fit_rate_viable": len(found) / n_v,
         "weeks_to_fit_median": wk(q([r["fit"] for r in found], 50)), "weeks_to_fit_p25": wk(q([r["fit"] for r in found], 25)),
         "weeks_to_fit_p75": wk(q([r["fit"] for r in found], 75)),
         "reels_to_fit_median": q([r["reels"] for r in found], 50), "credits_to_fit_median": q([r["credits"] for r in found], 50),
         "wrong_kill_rate": len([r for r in rows_v if r["verdict"] is not None]) / n_v,
         "viable_still_holding": len([r for r in rows_v if r["fit"] is None and r["verdict"] is None]) / n_v,
         "verdict_rate_nonviable": len([r for r in rows_n if r["verdict"] is not None]) / n_n,
         "weeks_to_verdict_median": wk(q([r["verdict"] for r in rows_n if r["verdict"] is not None], 50)),
         "reels_to_verdict_median": q([r["reels"] for r in rows_n if r["verdict"] is not None], 50),
         "credits_to_verdict_median": q([r["credits"] for r in rows_n if r["verdict"] is not None], 50),
         "wrong_keep_rate": len([r for r in rows_n if r["verdict"] is None]) / n_n,
         "false_fit_rate_nonviable": len([r for r in rows_n if r["fit"] is not None]) / n_n,
         "false_fit_nonviable_passed_by_money": len([r for r in rows_n if r["fit"] is not None and r["by_money"]]) / n_n,
         "false_fit_viable_wrong_combo": len([r for r in found if not r["ok"]]) / n_v,
         "false_fit_viable_wrong_combo_by_money": len([r for r in found if not r["ok"] and r["by_money"]]) / n_v,
         "stuck_in_clusters_nonviable": len([r for r in rows_n if r["phase"] == "clusters"]) / n_n,
         "stuck_in_persona_nonviable": len([r for r in rows_n if r["phase"] == "persona"]) / n_n}
    s["usd_to_fit_median"] = None if s["credits_to_fit_median"] is None else round(s["credits_to_fit_median"] * 0.01, 2)
    s["usd_to_verdict_median"] = None if s["credits_to_verdict_median"] is None else round(s["credits_to_verdict_median"] * 0.01, 2)
    return s


def pmf_config(runs, seed, data, akw, ckw, horizon=182):
    jv = [(seed + i, dict(akw), dict(ckw), True, horizon) for i in range(runs)]
    jn = [(seed + 100000 + i, dict(akw), dict(ckw), False, horizon) for i in range(runs)]
    rv = pool_map(_pmf_job, jv, data)
    rn = pool_map(_pmf_job, jn, data)
    return pmf_summary(rv, rn)


def exp_a(runs, seed, data):
    out = {}
    for name, akw in [("today_views", {"base_views": TODAY_VIEWS}), ("target_views", {"base_views": TARGET_VIEWS}),
                      ("today_views_plan_pace", {"base_views": TODAY_VIEWS, "factory_yield": 1.0}),
                      ("today_views_no_phone", {"base_views": TODAY_VIEWS, "phone_on": 0.0})]:
        t = time.time()
        out[name] = pmf_config(runs, seed, data, akw, {})
        out[name]["seconds"] = round(time.time() - t, 1)
        print("a", name, json.dumps(out[name]), flush=True)
    return out


SWEEP = [("now (3,000 views / half / 300 visits / 3 looks / any sub)", {}),
         ("min views 1,000", {"min_views": 1000}), ("min views 6,000", {"min_views": 6000}),
         ("clear miss under 30%", {"clear_miss_share": 0.3}), ("clear miss under 70%", {"clear_miss_share": 0.7}),
         ("hold 100 visits", {"hold_visits": 100}), ("hold 1,000 visits", {"hold_visits": 1000}),
         ("2 looks before verdict", {"n_drop": 2, "max_tries": 2}), ("4 looks before verdict", {"n_drop": 4, "max_tries": 4}),
         ("subs judged as a rate (half the target's subs per reach)", {"subs_rule": "rate"}),
         ("rate subs + hold 300 + min 1,000", {"subs_rule": "rate", "min_views": 1000}),
         ("rate subs + hold 100 + min 1,000", {"subs_rule": "rate", "min_views": 1000, "hold_visits": 100})]


def exp_b(runs, seed, data):
    out = {}
    for traffic, bv in (("today_views", TODAY_VIEWS), ("target_views", TARGET_VIEWS)):
        out[traffic] = []
        for label, ckw in SWEEP:
            s = pmf_config(runs, seed, data, {"base_views": bv}, ckw)
            s["setting"], s["cfg"] = label, ckw
            out[traffic].append(s)
            print("b", traffic, label, json.dumps({k: s[k] for k in ("find_rate", "weeks_to_fit_median", "wrong_kill_rate", "wrong_keep_rate", "false_fit_rate_nonviable")}), flush=True)
    # what 300 vs 1,000 visits costs at 240 views a Reel (analytic + the measured pace)
    out["visits_hold_weeks"] = hold_weeks()
    return out


def hold_weeks():
    """Weeks for one try to collect N profile visits on her 2 accounts (analytic): median views a Reel x the measured mean/median."""
    rows = []
    for views in (146.5, 240, TARGET_VIEWS):
        for pace_name, rpd in (("measured 30-day pace (1.2 Reels a day)", 37 / 30), ("plan pace, 2 accounts (8 a day)", 8.0)):
            for pvr in (0.006, 0.025):
                mean_v = views * MEAN_OVER_MEDIAN          # the views are medians; visits add up on the mean (MEASURED 4.97x)
                pv_week = rpd * 7 * mean_v * 0.65 * pvr
                rows.append({"views_per_reel": views, "pace": pace_name, "pv_per_reach": pvr,
                             "weeks_to_300": round(300 / pv_week, 1), "weeks_to_1000": round(1000 / pv_week, 1),
                             "weeks_to_3000_views": round(3000 / (rpd * 7 * mean_v), 1)})
    return rows


# ------------------------------------------------------------------------------------------------ experiment c / d / e
def pf_runs(runs, seed, data, akw, ckw=None, constrained=False, failures=None, horizon=364):
    jobs = [(seed + i, dict(akw), dict(ckw or {}), constrained, failures, horizon) for i in range(runs)]
    return pool_map(_pf_job, jobs, data)


def pf_summary(rows, review="all"):
    n = len(rows)
    out = {"runs": n, "levels": {}}
    for L in PF.LEVELS:
        hit = [r["reached"].get(str(L)) for r in rows]
        lv = {"p_3m": sum(1 for h in hit if h is not None and h <= 3) / n, "p_6m": sum(1 for h in hit if h is not None and h <= 6) / n,
              "p_12m": sum(1 for h in hit if h is not None and h <= 12) / n,
              "month_median_when_reached": q([h for h in hit if h is not None], 50)}
        snaps = [r["months"][h - 1] for r, h in zip(rows, hit) if h is not None]
        if not snaps:      # never reached: the state at month 12 (what limits)
            snaps, lv["snapshot"] = [r["months"][-1] for r in rows], "month 12 (level not reached)"
        else:
            lv["snapshot"] = "first month at the level"
        keys = ["models", "models_fit", "accounts", "reels_day", "finished_day", "sources_week", "credits_month", "usd_month",
                "review_h_week_all", "review_h_week_1in5", "phone_readings_day", "owner_decisions_week", "accounts_made_day"]
        lv["resources_median"] = {k: q([s[k] for s in snaps], 50) for k in keys}
        rat = {k: q([PF.ratios(s, review)[k] for s in snaps], 50) for k in ("factory", "review", "owner", "accounts", "analyst", "spend")}
        lv["need_over_capacity_median"] = rat
        over = {k: v for k, v in rat.items() if v is not None and v > 1}
        lv["binding"] = PF.CAP_NAMES[max(over, key=over.get)] if over else (PF.CAP_NAMES["traffic"] if not lv["p_12m"] else "none of the tracked resources")
        out["levels"][str(L)] = lv
    out["net_month12_median"] = q([r["months"][-1]["net"] for r in rows], 50)
    out["net_month12_p10"] = q([r["months"][-1]["net"] for r in rows], 10)
    out["net_month12_p90"] = q([r["months"][-1]["net"] for r in rows], 90)
    out["net_by_month_median"] = [q([r["months"][m]["net"] for r in rows], 50) for m in range(len(rows[0]["months"]))]
    out["net_by_month_p10"] = [q([r["months"][m]["net"] for r in rows], 10) for m in range(len(rows[0]["months"]))]
    out["net_by_month_p90"] = [q([r["months"][m]["net"] for r in rows], 90) for m in range(len(rows[0]["months"]))]
    out["models_total_median"] = q([r["models_total"] for r in rows], 50)
    out["models_dropped_median"] = q([r["dropped"] for r in rows], 50)
    out["models_fit_median"] = q([r["fit"] for r in rows], 50)
    return out


def back_calc():
    """Work backward from $200K a month through the fixed sales numbers on record (R-FUNNEL marks, R-MONEY-FIT $20 per fan,
    ASSUMPTION 40% monthly retention) to the traffic, Reels, accounts and models it needs."""
    usd_per_new_sub = 20.0 / (1 - 0.4)
    subs = 200000 / usd_per_new_sub
    taps = subs / (0.9 * 0.9 * 0.12)
    rows = []
    for pvr_name, pvr in (("today (assumed 0.6% of reach)", 0.006), ("target 2.5% of reach", 0.025)):
        for tap_name, tap in (("taps 30% (target)", 0.30),):
            pv = taps / tap
            views = pv / pvr / 0.65
            for vname, vpr in (("today 146 a Reel (median)", 146.5), ("target 3,194 a Reel (median)", 3194)):
                mean_v = vpr * MEAN_OVER_MEDIAN       # median -> mean with the MEASURED spread (30 d: mean 711 / median 143)
                reels_month = views / mean_v
                for pace_name, per_acc in (("plan 4 a day", 4.0), ("measured yield 1.24 a day", 4 * 0.31)):
                    acc = reels_month / (per_acc * 30)
                    rows.append({"pv_rate": pvr_name, "views": vname, "pace": pace_name, "subs_month": round(subs),
                                 "link_taps_month": round(taps), "profile_visits_month": round(pv), "views_month": round(views),
                                 "reels_day": round(reels_month / 30), "accounts": round(acc), "models_at_10_accounts": round(acc / 10, 1)})
    return rows


def break_even(models_list=(4, 10, 20)):
    """What must be true for $200K a month with N models x 10 accounts at the plan pace (4 a day, all published), everything else at
    base: the break-even of each input alone (analytic, means)."""
    base = {"views_mean": 146.5 * MEAN_OVER_MEDIAN, "reach": 0.65, "pvr": 0.006, "tap": 0.30, "subs_per_tap": 0.0972, "usd_sub_life": 20 / (1 - 0.4)}
    out = []
    for n in models_list:
        reels = n * 10 * 4 * 30
        net = reels * base["views_mean"] * base["reach"] * base["pvr"] * base["tap"] * base["subs_per_tap"] * base["usd_sub_life"]
        k = 200000 / net
        out.append({"models": n, "accounts": n * 10, "reels_day": n * 40, "net_at_base": round(net),
                    "views_median_needed": round(146.5 * k), "pv_per_reach_needed": round(0.006 * k, 4),
                    "subs_per_1000_visits_needed": round(1000 * 0.30 * 0.0972 * k, 1), "usd_per_sub_month_needed": round(20 * k, 1),
                    "multiplier_needed_on_the_chain": round(k, 1)})
    return out


def exp_c(runs, seed, data):
    out = {"back_calc": back_calc(), "break_even": break_even()}
    for traffic, bv in (("today_views", TODAY_VIEWS), ("target_views", TARGET_VIEWS)):
        for s in ("low", "base", "high"):
            t = time.time()
            rows = pf_runs(runs, seed, data, {"_set": s, "base_views": bv})
            out[f"{traffic}_{s}"] = pf_summary(rows)
            out[f"{traffic}_{s}"]["review_1in5"] = {L: v["need_over_capacity_median"] for L, v in pf_summary(rows, "1in5")["levels"].items()}
            out[f"{traffic}_{s}"]["seconds"] = round(time.time() - t, 1)
            print("c", traffic, s, json.dumps({L: (v["p_3m"], v["p_6m"], v["p_12m"], v["binding"]) for L, v in out[f"{traffic}_{s}"]["levels"].items()}), flush=True)
    rows = pf_runs(runs, seed, data, {"_set": "base", "base_views": TODAY_VIEWS}, constrained=True)
    out["today_views_base_factory_capped"] = pf_summary(rows)
    print("c capped", json.dumps(out["today_views_base_factory_capped"]["net_month12_median"]), flush=True)
    return out


TORNADO = [("views per Reel (median)", "base_views", 100, 1167), ("profile visits per reach", "pvr_today", 0.003, 0.012),
           ("link taps per visit", "tap_today", 0.15, 0.45), ("copy keeps source pull", "copy_beta", 0.25, 1.0),
           ("factory yield", "factory_yield", 0.036, 1.0), ("qualification pass rate", "qual_pass", 0.08, 0.5),
           ("model appeal spread", "appeal_sd", 0.35, 0.9), ("owner delay (days)", "owner_delay", 7, 1),
           ("new model launch (days)", "launch_days", 35, 14), ("US share", "us_mean", 0.2, 0.38),
           ("account bans a month", "ban_month", 0.15, 0.02), ("cluster decay (share of measured)", "_decay", 1.0, 0.0),
           ("APPENDIX sales: retention", "retention", 0.2, 0.6), ("APPENDIX sales: $ per sub", "usd_per_sub_month", 10, 40)]


def exp_d(runs, seed, data):
    base = pf_summary(pf_runs(runs, seed, data, {"_set": "base", "base_views": TODAY_VIEWS}))
    out = {"base": {"net12": base["net_month12_median"], "p200k_12m": base["levels"]["200000"]["p_12m"]}, "bars": []}
    for label, key, lo, hi in TORNADO:
        res = {}
        for side, v in (("low", lo), ("high", hi)):
            akw, ckw = {"_set": "base", "base_views": TODAY_VIEWS}, {}
            if key == "_decay":
                ckw["decay"] = v
            else:
                akw[key] = v
            s = pf_summary(pf_runs(runs, seed, data, akw, ckw))
            res[side] = {"value": v, "net12": s["net_month12_median"], "p200k_12m": s["levels"]["200000"]["p_12m"],
                         "p20k_12m": s["levels"]["20000"]["p_12m"]}
        out["bars"].append({"input": label, "key": key, **res,
                            "swing": abs((res["high"]["net12"] or 0) - (res["low"]["net12"] or 0))})
        print("d", label, json.dumps(res), flush=True)
    out["bars"].sort(key=lambda b: -b["swing"])
    out["break_even"] = break_even()
    return out


FAILS = [("control", {}), ("phone offline a week", {"phone_off": (91, 98)}), ("Google / vision cap hit (no post checks a week)", {"vision_cap": (91, 98)}),
         ("ban wave (40% of accounts)", {"ban_wave": (91, 98)}), ("credits exhausted (2 weeks)", {"credits_out": (91, 105)}),
         ("Review backlog (188 h median wait = 8 days)", {"review_backlog": (91, 99)})]


def exp_e(runs, seed, data):
    out = {}
    for traffic, akw in (("today_views_base", {"_set": "base", "base_views": TODAY_VIEWS}), ("target_views_base", {"_set": "base", "base_views": TARGET_VIEWS})):
        out[traffic] = []
        ctrl = None
        for label, f in FAILS:
            rows = pf_runs(runs, seed, data, dict(akw), failures=f)
            s = pf_summary(rows)
            r = {"failure": label, "net12_median": s["net_month12_median"], "p20k_12m": s["levels"]["20000"]["p_12m"],
                 "p200k_12m": s["levels"]["200000"]["p_12m"], "month_20k_median": s["levels"]["20000"]["month_median_when_reached"],
                 "month_200k_median": s["levels"]["200000"]["month_median_when_reached"],
                 "net_by_month_median": s["net_by_month_median"]}
            if ctrl is None:
                ctrl = r
            else:
                r["net12_loss_pct"] = round(100 * (1 - (r["net12_median"] or 0) / max(ctrl["net12_median"] or 1, 1)), 1)
                m4 = 4
                r["net_month5_loss_pct"] = round(100 * (1 - (r["net_by_month_median"][m4] or 0) / max(ctrl["net_by_month_median"][m4] or 1, 1)), 1)
                r["recovered_by_month12"] = (r["net12_median"] or 0) >= 0.95 * (ctrl["net12_median"] or 0)
            out[traffic].append(r)
            print("e", traffic, label, json.dumps({k: v for k, v in r.items() if k != "net_by_month_median"}), flush=True)
    return out


def sanity(runs, seed, data):
    """Month one from today's measured state vs the measured last 30 days (factory capped at today's measured output)."""
    rows = pf_runs(runs, seed, data, {"_set": "base", "base_views": TODAY_VIEWS}, constrained=True, horizon=35)
    m1 = [r["months"][0] for r in rows]
    jobs = [(seed + i, {"_set": "base"}, {}, True, None, 35) for i in range(min(runs, 400))]
    det = pool_map(_sanity_job, jobs, data)
    return {"runs": runs, "sim_month1": {"reels_posted_median": q([m["reels_day"] * 30 for m in m1], 50),
                                         "net_fixed_sales_median": q([m["net"] for m in m1], 50),
                                         "net_fixed_sales_p10_p90": [q([m["net"] for m in m1], 10), q([m["net"] for m in m1], 90)],
                                         "median_views_per_reel": q([d["median_views"] for d in det], 50),
                                         "link_taps_per_1m_views": q([d["taps_per_1m"] for d in det], 50),
                                         "subs_median": q([d["subs"] for d in det], 50)},
            "measured_30d": {"reels_posted": 36, "median_views_per_reel": 143, "ig_link_taps_per_1m_views": 1150,
                             "ig_traced_net": 110.54, "ig_signups": 0, "net_all_nov_stacked": 1215,
                             "note": "Nov NET $1,215: $910 from one Facebook account (one whale); Instagram-traced NET 30 d $110.54; 0 Stacked signups on Instagram links"}}


def _sanity_job(args):
    seed, akw, ckw, constrained, failures, horizon = args
    a = W.assume(akw.pop("_set", "base"), **akw)
    rng = np.random.default_rng(seed)
    ids = {c["id"]: i for i, c in enumerate(MK["clusters"])}
    tr = W.draw_model(rng, MK, a, appeal=0.0, current_is_today=True)
    a.factory_yield = (37 / 30) / (2 * a.pace)          # the measured output: 37 published in 30 days, on her 2 accounts
    m = E.ModelSim(rng, MK, a, tr, E.Cfg(), n_acc=2, start_clusters=[ids["C2"], ids["C5"]])
    views = []
    orig = m._post_day

    def spy(t, cls, n_sa, live):
        before = m.totals["views"], m.totals["reels"]
        r = orig(t, cls, n_sa, live)
        k = m.totals["reels"] - before[1]
        if k:
            views.append((m.totals["views"] - before[0]) / k)
        return r
    m._post_day = spy
    for t in range(30):
        m.step(t)
    return {"median_views": float(np.median(m.base_hist)) if m.base_hist else None,
            "taps_per_1m": m.totals["taps"] / max(m.totals["views"], 1) * 1e6, "subs": m.totals["subs"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default="a", choices=list("abcde") + ["sanity", "all"])
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1129)
    ap.add_argument("--out", default="/tmp/mkt_sim")
    ap.add_argument("--data", default="/tmp/mkt_sim/market_data.json")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    exps = ["sanity", "a", "b", "c", "d", "e"] if a.experiment == "all" else [a.experiment]
    fns = {"a": exp_a, "b": exp_b, "c": exp_c, "d": exp_d, "e": exp_e, "sanity": sanity}
    for x in exps:
        t = time.time()
        res = fns[x](a.runs, a.seed, a.data)
        res = {"experiment": x, "runs_per_config": a.runs, "seed": a.seed, "seconds": round(time.time() - t, 1),
               "rules": P.RULES_TABLE, "real_lines": {"us": P.US_LINES, "kpi": P.KPI_CFG, "profile": P.PROFILE_TH, "prod": P.PROD_TH},
               "result": res}
        (out / f"results_{x}.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
        print("done", x, res["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
