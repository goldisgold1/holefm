"""making2-1202 C-MK12: one batch path, one cap. Vincent's credit caps (AUDIT-vincent.md DELEGATION #9: "Job starter on with a
credit cap: 150 credits a day, 4,000 a month") rule EVERY path that starts paid Reel jobs: the job starter's own sends AND the
Producer's batch wake (production_autorelease.headroom -> wake_events.det_reel_job_ready / production_batches split).
One owner: state/job_starter.json + job_starter.credit_room(); headroom() reads it, never a second copy.
Temp state only; spend, bridge jobs and the $ caps are fakes. Nothing live is read for a decision, nothing is written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_cmk12_batch_credit_cap_1203"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="cmk12-")
os.environ["JOB_STARTER_STATE_DIR"] = TMP
import job_starter as JS  # noqa: E402
import production_autorelease as AR  # noqa: E402
import production_batches as PB  # noqa: E402


def _tripwire(*a, **k):
    raise AssertionError("a REAL read or send was reached from a test")


JS.bridge_send = _tripwire
NOW = datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc)        # Thursday batch day, 01:00 UTC
T0 = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc).timestamp()
DAY, MONTH = 150, 4000
E = JS.EST_CREDITS_PER_JOB


def write_switch(**kw):
    (Path(TMP) / "job_starter.json").write_text(json.dumps({"on": False, "daily_credit_limit": DAY, "monthly_credit_limit": MONTH,
                                                             "max_running": 2, **kw}))
    p = Path(TMP) / "job_starter_ledger.json"
    if p.exists():
        p.unlink()


def history(today=0.0, month_before=0.0):
    days = [{"day": "2026-12-01", "credits": month_before}, {"day": "2026-12-02", "credits": 0.0},
            {"day": "2026-12-03", "credits": today}]
    return {"days": days}


def reel_job(i, at=T0 + 600, **kw):
    return {"job_id": f"job-x-{i}", "state": "completed", "created_at": at, "workstream": "production", "image_job": False,
            "ec_ids": [f"EC-{i}"], **kw}


class FakeSC(types.ModuleType):
    """The $ caps as spend_caps.status() reports them: 50 jobs a day, $50 a day, $200 a month, nothing spent."""
    def __init__(self, jobs_today=0, today_usd=0.0):
        super().__init__("spend_caps")
        self._st = {"ok": True, "caps": {"jobs_per_day": 50, "daily_usd": 50.0, "monthly_usd": 200.0},
                    "jobs_today": jobs_today, "today_usd": today_usd, "month_usd": 0.0, "blocked": []}

    def status(self):
        return dict(self._st)

    def credit_history(self, *a, **k):
        raise AssertionError("credit history must come through job_starter's reader in these tests")


class Base(unittest.TestCase):
    def setUp(self):
        write_switch()
        self._saved = (getattr(JS, "_read_jobs", None), getattr(JS, "_read_history", None), AR.rule, sys.modules.get("spend_caps"))
        JS._read_jobs = lambda now: []
        JS._read_history = lambda now: history()
        AR.rule = lambda: {**AR.DEFAULTS, "on": True, "batch_mode": True, "est_job_usd": 2.0, "est_mode": "plan_cap"}
        sys.modules["spend_caps"] = FakeSC()

    def tearDown(self):
        JS._read_jobs, JS._read_history, AR.rule, sc = self._saved
        if sc is not None:
            sys.modules["spend_caps"] = sc
        else:
            sys.modules.pop("spend_caps", None)


class CreditRoom(Base):
    def test_fresh_day_fits_150_over_the_estimate(self):
        r = JS.credit_room(NOW)
        self.assertEqual(r["n"], DAY // E, r)
        self.assertEqual(r["per_day"], DAY // E, r)

    def test_reel_jobs_made_today_by_any_path_count_before_their_report_lands(self):
        JS._read_jobs = lambda now: [reel_job(1), reel_job(2), reel_job(3, image_job=True), reel_job(4, state="cancelled"),
                                     reel_job(5, at=T0 - 60)]
        r = JS.credit_room(NOW)
        self.assertEqual(r["n"], int((DAY - 2 * E) // E), r)

    def test_measured_credits_today_count(self):
        JS._read_history = lambda now: history(today=130.0)
        r = JS.credit_room(NOW)
        self.assertEqual(r["n"], 0, r)
        self.assertIn("150", r["why"] or "")

    def test_month_cap_binds(self):
        JS._read_history = lambda now: history(month_before=MONTH - 50)
        self.assertEqual(JS.credit_room(NOW)["n"], 1)
        JS._read_history = lambda now: history(month_before=MONTH - 10)
        r = JS.credit_room(NOW)
        self.assertEqual(r["n"], 0, r)
        self.assertIn("month", r["why"] or "")

    def test_unreadable_spend_or_jobs_release_nothing(self):
        JS._read_history = lambda now: {"days": [], "error": "db locked"}
        self.assertEqual(JS.credit_room(NOW)["n"], 0)
        JS._read_history = lambda now: history()
        JS._read_jobs = lambda now: None
        r = JS.credit_room(NOW)
        self.assertEqual(r["n"], 0)
        self.assertIn("unreadable", r["why"])

    def test_broken_switch_file_releases_nothing_missing_file_sets_no_cap(self):
        (Path(TMP) / "job_starter.json").write_text("{not json")
        self.assertEqual(JS.credit_room(NOW)["n"], 0)
        (Path(TMP) / "job_starter.json").unlink()
        self.assertIsNone(JS.credit_room(NOW)["n"])

    def test_caps_rule_while_the_starter_switch_is_off(self):
        write_switch(on=False)
        self.assertEqual(JS.credit_room(NOW)["n"], DAY // E)


class BatchPath(Base):
    def test_headroom_obeys_the_credit_cap(self):
        room = AR.headroom(NOW, 2.0)
        self.assertEqual(room["n"], DAY // E, room)                    # $ caps alone would allow 25
        self.assertEqual(room.get("per_day_credit_jobs"), DAY // E, room)

    def test_headroom_says_why_when_the_credit_cap_is_reached(self):
        JS._read_history = lambda now: history(today=140.0)
        room = AR.headroom(NOW, 2.0)
        self.assertEqual(room["n"], 0, room)
        self.assertIn("credit", room["why"] or "")

    def test_headroom_without_a_credit_cap_is_unchanged(self):
        (Path(TMP) / "job_starter.json").unlink()
        room = AR.headroom(NOW, 2.0)
        self.assertEqual(room["n"], 25, room)

    def test_headroom_fails_closed_when_the_cap_cannot_be_read(self):
        def boom(now=None, **k):
            raise RuntimeError("ledger unreadable")
        saved = getattr(JS, "credit_room", None)
        JS.credit_room = boom
        try:
            room = AR.headroom(NOW, 2.0)
        finally:
            JS.credit_room = saved
        self.assertEqual(room["n"], 0, room)

    def test_thursday_batch_of_12_never_puts_more_than_the_cap_on_one_day(self):
        room = AR.headroom(NOW, 2.0)
        per_day = PB._per_day({"room": room})
        split = PB._split(12, room["n"], per_day, 1, NOW)
        self.assertTrue(split, split)
        self.assertTrue(all(s["n"] * E <= DAY for s in split if s["day"]), split)
        self.assertEqual(sum(s["n"] for s in split), 12)
        self.assertNotEqual(PB.split_text(split, NOW), "all 12 today")


class StarterSameArithmetic(Base):
    """The starter's own plan() counts the same things: a Reel job the Producer made today takes credit room."""
    def snap(self, n, jobs):
        pid = "ig_zernio_aaaa"
        items = [{"key": f"batch:pb-2026-12-03:{pid}:C5:{i}", "account": "@acc", "test_id": "camp_0016", "done": False,
                  "held": None, "in_progress": False, "job_id": None} for i in range(1, n + 1)]
        drafts = {JS.item_id(it["key"]): {"complete": True, "ec_id": f"EC-N{k}",
                                          "args": {"job_id": f"job-n-{k}", "workstream": "production", "account": "@acc",
                                                   "plan": {"route": {"clips": [{"engine": "alibaba/wan-3.0"}]}},
                                                   "reel_cards": [{"ec_id": f"EC-N{k}"}]}} for k, it in enumerate(items)}
        return {"items": items, "drafts": drafts, "wake_items": {}, "jobs": jobs, "autoloop_on": True, "paid_pause": None,
                "models": {pid: "M1"}, "scope": {"M1": "auto"}, "model_ok": {}, "post_allowed": {}, "post_cap": 99,
                "engine": {"live": False, "covers": {}}, "measured_credits_today": 0.0, "measured_credits_month": 0.0,
                "account_keys": {pid: [pid, "@acc", "acc"]}, "posts_today": {pid: 0}}

    def test_plan_counts_producer_jobs_made_today(self):
        write_switch(on=True, max_running=99)
        ds = JS.plan(self.snap(6, [reel_job(1), reel_job(2), reel_job(3)]), {"switch": JS.switch(), "ledger": {"items": {}}}, NOW)
        n = sum(1 for d in ds if d["action"] == "start")
        self.assertEqual(n, int((DAY - 3 * E) // E), [d["why"] for d in ds])
        self.assertEqual(n, JS.credit_room(NOW, jobs=[reel_job(1), reel_job(2), reel_job(3)], history=history())["n"])


if __name__ == "__main__":
    unittest.main()
