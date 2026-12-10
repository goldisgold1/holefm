"""sim_loop.policy: the machine's REAL decision code, called on simulated state. Import only; nothing here writes live state.

Real functions used (read and import only, never edited):
  core/iterative_ofm.evaluate          Stage A verdict (6 Reels, 1.5x her normal, 2 strong ECs, 3,000 combined reach, US 30%+)
  core/fix_size.decide                 R-FIX-SIZE: cue repair 24-29.9%, full USR repair 12-24%, close under 12% or after a repair
  core/stagea_retry.winners            R-STAGEA-POP-RETRY winners (5x her median, 3,000+ views, US 30%+)
  core/next_test.usable_order          R-STAGEA-ORDER (most usable first, failed/passed/production skipped, 18 usable floor)
  core/test_close.written_due          R-NORESULT clock for a Stage A short of Reels (simfix-1202: start + the short-of-Reels limit)
  core/test_close.reach_floor_due      simfix-1202: a batch under the reach floor 7 days after its last Reel = attention FAIL
  core/job_starter.plan                the job starter's caps (oracle; the engine's fast path is tested equal to it). simupdate-1202:
                                       EST_CREDITS_PER_JOB, the posted-or-queued R-POST-CAP (SIM-3), the job ceiling (SIM-3),
                                       credits_used / fits (C-MK12), all read from the module, never copied
  core/job_starter.credit_room         kind "test": the room for a Stage A hand-out with Production's credit floor (SIM-4, asked by
                                       next_test.test_credit_room, SIM-4b; oracle, the engine's test_room_fast is tested equal to it)
  core/post_cap_count.count            R-POST-CAP per account per New York day (oracle)
Stubs (the decision lives in a bot playbook or a switched-off module), each said where it is used:
  swap on an attention fail (R-STAGEA-SWAP text; the switch stagea_swap reads unset on Dec 2), the slot split (R-SLOT-SPLIT text,
  core/slot_plan.py is switched off: one Stage A per account), the Producer making Stage A Reels (a bot: GUESS pickup rate).
"""
from __future__ import annotations

import copy
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "core"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.dont_write_bytecode = True

import test_close as TC              # noqa: E402  first: a later core import puts the live core/ back at the front of sys.path
import iterative_ofm as OFM          # noqa: E402
import fix_size as FS                # noqa: E402
import stagea_retry as SR            # noqa: E402
import job_starter as JS             # noqa: E402
import post_cap_count as PCC         # noqa: E402

DESIGN = {"ecs": 3, "rvs_per_ec": 2, "passing_rvs_per_strong_ec": 1, "strong_ecs_for_attention": 2, "baseline_reels": 6}
T0 = datetime(2026, 12, 2, tzinfo=timezone.utc)


def day_dt(d: float) -> datetime:
    return T0 + timedelta(days=d)


# ------------------------------------------------------------------ Stage A verdict (real)
def stage_a_payload(rows: list, base_views: float, base_reach: float, kind: str = "stage_a") -> dict:
    """rows: [{views, reach, skip, us}] for the 6 Reels in EC order (EC1 RV1, EC1 RV2, EC2 RV1 ...)."""
    rv = []
    for i, r in enumerate(rows):
        ec = i // 2 + 1
        reach = float(r["reach"])
        rv.append({"id": f"EC{ec}-RV{i % 2 + 1}", "execution_concept_id": f"EC{ec}", "views": float(r["views"]),
                   "accounts_reached": reach, "skip_pct": float(r["skip"]), "valid": True,
                   "usr_numerator": reach * float(r["us"]) / 100.0, "usr_denominator": reach,
                   "pvr_numerator": 0.0, "pvr_denominator": reach})
    reach_sum = sum(x["accounts_reached"] for x in rv)
    num = sum(x["usr_numerator"] for x in rv)
    return {"stage": kind, "test_design": dict(DESIGN),
            "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
            "sample": {"reels": len(rv), "combined_reach": reach_sum, "equal_age_complete": True, "sample_complete": True},
            "metrics": {"attention_baseline": {"frozen": True, "reel_count": 6, "views_median": float(base_views),
                                               "reach_median": float(base_reach)},
                        "reel_variants": rv, "usr_numerator": num, "usr_denominator": reach_sum,
                        "pvr_numerator": 0.0, "pvr_denominator": reach_sum}}


