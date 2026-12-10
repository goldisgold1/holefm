"""sim_loop.params: every input of the stress test, labelled MEASURED (count + date range + source) or GUESS (with its range).

The MEASURED numbers come from tools/sim_loop/out/inputs_measured.json (core of tools/sim_loop/measure.py, read-only, Dec 2 2026)
and are written here as the values read that day, so the simulator never reads live state while it runs. A GUESS always has a low
and a high; the sensitivity screen moves each one alone.

Each entry: name -> {"v": central, "lo": low, "hi": high, "label": MEASURED|GUESS|RULE|CODE, "src": where, "n": count, "range": dates}
"""
from __future__ import annotations

import copy

FANS_NET = [1030.5, 336.6, 264.6, 202.5, 85.5, 63.0, 0.0, 0.0, 0.0]   # MEASURED: per-fan all-time NET, 9 fans (amounts only)

P = {
    # ---------------------------------------------------------------- views and reads
    "acct_ln_mu": {"v": 6.35, "lo": 5.9, "hi": 6.8, "label": "MEASURED", "n": 41, "range": "2026-10-06..2026-11-28",
                   "src": "Zernio latest views, the 2 qualified IG accounts (median 393, mean 1,252)"},
    "acct_ln_sd": {"v": 0.25, "lo": 0.1, "hi": 0.45, "label": "GUESS", "src": "spread of account baselines (2 accounts: 6.54 and 6.11)"},
    "vert_attn_sd": {"v": 0.35, "lo": 0.15, "hi": 0.6, "label": "GUESS", "src": "how much a vertical moves views (ln); not separable from 41 Reels"},
    "reel_ln_sd": {"v": 1.10, "lo": 0.9, "hi": 1.3, "label": "MEASURED", "n": 41,
                   "src": "total ln sd 1.18 minus the vertical and account parts"},
    "reach_per_view": {"v": 0.646, "lo": 0.55, "hi": 0.70, "label": "MEASURED", "n": 41, "src": "33,168 reach / 51,323 views (check only: the engine uses the per-Reel regression rpv = 0.915 - 0.0326 ln views, sd 0.071, n=41)"},
    "views_48h_frac": {"v": 0.73, "lo": 0.6, "hi": 0.85, "label": "MEASURED", "n": 9, "src": "on-time 48 h read / latest views"},
    # ---------------------------------------------------------------- US share
    "us_ln_mu": {"v": 3.18, "lo": 2.95, "hi": 3.4, "label": "MEASURED", "n": 26, "range": "2026-10-03..2026-11-10",
                 "src": "Insights phone US share per Reel, qualified accounts (median 23.5%)"},
    "us_vert_sd": {"v": 0.20, "lo": 0.1, "hi": 0.35, "label": "GUESS", "src": "vertical part of the US-share spread"},
    "us_reel_sd": {"v": 0.35, "lo": 0.25, "hi": 0.45, "label": "MEASURED", "n": 26, "src": "total ln sd 0.40 minus the vertical part"},
    "cue_repair_mult": {"v": 1.15, "lo": 1.0, "hi": 1.3, "label": "GUESS", "src": "R-FIX-SIZE cue repair lift on US share (never measured)"},
    "usr_repair_mult": {"v": 1.35, "lo": 1.1, "hi": 1.6, "label": "GUESS", "src": "R-FIX-SIZE full USR repair lift (never measured)"},
    # ---------------------------------------------------------------- funnel to money
    "taps_per_view": {"v": 66 / 54400, "lo": 0.6e-3, "hi": 3e-3, "label": "MEASURED", "n": 66, "range": "2026-10-15..2026-11-30",
                      "src": "IG bridge visits (link_daily) / IG views read (54.4k); R-FUNNEL target = 0.55*0.025*0.30 = 4.1 per 1k"},
    "subs_per_tap": {"v": 8 / 279, "lo": 0.012, "hi": 0.097, "label": "MEASURED", "n": 8, "range": "2026-09-04..2026-11-30",
                     "src": "Stacked signups / bridge visits, all channels; R-FUNNEL target 0.9*0.9*0.12 = 9.7%"},
    "usd_per_sub": {"v": 112.0, "lo": 50.0, "hi": 220.0, "label": "MEASURED", "n": 2,
                    "src": "IG-traced NET $224 / 2 IG fans (centre); all 9 fans $220 (high); low = R-MONEY-FIT $20/30 d x 2.5"},
    "spend_days": {"v": 60, "lo": 30, "hi": 120, "label": "GUESS", "src": "a fan's spend spread evenly over this many days after joining"},
    "fb_net_month": {"v": 745.0, "lo": 0.0, "hi": 1260.0, "label": "MEASURED", "n": 2, "range": "2026-10-03..2026-12-01",
                     "src": "FB-traced NET $1,490 over 2 months (not part of the IG loop; shown as a side line)"},
    # ---------------------------------------------------------------- making
    "job_ln_mu": {"v": 3.7258, "lo": 3.5, "hi": 4.1, "label": "MEASURED", "n": 48, "range": "2026-11-20..2026-12-01",
                  "src": "bridge claimed->completed, one-Reel jobs (median 40.7 min)"},
    "job_ln_sd": {"v": 0.339, "lo": 0.25, "hi": 0.5, "label": "MEASURED", "n": 48, "src": "same"},
    "credit_ln_mu": {"v": 3.4677, "lo": 3.3, "hi": 3.7, "label": "MEASURED", "n": 96, "range": "2026-10-18..2026-12-01",
                     "src": "Higgsfield credits per completed Reel job (median 30, mean 35.8)"},
    "credit_ln_sd": {"v": 0.4592, "lo": 0.3, "hi": 0.6, "label": "MEASURED", "n": 96, "src": "same"},
    "p_job_complete": {"v": 126 / 179, "lo": 0.55, "hi": 0.9, "label": "MEASURED", "n": 179, "range": "2026-10-18..2026-12-01",
                       "src": "completed / (completed+failed+cancelled); 103 blocked left out as outage-driven (GUESS split)"},
    "p_fail_spends": {"v": 13 / 53, "lo": 0.1, "hi": 0.5, "label": "MEASURED", "n": 53, "src": "failed/cancelled jobs that spent credits"},
    "p_approve": {"v": 48 / 88, "lo": 0.4, "hi": 0.9, "label": "MEASURED", "n": 88, "range": "2026-11-07..2026-11-29",
                  "src": "people's Reel decisions: approve 48, reject 32, send back 8"},
    "p_sendback": {"v": 8 / 88, "lo": 0.05, "hi": 0.15, "label": "MEASURED", "n": 88, "src": "same"},
    "p_remake_posts": {"v": 7 / 17, "lo": 0.2, "hi": 0.7, "label": "MEASURED", "n": 17, "src": "remake decisions: 5 approve + 2 publish of 17"},
    "p_post_gate": {"v": 0.9, "lo": 0.75, "hi": 1.0, "label": "GUESS", "src": "R-POST-GATE US-fit 70+ in BLOCK mode since Dec 2 (no pass rate on record)"},
    "p_publish": {"v": 96 / 118, "lo": 0.75, "hi": 0.97, "label": "MEASURED", "n": 118, "range": "2026-10-22..2026-12-01",
                  "src": "published / (published+failed), reel_posts.json"},
    "review_lag_days": {"v": 1, "lo": 0, "hi": 2, "label": "GUESS", "src": "Elle reviews daily"},
    "review_cap_day": {"v": 40, "lo": 15, "hi": 80, "label": "GUESS", "src": "Reels Elle can review a day"},
    "producer_pickup": {"v": 0.5, "lo": 0.15, "hi": 0.95, "label": "GUESS", "n": 4,
                        "src": "chance a day that the Producer bot makes an open Stage A's Reels (2 of 4 Reel Stage A tests ever got their Reels)"},
    # ---------------------------------------------------------------- accounts
    "p_qualify": {"v": 2 / 9, "lo": 2 / 14, "hi": 0.4, "label": "MEASURED", "n": 9, "range": "2026-10-03..2026-11-10",
                  "src": "QUALIFY 2, REPLACE 7 (5 more archived undecided)"},
    # simfix2-1202 SIM-8: what a qualification Reel costs. MEASURED Dec 2 (read only): 0 of 505 Higgsfield ledger rows, 0 of 4,501.2
    # credits (Oct 29-Dec 1, /var/lib/dot-bridge/higgsfield_ledger.jsonl joined to the bridge jobs and their Tests) were qualification;
    # the Nov 9-10 sets (IG17/18/20/21) were 32 BOTH copies of bank Reels (state/qual_flow.json media); Scarlett's bank: 4 active Reels,
    # Elle's default batch of 3 (Nov 10). R-QUAL-BANK / R-QUAL-FLOW: a model with a bank posts BOTH copies (zero credits, no Higgsfield
    # job, no Review; the post gate and posting apply). R-QUAL-EMPTY-BANK: a model with an empty bank renders 6 masters ONCE.
    "qual_masters": {"v": 6, "lo": 6, "hi": 6, "label": "RULE", "src": "R-QUAL-EMPTY-BANK: 6 qualification Reels ONCE (3 ideas x 2)"},
    "qual_copy_lag_days": {"v": 1, "lo": 0, "hi": 2, "label": "GUESS",
                           "src": "BOTH carrier ~10 min (core/qual_flow) + the Producer's daily attach one-off (qual_flow config "
                                  "auto_attach is off): a new account's copies are on its Test the next day"},
    "qual_days": {"v": 6.7, "lo": 5.7, "hi": 10.8, "label": "MEASURED", "n": 9, "src": "qualification start -> decision"},
    "setup_days": {"v": 10, "lo": 7, "hi": 21, "label": "GUESS", "src": "account setup + warm-up before qualification (R-NEW-ACCOUNTS day-7 card)"},
    "accounts_per_week": {"v": 2.0, "lo": 1.0, "hi": 5.0, "label": "GUESS", "src": "new IG accounts Elle can start a week (22 IG accounts in ~13 weeks)"},
    "account_target": {"v": 5, "lo": 5, "hi": 40, "label": "CODE", "src": "account_stage summary target 5 (R-ACCOUNT-DEMAND)"},
    "acct_death_month": {"v": 0.03, "lo": 0.0, "hi": 0.10, "label": "GUESS", "src": "a qualified account lost a month"},
    # ---------------------------------------------------------------- supply
    "births_per_week": {"v": 0.5, "lo": 0.15, "hi": 1.5, "label": "GUESS", "n": 1,
                        "src": "new verticals passing the birth gate (V-1 was the first, Dec 1); 5 watching piles have 18+ usable"},
    "new_vert_usable": {"v": 22, "lo": 18, "hi": 40, "label": "GUESS", "src": "usable sources of a newborn vertical"},
    "new_vert_growth": {"v": 6, "lo": 4, "hi": 12, "label": "GUESS", "src": "new usable a week of a newborn vertical (gate needs 4+)"},
    "source_uses": {"v": 4, "lo": 4, "hi": 4, "label": "RULE", "src": "R-PROD: each source used at most 4 times"},
    "p_attention_base": {"v": None, "label": "CODE", "src": "not a parameter: the real Stage A verdict (iterative_ofm.evaluate) judges simulated Reels"},
}

