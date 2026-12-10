from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import genqueue

state = genqueue.S


class GenerationQueueApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.old_queue = state._GEN_Q
        self.old_plans = state._GEN_PLANS
        state._GEN_Q = root / "gen_queue.json"
        state._GEN_PLANS = root / "gen_plans.json"

    def tearDown(self):
        state._GEN_Q = self.old_queue
        state._GEN_PLANS = self.old_plans
        self.tmp.cleanup()

    def _item(self):
        return state.add_gen_item({
            "ref_url": "https://www.instagram.com/example/reel/ABC123/",
            "handle": "example",
            "format": "talking_head",
            "lane": "auto",
            "instructions": "Keep the source performance.",
        })

    def _save_creative_version(self, item):
        """1115t: linked EC production now needs the EC's saved creative version (ec_packet + its digest) on the queue item,
        with every production field equal to what reel_workspace.queue_fields makes from it (as queue_variant does)."""
        from core import reel_workspace as RW
        content = {"format": item.get("format"), "dna": item.get("reel_dna") or {},
                   "workspace": {"source_url": item.get("ref_url")}, "variants": [{"id": item.get("reel_variant_id")}]}
        packet = {"ec_id": item["execution_concept_id"], "rv_id": item["reel_variant_id"], "test_id": item["test_id"],
                  "creative": content, "creative_revision": 1, "creative_digest": RW.creative_digest(content)}
        return state.update_gen_item(item["id"], {**RW.queue_fields(content, packet), "intent": "direct_copy"})

    @staticmethod
    def _storyboard_package(engine: str = "wan3") -> dict:
        package = {
            "schema_version": "storyboard-package.v1", "id": "SB-QUEUE-01",
            "kind": "source_copy", "source_reel_id": "ig:queue1",
            "execution_concept_id": "EC-01", "engine": engine,
            "route_status": "operator_selected",
            "identity_references": [
                {"id": "identity:1", "url": "https://example.com/front.png", "role": "identity"},
                {"id": "identity:2", "url": "https://example.com/side.png", "role": "identity"},
            ],
            "panels": [{
                "index": index, "source_frame_id": f"frame:{index}",
                "timestamp_seconds": float(index - 1), "frame_path": f"frames/{index}.jpg",
                "scene_id": "", "composition": f"Composition {index}",
                "action": f"Action {index}", "acting": f"Acting {index}",
                "camera": "handheld", "dialogue_or_audio": "",
                "source_evidence_ref_ids": [f"frame:{index}"],
            } for index in range(1, 9)],
            "analysis_body": '{"shots":[{"time":"0-8s","action":"follow the storyboard"}]}',
            "storyboard_image_prompt": "Create an eight-panel storyboard using both model references.",
            "continuity_locks": ["same identity"],
            "output": {"duration_seconds": 8, "aspect_ratio": "9:16",
                       "resolution": "720p", "generate_audio": True},
            "storyboard_image": {"url": "https://example.com/storyboard.png",
                                 "qa_status": "approved", "qa_record": {"score": 9}},
        }
        if engine == "wan3":
            package["wan_render_mode"] = "multi_shot"
            package["wan_prompt"] = (
                "Generate multi-shot video. Image 1 defines the face. Image 2 defines the body. "
                "Image 3 defines the approved storyboard, wardrobe, setting, and shot order. "
                "Shot 1 [0-4s]: she enters the room. "
                "Shot 2 [4-8s]: she asks the viewer a question."
            )
        return package

    def test_generation_requires_exact_approved_snapshot(self):
        item = self._item()
        blocked = genqueue.run(item["id"], log=lambda _: None)
        self.assertEqual("awaiting_approval", blocked["status"])

        plan = genqueue.create_plan([item["id"]])
        with self.assertRaises(ValueError):
            genqueue.approve_plan(plan["id"], "wrong-digest")

        approved = genqueue.approve_plan(plan["id"], plan["digest"])
        self.assertEqual("approved", approved["status"])
        dry = genqueue.run_approved(plan["id"], dry_run=True)
        self.assertEqual("dry_run", dry["status"])
        self.assertEqual(item["id"], dry["would_run"][0]["id"])

    def test_auto_route_is_a_reviewable_per_job_recommendation(self):
        item = self._item()
        plan = genqueue.create_plan([item["id"]])
        planned = plan["jobs"][0]
        self.assertTrue(planned["dispatch_supported"])
        self.assertEqual("ready_to_plan", planned["production_route"]["status"])
        self.assertEqual([], planned["production_route"]["route_audit"])
        self.assertTrue(planned["production_route"]["decision_trace"]["per_job_plan_approval_required"])

    def test_video_input_choice_is_editable_and_frozen_in_plan(self):
        item = state.add_gen_item({
            "ref_url": "https://www.instagram.com/example/reel/WANVIDEO1/",
            "format": "solo_action", "method": "auto", "lane": "wan3",
            "engine_preference": "wan3", "engine_policy": "locked",
        })
        edited = genqueue.edit_item(item["id"], {"video_input_mode": "with_video"})
        self.assertEqual("with_video", edited["video_input_mode"])

        planned = genqueue.create_plan([item["id"]])["jobs"][0]
        self.assertEqual("with_video", planned["video_input_mode"])
        self.assertEqual("wan_reference_video", planned["resolved_method"])
        self.assertEqual("with_video", planned["production_route"]["video_input"]["selection"])
        self.assertEqual("input_plus_output", planned["settings"]["billing_basis"])

    def test_storyboard_route_exposes_missing_package(self):
        item = state.add_gen_item({
            "ref_url": "https://www.instagram.com/example/reel/STORY1/",
            "format": "two_person_skit", "method": "storyboard",
            "lane": "seedance", "engine_preference": "seedance", "engine_policy": "locked",
            "character_profile": "default", "strategy_cluster": {"id": "C1", "label": "Test"},
            "reel_dna": {key: "x" for key in
                         ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")},
        })
        plan = genqueue.create_plan([item["id"]])
        planned = plan["jobs"][0]
        self.assertEqual("missing", planned["storyboard_plan"]["status"])
        self.assertFalse(planned["dispatch_supported"])

    def test_edit_invalidates_approval(self):
        item = self._item()
        plan = genqueue.create_plan([item["id"]])
        genqueue.edit_item(item["id"], {
            "instructions": "Change the outfit.",
            "generation_prompt": "Use the accepted face swap and change only the outfit.",
            "negative_prompt": "identity drift, text, watermark",
            "settings_overrides": {"resolution": "1080p"},
        })
        with self.assertRaisesRegex(ValueError, "queue inputs changed"):
            genqueue.approve_plan(plan["id"], plan["digest"])
        edited = state.get_gen_queue()[0]
        self.assertEqual("queued", edited["status"])
        self.assertIsNone(edited["approved_plan_id"])

        new_plan = genqueue.create_plan([item["id"]])
        job = new_plan["jobs"][0]
        self.assertEqual("Use the accepted face swap and change only the outfit.", job["generation_prompt"])
        self.assertEqual("identity drift, text, watermark", job["negative_prompt"])
        self.assertEqual("1080p", job["settings"]["resolution"])

    def test_uploaded_assets_can_be_planned(self):
        item = genqueue.add_manual(
            source_video="https://example.test/api/kie/assets/source.mp4",
            reference_assets=[{"url": "https://example.test/api/kie/assets/frame.png",
                               "mime": "image/png", "filename": "frame.png"}],
            lane="wan3",
            instructions="Use the uploaded frame as the first frame.",
        )
        plan = genqueue.create_plan([item["id"]])
        self.assertEqual("wan3", plan["jobs"][0]["resolved_lane"])
        self.assertEqual(1, len(plan["jobs"][0]["reference_assets"]))
        self.assertIn(item["id"], plan["dispatch_blocked_jobs"])

    def test_approved_wan_storyboard_plan_submits_to_kie(self):
        dna = {key: "complete" for key in
               ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")}
        item = state.add_gen_item({
            "ref_url": "https://www.instagram.com/example/reel/STORY2/",
            "format": "skit", "method": "storyboard", "lane": "wan3",
            "engine_preference": "wan3", "engine_policy": "locked",
            "character_profile": "default", "execution_concept_id": "EC-01",
            "reel_dna": dna, "storyboard_package": self._storyboard_package(),
        })
        plan = genqueue.create_plan([item["id"]])
        self.assertTrue(plan["jobs"][0]["dispatch_supported"], plan["jobs"][0])
        genqueue.approve_plan(plan["id"], plan["digest"])
        with patch("clients.kie_client._key", return_value="test-key"), patch(
                "clients.kie_client.KieClient.create_task", return_value={
                    "task_id": "task_wan_queue", "status": "submitted",
                    "model": "wan/3-0-video", "nsfw_checker": False,
                }) as create:
            result = genqueue.run(item["id"], plan_id=plan["id"], log=lambda _: None)
        self.assertEqual("submitted", result["status"])
        self.assertEqual("task_wan_queue", result["task_id"])
        self.assertEqual("wan/3-0-video", create.call_args.kwargs["model"])
        saved = state.get_gen_queue()[0]
        self.assertEqual("task_wan_queue", saved["provider_task_id"])

    def test_strategy_cluster_does_not_prefill_reel_dna(self):
        item = self._item()
        genqueue.edit_item(item["id"], {
            "intent": "original_creative",
            "method": "storyboard",
            "engine_preference": "seedance",
            "engine_policy": "preferred",
            "strategy_cluster": {"id": "C3", "label": "Ordinary Phrase × Double Meaning"},
            "dna_mode": "codex",
            "reel_dna": {},
        })
        plan = genqueue.create_plan([item["id"]])
        job = plan["jobs"][0]
        self.assertEqual("C3", job["strategy_cluster"]["id"])
        self.assertEqual("codex", job["dna_mode"])
        self.assertTrue(all(not value for value in job["reel_dna"].values()))
        self.assertEqual("seedance", job["resolved_lane"])
        self.assertEqual("seedance_storyboard", job["resolved_method"])
        self.assertEqual("seedance_storyboard_json", job["production_route"]["prompt_family"])
        self.assertIn("preferred", job["route_reason"])

    def test_test_binding_is_part_of_immutable_plan(self):
        item = self._item()
        genqueue.edit_item(item["id"], {"test_id": "camp_0099", "ofm_stage": "stage_a",
                                         "execution_concept_id": "EC-01", "reel_variant_id": "RV-01"})
        self._save_creative_version(state.get_gen_queue()[0])
        plan = genqueue.create_plan([item["id"]])
        self.assertEqual("camp_0099", plan["jobs"][0]["iterative_context"]["test_id"])
        self.assertEqual("INVALID", plan["jobs"][0]["iterative_context"]["gate"]["gate_status"])
        genqueue.edit_item(item["id"], {"format_id": "F2"})   # 1115t: an RV change now fails earlier (saved-version check)
        with self.assertRaisesRegex(ValueError, "queue inputs changed"):
            genqueue.approve_plan(plan["id"], plan["digest"])

    def test_complete_measurement_lineage_is_frozen_in_plan(self):
        item = self._item()
        genqueue.edit_item(item["id"], {
            "profile_id": "ig-main", "test_id": "camp-1", "position_id": "POS-01",
            "brand_core_id": "BC-01", "strategy_cluster": {"id": "C5"},
            "format_id": "F1", "execution_concept_id": "EC-01", "reel_variant_id": "RV-01",
        })
        self._save_creative_version(state.get_gen_queue()[0])
        manifest = genqueue.create_plan([item["id"]])["jobs"][0]["lineage_manifest"]
        self.assertEqual("ready_to_bind", manifest["status"])
        self.assertEqual([], manifest["missing"])
        self.assertEqual("EC-01", manifest["execution_concept_id"])

    def test_manual_reel_dna_is_preserved_without_cluster_prefill(self):
        item = self._item()
        genqueue.edit_item(item["id"], {
            "strategy_cluster": {"id": "C7", "label": "Chosen Viewer Invitation",
                                 "dna": {"hook": "Cluster-level hook must not copy"}},
            "dna_mode": "manual",
            "reel_dna": {
                "hook": "She turns toward the camera and asks a direct question.",
                "situation": "She is seated in the front of a parked car.",
                "trigger": "",
                "central_action": "",
                "viewer_question": "Will the viewer accept her invitation?",
                "payoff": "",
            },
        })
        plan = genqueue.create_plan([item["id"]])
        job = plan["jobs"][0]
        self.assertEqual("manual", job["dna_mode"])
        self.assertEqual("She turns toward the camera and asks a direct question.",
                         job["reel_dna"]["hook"])
        self.assertEqual("Will the viewer accept her invitation?",
                         job["reel_dna"]["viewer_question"])
        self.assertEqual("", job["reel_dna"]["trigger"])
        self.assertNotEqual(job["strategy_cluster"]["dna"]["hook"],
                            job["reel_dna"]["hook"])

    def test_run_revalidates_ofm_action_after_plan_approval(self):
        item = self._item()
        state.update_gen_item(item["id"], {"test_id": "T-1", "ofm_stage": "production"})
        production = {"stage": "production", "gate_status": "PASS",
                      "next_action": "PRODUCE_FRESH_ECS", "reason": "active"}
        with patch.object(genqueue, "_iterative_gate", return_value=production):
            plan = genqueue.create_plan([item["id"]])
            genqueue.approve_plan(plan["id"], plan["digest"])
        waiting = {"stage": "stage_a", "gate_status": "WAIT",
                   "next_action": "FINISH_DECLARED_SAMPLE", "missing": ["equal-age read"],
                   "reason": "wait for the read"}
        with patch.object(genqueue, "_iterative_gate", return_value=waiting):
            result = genqueue.run(item["id"], plan_id=plan["id"], log=lambda _: None)
        self.assertEqual("stale_ofm_state", result["status"])
        self.assertEqual("PRODUCE_FRESH_ECS", result["frozen_action"])
        self.assertEqual("FINISH_DECLARED_SAMPLE", result["current_action"])


if __name__ == "__main__":
    unittest.main()
