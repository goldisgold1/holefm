"""lights2-1202 C-LH40: provider_health.gemini() never reads our own refusals (the owner's pause, the daily cap) as a credit failure;
while the pause is on it says "paused". A real credit 402 after the last success is still "failing". Temp state only.
Run: .venv/bin/python -m unittest tests.test_lights2_ph_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
D = Path(tempfile.mkdtemp(prefix="ph-lights2-"))
os.environ["PROVIDER_HEALTH_STATE_DIR"] = str(D)
import provider_health as PH  # noqa: E402

NOW = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)
PAUSE = "RuntimeError: Gemini 402: Gemini paused by the owner (state/.gemini_paused): nothing was sent"
CAP = "RuntimeError: Gemini 402: Gemini daily cap $5.00 reached (spent $5.0100 today, UTC): nothing was sent; it resumes at 00:00 UTC"
CREDIT = "RuntimeError: Gemini 402: Your prepayment credits are depleted"


def iso(h):
    return (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def labels(**rows):
    (D / "reel_labels.json").write_text(json.dumps({"labels": rows}))
    PH._cache.clear()


class Gemini(unittest.TestCase):
    def tearDown(self):
        (D / ".gemini_paused").unlink(missing_ok=True)
        os.environ.pop("GEMINI_PAUSED", None)

    def test_pause_refusals_after_a_success_are_not_failing(self):
        labels(a={"at": iso(10), "model": "gemini-2.5-flash"}, b={"at": iso(2), "error": PAUSE}, c={"at": iso(1), "error": PAUSE})
        r = PH.gemini(NOW)
        self.assertEqual(r["state"], "working", r)
        self.assertEqual(r["evidence"]["own_refusals"], 2)

    def test_daily_cap_refusal_is_not_failing(self):
        labels(a={"at": iso(10), "model": "gemini-2.5-flash"}, b={"at": iso(1), "error": CAP})
        self.assertEqual(PH.gemini(NOW)["state"], "working")

    def test_real_credit_402_is_still_failing(self):
        labels(a={"at": iso(10), "model": "gemini-2.5-flash"}, b={"at": iso(1), "error": CREDIT}, c={"at": iso(0.5), "error": PAUSE})
        self.assertEqual(PH.gemini(NOW)["state"], "failing")

    def test_while_paused_the_state_is_paused(self):
        labels(a={"at": iso(10), "model": "gemini-2.5-flash"}, b={"at": iso(1), "error": PAUSE})
        (D / ".gemini_paused").write_text("x")
        r = PH.gemini(NOW)
        self.assertEqual(r["state"], "paused", r)


if __name__ == "__main__":
    unittest.main()
