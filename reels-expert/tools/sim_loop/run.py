"""sim_loop.run: the scenarios, the Monte Carlo, the requirement maths and the sensitivity screen. Writes tools/sim_loop/out/ only.

  nice -n 19 .venv/bin/python -m tools.sim_loop.run all --runs 500
  nice -n 19 .venv/bin/python -m tools.sim_loop.run one base --runs 50
  nice -n 19 .venv/bin/python -m tools.sim_loop.run tonight --runs 300     (simupdate-1202: tonight's settings, 3 scenarios)
  nice -n 19 .venv/bin/python -m tools.sim_loop.run simfix2 --runs 300     (simfix2-1202: + SIM-7 and SIM-8, split by fix)
No paid call, no wake, no post: the engine is pure Python over simulated state; the real core functions it calls are pure.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from . import engine as EN
from . import params as PR

OUT = Path(__file__).resolve().parent / "out"
SCARLETT = [{"name": "Scarlett", "scarlett": True}]
FOUR = SCARLETT + [{"name": "Vivian", "start": 21}, {"name": "Model 3", "start": 42}, {"name": "Model 4", "start": 63}]
LIFT = {"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}
FAULT_DAY = 31   # day 30 is the first monthly top-up: a fault inside the no-credit days would show no effect


def scenarios() -> dict:
    s = {
        "base": {"models": SCARLETT},
        "base_lifted": {"models": SCARLETT, "caps": LIFT, "over": {"account_target": 40}},
        "scale4": {"models": FOUR},
        "scale4_lifted": {"models": FOUR, "caps": LIFT, "over": {"account_target": 40}},
        "base_stagea_fixed": {"models": SCARLETT, "carry_voided": True, "clock_extra_days": 4},
        "base_lifted_stagea_fixed": {"models": SCARLETT, "caps": LIFT, "over": {"account_target": 40},
                                     "carry_voided": True, "clock_extra_days": 4},
        "base_funnel_marks": {"models": SCARLETT, "over": {"taps_per_view": 0.55 * 0.025 * 0.30, "subs_per_tap": 0.9 * 0.9 * 0.12}},
        "base_lifted_funnel_marks": {"models": SCARLETT, "caps": LIFT,
                                     "over": {"account_target": 40, "taps_per_view": 0.55 * 0.025 * 0.30, "subs_per_tap": 0.9 * 0.9 * 0.12}},
        "best_case_lifted": {"models": SCARLETT, "caps": LIFT, "carry_voided": True, "clock_extra_days": 4,
                             "over": {"account_target": 40, "accounts_per_week": 5, "producer_pickup": 0.95, "p_approve": 0.9,
                                      "p_qualify": 0.4, "taps_per_view": 3e-3, "subs_per_tap": 0.097, "usd_per_sub": 220.0}},
    }
    faults = {"zernio_3": ("zernio", 3), "zernio_7": ("zernio", 7), "phone_3": ("phone", 3), "phone_7": ("phone", 7),
              "gemini_cap_1": ("gemini", 1), "gemini_503_3": ("gemini", 3), "hf_out_7": ("hf_out", 7),
              "producer_24h": ("producer", 1), "review_backlog_2d": ("review_lag", 7), "job_time_x2_14d": ("job_time_x2", 14),
              "decay_30pct_month": ("decay", 182 - FAULT_DAY)}
    for base in ("base", "base_lifted"):
        for name, (kind, days) in faults.items():
            s[f"{base}+{name}"] = {**s[base], "faults": [{"kind": kind, "start": FAULT_DAY, "days": days}], "fault": kind,
                                   "fault_days": days, "base": base}
    return s


def tonight() -> dict:
    """simupdate-1202: tonight's settings, read once (read only) through the real readers before any run: the Stage A clock and the
    reach close (core/test_close settings in state/upstream.json) and the job starter's caps (core/job_starter.switch over
    state/job_starter.json). The job starter's on/off is not used: the sim assumes it is switched on at launch."""
    from . import policy as POL
    TC, JS = POL.TC, POL.JS
    sw = JS.switch()
    caps = {"credits_day": sw["daily_credit_limit"], "credits_month": sw["monthly_credit_limit"], "max_running": sw["max_running"],
            "job_ceiling": sw["max_jobs_per_account_day"], "prod_share": sw["production_credit_share"]}
    return {"clock_fix": TC.on("noresult_when_short"), "short_days": TC.setting_num(TC.SHORT_DAYS, TC.DEFAULT_SHORT_DAYS),
            "reach_close": TC.on("reach_floor_close"),
            "reach_wait_days": TC.setting_num(TC.REACH_WAIT_DAYS, TC.DEFAULT_REACH_WAIT_DAYS),
            "caps": {k: v for k, v in caps.items() if v is not None}, "est_credits_per_job": JS.EST_CREDITS_PER_JOB}