def stage_a_verdict(rows: list, base_views: float, base_reach: float, kind: str = "stage_a") -> dict:
    r = OFM.evaluate(stage_a_payload(rows, base_views, base_reach, kind))
    return {k: r.get(k) for k in ("gate_status", "evidence_result", "next_action", "first_failed_kpi", "missing")}


# ------------------------------------------------------------------ R-FIX-SIZE (real)
def fix_size(rows: list, repairs_used: int) -> dict:
    test = {"qualification_read": {"rows": [{"us_pct": r["us"], "reach": r["reach"]} for r in rows]}}
    return FS.decide(test, repairs_used=repairs_used)


# ------------------------------------------------------------------ R-STAGEA-POP-RETRY winners (real)
def pop_winners(rows: list, median_views: float) -> list:
    test = {"qualification_read": {"rows": [{"views": r["views"], "us_pct": r["us"], "published_at": day_dt(r["day"]).isoformat()}
                                            for r in rows]}}
    return SR.winners(test, median_views)


# ------------------------------------------------------------------ R-NORESULT clock
def written_due_day(start_day: float, reels: int = 6, per_day: int = 2, read_h: float = 48, grace_h: float = 12) -> float:
    """The R-NORESULT clock BEFORE simfix-1202 (start + days to post the design at per_day + the 48 h read + R-NORESULT's 12 h = 5.5
    days), kept as plain arithmetic so the old scenarios still run: core/test_close.written_due is now start + the short-of-Reels
    limit (short_due_day). Same numbers as the old real function (tests: test_old_clock_is_the_replaced_formula)."""
    return start_day + math.ceil(reels / per_day) + (read_h + grace_h) / 24.0


def short_due_day(start_day: float, days: float | None = None, reels: int = 6) -> float:
    """simfix-1202 SIM-1 (real): core/test_close.written_due, the "short of Reels" limit: start + days (setting stagea_short_days,
    default test_close.DEFAULT_SHORT_DAYS)."""
    days = TC.DEFAULT_SHORT_DAYS if days is None else float(days)
    due = TC.written_due({"start": day_dt(start_day).isoformat(), "target_reel_count": reels}, days)
    return (due - T0).total_seconds() / 86400


def reach_close(last_post_day: float, combined_reach: float, day: float, wait_days: float | None = None, floor: float = 3000) -> bool:
    """simfix-1202 SIM-2 (real): core/test_close.reach_floor_due: a batch under the reach floor wait_days after its last Reel
    (default test_close.DEFAULT_REACH_WAIT_DAYS) closes as an attention FAIL."""
    wait = TC.DEFAULT_REACH_WAIT_DAYS if wait_days is None else float(wait_days)
    return TC.reach_floor_due(day_dt(last_post_day), combined_reach, floor, day_dt(day), wait)[0]


def attention_ok_without_floor(rows: list, base_views: float, base_reach: float, kind: str = "stage_a") -> bool:
    """For the report only: would the REAL verdict have passed attention if the reach floor were met? (the batch's own rows, the
    sample's combined reach lifted over the floor). True = the reach floor alone made this an attention FAIL."""
    p = stage_a_payload(rows, base_views, base_reach, kind)
    p["sample"]["combined_reach"] = 1e12
    r = OFM.evaluate(p)
    return r.get("gate_status") == "PASS" or r.get("first_failed_kpi") not in ("ATTENTION",)


# ------------------------------------------------------------------ R-STAGEA-ORDER (real next_test.usable_order on a sim bank)
class _Bank:
    """A cluster-bank shaped dict built from the simulator's verticals (catalog_bank), held in memory only."""

    def __init__(self, verts: dict):
        self.st = {"schema_version": 1, "discovered": {}, "merged": {}, "archived": {},
                   "catalog_bank": {cid: {"state": "bank", "have": {"usable": int(v["usable"]), "creators": 9},
                                          "weeks": {}} for cid, v in verts.items()}}


