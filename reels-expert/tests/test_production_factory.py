from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import production_factory as factory


class ProductionFactoryPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = factory.REGISTRY_PATH
        factory.REGISTRY_PATH = Path(self.tmp.name) / "production_factory.json"

    def tearDown(self):
        factory.REGISTRY_PATH = self.old_path
        self.tmp.cleanup()

    def test_operator_can_save_weekly_targets_and_confirmed_allocations(self):
        saved = factory.update_plan("ig_main", {
            "enabled": True,
            "weekly_reel_target": 12,
            "fresh_ec_target": 6,
            "variant_reel_target": 6,
            "read_age_days": 7,
            "notes": "Keep one week ahead.",
            "cluster_allocations": [
                {"cluster_id": "C5", "weekly_reels": 6, "requested_state": "active"},
                {"cluster_id": "C8", "weekly_reels": 4, "requested_state": "paused"},
            ],
        }, allowed_cluster_ids={"C5", "C8"})
        self.assertTrue(saved["enabled"])
        self.assertEqual(12, saved["weekly_reel_target"])
        self.assertEqual(2, len(saved["cluster_allocations"]))
        self.assertEqual(saved, factory.get_plan("ig_main"))

    def test_reel_mix_must_equal_total_output(self):
        with self.assertRaisesRegex(ValueError, "must equal"):
            factory.update_plan("ig_main", {
                "weekly_reel_target": 12,
                "fresh_ec_target": 5,
                "variant_reel_target": 5,
            })

    def test_unconfirmed_cluster_cannot_be_promoted_by_dashboard_edit(self):
        with self.assertRaisesRegex(ValueError, "not confirmed"):
            factory.update_plan("ig_main", {
                "weekly_reel_target": 9,
                "fresh_ec_target": 6,
                "variant_reel_target": 3,
                "cluster_allocations": [{"cluster_id": "NEW", "weekly_reels": 9}],
            }, allowed_cluster_ids={"C5"})

    def test_protected_evidence_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "protected factory fields"):
            factory.update_plan("ig_main", {
                "weekly_reel_target": 0,
                "fresh_ec_target": 0,
                "variant_reel_target": 0,
                "usr": 44.0,
                "protected_production": True,
            })

    def test_more_than_three_cluster_allocations_is_rejected(self):
        rows = [{"cluster_id": f"C{i}", "weekly_reels": 1} for i in range(1, 5)]
        with self.assertRaisesRegex(ValueError, "at most three"):
            factory.update_plan("ig_main", {
                "weekly_reel_target": 4,
                "fresh_ec_target": 4,
                "variant_reel_target": 0,
                "cluster_allocations": rows,
            }, allowed_cluster_ids={"C1", "C2", "C3", "C4"})

    def test_qualification_and_stage_a_are_all_direct_copy(self):
        import tempfile
        saved = factory.TD.PATH
        with tempfile.TemporaryDirectory() as tmp:
            factory.TD.PATH = Path(tmp) / "test_design.json"           # default Test design: 3 ECs x 2 RVs
            try:
                for stage in ("account_qualification", "stage_a"):
                    rule = factory.content_rule(stage, reel_target=6)
                    self.assertEqual("direct_copy_only", rule["id"])
                    self.assertEqual(100, rule["allocations"][0]["percent"])
                    self.assertEqual(3, rule["allocations"][0]["target"])
                    self.assertEqual((6, 2), (rule["reel_target"], rule["rv_per_ec"]))
            finally:
                factory.TD.PATH = saved

    def test_factory_mix_uses_fresh_ec_kpi_and_preserves_total(self):
        rule = factory.content_rule("production", reel_target=18, fresh_ec_target=10)
        self.assertEqual("factory_70_20_10", rule["id"])
        self.assertEqual([7, 2, 1], [row["target"] for row in rule["allocations"]])
        self.assertEqual(10, sum(row["target"] for row in rule["allocations"]))

        small = factory.content_rule("stage_b", fresh_ec_target=6)
        self.assertEqual([4, 1, 1], [row["target"] for row in small["allocations"]])
        self.assertEqual(6, sum(row["target"] for row in small["allocations"]))


if __name__ == "__main__":
    unittest.main()
