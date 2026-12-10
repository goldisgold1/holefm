"""core/asr_hosted: hosted speech-to-text with a local fallback. Runs in a temp folder, never calls the network."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))


class AsrHosted(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        os.environ["ASR_STATE_DIR"] = self.td.name
        os.environ["ASR_ENV_FILE"] = str(Path(self.td.name) / ".env")
        os.environ.pop("OPENROUTER_API_KEY", None)
        import asr_hosted
        self.A = importlib.reload(asr_hosted)
        self.A.AUDIO_HOOK = lambda p: (b"x" * 500, 15.0)
        self.A.LOCAL_HOOK = lambda p: "local words"
        self.calls = []

    def tearDown(self):
        self.td.cleanup()

    def _key(self):
        Path(os.environ["ASR_ENV_FILE"]).write_text("OTHER=1\nOPENROUTER_API_KEY=test-key\n")

    def _rows(self):
        return [json.loads(x) for x in self.A.LOG.read_text().splitlines()]

    def _ok(self, url, headers, body, timeout):
        self.calls.append((url, headers, body))
        return 200, {"text": " bra or no bra "}

    def test_hosted_ok_returns_text_cost_and_logs(self):
        self._key()
        self.A.TRANSPORT = self._ok
        r = self.A.transcribe("/x/reel.mp4", purpose="t")
        self.assertEqual(r["text"], "bra or no bra")
        self.assertTrue(r["hosted"])
        self.assertAlmostEqual(r["cost_usd"], 15 * self.A.USD_PER_SECOND, places=6)
        url, headers, body = self.calls[0]
        self.assertEqual(body["model"], "openai/whisper-large-v3")
        self.assertEqual(body["input_audio"]["format"], "flac")
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertNotIn("language", body)          # no forced English: the model detects the language
        row = self._rows()[-1]
        self.assertTrue(row["hosted"])
        self.assertNotIn("test-key", json.dumps(row))

    def test_no_key_falls_back_local_and_says_why(self):
        self.A.TRANSPORT = self._ok
        r = self.A.transcribe("/x/reel.mp4")
        self.assertEqual((r["text"], r["hosted"]), ("local words", False))
        self.assertIn("no OpenRouter key", r["why_local"])
        self.assertEqual(self.calls, [])
        self.assertIn("no OpenRouter key", self._rows()[-1]["why_local"])

    def test_http_error_falls_back_local(self):
        self._key()
        self.A.TRANSPORT = lambda *a: (402, {"error": {"message": "Insufficient credits"}})
        r = self.A.transcribe("/x/reel.mp4")
        self.assertFalse(r["hosted"])
        self.assertEqual(r["text"], "local words")
        self.assertIn("402", r["why_local"])
        self.assertIn("Insufficient credits", r["why_local"])

    def test_transport_exception_falls_back_local(self):
        self._key()

        def boom(*a):
            raise TimeoutError("timed out")
        self.A.TRANSPORT = boom
        r = self.A.transcribe("/x/reel.mp4")
        self.assertFalse(r["hosted"])
        self.assertIn("TimeoutError", r["why_local"])

    def test_retries_once_on_429_then_ok(self):
        self._key()
        seq = [(429, {}), (200, {"text": "hi there"})]
        self.A.time.sleep = lambda s: None
        self.A.TRANSPORT = lambda *a: seq.pop(0)
        r = self.A.transcribe("/x/reel.mp4")
        self.assertTrue(r["hosted"])
        self.assertEqual(seq, [])

    def test_daily_cap_switches_to_local(self):
        self._key()
        self.A.TRANSPORT = self._ok
        self.A.DAY_CAP_USD = 15 * self.A.USD_PER_SECOND * 1.5    # reached after two calls
        self.assertTrue(self.A.transcribe("/x/a.mp4")["hosted"])
        self.assertTrue(self.A.transcribe("/x/b.mp4")["hosted"])
        r = self.A.transcribe("/x/c.mp4")
        self.assertFalse(r["hosted"])
        self.assertIn("daily cap", r["why_local"])
        self.assertEqual(len(self.calls), 2)

    def test_silent_clip_sends_nothing_and_costs_nothing(self):
        self._key()
        self.A.TRANSPORT = self._ok
        self.A.AUDIO_HOOK = lambda p: (b"", 0.0)
        r = self.A.transcribe("/x/reel.mp4")
        self.assertEqual((r["text"], r["hosted"], r["cost_usd"]), ("", True, 0.0))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
