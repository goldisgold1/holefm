"""launch1202 C-RR03 + C-RR04, temp state and stubs only (no live state, no network, no model, no Gemini, no speech call).
 C-RR03 us_check.own: our Reel files read before they post: scene + US cues from the file's frames, the caption of its queued post,
        the audio language from the word check's existing transcript (hosted large model only; the English-only local engine
        says "not read"); each file's frames are read once; one bad file never stops the others; never a speech or Gemini call
 C-RR04 preflight_log: every finished Reel scored once per model, posted ones first; joined to its 48 h read by the post link,
        x = views / her median 48 h views, outlier = x >= 3; a missing read stays missing (never 0); shadow (gates False);
        the AUC on our Reels shows only from 20 pairs
Run: .venv/bin/python -m unittest tests.test_launch1202_ownreads
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import us_check as UC  # noqa: E402
import preflight_log as PL  # noqa: E402

HOSTED = "openai/whisper-large-v3 (OpenRouter)"
LOCAL = "faster-whisper base.en (core/finish)"


def _boom(*a, **k):
    raise AssertionError("a paid or Gemini call was made")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bad = types.ModuleType("asr_hosted")
        bad.transcribe = bad.text = _boom
        gem = types.ModuleType("gemini_route")
        gem.__getattr__ = lambda name: _boom()
        m = mock.patch.dict(sys.modules, {"asr_hosted": bad, "gemini_route": gem, "gemini_client": gem})
        m.start()
        self.addCleanup(m.stop)


class UsOwn(Base):
    def setUp(self):
        super().setUp()
        self.reads = []
        self.targets = [{"ec_id": "E1", "rv_id": "RV1", "output": "o1.mp4", "caption": "when he says he is home already"},
                        {"ec_id": "E2", "rv_id": "RV1", "output": "o2.mp4", "caption": None},
                        {"ec_id": "E3", "rv_id": "RV1", "output": "o3.mp4", "caption": None}]
        (self.tmp / "prepub_transcript.json").write_text(json.dumps({"by_output": {
            "o1.mp4": {"rv_text": "oh my god you are not going to believe what he did to me", "engine": HOSTED},
            "o2.mp4": {"rv_text": "no puedo creer lo que me hizo ayer en la casa", "engine": HOSTED},
            "o3.mp4": {"rv_text": "oh my god you are not going to believe it", "engine": LOCAL}}}))
        for name, val in {"STATE": self.tmp, "TARGETS_HOOK": lambda: list(self.targets),
                          "LOCAL_HOOK": lambda out: (out, False), "FRAMES_HOOK": lambda p: [p + "_1.jpg", p + "_2.jpg"],
                          "SCORE_HOOK": lambda paths: self.reads.extend(paths) or
                          [{"us_scene": 0.8, "cues": ["Starbucks cup"]} for _ in paths]}.items():
            m = mock.patch.object(UC, name, val)
            m.start()
            self.addCleanup(m.stop)

    def test_reads_scene_cues_caption_and_audio_language(self):
        out = UC.own()
        self.assertEqual(out["read"], 3)
        r1, r2, r3 = (UC.own_get(o) for o in ("o1.mp4", "o2.mp4", "o3.mp4"))
        self.assertEqual((r1["us_scene"], r1["cues"], r1["caption_english"], r1["audio"]), (0.8, ["Starbucks cup"], True, "English"))
        self.assertEqual(r2["audio"], "not English")
        self.assertIn("she does not speak English", r2["drags"])
        self.assertIsNone(r2["caption_english"], "no queued post = caption not read")
        self.assertTrue(r3["audio"].startswith("not read"), "the English-only engine cannot tell the language")

    def test_frames_are_read_once_and_the_audio_is_refreshed(self):
        UC.own()
        n = len(self.reads)
        d = json.loads((self.tmp / "prepub_transcript.json").read_text())
        d["by_output"]["o3.mp4"] = {"rv_text": "oh my god you are not going to believe it", "engine": HOSTED}
        (self.tmp / "prepub_transcript.json").write_text(json.dumps(d))
        out = UC.own()
        self.assertEqual(len(self.reads), n, "no second frame read")
        self.assertEqual(out["refreshed"], 3)
        self.assertEqual(UC.own_get("o3.mp4")["audio"], "English")

    def test_one_bad_file_never_stops_the_others_and_is_tried_again(self):
        def local(out):
            if out == "o2.mp4":
                raise ValueError("video download failed (HTTP 404)")
            return out, False
        with mock.patch.object(UC, "LOCAL_HOOK", local):
            out = UC.own()
        self.assertEqual((out["read"], out["failed"]), (2, 1))
        self.assertIsNone(UC.own_get("o2.mp4"))
        self.assertEqual(UC.own()["read"], 1, "the failed file is read on the next run")

    def test_the_line_says_it_never_blocks(self):
        UC.own()
        line = UC.own_line(UC.own_get("o1.mp4"))
        self.assertIn("never blocks", line)
        self.assertIn("audio English", line)

    def test_the_source_reels_part_is_kept(self):
        (self.tmp / "us_check.json").write_text(json.dumps({"reels": {"abc": {"score": 0.5}}}))
        UC.own()
        self.assertEqual(json.loads((self.tmp / "us_check.json").read_text())["reels"], {"abc": {"score": 0.5}})


def _card(ec, rv, out, **kw):
    return {"id": ec, "workspace": {}, "variants": [{"id": rv, "output": out, "qa_status": "passed", **kw}]}


class Preflight(Base):
    def setUp(self):
        super().setUp()
        self.scored = []
        self.posts = [{"ec_id": "E1", "rv_id": "RV1", "status": "published", "post_url": "https://www.instagram.com/reel/AAA/",
                       "profile_id": "acct"}]
        self.cards = [_card("E0", "RV1", "o0.mp4"), _card("E1", "RV1", "o1.mp4"), _card("E9", "RV1", "o9.mp4", qa_status="failed")]
        (self.tmp / "fingerprints").mkdir()
        (self.tmp / "zernio_reel_reads.json").write_text(json.dumps({"acct": {
            "p1": {"url": "https://www.instagram.com/reel/AAA", "reads": {"48": {"views": 3000, "read_at": "2026-12-01T00:00:00Z"}}},
            "p2": {"url": "https://www.instagram.com/reel/BBB/", "reads": {"48": {"views": 1000}}},
            "p3": {"url": "https://www.instagram.com/reel/CCC/", "reads": {"48": {"views": 500}}}}}))
        for name, val in {"STATE": self.tmp, "MODEL_HOOK": lambda: {"trained_at": "T1", "auc": 0.75},
                          "LOCAL_HOOK": lambda out: (out, False), "_posts": lambda: self.posts, "_cards": lambda: self.cards,
                          "SCORE_HOOK": lambda p: self.scored.append(p) or {"p_outlier": 0.7}}.items():
            m = mock.patch.object(PL, name, val)
            m.start()
            self.addCleanup(m.stop)

    def rows(self):
        return json.loads((self.tmp / "fingerprints" / "preflight_own.json").read_text())["rows"]

    def test_scores_finished_reels_posted_first_and_joins_the_48h_read(self):
        PL.run()
        self.assertEqual(self.scored, ["o1.mp4", "o0.mp4"], "posted first; a QA-failed file is not scored")
        r = self.rows()["o1.mp4"]
        self.assertEqual((r["p_outlier"], r["gates"], r["views_48h"], r["median_48h"], r["x_48h"], r["outlier"]),
                         (0.7, False, 3000, 1000, 3.0, True))
        self.assertNotIn("views_48h", self.rows()["o0.mp4"], "no post, no read: missing, never 0")

    def test_scored_once_per_model(self):
        PL.run()
        PL.run()
        self.assertEqual(len(self.scored), 2)
        with mock.patch.object(PL, "MODEL_HOOK", lambda: {"trained_at": "T2"}):
            PL.run()
        self.assertEqual(len(self.scored), 4, "a new model scores again")

    def test_no_model_scores_nothing(self):
        with mock.patch.object(PL, "MODEL_HOOK", lambda: {}):
            PL.run()
        self.assertEqual(self.scored, [])

    def test_auc_only_from_twenty_pairs(self):
        self.assertIsNone(PL.summary({"a": {"p_outlier": 0.9, "outlier": True}})["auc_our_reels"])
        rows = {str(i): {"p_outlier": i / 40, "outlier": i >= 15} for i in range(20)}
        self.assertEqual(PL.summary(rows)["auc_our_reels"], 1.0)
        self.assertEqual(PL.auc([(0.2, True), (0.8, False)]), 0.0)


if __name__ == "__main__":
    unittest.main()
