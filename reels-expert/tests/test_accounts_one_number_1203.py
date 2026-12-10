"""accounts1-1203: one number for "how many accounts to make" (Vincent Dec 3: "ok fix that"; brief audit-room/brief-accounts-one-number.md).
1 the pass rate counts only Qualification verdicts since R-QUAL-FLOW (Nov 8); setup failures and older results are shown, never counted;
  under 5 current verdicts = "too few results" + a labelled guess.
2 one demand number: target from R-CAPACITY (goal path: accounts in Production, this month and next), capped by the verticals in work
  (R-CAPACITY: 3 per account); steer.accounts_plan (capacity_check's source) carries demand's number, never its own.
3 no warm-up lead (LEAD_DAYS = 9 deleted): the lead is the qualification test's own length, measured from real tests or a labelled guess.
4 one line for Elle's HUD and Vincent's cockpit.
Temp state + stubs only. Run: python tests/test_accounts_one_number_1203.py"""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
spec = importlib.util.spec_from_file_location("account_demand", ROOT / "core" / "account_demand.py")
AD = importlib.util.module_from_spec(spec); sys.modules["account_demand"] = AD; spec.loader.exec_module(AD)


def prof(pid, at, passed=False, reason="Owner confirmed failed qualification", test_created=None, **kw):
    p = {"id": pid, "platform": "instagram", "created": at, "_passed": passed, "_test": test_created, **kw}
    if not passed:
        p["qualification_failure"] = {"reason": reason, "at": at}
    return p


def tests_for(profiles):
    out = []
    for p in profiles:
        if p.get("_test"):
            t = {"id": "camp_" + p["id"], "profile_id": p["id"], "ofm_stage": "account_qualification", "created": p["_test"]}
            t["qualification_read"] = {"decision": {"value": "QUALIFY" if p["_passed"] else "REPLACE", "at": p["created"]}}
            out.append(t)
    return out


def classify(p, ts):
    return {"qualified_ever": p["_passed"], "stage": "archived"}


# today's registry, Dec 3 (MEASURED shape): 2 owner passes Oct 13, 7 fails Oct 20-26, 1 disabled Oct 26, 1 Zernio connect Nov 28,
# 4 R1 fails Nov 15 on tests opened Nov 9-10 (after R-QUAL-FLOW)
REG = ([prof(f"pass{i}", "2026-10-13T00:00:00", True, test_created="2026-10-03T22:48:05") for i in range(2)]
       + [prof(f"oct{i}", "2026-10-20T06:34:38", test_created="2026-10-03T22:48:05") for i in range(7)]
       + [prof("dis", "2026-10-26T13:56:51", reason="Disabled (Elle 19:38 ICT); disqualified by Vincent 19:40 ICT",
               test_created="2026-10-20T13:32:46")]
       + [prof("ig_19", "2026-11-28T09:52:21", reason="Cannot connect to Zernio (Elle, 2026-11-28)")]
       + [prof(f"nov{i}", "2026-11-15T17:36:44", reason="", test_created=f"2026-11-0{9 + i // 3}T12:21:04") for i in range(4)])
PLAN = [{"model": "M1", "name": "Scarlett", "accounts_target": 4, "accounts_target_next": 6, "stage": "production", "clusters_in_work": 2},
        {"model": "M2", "name": "Vivian", "accounts_target": 0, "accounts_target_next": 0, "stage": "draft", "clusters_in_work": 0}]
LIVE = [{"profile_id": "q1", "qualified": True, "state": "production"}, {"profile_id": "q2", "qualified": True, "state": "stage_a"}]
OKRS = {"2026-12": {"objectives": [{"krs": [{"metric": "accounts_qualified", "target": 7}, {"metric": "accounts_producing", "target": 4}]}]},
        "2027-01": {"objectives": [{"krs": [{"metric": "accounts_qualified", "target": 10}]}]}}


def src(plan=None, profiles=None, accounts=None, pool=5, today="2026-12-03"):
    ps = REG if profiles is None else profiles
    return {"accounts": LIVE if accounts is None else accounts, "model_of": lambda pid: "M1", "profiles": ps, "tests": tests_for(ps),
            "classify": classify, "pool": pool, "first": "M1", "statuses": {"M1": "live", "M2": "draft"},
            "names": {"M1": "Scarlett"}, "plan": PLAN if plan is None else plan, "okrs": OKRS, "today": today, "per_account": 3}


