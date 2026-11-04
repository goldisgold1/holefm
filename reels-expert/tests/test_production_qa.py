from __future__ import annotations

import unittest

from core import production_qa as QA


def payload(method="wan_reference_video"):
    base = {
        "output_id": "OUT-01",
        "execution_concept_id": "EC-01",
        "intent": "direct_copy",
        "source_video": "source.mp4",
        "production_route": {"method": method, "method_id": f"wan3:{method}"},
        "approved_locks": {"identity": "BC-01/identity-v2", "outfit": "source"},
    }
    base["checks"] = {check: {"status": "pass", "evidence_refs": [f"frame:{index}"]}
                      for index, check in enumerate(QA.required_checks(base), 1)}
    return base


class ProductionQATests(unittest.TestCase):
    def test_complete_evidence_passes(self):
        result = QA.evaluate(payload())
        self.assertEqual("PASS", result["gate_status"])
        self.assertEqual("ACCEPT_OUTPUT", result["next_action"])

    def test_pass_without_evidence_is_unscored(self):
        item = payload()
        item["checks"]["identity_consistency"] = {"status": "pass"}
        result = QA.evaluate(item)
        self.assertEqual("UNSCORED", result["gate_status"])
        self.assertIn("identity_consistency", result["missing_checks"])

    def test_failed_lock_creates_narrow_regeneration_brief(self):
        item = payload()
        item["checks"]["outfit_lock"] = {
            "status": "fail", "observation": "top changed", "evidence_refs": ["frame:41"]}
        result = QA.evaluate(item)
        self.assertEqual("FAIL", result["gate_status"])
        self.assertEqual(["outfit_lock"], result["failed_checks"])
        self.assertEqual("BC-01/identity-v2", result["regeneration_brief"]["approved_locks"]["identity"])

    def test_storyboard_method_adds_panel_checks(self):
        item = payload("seedance_storyboard")
        checks = QA.required_checks(item)
        self.assertIn("storyboard_panel_order", checks)
        self.assertIn("storyboard_continuity", checks)

    def test_acceptance_record_rejects_unscored_output(self):
        item = payload()
        item["checks"].pop("camera_lock")
        with self.assertRaises(ValueError):
            QA.acceptance_record(item)


if __name__ == "__main__":
    unittest.main()
