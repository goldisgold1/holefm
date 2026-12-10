"""storycar-1203 part 4 (Vincent Dec 3 2026: the Reviewer also checks Story and carousel pictures, shadow first, same checklist).
  I1 the real checklist has the image lines (PIC_*) beside the Reel lines, read from the file (one home)
  I2 a picture verdict (item img:<id>) is stored as kind image, shadow, never gating posting; a Reel verdict stays kind reel
  I3 picture answers take '-' for the second and refuse a line id that is not in the checklist
  I4 the score reads one kind at a time: picture verdicts never count in the Reel score and back
Run: python3 -m unittest tests.test_image_inspector_1203"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="ii1203_")
os.environ["RI_STATE_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import reel_inspector as RI  # noqa: E402

PIC = ["PIC_FACE", "PIC_HAIR", "PIC_SKIN", "PIC_BODY", "PIC_MARKS", "PIC_PROPS", "PIC_CLOTHES", "PIC_REAL", "PIC_STORY"]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class ImageLines(unittest.TestCase):
    def test_i1_real_checklist_has_image_and_reel_lines(self):
        ids = RI.line_ids()
        for need in PIC + ["FACE", "CLOTHES", "CAPTIONS"]:
            self.assertIn(need, ids)

    def test_i2_image_verdict_kind_and_shadow(self):
        ids = RI.line_ids()
        r = RI.verdict_save(item="img:story:abc123", verdict="FIX", lines=["PIC_BODY"], seconds="-", confidence="high",
                            saw="thinner than her; fix: a little fuller", by="t", request_id="reviewer-img-abc123-1", ids=ids)
        self.assertTrue(r["saved"]); self.assertFalse(r["gates_posting"])
        self.assertEqual(r["row"]["kind"], "image"); self.assertTrue(r["row"]["shadow"])
        r2 = RI.verdict_save(item="RV-1", verdict="PASS", lines=["OK"], seconds="-", confidence="medium", saw="", by="t",
                             request_id="reviewer-RV-1-1", ids=ids)
        self.assertEqual(r2["row"]["kind"], "reel")

    def test_i3_unknown_picture_line_refused(self):
        with self.assertRaises(RI.Refused):
            RI.verdict_save(item="img:x", verdict="FAIL", lines=["PIC_NOPE"], seconds="-", confidence="low", saw="x", by="t",
                            request_id="reviewer-img-x-1", ids=RI.line_ids())

    def test_i4_score_reads_one_kind(self):
        ids = RI.line_ids()
        RI.verdict_save(item="img:k1", verdict="FAIL", lines=["PIC_STORY"], seconds="-", confidence="high", saw="couple scene",
                        by="t", request_id="reviewer-img-k1-1", ids=ids)
        RI.verdict_save(item="RV-9", verdict="FAIL", lines=["FACE"], seconds="1-2", confidence="high", saw="not her",
                        by="t", request_id="reviewer-RV-9-1", ids=ids)
        imgs = RI.stored_answers("inspector", kind="image")
        reels = RI.stored_answers("inspector", kind="reel")
        self.assertIn("img:k1", imgs); self.assertNotIn("RV-9", imgs)
        self.assertIn("RV-9", reels); self.assertNotIn("img:k1", reels)
        self.assertIn("img:k1", RI.stored_answers("inspector"))   # no kind = every verdict (the old behaviour)


if __name__ == "__main__":
    unittest.main()
