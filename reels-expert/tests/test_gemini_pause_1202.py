"""gemini-pause-1202 (Vincent Dec 2 2026: "I just sdded please pause all gemini spend").
One owner switch stops every Gemini call of the Reels machine before it leaves the server (no Google call, no OpenRouter
fallback), and every caller sees the "no credit" answer it already handles (stop, wait, try again later).
 G1 with state/.gemini_paused: nothing is sent to Google or OpenRouter; the answer is 402 "paused by the owner"
 G2 without it: Google is asked as before
 G3 env GEMINI_PAUSED=1 pauses too (tests, one-off runs)
 G4 the render hold's card says Gemini is paused (not "no credit")
Temp folder; Google and OpenRouter are stubs (no network, no paid call).
Usage (repo root): .venv/bin/python -m unittest tests.test_gemini_pause_1202 -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="gemini-pause-"))
os.environ["GEMINI_ROUTE_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from clients import gemini_route as GR  # noqa: E402


class Pause(unittest.TestCase):
    def setUp(self):
        self.google, self.openrouter = [], []
        p1 = mock.patch.object(GR, "GOOGLE_POST", lambda m, k, pl, t: (self.google.append(m) or (200, {"candidates": []})))
        p2 = mock.patch.object(GR, "OR_POST", lambda *a, **k: self.openrouter.append(a) or (200, {}))
        p3 = mock.patch.object(GR, "PAUSE_FILE", TMP / ".gemini_paused")   # the route reads its state folder once per process
        p4 = mock.patch.object(GR, "TEST_LOG", TMP / "gemini_test_spend.jsonl")
        p5 = mock.patch.object(GR, "SPEND_LOG", TMP / "gemini_spend.jsonl")   # gemini-daycap-1202: never the live log
        for p in (p1, p2, p3, p4, p5):
            p.start()
            self.addCleanup(p.stop)
        (TMP / ".gemini_paused").unlink(missing_ok=True)
        os.environ.pop("GEMINI_PAUSED", None)

    def test_g1_paused_sends_nothing(self):
        (TMP / ".gemini_paused").write_text("paused by Vincent")
        r = GR.post("gemini-3.1-pro-preview", "k", {"contents": []})
        self.assertEqual(r.status_code, 402)
        self.assertFalse(r.ok)
        self.assertIn("paused by the owner", r.json()["error"]["message"])
        self.assertEqual((self.google, self.openrouter), ([], []))

    def test_g2_not_paused_asks_google(self):
        r = GR.post("gemini-3.1-flash-lite", "k", {"contents": []})
        self.assertTrue(r.ok)
        self.assertEqual(self.google, ["gemini-3.1-flash-lite"])

    def test_g3_env_pauses(self):
        os.environ["GEMINI_PAUSED"] = "1"
        try:
            self.assertEqual(GR.post("gemini-3.1-pro-preview", "k", {"contents": []}).status_code, 402)
            self.assertEqual(self.google, [])
        finally:
            os.environ.pop("GEMINI_PAUSED", None)

    def test_g4_render_hold_card_says_paused(self):
        import higgsfield_step as HS
        w = HS._plain_director_why("gemini-3.1-pro-preview: Gemini 402: Gemini paused by the owner (state/.gemini_paused)")
        self.assertIn("paused", w.lower())
        self.assertNotIn("top up", w.lower())


if __name__ == "__main__":
    unittest.main()
