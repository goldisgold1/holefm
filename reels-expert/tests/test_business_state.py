from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import business_state as BS


class BusinessStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.old_state = BS.S.BUSINESS_STATE
        self.old_campaigns = BS.S.CAMPAIGNS
        BS.S.BUSINESS_STATE = root / "business_state.json"
        BS.S.CAMPAIGNS = root / "campaigns.json"

    def tearDown(self):
        BS.S.BUSINESS_STATE = self.old_state
        BS.S.CAMPAIGNS = self.old_campaigns
        self.tmp.cleanup()

    def test_campaign_binding_captures_account_read_window_and_downstream_state(self):
        campaign = {
            "id": "T-1", "profile_id": "acct-1", "mode": "next_n", "account_role": "tester",
            "ofm_stage": "stage_a", "strategy_cluster": {"id": "C5"}, "format": {"id": "F1"},
            "position": {"id": "POS-01"}, "brand_core": {"id": "BC-01"},
            "face": {"id": "FACE-01"}, "relationship_role": {"id": "ROLE-01"},
            "observation_days": 7, "final_read_at": "2026-10-01",
            "ofm_sample": {"equal_age_complete": False}, "primary_metric": "profile_visits",
            "baseline": {"id": "BASE-1"}, "buyer_window_open": True,
            "first_failed_downstream_gate": "bio_link", "downstream_maturity": "open",
        }
        state = BS.bind_campaign(campaign, owner_approved=True)
        self.assertEqual({"id": "acct-1", "mode": "next_n", "role": "tester"}, state["account"])
        self.assertEqual("2026-10-01", state["read_window"]["final_read_at"])
        self.assertEqual("BASE-1", state["baseline"]["id"])
        self.assertTrue(state["downstream"]["buyer_window_open"])
        self.assertEqual("FACE-01", state["active_face"]["id"])
        self.assertEqual("ROLE-01", state["active_relationship_role"]["id"])

    def test_route_does_not_invent_a_stage_without_a_test(self):
        routed = BS.route()
        self.assertEqual("UNSCORED", routed["gate_status"])
        self.assertEqual("SELECT_OR_CREATE_TEST", routed["next_action"])

    def test_older_business_state_is_read_with_new_parent_defaults(self):
        BS.S.BUSINESS_STATE.write_text(
            '{"version":1,"active_position":{"id":"POS-OLD"},"account":{"id":"acct-1"}}',
            encoding="utf-8",
        )
        state = BS.snapshot()
        self.assertEqual("POS-OLD", state["active_position"]["id"])
        self.assertEqual({}, state["active_face"])
        self.assertEqual({}, state["active_relationship_role"])
        self.assertEqual("acct-1", state["account"]["id"])
        self.assertIsNone(state["account"]["mode"])

    def test_parent_change_requires_owner_approval(self):
        BS.update({"active_position": {"id": "POS-01"}}, owner_approved=True)
        with self.assertRaises(PermissionError):
            BS.update({"active_position": {"id": "POS-02"}})
        with self.assertRaises(PermissionError):
            BS.update({"active_face": {"id": "FACE-02"}})

    def test_wait_with_missing_reels_allows_only_finishing_sample(self):
        decision = {"stage": "stage_a", "gate_status": "WAIT",
                    "next_action": "FINISH_DECLARED_SAMPLE",
                    "missing": ["reels 6/9", "equal-age read"]}
        permission = BS.creative_permission(decision)
        self.assertTrue(permission["allowed"])
        self.assertEqual("FINISH_CURRENT_SAMPLE", permission["code"])

    def test_wait_with_complete_content_blocks_generation_during_aging(self):
        decision = {"stage": "stage_a", "gate_status": "WAIT",
                    "next_action": "FINISH_DECLARED_SAMPLE", "missing": ["equal-age read"]}
        permission = BS.creative_permission(decision)
        self.assertFalse(permission["allowed"])
        self.assertEqual("WAIT_FOR_EQUAL_AGE_READ", permission["code"])

    def test_repair_action_requires_new_test_window(self):
        permission = BS.creative_permission({"stage": "stage_a", "gate_status": "BELOW_TARGET",
                                             "next_action": "RUN_USR_REPAIR"})
        self.assertFalse(permission["allowed"])
        self.assertEqual("BIND_NEXT_TEST_WINDOW", permission["code"])

    def test_production_allows_fresh_execution_concepts(self):
        permission = BS.creative_permission({"stage": "production", "gate_status": "PASS",
                                             "next_action": "PRODUCE_FRESH_ECS"})
        self.assertTrue(permission["allowed"])
        self.assertEqual("FRESH_PRODUCTION_ECS", permission["code"])


if __name__ == "__main__":
    unittest.main()