def tonight_scenarios(t: dict) -> dict:
    """The three re-runs asked Dec 2 (simupdate-1202), each with tonight's settings t (no carry-over: not in the real code)."""
    keys = {k: t[k] for k in ("clock_fix", "short_days", "reach_close", "reach_wait_days")}
    marks = {"taps_per_view": 0.55 * 0.025 * 0.30, "subs_per_tap": 0.9 * 0.9 * 0.12}
    return {"tonight_base": {"models": SCARLETT, **keys, "caps": dict(t["caps"])},
            "tonight_lifted": {"models": SCARLETT, **keys, "caps": {**t["caps"], **LIFT}, "over": {"account_target": 40}},
            "tonight_lifted_funnel_marks": {"models": SCARLETT, **keys, "caps": {**t["caps"], **LIFT},
                                            "over": {"account_target": 40, **marks}}}


def simfix2_scenarios(t: dict) -> dict:
    """simfix2-1202: the three re-runs with tonight's settings t and the two fixes (SIM-7 the hand-out sized to the test credit room,
    SIM-8 qualification Reels as bank copies), plus today's caps split by fix, and the modelling before both (qual_renders_all +
    handout_unsized), which must give SIM_REPORT section 8's numbers again on the same seeds."""
    s = tonight_scenarios(t)
    old = {"qual_renders_all": True, "handout_unsized": True}
    return {**s,
            "tonight_base_before": {**s["tonight_base"], **old},
            "tonight_lifted_before": {**s["tonight_lifted"], **old},
            "tonight_base_sim7_only": {**s["tonight_base"], "qual_renders_all": True},
            "tonight_base_sim8_only": {**s["tonight_base"], "handout_unsized": True}}


def run_many(scen: dict, runs: int, seed0: int = 1000) -> list:
    return [EN.Run(scen, seed0 + i).run() for i in range(runs)]


def _pct(xs, q):
    xs = [x for x in xs if x is not None]
    return float(np.percentile(xs, q)) if xs else None


def _weeks(days: list, runs: int) -> dict:
    hit = [d for d in days if d is not None]
    frac = len(hit) / runs if runs else 0.0
    if frac < 0.5:
        return {"reached_share": round(frac, 3), "median": "not reached in 26 weeks",
                "p10": round(_pct(hit, 10) / 7, 1) if frac >= 0.1 else "not reached", "p90": "not reached"}
    q = lambda p: (round(_pct(days_all, p) / 7, 1) if _pct(days_all, p) is not None and _pct(days_all, p) < 999 else "not reached")
    days_all = [d if d is not None else 999 for d in days]
    return {"reached_share": round(frac, 3), "p10": q(10), "median": q(50), "p90": q(90)}


