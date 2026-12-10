"""wrapup-1202 C-MN12: the money guard's path is each model's own monthly goal (state/models.json goal_month_usd, Vincent Nov 26:
"4 models that each do 5k per months"), pro-rata to the day; the hard-coded R-POLARIS table ($2K Nov, $7K Dec) is gone."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import model_sheet as SH  # noqa: E402
import persona_reads as PR  # noqa: E402

DEC15 = datetime(2026, 12, 15, 5, 0, tzinfo=timezone.utc)   # 12:00 ICT Dec 15: 15 of 31 days gone


def models(goal, src="none"):
    return {"models": {"M1": {"name": "Scarlett", "goal_month_usd": goal, "offer_source": src, "workshop": {}}}}


class Guard(unittest.TestCase):
    def test_her_goal_is_the_path(self):
        g = PR.money_guard(net=2600, month="2026-12", day_share=0.5, money_verdict=None, month_target=5000)
        self.assertTrue(g["on_path"])
        self.assertTrue(g["protected"])
        self.assertEqual((g["path_to_date"], g["month_target"], g["next_target"]), (2500, 5000, 5000))
        g = PR.money_guard(net=2400, month="2026-12", day_share=0.5, money_verdict=None, month_target=5000)
        self.assertFalse(g["on_path"])

    def test_no_goal_means_no_path(self):
        for t in (None, 0, -5, "x"):
            g = PR.money_guard(net=99999, month="2026-12", day_share=0.5, money_verdict=None, month_target=t)
            self.assertFalse(g["on_path"], t)
            self.assertIsNone(g["month_target"], t)
            self.assertIn("no monthly goal", g["note"], t)

    def test_the_hard_coded_table_is_gone(self):
        self.assertFalse(hasattr(PR, "POLARIS_PATH"))

    def test_live_guard_reads_each_models_goal(self):
        for goal in (5000.0, 7000.0, 1234.0):
            g = PR.live_money_guard("M1", models=models(goal), now=DEC15)
            self.assertEqual(g["month_target"], goal)
            self.assertEqual(g["path_to_date"], round(goal * 15 / 31))
            self.assertEqual(g["month"], "2026-12")

    def test_live_guard_without_a_goal(self):
        g = PR.live_money_guard("M1", models=models(None), now=DEC15)
        self.assertIsNone(g["month_target"])
        self.assertFalse(g["on_path"])

    def test_sheet_next_month_is_her_goal(self):
        # the sheet's money strip itself is covered by tests/test_sheet_board_1125.py SB7 (next_target = the same monthly goal)
        guard = PR.money_guard(net=1000, month="2026-12", day_share=0.5, money_verdict=None, month_target=5000)
        self.assertEqual(guard["next_target"], 5000)
        self.assertNotIn("POLARIS_PATH", open(SH.__file__, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
