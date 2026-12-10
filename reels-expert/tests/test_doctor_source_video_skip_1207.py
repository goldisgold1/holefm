"""Dec 7 fix: stop Doctor source_video_record & skipped oneoff:doctor-* re-wakes on Publisher.
Run: .venv/bin/python -m unittest tests.test_doctor_source_video_skip_1207
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="doc_sv_skip_"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP / "doc_state")
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
Path(os.environ["DOCTOR_STATE_DIR"]).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))

import doctor as DR  # noqa: E402
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


class DoctorSourceVideoTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="live_"))
        self.db = self.d / "queue.sqlite"
        con = sqlite3.connect(self.db)
        con.execute("create table jobs (job_id text, state text, result text, updated_at real, created_at real, payload text, archived_at real)")
        con.execute("create table handoffs (job_id text, ec_card text, rv_id text, status text, updated_at real)")
        con.execute("insert into handoffs values (?, ?, ?, ?, ?)",
                    ("job-20261022-stagea-rest-c7", "EC-DRAFT-8D8FEDD09C", "EC-DRAFT-8D8FEDD09C-RV1", "failed", 1796490493.0))
        con.execute("insert into handoffs values (?, ?, ?, ?, ?)",
                    ("job-20261204-camp0030-c5-eb50afb951-rv2", "EC-DRAFT-EB50AFB951", "EC-DRAFT-EB50AFB951-RV2", "attached", 1796400000.0))
        con.commit()
        con.close()
        old_wait = "2026-12-06T00:00:00Z"
        (self.d / "autopost.json").write_text(json.dumps({
            "at": "2026-12-07T11:56:00Z",
            "last": {
                "at": "2026-12-07T11:56:00Z",
                "waiting": [
                    {"ec_id": "EC-DRAFT-8D8FEDD09C", "rv_id": "EC-DRAFT-8D8FEDD09C-RV1", "reason": "source video rule",
                     "why": "R-SOURCE-VIDEO: no record that job (none) sent the source Reel video to Higgsfield"},
                    {"ec_id": "C5-PROD-20261029-EC03", "rv_id": "C5-PROD-20261029-EC03-RV1", "reason": "source video rule",
                     "why": "R-SOURCE-VIDEO: no record that job job-20261029-camp0016-ec03 sent the source Reel video"},
                    {"ec_id": "EC-DRAFT-EB50AFB951", "rv_id": "EC-DRAFT-EB50AFB951-RV2", "reason": "source video rule",
                     "why": "R-SOURCE-VIDEO: no record that job job-20261204-camp0030-c5-eb50afb951-rv2 sent the source Reel video"},
                    {"ec_id": "EC-DRAFT-3D17923EBE", "rv_id": "EC-DRAFT-3D17923EBE-RV1", "reason": "transcript check",
                     "why": "R-POST-GATE: transcript match 0.55 is under the 0.9 FLAG bar: it posts only after a newer Analyst pre-publish read whose note starts with \"transcript-ok\""},
                ],
            },
            "rvs": {
                "EC-DRAFT-8D8FEDD09C-RV1": {"waiting_at": old_wait},
                "C5-PROD-20261029-EC03-RV1": {"waiting_at": old_wait},
                "EC-DRAFT-EB50AFB951-RV2": {"waiting_at": old_wait},
                "EC-DRAFT-3D17923EBE-RV1": {"waiting_at": old_wait},
            },
        }), encoding="utf-8")
        (self.d / "reel_posts.json").write_text(json.dumps({
            "posts": [
                {"request_id": "grok-publisher-camp0015-20261029-8d8f-rv1", "rv_id": "EC-DRAFT-8D8FEDD09C-RV1", "status": "cancelled"},
                {"request_id": "autopost-C5-PROD-20261029-EC03-RV1", "rv_id": "C5-PROD-20261029-EC03-RV1", "status": "cancelled", "held_rule": "R-SOURCE-VIDEO"},
                {"request_id": "autopost-EC-DRAFT-3D17923EBE-RV1", "rv_id": "EC-DRAFT-3D17923EBE-RV1", "status": "cancelled", "held_rule": "R-POST-GATE"},
            ]
        }), encoding="utf-8")

    def test_collect_excludes_cancelled_posts_and_failed_handoffs(self):
        with mock.patch.object(DR, "LIVE", self.d), mock.patch.object(DR, "QUEUE_URI", f"file:{self.db}?mode=ro"):
            items = DR.collect(NOW)
        refs = [i["ref"] for i in items if i["source"] == "post"]
        self.assertNotIn("EC-DRAFT-8D8FEDD09C-RV1", refs)
        self.assertNotIn("C5-PROD-20261029-EC03-RV1", refs)
        self.assertIn("EC-DRAFT-EB50AFB951-RV2", refs)
        self.assertIn("EC-DRAFT-3D17923EBE-RV1", refs)

    def test_source_video_record_never_wakes_publisher(self):
        with mock.patch.object(DR, "LIVE", self.d), mock.patch.object(DR, "QUEUE_URI", f"file:{self.db}?mode=ro"):
            items = DR.collect(NOW)
        causes = DR.to_owners(DR.group(items, NOW))
        sv = [c for c in causes if c["id"] == "source_video_record"]
        self.assertEqual(len(sv), 1)
        self.assertEqual(sv[0]["owner"], "publisher")
        self.assertEqual(sv[0]["refs"], ["EC-DRAFT-EB50AFB951-RV2"])
        wakes, cards = [], []
        fns = {"now": NOW,
               "wake": lambda k, b, r, n: wakes.append((k, b, r)) or True,
               "card": lambda o, t, b, k: cards.append((o, t, k)) or True}
        DR.route(causes, {}, {}, fns, numbers={})
        self.assertFalse(any(b == "publisher" for _, b, _ in wakes), wakes)
        self.assertEqual(len(DR.red_list(causes, NOW)), len([c for c in causes if not c.get("cleared")]))


class WakeDoctorSkipRearmTest(unittest.TestCase):
    def test_skipped_doctor_oneoff_does_not_rearm(self):
        key = "oneoff:doctor-source_video_record-M1-2026-12-07"
        iid = WE.item_id(key)
        it = {
            "id": iid, "key": key, "bot": "publisher", "event": "oneoff_task", "kind": "oneoff",
            "ref": "EC-DRAFT-8D8FEDD09C-RV1", "state": "woken", "attempts": 1,
            "woken_at": (NOW - timedelta(hours=13)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "gone_means": "done",
        }
        store = {"items": {iid: it}, "wakes": {"W1": {"bot": "publisher", "item_ids": [iid]}}, "events": [], "bots": {}}

        class FakeLock:
            def __enter__(self): return store
            def __exit__(self, *a): return False

        with mock.patch.object(WD, "_locked", lambda: FakeLock()), mock.patch.object(WD, "_event", lambda *a, **k: None):
            WD.ack("W1", [iid], "skipped", "publisher", note="Doctor skipped: legacy Oct 22 card")

        self.assertEqual(it["state"], "skipped")
        self.assertIsNone(it.get("rearm_at"))

        # Even if rearm_at existed (e.g. pre-patch item), reconcile must NOT re-arm oneoff:doctor-* after skipped
        it["rearm_at"] = (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cands = [{"key": key, "bot": "publisher", "event": "oneoff_task", "kind": "oneoff",
                  "ref": "EC-DRAFT-8D8FEDD09C-RV1", "gone_means": "done", "note": "Doctor: 8 parked"}]
        WD.reconcile(store, cands, NOW, {"max_attempts": 5, "rearm_h": 12})
        self.assertEqual(it["state"], "skipped")

    def test_non_doctor_skipped_still_rearms(self):
        key = "k:non_doctor"
        iid = WE.item_id(key)
        it = {
            "id": iid, "key": key, "bot": "producer", "event": "reel_job_ready", "kind": "reel_job_ready",
            "ref": "EC1", "state": "skipped", "attempts": 1,
            "rearm_at": (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        store = {"items": {iid: it}, "wakes": {}, "events": [], "bots": {}}
        cands = [{"key": key, "bot": "producer", "event": "reel_job_ready", "kind": "reel_job_ready", "ref": "EC1"}]
        WD.reconcile(store, cands, NOW, {"max_attempts": 5, "rearm_h": 12})
        self.assertEqual(it["state"], "ready")


if __name__ == "__main__":
    unittest.main()
