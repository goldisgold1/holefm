"""Tests for autopost captions verified-transcript fallback when local Whisper drifts on quiet audio."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="capalign1207_")
os.environ["AP_SELFCHECK_DIR"] = str(Path(TMP) / "work")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import autopost as AP  # noqa: E402

EC = "C2-PROD-20261027-EC26"
RV = "C2-PROD-20261027-EC26-RV1"
SRC_URL = "https://www.instagram.com/skylarmaexobae/reel/C3k-sCLxxFc"
OUTPUT = "/api/reel-workspace/media/clean_precap.mp4"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class VerifiedTranscriptAlignment(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(dir=TMP))
        self.state = self.td / "state"
        self.state.mkdir()
        self.out = self.td / "out"
        self.out.mkdir()
        self.work = self.td / "work"
        self.work.mkdir()
        self.src_file = self.td / "clean_precap.mp4"
        self.src_file.write_bytes(b"video")

    def _run_caption(self, asr_payload, obs=None, pt=None, svf=None, raise_no_speech=False):
        if obs is not None:
            (self.state / "reel_observations.json").write_text(json.dumps(obs))
        if pt is not None:
            (self.state / "prepub_transcript.json").write_text(json.dumps(pt))
        if svf is not None:
            (self.state / "source_video_fit.json").write_text(json.dumps(svf))

        calls = []
        tx_in_payloads = []

        def fake_run(cmd, **kw):
            opts = json.loads(cmd[-1])
            calls.append(opts)
            if opts.get("transcript_in"):
                tx_in = json.loads(Path(opts["transcript_in"]).read_text())
                tx_in_payloads.append(tx_in)
                Path(opts["transcript_out"]).write_text(json.dumps(tx_in))
            else:
                if raise_no_speech:
                    return mock.Mock(returncode=0, stdout=json.dumps({"ok": False, "error": "No speech detected in video"}), stderr="")
                Path(opts["transcript_out"]).write_text(json.dumps(asr_payload))
            if not opts.get("no_burn"):
                Path(opts["out"]).write_bytes(b"captioned_mp4")
            return mock.Mock(returncode=0, stdout=json.dumps({"ok": True}), stderr="")

        rw = mock.Mock()
        card = {
            "id": EC,
            "source_url": SRC_URL,
            "source_references": [{"source_reel_id": "ig:C3k-sCLxxFc", "url": SRC_URL, "role": "primary"}],
            "workspace": {"revision": 8},
            "variants": [{"id": RV, "output": OUTPUT, "qa_status": "needs_review"}],
        }
        rw.get_card.return_value = card
        rw.media_path.return_value = self.src_file
        rw.store_local_media.side_effect = lambda p: "/api/reel-workspace/media/" + Path(p).name

        log = {"rvs": {}}
        row = {"ec_id": EC, "rv_id": RV, "output": OUTPUT, "source_url": SRC_URL}
        with mock.patch.dict(sys.modules, {"reel_workspace": rw}), \
                mock.patch.object(AP, "STATE", self.state), \
                mock.patch.object(AP, "OUT", self.out), \
                mock.patch.object(AP, "ASR_LOCK", self.td / "asr.lock"), \
                mock.patch.object(AP, "SELFCHECK_DIR", self.work), \
                mock.patch.object(AP, "_render_caption_text", return_value=("none", [])), \
                mock.patch.object(AP.subprocess, "run", side_effect=fake_run):
            st = AP.caption(row, {"preset": "clean", "position": 0.68}, log, False)
        return {"st": st, "log": log, "calls": calls, "tx_in": tx_in_payloads, "rw": rw, "row": row}

    def test_drifted_asr_uses_analyst_verified_transcript(self):
        hallucinated = {
            "language": "en",
            "segments": [{
                "start": 3.92, "end": 5.34, "text": "We got several things to make.",
                "words": [
                    {"word": "We", "start": 3.92, "end": 4.2},
                    {"word": "got", "start": 4.2, "end": 4.4},
                    {"word": "several", "start": 4.4, "end": 4.74},
                    {"word": "things", "start": 4.74, "end": 5.0},
                    {"word": "to", "start": 5.0, "end": 5.22},
                    {"word": "make.", "start": 5.22, "end": 5.34},
                ],
            }],
        }
        obs = {
            "records": {
                f"GRA-prepub_{RV}": {
                    "id": f"GRA-prepub_{RV}",
                    "context": {"ec_id": EC, "rv_id": RV},
                    "posts": [f"prepub_{RV}"],
                    "what_happened": "transcript-ok: Spoken audio matches source ig:C3k-sCLxxFc.",
                    "transcript": [{"start": 3.8, "end": 6.2, "text": "Um, will you press level three for me?"}],
                    "analyzed_at": "2026-12-07T17:33:59+00:00",
                    "analyzed_by": {"bot": "analyst"},
                }
            }
        }
        r = self._run_caption(hallucinated, obs=obs)
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(len(r["tx_in"]), 1, f"expected transcript_in burn pass, calls={r['calls']}")
        wobjs = [w for s in r["tx_in"][0]["segments"] for w in s["words"]]
        self.assertEqual([w["word"] for w in wobjs], ["Um,", "will", "you", "press", "level", "three", "for", "me?"])
        self.assertGreaterEqual(wobjs[0]["start"], 3.91)
        self.assertLessEqual(wobjs[-1]["end"], 5.35)
        self.assertEqual(r["log"]["rvs"][RV].get("caption_aligned_from"), "analyst_prepub")
        r["rw"].attach_output.assert_called_once()

    def test_drifted_asr_falls_back_to_hosted_source_transcript(self):
        hallucinated = {
            "language": "en",
            "segments": [{
                "start": 3.92, "end": 5.34, "text": "We got several things to make.",
                "words": [{"word": w, "start": 3.92, "end": 5.34} for w in "We got several things to make.".split()],
            }],
        }
        pt = {
            "sources": {
                "ig:C3k-sCLxxFc|deadbeef": {"text": "That's what we first level do for me."},
                "ig:C3k-sCLxxFc|deadbeef|hosted": {
                    "text": "- Um, will you pass Level 3 for me?",
                    "engine": "openai/whisper-large-v3 (OpenRouter)",
                },
            }
        }
        r = self._run_caption(hallucinated, pt=pt)
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(len(r["tx_in"]), 1)
        words = [w["word"] for s in r["tx_in"][0]["segments"] for w in s["words"]]
        self.assertEqual(words, ["Um,", "will", "you", "pass", "Level", "3", "for", "me?"])
        self.assertEqual(r["log"]["rvs"][RV].get("caption_aligned_from"), "hosted_source")

    def test_local_base_en_source_is_ignored(self):
        asr = {
            "language": "en",
            "segments": [{
                "start": 1.0, "end": 2.0, "text": "Hey there friend",
                "words": [{"word": w, "start": 1.0, "end": 2.0} for w in "Hey there friend".split()],
            }],
        }
        pt = {
            "sources": {
                "ig:C3k-sCLxxFc|deadbeef": {
                    "text": "That's what we first level do for me.",
                    "engine": "faster-whisper base.en (core/finish)",
                }
            }
        }
        r = self._run_caption(asr, pt=pt)
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(len(r["calls"]), 1)
        self.assertIsNone(r["calls"][0].get("transcript_in"))

    def test_matching_asr_keeps_original_word_timings(self):
        good_asr = {
            "language": "en",
            "segments": [{
                "start": 3.8, "end": 6.1, "text": "Um, will you press level three for me?",
                "words": [
                    {"word": "Um,", "start": 3.8, "end": 4.0},
                    {"word": "will", "start": 4.0, "end": 4.2},
                    {"word": "you", "start": 4.2, "end": 4.4},
                    {"word": "press", "start": 4.4, "end": 4.7},
                    {"word": "level", "start": 4.7, "end": 5.0},
                    {"word": "three", "start": 5.0, "end": 5.4},
                    {"word": "for", "start": 5.4, "end": 5.7},
                    {"word": "me?", "start": 5.7, "end": 6.1},
                ],
            }],
        }
        obs = {
            "records": {
                f"GRA-prepub_{RV}": {
                    "id": f"GRA-prepub_{RV}",
                    "context": {"ec_id": EC, "rv_id": RV},
                    "posts": [f"prepub_{RV}"],
                    "what_happened": "transcript-ok: Spoken audio matches source.",
                    "transcript": [{"start": 3.8, "end": 6.2, "text": "Um, will you press level three for me?"}],
                    "analyzed_at": "2026-12-07T17:33:59+00:00",
                    "analyzed_by": {"bot": "analyst"},
                }
            }
        }
        r = self._run_caption(good_asr, obs=obs)
        self.assertEqual(r["st"], "captioned")
        self.assertIsNone(r["log"]["rvs"][RV].get("caption_aligned_from"))
        self.assertEqual(len(r["calls"]), 2)
        self.assertTrue(r["calls"][0].get("no_burn"))
        self.assertFalse(r["calls"][1].get("no_burn"))
        self.assertEqual(r["tx_in"][0]["segments"][0]["words"][0]["start"], 3.8)
        self.assertEqual(r["tx_in"][0]["segments"][0]["words"][-1]["end"], 6.1)

    def test_no_speech_with_only_source_transcript_is_not_falsely_captioned(self):
        pt = {
            "sources": {
                "ig:C3k-sCLxxFc|deadbeef|hosted": {
                    "text": "- Um, will you pass Level 3 for me?",
                    "engine": "openai/whisper-large-v3 (OpenRouter)",
                }
            }
        }
        r = self._run_caption({"language": "en", "segments": []}, pt=pt)
        self.assertEqual(r["st"], "no_speech")
        r["rw"].attach_output.assert_not_called()

    def test_no_speech_vad_miss_with_analyst_prepub_uses_analyst_segments(self):
        obs = {
            "records": {
                f"GRA-prepub_{RV}": {
                    "id": f"GRA-prepub_{RV}",
                    "context": {"ec_id": EC, "rv_id": RV},
                    "posts": [f"prepub_{RV}"],
                    "what_happened": "transcript-ok: Spoken audio matches source.",
                    "transcript": [{"start": 3.8, "end": 6.2, "text": "Um, will you press level three for me?"}],
                    "analyzed_at": "2026-12-07T17:33:59+00:00",
                    "analyzed_by": {"bot": "analyst"},
                }
            }
        }
        r = self._run_caption({"language": "en", "segments": []}, obs=obs, raise_no_speech=True)
        self.assertEqual(r["st"], "captioned")
        self.assertEqual(len(r["tx_in"]), 1)
        wobjs = [w for s in r["tx_in"][0]["segments"] for w in s["words"]]
        self.assertEqual([w["word"] for w in wobjs], ["Um,", "will", "you", "press", "level", "three", "for", "me?"])
        self.assertGreaterEqual(wobjs[0]["start"], 3.8)
        self.assertLessEqual(wobjs[-1]["end"], 6.2)
        self.assertEqual(r["log"]["rvs"][RV].get("caption_aligned_from"), "analyst_prepub")
        r["rw"].attach_output.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
