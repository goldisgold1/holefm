from __future__ import annotations

import unittest
from unittest.mock import patch

from core import episode_cards as cards


def card(cid="EC-01", action="She answers the question"):
    return {
        "id": cid, "story": "A complete short episode", "strategy_cluster": "C5",
        "context": "Direct Everyday Address", "core_tension": "Chosen-Viewer Invitation",
        "material_origin": "adapted",
        "format": "talking_head", "brand_fit": "fits", "position_proof": "chosen viewer",
        "icp_desire": "feel directly noticed", "production_requirements": {"characters": 1},
        "dialogue_plan": {
            "script": "You keep ending up here. Are you ever going to say hi?",
            "cadence_notes": "Two short casual sentences; observation first, easy invitation second.",
            "market_source_reel_ids": ["R1"],
            "speaker_turns": [
                {"speaker": "Woman", "line": "You keep ending up here. Are you ever going to say hi?"},
            ],
            "natural_dialogue_check": {
                "read_aloud": True,
                "no_expository_premise_lines": True,
                "no_generic_ad_copy": True,
                "source_cadence_preserved": True,
            },
        },
        "source_scene_reviews": [{
            "source_reel_id": "R1",
            "availability_status": "available",
            "full_sequence_reviewed": True,
            "visible_characters": ["woman"],
            "implied_characters": ["viewer behind phone"],
            "character_actions": {"woman": "addresses the lens", "viewer": "receives the invitation"},
            "camera_relationship": "fixed phone represents the viewer",
            "speaker_attribution_status": "complete",
            "speaker_turns": [{"speaker": "Woman", "line": "Are you ever going to say hi?"}],
            "unresolved_turns_excluded": True,
        }],
        "source_ingredients": [
            {"source_type": "market_reel", "source_reel_id": "R1", "field": "hook",
             "evidence_ref_ids": ["frame:1"]},
            {"source_type": "market_reel", "source_reel_id": "R1", "field": "dialogue",
             "evidence_ref_ids": ["transcript:1"]},
            {"source_type": "owned_winning_ec", "source_ec_id": "EC-WIN", "field": "payoff"},
        ],
        "dna": {"hook": "She asks the viewer directly", "situation": "parked car",
                "trigger": "the viewer is singled out", "central_action": action,
                "viewer_question": "What will she ask?", "payoff": "She gives a clear invitation"},
    }


def winner():
    return {
        "id": "EC-WIN", "strategy_cluster": "C5", "story": "A proven different story",
        "owned_evidence": {"status": "production_confirmed", "test_id": "T-1",
                           "measurements": {"qualified": True}},
        "dna": {"situation": "cafe", "trigger": "a request", "central_action": "she helps",
                "payoff": "they exchange numbers"},
    }


def source_fidelity(preserve_count=5):
    dimensions = {}
    for index, name in enumerate(cards.SOURCE_FIDELITY_DIMENSIONS):
        refs = (["transcript:1"] if name in {"dialogue_rhythm", "payoff_structure"}
                else ["frame:1", "frame:6", "frame:12"] if name == "action_sequence"
                else ["frame:1", "frame:12"])
        dimensions[name] = {
            "status": "preserve" if index < preserve_count else "adapt",
            "source_observation": f"Observed source {name}",
            "adaptation": f"Planned adaptation {name}",
            "evidence_ref_ids": refs,
        }
    return {
        "primary_source_reel_id": "R1",
        "primary_source_url": "https://example.com/reel/R1",
        "adaptation_mode": "source_mechanic_remix",
        "analysis_coverage": {
            "frame_count": 16,
            "full_duration_reviewed": True,
            "transcript_status": "complete",
            "on_screen_text_reviewed": True,
        },
        "background_plan": {
            "mode": "generated_from_source",
            "source_frame_id": "frame:1",
            "source_frame_path": "source-frame.jpg",
            "target_asset_path": "clean-background.png",
            "status": "pending_generation_and_qa",
        },
        "dimensions": dimensions,
        "changed": ["identity"],
    }


