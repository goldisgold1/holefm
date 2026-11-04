from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import funnel_scan, funnels


class FunnelRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_campaigns = funnels.S.CAMPAIGNS
        self.old_business_state = funnels.S.BUSINESS_STATE
        self.old_profile = funnels.profile
        self.old_profiles = funnels.profiles
        self.old_profile_funnel = funnels.profile_funnel
        self.old_mappings = funnels.account_source_mappings
        self.old_get_funnel = funnels.S.get_funnel
        root = Path(self.tmp.name)
        funnels.S.CAMPAIGNS = root / "campaigns.json"
        funnels.S.BUSINESS_STATE = root / "business_state.json"

    def tearDown(self):
        funnels.S.CAMPAIGNS = self.old_campaigns
        funnels.S.BUSINESS_STATE = self.old_business_state
        funnels.profile = self.old_profile
        funnels.profiles = self.old_profiles
        funnels.profile_funnel = self.old_profile_funnel
        funnels.account_source_mappings = self.old_mappings
        funnels.S.get_funnel = self.old_get_funnel
        self.tmp.cleanup()

    @staticmethod
    def _profiles():
        return [
            {"id": "ig_1", "label": "IG One", "platform": "instagram",
             "oopsie_pages": ["bio-one"], "stacked_link_match": ["Instagram 1"],
             "destination_id": "stacked:main", "destination_label": "Stacked main"},
            {"id": "ig_2", "label": "IG Two", "platform": "instagram",
             "oopsie_pages": ["bio-two"], "stacked_link_match": ["Instagram 2"],
             "destination_id": "stacked:main", "destination_label": "Stacked main"},
        ]

    def test_reel_test_rejects_multiple_account_funnels(self):
        with self.assertRaisesRegex(ValueError, "one Test ID per account"):
            funnels.create_campaign({"name": "bad", "profile_ids": ["ig_1", "ig_2"]})

    def test_funnel_test_resolves_shared_destination_from_saved_account_mappings(self):
        profiles = self._profiles()
        funnels.profile = lambda pid: next((row for row in profiles if row["id"] == pid), None)
        campaign = funnels.create_campaign({
            "name": "Path test", "evidence_domain": "funnel",
            "profile_ids": ["ig_1", "ig_2"],
            "funnel_scope": {"changed_step": "link_clicks", "changed_variable": "card copy"},
        })
        self.assertEqual(["ig_1", "ig_2"], campaign["profile_ids"])
        self.assertEqual("stacked:main", campaign["funnel_scope"]["destination_id"])
        self.assertEqual("Stacked main", campaign["funnel_scope"]["destination_label"])

    def test_broken_source_mapping_fails_closed_as_unscored(self):
        profiles = self._profiles()
        funnels.profile = lambda pid: next((row for row in profiles if row["id"] == pid), None)
        funnels.profile_funnel = lambda pid, window_days=None: {
            "steps": [
                {"key": "profile_visits", "value": 500},
                {"key": "link_clicks", "value": 250},
            ], "sources": {}, "updated": "2026-09-19",
        }
        funnels.account_source_mappings = lambda: {"profiles": [{
            "profile_id": "ig_1", "oopsie_page_ids": ["bio-one"],
            "stacked_link_ids": [], "destination_id": "stacked:main",
            "integrity": {"ok": False, "issues": ["missing Stacked tracking-link ID"]},
        }]}
        decision = funnels.evaluate_funnel_campaign({
            "evidence_domain": "funnel", "profile_ids": ["ig_1"],
            "start": "2026-09-01", "end": "2026-09-10", "final_read_at": "2026-09-10",
            "observation_days": 7, "ofm_stage": "funnel_path",
            "ofm_validation": {"tracking_valid": True, "fixed_conditions_valid": True},
            "funnel_scope": {"changed_step": "link_clicks", "changed_variable": "bio CTA",
                             "destination_id": "stacked:main"},
        })
        self.assertEqual("UNSCORED", decision["gate_status"])
        self.assertTrue(any("source mapping for IG One" in row for row in decision["missing"]))

    def test_duplicate_source_ids_are_reported_as_ambiguous(self):
        profiles = self._profiles()
        profiles[1]["oopsie_pages"] = ["bio-one"]
        funnels.profiles = lambda: profiles
        funnels.S.get_funnel = lambda _pid: {}
        mappings = self.old_mappings()
        by_id = {row["profile_id"]: row for row in mappings["profiles"]}
        self.assertFalse(by_id["ig_1"]["integrity"]["ok"])
        self.assertTrue(any("ig_2" in issue for issue in by_id["ig_1"]["integrity"]["issues"]))

    def test_stacked_parser_matches_exact_link_name_from_link_breakdown(self):
        lines = [
            "Links", "Sales", "$0", "Clicks", "Link Breakdown",
            "Instagram 1", "/@scarlettrose/membership",
            "Active · 1 unique · 0 customers · 0 purchases", "$0", "Sales",
            "Instagram 10", "Active · 99 unique · 9 customers · 3 purchases", "$42", "Sales",
        ]
        parsed = funnel_scan.parse_stacked_lines(lines, ["Instagram 1"])
        self.assertEqual({"fanvue_clicks": 1, "subs": 0, "purchases": 0, "revenue": 0.0},
                         parsed["Instagram 1"])
        self.assertNotIn("Instagram 10", parsed)

    def test_stacked_desktop_table_parser_uses_unique_arrivals_and_localized_sales(self):
        rows = [
            ["Link", "Destination", "Clicks", "Uniques", "Customers", "Purchases",
             "Sales", "Conversion Rate", "Status", ""],
            ["Instagram 1", "/@scarlettrose/membership", "2", "1", "0", "0",
             "0,00\xa0US$", "0.0%", "Active", ""],
            ["Instagram 10", "/other", "99", "88", "9", "3", "42,50\xa0US$",
             "10.0%", "Active", ""],
        ]
        parsed = funnel_scan.parse_stacked_table_rows(rows, ["Instagram 1"])
        self.assertEqual({"fanvue_clicks": 1, "subs": 0, "purchases": 0, "revenue": 0.0},
                         parsed["Instagram 1"])
        self.assertNotIn("Instagram 10", parsed)


if __name__ == "__main__":
    unittest.main()
