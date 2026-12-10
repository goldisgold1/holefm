"""Coder 2026-12-06 (COS probes R13, A1, M5, F2): break-tests against temp state snapshots only."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_CORE = os.environ.get("TEST_CORE_DIR")
sys.path[:0] = ([_CORE] if _CORE else []) + [str(ROOT), str(ROOT / "core")]
import system_map as SM  # noqa: E402


def iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestSystemMapCos1206(unittest.TestCase):
    def test_r13_accepts_worker_checked_rejects_unchecked(self):
        class C:
            def __init__(self, recs):
                self._recs = recs
            def j(self, name):
                return {"records": self._recs}

        t = "2026-12-05T10:00:00Z"
        r_ok = SM.r13(C({
            "1": {"ec_id": "EC-W1", "prompt": "x NO CAPTIONS", "prompt_source": "worker (checked)", "prepared_at": t},
            "2": {"ec_id": "EC-S1", "prompt": "x NO CAPTIONS", "prompt_source": "server v3", "prepared_at": t},
        }))
        self.assertEqual(r_ok["status"], "working", r_ok)

        r_bad = SM.r13(C({
            "1": {"ec_id": "EC-BAD", "prompt": "x NO CAPTIONS", "prompt_source": "worker", "prepared_at": t},
        }))
        self.assertEqual(r_bad["status"], "broken", r_bad)
        self.assertIn("EC-BAD", r_bad["text"])

    def test_f2_stopped_bot_not_broken(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            (st / "wake_items.json").write_text(json.dumps({
                "items": {"wi_1": {"bot": "growth", "event": "growth_funnel_check", "key": "funnel:1", "woken_at": iso(96)}}
            }))
            (st / "push_config.json").write_text(json.dumps({
                "stopped_bots": {"growth": {"by": "Vincent", "at": "2026-11-08", "words": "stop"}}
            }))
            with mock.patch.object(SM, "STATE", st):
                ran = SM._ran(SM.Ctx(), "F2")
            self.assertIsNot(ran["ok"], False, ran)
            self.assertIn("stopped by Vincent", ran["text"])

    def test_a1_includes_phone_read_due(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            (st / "wake_items.json").write_text(json.dumps({
                "items": {"wi_p": {"bot": "analyst", "event": "phone_read_due", "key": "phone_read:1",
                                   "woken_at": iso(8), "last_ack": {"at": iso(8)}}}
            }))
            (st / "push_config.json").write_text(json.dumps({"stopped_bots": {}}))
            with mock.patch.object(SM, "STATE", st):
                C = SM.Ctx()
                with mock.patch.object(C, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=10), "success")):
                    ran = SM._ran(C, "A1")
            self.assertTrue(ran["ok"], ran)

    def test_m5_counts_unjudged_only_and_uses_batch_readers_probe(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            (st / "source_video_fit.json").write_text(json.dumps({
                "records": {"ABC123": {"content_id": "ig:ABC123", "judged_at": iso(40)}}
            }))
            (st / "source_filter_queue.json").write_text(json.dumps({
                "items": [{"content_id": "ig:ABC123", "status": "pending"}]
            }))
            (st / "rules_of_record.json").write_text(json.dumps({
                "rules": [{"id": "R-BATCH-READERS", "value": None}]
            }))
            (st / "wake_items.json").write_text(json.dumps({
                "items": {"wi_b": {"bot": "analyst", "event": "oneoff_task", "key": "oneoff:pattern-2026-W48-p1",
                                   "woken_at": iso(140), "last_ack": {"at": iso(140)}}}
            }))
            (st / "push_config.json").write_text(json.dumps({"stopped_bots": {}}))
            with mock.patch.object(SM, "STATE", st):
                C = SM.Ctx()
                res = SM.m5(C)
                self.assertEqual(res["status"], "working", res)
                self.assertIn("0 waiting", res["text"])
                with mock.patch.object(C, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=15), "success")):
                    ran = SM._ran(C, "M5")
            self.assertTrue(ran["ok"], ran)


if __name__ == "__main__":
    unittest.main()