def direct_copy_fidelity(*, adapt_setting=True):
    fidelity = source_fidelity(preserve_count=5)
    fidelity["adaptation_mode"] = "direct_copy"
    fidelity["changed"] = ["identity", "outfit", "background", "positioning_fit", "usr_signal_package"]
    if adapt_setting:
        fidelity["dimensions"]["setting"]["status"] = "adapt"
        fidelity["dimensions"]["setting"]["adaptation"] = (
            "Rebuild the location for the model and declared USR/Position package while preserving framing."
        )
    fidelity["outfit_plan"] = {
        "mode": "approved_reference",
        "asset_path": "replacement-outfit.png",
        "status": "approved",
        "source_distinct": True,
    }
    fidelity["background_plan"]["status"] = "qa_passed"
    fidelity["background_plan"]["source_distinct"] = True
    fidelity["direct_copy_contract"] = {
        "causal_story_preserved": True,
        "participant_roles_preserved": True,
        "major_beats_preserved": True,
        "motion_preserved": True,
        "timing_preserved": True,
        "framing_preserved": True,
        "payoff_preserved": True,
        "declared_adaptations": [
            "identity", "outfit", "background", "positioning_fit", "usr_signal_package",
        ],
    }
    return fidelity


class EpisodeCardTests(unittest.TestCase):
    def setUp(self):
        self.bank_patch = patch.object(cards, "ingredient_bank", return_value={
            "analyzed_source_count": 1,
            "ingredients": {
                "hook": [{"source_reel_id": "R1", "evidence_ref_ids": ["frame:1"],
                          "value": "direct question"}],
                "dialogue": [{"source_reel_id": "R1", "evidence_ref_ids": ["transcript:1"],
                              "value": "short observation followed by a casual invitation"}],
            },
        })
        self.bank_patch.start()

    def tearDown(self):
        self.bank_patch.stop()

    def test_complete_source_linked_hstaqp_card_is_valid(self):
        self.assertTrue(cards.validate_card(card(), [winner()])["valid"])

    def test_v2_card_requires_complete_source_fidelity_contract(self):
        c = card(); c["schema_version"] = "execution-concept.v2"
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertIn("source_fidelity.primary_source_reel_id", verdict["missing"])

        c["source_fidelity"] = source_fidelity(preserve_count=3)
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("at least four" in error for error in verdict["constraint_errors"]))

        c["source_fidelity"] = source_fidelity(preserve_count=4)
        self.assertTrue(cards.validate_card(c, [winner()])["valid"])

        c["source_fidelity"]["analysis_coverage"]["frame_count"] = 6
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("at least 12" in error for error in verdict["constraint_errors"]))

    def test_missing_payoff_is_rejected(self):
        c = card(); c["dna"]["payoff"] = ""
        self.assertIn("payoff", cards.validate_card(c, [winner()])["missing"])

    def test_duplicate_story_is_flagged(self):
        one = card("EC-01")
        two = card("EC-02")
        self.assertFalse(cards.validate_card(two, [winner(), one])["valid"])
        self.assertEqual("EC-01", cards.validate_card(two, [winner(), one])["duplicates"][0]["id"])

    def test_wrong_core_tension_is_rejected(self):
        c = card(); c["core_tension"] = "Generic admiration"
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("Core Tension" in error for error in verdict["constraint_errors"]))

    def test_impossible_production_is_rejected(self):
        c = card(); c["production_feasibility"] = "impossible"
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertIn("production is explicitly infeasible", verdict["constraint_errors"])

    def test_material_origin_is_required(self):
        c = card(); c.pop("material_origin")
        self.assertIn("material_origin", cards.validate_card(c, [winner()])["missing"])

    def test_dialogue_plan_and_transcript_lineage_are_required(self):
        missing_plan = card(); missing_plan.pop("dialogue_plan")
        verdict = cards.validate_card(missing_plan, [winner()])
        self.assertIn("dialogue_plan", verdict["missing"])

        no_dialogue_source = card()
        no_dialogue_source["source_ingredients"] = [
            row for row in no_dialogue_source["source_ingredients"] if row.get("field") != "dialogue"
        ]
        verdict = cards.validate_card(no_dialogue_source, [winner()])
        self.assertIn("market_dialogue_transcript_evidence", verdict["missing"])

        frame_only = card()
        frame_only["source_ingredients"][1]["evidence_ref_ids"] = ["frame:1"]
        verdict = cards.validate_card(frame_only, [winner()])
        self.assertTrue(any("transcript:*" in x for x in verdict["constraint_errors"]))

    def test_v2_requires_watched_scene_character_and_natural_dialogue_review(self):
        c = card(); c["schema_version"] = "execution-concept.v2"
        c["source_fidelity"] = source_fidelity(preserve_count=4)
        c.pop("source_scene_reviews")
        verdict = cards.validate_card(c, [winner()])
        self.assertIn("source_scene_reviews", verdict["missing"])

        c = card(); c["schema_version"] = "execution-concept.v2"
        c["source_fidelity"] = source_fidelity(preserve_count=4)
        c["source_scene_reviews"][0]["speaker_attribution_status"] = "partial"
        c["dialogue_plan"]["natural_dialogue_check"]["read_aloud"] = False
        verdict = cards.validate_card(c, [winner()])
        self.assertTrue(any("unresolved speaker attribution" in x for x in verdict["constraint_errors"]))
        self.assertTrue(any("read_aloud must be true" in x for x in verdict["constraint_errors"]))

    def test_market_and_owned_winner_evidence_are_both_required(self):
        no_owned = card()
        no_owned["source_ingredients"] = no_owned["source_ingredients"][:2]
        verdict = cards.validate_card(no_owned, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertIn("owned_winning_ec_evidence", verdict["missing"])

        no_market = card()
        no_market["source_ingredients"] = no_market["source_ingredients"][2:]
        verdict = cards.validate_card(no_market, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertIn("market_reel_evidence", verdict["missing"])

    def test_account_qualification_bootstrap_allows_market_only_drafts(self):
        bootstrap = card("EC-BOOTSTRAP")
        bootstrap["schema_version"] = "execution-concept.v2"
        bootstrap["source_fidelity"] = direct_copy_fidelity()
        bootstrap["source_ingredients"] = bootstrap["source_ingredients"][:2]
        bootstrap["evidence_mode"] = "qualification_bootstrap"
        bootstrap["qualification_bootstrap"] = {
            "stage": "account_qualification",
            "status": "unproven_draft",
            "promote_only_after_mature_results": True,
        }
        verdict = cards.validate_card(bootstrap, [])
        self.assertTrue(verdict["valid"])
        self.assertTrue(verdict["grounding"]["qualification_bootstrap"])
        self.assertNotIn("owned_winning_ec_evidence", verdict["missing"])

        bootstrap["qualification_bootstrap"]["stage"] = "stage_b"
        verdict = cards.validate_card(bootstrap, [])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("only for account_qualification" in error
                            for error in verdict["constraint_errors"]))

    def test_qualification_and_stage_a_require_direct_reference_copy(self):
        for stage in ("account_qualification", "stage_a"):
            c = card(f"EC-{stage}")
            c["schema_version"] = "execution-concept.v2"
            c["constraints"] = {"stage": stage}
            c["source_fidelity"] = source_fidelity(preserve_count=4)
            verdict = cards.validate_card(c, [winner()])
            self.assertFalse(verdict["valid"])
            self.assertTrue(any("direct_copy" in error for error in verdict["constraint_errors"]))

            c["source_fidelity"] = direct_copy_fidelity()
            verdict = cards.validate_card(c, [winner()])
            self.assertTrue(verdict["valid"], verdict)

    def test_direct_copy_requires_declared_resolved_outfit_and_background_changes(self):
        c = card("EC-DIRECT")
        c["schema_version"] = "execution-concept.v2"
        c["constraints"] = {"stage": "stage_a"}
        c["source_fidelity"] = direct_copy_fidelity(adapt_setting=True)
        verdict = cards.validate_card(c, [winner()])
        self.assertTrue(verdict["valid"], verdict)

        missing_outfit = card("EC-DIRECT-NO-OUTFIT")
        missing_outfit["schema_version"] = "execution-concept.v2"
        missing_outfit["constraints"] = {"stage": "stage_a"}
        missing_outfit["source_fidelity"] = direct_copy_fidelity()
        missing_outfit["source_fidelity"].pop("outfit_plan")
        missing_outfit["source_fidelity"]["changed"].remove("outfit")
        verdict = cards.validate_card(missing_outfit, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertIn("source_fidelity.outfit_plan", verdict["missing"])
        self.assertTrue(any("outfit as changed" in error for error in verdict["constraint_errors"]))

        preserved_background = card("EC-DIRECT-SAME-BACKGROUND")
        preserved_background["schema_version"] = "execution-concept.v2"
        preserved_background["constraints"] = {"stage": "account_qualification"}
        preserved_background["source_fidelity"] = direct_copy_fidelity(adapt_setting=False)
        preserved_background["source_fidelity"]["changed"].remove("background")
        preserved_background["source_fidelity"]["background_plan"]["source_distinct"] = False
        verdict = cards.validate_card(preserved_background, [])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("must change the source background" in error
                            for error in verdict["constraint_errors"]))
        self.assertTrue(any("background as changed" in error
                            for error in verdict["constraint_errors"]))

    def test_direct_copy_rejects_story_or_payoff_rewrite(self):
        c = card("EC-DIRECT-BAD")
        c["schema_version"] = "execution-concept.v2"
        c["constraints"] = {"stage": "stage_a"}
        c["source_fidelity"] = direct_copy_fidelity()
        c["source_fidelity"]["dimensions"]["payoff_structure"]["status"] = "adapt"
        c["source_fidelity"]["direct_copy_contract"]["payoff_preserved"] = False
        c["source_fidelity"]["changed"].append("payoff")
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("payoff" in error for error in verdict["constraint_errors"]))

    def test_fake_market_evidence_reference_is_rejected(self):
        c = card()
        c["source_ingredients"][0]["evidence_ref_ids"] = ["frame:invented"]
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("unknown frame/transcript" in x for x in verdict["constraint_errors"]))

    def test_ungrounded_original_ec_is_rejected(self):
        c = card(); c["material_origin"] = "original"
        verdict = cards.validate_card(c, [winner()])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("multi_source_dna_synthesis" in x for x in verdict["constraint_errors"]))

    def test_new_original_ec_can_combine_multiple_evidence_linked_dnas(self):
        c = card("EC-SYNTH")
        c["schema_version"] = "execution-concept.v2"
        c["material_origin"] = "original"
        c["source_ingredients"][0]["id"] = "ING-HOOK"
        c["source_ingredients"][1]["id"] = "ING-DIALOGUE"
        c["source_ingredients"][2]["id"] = "ING-PAYOFF"
        fidelity = source_fidelity(preserve_count=0)
        fidelity["adaptation_mode"] = "multi_source_dna_synthesis"
        fidelity.pop("primary_source_reel_id")
        fidelity.pop("primary_source_url")
        fidelity["background_plan"] = {
            "mode": "approved_original", "asset_path": "new-apartment.png", "status": "approved",
        }
        for row in fidelity["dimensions"].values():
            row["status"] = "synthesize"
        c["source_fidelity"] = fidelity
        c["dna_synthesis"] = {
            "hook": {"source_ingredient_ids": ["ING-HOOK"],
                     "transformation": "Turn the observed direct question into a new opening."},
            "situation": {"original_connector": True,
                          "transformation": "Place the new episode in an approved apartment."},
            "trigger": {"source_ingredient_ids": ["ING-DIALOGUE"],
                        "transformation": "Use the transcript's casual invitation rhythm as the trigger."},
            "central_action": {"original_connector": True,
                               "transformation": "Write a new action that connects trigger to payoff."},
            "viewer_question": {"original_connector": True,
                                "transformation": "Create a fresh open loop inside C5."},
            "payoff": {"source_ingredient_ids": ["ING-PAYOFF"],
                       "transformation": "Transform the owned winning invitation into a new resolution."},
        }
        verdict = cards.validate_card(c, [winner()])
        self.assertTrue(verdict["valid"], verdict)

    def test_dna_synthesis_rejects_one_source_or_weak_lineage(self):
        c = card("EC-SYNTH-BAD")
        c["schema_version"] = "execution-concept.v2"
        c["material_origin"] = "original"
        c["source_ingredients"] = c["source_ingredients"][:2]
        c["source_ingredients"][0]["id"] = "ING-HOOK"
        c["source_ingredients"][1]["id"] = "ING-DIALOGUE"
        fidelity = source_fidelity(preserve_count=0)
        fidelity["adaptation_mode"] = "multi_source_dna_synthesis"
        fidelity.pop("primary_source_reel_id")
        fidelity.pop("primary_source_url")
        c["source_fidelity"] = fidelity
        c["evidence_mode"] = "qualification_bootstrap"
        c["qualification_bootstrap"] = {
            "stage": "account_qualification", "status": "unproven_draft",
            "promote_only_after_mature_results": True,
        }
        c["dna_synthesis"] = {
            field: {
                "source_ingredient_ids": ["ING-HOOK"] if field == "hook" else [],
                "original_connector": field != "hook",
                "transformation": "Compose the new field.",
            }
            for field in cards.DNA_FIELDS
        }
        verdict = cards.validate_card(c, [])
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("at least three" in x for x in verdict["constraint_errors"]))
        self.assertTrue(any("at least two distinct" in x for x in verdict["constraint_errors"]))

    def test_generation_brief_blocks_when_owned_winner_evidence_is_missing(self):
        with patch.object(cards, "owned_ec_bank", return_value={
                "strategy_cluster_id": "C5", "count": 0, "execution_concepts": []}):
            brief = cards.generation_brief("C5", business_state={
                "active_icp": {"id": "ICP-01"}, "active_position": {"id": "POS-01"},
                "active_brand_core": {"id": "BC-01"}, "strategy_cluster": {"id": "C5"},
                "format": {"id": "talking_head"}, "stage": "stage_b", "test_id": None,
            })
        self.assertEqual("MISSING_EVIDENCE", brief["evidence_gate"]["status"])
        self.assertIn("qualified or winning owned EC evidence", brief["evidence_gate"]["missing"])

    def test_qualification_brief_bootstraps_market_only_and_locks_direct_copy(self):
        with patch.object(cards, "owned_ec_bank", return_value={
                "strategy_cluster_id": "C5", "count": 0, "execution_concepts": []}):
            brief = cards.generation_brief("C5", business_state={
                "active_icp": {"id": "ICP-01"}, "active_position": {"id": "POS-01"},
                "active_brand_core": {"id": "BC-01"}, "strategy_cluster": {"id": "C5"},
                "format": {"id": "talking_head"}, "stage": "account_qualification", "test_id": None,
            })
        self.assertEqual("READY", brief["evidence_gate"]["status"])
        self.assertEqual(["direct_copy"], brief["stage_source_policy"]["allowed_adaptation_modes"])

    def test_explicit_icp_or_position_mismatch_is_rejected(self):
        state = {
            "active_icp": {"id": "ICP-01"}, "active_position": {"id": "POS-01"},
            "active_brand_core": {"id": "BC-01"}, "strategy_cluster": {"id": "C5"},
            "format": {"id": "talking_head"},
        }
        c = card(); c["constraints"] = {
            "icp_id": "ICP-02", "position_id": "POS-02", "brand_core_id": "BC-01",
        }
        verdict = cards.validate_card(c, [winner()], business_state=state)
        self.assertFalse(verdict["valid"])
        self.assertIn("ICP must match active ICP-01", verdict["constraint_errors"])
        self.assertIn("Position must match active POS-01", verdict["constraint_errors"])


if __name__ == "__main__":
    unittest.main()
