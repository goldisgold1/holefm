"""coohud-1122 Task 3: live count, target, override, hourly run; the cockpit carries the same number. Temp state + stubs only.
Run: sudo -u admin python3 tests/test_account_demand_live_1122.py [path/to/account_demand.py]"""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else ROOT / "core" / "account_demand.py"
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
spec = importlib.util.spec_from_file_location("account_demand", SRC)
AD = importlib.util.module_from_spec(spec); sys.modules["account_demand"] = AD; spec.loader.exec_module(AD)
# accounts1-1203: the pass rate counts only verdicts since R-QUAL-FLOW (Nov 8; tests/test_accounts_one_number_1203.py proves the cut).
# These October fixtures test the count / override / run mechanics, so the cut moves before them here.
AD.QUAL_FLOW_SINCE = "2026-01-01"

ACCOUNTS = [{"profile_id": "a1", "qualified": True, "state": "production"},
            {"profile_id": "a2", "qualified": True, "state": "stage_a"},
            {"profile_id": "a3", "qualified": False, "state": "not_started"},
            {"profile_id": "a5", "qualified": False, "state": "failed_qualification"}]


def prof(pid, kind, day, platform="instagram", bonus=False):
    p = {"id": pid, "platform": platform, "created": f"2026-10-{day:02d}T00:00:00", "_k": kind}
    if bonus:
        p["bonus_of"] = "a1"
    if kind == "failed":
        p["qualification_failure"] = {"at": f"2026-10-{day:02d}T12:00:00"}
    return p


def registry(extra_failed=0, passes_recent=False):
    ps = [prof(f"p{i}", "passed", 28 if passes_recent else 1 + i) for i in range(2)]
    ps += [prof(f"f{i:02d}", "failed", 5 + i) for i in range(12 + extra_failed)]
    ps += [prof(f"n{i}", "never", 3) for i in range(5)]
    ps += [prof(f"fb{i}", "failed", 4, platform="facebook") for i in range(3)]
    ps += [prof("b1", "failed", 4, bonus=True)]
    return ps


def classify(p, tests):
    return {"qualified_ever": p.get("_k") == "passed", "stage": "archived"}


def src(extra_failed=0, plan=None, accounts=ACCOUNTS, passes_recent=False, pool=None):
    return {"accounts": accounts, "model_of": lambda pid: "M1", "profiles": registry(extra_failed, passes_recent), "tests": [],
            "classify": classify, "pool": pool, "first": "M1", "statuses": {"M1": "live", "M2": "draft"},
            "names": {"M1": "Scarlett", "M2": "Vivian"},
            "plan": plan or [{"model": "M1", "name": "Scarlett", "accounts_target": 2, "accounts_target_next": 4, "stage": "production"},
                             {"model": "M2", "name": "Vivian", "accounts_target": None, "accounts_target_next": None, "stage": "draft"}]}


