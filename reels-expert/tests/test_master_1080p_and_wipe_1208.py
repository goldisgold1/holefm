"""Regression tests for 2026-12-08 EC01-RV1 code faults:
1. caption_fix.wipe must preserve native resolution (>=1080p) instead of downscaling finished masters to CLEAN_WIDTH=720.
2. reel_post.master_dims must read MP4 dimensions without spawning ffprobe (which write_guard/read_guard block).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="master_wipe_1208_")
os.environ["HF_OUT_DIR"] = TMP + "/out"
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import caption_fix as CF  # noqa: E402
import higgsfield_step as HS  # noqa: E402
import reel_post as RP  # noqa: E402

REAL_RUN = subprocess.run
CAPS = [{"y0": 0.75, "y1": 0.80, "start": 0.2, "end": 1.4}]
CARD = {"source_url": "https://www.instagram.com/reel/TEST1080/"}


def make_clip(name: str, w: int, h: int, secs: float = 1.0) -> Path:
    p = Path(TMP) / name
    if not p.is_file():
        REAL_RUN(
            ["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc=size={w}x{h}:rate=15:duration={secs}", "-f", "lavfi", "-i",
             f"sine=frequency=440:duration={secs}", "-shortest", "-c:v", "libx264",
             "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)],
            check=True, capture_output=True, timeout=60,
        )
    return p


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TestCaptionWipePreservesResolution(unittest.TestCase):
    def test_wipe_preserves_1080p_fresh(self):
        src = make_clip("fresh_1080.mp4", 1080, 1920)
        seen_widths = []

        def fake_run(cmd, *a, **k):
            if cmd and cmd[0] == HS.CAPTION_INPAINT:
                seen_widths.append(HS.ffprobe(Path(cmd[1]))["width"])
                shutil.copy2(cmd[1], cmd[2])
                return mock.Mock(returncode=0, stdout="ok", stderr="")
            return REAL_RUN(cmd, *a, **k)

        with mock.patch.object(HS, "_pack_captions", return_value=CAPS), \
                mock.patch.object(HS.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(HS, "_caption_left", return_value=[]):
            out, why = CF.wipe(src, CARD, "wipe-fresh-1080")
        self.assertIsNotNone(out, why)
        self.assertTrue(seen_widths)
        self.assertEqual(set(seen_widths), {1080})
        info = HS.ffprobe(out)
        self.assertEqual((info["width"], info["height"]), (1080, 1920))

    def test_wipe_ignores_stale_720_cache(self):
        src = make_clip("master_1080.mp4", 1080, 1920)
        stale_720 = make_clip("stale_720.mp4", 720, 1280)
        HS.CLIPS.mkdir(parents=True, exist_ok=True)
        cached = HS._clean_out("wipe-cached-1080")
        shutil.copy2(stale_720, cached)
        os.utime(cached, (src.stat().st_atime + 10, src.stat().st_mtime + 10))

        seen_widths = []

        def fake_run(cmd, *a, **k):
            if cmd and cmd[0] == HS.CAPTION_INPAINT:
                seen_widths.append(HS.ffprobe(Path(cmd[1]))["width"])
                shutil.copy2(cmd[1], cmd[2])
                return mock.Mock(returncode=0, stdout="ok", stderr="")
            return REAL_RUN(cmd, *a, **k)

        with mock.patch.object(HS, "_pack_captions", return_value=CAPS), \
                mock.patch.object(HS.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(HS, "_caption_left", return_value=[]):
            out, why = CF.wipe(src, CARD, "wipe-cached-1080")
        self.assertIsNotNone(out, why)
        self.assertTrue(seen_widths)
        self.assertEqual(set(seen_widths), {1080})
        info = HS.ffprobe(out)
        self.assertEqual((info["width"], info["height"]), (1080, 1920))

    def test_wan_source_clean_still_scales_to_720(self):
        src = make_clip("source_1440.mp4", 1440, 2560)
        seen_widths = []

        def fake_run(cmd, *a, **k):
            if cmd and cmd[0] == HS.CAPTION_INPAINT:
                seen_widths.append(HS.ffprobe(Path(cmd[1]))["width"])
                shutil.copy2(cmd[1], cmd[2])
                return mock.Mock(returncode=0, stdout="ok", stderr="")
            return REAL_RUN(cmd, *a, **k)

        with mock.patch.object(HS.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(HS, "_caption_left", return_value=[]):
            out = HS._clean_clip(src, "wan-720", CAPS)
        self.assertTrue(seen_widths)
        self.assertEqual(set(seen_widths), {720})
        self.assertEqual(HS.ffprobe(out)["width"], 720)


class TestMasterDimsUnderGuard(unittest.TestCase):
    def test_master_dims_reads_mp4_when_subprocess_blocked(self):
        c720 = make_clip("check_720.mp4", 720, 1280)
        c1080 = make_clip("check_1080.mp4", 1080, 1920)
        RP._DIM_CACHE.clear()
        with mock.patch("subprocess.run", side_effect=PermissionError("Provider, shell and process actions are outside this write grant")):
            self.assertEqual(RP.master_dims(c720), (720, 1280))
            self.assertEqual(RP.master_dims(c1080), (1080, 1920))


if __name__ == "__main__":
    unittest.main(verbosity=2)
