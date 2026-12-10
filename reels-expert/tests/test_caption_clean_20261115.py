"""capclean-1115: a Wan render gets Video 1 with the source's burned-in captions inpainted out (EC18 failed QA on copied captions)."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="capclean_")
os.environ["HF_OUT_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import higgsfield_step as HS  # noqa: E402

SRC = Path("/var/lib/reel-sources/C2/zoravukov_DdPcafstD3r.mp4")   # EC18's source: word-by-word captions at 0.75-0.82


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Bands(unittest.TestCase):
    def test_pad_and_merge(self):
        caps = [{"y0": 0.767, "y1": 0.816}, {"y0": 0.765, "y1": 0.788}, {"y0": 0.10, "y1": 0.13}]
        b = HS._caption_bands(caps)
        self.assertEqual(len(b), 2)
        self.assertAlmostEqual(b[0][0], 0.09, places=3)
        self.assertAlmostEqual(b[1][0], 0.755, places=3)
        self.assertAlmostEqual(b[1][1], 0.826, places=3)

    def test_bad_boxes_skipped(self):
        self.assertEqual(HS._caption_bands([{"y0": None}, {}]), [])


class Clean(unittest.TestCase):
    def test_no_captions_is_source(self):
        self.assertEqual(HS._clean_clip(Path("/x.mp4"), "k", []), Path("/x.mp4"))

    def test_still_readable_goes_out_with_leftovers_recorded(self):   # capqa-1118: never parks (Vincent: B)
        def fake(cmd, **kw):
            shutil.copy(SRC if SRC.is_file() else __file__, cmd[2])
            return mock.Mock(returncode=0, stderr="", stdout="")
        with mock.patch.object(HS.subprocess, "run", side_effect=fake), mock.patch.object(HS, "_caption_left", return_value=["2s:TOLD"]):
            out = HS._clean_clip(SRC, "t-refuse", [{"y0": 0.767, "y1": 0.816, "start": 1.5, "end": 3.5}])
        self.assertTrue(out.is_file())
        self.assertEqual(HS.caption_leftovers(out), ["2s:TOLD"])
        self.assertEqual([p.name for p in HS.CLIPS.iterdir() if "t-refuse" in p.name and ".p" in p.name], [])   # no pass files left

    @unittest.skipUnless(SRC.is_file() and shutil.which("tesseract"), "EC18 source not on this host")
    def test_ec18_source_comes_out_clean(self):
        import source_pack as SP
        caps = SP.load()["packs"]["DdPcafstD3r"]["captions"]
        self.assertTrue(HS._caption_left(SRC, caps, HS._caption_bands(caps)))   # the raw source shows them
        out = HS._clean_clip(SRC, "t-ec18", caps)
        self.assertTrue(out.name.endswith("-clean.mp4") and out.is_file())
        self.assertEqual(HS._caption_left(out, caps, HS._caption_bands(caps)), [])
        self.assertEqual(HS._clean_clip(SRC, "t-ec18", caps), out)   # cached: no second run


if __name__ == "__main__":
    unittest.main()
