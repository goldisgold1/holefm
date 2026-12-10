"""gemini-daycap-1202 (Vincent Dec 2 2026: "Yes" to Gemini for real Reels behind a $5-a-day cap).
Every production Google call is logged with its cost; once today's (UTC) production spend plus the fallback's reaches the cap,
nothing more is sent that day (402 DAILY_CAP, the answer callers already treat as no credit). Hand-started test runs keep
their own capped pass and never count against production. Run: python -m unittest tests.test_gemini_daycap_1202"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clients import gemini_route as GR  # noqa: E402

OK = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}],
      "usageMetadata": {"promptTokenCount": 100000, "candidatesTokenCount": 10000}}   # Pro: 0.2 + 0.12 = $0.32


class DayCap(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.saved = {k: getattr(GR, k) for k in ("PAUSE_FILE", "TEST_LOG", "SPEND_LOG", "LOG", "OFF_FILE", "GOOGLE_POST")}
        GR.PAUSE_FILE, GR.TEST_LOG, GR.SPEND_LOG = self.d / ".gemini_paused", self.d / "test.jsonl", self.d / "spend.jsonl"
        GR.LOG, GR.OFF_FILE = self.d / "fallback.jsonl", self.d / ".gemini_fallback_off"
        GR.OFF_FILE.write_text("")          # fallback off, as live
        self.calls = []

        def fake(model, key, payload, timeout):
            self.calls.append(model)
            return 200, json.loads(json.dumps(OK))
        GR.GOOGLE_POST = fake
        for k in ("GEMINI_PAUSED", "GEMINI_TEST_RUN", "GEMINI_TEST_CAP_USD", "GEMINI_DAY_CAP_USD"):
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(GR, k, v)
        for k in ("GEMINI_TEST_RUN", "GEMINI_DAY_CAP_USD"):
            os.environ.pop(k, None)
        shutil.rmtree(self.d, ignore_errors=True)

    def rows(self, p):
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_call_under_cap_is_sent_and_logged_with_cost(self):
        r = GR.post("gemini-3.1-pro-preview", "k", {"contents": []})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.calls, ["gemini-3.1-pro-preview"])
        rows = self.rows(GR.SPEND_LOG)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["cost_usd"], 0.32, places=4)

    def test_over_cap_nothing_is_sent(self):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        GR.SPEND_LOG.write_text(json.dumps({"at": now, "model": "m", "status": 200, "cost_usd": 5.0}) + "\n")
        r = GR.post("gemini-3.1-pro-preview", "k", {"contents": []})
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.json()["error"]["status"], "DAILY_CAP")
        self.assertEqual(self.calls, [])

    def test_yesterday_does_not_count(self):
        y = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        GR.SPEND_LOG.write_text(json.dumps({"at": y, "model": "m", "status": 200, "cost_usd": 50.0}) + "\n")
        self.assertEqual(GR.post("gemini-3.1-pro-preview", "k", {"contents": []}).status_code, 200)

    def test_cap_is_five_dollars(self):
        self.assertEqual(GR.prod_cap(), 5.0)

    def test_test_run_keeps_its_own_cap_and_is_not_counted(self):
        os.environ["GEMINI_TEST_RUN"] = "t1"
        GR.post("gemini-3.1-pro-preview", "k", {"contents": []})
        self.assertEqual(self.rows(GR.SPEND_LOG), [])
        self.assertEqual(len(self.rows(GR.TEST_LOG)), 1)

    def test_pause_still_stops_everything(self):
        GR.PAUSE_FILE.write_text("paused")
        r = GR.post("gemini-3.1-pro-preview", "k", {"contents": []})
        self.assertEqual(r.status_code, 402)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
