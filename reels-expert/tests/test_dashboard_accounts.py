from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from core import control_center
from core import funnels


class AccountRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_root = funnels.ROOT
        self.old_config_root = funnels.C.ROOT
        root = Path(self.tmp.name)
        (root / "config.json").write_text(
            json.dumps({"funnels": {"profiles": [], "sources": {}}}), encoding="utf-8")
        funnels.ROOT = root
        funnels.C.ROOT = root
        self.old_fa_root = funnels.FA.ROOT
        funnels.FA.ROOT = root   # the account registry (state/accounts.json) lives under fresh_accounts.ROOT
        funnels.C.cfg.cache_clear()

    def tearDown(self):
        funnels.ROOT = self.old_root
        funnels.FA.ROOT = self.old_fa_root
        funnels.C.ROOT = self.old_config_root
        funnels.C.cfg.cache_clear()
        self.tmp.cleanup()

    def test_registry_writes_stay_in_the_temp_dir(self):
        # Nov 15: past runs wrote ig_1 / ig_4 into the LIVE state/accounts.json (fresh_accounts kept its own ROOT)
        self.assertTrue(str(funnels.FA._path()).startswith(self.tmp.name), funnels.FA._path())

    def test_account_can_be_added_edited_and_archived_without_deleting_it(self):
        created = funnels.create_profile({
            "id": "ig_4", "label": "Instagram 4", "platform": "instagram",
            "ig_handle": "scarlett.four", "oopsie_page_ids": "bio-four",
            "stacked_link_ids": "Instagram 4",
        })
        self.assertEqual("ig_4", created["id"])
        self.assertEqual(["bio-four"], created["oopsie_pages"])
        updated = funnels.update_profile("ig_4", {"label": "IG Four", "destination_id": "stacked:four"})
        self.assertEqual("IG Four", updated["label"])
        self.assertEqual("stacked:four", updated["destination_id"])
        funnels.archive_profile("ig_4", True)
        self.assertEqual([], funnels.profiles())
        self.assertTrue(funnels.profile("ig_4")["archived"])

    def test_account_source_ids_cannot_be_silently_reused(self):
        funnels.create_profile({"id": "ig_1", "label": "IG One", "platform": "instagram",
                                "oopsie_page_ids": ["bio-one"]})
        with self.assertRaisesRegex(ValueError, "Oopsie page ID already belongs"):
            funnels.create_profile({"id": "ig_2", "label": "IG Two", "platform": "instagram",
                                    "oopsie_page_ids": ["bio-one"]})


class TestListSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.old_get_campaigns = funnels.S.get_campaigns
        self.old_campaign_view = funnels.campaign_view

    def tearDown(self):
        funnels.S.get_campaigns = self.old_get_campaigns
        funnels.campaign_view = self.old_campaign_view

    def test_legacy_campaigns_are_history_not_declared_tests(self):
        rows = [
            {"id": "camp_legacy", "name": "Old campaign", "profile_id": "ig_main",
             "mode": "reels", "variants": [], "stage": "formulate"},
            {"id": "test_1", "name": "Qualification", "profile_id": "ig_main",
             "mode": "next_n", "variants": [], "ofm_version": 1,
             "ofm_stage": "account_qualification", "target_reel_count": 9},
        ]
        funnels.S.get_campaigns = lambda: rows
        funnels.campaign_view = lambda cid: {
            "profile_label": "IG Main", "variants": [], "days_left": None,
            "iterative": ({"gate_status": "WAIT", "next_action": "FINISH_DECLARED_SAMPLE"}
                          if cid == "test_1" else {"gate_status": "LEGACY"}),
            "enrollment": {"assigned": 0, "target": 9, "open": True},
        }
        payload = funnels.campaigns_list()
        self.assertEqual(["test_1"], [row["id"] for row in payload["campaigns"]])
        self.assertEqual(["camp_legacy"], [row["id"] for row in payload["legacy"]])
        self.assertEqual(1, payload["summary"]["declared"])
        self.assertEqual(1, payload["summary"]["waiting"])


