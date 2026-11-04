"""Attention baseline rules approved 2026-10-19: no EC-id requirement, removed/trial Reels left out, nine Reels,
equal 72-hour read, 30-day window and staleness."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import attention_baseline as AB  # noqa: E402

NOW = datetime(2026, 10, 20, tzinfo=timezone.utc)


def row(n, pid, views, reach, pub="2026-10-10T00:00:00Z", locked="2026-10-13T00:00:00Z", **kw):
    return {"n": n, "post_id": pid, "views": views, "reach": reach, "published_at": pub, "locked_at": locked, **kw}


def qual(rows, pid="acct"):
    return {"id": "q1", "profile_id": pid, "ofm_stage": "account_qualification", "qualification_read": {"rows": rows}}


STAGE = {"id": "a1", "profile_id": "acct", "ofm_stage": "stage_a", "start": "2026-10-18T00:00:00Z"}


class Baseline(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(AB, "_trial_ids", return_value={"trial1"})
        p.start()
        self.addCleanup(p.stop)

    def test_no_ec_ids_needed_and_removed_trial_left_out(self):
        rows = [row(i, f"p{i}", 100 * i, 80 * i) for i in range(1, 9)]
        rows.append(row(9, "p9", 9999, 9999, status="removed"))
        rows.append(row(10, "trial1", 5000, 5000))
        p = AB.propose("a1", tests=[qual(rows), STAGE], now=NOW)
        self.assertEqual(p["proposal"]["reels"], 8)
        self.assertTrue(p["proposal"]["provisional"])
        self.assertEqual(p["proposal"]["views_median"], 450.0)
        self.assertEqual(p["current_status"], "missing")

    def test_equal_age_window_and_account(self):
        rows = [row(1, "young", 10, 10, locked="2026-10-11T00:00:00Z"),          # read at 24 h: not comparable
                row(2, "old", 10, 10, pub="2026-09-01T00:00:00Z", locked="2026-09-04T00:00:00Z"),  # > 30 days before
                row(3, "after", 10, 10, pub="2026-10-19T00:00:00Z", locked="2026-10-22T00:00:00Z"),  # after the Test
                row(4, "ok", 300, 200)]
        other = qual([row(1, "x", 1, 1)], pid="other")
        p = AB.propose("a1", tests=[qual(rows), other, STAGE], now=NOW)
        self.assertEqual([r["post_id"] for r in p["proposal"]["reels_detail"]], ["ok"])

    def test_nine_newest_and_staleness(self):
        rows = [row(i, f"p{i}", i, i, pub=f"2026-10-{i:02d}T00:00:00Z", locked=f"2026-10-{i + 3:02d}T00:00:00Z") for i in range(1, 12)]
        stale = {**STAGE, "start": "2026-10-16T00:00:00Z",
                 "ofm_metrics": {"attention_baseline": {"frozen": True, "frozen_at": "2026-09-01T00:00:00+00:00", "reels": 9}}}
        p = AB.propose("a1", tests=[qual(rows), stale], now=NOW)
        self.assertEqual(p["proposal"]["reels"], 9)
        self.assertFalse(p["proposal"]["provisional"])
        self.assertEqual(p["current_status"], "stale")
        self.assertEqual(AB.review_all(tests=[qual(rows), stale], now=NOW)[0]["current_status"], "stale")


if __name__ == "__main__":
    unittest.main()
