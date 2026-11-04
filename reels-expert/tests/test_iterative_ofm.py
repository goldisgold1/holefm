from __future__ import annotations

import unittest

from core import iterative_ofm as ofm


def attention_metrics():
    rows = []
    reaches = [500, 450, 350, 500, 450, 350, 500, 450, 450]
    for index, reach in enumerate(reaches, 1):
        ec = (index - 1) // 3 + 1
        slot = (index - 1) % 3 + 1
        passing = slot <= 2 and not (ec == 3 and slot == 2)
        views = 1000 if slot == 1 else 900 if passing else 500 if slot == 3 else 800
        rows.append({
            "id": f"EC{ec}-RV{slot}", "execution_concept_id": f"EC-{ec}",
            "views": views, "accounts_reached": reach,
            "three_second_watch_pct": 65 if passing else 55,
            "skip_pct": 35 if passing else 45, "valid": True,
            "organic_us_reach": reach * 0.35, "usr_denominator": reach,
            "profile_visits": reach * 0.031, "pvr_denominator": reach,
        })
    return {
        "attention_baseline": {"frozen": True, "reel_count": 9,
                               "views_median": 600, "reach_median": 400},
        "reel_variants": rows,
    }


def base(stage="stage_a"):
    attention = attention_metrics()
    return {
        "stage": stage,
        "validation": {"tracking_valid": True, "account_healthy": True,
                       "fixed_conditions_valid": True},
        "sample": {"reels": 9, "combined_reach": 4000,
                   "equal_age_complete": True, "sample_complete": True},
        "metrics": {**attention, "attention_pass": True, "strong_ecs": 2,
                    "qualified_ecs": 2, "usr": 35, "pvr": 3.1,
                    "usr_numerator": 1400, "usr_denominator": 4000,
                    "pvr_numerator": 124, "pvr_denominator": 4000},
    }


def c1_pairs(challenger_primary=120, challenger_usr=35, challenger_pvr=3.0):
    pairs = []
    for index in range(1, 4):
        def row(role, primary):
            reach = 500
            return {
                "id": f"PAIR-{index}-{role}", "views": 1000,
                "accounts_reached": reach, "three_second_watch_pct": 65,
                "skip_pct": 35, "valid": True, "primary_value": primary,
                "usr_numerator": reach * (challenger_usr / 100 if role == "challenger" else .35),
                "usr_denominator": reach,
                "pvr_numerator": reach * (challenger_pvr / 100 if role == "challenger" else .03),
                "pvr_denominator": reach,
            }
        pairs.append({"id": f"PAIR-{index}", "matched_conditions": True,
                      "control": row("control", 100),
                      "challenger": row("challenger", challenger_primary)})
    return pairs


