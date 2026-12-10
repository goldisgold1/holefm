"""pmfacc-1123 + accsplit-1123 (Vincent Nov 23: "the accounts stuff only need to reach 5 accounts", "the account goal is qualified
account goal"): both stops count against her account goal (state/account_demand.json snapshot target): Accounts = accounts past setup,
Qualify = accounts qualified. Spares no longer count. A stuck setup shows Accounts amber and stays In the way."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import pmf_ladder as P  # noqa: E402

M = {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state"}
FL = {"accounts": {"rows": [{"model": "Scarlett", "handle": "IG19", "step": 0, "stuck": True, "setup_day": 18},
                            {"model": "Scarlett", "handle": "a", "step": 2}, {"model": "Scarlett", "handle": "b", "step": 2}]},
      "stage_a": [], "production": [], "positioning": []}


def stp(out, k):
    return next(s for s in out["steps"] if s["key"] == k)


class Accounts(unittest.TestCase):
    def setUp(self):
        self.orig = P._demand

    def tearDown(self):
        P._demand = self.orig

    def test_set_up_and_qualified_against_the_goal(self):
        P._demand = lambda: {"M1": {"target": 5, "qualified": 2, "on_way": 1}}
        out = P.ladder(M, {}, FL, [], {}, "Vincent")
        a, q = stp(out, "accounts"), stp(out, "qualify")
        self.assertEqual(a["value"], "2 of 5 set up")
        self.assertEqual(a["state"], "warn")   # IG19 stuck in setup
        self.assertIn("5", a["decides"])
        self.assertNotIn("spares ready", a["decides"])
        self.assertEqual(q["value"], "2 of 5 qualified")
        self.assertEqual(q["state"], "active")
        self.assertIn("1 on the way", q["sub"])

    def test_done_at_goal(self):
        P._demand = lambda: {"M1": {"target": 2, "qualified": 2, "on_way": 0}}
        fl = {**FL, "accounts": {"rows": [r for r in FL["accounts"]["rows"] if not r.get("stuck")]}}
        out = P.ladder(M, {}, fl, [], {}, "Vincent")
        self.assertEqual((stp(out, "accounts")["state"], stp(out, "qualify")["state"]), ("done", "done"))

    def test_no_goal_on_record_falls_back(self):
        P._demand = lambda: {}
        self.assertIn("on record", stp(P.ladder(M, {}, FL, [], {}, "Vincent"), "accounts")["value"])


if __name__ == "__main__":
    unittest.main()