class PassRate(unittest.TestCase):
    def test_only_current_verdicts_count(self):
        h = AD.history(REG, tests_for(REG), lambda pid: "M1", "M1", classify=classify, since=AD.QUAL_FLOW_SINCE, excluded=set())["M1"]
        self.assertEqual((h["passed"], h["failed"]), (0, 4))
        self.assertEqual((h["before_passed"], h["before_failed"]), (2, 7))
        self.assertEqual(h["setup"], 2)               # disabled + Zernio connect: shown, never in the pass rate

    def test_setup_words_are_not_a_qualification_read(self):
        for why in ("Cannot connect to Zernio (Elle, 2026-11-28)", "Login checkpoint, could not verify", "Account banned"):
            ps = [prof("x", "2026-11-20T00:00:00", reason=why, test_created="2026-11-12T00:00:00")]
            h = AD.history(ps, tests_for(ps), lambda pid: "M1", "M1", classify=classify, since=AD.QUAL_FLOW_SINCE, excluded=set())["M1"]
            self.assertEqual((h["failed"], h["setup"]), (0, 1), why)

    def test_under_five_is_too_few_and_a_labelled_guess(self):
        self.assertEqual(AD.MIN_RESULTS, 5)
        r = AD.pass_rate(0, 4)
        self.assertEqual((r["source"], r["pct"]), ("guess", 50))
        self.assertEqual(AD.pass_rate(1, 4)["source"], "measured")
        d = AD.demand(6, 2, 0, 0, 4)
        self.assertIn("too few results", d["math"]); self.assertIn("0 of 4", d["math"]); self.assertIn("guess", d["math"])