class IterativeOfmTests(unittest.TestCase):
    def test_waits_for_equal_age_sample(self):
        p = base(); p["sample"]["equal_age_complete"] = False
        r = ofm.evaluate(p)
        self.assertEqual("WAIT", r["gate_status"])
        self.assertEqual("FINISH_DECLARED_SAMPLE", r["next_action"])

    def test_missing_tracking_is_unscored(self):
        p = base(); p["validation"]["tracking_valid"] = None
        r = ofm.evaluate(p)
        self.assertEqual("UNSCORED", r["gate_status"])
        self.assertEqual("RESTORE_TRACKING", r["next_action"])

    def test_qualification_is_baseline_not_stage_a_pass(self):
        p = base("account_qualification"); p["metrics"] = {
            "usr": 42, "usr_numerator": 1680, "usr_denominator": 4000,
        }
        r = ofm.evaluate(p)
        self.assertEqual("PASS", r["gate_status"])
        self.assertEqual("BASELINE", r["evidence_result"])
        self.assertEqual("RUN_STAGE_A", r["next_action"])

    def test_first_failed_kpi_sequence(self):
        p = base()
        for key in ("attention_pass", "strong_ecs", "qualified_ecs"):
            p["metrics"].pop(key)
        for row in p["metrics"]["reel_variants"]:
            row["three_second_watch_pct"] = 40   # recorded, not a gate (owner 2026-10-25)
        self.assertNotEqual("ATTENTION", ofm.evaluate(p)["first_failed_kpi"])
        for row in p["metrics"]["reel_variants"]:
            row["skip_pct"] = 60
        self.assertEqual("ATTENTION", ofm.evaluate(p)["first_failed_kpi"])
        p = base(); p["metrics"].update({"usr": 20, "usr_numerator": 800})
        self.assertEqual("RUN_USR_REPAIR", ofm.evaluate(p)["next_action"])
        p = base(); p["metrics"].update({"pvr": 1.2, "pvr_numerator": 48})
        # v180 (Vincent 2026-10-26: "profile visits doesnt matter until Stage b"): a low PVR never blocks Stage A;
        # it is still computed and recorded as evidence.
        r = ofm.evaluate(p)
        self.assertEqual(("PASS", "A_PASS", "PRODUCE_FRESH_ECS"), (r["gate_status"], r["evidence_result"], r["next_action"]))
        self.assertEqual((1.2, False), (r["measurements"]["pvr"], r["measurements"]["pvr_gate"]))

    def test_result_preserves_raw_measurements_and_fixed_conditions(self):
        p = base()
        p["metrics"].update({"usr_numerator": 1400, "usr_denominator": 4000,
                             "pvr_numerator": 124, "pvr_denominator": 4000})
        result = ofm.evaluate(p)
        self.assertEqual(1400.0, result["measurements"]["usr_numerator"])
        self.assertEqual(4000.0, result["measurements"]["pvr_denominator"])
        self.assertIn("Brand Core", result["must_stay_fixed"])

    def test_percent_only_kpi_is_unscored(self):
        p = base(); p["metrics"].pop("usr_numerator"); p["metrics"].pop("usr_denominator")
        result = ofm.evaluate(p)
        self.assertEqual("UNSCORED", result["gate_status"])
        self.assertEqual("RESTORE_RAW_KPI_COUNTS", result["next_action"])

    def test_percentage_conflicting_with_raw_counts_is_invalid(self):
        p = base(); p["metrics"]["usr"] = 20
        result = ofm.evaluate(p)
        self.assertEqual("INVALID", result["gate_status"])
        self.assertEqual("FIX_METRIC_CALCULATION", result["next_action"])

    def test_stage_a_passes_to_stage_b(self):
        r = ofm.evaluate(base())
        self.assertEqual("A_PASS", r["evidence_result"])
        # v181: an A_PASS starts Production (fresh ECs); Stage B is an optional formal test.
        self.assertEqual("PRODUCE_FRESH_ECS", r["next_action"])

    def _one_ec_usr(self, stage, fractions):
        # v183 helper: per-EC organic US share (EC-1, EC-2, EC-3); batch USR / summary counts follow the raw rows.
        p = base(stage)
        for key in ("attention_pass", "strong_ecs", "qualified_ecs"):
            p["metrics"].pop(key)
        num = 0.0
        for row in p["metrics"]["reel_variants"]:
            ec = int(row["execution_concept_id"].rsplit("-", 1)[-1])
            row["organic_us_reach"] = row["accounts_reached"] * fractions[ec - 1]
            num += row["organic_us_reach"]
        p["metrics"].update({"usr": round(100 * num / 4000, 4), "usr_numerator": num})
        return p

    def test_stage_a_passes_with_one_qualified_ec(self):
        # v183 (Vincent 2026-10-26 18:03 ICT: "if a good cluster 1 EC get atleast 30%+ ... we could upgrade that"):
        # 1 strong EC with its own USR >= 30% passes Stage A; REPEATABILITY no longer fails it.
        r = ofm.evaluate(self._one_ec_usr("stage_a", (0.6, 0.1, 0.35)))
        self.assertEqual(1, r["measurements"]["qualified_ecs"])
        self.assertEqual(("PASS", "A_PASS", "PRODUCE_FRESH_ECS", None),
                         (r["gate_status"], r["evidence_result"], r["next_action"], r["first_failed_kpi"]))
        self.assertEqual(1, ofm.stage_rules("stage_a")["qualified_ecs"])
        r = ofm.evaluate(self._one_ec_usr("usr_repair", (0.6, 0.1, 0.35)))
        self.assertEqual("A_PASS", r["evidence_result"])

    def test_stage_a_without_a_qualified_ec_is_repeatability(self):
        # v183: the batch USR passes on the weak EC alone, but no strong EC has its own USR >= 30%.
        r = ofm.evaluate(self._one_ec_usr("stage_a", (0.1, 0.1, 0.8143)))
        self.assertEqual(0, r["measurements"]["qualified_ecs"])
        self.assertEqual(("BELOW_TARGET", "REPEATABILITY", "RUN_NEW_STAGE_A_TEST"),
                         (r["gate_status"], r["first_failed_kpi"], r["next_action"]))

    def test_stage_b_still_needs_two_qualified_ecs(self):
        self.assertEqual(2, ofm.stage_rules("stage_b")["qualified_ecs"])

    def test_usr_repair_rechecks_pvr_before_passing(self):
        # v180 (owner 2026-10-26): the USR repair is Stage A family: Attention + USR pass it (A_PASS); PVR is evidence only,
        # so missing profile-visit counts no longer leave it UNSCORED.
        passing = ofm.evaluate(base("usr_repair"))
        self.assertEqual("A_PASS", passing["evidence_result"])
        missing = base("usr_repair")
        missing["metrics"].pop("pvr_numerator")
        missing["metrics"].pop("pvr_denominator")
        result = ofm.evaluate(missing)
        self.assertEqual(("PASS", None), (result["gate_status"], result["measurements"]["pvr"]))

    def test_manual_attention_flags_without_raw_rows_are_unscored(self):
        p = base()
        p["metrics"].pop("attention_baseline")
        p["metrics"].pop("reel_variants")
        result = ofm.evaluate(p)
        self.assertEqual("UNSCORED", result["gate_status"])
        self.assertEqual("COMPLETE_RAW_ATTENTION_MEASUREMENTS", result["next_action"])

    def test_attention_is_derived_from_each_variant_and_ec(self):
        result = ofm.evaluate(base())
        attention = result["measurements"]["attention"]
        self.assertEqual("PASS", attention["status"])
        self.assertEqual(2, attention["strong_ecs"])
        self.assertEqual(2, attention["qualified_ecs"])
        self.assertEqual(9, len(attention["variants"]))
        self.assertFalse(next(row for row in attention["variants"]
                              if row["id"] == "EC3-RV2")["attention_pass"])

    def test_supplied_attention_rollup_cannot_override_raw_evidence(self):
        p = base()
        p["metrics"]["strong_ecs"] = 3
        result = ofm.evaluate(p)
        self.assertEqual("INVALID", result["gate_status"])
        self.assertEqual("RERUN_INVALID_ATTENTION_WINDOW", result["next_action"])

    def test_invalid_variant_invalidates_the_attention_window(self):
        p = base()
        p["metrics"]["reel_variants"][0]["valid"] = False
        result = ofm.evaluate(p)
        self.assertEqual("INVALID", result["gate_status"])
        self.assertEqual("RERUN_INVALID_ATTENTION_WINDOW", result["next_action"])

    def test_legacy_confirmation_stage_normalizes_to_stage_b(self):
        self.assertEqual("stage_b", ofm.normalize_stage("confirmation"))

    def test_c1_rejects_story_change(self):
        p = base("c1")
        p["sample"] = {"matched_pairs": 3, "equal_age_complete": True, "sample_complete": True}
        p["validation"].update({"story_fixed": False, "one_treatment_axis": True})
        p["metrics"] = {"attention_baseline": attention_metrics()["attention_baseline"],
                        "c1_pairs": c1_pairs()}
        r = ofm.evaluate(p)
        self.assertEqual("INVALID", r["gate_status"])

    def test_c1_manual_summary_cannot_create_a_pass(self):
        p = base("c1")
        p["sample"] = {"matched_pairs": 3, "equal_age_complete": True, "sample_complete": True}
        p["validation"].update({"story_fixed": True, "one_treatment_axis": True})
        p["metrics"] = {"guardrails_pass": True, "primary_uplift_pct": 30}
        r = ofm.evaluate(p)
        self.assertEqual("UNSCORED", r["gate_status"])
        self.assertEqual("COMPLETE_C1_MEASUREMENTS", r["next_action"])

    def test_c1_pass_is_derived_from_raw_pairs(self):
        p = base("c1")
        p["sample"] = {"equal_age_complete": True, "sample_complete": True}
        p["validation"].update({"story_fixed": True, "one_treatment_axis": True})
        p["metrics"] = {"attention_baseline": attention_metrics()["attention_baseline"],
                        "c1_pairs": c1_pairs(challenger_primary=125)}
        r = ofm.evaluate(p)
        self.assertEqual("PASS", r["gate_status"])
        self.assertEqual(25.0, r["measurements"]["primary_uplift_pct"])

    def test_c1_orders_usr_before_pvr_and_uplift(self):
        p = base("c1")
        p["sample"] = {"equal_age_complete": True, "sample_complete": True}
        p["validation"].update({"story_fixed": True, "one_treatment_axis": True})
        p["metrics"] = {"attention_baseline": attention_metrics()["attention_baseline"],
                        "c1_pairs": c1_pairs(challenger_primary=125, challenger_usr=20)}
        r = ofm.evaluate(p)
        self.assertEqual("USR", r["first_failed_kpi"])

    def test_c2_requires_matched_story(self):
        p = base("c2"); p["validation"]["story_fixed"] = False
        r = ofm.evaluate(p)
        self.assertEqual("SEND_CHANGED_STORY_TO_STAGE_B", r["next_action"])

    def test_production_winner_is_protected_from_downstream_failure(self):
        r = ofm.evaluate({"stage": "production", "protected_production": True,
                          "first_failed_downstream_gate": "LINK_CLICK"})
        self.assertTrue(r["protected_production"])
        self.assertIn("MUTATE_PRODUCTION_WINNER", r["prohibited_actions"])

    def test_production_label_without_protected_winner_cannot_create_a_pass(self):
        r = ofm.evaluate({"stage": "production", "protected_production": False})
        self.assertEqual("UNSCORED", r["gate_status"])
        self.assertEqual("RESTORE_A_PASS_PRODUCTION_SOURCE", r["next_action"])   # v181: Production sources from an A_PASS
        self.assertFalse(r["protected_production"])

    def test_parent_change_requires_owner_review(self):
        p = base(); p["parent_change_requested"] = "position"
        self.assertEqual("OWNER_REVIEW_REQUIRED", ofm.evaluate(p)["gate_status"])


if __name__ == "__main__":
    unittest.main()