def digest(name: str, res: list, scen: dict) -> dict:
    n = len(res)
    models = [m["name"] for m in scen["models"]]
    k = lambda key: np.array([r["k"][key] for r in res])
    posted, jobs, credits = k("posted"), k("jobs_started"), k("credits")
    last28 = slice(-28, None)
    out = {"name": name, "runs": n,
           "weeks_to_5k_scarlett": _weeks([r["first_5k"].get("Scarlett") for r in res], n),
           "weeks_to_20k_total": _weeks([r["first_20k"] for r in res], n),
           "net30_week26_scarlett": {q: round(_pct([r["net30_end"]["Scarlett"] for r in res], q)) for q in (10, 50, 90)},
           "net30_week26_total": {q: round(_pct([r["net30_total_end"] for r in res], q)) for q in (10, 50, 90)},
           "net30_week26_scarlett_mean": round(float(np.mean([r["net30_end"]["Scarlett"] for r in res]))),
           "net30_week26_total_mean": round(float(np.mean([r["net30_total_end"] for r in res]))),
           "per_model_week26_median": {m: round(_pct([r["net30_end"][m] for r in res], 50)) for m in models},
           "reels_posted_day_last4w": round(float(posted[:, last28].mean()), 2),
           "jobs_day_last4w": round(float(jobs[:, last28].mean()), 2),
           "credits_day_last4w": round(float(credits[:, last28].mean()), 1),
           "credits_26w_median": round(float(np.median(credits.sum(axis=1)))),
           "live_accounts_end_median": {m: _pct([r["accounts_live_end"][m] for r in res], 50) for m in models},
           "views_day_last4w": round(float(k("views")[:, last28].mean())),
           "stage_a_opened_mean": round(float(np.mean([r["opened"] for r in res])), 2),
           "stage_a_outcomes_mean": {o: round(float(np.mean([r["stage_a_outcomes"].get(o, 0) for r in res])), 2)
                                     for o in sorted({o for r in res for o in r["stage_a_outcomes"]})},
           "new_proven_verticals_mean": round(float(np.mean([len(set(r["proven"].get("Scarlett", [])) - {"C2"}) for r in res])), 3),
           "stage_a_verdicts_mean": round(float(np.mean([sum(v for o, v in r["stage_a_outcomes"].items() if o != "stage_a_no_result")
                                                         for r in res])), 2),
           "runs_with_new_proven_vertical": round(float(np.mean([any(v not in ("C2",) for v in r["proven"].get("Scarlett", []))
                                                                   for r in res])), 3),
           "days_bank_empty_mean": round(float(k("bank_empty").astype(bool).sum(axis=1).mean()), 1),
           "days_stage_a_waiting_reach_mean": round(float(k("stage_a_waiting_reach").astype(bool).sum(axis=1).mean()), 1),
           "days_no_credit_balance_mean": round(float(k("no_balance").astype(bool).sum(axis=1).mean()), 1),
           "starter_refused": {c: round(float(k(f"starter_refused_{c}").sum(axis=1).mean())) for c in ("credit", "month", "running",
                                                                                                         "post_cap")},
           "test_room_held_days_mean": round(float(k("test_room_held").astype(bool).sum(axis=1).mean()), 1),
           "test_jobs_over_room_mean": round(float(k("test_jobs_over_room").sum(axis=1).mean()), 1),
           "test_reels_wait_room_mean": round(float(k("test_reels_wait_room").sum(axis=1).mean()), 1),   # simfix2-1202 SIM-7
           "qual_copies_26w_mean": round(float(k("qual_copies").sum(axis=1).mean()), 1),                 # simfix2-1202 SIM-8
           "reach_close_fail_mean": round(float(k("reach_close_fail").sum(axis=1).mean()), 2),
           "jobs_by_purpose_26w_mean": {c: round(float(k(f"jobs_{c}").sum(axis=1).mean()), 1) for c in ("prod", "stage_a", "qual", "remake")},
           "credits_by_purpose_26w_mean": {c: round(float(k(f"credits_{c}").sum(axis=1).mean())) for c in ("prod", "stage_a", "qual", "remake")},
           "voided_reels_mean": round(float(k("voided_reels").sum(axis=1).mean()), 1),
           "producer_skipped_days_mean": round(float(k("producer_skipped").astype(bool).sum(axis=1).mean()), 1),
           "funnel_26w_mean": {s: round(float(k(s).sum(axis=1).mean()), 1)
                               for s in ("slots", "demand_jobs", "jobs_started", "jobs_done", "approved", "posted", "taps", "subs")}}
    f = out["funnel_26w_mean"]
    out["step_rates"] = {
        "slots_used (posted / posting slots)": round(f["posted"] / f["slots"], 3) if f["slots"] else None,
        "job_completes": round(f["jobs_done"] / f["jobs_started"], 3) if f["jobs_started"] else None,
        "approved_of_done": round(f["approved"] / f["jobs_done"], 3) if f["jobs_done"] else None,
        "posted_of_approved": round(f["posted"] / f["approved"], 3) if f["approved"] else None,
        "taps_per_1k_views": round(1000 * f["taps"] / max(1, float(k("views").sum(axis=1).mean())), 3),
        "subs_per_tap": round(f["subs"] / f["taps"], 4) if f["taps"] else None,
    }
    if scen.get("fault"):
        out["fault"] = {"kind": scen["fault"], "start_day": FAULT_DAY, "days": scen["fault_days"]}
    return out


