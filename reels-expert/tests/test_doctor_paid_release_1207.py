"""Regression tests for spurious doctor-release-paid_service wakes from historical answer_causes().

1. Historical state="failed"/"skipped" wakes in answer_causes() with recheck (e.g. paid_service,
   credits_floor) must NOT emit doctor-release-* when probes[recheck] is True (no live parked work).
2. Historical paid_service in answer_causes() when paid_ok is False still stays uncleared for Vincent.
3. Live parked/held item in group() with paid_service DOES emit doctor-release-paid_service once when paid_ok is True.
4. merge_answers() deduplicates refs and does not invent holders from answer_causes() when live holders is empty.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
TMP = Path(tempfile.mkdtemp(prefix="doc-paidrel-"))
_saved = os.environ.get("DOCTOR_STATE_DIR")
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
try:
    spec = importlib.util.spec_from_file_location("dr_paidrel", REPO / "core" / "doctor.py")
    DR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(DR)
finally:
    if _saved is None:
        os.environ.pop("DOCTOR_STATE_DIR", None)
    else:
        os.environ["DOCTOR_STATE_DIR"] = _saved

NOW = datetime(2026, 12, 7, 17, 15, tzinfo=timezone.utc)


def _iso(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fns(log: list) -> dict:
    return {
        "wake": lambda key, bot, ref, note: log.append(("wake", key, bot, ref, note)) or True,
        "card": lambda owner, title, body, key: log.append(("card", owner, title, key)) or True,
        "now": NOW,
    }


class DoctorPaidReleaseTest(unittest.TestCase):
    def test_historical_failed_answer_does_not_emit_doctor_release(self):
        wi = {
            "items": {
                "wi_d323913efca8b3": {
                    "id": "wi_d323913efca8b3",
                    "key": "tracker:expense_feed:chief:esc:2026-11-26:r6",
                    "bot": "chief",
                    "state": "failed",
                    "last_ack": {
                        "at": _iso(157),
                        "state": "skipped",
                        "note": "Vincent already has the asks (Zernio pay, Gemini/WaveSpeed top-up)",
                    },
                },
                "wi_c30eb60b8ed4b4": {
                    "id": "wi_c30eb60b8ed4b4",
                    "key": "tracker:zernio:publisher:2026-12-01",
                    "bot": "publisher",
                    "state": "failed",
                    "last_ack": {
                        "at": _iso(148),
                        "state": "failed",
                        "note": "HTTP 402 PAYMENT_REQUIRED (account paused)",
                    },
                },
            }
        }
        ans, summ = DR.answer_causes(wi, NOW, ())
        causes = DR.merge_answers([], ans, summ)
        self.assertEqual([c["id"] for c in causes], ["paid_service"])
        log, sent = [], {}
        acts = DR.route(causes, {"paid_ok": True, "paid_paused": []}, sent, _fns(log))
        self.assertEqual(acts, [], log)
        self.assertEqual(log, [])
        self.assertTrue(causes[0]["cleared"])
        self.assertEqual(DR.texts_for("Vincent", causes, NOW), [])

    def test_historical_failed_answer_when_service_still_paused_stays_uncleared(self):
        wi = {
            "items": {
                "wi_c30eb60b8ed4b4": {
                    "id": "wi_c30eb60b8ed4b4",
                    "key": "tracker:zernio:publisher:2026-12-01",
                    "bot": "publisher",
                    "state": "failed",
                    "last_ack": {
                        "at": _iso(5),
                        "state": "failed",
                        "note": "HTTP 402 PAYMENT_REQUIRED (account paused)",
                    },
                }
            }
        }
        ans, summ = DR.answer_causes(wi, NOW, ())
        causes = DR.merge_answers([], ans, summ)
        log = []
        DR.route(causes, {"paid_ok": False, "paid_paused": ["zernio"]}, {}, _fns(log))
        self.assertFalse(causes[0]["cleared"])
        self.assertEqual(len(DR.texts_for("Vincent", causes, NOW)), 1)
        self.assertEqual(log, [])

    def test_live_parked_item_still_emits_doctor_release_when_cleared(self):
        live = [{"source": "ask", "ref": "chief:stuck:live", "bot": "publisher", "age_h": 6,
                 "text": "Nothing posted. Zernio is paused for payment (HTTP 402)", "model": "M1"}]
        causes = DR.group(live, NOW)
        log = []
        acts = DR.route(causes, {"paid_ok": True, "paid_paused": []}, {}, _fns(log))
        self.assertEqual(len(acts), 1)
        self.assertIn("doctor-release-paid_service-", acts[0]["key"])
        self.assertEqual(log[0][0], "wake")
        self.assertEqual(log[0][2], "publisher")

    def test_merge_answers_deduplicates_refs_and_keeps_live_holders_only(self):
        live_no_bot = {
            "id": "paid_service", "station": "plan", "owner": "Vincent", "recheck": "paid_ok", "label": "paid service paused",
            "model": "M1", "n": 1, "oldest_h": 5, "refs": ["ref_1", "ref_2"], "holders": [],
        }
        ans = [{
            "id": "paid_service", "station": "plan", "owner": "Vincent", "recheck": "paid_ok", "label": "paid service paused",
            "model": "M1", "n": 2, "oldest_h": 20, "refs": ["ref_2", "ref_3", "ref_1"],
            "holders": ["chief"], "answer": True,
        }]
        out = DR.merge_answers([live_no_bot], ans, None)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["refs"], ["ref_1", "ref_2", "ref_3"])
        self.assertEqual(out[0]["holders"], [])
        self.assertFalse(out[0].get("answer"))

        live_with_bot = {
            "id": "paid_service", "station": "plan", "owner": "Vincent", "recheck": "paid_ok", "label": "paid service paused",
            "model": "M1", "n": 1, "oldest_h": 5, "refs": ["ref_1"], "holders": ["publisher"],
        }
        out2 = DR.merge_answers([live_with_bot], ans, None)
        self.assertEqual(out2[0]["holders"], ["publisher", "chief"])
        log = []
        acts = DR.route(out2, {"paid_ok": True, "paid_paused": []}, {}, _fns(log))
        self.assertEqual(len(acts), 1)
        self.assertEqual(log[0][2], "publisher")


if __name__ == "__main__":
    unittest.main()
