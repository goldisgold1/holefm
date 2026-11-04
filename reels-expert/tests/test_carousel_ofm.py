from __future__ import annotations

import unittest

from core import carousel_ofm as CO


def payload(stage="stage_a"):
    return {
        "stage": stage,
        "validation": {"tracking_valid": True, "account_healthy": True,
                       "fixed_conditions_valid": True},
        "sample": {"posts": 9, "combined_reach": 5000, "read_age_days": 7,
                   "equal_age_complete": True, "sample_complete": True},
        "metrics": {"frozen_baseline_median_reach": 1000, "batch_median_reach": 1600,
                    "usr_numerator": 1400, "usr_denominator": 4000,
                    "pvr_numerator": 120, "pvr_denominator": 4000},
    }


class CarouselOfmTests(unittest.TestCase):
    def test_incomplete_batch_waits(self):
        p = payload(); p["sample"]["posts"] = 8
        self.assertEqual("WAIT", CO.evaluate(p)["gate_status"])

    def test_missing_raw_counts_is_unscored(self):
        p = payload(); p["metrics"].pop("usr_numerator")
        self.assertEqual("UNSCORED", CO.evaluate(p)["gate_status"])

    def test_first_failed_kpi_order_is_attention_then_usr_then_pvr(self):
        p = payload(); p["metrics"]["batch_median_reach"] = 1200
        self.assertEqual("ATTENTION", CO.evaluate(p)["first_failed_kpi"])
        p = payload(); p["metrics"]["usr_numerator"] = 800
        self.assertEqual("USR", CO.evaluate(p)["first_failed_kpi"])
        p = payload(); p["metrics"]["pvr_numerator"] = 40
        self.assertEqual("PVR", CO.evaluate(p)["first_failed_kpi"])

    def test_pass_remains_carousel_only_and_protects_reel_production(self):
        result = CO.evaluate(payload())
        self.assertEqual("PASS", result["gate_status"])
        self.assertFalse(result["reel_cluster_pass_eligible"])
        self.assertTrue(result["protected_reel_production"])
        self.assertIn("AWARD_REEL_CLUSTER_PASS", result["prohibited_actions"])

    def test_first_nine_establish_baseline_not_win(self):
        p = payload("baseline")
        p["metrics"] = {"batch_median_reach": 900}
        result = CO.evaluate(p)
        self.assertEqual("CAROUSEL_BASELINE", result["evidence_result"])
        self.assertEqual("RUN_CAROUSEL_STAGE_A", result["next_action"])

    def test_blueprint_has_nine_distinct_posts(self):
        blueprint = CO.generation_blueprint("stage_a")
        self.assertEqual(9, blueprint["slot_count"])
        self.assertEqual(9, len({row["carousel_execution_concept_slot"] for row in blueprint["slots"]}))

    def test_stage_b_pass_unlocks_carousel_factory_and_production_can_continue(self):
        stage_b = CO.evaluate(payload("stage_b"))
        production = CO.evaluate(payload("production"))
        self.assertEqual("RUN_CAROUSEL_FACTORY", stage_b["next_action"])
        self.assertEqual("RUN_CAROUSEL_FACTORY", production["next_action"])
        self.assertFalse(production["reel_cluster_pass_eligible"])


if __name__ == "__main__":
    unittest.main()
