"""Dec 7 fix: stop daily impossible Doctor/Analyst wake loop on retired cluster:carousel:* items.

Tests:
1. doctor.collect() skips stuck_watch asks with kind == "bot answered failed" (handled by answer_causes),
   while keeping real parked asks ("taken, nothing since").
2. positioning_values.needs_second_read() / wake_rows() skips retired second_reads and skips
   cluster:carousel:* when label_clusters._vt_mode() == "verticals" (preserving non-carousel cluster:*).
3. wake_dispatch.ack() + reconcile() never set rearm_at or re-arm oneoff:doctor-* items after failed
   (matching skipped), while preserving normal failed re-arm for non-doctor items.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import doctor as DR  # noqa: E402
import positioning_codebook as PC  # noqa: E402
import positioning_values as PV  # noqa: E402
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

NOW = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)


class DoctorFailedSkipTests(unittest.TestCase):
    def test_collect_skips_bot_answered_failed_keeps_parked(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "stuck_watch.json").write_text(json.dumps({
                "asks": [
                    {
                        "bot": "analyst",
                        "key": "debook:second:cluster:carousel:bikini_angles:cluster",
                        "kind": "bot answered failed",
                        "age_h": 272,
                        "note": "Nothing saved. The 10 posts have no slides, transcripts or reel_facts on the server",
                    },
                    {
                        "bot": "analyst",
                        "key": "oneoff:postgate-EC-DRAFT-111-RV1-read",
                        "kind": "taken, nothing since",
                        "age_h": 20,
                        "note": "reading now",
                    },
                ]
            }), encoding="utf-8")
            (d / "wake_items.json").write_text(json.dumps({"bots": {}, "items": {}}), encoding="utf-8")
            (d / "wake_config.json").write_text(json.dumps({"caps": {}}), encoding="utf-8")
            (d / "autopost.json").write_text("{}", encoding="utf-8")
            (d / "reel_posts.json").write_text("{}", encoding="utf-8")
            mdb = d / "missing.db"
            quri = f"file:{mdb}?mode=ro"
            with mock.patch.object(DR, "LIVE", d), mock.patch.object(DR, "QUEUE_URI", quri):
                items = DR.collect(NOW)
            refs = [i["ref"] for i in items if i["source"] == "ask"]
            self.assertNotIn("debook:second:cluster:carousel:bikini_angles:cluster", refs)
            self.assertIn("oneoff:postgate-EC-DRAFT-111-RV1-read", refs)


class PositioningValuesCarouselRetiredTests(unittest.TestCase):
    def test_needs_second_read_skips_retired_and_verticals_carousel(self):
        store = {
            "proposals": {},
            "second_reads": {
                "cluster:carousel:bikini_angles": {
                    "request": {"codes": ["DeRkrd8ETGn"], "handles": ["abbykbae"], "dna": {}},
                    "by": "label-clusters",
                },
                "cluster:carousel:already_retired": {
                    "request": {"codes": ["DeMzQjoEYLx"], "handles": ["mimi_lyn26"], "dna": {}},
                    "by": "label-clusters",
                    "retired": {"at": "2026-12-07T13:00:00Z", "why": "verticals mode"},
                },
                "cluster:gym_question": {
                    "request": {"codes": ["Dg111111111"], "handles": ["creator1"], "dna": {}},
                    "by": "label-clusters",
                },
            },
        }
        book = PC.load()
        with mock.patch("label_clusters._vt_mode", return_value="verticals"):
            ids_v = [x["id"] for x in PV.needs_second_read(store, book)]
        self.assertEqual(ids_v, ["cluster:gym_question"])

        with mock.patch("label_clusters._vt_mode", return_value=None):
            ids_legacy = [x["id"] for x in PV.needs_second_read(store, book)]
        self.assertEqual(ids_legacy, ["cluster:carousel:bikini_angles", "cluster:gym_question"])


class WakeDispatchDoctorFailedTests(unittest.TestCase):
    def test_failed_doctor_oneoff_does_not_rearm(self):
        key = "oneoff:doctor-parked:analyst-M1-2026-12-07"
        iid = WE.item_id(key)
        it = {
            "id": iid, "key": key, "bot": "analyst", "event": "oneoff_task", "kind": "oneoff",
            "ref": "codebook:second:cluster:carousel:bikini_angles:cluster",
            "state": "woken", "attempts": 1,
            "woken_at": (NOW - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "gone_means": "done",
        }
        store = {"items": {iid: it}, "wakes": {"W1": {"bot": "analyst", "item_ids": [iid]}}, "events": [], "bots": {}}

        class FakeLock:
            def __enter__(self): return store
            def __exit__(self, *a): return False

        with mock.patch.object(WD, "_locked", lambda: FakeLock()), mock.patch.object(WD, "_event", lambda *a, **k: None):
            WD.ack("W1", [iid], "failed", "analyst", note="Nothing saved: no slides or pack")

        self.assertEqual(it["state"], "failed")
        self.assertIsNone(it.get("rearm_at"))

        it["rearm_at"] = (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cands = [{"key": key, "bot": "analyst", "event": "oneoff_task", "kind": "oneoff",
                  "ref": "codebook:second:cluster:carousel:bikini_angles:cluster", "gone_means": "done", "note": "Doctor: 10 parked"}]
        WD.reconcile(store, cands, NOW, {"max_attempts": 5, "rearm_h": 12})
        self.assertEqual(it["state"], "failed")

    def test_non_doctor_failed_still_rearms(self):
        key = "oneoff:some-other-task"
        iid = WE.item_id(key)
        it = {
            "id": iid, "key": key, "bot": "analyst", "event": "oneoff_task", "kind": "oneoff",
            "ref": "X1", "state": "failed", "attempts": 1,
            "rearm_at": (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        store = {"items": {iid: it}, "wakes": {}, "events": [], "bots": {}}
        cands = [{"key": key, "bot": "analyst", "event": "oneoff_task", "kind": "oneoff", "ref": "X1"}]
        WD.reconcile(store, cands, NOW, {"max_attempts": 5, "rearm_h": 12})
        self.assertEqual(it["state"], "ready")


if __name__ == "__main__":
    unittest.main()
