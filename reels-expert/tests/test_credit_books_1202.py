"""money2-1202 C-MN03 (Vincent Nov 7 "they ruined my credits"; Dec 2 delegation #9 "150 credits a day, 4,000 a month" on the job
starter): the money books count Higgsfield credits against the ONE credit cap, the job starter's (state/job_starter.json). No
second cap: the signed $ caps block that the bridge enforces stays exactly as it was. Stubs, temp queue and temp state only."""
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import autoloop as AL  # noqa: E402
import owner_pnl as OP  # noqa: E402
import spend_caps as SC  # noqa: E402

NOW = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
TMP = Path(tempfile.mkdtemp(prefix="credit1202-"))
OLD_CAPS = {"monthly_usd", "daily_usd", "jobs_per_day", "tools_month_usd", "source", "signed"}


def queue(rows):
    db = TMP / f"q{len(list(TMP.glob('q*.sqlite')))}.sqlite"
    con = sqlite3.connect(db)
    con.execute("create table events(id INTEGER PRIMARY KEY, job_id TEXT, ts REAL, kind TEXT, data TEXT)")
    for job, h, c, hid in rows:
        con.execute("insert into events(job_id, ts, kind, data) values (?, ?, 'stage', ?)",
                    (job, (NOW - timedelta(hours=h)).timestamp(),
                     json.dumps({"stage": "render", "variables": {"higgsfield_credits": c, "higgsfield_job_id": hid}})))
    con.commit()
    con.close()
    return str(db)


def starter(**kw):
    p = TMP / f"js{len(list(TMP.glob('js*.json')))}.json"
    p.write_text(json.dumps({"on": False, "daily_credit_limit": 150, "monthly_credit_limit": 4000, "max_running": 2, **kw}))
    return p


class SpendBook(unittest.TestCase):
    def snap(self, rows, js):
        pol = {"rules": {"R4": {"on": True, "generation_month_usd": 200, "tools_month_usd": 500}},
               "signed": {"at": "2026-11-07", "sha": "x", "by": "Vincent"}, "live": True}
        with mock.patch.object(AL, "policy", lambda: pol), \
                mock.patch.object(AL, "mode", lambda: {"daily_spend_usd": 50, "jobs_per_day": 50}), \
                mock.patch.object(SC, "QUEUE_DB", queue(rows)), mock.patch.object(SC, "STARTER", js), \
                mock.patch.object(SC.MO, "factory_spend", lambda t: 1.0), mock.patch.object(SC.MO, "ledger_spend", lambda k: 2.0):
            return SC.build(NOW)

    def test_credits_are_counted_against_the_job_starters_cap(self):
        s = self.snap([("j1", 1, 60.0, "h1"), ("j2", 30, 100.0, "h2")], starter())
        cap = s["higgsfield"]["starter_cap"]
        self.assertEqual((150, 4000), (cap["day"], cap["month"]))
        self.assertEqual(40.0, cap["day_pct"])
        self.assertEqual(4.0, cap["month_pct"])
        self.assertEqual([], cap["over"])
        self.assertFalse(cap["starter_on"])
        self.assertIn("job starter", cap["enforced_by"])

    def test_over_the_cap_is_said_out_loud(self):
        cap = self.snap([("j1", 1, 160.0, "h1")], starter())["higgsfield"]["starter_cap"]
        self.assertEqual(1, len(cap["over"]))
        self.assertIn("150", cap["over"][0])

    def test_no_second_cap_the_enforced_caps_block_is_unchanged(self):
        s = self.snap([("j1", 1, 160.0, "h1")], starter())
        self.assertEqual(OLD_CAPS, set(s["caps"]))
        self.assertFalse(s["higgsfield"]["enforced"])

    def test_no_starter_file_is_no_cap_not_zero(self):
        cap = self.snap([("j1", 1, 10.0, "h1")], TMP / "missing.json")["higgsfield"]["starter_cap"]
        self.assertIsNone(cap["day"])
        self.assertIsNone(cap["day_pct"])
        self.assertIn("no credit cap", cap["note"])

    def test_the_note_names_where_the_dollars_are(self):
        s = self.snap([], starter())
        self.assertIn("bills list", s["higgsfield"]["note"])


class OwnerBook(unittest.TestCase):
    def test_pnl_higgsfield_row_counts_credits_against_the_cap(self):
        d = Path(tempfile.mkdtemp(prefix="opnl1202-"))
        (d / "job_starter.json").write_text(json.dumps({"on": False, "daily_credit_limit": 150, "monthly_credit_limit": 4000}))
        (d / "caps.json").write_text(json.dumps({"at": "2026-12-10T04:59:00Z", "higgsfield": {"month_credits": 400.0}}))   # C-MN15
        now = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
        doc = OP.build(now, OP.load_sources(now, d))
        h = next(r for r in doc["usage"]["rows"] if r["id"] == "higgsfield")
        self.assertEqual(400.0, h["credits"])
        self.assertEqual(4000, h["cap_month"])
        self.assertEqual(10.0, h["cap_month_pct"])
        line = next(x for x in OP.summary_lines(doc) if "Higgsfield credits" in x)
        self.assertIn("4,000", line)

    def test_no_starter_file_says_no_cap(self):
        d = Path(tempfile.mkdtemp(prefix="opnl1202-"))
        now = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
        h = next(r for r in OP.build(now, OP.load_sources(now, d))["usage"]["rows"] if r["id"] == "higgsfield")
        self.assertIsNone(h["cap_month"])


if __name__ == "__main__":
    unittest.main()
