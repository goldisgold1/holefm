from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import funnels
from core import iterative_ofm
from tests.fresh_legacy_fixtures import register_legacy_accounts


def passing_stage_a(profile_id: str, name: str) -> dict:
    rows = []
    for index in range(9):
        ec = index // 3 + 1
        slot = index % 3 + 1
        passes = slot < 3
        reach = 500
        rows.append({
            "id": f"{name}-EC{ec}-RV{slot+1}", "execution_concept_id": f"{name}-EC{ec}",
            "views": 1000 if passes else 500, "accounts_reached": reach,
            "three_second_watch_pct": 65 if passes else 50,
            "skip_pct": 35 if passes else 45, "valid": True,
            "usr_numerator": 175, "usr_denominator": reach,
            "pvr_numerator": 16, "pvr_denominator": reach,
        })
    return {
        "name": name, "profile_id": profile_id, "ofm_stage": "stage_a",
        "account_role": "tester", "strategy_cluster": {"id": "C5"},
        "format": {"id": "talking_head"},
        "ofm_validation": {"tracking_valid": True, "account_healthy": True,
                           "fixed_conditions_valid": True},
        "ofm_sample": {"reels": 9, "combined_reach": 4500,
                       "equal_age_complete": True, "sample_complete": True},
        "ofm_metrics": {
            "attention_baseline": {"frozen": True, "reel_count": 9,
                                   "views_median": 600, "reach_median": 400},
            "reel_variants": rows,
            "usr_numerator": 1575, "usr_denominator": 4500,
            "pvr_numerator": 144, "pvr_denominator": 4500,
        },
    }