def fault_effect(base: list, faulted: list, start: int, days: int) -> dict:
    w0, w1 = start, min(EN.DAYS, start + days)
    pb = np.array([r["k"]["posted"] for r in base])
    pf = np.array([r["k"]["posted"] for r in faulted])
    jb = np.array([r["k"]["jobs_started"] for r in base])
    jf = np.array([r["k"]["jobs_started"] for r in faulted])
    win = slice(w0, min(EN.DAYS, w1 + 14))
    nb = np.array([r["net30_total_end"] for r in base])
    nf = np.array([r["net30_total_end"] for r in faulted])
    cum_b = np.array([sum(r["net30_total_series_weekly"]) for r in base])
    cum_f = np.array([sum(r["net30_total_series_weekly"]) for r in faulted])
    return {"posted_per_day_during_fault": round(float(pf[:, w0:w1].mean()), 2),
            "posted_per_day_same_days_no_fault": round(float(pb[:, w0:w1].mean()), 2),
            "jobs_per_day_during_fault": round(float(jf[:, w0:w1].mean()), 2),
            "money_line_stops": bool(pf[:, w0:w1].mean() < 0.05 * max(1e-9, pb[:, w0:w1].mean())),
            "reels_lost_fault_plus_14d": round(float((pb[:, win].sum(axis=1) - pf[:, win].sum(axis=1)).mean()), 1),
            "net30_week26_change_pct": round(100 * float((nf.mean() - nb.mean()) / max(1.0, nb.mean())), 1),
            "weekly_net_sum_change_pct": round(100 * float((cum_f.mean() - cum_b.mean()) / max(1.0, cum_b.mean())), 1)}


