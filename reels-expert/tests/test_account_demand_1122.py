"""coohud-1122 Task 2: account demand math (pure). Vincent Nov 22: "we never know how much account get qualifies its random , so
elle decide the number? to get to 5 account qualifies?". need = target - qualified; make = ceil(need / pass rate) - on the way.
Run: sudo -u admin python3 tests/test_account_demand_1122.py"""
import os
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core")]
import account_demand as AD  # noqa: E402


class T(unittest.TestCase):
    def test_live_numbers_nov22(self):            # Scarlett: target 4, 2 qualified, 1 in Setup, history 2 passed / 12 failed
        d = AD.demand(4, 2, 1, 2, 12)
        self.assertEqual((d["need"], d["raw"], d["make"]), (2, 14, 13))   # 14, never 15 (float trap)
        self.assertEqual(d["rate"]["source"], "measured"); self.assertEqual(d["rate"]["pct"], 14)
        self.assertEqual(d["title"], "Make 13 new accounts (target 4: 2 qualified, 1 on the way)")
        # accounts1-1203: one line (need, pass rate + its sample, on the way, cap)
        self.assertEqual(d["line"], "Make 13 · need 2 more (4 − 2 qualified) · pass rate 14% (2 of 14 since Nov 8) → 14 − 1 on the way = 13"
                                    " · verticals in work not read: no cap")

    def test_float_trap_is_integer_math(self):
        self.assertEqual(AD.pass_rate(2, 12)["rate"], Fraction(1, 7))
        self.assertEqual(AD.demand(2, 0, 0, 2, 12)["raw"], 14)

    def test_guess_until_five_results(self):                          # accounts1-1203 brief: under 5 = "too few results" (was 10)
        d = AD.demand(4, 2, 0, 1, 3)                                      # 4 results
        self.assertEqual(d["rate"]["source"], "guess"); self.assertEqual(d["make"], 4)
        self.assertIn("too few results (1 of 4 since Nov 8), guess 50%", d["math"])
        self.assertEqual(AD.pass_rate(2, 3)["source"], "measured")        # exactly 5 = measured

    def test_zero_passes_floors_at_ten_percent(self):
        d = AD.demand(1, 0, 0, 0, 12)
        self.assertEqual((d["rate"]["source"], d["make"]), ("floor", 10))
        self.assertIn("pass rate 10% (floor: 0 of 12 since Nov 8)", d["math"])

    def test_target_reached_hides_the_card(self):
        for q in (4, 5):
            d = AD.demand(4, q, 2, 2, 12); self.assertEqual(d["make"], 0); self.assertFalse(d["show"])

    def test_on_the_way_covers_the_need(self):
        d = AD.demand(4, 2, 20, 2, 12); self.assertEqual(d["make"], 0); self.assertFalse(d["show"])

    def test_no_target_no_card(self):
        self.assertFalse(AD.demand(None, 2, 0, 2, 12)["show"])

    def test_a_failure_raises_demand(self):       # one on-the-way account fails: on_way 1 -> 0, failed 12 -> 13
        self.assertGreater(AD.demand(4, 2, 0, 2, 13)["make"], AD.demand(4, 2, 1, 2, 12)["make"])

    def test_override_wins_and_is_shown(self):
        ov = {"make": 6, "by": "Elle", "at": "2026-11-22T04:00:00Z", "why": "only 6 phones free"}
        d = AD.demand(4, 2, 1, 2, 12, override=ov)
        self.assertEqual((d["make"], d["raw"]), (6, 14)); self.assertEqual(d["override"]["by"], "Elle")
        self.assertIn("Elle", d["math"])

    def test_one_account_singular(self):
        self.assertEqual(AD.demand(3, 2, 1, 3, 3)["title"], "Make 1 new account (target 3: 2 qualified, 1 on the way)")


if __name__ == "__main__":
    unittest.main()
