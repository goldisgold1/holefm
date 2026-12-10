"""storycar-1203 part 3 (Vincent Dec 3 2026: the Image Producer writes its own prompt from the source and her refs, like the Reel
Worker; the server keeps only the hard limits). Temp state + temp job folders; no network, no paid call.
  P1 the identity legend: one line per uploaded picture in upload order, her name on her two identity pictures
  P2 no prompt file = the image waits (missing); nothing to generate
  P3 a free prompt that starts with the legend and has the no-text line passes; the exact text is returned with its sha and stored
  P4 hard limits refuse: no legend / no no-text line / asking for text / changing her body; two refusals = held (sticky)
  P5 the job body the Story feed sends carries no server prompt: the brief's prompt block is gone, prompt_by = producer,
     every other brief line and the plan stay (checked on the real bridge body builder when it is importable)
  P6 story_images: a producer job's image row waits for the worker prompt and gives the legend; a passed prompt is the row's prompt
Run: python3 -m unittest tests.test_story_image_prompt_1203"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sip1203_"))
os.environ["WP_STATE_DIR"] = str(TMP)
os.environ["WP_WORK_DIR"] = str(TMP / "work")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import worker_prompt as WP  # noqa: E402

REFS = [{"role": "identity", "what": "Scarlett: identity photo (image 1)"}, {"role": "face", "what": "Scarlett: face detail (image 2)"},
        {"role": "source", "what": "the source picture (last image): keep everything but the person"}]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def write(job, ec, text):
    p = TMP / "work" / job / "output"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"image_prompt.{ec}.txt").write_text(text, encoding="utf-8")


def good(extra="She sits on the bed holding her phone up for a mirror selfie, soft window light."):
    return "\n".join(WP.image_legend(REFS, "Scarlett")) + "\n" + extra + " " + WP.NO_TEXT_IMAGE


class Legend(unittest.TestCase):
    def test_p1_legend(self):
        lg = WP.image_legend(REFS, "Scarlett")
        self.assertEqual(len(lg), 3)
        self.assertTrue(lg[0].startswith("Image 1 = SCARLETT IDENTITY"))
        self.assertTrue(lg[1].startswith("Image 2 = SCARLETT IDENTITY"))
        self.assertTrue(lg[2].startswith("Image 3 = the source"))


class State(unittest.TestCase):
    def test_p2_missing_waits(self):
        st = WP.image_state("job-a", "IMG-01", REFS, "Scarlett")
        self.assertEqual(st["status"], "missing")
        self.assertNotIn("prompt", st)

    def test_p3_free_prompt_passes(self):
        t = good()
        write("job-b", "IMG-01", t)
        st = WP.image_state("job-b", "IMG-01", REFS, "Scarlett")
        self.assertEqual(st["status"], "ok", st)
        self.assertEqual(st["prompt"], t)
        self.assertEqual(st["sha"], WP.sha16(t))
        self.assertEqual(WP.prompt_text(st["sha"]), t)

    def test_p4_hard_limits_and_hold(self):
        write("job-c", "IMG-01", "A mirror selfie. " + WP.NO_TEXT_IMAGE)
        st = WP.image_state("job-c", "IMG-01", REFS, "Scarlett")
        self.assertEqual(st["status"], "failed")
        self.assertIn("legend", st["why"])
        write("job-c", "IMG-01", good("Make her breasts bigger."))
        st = WP.image_state("job-c", "IMG-01", REFS, "Scarlett")
        self.assertEqual(st["status"], "held")
        self.assertIn("body", st["why"])
        write("job-c", "IMG-01", good())
        self.assertEqual(WP.image_state("job-c", "IMG-01", REFS, "Scarlett")["status"], "held")   # sticky
        write("job-d", "IMG-01", "\n".join(WP.image_legend(REFS, "Scarlett")) + "\nA selfie.")
        self.assertIn("No captions", WP.image_state("job-d", "IMG-01", REFS, "Scarlett")["why"])
        write("job-e", "IMG-01", good("Add a caption that says hi."))
        self.assertIn("text", WP.image_state("job-e", "IMG-01", REFS, "Scarlett")["why"])


BRIEF = "\n".join(["Cluster: Story images · direct_swap", "Image job (v194, Image Producer): make 1 ...", "", "INPUTS", "- refs ...",
                   "", "GENERATION (v229 ...)", "- 1) HIGGSFIELD FIRST ...",
                   "- direct_swap prompt (inputs: image 1 identity.jpg, image 2 face_close.jpg, last image = the source):",
                   "  Replace the person in the last image entirely with the person from image 1 ...",
                   "- QA: identity matches image 1 + 2"])


class FeedBody(unittest.TestCase):
    def test_p5_no_server_prompt(self):
        import story_image_feed as F
        body = {"job_id": "job-x", "brief_text": BRIEF, "plan": {"image_job": {"kind": "direct_swap", "sources": []}}}
        out = F.producer_writes_prompt(body)
        self.assertNotIn("Replace the person in the last image", out["brief_text"])
        self.assertNotIn("direct_swap prompt", out["brief_text"])
        self.assertIn("- QA: identity matches image 1 + 2", out["brief_text"])
        self.assertIn("image_prompt.IMG-NN.txt", out["brief_text"])
        self.assertEqual(out["plan"]["image_job"]["prompt_by"], "producer")

    def test_p5_real_bridge_body(self):
        import story_image_feed as F
        try:
            import bridge_candidate.tools as T
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"bridge tools not importable here: {exc}")
        body = T._img_job_body({"kind": "direct_swap", "model": "nano-banana-2.1", "sources": [{"inspo_id": "a.b:1", "purpose": "regular"}],
                                "requested_via": "test"})
        self.assertIn("Replace the person in the last image", body["brief_text"])   # the server prompt is there before
        out = F.producer_writes_prompt(body)
        self.assertNotIn("Replace the person in the last image", out["brief_text"])
        self.assertEqual(out["plan"]["image_job"]["prompt_by"], "producer")
        import story_images as SI
        self.assertEqual(SI._brief_prompt(out, "direct_swap"), "")


class Row(unittest.TestCase):
    def test_p6_row_waits_then_uses_worker_text(self):
        import story_images as SI
        rec = {"key": "job-f|IMG-01|story"}
        self.assertIsNone(SI.producer_prompt(rec, "job-f", "IMG-01", REFS, "Scarlett"))
        self.assertEqual(rec["status"], "awaiting_worker_prompt")
        self.assertIn("image_prompt.IMG-01.txt", rec["write"]["file"])
        self.assertTrue(rec["write"]["legend"].startswith("Image 1 = SCARLETT IDENTITY"))
        t = good()
        write("job-f", "IMG-01", t)
        rec2 = {"key": "job-f|IMG-01|story"}
        self.assertEqual(SI.producer_prompt(rec2, "job-f", "IMG-01", REFS, "Scarlett"), t)
        self.assertEqual(rec2["prompt_check"], {"by": "worker", "sha": WP.sha16(t)})


if __name__ == "__main__":
    unittest.main()
