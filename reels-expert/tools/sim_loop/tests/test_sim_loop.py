"""Tests of the simulator itself (Dec 2 2026). Run: nice -n 19 .venv/bin/python -m unittest tools.sim_loop.tests.test_sim_loop -v

1 known answer: a fully deterministic machine gives the exact Reel count the caps and the credit balance allow (simupdate-1202:
  worked out from job_starter.EST_CREDITS_PER_JOB / DEFAULTS and params.CAPS, never a copied number)
2 cap logic: the engine's fast job-starter path equals the REAL core/job_starter.plan on 300 random snapshots (posted-or-queued
  cap, job ceiling, unreported jobs at the estimate); the test credit room equals the REAL credit_room(kind="test") on 300; each cap
  stops at the number worked out from the constants; the Production floor holds a Stage A hand-out when the room is 0
3 a fault really stops a step: Zernio down = 0 posts; Producer down / credits out = 0 jobs
4 the real verdict code is reached: reach under 3,000 waits; US-share misses are sized by the real fix_size
5 no live writes: state/ is untouched by a run
6 simfix2-1202: a Stage A hand-out makes at most the test credit room (SIM-7); qualification Reels of a model with a bank are
  BOTH copies at zero credits, an empty-bank model renders 6 masters once (SIM-8)
"""
from __future__ import annotations

import math
import os
import random
import unittest
from pathlib import Path

from tools.sim_loop import engine as EN
from tools.sim_loop import params as PR
from tools.sim_loop import policy as POL
from tools.sim_loop import lights as LI

ROOT = Path(__file__).resolve().parents[3]
EST = POL.JS.EST_CREDITS_PER_JOB          # simupdate-1202: every number below comes from the real module or the sim's params
CEIL = POL.job_ceiling({})                # SIM-3 job ceiling (job_starter.DEFAULTS)
SHARE = POL.prod_share({})                # SIM-4 Production credit share (job_starter.DEFAULTS)

# A deterministic machine: everything passes, every job spends exactly the starter's estimate (sd 0: no noise at all)
DET = {"p_job_complete": 1.0, "p_approve": 1.0, "p_sendback": 0.0, "p_post_gate": 1.0, "p_publish": 1.0,
       "credit_ln_mu": math.log(EST), "credit_ln_sd": 0.0, "review_lag_days": 0, "producer_pickup": 0.0,
       "account_target": 2, "acct_death_month": 0.0, "reel_ln_sd": 1e-9, "vert_attn_sd": 0.0, "acct_ln_sd": 0.0,
       "taps_per_view": 0.0, "births_per_week": 0.0}


def scen(**kw):
    return {"models": [{"name": "Scarlett", "scarlett": True}], "over": dict(DET), "days": 40, **kw}


def known_jobs(days: int, live: int = 2) -> list:
    """The known answer, worked out from the rules alone: the starter starts fits(day cap) jobs a day (each spends exactly its
    estimate), never more than the month cap, its demand (2 x the Production slots of each live account, a Stage A open on each)
    or the job ceiling; the balance (credit stock) drains by the job's credits and nothing renders once it is at 0; day 30 tops it
    up to the month cap."""
    caps, c = PR.CAPS, math.exp(math.log(EST))
    demand_acct = 2 * (caps["post_cap"] - caps["stage_a_per_day"])
    bal, month, out = float(caps["credit_stock"]), 0.0, []
    for d in range(days):
        if d % 30 == 0 and d > 0:
            bal, month = max(bal, float(caps["credits_month"])), 0.0
        k = min(POL.JS.fits(caps["credits_day"], 0.0), POL.JS.fits(caps["credits_month"], month), live * min(demand_acct, CEIL))
        n = 0
        while n < k and bal > 0:
            bal -= c
            month += c
            n += 1
        out.append(float(n))
    return out