def stage_a_order(model: str, verts: dict, failed: set, passed: set, running: set, pop_retry: set) -> list:
    """-> vertical ids in the real Stage A order for this model. verts: {id: {usable}}; running = her verticals in a Stage A now."""
    import next_test as NT
    import verticals as VT
    import cluster_bank as CB
    bank = _Bank(verts)
    old_v, old_gate = VT.verticals, CB.gate_cfg
    try:
        VT.verticals = lambda: {cid: {} for cid in verts}          # the sim's closed list (in-process only)
        CB.gate_cfg = lambda: {"usable": 18, "new_per_week": 4, "weeks": 4, "creators": 5}   # R-BANK-GATE values (read Dec 2)
        tests = [{"id": f"p{i}", "model": model, "strategy_cluster": {"id": c}, "ofm_stage": "stage_a",
                  "qualification_read": {"decision": {"value": "PASS"}}} for i, c in enumerate(sorted(passed))]
        rows = [{"cluster_id": c, "pop_retry": c in pop_retry} for c in verts if c not in running]
        keep = NT.usable_order(rows, model, tests, st=bank.st, now=T0, failed=set(failed), accounts=[])
    finally:
        VT.verticals, CB.gate_cfg = old_v, old_gate
    return [str(x["cluster_id"]) for x in keep]


# ------------------------------------------------------------------ job starter caps (oracle) and the engine's fast path
def job_ceiling(caps: dict) -> int:
    """SIM-3 safety ceiling: Production Reel jobs per account per New York day (the module's default unless a scenario sets it)."""
    v = caps.get("job_ceiling")
    return int(JS.DEFAULTS["max_jobs_per_account_day"] if v is None else v)


def prod_share(caps: dict) -> float:
    """SIM-4 Production credit floor: production_credit_share (the module's default unless a scenario sets it)."""
    v = caps.get("prod_share")
    return float(JS.DEFAULTS["production_credit_share"] if v is None else v)


def _jobs_today(made_today_by_acct: dict | None, other_jobs_today: int, running: int) -> int:
    """Reel jobs made today by any path (job_starter.reel_jobs_today): this account set's Production jobs + other paths + running."""
    return sum(int(v) for v in (made_today_by_acct or {}).values()) + int(other_jobs_today) + int(running)


def _unmeasured_n(unmeasured, jobs_today: int):
    return None if unmeasured is None else min(int(unmeasured), int(jobs_today))


def starter_fast(n_items_by_acct: dict, measured_today: float, measured_month: float, est_today: float, est_month: float,
                 running: int, made_today_by_acct: dict, caps: dict, posts_today_by_acct: dict | None = None,
                 other_jobs_today: int = 0, unmeasured: int | None = 0) -> dict:
    """Fast path of job_starter.plan's cap stops for production items (same order, the module's own arithmetic). -> {acct: starts}.
    simupdate-1202 (tonight's plan): an account with R-POST-CAP Reels posted or queued to post today starts nothing (SIM-3); its
    Production jobs today + this run's starts stop at the job ceiling (SIM-3); used credits = job_starter.credits_used (measured +
    EST for each Reel job today whose credits are not reported yet, or the starter's own estimates when larger; C-MK12); the day
    and month room = job_starter.fits. made_today_by_acct = Production Reel jobs made today per account; other_jobs_today = Reel
    jobs of other paths today (Stage A, qualification); unmeasured = how many of today's Reel jobs have no credit report yet
    (0 = all reported, the engine's case; None = unknown, every job today counts at EST)."""
    made = made_today_by_acct or {}
    posts = posts_today_by_acct or {}
    jobs_today = _jobs_today(made, other_jobs_today, running)
    used_d, used_m = JS.credits_used(measured_today, measured_month, est_today, est_month, jobs_today,
                                     _unmeasured_n(unmeasured, jobs_today))
    nd = JS.fits(caps.get("credits_day"), used_d)
    nm = JS.fits(caps.get("credits_month"), used_m) if used_m is not None else None
    ceiling = job_ceiling(caps)
    started, out = 0, {}
    for acct, n in n_items_by_acct.items():
        if int(posts.get(acct, 0)) >= caps["post_cap"]:
            continue                                           # R-POST-CAP: posted or queued today (per account)
        for _ in range(int(n)):
            if int(made.get(acct, 0)) + out.get(acct, 0) >= ceiling:
                break                                          # the job ceiling (per account)
            if running + started >= caps["max_running"]:
                return out
            if nd is not None and started >= nd:
                return out
            if nm is not None and started >= nm:
                return out
            started += 1
            out[acct] = out.get(acct, 0) + 1
    return out