def requirements(p: dict | None = None) -> dict:
    """What $20K and $200K a month need, from the central rates (expected values), against today's caps."""
    p = p or PR.central()
    caps = PR.CAPS
    sd2 = p["reel_ln_sd"] ** 2 + p["vert_attn_sd"] ** 2 + p["acct_ln_sd"] ** 2
    ev = math.exp(p["acct_ln_mu"] + sd2 / 2)
    usd_reel = ev * p["taps_per_view"] * p["subs_per_tap"] * p["usd_per_sub"]
    yld = p["p_job_complete"] * (p["p_approve"] + p["p_sendback"] * p["p_remake_posts"]) * p["p_post_gate"] * p["p_publish"]
    c_ok = math.exp(p["credit_ln_mu"] + p["credit_ln_sd"] ** 2 / 2)
    c_fail = math.exp(3.335 + 0.5657 ** 2 / 2) * p["p_fail_spends"]
    cred_job = p["p_job_complete"] * c_ok + (1 - p["p_job_complete"]) * c_fail
    target = {"views": 55.0 * 0.025 * 0.30 / 1000 * 1000, "subs": 0.9 * 0.9 * 0.12}   # R-FUNNEL marks
    usd_reel_target = ev * (0.55 * 0.025 * 0.30) * target["subs"] * p["usd_per_sub"]
    rows = {}
    for goal in (5000, 20000, 200000):
        for label, ur in (("today's rates", usd_reel), ("R-FUNNEL marks", usd_reel_target)):
            reels_day = goal / 30.0 / ur
            prod_accts = reels_day / (caps["post_cap"] * 0.7)     # R-SLOT-SPLIT: ~70% of slots are Production
            jobs_day = reels_day / yld
            credits_day = jobs_day * cred_job
            growth = 10.9   # V-1's measured new usable a week; C2 6.25, C5 48.75
            verts = reels_day * 0.7 * 7 / (growth * p["source_uses"])
            rows[f"${goal:,} | {label}"] = {
                "usd_per_posted_reel": round(ur, 2), "posted_reels_day": round(reels_day, 1),
                "production_ig_accounts": math.ceil(prod_accts), "accounts_to_start (at the qualify rate)": math.ceil(prod_accts / p["p_qualify"]),
                "jobs_day": round(jobs_day, 1), "credits_day": round(credits_day), "credits_month": round(credits_day * 30),
                "x_today_credit_cap_day": round(credits_day / caps["credits_day"], 1),
                "verticals_in_production (V-1-sized supply)": math.ceil(verts),
                "elle_reviews_day": round(jobs_day * p["p_job_complete"]),
            }
    return {"expected_views_per_reel": round(ev), "usd_per_1k_views_today": round(1000 * usd_reel / ev, 2),
            "yield_posted_per_job": round(yld, 3), "credits_per_job_incl_failures": round(cred_job, 1),
            "credits_per_posted_reel": round(cred_job / yld, 1), "rows": rows}


SCREEN = ["usd_per_sub", "subs_per_tap", "taps_per_view", "acct_ln_mu", "vert_attn_sd", "p_qualify", "accounts_per_week",
          "producer_pickup", "p_approve", "p_job_complete", "p_post_gate", "births_per_week", "spend_days", "setup_days",
          "usr_repair_mult"]


