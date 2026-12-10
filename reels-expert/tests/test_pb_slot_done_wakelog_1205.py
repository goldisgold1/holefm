"""Tests for:
1) production_batches._slots() using surplus completed units when good[:total] contains a non-done unit (Kind 5 fix),
2) wake_dispatch.wake_log() surfacing acked/woken/ready items ahead of failed/skipped/held items in ops_summary(view=wakes),
3) stuck_watch.batch_slot_mismatch() cross-check catching Kind 5 batch-done vs slot/wake_item mismatch.
"""
import contextlib
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="slotdone-"))
os.environ["SW_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))

import production_batches as PB  # noqa: E402
import stuck_watch as SW  # noqa: E402
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 12, 5, 17, 30, tzinfo=timezone.utc)


def _snap_with_surplus(n_completed_before_blocked=7, n_completed_after_blocked=16):
    # Thu Dec 3 00:00Z -> Mon Dec 7 00:00Z batch window
    cs, _ = PB.window(NOW)
    jobs = []
    idx = 0
    for _ in range(n_completed_before_blocked):
        idx += 1
        t = (cs + timedelta(hours=idx)).timestamp()
        jobs.append({
            "job_id": f"job-ok-{idx}",
            "state": "completed",
            "outcome": "complete",
            "account": "@scarlett.isz.rose",
            "cluster": "C5",
            "created_at": t,
            "updated_at": t + 60,
            "ec_ids": [f"EC-{idx:02d}"],
            "rv_ids": [f"EC-{idx:02d}-RV1"],
        })
    # Blocked job at slot 8 (index 7)
    idx += 1
    t_blk = (cs + timedelta(hours=idx)).timestamp()
    jobs.append({
        "job_id": "job-blocked-8",
        "state": "blocked",
        "outcome": None,
        "account": "@scarlett.isz.rose",
        "cluster": "C5",
        "created_at": t_blk,
        "updated_at": t_blk + 60,
        "ec_ids": ["EC-BLK"],
        "rv_ids": ["EC-BLK-RV1"],
    })
    for _ in range(n_completed_after_blocked):
        idx += 1
        t = (cs + timedelta(hours=idx)).timestamp()
        jobs.append({
            "job_id": f"job-ok-{idx}",
            "state": "completed",
            "outcome": "complete",
            "account": "@scarlett.isz.rose",
            "cluster": "C5",
            "created_at": t,
            "updated_at": t + 60,
            "ec_ids": [f"EC-{idx:02d}"],
            "rv_ids": [f"EC-{idx:02d}-RV1"],
        })
    return {
        "now": NOW,
        "week_start": cs,
        "week": "2026-W49",
        "production": [{
            "test_id": "camp_0016",
            "profile_id": "ig_1",
            "account": "@scarlett.isz.rose",
            "cluster_id": "C5",
            "cluster": "Direct",
            "stage": "production",
            "archived": False,
            "hold": None,
            "excluded": None,
        }],
        "tests": {},
        "batch_jobs": jobs,
        "jobs": jobs,
        "posts": [],
        "supply": {},
        "autorelease": {"on": False, "batch_mode": True, "fresh_only_clusters": ["C5"], "redo_grace_h": 6},
        "room": {"n": 0, "caps": {"jobs_per_day": 50}},
        "passed_rvs": set(),
    }


class TestSurplusDoneSlots(unittest.TestCase):
    def test_surplus_completed_fills_blocked_slot_in_done_batch(self):
        orig_weekly = PB._weekly_src
        orig_copy = PB.copy_ready
        orig_picks = PB.picks_open
        PB._weekly_src = lambda r: (35, "test")  # 4/7 of 35 = 20 target in Thu->Mon 4-day batch
        PB.copy_ready = lambda snap: {}
        PB.picks_open = lambda snap: {}
        try:
            snap = _snap_with_surplus(7, 16)  # 7 + 16 = 23 completed + 1 blocked = 24 good for target 20
            plan = PB.plan(snap)
        finally:
            PB._weekly_src = orig_weekly
            PB.copy_ready = orig_copy
            PB.picks_open = orig_picks

        cur = plan["current"]
        self.assertEqual(cur["status"], "done")
        c5_slots = [s for s in cur["slots"] if s["cluster_id"] == "C5"]
        self.assertEqual(len(c5_slots), 20)
        # Slot 8 must be satisfied by a completed surplus unit, not stuck in_progress on job-blocked-8
        slot8 = next(s for s in c5_slots if s["n"] == 8)
        self.assertTrue(slot8["done"], slot8)
        self.assertFalse(slot8["in_progress"], slot8)
        self.assertNotEqual(slot8["ref"], "job-blocked-8")
        # Existing done slots 1..7 and 9..20 keep their exact refs
        slot1 = next(s for s in c5_slots if s["n"] == 1)
        slot9 = next(s for s in c5_slots if s["n"] == 9)
        self.assertEqual(slot1["ref"], "job-ok-1")
        self.assertEqual(slot9["ref"], "job-ok-9")
        self.assertTrue(all(s["done"] and not s["in_progress"] for s in c5_slots))

    def test_no_surplus_keeps_blocked_slot_in_progress(self):
        orig_weekly = PB._weekly_src
        orig_copy = PB.copy_ready
        orig_picks = PB.picks_open
        PB._weekly_src = lambda r: (35, "test")
        PB.copy_ready = lambda snap: {}
        PB.picks_open = lambda snap: {}
        try:
            snap = _snap_with_surplus(7, 12)  # 19 completed + 1 blocked = 20 good (no surplus)
            plan = PB.plan(snap)
        finally:
            PB._weekly_src = orig_weekly
            PB.copy_ready = orig_copy
            PB.picks_open = orig_picks

        c5_slots = [s for s in plan["current"]["slots"] if s["cluster_id"] == "C5"]
        slot8 = next(s for s in c5_slots if s["n"] == 8)
        self.assertFalse(slot8["done"])
        self.assertTrue(slot8["in_progress"])
        self.assertEqual(slot8["ref"], "job-blocked-8")