class FunnelWindowIntegrityTests(unittest.TestCase):
    def test_method_funnel_targets_are_the_builtin_defaults(self):
        self.assertEqual({
            "views": 100000, "profile_visits": 2.5, "link_clicks": 30.0,
            "card_clicks": 90.0, "fanvue_clicks": 90.0, "subs": 12.0,
        }, funnels.DEFAULT_STAGE_KPIS)

    def test_empty_daily_series_remains_unscored(self):
        original = funnels.S.get_daily
        funnels.S.get_daily = lambda _pid: []
        try:
            result = funnels.windowed_totals("ig_main", "2026-09-13", "2026-09-19")
        finally:
            funnels.S.get_daily = original
        self.assertEqual({metric: None for metric in funnels.BELOW_FOLD}, result)

    def test_counter_rollback_is_unscored_instead_of_negative(self):
        original = funnels.S.get_daily
        funnels.S.get_daily = lambda _pid: [
            {"date": "2026-09-10", "totals": {"link_clicks": 40, "card_clicks": 20,
                                                 "fanvue_clicks": 12, "subs": 4, "revenue": 30}},
            {"date": "2026-09-19", "totals": {"link_clicks": 10, "card_clicks": 8,
                                                 "fanvue_clicks": 5, "subs": 2, "revenue": 20}},
        ]
        try:
            result = funnels.windowed_totals("ig_main", "2026-09-11", "2026-09-19")
        finally:
            funnels.S.get_daily = original
        self.assertIsNone(result["link_clicks"])
        self.assertIsNone(result["subs"])
        self.assertEqual(-10, result["revenue"])


class ControlCenterSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.originals = {
            "profiles": control_center.F.profiles,
            "profile_funnel": control_center.F.profile_funnel,
            "account_source_mappings": control_center.F.account_source_mappings,
            "iterative_campaign_payload": control_center.F.iterative_campaign_payload,
            "evaluate_campaign": control_center.F.evaluate_campaign,
            "campaign_view": control_center.F.campaign_view,
            "get_campaigns": control_center.S.get_campaigns,
            "get_business_state": control_center.S.get_business_state,
            "get_campaign": control_center.S.get_campaign,
            "get_my_reels": control_center.S.get_my_reels,
            "get_funnel": control_center.S.get_funnel,
            "route": control_center.BS.route,
            "get_factory_plan": control_center.PF.get_plan,
            "lineage_records": control_center.RL.records,
        }
        control_center.PF.get_plan = lambda pid: {
            "profile_id": pid, "enabled": False, "weekly_reel_target": 0,
            "fresh_ec_target": 0, "variant_reel_target": 0, "read_age_days": 7,
            "notes": "", "cluster_allocations": [],
        }
        control_center.RL.records = lambda profile_id=None, test_id=None: []

    def tearDown(self):
        control_center.F.profiles = self.originals["profiles"]
        control_center.F.profile_funnel = self.originals["profile_funnel"]
        control_center.F.account_source_mappings = self.originals["account_source_mappings"]
        control_center.F.iterative_campaign_payload = self.originals["iterative_campaign_payload"]
        control_center.F.evaluate_campaign = self.originals["evaluate_campaign"]
        control_center.F.campaign_view = self.originals["campaign_view"]
        control_center.S.get_campaigns = self.originals["get_campaigns"]
        control_center.S.get_business_state = self.originals["get_business_state"]
        control_center.S.get_campaign = self.originals["get_campaign"]
        control_center.S.get_my_reels = self.originals["get_my_reels"]
        control_center.S.get_funnel = self.originals["get_funnel"]
        control_center.BS.route = self.originals["route"]
        control_center.PF.get_plan = self.originals["get_factory_plan"]
        control_center.RL.records = self.originals["lineage_records"]

    def test_legacy_campaign_does_not_assign_account_stage_or_live_test_count(self):
        legacy = {"id": "camp_0001", "name": "Old", "profile_id": "ig_main",
                  "variants": [], "end": "2026-07-29"}
        control_center.F.profiles = lambda: [
            {"id": "ig_main", "label": "IG Main", "platform": "instagram"}
        ]
        control_center.F.profile_funnel = lambda _pid: {
            "bottleneck": None,
            "steps": [{"key": "views", "label": "Views", "value": 10}],
            "macro_cr": None, "updated": None, "universal": {},
        }
        control_center.F.account_source_mappings = lambda: {"profiles": [{
            "profile_id": "ig_main", "integrity": {"ok": True, "issues": []},
            "oopsie_page_ids": ["bio-main"], "stacked_link_ids": ["Instagram 1"],
            "destination_id": "stacked:main", "destination_label": "Stacked main",
        }]}
        control_center.S.get_campaigns = lambda: [legacy]
        control_center.S.get_business_state = lambda: {
            "active_icp": {"id": "ICP-01"}, "active_position": {"id": "POS-01"},
            "active_brand_core": {"id": "BC-01"}, "test_id": None,
        }
        control_center.S.get_campaign = lambda _cid: None
        control_center.S.get_my_reels = lambda _pid: {"reels": []}
        control_center.S.get_funnel = lambda _pid: {}
        control_center.BS.route = lambda: {"gate_status": "UNSCORED"}
        payload = control_center.build()
        self.assertEqual(0, payload["summary"]["tests_live"])
        self.assertEqual(1, payload["summary"]["tests_setup"])
        self.assertEqual(0, payload["summary"]["content_target"])
        self.assertEqual(0, payload["summary"]["factory_accounts"])
        self.assertIsNone(payload["accounts"][0]["test_id"])
        self.assertEqual("account_qualification", payload["accounts"][0]["master_stage"])
        self.assertEqual("SETUP", payload["accounts"][0]["status"])
        self.assertEqual("CREATE_TEST", payload["accounts"][0]["gate"]["next_action"])
        self.assertIn("Test ID", payload["accounts"][0]["gate"]["missing"])
        self.assertEqual(10, payload["accounts"][0]["funnel"]["steps"][0]["value"])
        self.assertTrue(payload["accounts"][0]["mapping"]["integrity"]["ok"])
        self.assertEqual("setup", payload["accounts"][0]["scoreboard"]["kind"])
        self.assertEqual(30.0, payload["accounts"][0]["scoreboard"]["metrics"][0]["target"])   # 1115t: reel_schedule.QUALIFICATION_POLICY usr_target 30 (owner override 2026-10-13); 40 was the old playbook value
        self.assertEqual([], payload["upcoming_reads"])

    def test_account_arrow_surfaces_all_login_required_sources(self):
        control_center.S.get_my_reels = lambda _pid: {"reels": [
            {"instagram_insights": {"status": "LOGIN_REQUIRED"}},
        ]}
        control_center.S.get_funnel = lambda _pid: {"by_source": {
            "oopsie": {"status": "LOGIN_REQUIRED", "reason": "Oopsie login expired"},
            "stacked": {"status": "LOGIN_REQUIRED", "reason": "Stacked login expired"},
        }}
        auth = control_center._account_auth("ig_main")
        self.assertTrue(auth["login_required"])
        self.assertEqual({"instagram", "oopsie", "stacked"},
                         {row["source"] for row in auth["sources"]})

    def test_funnel_test_never_replaces_account_content_stage(self):
        content = {"id": "T-CONTENT", "name": "Stage A", "profile_id": "ig_main",
                   "ofm_version": 1, "evidence_domain": "reel", "ofm_stage": "stage_a",
                   "variants": [], "target_reel_count": 9, "updated": "2026-09-19"}
        funnel = {"id": "T-FUNNEL", "name": "CTA", "profile_id": "ig_main",
                  "ofm_version": 1, "evidence_domain": "funnel", "ofm_stage": "funnel_path",
                  "variants": [], "target_reel_count": 100, "updated": "2026-09-20"}
        control_center.F.profiles = lambda: [{"id": "ig_main", "label": "IG Main",
                                               "platform": "instagram"}]
        control_center.F.profile_funnel = lambda _pid: {"steps": [], "bottleneck": None}
        control_center.F.account_source_mappings = lambda: {"profiles": []}
        control_center.F.campaign_view = lambda cid: {"iterative": {
            "stage": "stage_a", "gate_status": "WAIT", "next_action": "FINISH_DECLARED_SAMPLE",
            "missing": ["reels 0/9"], "required": {"reels": 9}, "measurements": {}}}
        control_center.F.iterative_campaign_payload = lambda _campaign: {
            "stage": "stage_a", "sample": {"reels": 0}, "metrics": {}}
        control_center.F.evaluate_campaign = lambda campaign: {
            "stage": campaign.get("ofm_stage"), "gate_status": "WAIT",
            "next_action": "FINISH_DECLARED_SAMPLE", "measurements": {}}
        control_center.S.get_my_reels = lambda _pid: {"reels": []}
        control_center.S.get_funnel = lambda _pid: {}
        rows = control_center._account_rows([content, funnel])
        self.assertEqual("T-CONTENT", rows[0]["test_id"])
        self.assertEqual("stage_a", rows[0]["stage"])
        self.assertEqual("stage_a", rows[0]["master_stage"])
        self.assertEqual(["T-FUNNEL"], [row["id"] for row in rows[0]["funnel_tests"]])

    def test_stage_a_scoreboard_exposes_attention_usr_pvr_and_first_failure(self):
        campaign = {"id": "test_a", "ofm_stage": "stage_a"}
        control_center.F.iterative_campaign_payload = lambda _campaign: {
            "sample": {"reels": 9, "combined_reach": 5000,
                       "equal_age_complete": True, "sample_complete": True},
            "metrics": {"usr_numerator": 1200, "usr_denominator": 5000,
                        "pvr_numerator": 160, "pvr_denominator": 5000,
                        "reel_variants": [{}] * 9},
        }
        decision = {
            "gate_status": "BELOW_TARGET", "first_failed_kpi": "USR",
            "reason": "Attention passed and USR is the first failed KPI.",
            "required": {"reels": 9, "combined_reach": 3000,
                         "qualified_ecs": 2, "usr": 30.0, "pvr": 2.5},
            "measurements": {"attention_pass": True, "strong_ecs": 2,
                             "qualified_ecs": 1, "usr": 24.0, "pvr": 3.2},
            "repair_budget": {"usr_remaining": 1, "pvr_remaining": 1},
        }
        board = control_center._test_scoreboard(campaign, decision, {})
        values = {row["key"]: row for row in board["metrics"]}
        self.assertEqual("USR", board["first_failed_kpi"])
        self.assertEqual(24.0, values["usr"]["value"])
        self.assertEqual(3.2, values["pvr"]["value"])
        self.assertTrue(values["attention"]["value"])
        self.assertEqual(1, board["repair_budget"]["usr_remaining"])

    def test_equal_age_wait_opens_test_instead_of_create_queue(self):
        state = {"active_icp": {"id": "I"}, "active_position": {"id": "P"},
                 "active_brand_core": {"id": "B"}}
        accounts = [{"id": "p1", "label": "One", "test_id": "T-1", "test_name": "Read pending",
                     "status": "WAIT", "next_action": "FINISH_DECLARED_SAMPLE",
                     "progress": {"assigned": 9, "target": 9}, "final_read_at": "2026-09-30",
                     "auth": {}, "factory": {}}]
        actions = control_center._portfolio_actions(accounts, [])
        message = control_center._primary_message(state, accounts, actions)
        self.assertEqual("open_test", message["action_kind"])

    def test_missing_reels_opens_create_queue(self):
        state = {"active_icp": {"id": "I"}, "active_position": {"id": "P"},
                 "active_brand_core": {"id": "B"}}
        accounts = [{"id": "p1", "label": "One", "test_id": "T-1", "test_name": "Sample pending",
                     "status": "WAIT", "next_action": "FINISH_DECLARED_SAMPLE",
                     "progress": {"assigned": 1, "target": 9}, "auth": {}, "factory": {}}]
        actions = control_center._portfolio_actions(accounts, [])
        message = control_center._primary_message(state, accounts, actions)
        self.assertEqual("production", message["action_kind"])

    def test_weekly_output_counts_stage_b_reels_and_lineage_gaps(self):
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
        previous = (week_start - timedelta(days=1)).isoformat()
        current = today.isoformat()
        rows = [
            {"reel_url": "https://example.test/old", "test_id": "T-B",
             "execution_concept_id": "EC-OLD", "published_at": previous},
            {"reel_url": "https://example.test/variant", "test_id": "T-B",
             "execution_concept_id": "EC-OLD", "published_at": current},
            {"reel_url": "https://example.test/fresh", "test_id": "T-B",
             "execution_concept_id": "EC-NEW", "published_at": current},
        ]
        control_center.RL.records = lambda profile_id=None, test_id=None: rows
        cached = [
            {"url": "https://example.test/variant", "published_at": current},
            {"url": "https://example.test/fresh", "published_at": current},
            {"url": "https://example.test/unbound", "published_at": current},
        ]
        output = control_center._weekly_account_output("p1", {"T-B"}, cached)
        self.assertEqual(3, output["reels"])
        self.assertEqual(1, output["fresh_ecs"])
        self.assertEqual(1, output["variant_reels"])
        self.assertEqual(1, output["lineage_gaps"])

    def test_factory_requires_stage_b_pass_not_stage_label(self):
        campaign = {
            "id": "T-B", "profile_id": "p1", "ofm_stage": "stage_b",
            "evidence_domain": "reel", "strategy_cluster": {"id": "C5", "label": "C5"},
            "format": {"id": "F1", "label": "Talking head"},
        }
        control_center.S.get_my_reels = lambda _pid: {"reels": []}
        control_center.F.evaluate_campaign = lambda _campaign: {
            "gate_status": "UNSCORED", "evidence_result": None,
            "next_action": "COMPLETE_RAW_ATTENTION_MEASUREMENTS", "measurements": {},
        }
        self.assertFalse(control_center._factory_view("p1", [campaign])["available"])
        control_center.F.evaluate_campaign = lambda _campaign: {
            "gate_status": "PASS", "evidence_result": "B_PASS",
            "next_action": "PRODUCE_FRESH_ECS", "measurements": {},
        }
        self.assertTrue(control_center._factory_view("p1", [campaign])["available"])

    def test_stage_preview_covers_every_account_stage_without_real_ids(self):
        payload = control_center.build_demo()
        self.assertTrue(payload["demo"])
        labels = {row["stage_label"] for row in payload["accounts"]}
        self.assertEqual({
            "Setup — no Test ID", "Account qualification",
            "Stage A — qualify Cluster × Format", "Stage B — fresh EC supply",
            "C1 — treatment test", "C2 — matched Format test",
            "USR repair — final read", "PVR repair — final read", "Protected Production",
        }, labels)
        self.assertTrue(all(row.get("demo") for row in payload["accounts"]))
        self.assertTrue(all(str(row["id"]).startswith("demo_") for row in payload["accounts"]))
        setup = next(row for row in payload["accounts"] if row["id"] == "demo_setup")
        self.assertFalse(setup["scoreboard"]["metrics"][0]["scored"])
        c1 = next(row for row in payload["accounts"] if row["id"] == "demo_c1")
        self.assertEqual("Matched uplift", c1["scoreboard"]["bottleneck"]["label"])
        qualification = next(row for row in payload["accounts"]
                             if row["id"] == "demo_qualification")
        self.assertEqual(40.0, qualification["scoreboard"]["metrics"][0]["target"])
        funnel = qualification["funnel"]["steps"]
        self.assertEqual(4.5, funnel[1]["pct"])
        self.assertEqual(2.5, funnel[1]["kpi"])
        production = next(row for row in payload["accounts"] if row["id"] == "demo_production")
        self.assertTrue(production["factory"]["available"])
        self.assertEqual(12, production["factory"]["weekly"]["reel_target"])
        self.assertEqual(6, production["factory"]["content_rule"]["total"])
        self.assertEqual(1, production["factory"]["production_cluster_count"])
        self.assertEqual(1, len(production["factory"]["content_tests"]))
        self.assertEqual(1, len(production["factory"]["funnel_tests"]))


if __name__ == "__main__":
    unittest.main()
