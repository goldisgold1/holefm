from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from core import reel_lineage as RL


class ReelLineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = RL.REGISTRY_PATH
        RL.REGISTRY_PATH = Path(self.tmp.name) / "reel_lineage.json"
        # 1115t: bind() now refuses a Test it cannot find ("Test is unavailable"), so the fixture Test exists for account acct-1
        self.camp = patch.object(RL.S, "get_campaign", lambda cid: {"id": cid, "profile_id": "acct-1"})
        self.camp.start()

    def tearDown(self):
        self.camp.stop()
        RL.REGISTRY_PATH = self.old_path
        self.tmp.cleanup()

    def complete(self):
        return {
            "profile_id": "acct-1", "reel_url": "https://instagram.com/reel/ABC/?x=1",
            "test_id": "T-1", "position_id": "POS-01", "brand_core_id": "BC-01",
            "strategy_cluster_id": "C5", "format_id": "F1",
            "execution_concept_id": "EC-01", "reel_variant_id": "RV-01",
            "source": "test",
        }

    def test_full_lineage_is_score_eligible_and_url_is_canonical(self):
        row = RL.bind(self.complete())
        self.assertEqual("complete", row["status"])
        self.assertTrue(row["score_eligible"])
        self.assertTrue(row["reel_ofm_eligible"])
        self.assertEqual("https://instagram.com/reel/ABC", row["reel_url"])
        self.assertEqual(row["id"], RL.get("acct-1", "https://instagram.com/reel/ABC/")["id"])

    def test_unknowns_stay_incomplete(self):
        row = RL.bind({"profile_id": "acct-1", "reel_url": "https://instagram.com/reel/X/",
                       "test_id": "T-1"})
        self.assertEqual("incomplete", row["status"])
        self.assertIn("execution_concept_id", row["missing"])
        self.assertFalse(row["score_eligible"])

    def test_complete_carousel_lineage_is_never_reel_ofm_eligible(self):
        payload = {**self.complete(), "evidence_domain": "carousel"}
        row = RL.bind(payload)
        self.assertTrue(row["score_eligible"])
        self.assertFalse(row["reel_ofm_eligible"])

    def test_parent_change_requires_owner_approval_and_keeps_revision(self):
        RL.bind(self.complete())
        changed = {**self.complete(), "position_id": "POS-02"}
        with self.assertRaises(PermissionError):
            RL.bind(changed)
        row = RL.bind(changed, owner_approved=True)
        self.assertEqual("POS-02", row["position_id"])
        self.assertEqual("position_id", row["revision_history"][-1]["changes"][0]["field"])


if __name__ == "__main__":
    unittest.main()
