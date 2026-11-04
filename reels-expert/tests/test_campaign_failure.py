"""Failure/Undo persistence against the real campaign store, using temporary state."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import funnels as F


class CampaignFailureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "campaigns.json"
        store = patch.object(F.S, "CAMPAIGNS", self.path)
        store.start()
        self.addCleanup(store.stop)
        self.test = {
            "id": "camp_test", "profile_id": "fixture-account", "ofm_stage": "stage_a",
            "failed": {"reason": "Owner stopped test", "at": "2026-10-14", "by": "owner"},
            "qualification_read": {"rows": [{"n": 1, "reach": 100}], "decision": None},
            "ofm_metrics": {"attention_baseline": {"frozen": True, "views_median": 123}},
            "management_history": [{"action": "update", "request_id": "fixture"}],
        }
        self.other = {"id": "camp_other", "profile_id": "other-account", "ofm_stage": "account_qualification",
                      "qualification_read": {"decision": {"value": "QUALIFY", "by": "owner"}}}
        self.path.write_text(json.dumps({"version": 1, "campaigns": [self.test, self.other]}), encoding="utf-8")

    def test_undo_clears_saved_failure_and_survives_reload(self):
        result = F.fail_campaign("camp_test", failed=False)
        self.assertFalse(result.get("failed"))
        self.assertFalse(F.S.get_campaign("camp_test").get("failed"))
        # Repeated Undo and subsequent normal field saves must keep it cleared.
        F.fail_campaign("camp_test", failed=False)
        reloaded = F.S.get_campaign("camp_test")
        reloaded["name"] = "Owner renamed test"
        F.S.upsert_campaign(reloaded)
        self.assertFalse(F.S.get_campaign("camp_test").get("failed"))

    def test_undo_preserves_evidence_history_and_other_test(self):
        before = copy.deepcopy(self.test)
        F.fail_campaign("camp_test", failed=False)
        after = F.S.get_campaign("camp_test")
        for key in before.keys() - {"failed", "updated"}:
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(self.other, F.S.get_campaign("camp_other"))
        F.fail_campaign("camp_test", reason="A new owner decision")
        self.assertEqual("A new owner decision", F.S.get_campaign("camp_test")["failed"]["reason"])

    def test_invalid_requests_leave_campaign_bytes_unchanged(self):
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "test not found"):
            F.fail_campaign("missing", failed=False)
        self.assertEqual(before, self.path.read_bytes())
        with self.assertRaisesRegex(ValueError, "say why"):
            F.fail_campaign("camp_test", reason="  ")
        self.assertEqual(before, self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
