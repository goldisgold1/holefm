"""preflight1203 C-MK10: the caption clean on long sources (16-30 s sources render on Wan since Dec 1, core/engine_rule).

Seen Nov 29 18:02 UTC (state/higgsfield_step.json log, job-20261129-camp0016-c5-8d6037daee-rv2): one caption-inpaint pass on a
21.1 s 1440x2560 source ran past its 420 s limit; TimeoutExpired escaped as "prep error", the row stayed awaiting_source and was
tried again every 2 min inside the step's lock until the job was blocked by hand.

Rules:
 K1 a source wider than 720 px is cleaned from a 720-wide working copy (Wan renders at 720p): a quarter of the pixels per pass
 K2 a pass that runs out of time is a plain Refused reason (never TimeoutExpired), and no pass file is left behind
 K3 after a failed clean the same clip is not tried again for CLEAN_RETRY_S (no CPU spent every 2 min under the lock);
    after the wait it is tried again
 K4 a source of 720 px or less is cleaned as it is (no extra copy)
Temp folders only (HF_OUT_DIR); real ffmpeg + caption-inpaint on a 2 s generated clip. PF_CORE=<dir> tests a staged copy."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="capclean_long_")
os.environ["HF_OUT_DIR"] = TMP + "/out"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
if os.environ.get("PF_CORE"):
    sys.path.insert(0, os.environ["PF_CORE"])
import higgsfield_step as HS  # noqa: E402

REAL_RUN = subprocess.run
CAPS = [{"y0": 0.75, "y1": 0.80, "start": 0.2, "end": 1.8}]


def make_clip(name: str, w: int, h: int, secs: float = 2.0) -> Path:
    p = Path(TMP) / name
    if not p.is_file():
        REAL_RUN(["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate=30:duration={secs}",
                  "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}", "-shortest", "-c:v", "libx264", "-preset",
                  "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True, capture_output=True, timeout=120)
    return p


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Calls:
    """Wraps subprocess.run: records each caption-inpaint input and its width; can make inpaint time out."""
    def __init__(self, timeout_inpaint=False):
        self.inputs, self.timeout_inpaint = [], timeout_inpaint

    def __call__(self, cmd, *a, **k):
        if cmd and cmd[0] == HS.CAPTION_INPAINT:
            self.inputs.append((cmd[1], HS.ffprobe(Path(cmd[1]))["width"]))
            if self.timeout_inpaint:
                raise subprocess.TimeoutExpired(cmd, k.get("timeout") or 420)
        return REAL_RUN(cmd, *a, **k)


class K1K4Size(unittest.TestCase):
    def test_k1_wide_source_cleaned_at_720(self):
        src = make_clip("wide.mp4", 1440, 2560)
        c = Calls()
        with mock.patch.object(HS.subprocess, "run", side_effect=c), mock.patch.object(HS, "_caption_left", return_value=[]):
            out = HS._clean_clip(src, "k1-wide", CAPS)
        self.assertTrue(c.inputs, "no inpaint pass ran")
        self.assertEqual({w for _p, w in c.inputs}, {720}, f"inpaint ran on {c.inputs}: the 1440 px source itself was cleaned")
        self.assertEqual(HS.ffprobe(out)["width"], 720)
        self.assertAlmostEqual(HS.ffprobe(out)["duration_s"], 2.0, delta=0.15)
        self.assertEqual([p.name for p in HS.CLIPS.iterdir() if p.name.startswith(".")], [], "working files left behind")

    def test_k4_small_source_as_is(self):
        src = make_clip("small.mp4", 720, 1280)
        c = Calls()
        with mock.patch.object(HS.subprocess, "run", side_effect=c), mock.patch.object(HS, "_caption_left", return_value=[]):
            HS._clean_clip(src, "k4-small", CAPS)
        self.assertEqual(c.inputs[0][0], str(src), "a 720 px source needs no copy")


class K2K3Timeout(unittest.TestCase):
    def test_k2_timeout_is_a_plain_reason(self):
        src = make_clip("wide2.mp4", 1440, 2560)
        with mock.patch.object(HS.subprocess, "run", side_effect=Calls(timeout_inpaint=True)):
            with self.assertRaises(HS.Refused) as cm:
                HS._clean_clip(src, "k2-timeout", CAPS)
        self.assertIn("caption", str(cm.exception).lower())
        self.assertNotIn("TimeoutExpired", str(cm.exception))
        self.assertEqual([p.name for p in HS.CLIPS.iterdir() if "k2-timeout" in p.name and p.suffix == ".mp4"], [], "pass files left")

    def test_k3_failed_clean_waits_then_retries(self):
        src = make_clip("wide3.mp4", 1440, 2560)
        with mock.patch.object(HS.subprocess, "run", side_effect=Calls(timeout_inpaint=True)):
            with self.assertRaises(HS.Refused):
                HS._clean_clip(src, "k3-wait", CAPS)
        again = Calls()
        with mock.patch.object(HS.subprocess, "run", side_effect=again), mock.patch.object(HS, "_caption_left", return_value=[]):
            with self.assertRaises(HS.Refused) as cm:
                HS._clean_clip(src, "k3-wait", CAPS)
            self.assertEqual(again.inputs, [], "a failed clean was run again within the wait")
            self.assertIn("min", str(cm.exception))
            with mock.patch.object(HS, "CLEAN_RETRY_S", 0):
                out = HS._clean_clip(src, "k3-wait", CAPS)
        self.assertTrue(out.is_file() and again.inputs, "after the wait the clean runs again")
        self.assertFalse(any(p.name.endswith(".fail.json") and "k3-wait" in p.name for p in HS.CLIPS.iterdir()),
                         "a clean that worked clears its failure mark")


if __name__ == "__main__":
    unittest.main(verbosity=2)