def screen(base_name: str, runs: int) -> dict:
    sc = scenarios()[base_name]
    base = run_many(sc, runs, 5000)
    mid = float(np.median([r["net30_end"]["Scarlett"] for r in base]))
    out = {"base_median_net30_week26": round(mid), "rows": {}}
    for name in SCREEN:
        row = {}
        for side in ("lo", "hi"):
            over = {**(sc.get("over") or {}), name: PR.bound(name, side)}
            res = run_many({**sc, "over": over}, runs, 5000)
            row[side] = {"value": PR.bound(name, side),
                         "net30_week26_median": round(float(np.median([r["net30_end"]["Scarlett"] for r in res]))),
                         "weeks_to_5k": _weeks([r["first_5k"].get("Scarlett") for r in res], runs)["median"]}
        row["swing"] = abs(row["hi"]["net30_week26_median"] - row["lo"]["net30_week26_median"])
        row["label"] = PR.P[name]["label"]
        out["rows"][name] = row
    out["ranked"] = sorted(out["rows"], key=lambda k: -out["rows"][k]["swing"])
    return out


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    runs = int(argv[argv.index("--runs") + 1]) if "--runs" in argv else 500
    fault_runs = int(argv[argv.index("--fault-runs") + 1]) if "--fault-runs" in argv else runs
    OUT.mkdir(parents=True, exist_ok=True)
    sc = scenarios()
    if argv and argv[0] == "one":
        t = time.time()
        res = run_many(sc[argv[1]], runs)
        print(json.dumps(digest(argv[1], res, sc[argv[1]]), indent=1, default=str))
        print(f"{runs} runs in {time.time() - t:.1f} s", file=sys.stderr)
        return 0
    if argv and argv[0] == "floors":                     # the real Production credit share, tonight's settings (simupdate-1202)
        base = tonight_scenarios(tonight())["tonight_base"]
        out = {}
        for f in (0.0, 0.3, 0.5, 0.7):
            name = f"floor_{int(f * 100)}"
            sc_f = {**base, "caps": {**base["caps"], "prod_share": f}}
            res = run_many(sc_f, runs, 9000)
            out[name] = digest(name, res, sc_f)
            print(f"{name}: done", file=sys.stderr, flush=True)
        (OUT / "floors_tonight_1202.json").write_text(json.dumps(out, indent=1, default=str))
        return 0
    if argv and argv[0] == "tonight":                    # simupdate-1202: the three re-runs with tonight's settings
        t0 = time.time()
        t = tonight()
        out = {"_settings": t, "_runs": runs}
        for name, s in tonight_scenarios(t).items():
            out[name] = digest(name, run_many(s, runs), s)
            out[name]["scenario"] = {k: v for k, v in s.items() if k != "models"}
            print(f"{name}: {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
        out["_seconds"] = round(time.time() - t0)
        (OUT / "results_tonight_1202.json").write_text(json.dumps(out, indent=1, default=str))
        print(f"done in {time.time() - t0:.0f} s", file=sys.stderr)
        return 0
    if argv and argv[0] == "simfix2":                    # simfix2-1202: SIM-7 + SIM-8, tonight's settings, same seeds as section 8
        t0 = time.time()
        t = tonight()
        out = {"_settings": t, "_runs": runs}
        for name, s in simfix2_scenarios(t).items():
            out[name] = digest(name, run_many(s, runs), s)
            out[name]["scenario"] = {k: v for k, v in s.items() if k != "models"}
            print(f"{name}: {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
        out["_seconds"] = round(time.time() - t0)
        (OUT / "results_simfix2_1202.json").write_text(json.dumps(out, indent=1, default=str))
        print(f"done in {time.time() - t0:.0f} s", file=sys.stderr)
        return 0
    if argv and argv[0] == "screen":
        base_name = argv[1] if len(argv) > 1 else "base_lifted"
        r = screen(base_name, runs)
        (OUT / f"screen_{base_name}.json").write_text(json.dumps(r, indent=1, default=str))
        print(json.dumps({k: r["rows"][k] for k in r["ranked"][:5]}, indent=1, default=str))
        return 0
    if argv and argv[0] == "sens":
        base_name, names = argv[1], argv[2].split(",")
        bsc = sc[base_name]
        out = {}
        for name in names:
            for side in ("lo", "hi"):
                res = run_many({**bsc, "over": {**(bsc.get("over") or {}), name: PR.bound(name, side)}}, runs, 7000)
                out[f"{name}:{side}"] = digest(f"{base_name} {name}={PR.bound(name, side)}", res, bsc)
        (OUT / f"sens_{base_name}.json").write_text(json.dumps(out, indent=1, default=str))
        print(json.dumps({k: {"weeks_to_5k": v["weeks_to_5k_scarlett"], "net30": v["net30_week26_scarlett"]} for k, v in out.items()}, indent=1))
        return 0
    if argv and argv[0] == "all":
        t0 = time.time()
        from . import lights as LI
        results, raw = {}, {}
        for name in ("base", "base_lifted", "scale4", "scale4_lifted", "base_stagea_fixed", "base_lifted_stagea_fixed",
                     "base_funnel_marks", "base_lifted_funnel_marks", "best_case_lifted"):
            raw[name] = run_many(sc[name], runs)
            results[name] = digest(name, raw[name], sc[name])
            print(f"{name}: {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
        lights = LI.check()
        for name, s in sc.items():
            if not s.get("fault"):
                continue
            res = run_many(s, fault_runs)
            d = digest(name, res, s)
            d["effect"] = fault_effect(raw[s["base"]][:fault_runs], res, FAULT_DAY, s["fault_days"])
            d["light"] = lights.get(s["fault"])
            results[name] = d
            print(f"{name}: {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
        results["_requirements"] = requirements()
        results["_lights"] = lights
        results["_runs"] = {"main": runs, "faults": fault_runs}
        results["_seconds"] = round(time.time() - t0)
        (OUT / "results.json").write_text(json.dumps(results, indent=1, default=str))
        print(f"done in {time.time() - t0:.0f} s", file=sys.stderr)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
