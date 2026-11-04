"""Configurable test design (owner decision 2026-10-18: Qualification and Stage A = 3 ECs x 2 RVs = 6 Normal Reels)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from core import funnels
from core import iterative_ofm as ofm
from tests.fresh_legacy_fixtures import register_legacy_accounts

TD = funnels.TD           # the same module object funnels uses


def design(ecs=3, rvs=2, passing=None, baseline=None):
    out = {"ecs": ecs, "rvs_per_ec": rvs, "passing_rvs_per_strong_ec": passing}
    if baseline is not None:
        out["baseline_reels"] = baseline
    return out


def stage_a_payload(rvs_per_ec=2, ecs=3, passing=None, pass_slots=(1,)):
    rows = []
    for ec in range(1, ecs + 1):
        for slot in range(1, rvs_per_ec + 1):
            ok = slot in pass_slots
            rows.append({"id": f"EC{ec}-RV{slot}", "execution_concept_id": f"EC{ec}",
                         "views": 1000 if ok else 500, "accounts_reached": 500,
                         "three_second_watch_pct": 65 if ok else 50, "skip_pct": 35 if ok else 45,
                         "valid": True, "usr_numerator": 175, "usr_denominator": 500,
                         "pvr_numerator": 16, "pvr_denominator": 500})
    n = len(rows)
    return {"stage": "stage_a", "test_design": design(ecs, rvs_per_ec, passing),
            "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
            "sample": {"reels": n, "combined_reach": 500 * n, "equal_age_complete": True, "sample_complete": True},
            "metrics": {"attention_baseline": {"frozen": True, "reel_count": 9, "views_median": 600, "reach_median": 400},
                        "reel_variants": rows, "usr_numerator": 175 * n, "usr_denominator": 500 * n,
                        "pvr_numerator": 16 * n, "pvr_denominator": 500 * n}}


def qualification_payload(usr_numerator, reels=6, with_design=True, window=None):
    payload = {"stage": "account_qualification",
               "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
               "sample": {"reels": reels, "combined_reach": 3600, "equal_age_complete": True, "sample_complete": True},
               "metrics": {"usr_numerator": usr_numerator, "usr_denominator": 3600}}
    if with_design:
        payload["test_design"] = design()
    if window:
        payload["qualification_window"] = window
    return payload


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test_design.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_are_the_owner_decision(self):
        d = TD.get(self.path)
        self.assertEqual((3, 2, 6), tuple(d["stages"]["account_qualification"][k] for k in ("ecs", "rvs_per_ec", "reels")))
        self.assertEqual((3, 2, 6), tuple(d["stages"]["stage_a"][k] for k in ("ecs", "rvs_per_ec", "reels")))
        self.assertEqual(1, d["stages"]["stage_a"]["passing_rvs_per_strong_ec"])    # owner: 1 of 2 RVs passes

    def test_change_validate_and_snapshot(self):
        TD.save({"stages": {"stage_a": {"ecs": 4, "rvs_per_ec": 3, "passing_rvs_per_strong_ec": 2}}}, "Vincent", self.path)
        d = TD.get(self.path)
        self.assertEqual(12, d["stages"]["stage_a"]["reels"])
        self.assertEqual(2, d["version"])
        snap = TD.snapshot("stage_a", self.path)
        self.assertEqual((4, 3, 12, 2), (snap["ecs"], snap["rvs_per_ec"], snap["reels"], snap["passing_rvs_per_strong_ec"]))
        b = TD.snapshot("stage_b", self.path)                                   # repairs/B/C2 follow Stage A
        self.assertEqual((4, 3, 12, 2), (b["ecs"], b["rvs_per_ec"], b["reels"], b["passing_rvs_per_strong_ec"]))
        self.assertEqual(6, b["baseline_reels"])                                 # baseline = the Qualification Reels
        self.assertEqual(6, TD.snapshot("account_qualification", self.path)["v2_reels"])
        self.assertIsNone(TD.snapshot("production", self.path))
        for bad in ({"stage_a": {"ecs": 0}}, {"stage_a": {"rvs_per_ec": "x"}},
                    {"stage_a": {"rvs_per_ec": 2, "passing_rvs_per_strong_ec": 3}}, {"c2": {"ecs": 3}}):
            with self.assertRaises(ValueError):
                TD.save({"stages": bad}, "Vincent", self.path)
        TD.save({"stages": {"stage_a": {"passing_rvs_per_strong_ec": ""}}}, "Vincent", self.path)
        self.assertIsNone(TD.get(self.path)["stages"]["stage_a"]["passing_rvs_per_strong_ec"])

    def test_lowering_rvs_clears_a_pass_count_that_no_longer_fits(self):
        TD.save({"stages": {"stage_a": {"rvs_per_ec": 3, "passing_rvs_per_strong_ec": 3}}}, "V", self.path)
        TD.save({"stages": {"stage_a": {"rvs_per_ec": 2}}}, "V", self.path)
        self.assertIsNone(TD.get(self.path)["stages"]["stage_a"]["passing_rvs_per_strong_ec"])


class ScoringTests(unittest.TestCase):
    def test_stage_a_stays_pending_until_the_within_ec_rule_is_set(self):
        result = ofm.evaluate(stage_a_payload())
        self.assertEqual("PENDING", result["gate_status"])
        self.assertEqual("OWNER_DECISION_WITHIN_EC_RULE", result["next_action"])
        self.assertIn("DECLARE_A_PASS", result["prohibited_actions"])
        att = result["measurements"]["attention"]
        self.assertEqual(6, len(att["variants"]))
        self.assertTrue(all(ec["strong"] is None for ec in att["execution_concepts"]))
        self.assertEqual(6, result["required"]["reels"])

    def test_stage_a_scores_once_the_owner_sets_the_rule(self):
        one = ofm.evaluate(stage_a_payload(passing=1, pass_slots=(1,)))
        self.assertEqual(("PASS", "A_PASS"), (one["gate_status"], one["evidence_result"]))
        both = ofm.evaluate(stage_a_payload(passing=2, pass_slots=(1,)))
        self.assertEqual(("BELOW_TARGET", "ATTENTION"), (both["gate_status"], both["first_failed_kpi"]))

    def test_the_baseline_is_the_qualification_reels(self):
        payload = stage_a_payload(passing=1)
        payload["test_design"]["baseline_reels"] = 6
        payload["metrics"]["attention_baseline"]["reel_count"] = 6
        self.assertEqual("PASS", ofm.evaluate(payload)["gate_status"])            # 6 Qualification Reels are enough
        payload["metrics"]["attention_baseline"]["reel_count"] = 5
        result = ofm.evaluate(payload)
        self.assertEqual("INVALID", result["gate_status"])
        self.assertIn("attention baseline has 5/6 Reels", result["missing"])
        legacy = stage_a_payload(rvs_per_ec=3, passing=2)
        legacy.pop("test_design")
        legacy["metrics"]["attention_baseline"]["reel_count"] = 6
        self.assertEqual("INVALID", ofm.evaluate(legacy)["gate_status"])          # historical rule unchanged

    def test_matrix_must_match_the_tests_own_design(self):
        old_shape = stage_a_payload(rvs_per_ec=3)
        old_shape["test_design"] = design()
        result = ofm.evaluate(old_shape)
        self.assertEqual("INVALID", result["gate_status"])
        self.assertIn("attention matrix has 9/6 Reel variants", result["missing"])

    def test_short_sample_waits(self):
        payload = qualification_payload(1200, reels=5)
        result = ofm.evaluate(payload)
        self.assertEqual(("WAIT", "FINISH_DECLARED_SAMPLE"), (result["gate_status"], result["next_action"]))
        self.assertIn("reels 5/6", result["missing"])

    def test_qualification_uses_30_percent_and_never_replaces_the_account(self):
        passed = ofm.evaluate(qualification_payload(1100))                 # 30.6%
        self.assertEqual("PASS", passed["gate_status"])
        below = ofm.evaluate(qualification_payload(1000))                  # 27.8%: one matched 6-Reel V2 remains
        self.assertEqual(("BELOW_TARGET", "RUN_ACCOUNT_QUALIFICATION_V2"), (below["gate_status"], below["next_action"]))
        self.assertNotIn("attention", {k for k in below["required"]})       # no attention or PVR gates
        self.assertNotIn("pvr", below["required"])
        used = qualification_payload(1000)
        used["repairs_used"] = {"account_qualification": 1}                 # V2 already used: the owner decides
        after = ofm.evaluate(used)
        self.assertEqual("OWNER_REVIEW_REQUIRED", after["next_action"])
        self.assertIn("REPLACE_ACCOUNT", after["prohibited_actions"])
        v2 = qualification_payload(1000)
        v2["sample"].update(qualification_phase="v2", matched_retest=True)
        v2["test_design"]["v2_reels"] = 6
        self.assertEqual("OWNER_REVIEW_REQUIRED", ofm.evaluate(v2)["next_action"])

    def test_missing_evidence_after_the_deadline_is_inconclusive(self):
        day1 = date.today() - timedelta(days=10)
        window = {"day1": day1.isoformat(), "deadline": (day1 + timedelta(days=4)).isoformat(), "phase": "v1"}
        payload = qualification_payload(1100, window=window)
        payload["sample"]["sample_complete"] = False
        result = ofm.evaluate(payload)
        self.assertEqual(("INCONCLUSIVE", "OWNER_REVIEW_REQUIRED"), (result["evidence_result"], result["next_action"]))
        self.assertIn("REPLACE_ACCOUNT", result["prohibited_actions"])

    def test_historical_tests_keep_their_original_rules(self):
        legacy = qualification_payload(1300, reels=9, with_design=False)      # 36.1%: below the old 40%
        self.assertEqual("BELOW_TARGET", ofm.evaluate(legacy)["gate_status"])
        self.assertEqual(9, ofm.evaluate(qualification_payload(1300, reels=8, with_design=False))["required"]["reels"])

    def test_repairs_stage_b_and_c2_use_the_same_design(self):
        for stage in ("usr_repair", "pvr_repair", "stage_b"):
            payload = stage_a_payload(passing=1)
            payload["stage"] = stage
            result = ofm.evaluate(payload)
            self.assertEqual("PASS", result["gate_status"], (stage, result["reason"]))
            self.assertEqual(6, result["required"]["reels"])
        nine = stage_a_payload(rvs_per_ec=3, passing=1)
        nine["stage"] = "usr_repair"
        nine["test_design"] = design(passing=1)
        self.assertEqual("INVALID", ofm.evaluate(nine)["gate_status"])           # a 9-Reel repair no longer fits


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        register_legacy_accounts(self, self.tmp.name, ["acct-d"])
        self.saved = (funnels.S.CAMPAIGNS, TD.PATH)
        funnels.S.CAMPAIGNS = Path(self.tmp.name) / "campaigns.json"
        TD.PATH = Path(self.tmp.name) / "test_design.json"

    def tearDown(self):
        funnels.S.CAMPAIGNS, TD.PATH = self.saved
        self.tmp.cleanup()

    def test_new_tests_copy_the_current_design_and_keep_it(self):
        camp = funnels.create_campaign({"name": "Q", "profile_id": "acct-d", "ofm_stage": "account_qualification"})
        self.assertEqual((3, 2, 6), (camp["test_design"]["ecs"], camp["test_design"]["rvs_per_ec"], camp["target_reel_count"]))
        TD.save({"stages": {"account_qualification": {"ecs": 4}}}, "Vincent")        # later change
        stored = funnels.S.get_campaign(camp["id"])
        self.assertEqual(6, TD.reels(stored))                                      # the launched test keeps 6
        newer = funnels.create_campaign({"name": "Q2", "profile_id": "acct-d", "ofm_stage": "account_qualification"})
        self.assertEqual(8, newer["target_reel_count"])
        with self.assertRaises(ValueError):
            funnels.create_campaign({"name": "Q3", "profile_id": "acct-d", "ofm_stage": "account_qualification",
                                     "target_reel_count": 9})


class QualificationClockV195(unittest.TestCase):
    """v195: the live read is 48 h after the last Reel, so a Day 1 + 2 deadline is a valid window (was Day 1 + 3)."""

    def window(self, deadline):
        return {"phase": "v1", "day1": "2026-10-20", "deadline": deadline, "final_read_at": deadline}

    def test_48h_window_is_valid(self):
        out = ofm.evaluate(qualification_payload(1260, window=self.window("2026-10-22")))
        self.assertNotEqual("RESTORE_QUALIFICATION_WINDOW", out["next_action"])
        self.assertNotEqual("UNSCORED", out["gate_status"])

    def test_window_shorter_than_48h_is_invalid(self):
        out = ofm.evaluate(qualification_payload(1260, window=self.window("2026-10-21")))
        self.assertEqual("RESTORE_QUALIFICATION_WINDOW", out["next_action"])


if __name__ == "__main__":
    unittest.main()


class AttentionGateSettingV187(unittest.TestCase):
    """v187 (Vincent 2026-10-26: "Yes, attention gate at 1 strong EC")."""

    def test_default_is_old_rule_and_setting_saves(self):
        import tempfile
        from pathlib import Path as _P
        with tempfile.TemporaryDirectory() as d:
            p = _P(d) / "test_design.json"
            self.assertEqual(TD.get(p)["stages"]["stage_a"]["strong_ecs_for_attention"], 1)   # v195 default = live rule
            out = TD.save({"stages": {"stage_a": {"strong_ecs_for_attention": 1}}}, by="test", path=p)
            self.assertEqual(out["stages"]["stage_a"]["strong_ecs_for_attention"], 1)
            self.assertEqual(TD.snapshot("stage_a", p)["strong_ecs_for_attention"], 1)
            with self.assertRaises(ValueError):
                TD.save({"stages": {"stage_a": {"strong_ecs_for_attention": 4}}}, by="test", path=p)

    def test_gate_uses_setting(self):
        self.assertEqual(ofm._strong_ecs_needed(None), 1)   # v195 fallback = 1 strong EC
        self.assertEqual(ofm._strong_ecs_needed({"ecs": 3, "strong_ecs_for_attention": 1}), 1)
        self.assertEqual(ofm._strong_ecs_needed({"ecs": 3, "strong_ecs_for_attention": 2}), 2)
