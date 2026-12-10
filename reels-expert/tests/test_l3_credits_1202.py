"""lights3-1202 C-MN15: ONE Higgsfield credit source for the P&L, the spend snapshot and the job starter: the bridge job stage reports,
UTC (money build Dec 2: the Thai-month ledger mirror said 76 while the UTC bridge reports said 24).
  C1 the P&L's Higgsfield credits are the spend snapshot's month credits; rows in the ledger mirror change nothing
  C2 a snapshot of another UTC month (or none, or one with a read error) = not read, never another month's number
  C3 the spend snapshot (spend_caps.higgsfield) and the job starter (job_starter.month_credits over spend_caps.credit_history) give
     the same month total from one temp bridge queue
Temp folders and a temp queue only. Run: .venv/bin/python -m unittest tests.test_l3_credits_1202"""
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import owner_pnl as OP  # noqa: E402
import spend_caps as SC  # noqa: E402
import job_starter as JS  # noqa: E402

NOW = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)


def state(snapshot=None, mirror=()):
    d = Path(tempfile.mkdtemp(prefix="l3cred-"))
    if snapshot is not None:
        (d / "caps.json").write_text(json.dumps(snapshot))
    (d / "higgsfield_ledger_mirror.jsonl").write_text("".join(json.dumps(r) + "\n" for r in mirror))
    return d


def hf_row(d):
    return next(r for r in OP.build(NOW, OP.load_sources(NOW, d))["usage"]["rows"] if r["id"] == "higgsfield")


class Credits(unittest.TestCase):
    def test_c1_snapshot_is_the_source(self):
        d = state({"at": "2026-12-10T04:59:00Z", "higgsfield": {"month_credits": 24.0}},
                  [{"at": "2026-12-07T01:00:00Z", "kind": "attached", "higgsfield_job_id": "h1", "credits_used": 76.0}])
        h = hf_row(d)
        self.assertEqual(24.0, h["credits"])
        self.assertIn("UTC", h["how"])

    def test_c2_other_month_or_missing_is_not_read(self):
        self.assertIsNone(hf_row(state({"at": "2026-11-30T23:59:00Z", "higgsfield": {"month_credits": 900.0}}))["credits"])
        self.assertIsNone(hf_row(state(None))["credits"])
        self.assertIsNone(hf_row(state({"at": "2026-12-10T04:59:00Z", "higgsfield": {"month_credits": 0, "error": "db locked"}}))["credits"])

    def test_c4_live_state_reads_the_live_snapshot(self):   # write() passes state=STATE: the live run must read the live snapshot
        old = (OP.STATE, OP.SPEND_SNAPSHOT)
        try:
            d = state(None)
            snapf = Path(tempfile.mkdtemp(prefix="l3snap-")) / "caps.json"
            snapf.write_text(json.dumps({"at": "2026-12-10T04:59:00Z", "higgsfield": {"month_credits": 24.0}}))
            OP.STATE, OP.SPEND_SNAPSHOT = d, snapf
            self.assertEqual(24.0, hf_row(d)["credits"])
        finally:
            OP.STATE, OP.SPEND_SNAPSHOT = old

    def test_c3_snapshot_and_starter_agree(self):
        q = Path(tempfile.mkdtemp(prefix="l3q-")) / "queue.sqlite"
        db = sqlite3.connect(q)
        db.execute("create table events(job_id text, ts real, kind text, data text)")
        rows = [("job-a", datetime(2026, 12, 3, 1, tzinfo=timezone.utc), 30.0, "h1"), ("job-a", datetime(2026, 12, 3, 2, tzinfo=timezone.utc), 30.0, "h1"),
                ("job-b", datetime(2026, 12, 10, 1, tzinfo=timezone.utc), 12.0, "h2"), ("job-c", datetime(2026, 11, 30, 23, tzinfo=timezone.utc), 50.0, "h3")]
        for job, t, c, h in rows:
            db.execute("insert into events values(?,?,?,?)", (job, t.timestamp(), "stage",
                                                              json.dumps({"stage": "render", "variables": {"higgsfield_credits": c, "higgsfield_job_id": h}})))
        db.commit()
        db.close()
        old = SC.QUEUE_DB
        try:
            SC.QUEUE_DB = str(q)
            snap = SC.higgsfield(NOW)["month_credits"]
            starter = JS.month_credits(SC.credit_history(NOW.day, now=NOW), NOW)
        finally:
            SC.QUEUE_DB = old
        self.assertEqual(42.0, snap)
        self.assertEqual(snap, starter)


if __name__ == "__main__":
    unittest.main()
