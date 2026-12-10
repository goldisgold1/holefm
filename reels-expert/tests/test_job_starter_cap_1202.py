"""launch1202 making D07: the job starter's monthly credit cap (PC Claude under Vincent's Dec 2 delegation, AUDIT-vincent.md
DELEGATION #9: "Job starter on with a credit cap: 150 credits a day, 4,000 a month"). Temp state and a FAKE sender only: the
real bridge sender is replaced by a tripwire.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_job_starter_cap_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="js-cap-")
os.environ["JOB_STARTER_STATE_DIR"] = TMP
import job_starter as JS  # noqa: E402


def _tripwire(args):
    raise AssertionError("the REAL bridge sender was reached from a test")


JS.bridge_send = _tripwire
NOW = datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc)
PID = "ig_zernio_aaaa"
DAY, MONTH = 150, 4000            # the decided caps (DELEGATION #9)


def draft(n):
    return {"job_id": f"job-20261203-camp0015-c2-ec{n:02d}-rv1", "task_id": "holefm-plan-x", "workstream": "production",
            "account": "@acc", "plan": {"route": {"clips": [{"clip": 1, "engine": "alibaba/wan-3.0"}]}},
            "reel_cards": [{"ec_id": f"EC-{n:02d}", "rv_id": f"EC-{n:02d}-RV1"}]}


def item(n):
    return {"key": f"batch:pb-2026-12-03:{PID}:C2:{n}", "account": "@acc", "test_id": "camp_0015", "done": False,
            "held": None, "in_progress": False, "job_id": None}


def snap(n=6, **over):
    items = [item(i) for i in range(1, n + 1)]
    s = {"items": items, "drafts": {JS.item_id(i["key"]): {"complete": True, "args": draft(k + 1), "ec_id": f"EC-{k + 1:02d}"}
                                    for k, i in enumerate(items)},
         "wake_items": {}, "jobs": [], "autoloop_on": True, "paid_pause": None, "models": {PID: "M1"}, "scope": {"M1": "auto"},
         "model_ok": {}, "post_allowed": {}, "post_cap": 99, "engine": {"live": False, "covers": {}},
         "measured_credits_today": 0.0, "measured_credits_month": 0.0, "account_keys": {PID: [PID, "@acc", "acc"]},
         "posts_today": {PID: 0}}
    s.update(over)
    return s


def write_switch(**kw):
    (Path(TMP) / "job_starter.json").write_text(json.dumps({"on": True, "daily_credit_limit": DAY, "monthly_credit_limit": MONTH,
                                                             "max_running": 99, **kw}))
    p = Path(TMP) / "job_starter_ledger.json"
    if p.exists():
        p.unlink()


def starts(ds):
    return [d for d in ds if d["action"] == "start"]


class Fake:
    def __init__(self):
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        return {"job_id": args["job_id"], "state": "queued"}


class MonthlyCap(unittest.TestCase):
    def test_switch_reads_the_monthly_limit(self):
        write_switch()
        self.assertEqual(JS.switch()["monthly_credit_limit"], float(MONTH))
        for bad in (None, 0, -1, "4000", True):
            write_switch(monthly_credit_limit=bad)
            self.assertIsNone(JS.switch()["monthly_credit_limit"], bad)

    def test_month_nearly_spent_stops_starts(self):
        write_switch()
        sw = JS.switch()
        ds = JS.plan(snap(3, measured_credits_month=MONTH - 20), {"switch": sw, "ledger": {"items": {}}}, NOW)
        self.assertEqual(starts(ds), [])
        self.assertTrue(all(any("monthly credit limit" in w for w in d["why"]) for d in ds), ds[0]["why"])

    def test_month_room_for_two_starts_two(self):
        write_switch()
        sw = JS.switch()
        spent = MONTH - 2 * JS.EST_CREDITS_PER_JOB - 1
        ds = JS.plan(snap(4, measured_credits_month=spent), {"switch": sw, "ledger": {"items": {}}}, NOW)
        self.assertEqual(len(starts(ds)), 2)

    def test_month_unreadable_starts_nothing_when_a_monthly_limit_is_set(self):
        write_switch()
        sw = JS.switch()
        ds = JS.plan(snap(3, measured_credits_month=None), {"switch": sw, "ledger": {"items": {}}}, NOW)
        self.assertEqual(starts(ds), [])
        self.assertTrue(any("month" in w and "unreadable" in w for w in ds[0]["why"]), ds[0]["why"])

    def test_starter_estimates_this_month_count_older_months_do_not(self):
        write_switch()
        sw = JS.switch()
        led = {"items": {f"k{i}": {"status": "sent", "day": "2026-12-01", "est_credits": 1000} for i in range(4)}}
        led["items"].update({f"old{i}": {"status": "sent", "day": "2026-11-30", "est_credits": 1000} for i in range(9)})
        ds = JS.plan(snap(2), {"switch": sw, "ledger": led}, NOW)
        self.assertEqual(starts(ds), [], "4 x 1000 estimated this month = the 4,000 cap")
        led["items"] = {k: v for k, v in led["items"].items() if k.startswith("old")}
        ds = JS.plan(snap(2), {"switch": sw, "ledger": led}, NOW)
        self.assertEqual(len(starts(ds)), 2, "November's estimates are not December's spend")

    def test_decided_day_cap_stops_at_four_starts_from_zero(self):
        write_switch()
        f = Fake()
        r = JS.run(dry=False, sender=f, gather=lambda now: snap(6), now=NOW)
        self.assertEqual(len(f.calls), DAY // JS.EST_CREDITS_PER_JOB, r.get("decisions"))
        f2 = Fake()
        JS.run(dry=False, sender=f2, gather=lambda now: snap(6), now=NOW)
        self.assertEqual(f2.calls, [], "the same day's ledger counts")

    def test_month_credits_from_history(self):
        h = {"days": [{"day": "2026-11-30", "credits": 500.0}, {"day": "2026-12-01", "credits": 120.0},
                      {"day": "2026-12-02", "credits": 30.5}, {"day": "2026-12-03", "credits": 4.0}]}
        self.assertEqual(JS.month_credits(h, NOW), 154.5)
        self.assertIsNone(JS.month_credits({"days": [], "error": "db locked"}, NOW))
        self.assertIsNone(JS.month_credits(None, NOW))


if __name__ == "__main__":
    unittest.main()