class OneNumber(unittest.TestCase):
    def setUp(self):
        p = Path(os.environ["ACCOUNT_DEMAND_STATE_DIR"]) / "account_demand.json"
        if p.exists():
            p.unlink()

    def test_target_is_r_capacity_goal_path_not_pool_or_qualified_okr(self):
        r = AD.view(src=src())["models"][0]
        self.assertEqual((r["target"], r["target_source"]), (6, "goals"))      # max(Dec 4, Jan 6) accounts in Production
        self.assertIn("R-CAPACITY", r["target_basis"])
        self.assertIn("7 qualified", r["math"])                                   # the other Goals number is shown, not used

    def test_cap_by_verticals_today(self):
        r = AD.view(src=src())["models"][0]
        # need 6 - 2 = 4; 0 of 4 -> guess 50% -> 8; verticals 2 in work / 3 per account = 1 account; 2 qualified -> room 0
        self.assertEqual((r["need"], r["uncapped"], r["make"], r["capped"]), (4, 8, 0, True))
        self.assertEqual((r["cap"]["clusters"], r["cap"]["accounts"], r["cap"]["room"]), (2, 1, 0))
        self.assertTrue(r["line"].startswith("Make 0"))
        self.assertIn("vertical", r["line"])
        self.assertIn("8", r["line"])

    def test_cap_room_divides_by_the_pass_rate(self):
        plan = [dict(PLAN[0], clusters_in_work=12)]                               # 12 / 3 = 4 accounts of lanes, 2 qualified -> 2 more
        r = AD.view(src=src(plan=plan))["models"][0]
        self.assertEqual((r["make"], r["capped"]), (4, True))                     # ceil(2 / 50%) = 4 (uncapped 8)
        plan = [dict(PLAN[0], clusters_in_work=30)]
        r = AD.view(src=src(plan=plan))["models"][0]
        self.assertEqual((r["make"], r["capped"]), (8, False))

    def test_unknown_verticals_say_so_never_cap_to_zero(self):
        plan = [{k: v for k, v in PLAN[0].items() if k != "clusters_in_work"}]
        r = AD.view(src=src(plan=plan))["models"][0]
        self.assertEqual((r["make"], r["capped"]), (8, False))
        self.assertIn("not read", r["line"])

    def test_on_the_way_counts_out_after_the_rate(self):
        acc = LIVE + [{"profile_id": "s1", "qualified": False, "state": "not_started"}]
        plan = [dict(PLAN[0], clusters_in_work=30)]
        r = AD.view(src=src(plan=plan, accounts=acc))["models"][0]
        self.assertEqual(r["make"], 7)                                            # R-ACCOUNT-DEMAND: ceil(4 / 50%) - 1 on the way

    def test_no_warmup_lead_constant_and_lead_is_the_test_length(self):
        self.assertFalse(hasattr(AD, "LEAD_DAYS"))
        g = AD.lead_time([])
        self.assertEqual((g["days"], g["source"]), (5, "guess"))                 # R-QUAL 6 Reels at 2 a day + 48 h read
        rows = [{"created": f"2026-11-0{i}T00:00:00", "qualification_read": {"decision": {"value": "REPLACE", "at": f"2026-11-1{i}T00:00:00"}}}
                for i in range(1, 6)]
        m = AD.lead_time(rows)
        self.assertEqual((m["days"], m["source"], m["n"]), (10, "measured", 5))

    def test_pace_runs_to_month_end_minus_the_test_length(self):
        plan = [dict(PLAN[0], clusters_in_work=30)]
        r = AD.view(src=src(plan=plan))["models"][0]
        p = r["pace"]
        self.assertEqual((p["last_start"], p["lead_days"], p["lead_source"]), ("2026-12-26", 5, "guess"))
        self.assertNotIn("warm-up", r["math"])

    def test_capped_zero_has_no_pace_and_start_refuses_with_the_cap(self):
        r = AD.view(src=src())["models"][0]
        self.assertIsNone(r["pace"])
        with self.assertRaises(ValueError) as e:
            AD.start("Elle", "M1", "req-123456", create=lambda p: p, assign=lambda *a, **k: None, profiles=[], src=src())
        self.assertIn("vertical", str(e.exception))

    def test_steer_carries_demand_number_not_its_own(self):
        spec2 = importlib.util.spec_from_file_location("steer", ROOT / "core" / "steer.py")
        ST = importlib.util.module_from_spec(spec2); sys.modules["steer"] = ST; spec2.loader.exec_module(ST)
        ST._first_id = lambda: "M1"
        ST._models_default = lambda: [{"id": "M1", "name": "Scarlett", "first": True, "status": "live"}]
        goals = [{"id": "accounts_producing-2026-12", "metric": "accounts_producing", "target": 4, "period": {"kind": "month", "month": "2026-12"}},
                 {"id": "accounts_producing-2027-01", "metric": "accounts_producing", "target": 6, "period": {"kind": "month", "month": "2027-01"}}]
        pe = types.SimpleNamespace(build=lambda: {"accounts": [dict(a, production_clusters=2) for a in LIVE[:1]] + LIVE[1:]})
        sr = types.SimpleNamespace(view=lambda: {"next": []})
        real = AD.sources
        AD.sources = lambda accounts=None, plan=None, model_of=None: src(plan=plan, accounts=accounts)
        try:
            p = ST.accounts_plan(pe=pe, sr=sr, model_of=lambda pid: "M1", goals=goals, month="2026-12")
            r = p["models"][0]
            self.assertEqual(r["new_accounts_to_start"], r["demand"]["make"])
            self.assertEqual(r["new_accounts_needed"], r["demand"]["make"])
            p2 = ST.accounts_plan(pe=pe, sr=sr, model_of=lambda pid: "M1", goals=goals, month="2026-12", demand=False)
            self.assertIsNone(p2["models"][0]["new_accounts_to_start"])        # no second number when demand is not read
            self.assertEqual(p2["models"][0]["clusters_short"], 16)             # the verticals gap stays capacity's
        finally:
            AD.sources = real

    def test_coo_card_shows_the_one_line_even_when_capped_to_zero(self):
        import coo_hud as C
        row = AD.view(src=src())["models"][0]
        rows = [x for x in C._do_now({"demand": {"models": [row]}}) if x.get("key") == "accounts"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["n"], 0)
        self.assertIn(row["line"], rows[0]["sub"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
