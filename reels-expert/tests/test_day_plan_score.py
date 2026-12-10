"""Unit tests for core/day_plan_score.py (Station Z1)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))


class TestDayPlanScore(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(prefix="day-plan-score-")
        self.state = Path(self.td.name) / "state"
        self.state.mkdir(parents=True, exist_ok=True)
        self._env = mock.patch.dict(os.environ, {"DAY_PLAN_SCORE_STATE_DIR": str(self.state)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.td.cleanup()

    def _seed(self):
        plans = {
            "days": {
                "2026-12-02": {
                    "Vincent": [
                        {
                            "id": "flow", "title": "Daily workflow", "prio": 1, "shape": "flow",
                            "steps": [
                                {"id": "review-backup", "title": "Help clear Review", "prio": 1},
                                {"id": "decide", "title": "Answer Decisions inbox", "prio": 2},
                                {"id": "checkin", "title": "Evening check-in", "prio": 9},
                            ],
                        },
                        {"id": "top-1", "title": "Fix Pixel reads", "prio": 1},
                    ],
                    "Elle": [
                        {
                            "id": "flow", "title": "COO workflow", "prio": 1, "shape": "flow",
                            "steps": [
                                {"id": "review", "title": "Review finished Reels", "prio": 1},
                                {"id": "why-fail", "title": "Send top fail reason", "prio": 2},
                            ],
                        },
                        {"id": "t-1", "title": "Send carousels", "prio": 3},
                    ],
                }
            }
        }
        checkins = {
            "2026-12-02": {
                "Vincent": {"blocks": {"review-backup": True, "top-1": True}},
                "Elle": {"blocks": {"review": True}},
            }
        }
        (self.state / "day_plans.json").write_text(json.dumps(plans), encoding="utf-8")
        (self.state / "day_checkins.json").write_text(json.dumps(checkins), encoding="utf-8")

    def test_score_day_writes_day_plan_scores_json_and_is_readonly_on_inputs(self):
        import day_plan_score as DPS
        self._seed()
        plans_before = (self.state / "day_plans.json").read_text(encoding="utf-8")
        checkins_before = (self.state / "day_checkins.json").read_text(encoding="utf-8")

        res = DPS.score_day("2026-12-02", state_dir=self.state)
        # Planned items: Vincent (review-backup, decide, top-1 = 3; checkin excluded) + Elle (review, why-fail, t-1 = 3) => 6
        # Done items: Vincent (review-backup, top-1 = 2) + Elle (review = 1) => 3
        self.assertEqual(res["date"], "2026-12-02")
        self.assertEqual(res["planned"], 6)
        self.assertEqual(res["done"], 3)
        self.assertAlmostEqual(res["completion_rate"], 0.5, places=3)
        self.assertEqual(len(res["missed_top"]), 3)
        missed_ids = [m["id"] for m in res["missed_top"]]
        self.assertIn("decide", missed_ids)
        self.assertIn("why-fail", missed_ids)
        self.assertIn("t-1", missed_ids)

        out_path = self.state / "day_plan_scores.json"
        self.assertTrue(out_path.is_file())
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["latest"]["date"], "2026-12-02")
        self.assertEqual(saved["days"]["2026-12-02"]["done"], 3)

        # Strict read-only check on source files
        self.assertEqual((self.state / "day_plans.json").read_text(encoding="utf-8"), plans_before)
        self.assertEqual((self.state / "day_checkins.json").read_text(encoding="utf-8"), checkins_before)

    def test_missing_day_returns_none_completion_rate(self):
        import day_plan_score as DPS
        self._seed()
        res = DPS.score_day("2026-11-01", state_dir=self.state)
        self.assertEqual(res["planned"], 0)
        self.assertEqual(res["done"], 0)
        self.assertIsNone(res["completion_rate"])
        self.assertEqual(res["missed_top"], [])

    def test_inline_done_flag_counts_as_completed(self):
        import day_plan_score as DPS
        plans = {
            "days": {
                "2026-12-02": {
                    "Vincent": [
                        {"id": "b1", "title": "Task A", "prio": 1, "done": True},
                        {"id": "b2", "title": "Task B", "prio": 2, "status": "done"},
                        {"id": "b3", "title": "Task C", "prio": 3},
                    ]
                }
            }
        }
        (self.state / "day_plans.json").write_text(json.dumps(plans), encoding="utf-8")
        res = DPS.score_day("2026-12-02", state_dir=self.state)
        self.assertEqual(res["planned"], 3)
        self.assertEqual(res["done"], 2)
        self.assertAlmostEqual(res["completion_rate"], 0.667, places=3)
        self.assertEqual([m["id"] for m in res["missed_top"]], ["b3"])


if __name__ == "__main__":
    unittest.main()
