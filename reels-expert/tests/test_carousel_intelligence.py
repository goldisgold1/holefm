from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import carousel_intelligence as CI


class CarouselIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = CI.REGISTRY_PATH
        CI.REGISTRY_PATH = Path(self.tmp.name) / "carousel_intelligence.json"
        # F19 (release4-1202): these tests are about the CC namespace. The birth gate (verticals mode) and the duplicate check
        # against the live carousel registry are tested in tests/test_f19_carousel_brand_1202.py, so here they are opened on
        # purpose and the live state is not read.
        self._gate = {k: getattr(CI, k) for k in ("_birth_closed", "_registry_dup") if hasattr(CI, k)}
        if self._gate:
            CI._birth_closed = lambda: False
            CI._registry_dup = lambda payload: {"dup_of": None}

    def tearDown(self):
        CI.REGISTRY_PATH = self.old_path
        for k, v in self._gate.items():
            setattr(CI, k, v)
        self.tmp.cleanup()

    def record(self):
        observed = lambda value, refs: {
            "value": value, "status": "observed", "confidence": "high",
            "evidence_ref_ids": refs,
        }
        inferred = lambda value, refs: {
            "value": value, "status": "inferred", "confidence": "medium",
            "evidence_ref_ids": refs,
        }
        return {
            "content_id": "CAR-01", "source": {"url": "https://instagram.test/p/CAR01/"},
            "slides": [
                {"id": "slide:1", "index": 1, "path": "one.png", "visible_text": "Stop"},
                {"id": "slide:2", "index": 2, "path": "two.png", "visible_text": "Reveal"},
            ],
            "analysis": {
                "hook": observed("A direct curiosity opener", ["slide:1"]),
                "sequence": [observed("Question then reveal", ["slide:1", "slide:2"])],
                "payoff": observed("The reveal answers the opener", ["slide:2"]),
                "format": observed("educational carousel", ["slide:1", "slide:2"]),
                "context": inferred("Direct viewer explanation", ["slide:1"]),
                "core_tension": inferred("Curiosity about the withheld answer", ["slide:1"]),
                "strategy_cluster": inferred("C5", ["slide:1", "slide:2"]),
                "visual_patterns": [observed("Large text followed by a visual reveal", ["slide:1", "slide:2"])],
            },
            "analyzer": {"provider": "codex", "model": "test-model"},
        }

    def card(self):
        return {
            "id": "CEC-01", "story": "A question-led carousel resolves a practical misconception.",
            "format": "carousel", "strategy_cluster": "C5", "brand_fit": "approved",
            "position_proof": "preserves direct helpful address", "icp_desire": "clarity",
            "production_requirements": ["six slides", "same identity"],
            "source_ingredients": [{"source_carousel_id": "CAR-01", "field": "hook"}],
            "dna": {
                "hook": "Ask the misconception question.", "situation": "Set up the common belief.",
                "trigger": "Reveal the overlooked fact.", "central_action": "Explain it visually.",
                "viewer_question": "What is the actual answer?", "payoff": "Show the answer clearly.",
            },
        }

    def test_complete_record_builds_separate_source_linked_bank(self):
        saved = CI.save(self.record())
        self.assertEqual("complete", saved["status"])
        bank = CI.ingredient_bank("C5")
        self.assertEqual(["CAR-01"], bank["source_carousel_ids"])
        self.assertEqual("CAR-01", bank["ingredients"]["hooks"][0]["source_carousel_id"])
        self.assertFalse(bank["reel_cluster_pass_eligible"])
        row = CI.market_rows()[0]
        self.assertEqual("carousel", row["content_type"])
        self.assertEqual(2, row["slide_count"])
        self.assertEqual("C5", row["normalized_cluster_id"])

    def test_carousel_clusters_use_an_independent_namespace(self):
        created = CI.create_cluster({"label": "Swipe Reveal x Withheld Answer"})["cluster"]
        self.assertEqual("CC1", created["id"])
        self.assertEqual("carousel", created["evidence_domain"])
        dataset = CI.cluster_dataset()
        self.assertEqual(["CC1"], [row["id"] for row in dataset["clusters"]])
        self.assertEqual([], dataset["clusters"][0]["source_carousels"])

    def test_carousel_assignment_only_accepts_carousel_clusters(self):
        CI.save(self.record())
        cluster = CI.create_cluster({"label": "Swipe Reveal x Withheld Answer"})["cluster"]
        assigned = CI.assign_carousel("CAR-01", cluster["id"])["carousel"]
        self.assertEqual("CC1", assigned["analysis"]["strategy_cluster"]["value"])
        mapped = next(row for row in CI.cluster_dataset()["clusters"] if row["id"] == "CC1")
        self.assertEqual(1, mapped["carousel_count"])
        with self.assertRaisesRegex(ValueError, "carousel cluster not found"):
            CI.assign_carousel("CAR-01", "C1")

    def test_slide_storyboard_and_image_pack_make_no_reel_claim(self):
        # guide section 5 slide map (owner 2026-10-25); slide 6 is the optional CTA
        storyboard = CI.build_slide_storyboard({**self.card(), "cta": "Follow for part two"}, slide_count=6)
        self.assertEqual(["cover", "context", "escalation", "pattern_break", "payoff", "cta"],
                         [slide["role"] for slide in storyboard["slides"]])
        pack = CI.build_image_pack(storyboard, {
            "status": "ready", "resolved": {
                "identity": [{"id": "identity-1"}], "setting": [{"id": "setting-1"}],
            },
        })
        self.assertEqual("ready_for_plan_review", pack["status"])
        self.assertEqual(6, len(pack["jobs"]))
        self.assertEqual("postproduction_overlay", pack["settings"]["text_mode"])
        self.assertEqual("3:4", pack["settings"]["aspect_ratio"])
        self.assertEqual("gpt-image-official-2026-09-19-v1", pack["settings"]["prompt_profile"])
        self.assertEqual("operator_default_gpt_image_2_5_sunburst_via_kie",
                         pack["settings"]["model_policy"])
        self.assertIn("REFERENCE ROLES", pack["jobs"][0]["prompt"])
        self.assertIn("identity-1", pack["jobs"][0]["prompt"])
        self.assertEqual(pack["jobs"][0]["copy"], pack["jobs"][0]["overlay_text"])
        self.assertFalse(pack["reel_cluster_pass_eligible"])
        self.assertIn("reel_cluster_pass", CI.measurement_boundary()["prohibited_rollups"])

    def test_image_pack_supports_exact_rendered_copy_and_rejects_unknown_text_mode(self):
        storyboard = CI.build_slide_storyboard(self.card(), slide_count=4)
        assets = {"status": "ready", "resolved": {"identity": [{"id": "identity-1"}]}}
        pack = CI.build_image_pack(storyboard, assets, settings={"text_mode": "render_in_image"})
        self.assertIn('Render this exact text once, verbatim', pack["jobs"][0]["prompt"])
        self.assertEqual("", pack["jobs"][0]["overlay_text"])
        with self.assertRaisesRegex(ValueError, "text_mode"):
            CI.build_image_pack(storyboard, assets, settings={"text_mode": "guess"})

    def test_incomplete_slide_evidence_is_rejected(self):
        record = self.record()
        record["analysis"]["hook"]["evidence_ref_ids"] = ["slide:missing"]
        verdict = CI.validate(record)
        self.assertFalse(verdict["valid"])
        self.assertTrue(any("missing slides" in error for error in verdict["errors"]))


if __name__ == "__main__":
    unittest.main()
