"""asr-1201: the word check reads both clips with ONE engine (hosted large model, or local when it fails). Temp folder only."""
import importlib
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))


class PrepubHosted(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        t = Path(self.td.name)
        os.environ["PT_STATE_DIR"] = os.environ["ASR_STATE_DIR"] = str(t)
        os.environ["ASR_ENV_FILE"] = str(t / ".env")
        (t / ".env").write_text("OPENROUTER_API_KEY=test-key\n")
        os.environ.pop("OPENROUTER_API_KEY", None)
        import asr_hosted
        import prepub_transcript
        self.A = importlib.reload(asr_hosted)
        self.PT = importlib.reload(prepub_transcript)
        self.rv, self.src = t / "rv.mp4", t / "src.mp4"
        self.rv.write_bytes(b"rv")
        self.src.write_bytes(b"src")
        self.A.AUDIO_HOOK = lambda p: (Path(p).name.encode() * 200, 15.0)
        self.local_calls = []
        self.A.LOCAL_HOOK = lambda p: (self.local_calls.append(Path(p).name), "hi you must be my new neibor")[1]
        fake = types.ModuleType("reel_post")
        fake._local_file = lambda out: (self.rv, False)
        self.mods = mock.patch.dict(sys.modules, {"reel_post": fake})
        self.mods.start()
        self.sf = mock.patch.object(self.PT, "source_file", lambda sid: self.src)
        self.sf.start()
        self.c = {"ec_id": "EC1", "output": "/x/rv.mp4", "source_id": "ig:AAA"}

    def tearDown(self):
        self.sf.stop()
        self.mods.stop()
        self.td.cleanup()

    def test_both_hosted_engine_named_and_cache_is_per_engine(self):
        self.A.TRANSPORT = lambda *a: (200, {"text": "Hi, you must be my new neighbor."})
        d = {"sources": {}}
        r = self.PT.check_one(self.c, d)
        self.assertEqual(r["verdict"], "match")
        self.assertIn("whisper-large-v3", r["engine"])
        self.assertEqual(self.local_calls, [])
        (key,) = d["sources"]
        self.assertTrue(key.endswith("|hosted"), key)

    def test_old_engine_source_text_is_not_reused_for_a_hosted_read(self):
        self.A.TRANSPORT = lambda *a: (200, {"text": "Hi, you must be my new neighbor."})
        old_key = f"ig:AAA|{self.PT._sha(self.src)}"
        d = {"sources": {old_key: {"text": "hi you must be my new neibor totally different old words", "path": "x", "at": "x"}}}
        r = self.PT.check_one(self.c, d)
        self.assertEqual(r["verdict"], "match")           # compared with the hosted source text, not the cached old one
        self.assertEqual(len(d["sources"]), 2)

    def test_hosted_down_reads_both_clips_locally(self):
        self.A.TRANSPORT = lambda *a: (402, {"error": {"message": "Insufficient credits"}})
        d = {"sources": {}}
        r = self.PT.check_one(self.c, d)
        self.assertEqual(r["verdict"], "match")
        self.assertEqual(r["engine"], self.PT.LOCAL_ENGINE)
        self.assertEqual(sorted(self.local_calls), ["rv.mp4", "rv.mp4", "src.mp4"])   # launch1202 A04: the Reel is read twice
        (key,) = d["sources"]
        self.assertFalse(key.endswith("|hosted"))

    def test_service_failing_between_the_two_reads_is_not_checked(self):
        seq = [(200, {"text": "Hi, you must be my new neighbor."}), (500, {}), (500, {})]
        self.A.time.sleep = lambda s: None
        self.A.TRANSPORT = lambda *a: seq.pop(0)
        d = {"sources": {}}
        r = self.PT.check_one(self.c, d)
        self.assertEqual(r["verdict"], "not_checked")
        self.assertIn("speech service", r["reason"])
        self.assertEqual(d["sources"], {})                # a mixed pair is never cached or compared

    def test_hook_path_unchanged_for_older_tests(self):
        self.PT.TRANSCRIBE_HOOK = lambda p: "one two three four"
        d = {"sources": {}}
        r = self.PT.check_one(self.c, d)
        self.assertEqual(r["verdict"], "match")
        (key,) = d["sources"]
        self.assertEqual(key, f"ig:AAA|{self.PT._sha(self.src)}")
        self.PT.TRANSCRIBE_HOOK = None


if __name__ == "__main__":
    unittest.main()