class Live(unittest.TestCase):
    def setUp(self):
        p = Path(os.environ["ACCOUNT_DEMAND_STATE_DIR"]) / "account_demand.json"
        if p.exists():
            p.unlink()

    def test_counts(self):
        c = AD.counts(ACCOUNTS + [{"profile_id": "a4", "qualified": False, "state": "qualifying"}], lambda pid: "M1")
        self.assertEqual(c, {"M1": {"qualified": 2, "on_way": 2}})

    def test_history_registry_shape(self):
        h = AD.history(registry(), [], lambda pid: "M1", "M1", classify=classify)["M1"]
        self.assertEqual((h["passed_all"], h["failed_all"]), (2, 12))
        self.assertEqual((h["passed"], h["failed"]), (2, 12))     # last 20 results (Vincent Nov 22): all 14 count
        h2 = AD.history(registry(passes_recent=True), [], lambda pid: "M1", "M1", classify=classify)["M1"]
        self.assertEqual((h2["passed"], h2["failed"]), (2, 12))   # window 20 holds all 14

    def test_history_skips_qualifying_now(self):
        ps = [{"id": "q", "platform": "instagram", "qualification_failure": {"at": "2026-10-01"}}]
        h = AD.history(ps, [], lambda pid: "M1", "M1", classify=lambda p, t: {"qualified_ever": False, "stage": "qualifying"})
        self.assertEqual(h, {})

    def test_resolve_target(self):
        row = {"accounts_target": 2, "accounts_target_next": 4}
        st = {"targets": {"M1": {"n": 5, "by": "Vincent", "at": "x"}}}
        self.assertEqual(AD.resolve_target("M1", st, row)["n"], 5)
        self.assertEqual(AD.resolve_target("M1", st, row)["source"], "vincent")
        self.assertEqual((AD.resolve_target("M1", {}, row)["n"], AD.resolve_target("M1", {}, row)["source"]), (4, "goals"))
        self.assertIn("R-CAPACITY", AD.resolve_target("M1", {}, row)["basis"])               # accounts1-1203: no pool target, one place
        self.assertEqual(AD.resolve_target("M1", {}, row)["which"], "next")
        self.assertEqual(AD.resolve_target("M1", {}, {"accounts_target": None, "accounts_target_next": None})["source"], "none")

    def test_set_target_vincent_only(self):
        with self.assertRaises(PermissionError):
            AD.set_target("Elle", "M1", 5, "we need 5")
        with self.assertRaises(ValueError):
            AD.set_target("Vincent", "M1", 5, "")
        AD.set_target("Vincent", "M1", 5, "we need 5 accoiunt qualifies")
        r = AD.view(src=src())["models"][0]
        self.assertEqual((r["target"], r["target_source"]), (5, "vincent"))
        AD.set_target("Vincent", "M1", None, "")
        self.assertEqual(AD.view(src=src())["models"][0]["target"], 4)

    def test_override_needs_why_and_person(self):
        with self.assertRaises(ValueError):
            AD.set_override("Elle", "M1", 6, "")
        with self.assertRaises(PermissionError):
            AD.set_override("Rosie", "M1", 6, "phones")

    def test_run_clears_override_after_a_failure(self):
        AD.set_override("Elle", "M1", 6, "only 6 phones free", src=src())
        out = AD.run(src=src())
        self.assertEqual(out["snapshot"]["models"][0]["make"], 6)
        out = AD.run(src=src(extra_failed=1))
        self.assertEqual(out["cleared"], ["M1"])
        self.assertNotEqual(out["snapshot"]["models"][0]["make"], 6)
        self.assertIn("override cleared: a qualification failed", [x["line"] for x in AD.load()["log"]])

    def test_view_live_numbers_and_no_draft(self):
        v = AD.view(src=src())
        self.assertEqual([r["model"] for r in v["models"]], ["M1"])
        r = v["models"][0]   # target 4 (goal path), 2 qualified, 1 on the way, last 10 = 0 passed -> floor 10%: raw 20, make 19
        self.assertEqual((r["target"], r["qualified"], r["on_way"], r["raw"], r["make"], r["rate"]["source"]), (4, 2, 1, 14, 13, "measured"))
        self.assertEqual(AD.view(src=src(pool=5))["models"][0]["target"], 4)    # accounts1-1203: the pool target is not a target

    def test_run_dry_writes_nothing(self):
        AD.run(src=src(), dry=True)
        self.assertIsNone(AD.load()["snapshot"])
        AD.run(src=src())
        self.assertEqual(AD.load()["snapshot"]["models"][0]["make"], 13)

    def test_cockpit_rows_carry_the_same_demand(self):
        spec2 = importlib.util.spec_from_file_location("steer", ROOT / "core" / "steer.py")
        ST = importlib.util.module_from_spec(spec2); sys.modules["steer"] = ST; spec2.loader.exec_module(ST)
        ST._first_id = lambda: "M1"
        ST._models_default = lambda: [{"id": "M1", "name": "Scarlett", "first": True, "status": "live"}]
        goals = [{"id": "accounts_producing-2026-11", "metric": "accounts_producing", "target": 2, "period": {"kind": "month", "month": "2026-11"}},
                 {"id": "accounts_producing-2026-12", "metric": "accounts_producing", "target": 4, "period": {"kind": "month", "month": "2026-12"}}]
        pe = types.SimpleNamespace(build=lambda: {"accounts": ACCOUNTS})
        sr = types.SimpleNamespace(view=lambda: {"next": []})
        seen = {}
        real = AD.sources

        def stub_sources(accounts=None, plan=None, model_of=None):
            s = src(plan=plan, accounts=accounts)
            seen["src"] = s
            return s

        def broken(**k):
            raise RuntimeError("boom")
        AD.sources = stub_sources
        try:
            p = ST.accounts_plan(pe=pe, sr=sr, model_of=lambda pid: "M1", goals=goals, month="2026-11")
            r = next(x for x in p["models"] if x["model"] == "M1")
            self.assertIn("demand", r)
            want = next(x for x in AD.view(src=seen["src"])["models"] if x["model"] == "M1")
            keys = ("make", "raw", "target", "qualified", "on_way", "title", "math")
            self.assertEqual({k: r["demand"][k] for k in keys}, {k: want[k] for k in keys})
            p2 = ST.accounts_plan(pe=pe, sr=sr, model_of=lambda pid: "M1", goals=goals, month="2026-11", demand=False)
            self.assertNotIn("demand", p2["models"][0])
            AD.sources = broken
            p3 = ST.accounts_plan(pe=pe, sr=sr, model_of=lambda pid: "M1", goals=goals, month="2026-11")
            self.assertIsNone(p3["models"][0].get("demand"))      # a demand failure never breaks the cockpit
            self.assertIn("accounts_target", p3["models"][0])
        finally:
            AD.sources = real


if __name__ == "__main__":
    unittest.main()
