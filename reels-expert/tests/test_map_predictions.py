"""Unit tests for core/map_predictions.py and judge.py / test_picker.py wiring."""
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


class TestMapPredictions(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(prefix="map-preds-")
        self.state = Path(self.td.name) / "state"
        self.state.mkdir(parents=True, exist_ok=True)
        self._env = mock.patch.dict(os.environ, {"MAP_PREDICTIONS_STATE_DIR": str(self.state)})
        self._env.start()
        # Seed market_scores.json with one strong vertical and one weak vertical
        scores = {
            "at": "2026-12-03T00:00:00Z",
            "reel": {
                "MR13": {"median_x": 4.5, "outlier_rate": 0.6, "trend": "rising"},
                "MR99": {"median_x": 1.1, "outlier_rate": 0.1, "trend": "flat"},
            },
        }
        (self.state / "market_scores.json").write_text(json.dumps(scores), encoding="utf-8")

    def tearDown(self):
        self._env.stop()
        self.td.cleanup()

    def test_record_derives_score_and_is_frozen_once_logged(self):
        import map_predictions as MP
        p1 = MP.record("camp_0101", "MR13", model="M1", state_dir=self.state)
        self.assertEqual(p1["test_id"], "camp_0101")
        self.assertEqual(p1["vertical"], "MR13")
        self.assertEqual(p1["model"], "M1")
        self.assertEqual(p1["predicted_score"], 4.5)
        self.assertTrue(p1["predicted_pass"])
        self.assertTrue(p1["at"])
        self.assertTrue((self.state / "map_predictions.json").is_file())

        # Re-recording same test_id does NOT overwrite original prediction
        p2 = MP.record("camp_0101", "MR99", model="M1", predicted_score=0.5, predicted_pass=False, state_dir=self.state)
        self.assertEqual(p2["vertical"], "MR13")
        self.assertTrue(p2["predicted_pass"])

    def test_record_weak_vertical_predicts_fail(self):
        import map_predictions as MP
        p = MP.record("camp_0102", "MR99", model="M1", state_dir=self.state)
        self.assertEqual(p["predicted_score"], 1.1)
        self.assertFalse(p["predicted_pass"])

    def test_judge_prediction_and_map_trust_use_map_predictions_store(self):
        import map_predictions as MP
        import judge as J
        MP.record("camp_0201", "MR13", model="M1", state_dir=self.state)  # predicted_pass=True
        MP.record("camp_0202", "MR99", model="M1", state_dir=self.state)  # predicted_pass=False

        # Build cards using judge.build_card: camp_0201 passes (hit), camp_0202 passes (miss)
        cards_path = self.state / "verdict_cards.json"
        with mock.patch.object(J, "CARDS", cards_path):
            c1 = J.build_card(
                {"id": "camp_0201", "ofm_stage": "stage_a", "profile_id": "acc1"},
                {"value": "PASS", "by": "judge", "at": "2026-12-03T10:00:00Z"},
                srcs={}, meta={"model": "M1"},
            )
            c2 = J.build_card(
                {"id": "camp_0202", "ofm_stage": "stage_a", "profile_id": "acc1"},
                {"value": "PASS", "by": "judge", "at": "2026-12-03T10:05:00Z"},
                srcs={}, meta={"model": "M1"},
            )
            self.assertEqual(c1["prediction"]["source"], "map_predictions")
            self.assertTrue(c1["prediction_hit"])
            self.assertFalse(c2["prediction_hit"])

            cards_path.write_text(json.dumps({"cards": {"camp_0201": c1, "camp_0202": c2}}), encoding="utf-8")
            mt = J.map_trust()
            self.assertEqual(mt["n"], 2)
            self.assertEqual(mt["hits"], 1)
            self.assertAlmostEqual(mt["rate"], 0.5, places=3)

    def test_judge_map_trust_scores_existing_card_without_rewrite(self):
        import map_predictions as MP
        import judge as J
        MP.record("camp_0301", "MR13", model="M1", state_dir=self.state)  # predicted_pass=True
        cards_path = self.state / "verdict_cards.json"
        # Existing card had prediction_hit=None before map_predictions existed
        cards_path.write_text(json.dumps({
            "cards": {
                "camp_0301": {"test_id": "camp_0301", "result": "pass", "prediction": None, "prediction_hit": None}
            }
        }), encoding="utf-8")
        with mock.patch.object(J, "CARDS", cards_path):
            mt = J.map_trust()
            self.assertEqual(mt["n"], 1)
            self.assertEqual(mt["hits"], 1)
            self.assertAlmostEqual(mt["rate"], 1.0, places=3)

    def test_test_picker_records_prediction_for_open_stage_a(self):
        import map_predictions as MP
        import test_picker as TP
        (self.state / "verdict_cards.json").write_text(json.dumps({"cards": {}}), encoding="utf-8")
        (self.state / "pmf_pos_funnel.json").write_text(json.dumps({
            "2026-12-03": {
                "accounts": [{
                    "profile_id": "acc1",
                    "handle": "@scarlett",
                    "model": "M1",
                    "values": {},
                    "stage": {"key": "stage_a", "test_id": "camp_0401", "cluster": "MR13"},
                    "production": {"state": "idle", "clusters": []},
                }]
            }
        }), encoding="utf-8")
        with mock.patch.object(TP, "STATE", self.state), \
             mock.patch.object(TP, "OUT", self.state / "test_picks.json"):
            TP.today(dry=False)
        p = MP.get("camp_0401", state_dir=self.state)
        self.assertIsNotNone(p)
        self.assertEqual(p["vertical"], "MR13")
        self.assertTrue(p["predicted_pass"])


if __name__ == "__main__":
    unittest.main()
