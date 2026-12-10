"""Verification suite for drop-qual-1207 (Vincent Dec 7 2026):
Standalone Qualification retired & merged into Stage A (6 distinct ECs x 1, zero RV2).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path("/home/admin/reels-expert")
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestDropQual1207(unittest.TestCase):
    def test_rules_of_record_and_launch_template(self):
        ror = json.loads((ROOT / "state" / "rules_of_record.json").read_text(encoding="utf-8"))
        self.assertEqual(ror["version"], "2026.12.07-2")
        by_id = {r["id"]: r for r in ror["rules"]}
        for rid in ("R-QUAL", "R-QUAL-NO-V2", "R-QUAL-EMPTY-BANK", "R-QUAL-BANK"):
            self.assertTrue(by_id[rid].get("retired"), f"{rid} must be marked retired")
        self.assertIn("6 distinct ECs", by_id["R-STAGEA"]["text"])
        self.assertIn("18%", by_id["R-STAGEA"]["text"])
        self.assertIn("12", by_id["R-STAGEA"]["text"])
        self.assertIn("prompt_only", by_id["R-MIX"]["text"])
        self.assertIn("wan3_0", by_id["R-MIX"]["text"])
        self.assertIn("Stage A directly", by_id["R-NEW-ACCOUNTS"]["text"])

        mlt = json.loads((ROOT / "state" / "model_launch_template.json").read_text(encoding="utf-8"))
        step14 = mlt["steps"][13]
        self.assertEqual(
            step14["title"],
            "Start first Stage A batch (6 distinct ECs, zero RV2) on {name}'s first account once setup is green",
        )

    def test_pmf_ladder_no_qualify(self):
        import pmf_ladder as PL

        step_keys = [k for k, _, _ in PL.STEPS]
        self.assertNotIn("qualify", step_keys)
        self.assertEqual(
            PL._LADDER_ORDER,
            ("craft", "accounts", "stage_a", "production", "position", "money", "keep"),
        )
        stage_a_dec = dict((k, d) for k, _, d in PL.STEPS)["stage_a"]
        self.assertIn("6 distinct ECs", stage_a_dec)
        self.assertIn("zero RV2", stage_a_dec)
        self.assertIn("<18%", stage_a_dec)
        self.assertIn("12", stage_a_dec)
        self.assertEqual(PL.qual_options([{"status": "active", "usr": 45.0, "cluster": "C5"}]), [])

    def test_account_stage_direct_to_stage_a(self):
        import account_stage as AS

        # Setup-complete account with no tests enters Stage A eligibility directly
        r = AS.classify({"id": "acc_new", "label": "@new_acct"}, [])
        self.assertEqual(r["stage"], "qualified")
        self.assertEqual(r["stage_label"], "Ready for Stage A")
        self.assertTrue(r["qualified_ever"])

        # Even if a legacy qualification test exists without decision, zero new qualifying/failed_qualification transitions
        legacy_q = [{"id": "camp_old_q", "profile_id": "acc_new", "ofm_stage": "account_qualification"}]
        r2 = AS.classify({"id": "acc_new", "label": "@new_acct"}, legacy_q)
        self.assertNotIn(r2["stage"], ("qualifying", "failed_qualification"))

    def test_slot_plan_and_slot_ready_6_ecs_zero_rv2(self):
        import slot_plan as SP
        import slot_ready as SR

        self.assertIsNone(SP.qual_batch_for("acc_1", {"items": ["x"]}))
        self.assertIsNone(SP.qual_cluster_for("acc_1"))
        self.assertEqual(SP.DEFAULTS["stage_a_ecs"], 6)
        self.assertEqual(SP.DEFAULTS["stage_a_rv_per_ec"], 1)
        self.assertEqual(SP.DEFAULTS["stage_a_max_ecs"], 12)
        self.assertTrue(SP.qual_plan("M1", {}).get("retired"))

        self.assertEqual(SR.DESIGN_DEFAULT, (6, 1))
        self.assertEqual(SR.design({"id": "camp_1", "ofm_stage": "stage_a"}), (6, 1))
        # Even if a legacy test_design asks for rvs_per_ec=2, Stage A enforces rv_count=1 (zero RV2)
        self.assertEqual(SR.design({"id": "camp_2", "ofm_stage": "stage_a", "test_design": {"ecs": 6, "rvs_per_ec": 2}}), (6, 1))
        self.assertEqual(SR.design({"id": "camp_3", "ofm_stage": "stage_a", "test_design": {"ecs": 12, "rvs_per_ec": 2}}), (12, 1))

        card = SR.stagea_card(
            {"id": "camp_1", "ofm_stage": "stage_a", "strategy_cluster": {"id": "V1", "label": "V1"}, "profile_id": "acc_1"},
            "ABC123",
            task_id="t1",
        )
        self.assertEqual(len(card["variants"]), 1)
        self.assertTrue(card["variants"][0]["id"].endswith("-RV1"))
        self.assertFalse(any("RV2" in v["id"] for v in card["variants"]))

    def test_stage_a_us_bands_and_cross_account_diagnosis(self):
        import judge as J
        import next_test as NT
        import autoloop as AL

        # 1. >=30% US PASS
        v_pass = J.stage_a_us_verdict(34.2, ecs_count=6, cluster="V1", profile_id="acc_a", tests=[])
        self.assertEqual(v_pass["band"], "pass")
        self.assertEqual(v_pass["verdict"], "PASS")
        self.assertFalse(v_pass["replace_account"])

        # 2. <18% US instant FAIL (no cross-account pass -> swap vertical)
        v_fail = J.stage_a_us_verdict(14.0, ecs_count=6, cluster="V1", profile_id="acc_a", tests=[])
        self.assertEqual(v_fail["band"], "instant_fail")
        self.assertEqual(v_fail["verdict"], "FAIL")
        self.assertFalse(v_fail["replace_account"])

        # 3. <18% US instant FAIL WITH cross-account US >=30% pass on same vertical -> REPLACE_ACCOUNT
        other_tests = [
            {
                "id": "camp_other",
                "profile_id": "acc_b",
                "ofm_stage": "stage_a",
                "strategy_cluster": {"id": "V1"},
                "qualification_read": {"us_pct": 38.5, "decision": {"value": "PASS"}},
            }
        ]
        v_rep = NT.stage_a_us_verdict(
            12.5, ecs_count=6, cluster="V1", profile_id="acc_a", model_id="M1",
            tests=other_tests, acct_model={"acc_a": "M1", "acc_b": "M1"},
        )
        self.assertEqual(v_rep["band"], "instant_fail")
        self.assertEqual(v_rep["verdict"], "REPLACE_ACCOUNT")
        self.assertTrue(v_rep["replace_account"])
        self.assertEqual(v_rep["cross_account_passed"], ["acc_b"])

        # 4. 18-29.9% borderline at 6 ECs -> EXTEND_STAGE_A to 12 distinct ECs
        v_ext = J.stage_a_us_verdict(24.0, ecs_count=6, cluster="V1", profile_id="acc_a", tests=[])
        self.assertEqual(v_ext["band"], "borderline")
        self.assertEqual(v_ext["verdict"], "EXTEND_STAGE_A")
        self.assertEqual(v_ext["extend_to_ecs"], 12)

        # 5. 18-29.9% borderline at 12 ECs -> FAIL
        v_cap = J.stage_a_us_verdict(24.0, ecs_count=12, cluster="V1", profile_id="acc_a", tests=[])
        self.assertEqual(v_cap["band"], "borderline_exhausted")
        self.assertEqual(v_cap["verdict"], "FAIL")

        # 6. autoloop _plan_act checks
        base = {"id": "a1", "test_id": "camp_1", "account": "acc_a"}
        self.assertIsNone(AL._plan_act(base, "QUALIFICATION_V2", "account_qualification", {}))
        ext_act = AL._plan_act(base, "EXTEND_STAGE_A", "stage_a", {"target_ecs": 12})
        self.assertEqual(ext_act["kind"], "wait")
        self.assertEqual(ext_act["extend_to_ecs"], 12)
        rep_act = AL._plan_act(base, "REPLACE_ACCOUNT", "stage_a", {"rule": "R-REPLACE-PROPOSAL", "cross_account_passed": ["acc_b"]})
        self.assertEqual(rep_act["kind"], "decide")
        self.assertEqual(rep_act["value"], "REPLACE")
        self.assertEqual(AL.thresholds("stage_a")["ecs"], 6)
        self.assertEqual(AL.thresholds("stage_a")["rv_per_ec"], 1)
        self.assertEqual(AL.thresholds("stage_a")["max_ecs"], 12)

    def test_retired_qual_modules_are_safe_noops(self):
        import qual_flow as QF
        import qual_bank as QB
        import qual_bank_fill as QBF
        import qual_attach as QA
        import qual_autoschedule as QAS

        expected = {"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"}
        self.assertEqual(QF.run(), expected)
        self.assertEqual(QF.view(), expected)
        self.assertEqual(QB.sync(), expected)
        self.assertEqual(QB.process(), expected)
        self.assertEqual(QBF.run(), expected)
        self.assertEqual(QA.attach(), expected)
        self.assertFalse(QA.on())
        self.assertEqual(QAS.run(), expected)

    def test_zero_connector_pin_violations_sha256(self):
        cfg = json.loads(pathlib.Path("/opt/hole-mcp/private/active-config.json").read_text(encoding="utf-8"))
        mpins = set(cfg.get("personal_task_runtime", {}).get("marketing_pins", []))
        cpins = set(cfg.get("backend", {}).get("combined_native_pins", []))
        all_pins = sorted(mpins | cpins)

        before = json.loads(pathlib.Path("/root/ap1129/AUDIT_ENG/drop-qual-1207/pins_before.json").read_text(encoding="utf-8"))
        mismatches = []
        for rel in all_pins:
            p = ROOT / rel
            cur = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
            if cur != before.get(rel):
                mismatches.append(rel)
        self.assertEqual(mismatches, [], f"PIN VIOLATION! Modified pinned files: {mismatches}")

    def test_zero_spend_safety_locks_intact(self):
        self.assertTrue((ROOT / "state" / ".gemini_paused").exists())
        self.assertTrue((ROOT / "state" / ".gemini_fallback_off").exists())
        for fn in ("job_starter.json", "production_autorelease.json", "content_autopilot.json"):
            d = json.loads((ROOT / "state" / fn).read_text(encoding="utf-8"))
            self.assertFalse(d.get("on"), f"{fn} must stay on=false")


if __name__ == "__main__":
    unittest.main()