class IterativeCampaignTests(unittest.TestCase):
    @staticmethod
    def saved_legacy(campaign):
        """Simulate records stored before timed reads, without changing new-Test rules."""
        campaign["measurement_policy"] = {}
        campaign["qualification_rules_version"] = None
        campaign["qualification_window"] = {}
        return funnels.S.upsert_campaign(campaign)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        register_legacy_accounts(self, self.tmp.name, ["ig_main", "p1", "acct-test"])
        self.old_campaigns = funnels.S.CAMPAIGNS
        self.old_my_reels = funnels.S.MY_REELS
        self.old_lineage = funnels.RL.REGISTRY_PATH
        funnels.S.CAMPAIGNS = Path(self.tmp.name) / "campaigns.json"
        funnels.S.MY_REELS = Path(self.tmp.name) / "my_reels"
        funnels.RL.REGISTRY_PATH = Path(self.tmp.name) / "reel_lineage.json"

    def tearDown(self):
        funnels.S.CAMPAIGNS = self.old_campaigns
        funnels.S.MY_REELS = self.old_my_reels
        funnels.RL.REGISTRY_PATH = self.old_lineage
        self.tmp.cleanup()

    def test_new_campaign_starts_unscored_without_invented_facts(self):
        c = funnels.create_campaign({"name": "Stage A", "ofm_stage": "stage_a"})
        v = funnels.campaign_view(c["id"])
        self.assertEqual(1, v["ofm_version"])
        self.assertEqual("UNSCORED", v["iterative"]["gate_status"])
        self.assertIsNone(v["winner"])

    def test_old_pass_does_not_transfer_to_a_new_test_id(self):
        old = funnels.create_campaign({"name": "Old production", "ofm_stage": "production"})
        old["protected_production"] = True  # Simulate a previously authorized stored record.
        funnels.S.upsert_campaign(old)
        self.assertEqual("PASS", funnels.campaign_view(old["id"])["iterative"]["gate_status"])
        new = funnels.create_campaign({"name": "New Stage A", "ofm_stage": "stage_a"})
        view = funnels.campaign_view(new["id"])
        self.assertNotEqual(old["id"], new["id"])
        self.assertEqual({}, new["ofm_metrics"])
        self.assertEqual("UNSCORED", view["iterative"]["gate_status"])
        self.assertIsNone(view["iterative"]["evidence_result"])

    def test_new_test_version_gets_a_new_id_and_no_old_pass_evidence(self):
        old = funnels.create_campaign({
            "name": "Confirmed recipe", "ofm_stage": "production",
            "ofm_metrics": {"qualified_ecs": 3},
            "ofm_sample": {"reels": 9, "combined_reach": 30000,
                           "equal_age_complete": True, "sample_complete": True},
            "repairs_used": {"account_qualification": 1, "usr": 1, "pvr": 1},
            "position": {"id": "POS-01"}, "brand_core": {"id": "BC-01"},
        })
        old["protected_production"] = True  # Simulate a previously authorized stored record.
        funnels.S.upsert_campaign(old)
        new = funnels.create_campaign_version(old["id"])
        view = funnels.campaign_view(new["id"])
        self.assertNotEqual(old["id"], new["id"])
        self.assertEqual(old["id"], new["supersedes_test_id"])
        self.assertEqual(2, new["test_version"])
        self.assertEqual({}, new["ofm_metrics"])
        self.assertEqual(0, new["ofm_sample"]["reels"])
        self.assertFalse(new["protected_production"])
        self.assertEqual({"account_qualification": 0, "usr": 0, "pvr": 0},
                         new["repairs_used"])
        self.assertEqual("UNSCORED", view["iterative"]["gate_status"])
        self.assertIsNone(view["iterative"]["evidence_result"])

    def test_new_test_version_parent_change_requires_owner_approval(self):
        old = funnels.create_campaign({"name": "Parent", "ofm_stage": "stage_a", "position": {"id": "POS-01"}})
        with self.assertRaises(PermissionError):
            funnels.create_campaign_version(old["id"], {"position": {"id": "POS-02"}})
        new = funnels.create_campaign_version(
            old["id"], {"position": {"id": "POS-02"}}, owner_approved=True)
        self.assertEqual("POS-02", new["position"]["id"])

    def test_stage_a_pass_starts_protected_production_with_clean_test_id(self):
        source = funnels.create_campaign(passing_stage_a("acct-test", "A winner"))
        # A historical 3 x 3 test (created before test designs were configurable) keeps its original scoring.
        source["test_design"] = None
        funnels.S.upsert_campaign(source)
        self.assertEqual("A_PASS", funnels.campaign_view(source["id"])["iterative"]["evidence_result"])

        production = funnels.start_production_from_a(source["id"])
        self.assertEqual("production", production["ofm_stage"])
        self.assertEqual("production", production["account_role"])
        self.assertTrue(production["protected_production"])
        self.assertEqual(source["id"], production["production_source_test_id"])
        self.assertEqual("A_PASS", production["production_source_evidence_result"])
        self.assertEqual({}, production["ofm_metrics"])
        self.assertEqual(0, production["ofm_sample"]["reels"])
        self.assertEqual("PASS", funnels.campaign_view(production["id"])["iterative"]["gate_status"])

        again = funnels.start_production_from_a(source["id"])
        self.assertEqual(production["id"], again["id"])

    def test_production_protection_cannot_be_edited_through_campaign_update(self):
        campaign = funnels.create_campaign({"name": "Unprotected", "ofm_stage": "production"})
        with self.assertRaisesRegex(ValueError, "created only from a valid Stage A PASS"):
            funnels.update_campaign(campaign["id"], {"protected_production": True})

    def test_production_protection_cannot_be_supplied_when_creating_campaign(self):
        with self.assertRaisesRegex(ValueError, "created only from a valid Stage A PASS"):
            funnels.create_campaign({"name": "Forged production", "ofm_stage": "production",
                                     "protected_production": True})

    def test_declared_stage_cannot_change_in_place_even_with_owner_approval(self):
        old = funnels.create_campaign({"name": "Stage A", "ofm_stage": "stage_a"})
        with self.assertRaisesRegex(ValueError, "new Test ID"):
            funnels.update_campaign(old["id"], {"ofm_stage": "stage_b"}, owner_approved=True)
        self.assertEqual("stage_a", funnels.S.get_campaign(old["id"])["ofm_stage"])

    def test_legacy_confirmation_declaration_is_migrated_to_stage_b(self):
        campaign = funnels.create_campaign({"name": "Legacy stage", "ofm_stage": "confirmation"})
        self.assertEqual("stage_b", campaign["ofm_stage"])
        self.assertEqual("stage_b", funnels.campaign_view(campaign["id"])["iterative"]["stage"])

    def test_campaign_parent_change_requires_explicit_owner_approval(self):
        campaign = funnels.create_campaign({"name": "Locked parent", "ofm_stage": "stage_a",
                                            "position": {"id": "POS-01"}})
        with self.assertRaises(PermissionError):
            funnels.update_campaign(campaign["id"], {"position": {"id": "POS-02"}})
        updated = funnels.update_campaign(
            campaign["id"], {"position": {"id": "POS-02"}}, owner_approved=True)
        self.assertEqual("POS-02", updated["position"]["id"])

    def test_legacy_campaign_cannot_award_ofm_pass(self):
        funnels.S.upsert_campaign({"id": "camp_0001", "name": "old", "variants": []})
        v = funnels.campaign_view("camp_0001")
        self.assertEqual("LEGACY", v["iterative"]["gate_status"])
        self.assertEqual("MIGRATE_EXPLICITLY", v["iterative"]["next_action"])

    def test_owned_reel_cache_can_derive_reach_and_pvr_only(self):
        c = funnels.create_campaign({"name": "Qualification", "profile_id": "p1",
                                     "ofm_stage": "account_qualification",
                                     "position": {"id": "POS-01"},
                                     "brand_core": {"id": "BC-01"},
                                     "strategy_cluster": {"id": "C5"},
                                     "format": {"id": "F1"},
                                     "execution_concept_id": "EC-01", "reel_variant_id": "RV-01",
                                     "reels": ["https://instagram.test/reel/1"]})
        funnels.S.set_my_reels("p1", {"reels": [{"url": "https://instagram.test/reel/1",
                                                   "metrics": {"reach": 4000, "profileViews": 120}}]})
        self.saved_legacy(c)
        payload = funnels.iterative_campaign_payload(funnels.S.get_campaign(c["id"]))
        self.assertEqual(4000, payload["sample"]["combined_reach"])
        self.assertEqual(3.0, payload["metrics"]["pvr"])
        self.assertEqual(120, payload["metrics"]["pvr_numerator"])
        self.assertEqual(4000, payload["metrics"]["pvr_denominator"])
        self.assertNotIn("usr", payload["metrics"])

    def test_account_demographic_percentage_never_becomes_per_reel_usr(self):
        c = funnels.create_campaign({
            "name": "Qualification", "profile_id": "p1",
            "ofm_stage": "account_qualification",
            "ofm_validation": {"tracking_valid": True, "account_healthy": True,
                               "fixed_conditions_valid": True},
            "ofm_sample": {"reels": 9, "combined_reach": 4000,
                           "equal_age_complete": True, "sample_complete": True},
            "ofm_metrics": {"account_audience_us_pct": 62.4},
        })
        self.saved_legacy(c)
        payload = funnels.iterative_campaign_payload(funnels.S.get_campaign(c["id"]))
        result = iterative_ofm.evaluate(payload)
        self.assertEqual(62.4, payload["metrics"]["account_audience_us_pct"])
        self.assertNotIn("usr", payload["metrics"])
        self.assertEqual("UNSCORED", result["gate_status"])
        self.assertTrue(any("usr" in value.lower() for value in result["missing"]))

    def test_zernio_fills_per_variant_raw_facts_without_inventing_missing_metrics(self):
        c = funnels.create_campaign({
            "name": "Stage A", "profile_id": "p1", "ofm_stage": "stage_a",
            "position": {"id": "POS-01"}, "brand_core": {"id": "BC-01"},
            "strategy_cluster": {"id": "C5"}, "format": {"id": "F1"},
            "execution_concept_id": "EC-01", "reel_variant_id": "RV-01",
            "reels": ["https://instagram.test/reel/1"],
            "ofm_metrics": {"reel_variants": [{
                "id": "RV-01", "execution_concept_id": "EC-01",
                "views": 111, "three_second_watch_pct": 64,
            }]},
        })
        funnels.S.set_my_reels("p1", {"reels": [{
            "url": "https://instagram.test/reel/1",
            "metrics": {"views": 5000, "reach": 2500, "reelsSkipRate": 37.5,
                        "profileViews": 75},
        }]})
        payload = funnels.iterative_campaign_payload(funnels.S.get_campaign(c["id"]))
        row = payload["metrics"]["reel_variants"][0]
        self.assertEqual(111, row["views"], "operator evidence must win")
        self.assertEqual(2500, row["accounts_reached"])
        self.assertEqual(37.5, row["skip_pct"])
        self.assertEqual(75, row["pvr_numerator"])
        self.assertEqual(2500, row["pvr_denominator"])
        self.assertEqual(64, row["three_second_watch_pct"])
        self.assertNotIn("usr_numerator", row)
        self.assertNotIn("usr_denominator", row)
        self.assertNotIn("valid", row)

    def test_verified_per_reel_insights_can_fill_usr_for_matching_lineage(self):
        url = "https://instagram.test/reel/usr-one"
        c = funnels.create_campaign({
            "name": "Qualification", "profile_id": "p1",
            "ofm_stage": "account_qualification",
            "position": {"id": "POS-01"}, "brand_core": {"id": "BC-01"},
            "strategy_cluster": {"id": "C5"}, "format": {"id": "F1"},
            "execution_concept_id": "EC-01", "reel_variant_id": "RV-01",
            "reels": [url],
        })
        self.saved_legacy(c)
        funnels.S.set_my_reels("p1", {"reels": [{
            "url": url, "metrics": {"reach": 4000, "profileViews": 120},
            "instagram_insights": {
                "status": "COMPLETE", "scope": "per_reel", "reel_url": url,
                "us_pct": 42.5, "accounts_reached": 4000,
                "us_reach_estimate": 1700, "evidence_path": "state/evidence.png",
            },
        }]})
        payload = funnels.iterative_campaign_payload(funnels.S.get_campaign(c["id"]))
        self.assertEqual(1700, payload["metrics"]["usr_numerator"])
        self.assertEqual(4000, payload["metrics"]["usr_denominator"])
        self.assertEqual(42.5, payload["metrics"]["usr"])
        self.assertEqual("instagram_insights_adspower", payload["metrics"]["usr_source"])
        row = payload["metrics"]["reel_variants"][0]
        self.assertEqual(1700, row["usr_numerator"])
        self.assertEqual("instagram_insights_adspower", row["usr_source"])

    def test_unbound_reel_metrics_cannot_score_a_test(self):
        c = funnels.create_campaign({"name": "Qualification", "profile_id": "p1",
                                     "ofm_stage": "account_qualification"})
        c["variants"][0]["reels"] = ["https://instagram.test/reel/unbound"]
        funnels.S.upsert_campaign(c)
        funnels.S.set_my_reels("p1", {"reels": [{"url": "https://instagram.test/reel/unbound",
                                                   "metrics": {"reach": 9000, "profileViews": 900}}]})
        payload = funnels.iterative_campaign_payload(c)
        self.assertEqual(0, payload["measurement_lineage"]["reels"])
        self.assertIsNone(payload["sample"].get("combined_reach"))
        self.assertNotIn("pvr", payload["metrics"])

    def test_carousel_lineage_cannot_award_reel_metrics(self):
        c = funnels.create_campaign({
            "name": "Carousel evidence", "profile_id": "p1", "evidence_domain": "carousel",
            "ofm_stage": "stage_a", "position": {"id": "POS-01"},
            "brand_core": {"id": "BC-01"}, "strategy_cluster": {"id": "C5"},
            "format": {"id": "carousel"}, "execution_concept_id": "CEC-01",
            "reel_variant_id": "CRV-01", "reels": ["https://instagram.test/p/carousel"],
        })
        funnels.S.set_my_reels("p1", {"reels": [{"url": "https://instagram.test/p/carousel",
                                                   "metrics": {"reach": 5000, "profileViews": 200}}]})
        payload = funnels.iterative_campaign_payload(c)
        self.assertEqual(0, payload["measurement_lineage"]["reels"])
        self.assertIsNone(payload["sample"].get("combined_reach"))


if __name__ == "__main__":
    unittest.main()
