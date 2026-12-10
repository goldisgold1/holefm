"""ap1128 Task 0.4, credit part (builder D): an optional daily and monthly Higgsfield credit budget next to the dollar caps.
The numbers are Vincent's to sign (R4 keys higgsfield_day_credits / higgsfield_month_credits in the signed policy); none is set here.
With no budget the snapshot is exactly what it was. A credit history per day helps him pick the number. Stubs + a temp queue only.
Run: .venv/bin/python -m unittest tests.test_spend_credits_1128"""
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import autoloop as AL  # noqa: E402
import spend_caps as SC  # noqa: E402

NOW = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
TMP = Path(tempfile.mkdtemp(prefix="spend1128-"))
OLD_CAPS = {"monthly_usd", "daily_usd", "jobs_per_day", "tools_month_usd", "source", "signed"}
OLD_HF = {"today_credits", "month_credits", "month_jobs", "usd", "enforced", "source", "note", "starter_cap"}   # money2-1202 C-MN03: credits vs the job starter cap, a report (never in caps)


def policy(**r4):
    return {"rules": {"R4": {"on": True, "generation_month_usd": 200, "tools_month_usd": 500, **r4}},
            "signed": {"at": "2026-11-07", "sha": "x", "by": "Vincent"}, "live": True}


def queue(rows):
    """rows: (job, hours ago, credits, hf job id)."""
    db = TMP / f"q{len(list(TMP.iterdir()))}.sqlite"
    con = sqlite3.connect(db)
    con.execute("create table events(id INTEGER PRIMARY KEY, job_id TEXT, ts REAL, kind TEXT, data TEXT)")
    for job, h, c, hid in rows:
        con.execute("insert into events(job_id, ts, kind, data) values (?, ?, 'stage', ?)",
                    (job, (NOW - timedelta(hours=h)).timestamp(),
                     json.dumps({"stage": "render", "variables": {"higgsfield_credits": c, "higgsfield_job_id": hid}})))
    con.execute("insert into events(job_id, ts, kind, data) values ('jx', ?, 'stage', '{\"variables\": {}}')", (NOW.timestamp() - 60,))
    con.commit()
    con.close()
    return str(db)


ROWS = [("j1", 1, 40.0, "h1"), ("j1", 1, 40.0, "h1"),          # the same Higgsfield job twice = one charge
        ("j2", 2, 25.5, "h2"), ("j3", 30, 100.0, "h3"), ("j4", 24 * 20, 70.0, "h4"), ("j5", 24 * 40, 999.0, "h5")]


class Base(unittest.TestCase):
    def patch(self, pol, rows=ROWS):
        ps = [mock.patch.object(AL, "policy", lambda: pol), mock.patch.object(AL, "mode", lambda: {"daily_spend_usd": 50, "jobs_per_day": 50}),
              mock.patch.object(SC, "QUEUE_DB", queue(rows)), mock.patch.object(SC.MO, "factory_spend", lambda t: 1.0),
              mock.patch.object(SC.MO, "ledger_spend", lambda k: 2.0)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)


class NoBudget(Base):
    def test_caps_are_exactly_as_today(self):
        self.patch(policy())
        c = SC.caps()
        self.assertEqual(set(c), OLD_CAPS)
        self.assertEqual((c["monthly_usd"], c["daily_usd"], c["jobs_per_day"], c["tools_month_usd"]), (200.0, 50.0, 50, 500.0))

    def test_the_higgsfield_record_is_exactly_as_today(self):
        self.patch(policy())
        h = SC.higgsfield(NOW)
        self.assertEqual(set(h), OLD_HF)
        self.assertEqual((h["today_credits"], h["month_credits"], h["month_jobs"], h["enforced"]), (65.5, 235.5, 4, False))

    def test_the_snapshot_carries_no_budget(self):
        self.patch(policy())
        s = SC.build(NOW)
        self.assertEqual(set(s["caps"]), OLD_CAPS)
        self.assertEqual(set(s["higgsfield"]), OLD_HF)

    def test_zero_empty_or_garbage_is_not_a_budget(self):
        for bad in ({"higgsfield_day_credits": 0}, {"higgsfield_month_credits": None}, {"higgsfield_day_credits": "lots"},
                    {"higgsfield_day_credits": -5}):
            self.patch(policy(**bad))
            self.assertEqual(set(SC.caps()), OLD_CAPS, bad)

    def test_a_budget_in_an_unsigned_or_off_r4_is_not_a_budget(self):
        self.patch(policy(on=False, higgsfield_day_credits=100))
        self.assertEqual(set(SC.caps()), OLD_CAPS)


class WithBudget(Base):
    def test_the_signed_budget_sits_next_to_the_dollar_caps(self):
        self.patch(policy(higgsfield_day_credits=100, higgsfield_month_credits=150))
        c = SC.caps()
        self.assertEqual(c["higgsfield_credits"], {"day": 100.0, "month": 150.0})
        h = SC.build(NOW)["higgsfield"]
        self.assertEqual(h["budget"], {"day": 100.0, "month": 150.0})
        self.assertEqual(len(h["over"]), 1)                       # month 235.5 >= 150, today 65.5 < 100
        self.assertIn("235.5", h["over"][0])
        self.assertFalse(h["enforced"])                            # a record until the bridge's cap check reads it

    def test_only_one_side_set(self):
        self.patch(policy(higgsfield_day_credits=60))
        self.assertEqual(SC.caps()["higgsfield_credits"], {"day": 60.0})
        h = SC.build(NOW)["higgsfield"]
        self.assertEqual(len(h["over"]), 1)
        self.assertIn("60", h["over"][0])

    def test_credit_reasons_is_pure(self):
        self.assertEqual(SC.credit_reasons({}, {"today_credits": 9e9, "month_credits": 9e9}), [])
        self.assertEqual(len(SC.credit_reasons({"day": 10, "month": 10}, {"today_credits": 10, "month_credits": 5})), 1)


class History(Base):
    def test_thirty_days_per_day_with_zero_days_and_one_charge_per_job(self):
        self.patch(policy())
        h = SC.credit_history(30, NOW)
        self.assertEqual(len(h["days"]), 30)
        self.assertEqual(h["days"][-1], {"day": "2026-11-28", "credits": 65.5, "jobs": 2})
        by = {d["day"]: d["credits"] for d in h["days"]}
        self.assertEqual(by["2026-11-27"], 100.0)
        self.assertEqual(by["2026-11-08"], 70.0)
        self.assertNotIn("2026-10-19", by)                         # 40 days ago is outside the window
        self.assertEqual(h["total"], 235.5)
        self.assertEqual(h["max_day"], 100.0)


if __name__ == "__main__":
    unittest.main()
