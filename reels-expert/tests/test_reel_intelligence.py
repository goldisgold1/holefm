from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import cluster_intelligence as CI
from core import episode_cards as EC
from core import reel_intelligence as RI


def observed(value: str, *refs: str) -> dict:
    return {
        "value": value, "status": "observed", "confidence": "high",
        "evidence_ref_ids": list(refs),
    }


def inferred(value: str, *refs: str) -> dict:
    return {
        "value": value, "status": "inferred", "confidence": "medium",
        "evidence_ref_ids": list(refs),
    }


def complete_record() -> dict:
    return {
        "content_id": "ig:source1",
        "source": {
            "content_id": "ig:source1",
            "url": "https://www.instagram.com/reel/source1/",
        },
        "frames": [
            {"id": "frame:opening", "timestamp_seconds": 0.0,
             "path": "frames/opening.jpg", "description": "She looks into camera."},
            {"id": "frame:payoff", "timestamp_seconds": 6.2,
             "path": "frames/payoff.jpg", "description": "She gives a direct invitation."},
        ],
        "transcript": {
            "status": "complete", "language": "en",
            "segments": [
                {"id": "transcript:1", "start_seconds": 0.0, "end_seconds": 3.1,
                 "text": "Can I ask you something?"},
                {"id": "transcript:2", "start_seconds": 3.1, "end_seconds": 6.5,
                 "text": "Come sit next to me."},
            ],
        },
        "analysis": {
            "what_happens": observed("She asks a question and invites the viewer closer.",
                                      "frame:opening", "frame:payoff", "transcript:1", "transcript:2"),
            "dna": {
                "hook": observed("She asks the viewer a direct question.", "transcript:1"),
                "situation": observed("She is seated and addresses the camera.", "frame:opening"),
                "trigger": observed("She pauses for an implied answer.", "frame:opening"),
                "central_action": observed("She asks the viewer to come closer.", "transcript:2"),
                "viewer_question": observed("What does she want from the viewer?", "transcript:1"),
                "payoff": observed("She gives a clear invitation.", "frame:payoff", "transcript:2"),
            },
            "format": observed("single-person talking head", "frame:opening"),
            "mechanism": inferred("direct chosen-viewer invitation", "transcript:1", "transcript:2"),
            "context": inferred("everyday direct address", "frame:opening"),
            "core_tension": inferred("will she choose the viewer?", "transcript:1"),
            "open_loop_structure": inferred("question then delayed invitation", "transcript:1", "transcript:2"),
            "cluster_fit": inferred("High: direct address creates a concrete chosen-viewer opening.",
                                    "transcript:1", "transcript:2"),
            "brand_fit": inferred("Medium: story mechanics fit, while the car setting may need adaptation.",
                                  "frame:opening", "transcript:2"),
            "adaptation_value": inferred("High: the question-to-invitation structure transfers cleanly.",
                                         "transcript:1", "transcript:2"),
            "props": [observed("car seat", "frame:opening")],
            "environments": [observed("parked car", "frame:opening")],
            "dialogue": observed("Question followed by invitation", "transcript:1", "transcript:2"),
            "visual_execution_patterns": [observed("Close direct-to-camera framing holds through payoff",
                                                    "frame:opening", "frame:payoff")],
        },
        "uncertainties": ["The off-camera viewer is implied, not visible."],
        "analyzer": {"provider": "operator-reviewed", "model": "codex-multimodal"},
        "proposed_adaptation": {"idea": "Use the same mechanism in a kitchen."},
    }


class ReelIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        report = root / "clusters" / "report.json"
        state_dir = root / "state" / "cluster_intelligence"
        report.parent.mkdir(parents=True)
        report.write_text(json.dumps({
            "clusters": [{"id": "C1", "label": "Direct address × chosen viewer"}],
            "reels": [{
                "content_id": "ig:source1",
                "url": "https://www.instagram.com/reel/source1/",
                "normalized_cluster_id": "C1",
            }],
        }), encoding="utf-8")
        self.patches = [
            patch.object(CI, "REPORT_PATH", report),
            patch.object(CI, "STATE_DIR", state_dir),
            patch.object(CI, "OVERRIDES_PATH", state_dir / "overrides.json"),
            patch.object(CI, "EVENTS_PATH", state_dir / "events.jsonl"),
            patch.object(CI, "MEDIA_ROOT", root / "competitors"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def test_complete_source_record_is_valid_and_source_linked(self):
        verdict = RI.validate(complete_record())
        self.assertTrue(verdict["valid"], verdict["errors"])
        self.assertTrue(verdict["complete"])
        self.assertEqual({"idea": "Use the same mechanism in a kitchen."},
                         verdict["record"]["proposed_adaptation"])

    def test_inspection_becomes_unknown_semantic_draft(self):
        draft = RI.draft_from_inspection({
            "content_id": "ig:source1",
            "inspection_id": "inspect:one",
            "local_media_ref": "competitors/one/videos/source1.mp4",
            "duration_seconds": 6.5,
            "storyboard_frames": [
                {"timestamp": 0.2, "image_ref": "state/research/frame1.jpg"},
            ],
            "transcription_status": "completed",
            "transcript": [
                {"start": 0.0, "end": 2.0, "text": "Can I ask you something?"},
            ],
            "provenance": [{"url": "https://www.instagram.com/reel/source1/"}],
        })
        self.assertEqual("frame:1", draft["frames"][0]["id"])
        self.assertEqual("transcript:1", draft["transcript"]["segments"][0]["id"])
        self.assertEqual("unknown", draft["analysis"]["dna"]["hook"]["status"])
        self.assertFalse(RI.validate(draft)["valid"])

    def test_local_video_ingest_extracts_evidence_without_inventing_semantics(self):
        video = Path(self.tmp.name) / "source.mp4"
        video.write_bytes(b"test-video")
        frames = [{"timestamp": 0.25, "image_ref": "state/research/frame1.jpg"},
                  {"timestamp": 4.5, "image_ref": "state/research/frame2.jpg"}]
        transcript = [{"start": 0.0, "end": 1.5, "text": "Can I ask you something?"}]
        with patch.object(RI.RESEARCH_INSPECTION, "_sha256", return_value="a" * 64), \
             patch.object(RI.RESEARCH_INSPECTION, "_duration_seconds", return_value=6.5), \
             patch.object(RI.RESEARCH_INSPECTION, "_audio_present", return_value=True), \
             patch.object(RI.RESEARCH_INSPECTION, "_extract_frames", return_value=frames), \
             patch.object(RI.RESEARCH_INSPECTION, "_transcript", return_value=(transcript, [])):
            result = RI.inspect_local_video(
                video, content_id="ig:source-local", source_url="https://instagram.test/reel/source-local")
        self.assertEqual("ready_for_multimodal_review", result["status"])
        self.assertEqual(2, len(result["draft"]["frames"]))
        self.assertEqual("complete", result["draft"]["transcript"]["status"])
        self.assertEqual("unknown", result["draft"]["analysis"]["dna"]["hook"]["status"])
        self.assertEqual("COMPLETE_EVIDENCE_LINKED_MULTIMODAL_REVIEW", result["next_action"])

    def test_missing_evidence_reference_is_rejected(self):
        payload = complete_record()
        payload["analysis"]["dna"]["payoff"]["evidence_ref_ids"] = ["frame:invented"]
        verdict = RI.validate(payload)
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("missing evidence" in error for error in verdict["errors"]))

    def test_pending_audio_can_be_saved_only_as_draft(self):
        payload = complete_record()
        payload["transcript"] = {"status": "pending", "segments": []}
        for block in payload["analysis"]["dna"].values():
            block["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["what_happens"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["mechanism"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["context"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["core_tension"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["open_loop_structure"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["cluster_fit"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["brand_fit"]["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["adaptation_value"]["evidence_ref_ids"] = ["frame:opening"]
        for block in payload["analysis"]["visual_execution_patterns"]:
            block["evidence_ref_ids"] = ["frame:opening"]
        payload["analysis"]["dialogue"] = {"status": "unknown", "value": ""}
        self.assertFalse(RI.validate(payload)["valid"])
        self.assertTrue(RI.validate(payload, require_complete=False)["valid"])

    def test_saved_record_feeds_evidence_preserving_ingredient_bank(self):
        result = RI.save(complete_record())
        self.assertTrue(result["complete"])
        bank = EC.ingredient_bank("C1")
        self.assertEqual(1, bank["analyzed_source_count"])
        hook = bank["ingredients"]["hook"][0]
        self.assertEqual("ig:source1", hook["source_reel_id"])
        self.assertEqual(["transcript:1"], hook["evidence_ref_ids"])
        self.assertEqual([], bank["pending_source_reel_ids"])
        self.assertEqual("High: the question-to-invitation structure transfers cleanly.",
                         bank["ingredients"]["adaptation_value"][0]["value"])

    def test_unanalyzed_source_is_retained_as_pending_not_invented(self):
        bank = EC.ingredient_bank("C1")
        self.assertEqual(0, bank["analyzed_source_count"])
        self.assertEqual(["ig:source1"], bank["pending_source_reel_ids"])
        self.assertEqual([], bank["ingredients"]["hook"])


if __name__ == "__main__":
    unittest.main()
