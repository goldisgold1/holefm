"""nosource-1207: TDD tests for BRIEF-no-source-mode.md (gen_mode: "source" default vs "prompt_only")."""
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "tests"))

import test_worker_prompt_1202 as TWP  # reuses FL stubs, BC, PLAN, WORK, write()
import higgsfield_step as HS
import worker_prompt as WP

READY = "awaiting_higgsfield_generation"


def prompt_only_worker_prompt():
    """Worker-written shot-by-shot prompt_only video prompt: 4-image BC-01 legend (NO Video 1), free scene/action/camera direction, NO CAPTIONS."""
    leg = WP.video_legend(TWP.BC, gen_mode="prompt_only")
    return (
        leg + "\n\n"
        "Shot-by-shot iPhone front-camera recreation (0-10s). "
        "0.0-4.0s: Medium chest-up locked-off shot in a sunlit US bedroom; Scarlett in the white off-shoulder knit top leans in slightly, "
        "raises her eyebrows with an amused half-smile, and says: \"Wait why do guys always say they are bad at texting?\"\n"
        "4.0-10.0s: Camera stays completely steady; she shakes her head gently, smirks, and says: \"Like be so for real right now.\" "
        "Ends with 1.0s relaxed closed-lip eye contact.\n"
        "Her face and long honey-brown hair with bangs stay exactly as in Images 2, 3 and 4 in every frame.\n"
        "No subtitles, no on-screen text, no captions anywhere in the video; clean frame."
    )


class NoSourceModeTests(TWP._Base):
    def test_1_default_gen_mode_is_source_unchanged(self):
        """Default stays 'source' so zero live production behavior changes."""
        self.switch(True)
        TWP.write("J1", "EC-1", "plan", TWP.PLAN)
        TWP.write("J1", "EC-1", "video", TWP.worker_video_prompt())
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r.get("gen_mode"), "source")
        roles = [m["role"] for m in r["params"]["medias"]]
        self.assertIn("video_references", roles)
        self.assertIn("source_clip", r["links"])

    def test_2_prompt_only_omits_video_references_but_keeps_source_record_and_sha(self):
        """In prompt_only mode: source stays in rec['source'] for audit/fidelity ONLY; video_references NOT sent; R-PROMPT-SHA enforced."""
        self.switch(True)
        self.job["payload"] = dict(self.job.get("payload") or {}, gen_mode="prompt_only")
        TWP.write("J1", "EC-1", "plan", TWP.PLAN)
        p = prompt_only_worker_prompt()
        TWP.write("J1", "EC-1", "video", p)
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r.get("gen_mode"), "prompt_only")
        # Source stays recorded on the job for audit/fidelity checks ONLY
        self.assertTrue((r.get("source") or {}).get("code"))
        self.assertTrue((r.get("source") or {}).get("path"))
        # video_references MUST NOT be sent to Higgsfield generation
        roles = [m["role"] for m in r["params"]["medias"]]
        self.assertNotIn("video_references", roles)
        self.assertEqual(roles, ["image_references"] * 4)
        self.assertNotIn("source_clip", r["links"])
        # R-PROMPT-SHA stays enforced
        expected_sha = hashlib.sha256(p.encode("utf-8")).hexdigest()[:16]
        self.assertEqual(r["prompt_check"]["sha"], expected_sha)
        self.assertTrue(r["prompt_check"]["sha_required"])
        self.assertEqual(r["prompt_check"]["brand_core"], TWP.BC["id"])
        self.assertIn(f"prompt_sha={expected_sha}", r["how"])
        self.assertNotIn("source_video=<media id", r["how"])

    def test_3_prompt_only_waiting_row_gives_4_image_legend_and_watch_source(self):
        """Before the prompt is written, prompt_only still lets the worker watch source_clip, and gives a 4-image legend without Video 1."""
        self.switch(True)
        self.job["payload"] = dict(self.job.get("payload") or {}, gen_mode="prompt_only")
        TWP.write("J1", "EC-1", "plan", TWP.PLAN)
        r = self.prepare()
        self.assertEqual(r["status"], "awaiting_worker_prompt", r.get("message"))
        self.assertEqual(r.get("gen_mode"), "prompt_only")
        self.assertIn("source_clip", r["watch"])
        self.assertIn("Image 1 =", r["write"]["legend"])
        self.assertIn("Image 4 =", r["write"]["legend"])
        self.assertNotIn("Video 1 =", r["write"]["legend"])

    def test_4_prompt_only_keeps_bc01_identity_lock_and_no_captions_guard(self):
        """prompt_only allows shot-by-shot scene/camera direction, but MUST still reject missing NO CAPTIONS, bad hair, or body/face changes."""
        leg = WP.video_legend(TWP.BC, gen_mode="prompt_only")
        self.assertNotIn("Video 1", leg)
        # Missing NO CAPTIONS -> fail
        bad_no_cap = leg + "\n\nMedium shot in bedroom. She smiles and talks."
        self.assertIsNotNone(WP.video_check(bad_no_cap, TWP.BC, gen_mode="prompt_only"))
        # Asking for captions -> fail
        bad_add_cap = leg + "\n\nAdd captions at the bottom.\n" + HS.NO_TEXT_LINE
        self.assertIsNotNone(WP.video_check(bad_add_cap, TWP.BC, gen_mode="prompt_only"))
        # Changing body/face -> fail
        bad_body = leg + "\n\nGive her bigger breasts in the bedroom.\n" + HS.NO_TEXT_LINE
        self.assertIsNotNone(WP.video_check(bad_body, TWP.BC, gen_mode="prompt_only"))
        # Wrong hair color -> fail
        bad_hair = leg + "\n\nShe has black hair in the bedroom.\n" + HS.NO_TEXT_LINE
        self.assertIsNotNone(WP.video_check(bad_hair, TWP.BC, gen_mode="prompt_only"))
        # Valid shot-by-shot scene/camera direction -> pass
        self.assertIsNone(WP.video_check(prompt_only_worker_prompt(), TWP.BC, gen_mode="prompt_only"))

    def test_5_build_params_prompt_only_never_includes_video_references(self):
        p_src = HS.build_params("wan3_0", 10, self.cfg, "hello", gen_mode="source")
        self.assertIn("video_references", [m["role"] for m in p_src["medias"]])
        p_po = HS.build_params("wan3_0", 10, self.cfg, "hello", gen_mode="prompt_only")
        self.assertNotIn("video_references", [m["role"] for m in p_po["medias"]])
        self.assertEqual(len(p_po["medias"]), 4)


if __name__ == "__main__":
    unittest.main()
