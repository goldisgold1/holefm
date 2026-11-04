from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import iterative_factory as factory


class IterativeFactoryTests(unittest.TestCase):
    def setUp(self):
        # Use the default Test design (3 ECs x 2 RVs), never the machine's saved setting.
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_path = factory.TD.PATH
        factory.TD.PATH = Path(self.tmp.name) / "test_design.json"

    def tearDown(self):
        factory.TD.PATH = self.saved_path
        self.tmp.cleanup()

    @staticmethod
    def early_jobs(rvs=2):
        return [{
            "execution_concept_id": f"EC{i}",
            "reel_variant_id": f"EC{i}-RV{j}",
            "source_reel_id": f"SOURCE-{i}",
            "production_package_id": f"PACKAGE-{i}",
            "adaptation_mode": "direct_copy",
        } for i in range(3) for j in range(rvs)]

    def test_stage_b_blueprint_requests_three_fresh_ecs_with_two_rvs_each(self):
        blueprint = factory.generation_blueprint({"stage": "stage_b", "strategy_cluster_id": "C5",
                                                  "format_id": "F1"})
        self.assertEqual(6, blueprint["slot_count"])
        legacy = factory.generation_blueprint({"stage": "stage_b", "test_design": "legacy_3x3"})
        self.assertEqual(9, legacy["slot_count"])
        self.assertEqual(3, len({row["execution_concept_slot"] for row in blueprint["slots"]}))

    def test_c1_blueprint_locks_story_and_changes_one_axis(self):
        controls = [{"execution_concept_id": f"EC-{i}", "story_signature": f"story-{i}"}
                    for i in range(3)]
        blueprint = factory.generation_blueprint({"stage": "c1", "controls": controls,
                                                  "treatment_axis": "hook"})
        self.assertEqual(6, blueprint["slot_count"])
        challengers = [row for row in blueprint["slots"] if row["pair_role"] == "challenger"]
        self.assertTrue(all(row["changed_fields"] == ["hook"] for row in challengers))

    def test_stage_a_follows_the_test_design(self):
        jobs = self.early_jobs()
        verdict = factory.validate_batch({"stage": "stage_a", "jobs": jobs})
        self.assertTrue(verdict["valid"], verdict["errors"])
        self.assertEqual("3x2", verdict["shape"])
        self.assertFalse(factory.validate_batch({"stage": "stage_a", "jobs": jobs[:-1]})["valid"])
        self.assertFalse(factory.validate_batch({"stage": "stage_a", "jobs": self.early_jobs(3)})["valid"])
        blueprint = factory.generation_blueprint({"stage": "stage_a"})
        self.assertEqual(6, blueprint["slot_count"])

    def test_a_tests_own_design_wins_and_legacy_3x3_still_validates(self):
        own = {"ecs": 2, "rvs_per_ec": 3}
        jobs = [job for job in self.early_jobs(3) if job["execution_concept_id"] != "EC2"]
        self.assertTrue(factory.validate_batch({"stage": "stage_a", "jobs": jobs, "test_design": own})["valid"])
        legacy = factory.validate_batch({"stage": "stage_a", "jobs": self.early_jobs(3), "test_design": "legacy_3x3"})
        self.assertTrue(legacy["valid"], legacy["errors"])
        self.assertEqual("3x3", legacy["shape"])

    def test_account_qualification_requires_three_ecs_with_two_variants_each(self):
        jobs = self.early_jobs()
        self.assertTrue(factory.validate_batch({"stage": "account_qualification", "jobs": jobs})["valid"])
        jobs[-1]["execution_concept_id"] = "EC-new"
        self.assertFalse(factory.validate_batch({"stage": "account_qualification", "jobs": jobs})["valid"])

    def test_qualification_v2_uses_matched_normal_reels_and_one_package(self):
        controls = [{"id": f"V1-{i}", "execution_concept_id": f"EC{i}",
                     "source_reel_id": f"SOURCE-{i}", "story_signature": f"STORY-{i}"}
                    for i in range(9)]
        blueprint = factory.generation_blueprint({"stage": "account_qualification",
                                                  "qualification_phase": "v2",
                                                  "matched_controls": controls,
                                                  "us_signal_package_id": "US-PACKAGE-1"})
        self.assertEqual(9, blueprint["slot_count"])
        jobs = [{**slot, "reel_variant_id": f"V2-{i}"}
                for i, slot in enumerate(blueprint["slots"])]
        spec = {"stage": "account_qualification", "qualification_phase": "v2", "jobs": jobs}
        self.assertTrue(factory.validate_batch(spec)["valid"])
        self.assertFalse(factory.validate_batch({**spec, "jobs": jobs[:3]})["valid"])
        jobs[0]["story_signature"] = "NEW-STORY"
        self.assertFalse(factory.validate_batch(spec)["valid"])
        jobs[0]["story_signature"] = controls[0]["story_signature"]
        jobs[0]["delivery_mode"] = "trial_reel"
        self.assertFalse(factory.validate_batch(spec)["valid"])

    def test_early_stages_reject_remix_and_reused_source(self):
        jobs = self.early_jobs()
        jobs[0]["adaptation_mode"] = "source_mechanic_remix"
        verdict = factory.validate_batch({"stage": "stage_a", "jobs": jobs})
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("direct_copy" in error for error in verdict["errors"]))

        jobs = self.early_jobs()
        for job in jobs:
            if job["execution_concept_id"] == "EC2":
                job["source_reel_id"] = "SOURCE-1"
        verdict = factory.validate_batch({"stage": "account_qualification", "jobs": jobs})
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("3 materially distinct" in error for error in verdict["errors"]))

    def test_stage_b_requires_fresh_ecs(self):
        jobs = [{"execution_concept_id": f"NEW-EC{i}", "reel_variant_id": f"NEW-EC{i}-RV{j}"}
                for i in range(3) for j in range(2)]
        spec = {"stage": "stage_b", "jobs": jobs,
                "prior_execution_concept_ids": ["OLD-EC1", "OLD-EC2", "OLD-EC3"]}
        self.assertTrue(factory.validate_batch(spec)["valid"])
        jobs[-1]["execution_concept_id"] = "OLD-EC1"
        self.assertFalse(factory.validate_batch(spec)["valid"])

    def test_c1_requires_three_pairs_one_axis_and_fixed_story(self):
        jobs = []
        for i in range(3):
            for role in ("control", "challenger"):
                jobs.append({"execution_concept_id": f"EC{i}", "pair_id": f"P{i}",
                             "pair_role": role, "treatment_axis": "hook", "story_fixed": True,
                             "story_signature": f"story-{i}", "changed_fields": ["hook"]})
        self.assertTrue(factory.validate_batch({"stage": "c1", "jobs": jobs})["valid"])
        jobs[0]["story_fixed"] = False
        self.assertFalse(factory.validate_batch({"stage": "c1", "jobs": jobs})["valid"])

    def test_c2_requires_the_designs_matched_format_jobs(self):
        jobs = [{"execution_concept_id": f"EC{i}", "matched_control_id": f"F1-{i}",
                 "story_fixed": True, "story_signature": f"story-{i}",
                 "control_story_signature": f"story-{i}"} for i in range(9)]
        self.assertTrue(factory.validate_batch({"stage": "c2", "jobs": jobs[:6]})["valid"])
        self.assertFalse(factory.validate_batch({"stage": "c2", "jobs": jobs})["valid"])
        self.assertTrue(factory.validate_batch({"stage": "c2", "jobs": jobs, "test_design": "legacy_3x3"})["valid"])

    def test_c1_rejects_story_change_even_when_boolean_claims_fixed(self):
        jobs = []
        for i in range(3):
            jobs += [
                {"execution_concept_id": f"EC{i}", "pair_id": f"P{i}", "pair_role": "control",
                 "treatment_axis": "hook", "story_fixed": True, "story_signature": f"story-{i}"},
                {"execution_concept_id": f"EC{i}", "pair_id": f"P{i}", "pair_role": "challenger",
                 "treatment_axis": "hook", "story_fixed": True,
                 "story_signature": "changed-story" if i == 0 else f"story-{i}"},
            ]
        self.assertFalse(factory.validate_batch({"stage": "c1", "jobs": jobs})["valid"])

    def test_c2_rejects_changed_story(self):
        jobs = [{"execution_concept_id": f"EC{i}", "matched_control_id": f"F1-{i}",
                 "story_fixed": True, "story_signature": f"story-{i}",
                 "control_story_signature": f"story-{i}"} for i in range(9)]
        jobs[0]["story_signature"] = "different"
        self.assertFalse(factory.validate_batch({"stage": "c2", "jobs": jobs})["valid"])


if __name__ == "__main__":
    unittest.main()