CAPS = {   # RULE / CODE values read Dec 2 (state/job_starter.json, rules of record). simupdate-1202: the per-job credit estimate,
    # the job ceiling and the Production credit share are not copied here: the engine reads them from core/job_starter
    # (EST_CREDITS_PER_JOB, DEFAULTS); run.tonight() reads tonight's switch values
    "credits_day": 150, "credits_month": 4000, "max_running": 2, "jobs_day": 50,
    "post_cap": 4, "stage_a_per_day": 2, "credit_stock": 3000, "monthly_topup_to_cap": True,
}

START = {   # MEASURED Dec 2: Scarlett's machine as it stands
    "scarlett_live_ig": 2,                 # ig_zernio ...85 and ...28 (qualified, live); ig_19 failed (not replaced)
    "verticals": {                        # usable sources (cluster bank), new usable a week (W41-W48 mean)
        "C2": {"usable": 81, "growth": 6.25}, "C5": {"usable": 454, "growth": 48.75}, "V-1": {"usable": 94, "growth": 10.9},
        "C1": {"usable": 18, "growth": 1.5}, "C3": {"usable": 7, "growth": 0.4},
    },
    "scarlett_passed": ["C2"], "scarlett_production": ["C2", "C5"], "scarlett_failed": ["C1"],
}


def central() -> dict:
    return {k: v["v"] for k, v in P.items() if v.get("v") is not None}


def with_overrides(over: dict | None) -> dict:
    p = central()
    for k, v in (over or {}).items():
        if k not in p:
            raise KeyError(f"unknown parameter {k}")
        p[k] = v
    return p


def bound(name: str, side: str) -> float:
    return P[name]["lo" if side == "lo" else "hi"]


def table() -> list:
    return copy.deepcopy([{"name": k, **v} for k, v in P.items()])