class TestWakeLogSurfacesActiveItems(unittest.TestCase):
    def test_acked_and_woken_items_never_hidden_by_failed_items(self):
        items = {}
        for i in range(12):
            iid = f"wi_fail_{i:02d}"
            items[iid] = {
                "id": iid, "key": f"k:fail:{i}", "bot": "producer", "state": "failed",
                "kind": "oneoff", "ref": f"fail-{i}", "due": "2026-11-29", "wake_id": "W_OLD",
            }
        items["wi_ack_01"] = {
            "id": "wi_ack_01", "key": "batch:pb-2026-12-03:ig_1:C5:8", "bot": "producer", "state": "acked",
            "kind": "reel_job", "ref": "job-8", "due": "2026-12-03", "wake_id": "W_ACK",
        }
        items["wi_wok_01"] = {
            "id": "wi_wok_01", "key": "oneoff:test-woken", "bot": "producer", "state": "woken",
            "kind": "oneoff", "ref": "woken-1", "due": "2026-12-05", "wake_id": "W_WOK",
        }
        items["wi_rdy_01"] = {
            "id": "wi_rdy_01", "key": "oneoff:test-ready", "bot": "producer", "state": "ready",
            "kind": "oneoff", "ref": "ready-1", "due": "2026-12-06", "wake_id": None,
        }
        for i in range(6):
            iid = f"wi_cfail_{i:02d}"
            items[iid] = {
                "id": iid, "key": f"k:cfail:{i}", "bot": "chief", "state": "failed",
                "kind": "tracker", "ref": "t", "due": "2026-11-29", "wake_id": "W_C",
            }
        for i in range(5):
            iid = f"wi_cwok_{i:02d}"
            items[iid] = {
                "id": iid, "key": f"k:cwok:{i}", "bot": "chief", "state": "woken",
                "kind": "tracker", "ref": f"t-{i}", "due": "2026-12-06", "wake_id": "W_CW",
            }
        items["wi_cack_01"] = {
            "id": "wi_cack_01", "key": "k:cack:0", "bot": "chief", "state": "acked",
            "kind": "routine", "ref": "r-0", "due": "2026-12-05", "wake_id": "W_CA",
        }
        D = {"v": 1, "items": items, "wakes": {}, "bots": {}, "events": [], "episodes": {}}
        orig_read = WD._read
        WD._read = lambda: D
        try:
            wl = WD.wake_log(NOW)
        finally:
            WD._read = orig_read

        prod_ids = [x["id"] for x in wl["bots"]["producer"]["items"]]
        self.assertIn("wi_ack_01", prod_ids)
        self.assertIn("wi_wok_01", prod_ids)
        self.assertIn("wi_rdy_01", prod_ids)
        chief_ids = {x["id"] for x in wl["bots"]["chief"]["items"]}
        self.assertIn("wi_cack_01", chief_ids)
        for i in range(5):
            self.assertIn(f"wi_cwok_{i:02d}", chief_ids)


class TestStuckWatchBatchMismatch(unittest.TestCase):
    def test_catches_done_batch_with_undone_slot_or_acked_item(self):
        plan = {"current": {"id": "pb-2026-12-03", "status": "done", "done": 20, "total": 20,
                            "slots": [{"n": 8, "done": False, "held": None}]}}
        items = [{"id": "wi_1", "key": "batch:pb-2026-12-03:ig_1:C5:8", "state": "acked"}]
        bad = SW.batch_slot_mismatch(plan, items)
        self.assertEqual(len(bad), 2)
        ok_plan = {"current": {"id": "pb-2026-12-03", "status": "done", "done": 20, "total": 20,
                               "slots": [{"n": 8, "done": True, "held": None}]}}
        ok_items = [{"id": "wi_1", "key": "batch:pb-2026-12-03:ig_1:C5:8", "state": "done"}]
        self.assertEqual(SW.batch_slot_mismatch(ok_plan, ok_items), [])


if __name__ == "__main__":
    unittest.main()