def _ledger(now: datetime, est_today: float, est_month: float) -> dict:
    day = now.strftime("%Y-%m-%d")
    led = {}
    if est_today:
        led["led-today"] = {"day": day, "status": "sent", "est_credits": est_today}
    if est_month > est_today:
        led["led-month"] = {"day": day[:8] + "01" if day[8:] != "01" else day, "status": "sent", "est_credits": est_month - est_today}
    return led


def _today_jobs(now: datetime, made_today_by_acct: dict | None, other_jobs_today: int, running: int, unmeasured) -> tuple:
    """Bridge jobs made today (completed Production jobs per account, other paths' jobs, running jobs) and the set of job ids whose
    credits are reported (None = unknown)."""
    jobs = []
    for acct, k in (made_today_by_acct or {}).items():
        for j in range(int(k)):
            jobs.append({"job_id": f"done-{acct}-{j}", "workstream": "production", "state": "completed", "account": acct,
                         "created_at": now.timestamp() - 60, "ec_ids": []})
    for o in range(int(other_jobs_today)):
        jobs.append({"job_id": f"other-{o}", "workstream": "stage_a", "state": "completed", "account": "t",
                     "created_at": now.timestamp() - 60, "ec_ids": []})
    for r in range(int(running)):
        jobs.append({"job_id": f"run-{r}", "workstream": "production", "state": "running", "account": "x",
                     "created_at": now.timestamp() - 60})
    if unmeasured is None:
        return jobs, None
    return jobs, {j["job_id"] for j in jobs[int(unmeasured):]}


def starter_real(n_items_by_acct: dict, measured_today: float, measured_month: float, est_today: float, est_month: float,
                 running: int, made_today_by_acct: dict, caps: dict, posts_today_by_acct: dict | None = None,
                 other_jobs_today: int = 0, unmeasured: int | None = 0, now: datetime | None = None) -> dict:
    """The same question asked of the real job_starter.plan on a built snapshot. -> {acct: starts}."""
    now = now or T0.replace(hour=15)
    items, drafts, models, acct_keys = [], {}, {}, {}
    for acct, n in n_items_by_acct.items():
        models[acct] = "M1"
        acct_keys[acct] = [acct]
        for i in range(int(n)):
            key = f"slot:production:{acct}:{i}"
            iid = JS.item_id(key)
            items.append({"key": key, "profile_id": acct, "account": acct})
            drafts[iid] = {"complete": True, "ec_id": f"EC-{acct}-{i}",
                           "args": {"job_id": f"job-{acct}-{i}", "reel_cards": [{"ec_id": f"EC-{acct}-{i}"}],
                                    "plan": {"route": {"clips": [{"engine": "wan3_0"}]}}}}
    jobs, measured_ids = _today_jobs(now, made_today_by_acct, other_jobs_today, running, unmeasured)
    snap = {"jobs": jobs, "autoloop_on": True, "paid_pause": None, "measured_credits_today": measured_today,
            "measured_credits_month": measured_month, "items": items, "drafts": drafts, "models": models,
            "scope": {"M1": "auto"}, "account_keys": acct_keys, "post_cap": caps["post_cap"], "wake_items": {}, "engine": {},
            "posts_today": {str(k): int(v) for k, v in (posts_today_by_acct or {}).items()},
            "measured_jobs_today": sorted(measured_ids) if measured_ids is not None else None}
    state = {"switch": {"on": True, "daily_credit_limit": caps["credits_day"], "monthly_credit_limit": caps["credits_month"],
                        "max_running": caps["max_running"], "max_jobs_per_account_day": job_ceiling(caps),
                        "production_credit_share": prod_share(caps)},
             "ledger": {"items": _ledger(now, est_today, est_month)}}
    out = {}
    for d in JS.plan(snap, state, now):
        if d["action"] == "start":
            out[d["profile_id"]] = out.get(d["profile_id"], 0) + 1
    return out


