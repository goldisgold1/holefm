"""making2-1202 SIM-3 + SIM-4 (stress-test findings 5 and 1, decided by PC Claude under Vincent's Dec 2 delegation). Temp state
and a FAKE sender only (the real bridge sender is a tripwire); nothing live is read for a decision or written.
SIM-3: the per-account limit is Reels posted or queued to post that New York day (core/post_cap_count, the posting side's own
count), not job starts; a safety ceiling of 10 Production jobs per account per NY day stays; the credit caps stay the money limits.
SIM-4: Production keeps a credit floor (production_credit_share of the daily cap, default 0.5 GUESS) before tests while a proven
vertical has open posting slots; tests read job_starter.credit_room(kind="test"). Never more than the daily cap in total.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_sim_caps_1203"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="sim-caps-")
os.environ["JOB_STARTER_STATE_DIR"] = TMP
import job_starter as JS  # noqa: E402


def _tripwire(*a, **k):
    raise AssertionError("the REAL bridge sender was reached from a test")


JS.bridge_send = _tripwire
NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)      # 10:00 in New York
T0 = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc).timestamp()
PID = "ig_zernio_aaaa"
E = JS.EST_CREDITS_PER_JOB


def write_switch(**kw):
    (Path(TMP) / "job_starter.json").write_text(json.dumps({"on": True, "daily_credit_limit": 10_000, "monthly_credit_limit": None,
                                                             "max_running": 99, **kw}))
    p = Path(TMP) / "job_starter_ledger.json"
    if p.exists():
        p.unlink()


def job(i, ws="production", at=None, state="completed", account="@acc"):
    return {"job_id": f"job-p{i}", "state": state, "workstream": ws, "image_job": False, "account": account,
            "created_at": at if at is not None else NOW.timestamp() - 3600, "updated_at": NOW.timestamp(), "ec_ids": [f"EC-P{i}"]}


def snap(n=6, **over):
    items = [{"key": f"batch:pb-2026-12-03:{PID}:C5:{i}", "account": "@acc", "test_id": "camp_0016", "done": False,
              "held": None, "in_progress": False, "job_id": None} for i in range(1, n + 1)]
    drafts = {JS.item_id(it["key"]): {"complete": True, "ec_id": f"EC-N{k}",
                                      "args": {"job_id": f"job-n-{k}", "workstream": "production", "account": "@acc",
                                               "plan": {"route": {"clips": [{"engine": "alibaba/wan-3.0"}]}},
                                               "reel_cards": [{"ec_id": f"EC-N{k}"}]}} for k, it in enumerate(items)}
    s = {"items": items, "drafts": drafts, "wake_items": {}, "jobs": [], "autoloop_on": True, "paid_pause": None,
         "models": {PID: "M1"}, "scope": {"M1": "auto"}, "model_ok": {}, "post_allowed": {}, "post_cap": 4,
         "engine": {"live": False, "covers": {}}, "measured_credits_today": 0.0, "measured_credits_month": 0.0,
         "account_keys": {PID: [PID, "@acc", "acc"]}, "posts_today": {PID: 0}}
    s.update(over)
    return s


def starts(ds):
    return [d for d in ds if d["action"] == "start"]


def plan(s):
    return JS.plan(s, {"switch": JS.switch(), "ledger": {"items": {}}}, NOW)


class Sim3PostsNotJobs(unittest.TestCase):
    def setUp(self):
        write_switch()

    def test_three_jobs_made_but_no_post_queued_keeps_starting(self):
        ds = plan(snap(6, jobs=[job(i) for i in range(3)]))
        self.assertEqual(len(starts(ds)), 6, [d["why"] for d in ds])      # the old rule stopped at 1 (4 jobs a day)

    def test_cap_reached_by_queued_posts_stops(self):
        ds = plan(snap(3, posts_today={PID: 4}))
        self.assertEqual(starts(ds), [])
        self.assertTrue(all(any("queued to post today" in w for w in d["why"]) for d in ds), ds[0]["why"])

    def test_safety_ceiling_on_jobs(self):
        ds = plan(snap(6, jobs=[job(i) for i in range(9)]))
        self.assertEqual(len(starts(ds)), 1, [d["why"] for d in ds])
        self.assertTrue(any("ceiling" in w for w in ds[-1]["why"]), ds[-1]["why"])

    def test_ceiling_is_a_setting(self):
        write_switch(max_jobs_per_account_day=4)
        self.assertEqual(JS.switch()["max_jobs_per_account_day"], 4)
        ds = plan(snap(6, jobs=[job(i) for i in range(3)]))
        self.assertEqual(len(starts(ds)), 1)
        for bad in (None, -1, "10", True):   # 0 is a real "no jobs" value
            write_switch(max_jobs_per_account_day=bad)
            self.assertEqual(JS.switch()["max_jobs_per_account_day"], 10, bad)

    def test_queued_posts_unreadable_starts_nothing(self):
        ds = plan(snap(3, posts_today=None))
        self.assertEqual(starts(ds), [])
        self.assertTrue(any("unreadable" in w for w in ds[0]["why"]))

    def test_posts_today_from_the_posting_count(self):
        ny_noon = datetime(2026, 12, 3, 17, 0, tzinfo=timezone.utc).isoformat()
        posts = [{"profile_id": PID, "status": "published", "published_at": ny_noon},
                 {"profile_id": PID, "status": "queued", "scheduled_for": ny_noon},
                 {"profile_id": PID, "status": "queued", "scheduled_for": (NOW + timedelta(days=1)).isoformat()},
                 {"profile_id": PID, "status": "failed", "at": ny_noon},
                 {"profile_id": "other", "status": "sent", "sent_at": ny_noon}]
        self.assertEqual(JS.posts_today(posts, 4, NOW), {PID: 2, "other": 1})

    def test_real_run_with_fake_sender(self):
        calls = []
        r = JS.run(dry=False, sender=lambda a: calls.append(a) or {"job_id": a["job_id"], "state": "queued"},
                   gather=lambda now: snap(6, jobs=[job(i) for i in range(3)], posts_today={PID: 2}), now=NOW)
        self.assertEqual(len(calls), 6, r.get("decisions"))


class Sim4ProductionFloor(unittest.TestCase):
    def setUp(self):
        write_switch(daily_credit_limit=150, monthly_credit_limit=4000)
        self.hist = {"days": [{"day": "2026-12-03", "credits": 0.0}]}

    def room(self, kind, jobs, open_=True, **kw):
        return JS.credit_room(NOW, kind=kind, production_open=open_, jobs=jobs, history=self.hist, led={"items": {}}, **kw)

    def test_share_setting(self):
        self.assertEqual(JS.switch()["production_credit_share"], 0.3)   # SIM_REPORT 5b, 300 runs
        for v, want in ((0.7, 0.7), (0, 0.0), (1, 1.0), (1.5, 0.3), (-0.1, 0.3), ("0.6", 0.3), (True, 0.3)):
            write_switch(daily_credit_limit=150, production_credit_share=v)
            self.assertEqual(JS.switch()["production_credit_share"], want, v)

    def test_tests_get_only_what_the_floor_leaves(self):
        self.assertEqual(self.room("production", [])["n"], 150 // E)
        self.assertEqual(self.room("test", [])["n"], int((150 - 45) // E))

    def test_floor_met_by_production_jobs_today(self):
        jobs = [job(i, at=T0 + 600) for i in range(3)]          # 93 credits of production today > the 75 floor
        self.assertEqual(self.room("test", jobs)["n"], int((150 - 3 * E) // E))

    def test_no_open_production_slot_means_no_floor(self):
        self.assertEqual(self.room("test", [], open_=False)["n"], 150 // E)

    def test_never_more_than_the_daily_cap_in_total(self):
        tests = [job(i, ws="stage_a", at=T0 + 600) for i in range(3)]
        t = self.room("test", tests)["n"]
        p = self.room("production", tests)["n"]
        self.assertEqual(t, 0, "3 test jobs (93) + the unspent floor (45) leave less than one job for tests")
        self.assertLessEqual((3 + p) * E, 150)

    def test_unknown_production_demand_protects_the_floor(self):
        r = JS.credit_room(NOW, kind="test", jobs=[], history=self.hist, led={"items": {}},
                           production_open_reader=lambda now: (_ for _ in ()).throw(RuntimeError("x")))
        self.assertEqual(r["n"], int((150 - 45) // E))


class ReviewFixes(unittest.TestCase):
    """making2-1202 doubt pass (independent review of the cap diffs): defects found and fixed."""

    def setUp(self):
        write_switch(daily_credit_limit=150, monthly_credit_limit=4000)

    def test_measured_and_unmeasured_jobs_are_added_not_maxed(self):
        hist = {"days": [{"day": "2026-12-03", "credits": 90.0}]}            # 2 jobs reported 45 credits each
        jobs = [job(i, at=T0 + 600) for i in range(3)]                       # 3 jobs today, 1 not reported yet
        r = JS.credit_room(NOW, jobs=jobs, history=hist, led={"items": {}}, measured_jobs={"job-p0", "job-p1"})
        self.assertEqual(r["used_day"], 90 + E)
        self.assertEqual(r["n"], int((150 - 90 - E) // E))                   # 0: the old max() said 1 and passed 150
        ds = JS.plan(snap(3, jobs=jobs, measured_credits_today=90.0, measured_jobs_today=["job-p0", "job-p1"]),
                     {"switch": JS.switch(), "ledger": {"items": {}}}, NOW)
        self.assertEqual(starts(ds), [], [d["why"] for d in ds])

    def test_unknown_measured_set_counts_every_job_today(self):
        hist = {"days": [{"day": "2026-12-03", "credits": 90.0}]}
        jobs = [job(i, at=T0 + 600) for i in range(2)]
        r = JS.credit_room(NOW, jobs=jobs, history=hist, led={"items": {}}, measured_jobs=None, measured_reader=lambda now: None)
        self.assertEqual(r["used_day"], 90 + 2 * E)                          # stricter, never looser

    def test_corrupt_posts_file_is_unreadable_not_zero(self):
        p = Path(TMP) / "reel_posts.json"
        p.write_text("{broken")
        self.assertIsNone(JS.posts_today_file(4, NOW, path=p))
        p.unlink()
        self.assertEqual(JS.posts_today_file(4, NOW, path=p), {})            # no file = no posts

    def test_cap_reads_every_key_of_the_account(self):
        write_switch()
        ds = plan(snap(3, posts_today={"acc": 4}))
        self.assertEqual(starts(ds), [])

    def test_a_bad_limit_value_releases_nothing(self):
        for bad in ("150", 0, -5, True):
            write_switch(daily_credit_limit=bad)
            r = JS.credit_room(NOW, jobs=[], history={"days": [{"day": "2026-12-03", "credits": 0.0}]}, led={"items": {}})
            self.assertEqual(r["n"], 0, bad)

    def test_ceiling_zero_starts_nothing(self):
        write_switch(max_jobs_per_account_day=0)
        self.assertEqual(starts(plan(snap(3))), [])


if __name__ == "__main__":
    unittest.main()
