from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import reel_intelligence as RI
from core import storyboard_pipeline as SB


def intelligence() -> dict:
    frames = [
        {"id": f"frame:{index}", "timestamp_seconds": float(index - 1),
         "path": f"frames/{index}.jpg", "description": f"Composition {index}"}
        for index in range(1, 9)
    ]
    observed = lambda value, ref: {
        "value": value, "status": "observed", "confidence": "high",
        "evidence_ref_ids": [ref], "note": "",
    }
    inferred = lambda value, ref: {
        "value": value, "status": "inferred", "confidence": "medium",
        "evidence_ref_ids": [ref], "note": "",
    }
    return RI.normalize({
        "content_id": "ig:story1",
        "source": {"content_id": "ig:story1", "url": "https://instagram.com/reel/story1/",
                   "duration_seconds": 8},
        "frames": frames,
        "transcript": {"status": "no_speech", "segments": []},
        "analysis": {
            "what_happens": observed("Eight visible beats", "frame:1"),
            "dna": {
                "hook": observed("Hook", "frame:1"),
                "situation": observed("Situation", "frame:2"),
                "trigger": observed("Trigger", "frame:3"),
                "central_action": observed("Action", "frame:4"),
                "viewer_question": observed("Question", "frame:5"),
                "payoff": observed("Payoff", "frame:8"),
            },
            "format": observed("skit", "frame:1"),
            "mechanism": inferred("mechanism", "frame:3"),
            "context": inferred("context", "frame:2"),
            "core_tension": inferred("tension", "frame:4"),
            "open_loop_structure": inferred("hook to payoff", "frame:1"),
            "cluster_fit": inferred("high", "frame:3"),
            "brand_fit": inferred("medium", "frame:4"),
            "adaptation_value": inferred("high", "frame:5"),
            "visual_execution_patterns": [observed("eight ordered beats", "frame:1")],
        },
        "analyzer": {"provider": "reviewed", "model": "codex"},
    })


def execution_card() -> dict:
    return {
        "id": "EC-01",
        "dna": {field: field.replace("_", " ") for field in RI.DNA_FIELDS},
    }


def overrides() -> list[dict]:
    return [
        {"index": index, "action": f"Action {index}", "acting": f"Acting {index}",
         "camera": "handheld", "composition": f"Composition {index}"}
        for index in range(1, 9)
    ]


class StoryboardPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(SB, "PACKAGES_PATH", Path(self.tmp.name) / "storyboards.json")
        self.patch.start()
        self.ri = patch.object(RI, "get", return_value=intelligence())
        self.ri.start()
        # 1115t: the live wavespeed.models config no longer lists gpt_image_edit, so C.model() raises. These tests check the
        # storyboard package logic, not the config, so the image model name is stubbed (the config gap is reported separately).
        from core import config_loader as _C
        _real = _C.model
        self.cm = patch.object(_C, "model", side_effect=lambda n: "gpt-image-2-5-sunburst-image-to-image" if n == "gpt_image_edit" else _real(n))
        self.cm.start()

    def tearDown(self):
        self.cm.stop()
        self.ri.stop()
        self.patch.stop()
        self.tmp.cleanup()

    def test_build_requires_exact_two_identity_images(self):
        with self.assertRaisesRegex(ValueError, "exactly two"):
            SB.build_source_package("ig:story1", execution_card(), ["one.png"],
                                    panel_overrides=overrides())

    def test_unassigned_engine_requires_per_job_selection(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["one.png", "two.png"],
            panel_overrides=overrides(),
        )
        verdict = SB.validate_package(package)
        self.assertTrue(verdict["valid"], verdict["errors"])
        self.assertEqual("review_required", verdict["status"])
        self.assertEqual("engine_selection_required", package["route_status"])
        self.assertEqual(8, len(package["panels"]))

    def test_seedance_handoff_uses_images_only_in_fixed_order(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-side.png"],
            panel_overrides=overrides(), engine="seedance",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard.png", "qa_status": "approved",
            "qa_record": {"minimum_score": 8},
        }
        handoff = SB.compile_handoff(package)
        self.assertTrue(handoff["ready_to_submit"])
        self.assertEqual([
            "https://example.com/storyboard.png", "identity-front.png", "identity-side.png",
        ], handoff["input"]["reference_image_urls"])
        self.assertEqual([], handoff["input"]["reference_video_urls"])
        self.assertFalse(handoff["input"]["nsfw_checker"])

    def test_wan_handoff_uses_verified_kie_reference_fields(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-side.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard.png", "qa_status": "approved", "qa_record": {},
        }
        prompt = (
            "Generate multi-shot video. Image 1 defines the face. Image 2 defines the body. "
            "Image 3 defines the approved storyboard, wardrobe, setting, and shot order. "
            "Shot 1 [0-4s]: she enters the room. Shot 2 [4-8s]: she asks the viewer a question."
        )
        handoff = SB.compile_handoff(package, wan_prompt=prompt, wan_render_mode="multi_shot")
        self.assertTrue(handoff["ready_to_submit"])
        self.assertEqual("wan/3-0-video", handoff["model"])
        self.assertEqual("720P", handoff["input"]["resolution"])
        self.assertEqual([
            "identity-front.png", "identity-side.png", "https://example.com/storyboard.png",
        ], handoff["input"]["reference_image_urls"])
        self.assertEqual(["identity_face", "identity_body", "storyboard"], [
            row["role"] for row in handoff["reference_roles"]
        ])
        self.assertFalse(handoff["input"]["nsfw_checker"])

    def test_wan_single_take_uses_driving_video_and_keeps_storyboard_off_provider_input(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-body.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard.png", "qa_status": "approved", "qa_record": {},
        }
        prompt = (
            "Generate single shot.\n\n"
            "Image 1 defines the face. Image 2 defines the body. Image 3 defines the wardrobe. "
            "Video 1 defines the one continuous real-time performance and fixed camera. "
            "Preserve natural in-between motion. No cuts, transitions, or pose resets."
        )
        handoff = SB.compile_handoff(
            package,
            driving_video_url="https://example.com/source.mp4",
            wardrobe_url="https://example.com/outfit.png",
            wan_prompt=prompt,
        )
        self.assertEqual("reference_video_single_take", handoff["method"])
        self.assertEqual([
            "identity-front.png", "identity-body.png", "https://example.com/outfit.png",
        ], handoff["input"]["reference_image_urls"])
        self.assertEqual(["https://example.com/source.mp4"], handoff["input"]["reference_video_urls"])
        self.assertNotIn("https://example.com/storyboard.png", handoff["input"]["reference_image_urls"])
        self.assertTrue(handoff["source_video_uploaded"])
        self.assertFalse(handoff["storyboard_input_submitted"])

    def test_wan_image_only_single_take_uses_one_opening_frame_not_storyboard_grid(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-body.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard-grid.png", "qa_status": "approved", "qa_record": {},
        }
        handoff = SB.compile_handoff(
            package,
            opening_frame_url="https://example.com/opening-frame.png",
            wan_prompt=(
                "Generate single shot. Image 1 defines the face. Image 2 defines the body. "
                "Image 3 defines the opening composition and wardrobe. One continuous real-time "
                "performance from a fixed camera. No cuts, transitions, or pose resets."
            ),
        )
        self.assertEqual("reference_images_single_take", handoff["method"])
        self.assertEqual([
            "identity-front.png", "identity-body.png", "https://example.com/opening-frame.png",
        ], handoff["input"]["reference_image_urls"])
        self.assertEqual([], handoff["input"]["reference_video_urls"])
        self.assertNotIn("https://example.com/storyboard-grid.png", handoff["input"]["reference_image_urls"])
        self.assertFalse(handoff["source_video_uploaded"])
        self.assertFalse(handoff["storyboard_input_submitted"])

    def test_wan_single_take_rejects_prompt_without_official_single_shot_instruction(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-body.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard.png", "qa_status": "approved", "qa_record": {},
        }
        with self.assertRaisesRegex(ValueError, "Generate single shot"):
            SB.compile_handoff(
                package,
                driving_video_url="https://example.com/source.mp4",
                wan_prompt="Follow the storyboard panels in order.",
            )

    def test_wan_single_take_rejects_storyboard_grid_as_opening_frame(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-body.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard-grid.png", "qa_status": "approved", "qa_record": {},
        }
        prompt = (
            "Generate single shot. Image 1 defines the face. Image 2 defines the body. "
            "Image 3 defines the opening frame. One continuous real-time performance with a fixed camera. "
            "No cuts or transitions."
        )
        with self.assertRaisesRegex(ValueError, "cannot be the eight-panel storyboard"):
            SB.compile_handoff(package, opening_frame_url="https://example.com/storyboard-grid.png",
                               wan_prompt=prompt)

    def test_wan_storyboard_requires_explicit_multi_shot_contract(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["identity-front.png", "identity-body.png"],
            panel_overrides=overrides(), engine="wan3",
        )
        package["storyboard_image"] = {
            "url": "https://example.com/storyboard-grid.png", "qa_status": "approved", "qa_record": {},
        }
        with self.assertRaisesRegex(ValueError, "wan_render_mode=multi_shot"):
            SB.compile_handoff(package)

    def test_wan_single_take_rejects_panel_and_timestamp_language(self):
        verdict = SB.validate_wan_single_take_prompt(
            "Generate single shot. Image 1 defines the face. Image 2 defines the body. "
            "Image 3 defines the opening frame. One continuous take with a fixed camera. "
            "Panel 1 0-2s: she walks forward. No cuts."
        )
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("panel" in error for error in verdict["errors"]))
        self.assertTrue(any("timestamp" in error for error in verdict["errors"]))

    def test_saved_package_has_content_digest(self):
        package = SB.build_source_package(
            "ig:story1", execution_card(), ["one.png", "two.png"],
            panel_overrides=overrides(), engine="seedance",
        )
        saved = SB.save_package(package)
        self.assertEqual(package["id"], saved["package"]["id"])
        self.assertEqual(64, len(saved["package"]["digest"]))

    def test_original_creative_builds_image_prompt_and_video_json(self):
        card = execution_card()
        card.update({
            "strategy_cluster": {"id": "C5", "label": "Direct invitation"},
            "premise": "She turns an ordinary kitchen moment into a direct invitation.",
            "payoff": "She asks the viewer to choose the next move.",
        })
        panels = [{
            "time": f"{index-1}-{index}s", "composition": f"Composition {index}",
            "action": f"Action {index}", "acting": f"Acting {index}",
            "camera": "casual handheld", "dialogue_or_audio": f"Beat {index}",
        } for index in range(1, 9)]
        package = SB.build_creative_package(
            card,
            ["https://example.com/front.png", "https://example.com/side.png"],
            panels, engine="seedance", duration_seconds=8,
        )
        self.assertEqual("original_creative", package["kind"])
        self.assertIn("Create a storyboard", package["storyboard_image_prompt"])
        self.assertEqual("16:9", package["storyboard_image_settings"]["aspect_ratio"])
        self.assertEqual("vertical_9:16_reel_frames",
                         package["storyboard_image_settings"]["panel_composition"])
        self.assertIn('"strategy_cluster"', package["analysis_body"])
        self.assertIn('"shots"', package["analysis_body"])
        self.assertTrue(SB.validate_package(package)["valid"])

    def test_source_adaptation_environment_blocks_handoff_until_approved(self):
        card = execution_card()
        panels = [{
            "time": f"{index-1}-{index}s", "composition": f"Composition {index}",
            "action": f"Action {index}", "acting": f"Acting {index}",
            "camera": "locked phone", "dialogue_or_audio": f"Beat {index}",
        } for index in range(1, 9)]
        package = SB.build_creative_package(
            card, ["https://example.com/front.png", "https://example.com/body.png"],
            panels, engine="wan3", duration_seconds=8,
        )
        package["kind"] = "source_adaptation"
        package["environment_reference"] = {
            "mode": "generated_from_source", "target_asset_path": "clean-room.png",
            "status": "pending_generation_and_qa",
        }
        verdict = SB.validate_package(package)
        self.assertTrue(verdict["valid"])
        self.assertTrue(any("environment" in warning for warning in verdict["warnings"]))
        package["storyboard_image"] = {"url": "storyboard.png", "qa_status": "approved"}
        verdict = SB.validate_package(package, for_handoff=True)
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("environment" in error for error in verdict["errors"]))
        package["environment_reference"]["status"] = "approved"
        self.assertTrue(SB.validate_package(package, for_handoff=True)["valid"])


if __name__ == "__main__":
    unittest.main()