# ------------------------------------------------------------------ the test credit room (Stage A hand-out), fast path and oracle
def test_room_fast(measured_today: float, measured_month: float, est_today: float, est_month: float, jobs_today: int,
                   unmeasured, prod_jobs_today: int, production_open: bool, caps: dict):
    """Fast path of job_starter.credit_room(kind="test")["n"] (SIM-4 / SIM-4b): how many more Reel jobs fit for a test now. While a
    proven vertical has open slots, production_credit_share x the daily cap minus what Production used today (max of the starter's
    own estimates and its Reel jobs today x EST) is not the tests'. None = no credit limit at all. measured_month is read rounded
    to the cent, as credit_room reads it (job_starter.month_credits)."""
    dl, ml = caps.get("credits_day"), caps.get("credits_month")
    if dl is None and ml is None:
        return None
    mm = round(float(measured_month), 2)
    used_d, used_m = JS.credits_used(measured_today, mm, est_today, est_month, jobs_today, _unmeasured_n(unmeasured, jobs_today))
    share, floor_left = prod_share(caps), 0.0
    if dl is not None and share > 0 and production_open:
        used_prod = max(float(est_today or 0), int(prod_jobs_today) * JS.EST_CREDITS_PER_JOB)
        floor_left = max(0.0, share * dl - used_prod)
    nd = JS.fits(None if dl is None else dl - floor_left, used_d)
    nm = JS.fits(ml, used_m)
    return min(x for x in (nd, nm) if x is not None)


def test_room_real(measured_today: float, measured_month: float, est_today: float, est_month: float, jobs_today: int,
                   unmeasured, prod_jobs_today: int, production_open: bool, caps: dict, now: datetime | None = None):
    """The same question asked of the real job_starter.credit_room(kind="test") with every input passed in. Its caps file is a
    temporary copy (JS.STATE pointed at a temp folder for the call only, in-process); state/ is never read or written here."""
    import json
    import tempfile
    now = now or T0.replace(hour=15)
    prod = min(int(prod_jobs_today), int(jobs_today))
    jobs, _ = _today_jobs(now, {"p": prod}, int(jobs_today) - prod, 0, 0)
    measured_ids = None if unmeasured is None else {j["job_id"] for j in jobs[int(unmeasured):]}
    today = now.strftime("%Y-%m-%d")
    first = today[:8] + "01"
    days = [{"day": today, "credits": float(measured_today)}]
    if first != today:
        days.insert(0, {"day": first, "credits": float(measured_month) - float(measured_today)})
    sw = {"on": False, "max_running": 2, "production_credit_share": prod_share(caps)}
    if caps.get("credits_day") is not None:
        sw["daily_credit_limit"] = caps["credits_day"]
    if caps.get("credits_month") is not None:
        sw["monthly_credit_limit"] = caps["credits_month"]
    old = JS.STATE
    with tempfile.TemporaryDirectory(prefix="sim_room_") as tmp:
        (Path(tmp) / "job_starter.json").write_text(json.dumps(sw), encoding="utf-8")
        try:
            JS.STATE = Path(tmp)
            r = JS.credit_room(now, kind="test", production_open=bool(production_open), jobs=jobs, history={"days": days},
                               led={"items": _ledger(now, est_today, est_month)}, measured_jobs=measured_ids)
        finally:
            JS.STATE = old
    return r.get("n")


def post_cap_state(posted: int, planned: int, cap: int) -> str:
    """R-POST-CAP state of one account-day through the real post_cap_count.count."""
    now = T0.replace(hour=20)
    posts = [{"profile_id": "a", "status": "published", "published_at": now.isoformat()} for _ in range(posted)]
    posts += [{"profile_id": "a", "status": "queued", "scheduled_for": (now + timedelta(hours=1)).isoformat()} for _ in range(planned)]
    rows = PCC.count(posts, cap, now)["rows"]
    return rows[0]["state"] if rows else "none"
