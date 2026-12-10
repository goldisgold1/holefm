"""capqa-1118 (Vincent 2026-11-18: "the bots not suppose to stop ... Yes on B, upgrade the qa: if the captions doesnt fucked up it
would approve anyway cause sometimes the captions is perfect and we dont need to add captions in the last steps").
1) The Wan video step never parks a Reel on leftover caption words: it hands out the best-cleaned clip and records the words.
2) Autopost QA reads the render's burned-in text inside the source's caption bands against her spoken words:
   clean (matches) = keep the render's captions, no second subtitle layer; garbled = never posted, held with the reason;
   none = subtitles burned in as before.
Run: python3 tests/test_caption_qa_1118.py"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="capqa_")
os.environ["HF_OUT_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import higgsfield_step as HS  # noqa: E402
import autopost as AP  # noqa: E402

SRC = Path("/var/lib/reel-sources/C2/zoravukov_DdPcafstD3r.mp4")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class NeverParks(unittest.TestCase):
    def test_leftover_words_hand_out_the_clip_and_record_them(self):
        def fake(cmd, **kw):
            shutil.copy(SRC if SRC.is_file() else __file__, cmd[2])
            return mock.Mock(returncode=0, stderr="", stdout="")
        with mock.patch.object(HS.subprocess, "run", side_effect=fake), mock.patch.object(HS, "_caption_left", return_value=["2s:TOLD", "9.5s:599/Bal"]):
            out = HS._clean_clip(Path(SRC if SRC.is_file() else __file__), "t-left", [{"y0": 0.767, "y1": 0.816, "start": 1.5, "end": 3.5}])
        self.assertTrue(out.name.endswith("-clean.mp4") and out.is_file())
        self.assertEqual(HS.caption_leftovers(out), ["2s:TOLD", "9.5s:599/Bal"])

    def test_clean_clip_has_no_leftovers(self):
        def fake(cmd, **kw):
            shutil.copy(SRC if SRC.is_file() else __file__, cmd[2])
            return mock.Mock(returncode=0, stderr="", stdout="")
        with mock.patch.object(HS.subprocess, "run", side_effect=fake), mock.patch.object(HS, "_caption_left", return_value=[]):
            out = HS._clean_clip(Path(SRC if SRC.is_file() else __file__), "t-clean", [{"y0": 0.767, "y1": 0.816, "start": 1.5, "end": 3.5}])
        self.assertEqual(HS.caption_leftovers(out), [])

    def test_no_refusal_text_left_in_the_step(self):
        self.assertNotIn("still readable after inpaint", Path(HS.__file__).read_text())


class Verdict(unittest.TestCase):
    SPOKEN = "so I told him that I would never date a guy who can not cook for me honestly".split()

    def test_no_text_is_none(self):
        self.assertEqual(AP.caption_verdict([], self.SPOKEN)[0], "none")

    def test_one_or_two_stray_words_are_none(self):   # a price sign, a logo
        self.assertEqual(AP.caption_verdict(["$5.99", "SALE"], self.SPOKEN)[0], "none")

    def test_captions_matching_her_words_are_clean(self):
        self.assertEqual(AP.caption_verdict(["TOLD", "him", "never", "DATE", "cook", "honestly"], self.SPOKEN)[0], "clean")

    def test_mangled_captions_are_garbled(self):
        self.assertEqual(AP.caption_verdict(["TOLB", "hirn", "nevr", "DAIE", "c00k", "hcnestly"], self.SPOKEN)[0], "garbled")

    def test_case_and_punctuation_do_not_matter(self):
        self.assertEqual(AP.caption_verdict(["Told,", "HIM.", "never!", "date?"], self.SPOKEN)[0], "clean")


class AutopostUsesIt(unittest.TestCase):
    def _run(self, verdict):
        log = {"rvs": {}}
        row = {"ec_id": "EC1", "rv_id": "RV1", "output": "/api/reel-workspace/media/r.mp4"}
        stem_words = {"segments": [{"words": [{"word": w} for w in Verdict.SPOKEN]}]}

        def fake_run(cmd, **kw):
            import json
            opts = json.loads(cmd[-1])
            Path(opts["transcript_out"]).write_text(json.dumps(stem_words))
            Path(opts["out"]).write_bytes(b"x")
            return mock.Mock(returncode=0, stdout='{"ok": true}', stderr="")
        fake_rw = mock.Mock()
        fake_rw.get_card.return_value = {"variants": [{"id": "RV1", "output": row["output"]}], "source_url": "https://www.instagram.com/reel/ABCDE12345/"}
        fake_rw.media_path.return_value = Path(__file__)
        with mock.patch.dict(sys.modules, {"reel_workspace": fake_rw}), mock.patch.object(AP.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(AP, "OUT", Path(TMP)), mock.patch.object(AP, "_render_caption_text", return_value=(verdict, ["x"])):
            st = AP.caption(row, {"preset": "clean", "position": 0.68}, log, False)
        return st, log["rvs"]["RV1"], fake_rw

    def test_clean_render_captions_are_kept_no_second_layer(self):
        st, rec, rw = self._run("clean")
        self.assertEqual(st, "captioned")
        self.assertEqual(rec.get("captioned_output"), "/api/reel-workspace/media/r.mp4")
        self.assertEqual(rec.get("captions_kept"), "render")
        rw.attach_output.assert_not_called()

    def test_garbled_render_is_held_never_posted(self):
        st, rec, rw = self._run("garbled")
        self.assertTrue(st.startswith("garbled"), st)
        self.assertEqual(rec.get("captions_garbled"), "/api/reel-workspace/media/r.mp4")
        rw.attach_output.assert_not_called()

    def test_no_render_captions_get_subtitles_as_before(self):
        st, rec, rw = self._run("none")
        self.assertEqual(st, "captioned")
        rw.attach_output.assert_called_once()


if __name__ == "__main__":
    unittest.main()