class KnownAnswer(unittest.TestCase):
    def test_credit_cap_and_balance_give_the_exact_count(self):
        r = EN.Run(scen(), 1).run()
        jobs, want = r["k"]["jobs_started"], known_jobs(31)
        self.assertIn(0.0, want[:30], "the known answer must reach the empty balance inside the first month")
        self.assertEqual(want[:30], jobs[:30])
        self.assertEqual(sum(want[:30]), sum(r["k"]["posted"][:30]))           # everything passes: every job posts the same day
        self.assertAlmostEqual(sum(want[:30]) * math.exp(PR.P["acct_ln_mu"]["v"]), sum(r["k"]["views"][:30]), delta=1.0)
        self.assertEqual(want[30], jobs[30])                                    # day 30: topped up to the month cap

    def test_lifting_the_credit_caps_moves_the_bind_to_the_post_cap(self):
        r = EN.Run(scen(caps={"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}), 1).run()
        live, cap = 2, PR.CAPS["post_cap"]
        # SIM-3: the starter stops an account at R-POST-CAP Reels posted or queued today, its jobs at the ceiling; with every job
        # posting, the 2 live accounts fill their posting slots exactly (the post cap binds, not credits)
        self.assertLessEqual(max(r["k"]["jobs_started"]), live * CEIL)
        self.assertEqual(live * cap, max(r["k"]["posted"]))
        self.assertLessEqual(max(r["k"]["posted"]), live * cap)

    def test_an_account_with_its_slots_queued_starts_no_production_job(self):
        # SIM-3 in the engine: approved Reels waiting fill today's slots (queued to post), so the starter skips that account
        r = EN.Run(scen(caps={"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}), 1)
        a, b = [x for x in r.accts if x.state == "live"][:2]
        r.inv.setdefault(a.id, {})["prod"] = PR.CAPS["post_cap"]
        r.step_making(0)
        jobs = lambda x: sum(1 for q in r.queue_review if q[1] is x and q[2] == "prod")   # noqa: E731
        self.assertEqual(0, jobs(a))
        self.assertEqual(min(2 * PR.CAPS["post_cap"], CEIL), jobs(b))   # no queue, no credit limit: its demand or the ceiling


class CapLogic(unittest.TestCase):
    CAPS = {"credits_day": 150, "credits_month": 4000, "max_running": 2, "post_cap": 4}

    def test_fast_path_equals_real_job_starter_plan(self):
        rnd = random.Random(7)
        for _ in range(300):
            caps = {**self.CAPS, "max_running": rnd.choice([1, 2, 3, 50]), "credits_day": rnd.choice([60, 150, 400, 2000]),
                    "credits_month": rnd.choice([4000, 1e9]), "job_ceiling": rnd.choice([None, None, 0, 2, 5])}
            items = {f"a{i}": rnd.randint(0, 12) for i in range(rnd.randint(1, 4))}
            made = {a: rnd.randint(0, 11) for a in items}
            posts = {a: rnd.randint(0, 5) for a in items}
            other, running = rnd.choice([0, 1, 3]), rnd.choice([0, 0, 1, 2])
            jobs_today = sum(made.values()) + other + running
            est_t = float(rnd.choice([0, EST, 2 * EST]))
            args = (items, float(rnd.choice([0, 31, 100, 149])), float(rnd.choice([0, 1000, 3960])),
                    est_t, est_t + float(rnd.choice([0, 62, 500])), running, made, caps)
            kw = {"posts_today_by_acct": posts, "other_jobs_today": other,
                  "unmeasured": rnd.choice([None, 0, rnd.randint(0, jobs_today)])}
            self.assertEqual(POL.starter_fast(*args, **kw), POL.starter_real(*args, **kw), (args, kw))

    def test_test_room_fast_path_equals_real_credit_room(self):
        rnd = random.Random(11)
        for _ in range(300):
            caps = {"credits_day": rnd.choice([60, 150, 400, None]), "credits_month": rnd.choice([4000, 1e9, None]),
                    "prod_share": rnd.choice([None, 0.0, 0.3, 0.5, 1.0])}
            md = float(rnd.choice([0, 31.37, 100, 149]))
            jt = rnd.randint(0, 8)
            est_t = float(rnd.choice([0, EST, 3 * EST]))
            args = (md, md + float(rnd.choice([0, 1000, 3960.5])), est_t, est_t + float(rnd.choice([0, 40, 500])), jt,
                    rnd.choice([None, 0, rnd.randint(0, jt)]), rnd.randint(0, jt), rnd.choice([True, False]), caps)
            self.assertEqual(POL.test_room_fast(*args), POL.test_room_real(*args), args)

    def test_each_cap_stops_at_the_written_number(self):
        day, month, cap = self.CAPS["credits_day"], self.CAPS["credits_month"], self.CAPS["post_cap"]
        big = {**self.CAPS, "max_running": 99}
        lots = {**big, "credits_day": 1e6, "credits_month": 1e9}
        one = lambda n, a="a": {a: n} if n else {}   # noqa: E731
        self.assertEqual(one(int(day // EST)), POL.starter_fast({"a": 99}, 0, 0, 0, 0, 0, {}, big))               # the day cap
        self.assertEqual(one(int((day - 100) // EST)), POL.starter_fast({"a": 99}, 100, 100, 0, 0, 0, {}, big))   # 100 measured
        self.assertEqual(one(int((month - 3960) // EST)), POL.starter_fast({"a": 99}, 0, 3960, 0, 0, 0, {}, big))  # the month cap
        # C-MK12: 2 Production jobs today with no credit report yet count at the estimate each, on top of the 10 measured
        self.assertEqual(one(int((day - 10 - 2 * EST) // EST)),
                         POL.starter_fast({"a": 99}, 10, 10, 0, 0, 0, {"b": 2}, big, unmeasured=None))
        self.assertEqual(one(int((day - 10) // EST)), POL.starter_fast({"a": 99}, 10, 10, 0, 0, 0, {"b": 2}, big, unmeasured=0))
        # SIM-3: R-POST-CAP Reels posted or queued today stop the account; under it, its jobs stop at the ceiling
        self.assertEqual({}, POL.starter_fast({"a": 99}, 0, 0, 0, 0, 0, {}, lots, posts_today_by_acct={"a": cap}))
        self.assertEqual(one(CEIL), POL.starter_fast({"a": 99}, 0, 0, 0, 0, 0, {}, lots, posts_today_by_acct={"a": cap - 1}))
        made_a = max(0, CEIL - 3)
        self.assertEqual(one(CEIL - made_a), POL.starter_fast({"a": 99}, 0, 0, 0, 0, 0, {"a": made_a}, lots))
        self.assertEqual({"a": CEIL, "b": CEIL}, POL.starter_fast({"a": 99, "b": 99}, 0, 0, 0, 0, 0, {}, lots))
        self.assertEqual(one(min(self.CAPS["max_running"], int(day // EST))),
                         POL.starter_fast({"a": 99}, 0, 0, 0, 0, 0, {}, self.CAPS))                                # running cap
        self.assertEqual("at", POL.post_cap_state(4, 0, 4))
        self.assertEqual("planned over", POL.post_cap_state(3, 2, 4))


class FaultsStopSteps(unittest.TestCase):
    def test_zernio_down_posts_nothing(self):
        r = EN.Run(scen(faults=[{"kind": "zernio", "start": 10, "days": 3}]), 1).run()
        self.assertEqual([0.0, 0.0, 0.0], r["k"]["posted"][10:13])
        self.assertGreater(r["k"]["posted"][9], 0)
        self.assertGreater(r["k"]["posted"][13], 0)

    def test_producer_down_and_credits_out_start_no_job(self):
        for kind in ("producer", "hf_out"):
            r = EN.Run(scen(faults=[{"kind": kind, "start": 10, "days": 2}]), 1).run()
            self.assertEqual([0.0, 0.0], r["k"]["jobs_started"][10:12], kind)
            self.assertGreater(r["k"]["jobs_started"][12], 0, kind)

    def test_gemini_down_finishes_no_job(self):
        r = EN.Run(scen(faults=[{"kind": "gemini", "start": 10, "days": 1}]), 1).run()
        self.assertEqual(0.0, r["k"]["jobs_done"][10])
        self.assertGreater(r["k"]["jobs_done"][9], 0)


class RealVerdicts(unittest.TestCase):
    def rows(self, views, us, skip=30.0, rpv=0.6):
        return [{"views": v, "reach": v * rpv, "skip": skip, "us": u, "day": 0} for v, u in zip(views, us)]

    def test_reach_per_view_above_her_baseline_fails_attention(self):
        # the reached/views guardrail (signed Oct 25): a Reel whose reach/views is above her baseline's does not count
        v = POL.stage_a_verdict(self.rows([2000, 300] * 3, [35] * 6, rpv=0.7), 393, 270)
        self.assertEqual("ATTENTION", v["first_failed_kpi"])

    def test_reach_under_3000_waits(self):
        v = POL.stage_a_verdict(self.rows([600] * 6, [35] * 6), 393, 270)
        self.assertEqual(("WAIT", "FINISH_DECLARED_SAMPLE"), (v["gate_status"], v["next_action"]))

    def test_strong_reels_with_us_pass(self):
        v = POL.stage_a_verdict(self.rows([2000, 300] * 3, [35] * 6), 393, 270)
        self.assertEqual("PASS", v["gate_status"])

    def test_weak_reels_fail_attention(self):
        v = POL.stage_a_verdict(self.rows([1000, 900] * 3, [35] * 6, skip=50.0), 2000, 1200)
        self.assertEqual("ATTENTION", v["first_failed_kpi"])

    def test_at_todays_baseline_a_weak_batch_never_gets_a_verdict(self):
        # 393 views is her measured median: six Reels under 1.5x (590) reach at most ~2,100, under the 3,000 floor -> WAIT
        v = POL.stage_a_verdict(self.rows([580] * 6, [35] * 6, skip=50.0), 393, 270)
        self.assertEqual("WAIT", v["gate_status"])

    def test_fix_size_is_the_real_rule(self):
        mk = lambda us: [{"us": us, "reach": 1000}] * 6
        self.assertEqual("one_part", POL.fix_size(mk(26), 0)["size"])
        self.assertEqual("full", POL.fix_size(mk(15), 0)["size"])
        self.assertEqual("close", POL.fix_size(mk(8), 0)["size"])
        self.assertEqual("close", POL.fix_size(mk(26), 1)["size"])

    def test_stage_a_order_is_the_real_ranking(self):
        verts = {"C2": {"usable": 81}, "C5": {"usable": 454}, "V-1": {"usable": 94}, "C1": {"usable": 18}, "C3": {"usable": 7},
                 "V-6": {"usable": 120}}
        order = POL.stage_a_order("M1", verts, {"C1"}, {"C2", "C5"}, set(), set())
        self.assertEqual(["V-6", "V-1"], order)     # most usable first; failed, passed, production and under-18 skipped


class Accounts(unittest.TestCase):
    def test_every_model_that_needs_accounts_gets_some_of_the_weekly_capacity(self):
        sc = {"models": [{"name": "Scarlett", "scarlett": True}, {"name": "Vivian", "start": 0}], "days": 60,
              "over": {"account_target": 40, "accounts_per_week": 4}}
        r = EN.Run(sc, 2)
        r.run()
        made = {m: sum(1 for a in r.accts if a.model == m and a.born >= 0) for m in ("Scarlett", "Vivian")}
        self.assertGreater(made["Vivian"], 0, made)
        self.assertGreater(made["Scarlett"], 0, made)


class Fixes5b(unittest.TestCase):
    """The fixes built Dec 2 (simfix-1202, making2-1202). simupdate-1202: the Production floor is the real one (job_starter
    credit_room kind "test" at the Stage A hand-out), no longer the prod_floor stub."""

    def handout_day(self, caps: dict, spent: float, **scen):
        r = EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 5, "caps": caps,
                    "over": {"producer_pickup": 1.0, "p_job_complete": 1.0, "credit_ln_mu": math.log(EST), "credit_ln_sd": 0.0},
                    **scen}, 3)
        r.step_stage_a_open(0)
        tests = sum(1 for a in r.accts if a.test is not None)
        r.k["credits"][0] = spent                       # credits already measured today (another path)
        r.month_credits = spent
        r.step_making(0)
        return r.k, tests

    def test_floor_holds_a_stage_a_handout_when_the_test_room_is_0(self):
        day, design = PR.CAPS["credits_day"], 6
        spent = day * (1 - SHARE) - EST + 1           # one credit short of a test job under the floor; room left without it
        on, tests = self.handout_day({}, spent)          # the module's share: every hand-out is held, no test job starts
        self.assertGreaterEqual(tests, 1)
        self.assertEqual((tests, 0), (on["test_room_held"][0], on["jobs_stage_a"][0]))
        room_off = POL.JS.fits(day, spent)
        self.assertGreater(room_off, 0)
        self.assertLess(room_off, design)
        # simfix2-1202 SIM-7: the hand-out carries the room. No floor: the first hand-out makes room_off of its 6 Reels, the rest
        # wait for the next day's room; its jobs used the day's room, so the second hand-out is held
        off, _ = self.handout_day({"prod_share": 0.0}, spent)
        self.assertEqual((tests - 1, room_off), (off["test_room_held"][0], off["jobs_stage_a"][0]),
                         "red: the Producer made the whole batch past the room")
        self.assertEqual((0, design - room_off), (off["test_jobs_over_room"][0], off["test_reels_wait_room"][0]))
        # the code before SIM-7 (kept only to compare with SIM_REPORT section 8): the whole design, past the room
        old, _ = self.handout_day({"prod_share": 0.0}, spent, handout_unsized=True)
        self.assertEqual((tests - 1, design), (old["test_room_held"][0], old["jobs_stage_a"][0]))
        self.assertEqual(design - room_off, old["test_jobs_over_room"][0])

    def test_removed_stubs_refuse_loudly(self):
        for k in ("prod_floor", "posts_cap"):
            with self.assertRaises(KeyError):
                EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 5, k: 0.5}, 1)

    def test_clock_from_the_6th_approved_reel_never_voids_a_test_short_of_reels(self):
        sc = {"models": [{"name": "Scarlett", "scarlett": True}], "days": 90, "clock_from_6th": True,
              "caps": {"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}}
        r = EN.Run(sc, 5)
        r.run()
        short = [e for e in r.events if e[2] == "stage_a_no_result" and "short of Reels" in e[3]]
        self.assertEqual([], short)

    def test_a_weak_batch_closes_as_fail_after_7_days(self):
        sc = {"models": [{"name": "Scarlett", "scarlett": True}], "days": 120, "weak_fail_after": 7, "clock_from_6th": True,
              "caps": {"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}}
        r = EN.Run(sc, 6)
        r.run()
        self.assertTrue(any(e[2] == "stage_a_fail" and "weak batch" in e[3] for e in r.events))
        self.assertEqual(0, sum(1 for a in r.accts if a.test is not None and a.test.wait_since is not None
                                and r.days - 1 - a.test.wait_since > 7))


class RealFixes1202(unittest.TestCase):
    """simfix-1202: the switches clock_fix and reach_close call the REAL fixed functions (test_close.written_due, reach_floor_due)."""
    LIFT = {"credits_day": 1e9, "credits_month": 1e9, "credit_stock": 1e9}

    def test_old_clock_is_the_replaced_formula(self):
        self.assertEqual((5.5, 8.5), (POL.written_due_day(0), POL.written_due_day(3)))   # start + 3 days + 48 h + 12 h

    def test_fixed_clock_and_reach_rule_are_the_real_ones(self):
        self.assertEqual((10.0, 16.0), (POL.short_due_day(0), POL.short_due_day(2, 14)))
        self.assertEqual((False, True, False), (POL.reach_close(0, 1800, 6), POL.reach_close(0, 1800, 7), POL.reach_close(0, 3200, 30)))

    def test_clock_fix_voids_nothing_inside_its_limit_where_the_old_clock_did(self):
        sc = {"models": [{"name": "Scarlett", "scarlett": True}], "days": 90, "caps": self.LIFT}
        old = EN.Run(sc, 5)
        old.run()
        self.assertTrue(any(e[2] == "stage_a_no_result" and "short of Reels" in e[3] for e in old.events), "the seed must show the bug")
        new = EN.Run({**sc, "clock_fix": True, "short_days": 1000}, 5)
        new.run()
        self.assertEqual([], [e for e in new.events if e[2] == "stage_a_no_result" and "never made" in e[3]])

    def test_reach_close_frees_the_slot_7_days_after_the_last_reel(self):
        sc = {"models": [{"name": "Scarlett", "scarlett": True}], "days": 120, "caps": self.LIFT, "clock_fix": True}
        # simfix2-1202: SIM-8 moved the random stream (seed 6 no longer has a weak batch); the first of 20 seeds that has one is used
        for seed in range(1, 21):
            r = EN.Run({**sc, "reach_close": True}, seed)
            r.run()
            if sum(r.k["reach_close_fail"]) > 0:
                break
        self.assertGreater(sum(r.k["reach_close_fail"]), 0, "one of 20 seeds must show a weak batch")
        self.assertTrue(any(e[2] == "stage_a_fail" and "reach floor" in e[3] for e in r.events))
        self.assertEqual(0, sum(1 for a in r.accts if a.test is not None and a.test.status == "reading" and a.test.last_post is not None
                                and r.days - 1 - a.test.last_post > 7), "no batch waits past 7 days after its last Reel")
        off = EN.Run(sc, seed)
        off.run()
        self.assertEqual(0, sum(off.k["reach_close_fail"]), "off = as before")

    def test_carry_posted_keeps_a_voided_tests_posted_reels_for_the_same_vertical(self):
        for posted, want in ((True, 3), (False, 0)):
            r = EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 30, "clock_fix": True, "carry_voided": True,
                        "carry_posted": posted}, 7)
            a = next(x for x in r.accts if x.state == "live")
            r.step_stage_a_open(0)
            t = a.test
            t.rows = [{"views": 500.0, "reach": 350.0, "skip": 40.0, "us": 25.0, "day": 1}] * 3
            r._close(t, a, r.models[a.model], 3, "NO_RESULT", "Reels never made: Making")
            r.step_stage_a_open(4)
            self.assertEqual((t.vert, want), (a.test.vert, len(a.test.rows)), posted)


class QualificationCost(unittest.TestCase):
    """simfix2-1202 SIM-8: qualification Reels are paid renders only for a model with an empty bank, and then once.
    R-QUAL-BANK / R-QUAL-FLOW: a model with a bank (Scarlett) qualifies each new account with BOTH copies of bank Reels: zero
    credits, no Higgsfield job, no Review. MEASURED: 0 of 505 Higgsfield ledger rows (0 of 4,501 credits, Oct 29-Dec 1) were
    qualification; the Nov 9-10 sets for IG17/18/20/21 were 32 BOTH copies. R-QUAL-EMPTY-BANK: a new model with an empty bank makes
    6 masters ONCE through the paid job path; every account then gets its own copies."""
    GROW = {"account_target": 4, "accounts_per_week": 4}

    def test_a_bank_model_qualifies_accounts_at_zero_credits(self):
        r = EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 70, "over": dict(self.GROW)}, 4)
        r.run()
        self.assertGreater(sum(r.k["qual_started"]), 0, "the seed must start qualifications")
        self.assertEqual((0.0, 0.0), (sum(r.k["credits_qual"]), sum(r.k["jobs_qual"])),
                         "red: Scarlett's qualification Reels were charged as Higgsfield renders")
        self.assertGreaterEqual(sum(r.k["qual_copies"]), 6)
        self.assertTrue(any(e[2] in ("qualified", "replaced") for e in r.events), "accounts still reach their qualification verdict")

    def test_bank_copies_need_no_credit_balance(self):
        broke = {"credit_stock": 0, "monthly_topup_to_cap": False}
        r = EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 70, "caps": broke, "over": dict(self.GROW)}, 4)
        r.run()
        self.assertEqual(0.0, sum(r.k["jobs_started"]), "no balance: nothing renders")
        self.assertTrue(any(e[2] in ("qualified", "replaced") for e in r.events),
                        "red: with no credits no account could qualify, although its Reels cost none")

    def test_an_empty_bank_model_renders_6_masters_once(self):
        det = {**DET, **self.GROW, "account_target": 3}
        r = EN.Run({"models": [{"name": "Vivian", "start": 0}], "days": 70, "caps": {"credits_day": 1e9, "credits_month": 1e9,
                                                                                      "credit_stock": 1e9}, "over": det}, 4)
        r.run()
        qualifying = sum(r.k["qual_started"])
        self.assertGreaterEqual(qualifying, 3, "the seed must qualify several accounts")
        self.assertEqual(6, sum(r.k["jobs_qual"]), "red: every new account rendered its own 6 qualification Reels")
        self.assertEqual((6, "RULE"), (PR.P["qual_masters"]["v"], PR.P["qual_masters"]["label"]))   # 3 ideas x 2
        self.assertEqual(6, r.models["Vivian"].masters)
        self.assertTrue(r.models["Vivian"].bank, "her approved masters become her bank")
        self.assertGreaterEqual(sum(r.k["qual_copies"]), 6 * 2, "each account gets its own copies")

    def test_the_old_modelling_is_kept_only_as_a_switch(self):
        r = EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 70, "over": dict(self.GROW),
                    "qual_renders_all": True}, 4)
        r.run()
        self.assertGreater(sum(r.k["credits_qual"]), 0, "qual_renders_all = SIM_REPORT section 8's modelling (paid per account)")
        self.assertEqual(0.0, sum(r.k["qual_copies"]))


class Lights(unittest.TestCase):
    def test_known_lights(self):
        L = LI.check()
        self.assertEqual("loud", L["zernio"]["verdict"])
        self.assertEqual("loud", L["phone"]["verdict"])
        self.assertEqual("silent", L["gemini"]["verdict"])
        self.assertEqual("silent", L["producer"]["verdict"])


class NoLiveWrites(unittest.TestCase):
    def test_state_untouched(self):
        st = ROOT / "state"
        before = {p.name: p.stat().st_mtime for p in st.iterdir() if p.is_file() and p.name in (
            "campaigns.json", "job_starter.json", "fix_size.json", "test_design.json", "verticals.json", "stop_alarms.json")}
        EN.Run({"models": [{"name": "Scarlett", "scarlett": True}], "days": 30}, 3).run()
        LI.check()
        after = {n: (st / n).stat().st_mtime for n in before}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
