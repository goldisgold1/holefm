"""gemini-test-pass-1202 (Vincent Dec 2 2026, after the pause: "Dont fuckin depelte it / Only for testing").
While Gemini is paused, ONLY a test started by hand with a named run id (env GEMINI_TEST_RUN) may call Google, under a hard dollar cap
(env GEMINI_TEST_CAP_USD, default 2.50); every call is logged with its cost in state/gemini_test_spend.jsonl; never the OpenRouter
fallback. Timers and bots never set the run id, so they stay paused.
 T1 a named test run reaches Google and logs its cost at the model's price (Pro $2/$12, Flash-Lite $0.25/$1.50 per 1M tokens)
 T2 the cap stops the run before the next call once it is reached
 T3 a test run never falls back to OpenRouter
 T4 without a run id everything stays paused
Temp folder; Google and OpenRouter are stubs (no network, no paid call).
Usage (repo root): .venv/bin/python -m unittest tests.test_gemini_test_pass_1202 -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="gemini-testpass-"))
os.environ["GEMINI_ROUTE_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from clients import gemini_route as GR  # noqa: E402

USAGE = {"promptTokenCount": 10000, "candidatesTokenCount": 500, "thoughtsTokenCount": 500}


class TestPass(unittest.TestCase):
    def setUp(self):
        self.google, self.openrouter, self.status = [], [], 200
        p1 = mock.patch.object(GR, "GOOGLE_POST", lambda m, k, pl, t: (self.google.append(m) or (self.status, {"usageMetadata": USAGE})))
        p2 = mock.patch.object(GR, "OR_POST", lambda *a, **k: self.openrouter.append(a) or (200, {}))
        p3 = mock.patch.object(GR, "PAUSE_FILE", TMP / ".gemini_paused")   # the route reads its state folder once per process
        p4 = mock.patch.object(GR, "TEST_LOG", TMP / "gemini_test_spend.jsonl")
        p5 = mock.patch.object(GR, "SPEND_LOG", TMP / "gemini_spend.jsonl")   # gemini-daycap-1202: never the live log
        for p in (p1, p2, p3, p4, p5):
            p.start()
            self.addCleanup(p.stop)
        (TMP / ".gemini_paused").write_text("paused")
        (TMP / "gemini_test_spend.jsonl").unlink(missing_ok=True)
        for k in ("GEMINI_TEST_RUN", "GEMINI_TEST_CAP_USD", "GEMINI_PAUSED"):
            os.environ.pop(k, None)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("GEMINI_TEST_RUN", "GEMINI_TEST_CAP_USD")])

    def log(self):
        p = TMP / "gemini_test_spend.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_t1_named_run_reaches_google_and_logs_cost(self):
        os.environ["GEMINI_TEST_RUN"] = "sample-pro"
        self.assertTrue(GR.post("gemini-3.1-pro-preview", "k", {}).ok)
        self.assertTrue(GR.post("gemini-3.1-flash-lite", "k", {}).ok)
        self.assertEqual(self.google, ["gemini-3.1-pro-preview", "gemini-3.1-flash-lite"])
        rows = self.log()
        self.assertEqual([r["run"] for r in rows], ["sample-pro", "sample-pro"])
        self.assertAlmostEqual(rows[0]["cost_usd"], 0.032, places=6)   # 10,000 x $2 + 1,000 x $12, per 1M
        self.assertAlmostEqual(rows[1]["cost_usd"], 0.004, places=6)   # 10,000 x $0.25 + 1,000 x $1.50, per 1M

    def test_t2_cap_stops_before_the_next_call(self):
        os.environ.update({"GEMINI_TEST_RUN": "capped", "GEMINI_TEST_CAP_USD": "0.05"})
        GR.post("gemini-3.1-pro-preview", "k", {})
        GR.post("gemini-3.1-pro-preview", "k", {})
        r = GR.post("gemini-3.1-pro-preview", "k", {})
        self.assertEqual(len(self.google), 2)
        self.assertEqual(r.status_code, 402)
        self.assertIn("cap", r.json()["error"]["message"])

    def test_t3_never_falls_back(self):
        os.environ["GEMINI_TEST_RUN"] = "no-fallback"
        self.status = 429
        r = GR.post("gemini-3.1-pro-preview", "k", {})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(self.openrouter, [])
        self.assertEqual(self.log()[0]["cost_usd"], 0)

    def test_t4_no_run_id_stays_paused(self):
        self.assertEqual(GR.post("gemini-3.1-pro-preview", "k", {}).status_code, 402)
        self.assertEqual(self.google, [])


if __name__ == "__main__":
    unittest.main()
