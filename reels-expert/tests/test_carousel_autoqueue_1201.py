"""carq-1201 (Dec 1): an approved carousel goes into the phone's posting queue by itself, and an alarm card goes up when it does not.

Audit pB (Dec 1): 3 finished carousels (Analyst US fit 70+, BOTH files ready) waited 15-20 days. Even after Elle's OK in HoleBot
Review -> Carousels nothing on the server queued one (the queue was a bot call, 0 rows ever). fix1201 then closed their post-less
Tests as no result, so an approved carousel whose Test is closed goes to her grid (no Test link, never reopening the Test), at the
R-CAROUSEL-PACE slot (6:45 pm New York, one a day per account, 20+ min from any feed upload).

  Q  core/carousel_autoqueue.py queues each approved carousel ONCE (request id autoq:<job>:<EC>) through carousel_post.enqueue
  G  carousel_post.check / enqueue take a grid post (no Test, the account it was made for); R-GRID-TRY holds it; no Test link
  P  pixel_carousels.plan gives the phone at most one carousel per account per New York day (rows that waited while it was off)
  A  alarms: approved but not queued 48 h; queued but the phone not taking them 3 h past their slot (one card per key)
  W  HoleBot Review's Approve message says it queues itself (no "Publisher ... on its Test")
Temp files and fakes only: nothing here reads or writes live state, raises a card or posts."""
from __future__ import annotations

import atexit
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import model_iso as _MI  # noqa: E402
_MI.STATE = Path(tempfile.mkdtemp(prefix="test-model-iso-"))    # never the LIVE isolation log
_MI.CONFIG, _MI.LOG = _MI.STATE / "model_iso.json", _MI.STATE / "model_iso_log.jsonl"
atexit.register(shutil.rmtree, str(_MI.STATE), True)
import carousel_autoqueue as CAQ  # noqa: E402
import carousel_flow as CF  # noqa: E402
import carousel_post as CP  # noqa: E402
import content_ok as COK  # noqa: E402
import machine_review as MR  # noqa: E402
import media_gate as MG  # noqa: E402
import music_list as ML  # noqa: E402
import pixel_carousels as PC  # noqa: E402
import publish_route as PR  # noqa: E402

UTC = timezone.utc
NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 1, 13, 0, tzinfo=UTC)          # 08:00 New York, Tue Dec 1
JOB, JOB2 = "job-20261116-ccopy-cc4-de9sr-ddr4k-rosei", "job-20261112-ccopy-cc4-dfkvbrxgduk-r2"
PID, PID2 = "ig_zernio_rosei", "ig_zernio_isz"
KEY = COK.carousel_key(JOB, "EC-1")


def ny(day: int, h: int, m: int) -> datetime:
    return datetime(2026, 12, day, h, m, tzinfo=NY)


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name, None), hasattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, old, had in reversed(self.saved):
            if had:
                setattr(obj, name, old)
            else:
                delattr(obj, name)


class FakeS:
    def __init__(self, tests):
        self.tests, self.writes = tests, []

    def get_campaigns(self):
        return [dict(t) for t in self.tests]

    def get_campaign(self, tid):
        return next((dict(t) for t in self.tests if t.get("id") == tid), None)

    def upsert_campaign(self, patch):
        self.writes.append(patch)


class FakeRP:
    def __init__(self, tmp, accounts, reels=()):
        self.accounts, self.reels, self.STATE = accounts, list(reels), tmp / "no-reel-posts.json"

    def _accounts(self):
        return self.accounts

    def _read(self):
        return {"posts": self.reels}


CLOSED = {"id": "camp_0028", "evidence_domain": "carousel", "ofm_stage": "stage_a", "profile_id": PID, "end": "2026-12-01",
          "qualification_read": {"decision": {"value": "NO_RESULT", "basis": "no post past its written run time"}},
          "ofm_metrics": {"posts": []}}
OPEN = {"id": "camp_0040", "evidence_domain": "carousel", "ofm_stage": "stage_a", "profile_id": PID, "end": None,
        "qualification_read": {}, "ofm_metrics": {"posts": []}}
ACCOUNTS = {PID: {"ig_handle": "scarlett.rose.i", "label": "Scarlett Rose — @scarlett.rose.i", "zernio_account_id": "a" * 24},
            PID2: {"ig_handle": "scarlett.isz.rose", "label": "Scarlett Rose — @scarlett.isz.rose", "zernio_account_id": "b" * 24},
            "ig_old": {"ig_handle": "scarlett.rose.i", "archived": True, "zernio_account_id": "c" * 24}}


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.tmp = Path(tempfile.mkdtemp(prefix="test-carq-"))
        self.p(CP, "STATE", self.tmp / "carousel_posts.json")
        self.p(CP, "READY", self.tmp / "carousel_ready.json")
        self.p(COK, "STORE", self.tmp / "content_ok.json")
        self.p(COK, "LOCK", self.tmp / ".content_ok.lock")
        self.p(CAQ, "STATE", self.tmp)
        self.p(CAQ, "STORE", self.tmp / "carousel_autoqueue.json")
        self.p(CAQ, "LOCK", self.tmp / ".carousel_autoqueue.lock")
        self.p(PC, "STORE", self.tmp / "pixel_carousel_posts.json")
        self.p(ML, "STORE", self.tmp / "music_list.json")
        self.p(PR, "live", lambda table=None: True)
        self.p(MR, "switch_on", lambda kind: False)
        self.tests = [dict(CLOSED), dict(OPEN)]
        self.S = FakeS(self.tests)
        self.rp = FakeRP(self.tmp, dict(ACCOUNTS))
        self.p(CP, "_state", lambda: self.S)
        self.p(CP, "_rp", lambda: self.rp)
        CP._write({"posts": [], "config": {"enabled": True, "min_gap_min": 20, "caption_max": 125}, "config_history": []})
        self.art = self.tmp / "artifacts" / JOB
        self.art.mkdir(parents=True)
        (self.art / "caption.txt").write_text("photo booths 4L\n", encoding="utf-8")
        self.jobs = {}
        self.add_job(JOB, "@scarlett.rose.i", "camp_0028")

    def tearDown(self):
        self.p.undo()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_job(self, job_id, account, test_id, caption=None):
        d = self.tmp / "artifacts" / job_id
        d.mkdir(parents=True, exist_ok=True)
        self.jobs[job_id] = {"state": "completed", "account": account, "test_id": test_id, "qa": {"EC-1": "approved"},
                             "qa_by": "analyst audit", "caption": caption, "updated_at": 1.0,
                             "slides": [{"n": n, "name": f"slide_0{n}.png", "path": str(d / f"slide_0{n}.png"), "size": 10}
                                        for n in (1, 2, 3)]}
        CP._dump(CP.READY, {"at": NOW.isoformat(), "jobs": self.jobs})

    def approve(self, job_id=JOB, by="Elle", at=None, accounts=None, state="approved"):
        d = COK.load()
        rec = {"kind": "carousel", "state": state, "by": by, "at": at or "2026-12-01T12:30:00Z", "both": ["b1", "b2", "b3"],
               "job_id": job_id, "ec_id": "EC-1"}
        if accounts is not None:
            rec["accounts"] = accounts
        d["items"][COK.carousel_key(job_id, "EC-1")] = rec
        COK._save(d)

    def rows(self):
        return CP._read()["posts"]


class QBase(Base):
    """The queue pass with the gate stubbed (its answer recorded); the queue file, the slot and the memory are real."""

    def setUp(self):
        super().setUp()
        self.calls, self.blockers = [], {}

        def check(job_id, ec_id, test_id, *, caption="", scheduled_for="", request_id="", ready=None, grid=False, account=""):
            self.calls.append({"job_id": job_id, "test_id": test_id, "grid": grid, "account": account,
                               "scheduled_for": scheduled_for, "caption": caption})
            b = list(self.blockers.get(job_id, []))
            pid = account if grid else next((t["profile_id"] for t in self.tests if t["id"] == test_id), None)
            return {"ok": not b, "blockers": b, "profile_id": pid, "zernio_account_id": "a" * 24,
                    "slides": ["slide_01.png", "slide_02.png", "slide_03.png"], "both_files": []}
        self.p(CP, "check", check)

    def run_q(self, now=NOW, **kw):
        kw.setdefault("phone", {"known": True, "offline": False})
        kw.setdefault("card", lambda *a: self.fail("no card expected"))
        return CAQ.run(now=now, **kw)


class Q(QBase):
    def test_elle_ok_queues_one_row_on_her_grid_when_its_test_closed(self):
        self.approve(accounts=[PID, PID2])
        self.run_q()
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["status"], r["request_id"], r["profile_id"]), ("queued", "autoq:" + JOB + ":EC-1", PID))
        self.assertTrue(r.get("grid"))
        self.assertIsNone(r["test_id"])                                   # never posts onto the closed Test
        self.assertEqual(r.get("from_test"), "camp_0028")
        self.assertEqual(CP._when(r["scheduled_for"]), ny(1, 18, 45))      # R-CAROUSEL-PACE: 6:45 pm New York
        self.assertEqual(r["caption"], "photo booths 4L")                  # the maker's caption on record, never written here
        self.assertEqual((self.calls[-1]["grid"], self.calls[-1]["account"], self.calls[-1]["test_id"]), (True, PID, ""))
        self.assertEqual(self.S.writes, [])                                # the closed Test is untouched

    def test_never_queued_twice(self):
        self.approve()
        for i in range(4):
            self.run_q(now=NOW + timedelta(minutes=20 * i))
        self.assertEqual(len(self.rows()), 1)

    def test_a_failed_row_is_never_requeued(self):
        self.approve()
        self.run_q()
        CP._save("autoq:" + JOB + ":EC-1", status="failed", error="x")
        self.run_q(now=NOW + timedelta(hours=1))
        self.assertEqual([r["status"] for r in self.rows()], ["failed"])

    def test_open_test_gets_its_post(self):
        self.jobs[JOB]["test_id"] = "camp_0040"
        CP._dump(CP.READY, {"at": NOW.isoformat(), "jobs": self.jobs})
        self.approve()
        self.run_q()
        r = self.rows()[0]
        self.assertEqual((r["test_id"], bool(r.get("grid"))), ("camp_0040", False))
        self.assertEqual((self.calls[-1]["test_id"], self.calls[-1]["grid"]), ("camp_0040", False))

    def test_not_approved_is_not_queued(self):
        # carq-noelle-1201b (Vincent Dec 1 2026: "so elle need to approve carousels? what r u talking about"): the Analyst's audit
        # decides and an undecided carousel now queues by itself (tests.test_carousel_noelle_1201b); her Fix or Reject keeps it out
        for st in ("fix", "skipped"):
            self.approve(state=st)
            self.run_q()
            self.assertEqual(self.rows(), [])

    def test_one_a_new_york_day_per_account(self):
        self.add_job(JOB2, "@scarlett.rose.i", None)
        self.approve()
        self.approve(JOB2)
        self.run_q()
        slots = sorted(CP._when(r["scheduled_for"]) for r in self.rows())
        self.assertEqual(slots, [ny(1, 18, 45), ny(2, 18, 45)])

    def test_dry_run_shows_the_slots_a_real_run_would_take(self):
        self.add_job(JOB2, "@scarlett.rose.i", None)
        self.approve()
        self.approve(JOB2)
        out = self.run_q(dry=True)
        self.assertEqual(sorted(CP._when(r["slot"]) for r in out["queue"]["queued"]), [ny(1, 18, 45), ny(2, 18, 45)])
        self.assertEqual(self.rows(), [])                                   # still nothing written

    def test_slot_steps_off_a_reel_within_20_minutes(self):
        self.rp.reels = [{"profile_id": PID, "status": "scheduled", "scheduled_for": ny(1, 18, 50).isoformat(), "request_id": "r"}]
        self.approve()
        self.run_q()
        self.assertEqual(CP._when(self.rows()[0]["scheduled_for"]), ny(1, 19, 25))

    def test_too_late_today_goes_to_tomorrow(self):
        self.approve()
        self.run_q(now=ny(1, 18, 30).astimezone(UTC))
        self.assertEqual(CP._when(self.rows()[0]["scheduled_for"]), ny(2, 18, 45))

    def test_unticked_account_is_not_queued_and_says_why(self):
        self.approve(accounts=[PID2])
        self.run_q()
        self.assertEqual(self.rows(), [])
        why = json.loads(CAQ.STORE.read_text())["items"][KEY]["reason"]
        self.assertIn("unticked", why)

    def test_gate_refusal_is_kept_and_retried_later(self):
        self.blockers[JOB] = ["the Analyst's audit says redo, not approve: x"]
        self.approve()
        self.run_q()
        self.assertEqual(self.rows(), [])
        self.assertIn("audit", json.loads(CAQ.STORE.read_text())["items"][KEY]["reason"])
        n = len(self.calls)
        self.run_q(now=NOW + timedelta(minutes=5))
        self.assertEqual(len(self.calls), n)                               # not re-checked every minute
        self.blockers[JOB] = []
        self.run_q(now=NOW + timedelta(minutes=CAQ.RETRY_MIN + 1))
        self.assertEqual(len(self.rows()), 1)

    def test_nothing_queued_unless_carousels_post_from_the_phone(self):
        self.p(PR, "live", lambda table=None: False)                     # a queued row would then go to Zernio
        self.approve()
        out = self.run_q()
        self.assertEqual(self.rows(), [])
        self.assertIn("phone", out["queue"]["held"])

    def test_dry_run_writes_nothing(self):
        self.approve()
        before = CP.STATE.read_text()
        out = self.run_q(dry=True)
        self.assertEqual(CP.STATE.read_text(), before)
        self.assertFalse(CAQ.STORE.exists())
        self.assertEqual(out["queue"]["queued"][0]["account"], PID)

    def test_off_switch(self):
        CAQ.STORE.write_text(json.dumps({"on": False}))
        self.approve()
        self.assertEqual(self.run_q(), {"on": False})
        self.assertEqual(self.rows(), [])

    def test_a_planned_end_date_still_open_keeps_its_test(self):
        self.tests[1]["end"] = "2026-12-31"                                  # a planned end, not a close
        self.jobs[JOB]["test_id"] = "camp_0040"
        CP._dump(CP.READY, {"at": NOW.isoformat(), "jobs": self.jobs})
        self.approve()
        self.run_q()
        self.assertEqual(self.rows()[0]["test_id"], "camp_0040")

    def test_test_open_rules(self):
        self.assertFalse(CAQ.test_open(CLOSED, NOW))
        self.assertTrue(CAQ.test_open(OPEN, NOW))
        self.assertFalse(CAQ.test_open({**OPEN, "end": "2026-12-01"}, NOW))           # its end has come
        self.assertFalse(CAQ.test_open({**OPEN, "qualification_read": {"decision": "PASS"}}, NOW))   # odd shape, still decided
        prod = {**OPEN, "ofm_stage": "production", "qualification_read": {"decision": {"value": "WINDOW_OK"}}}
        self.assertTrue(CAQ.test_open(prod, NOW))                                       # a window verdict never ends it
        self.assertFalse(CAQ.test_open({**OPEN, "evidence_domain": None}, NOW))

    def test_one_bad_carousel_does_not_stop_the_rest(self):
        self.add_job(JOB2, "@scarlett.isz.rose", None)
        self.approve()
        self.approve(JOB2)
        real = CP._feed_times

        def feed(pid, skip=""):
            if pid == PID:
                raise RuntimeError("broken record")
            return real(pid, skip)
        self.p(CP, "_feed_times", feed)
        self.run_q()
        self.assertEqual([r["profile_id"] for r in self.rows()], [PID2])
        self.assertIn("broken record", json.loads(CAQ.STORE.read_text())["items"][KEY]["reason"])

class A(QBase):
    """Alarm cards: one per key, owner "ceo" through auto_verdict._card's shape, plain words; hourly."""

    def setUp(self):
        super().setUp()
        self.cards = []
        self.card = lambda title, body, key: self.cards.append((title, body, key)) or {"id": "wp_x"}

    def test_approved_not_queued_48h_raises_one_card_with_the_reason(self):
        self.blockers[JOB] = ["the carousel Test is archived or failed (R-CAROUSEL-POST-GATE)"]
        self.approve(at="2026-11-29T12:00:00Z")                            # 49 h before NOW
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertEqual(len(self.cards), 1)
        title, body, key = self.cards[0]
        self.assertTrue(key.startswith("carq48-"))
        self.assertNotIn("R-", title + body)                                # plain words, no rule codes
        self.assertIn("Elle", body)
        self.assertIn("archived", body)
        CAQ.run(now=NOW + timedelta(hours=2), card=self.card, phone={"known": True, "offline": False})
        self.assertEqual(len(self.cards), 1)                                # once per key, a deleted card never returns

    def test_sent_to_fix_after_a_refusal_raises_no_card(self):
        self.blockers[JOB] = ["x"]
        self.approve(at="2026-11-29T12:00:00Z")
        CAQ.run(now=NOW - timedelta(hours=2), card=self.card, phone={"known": True, "offline": False})   # 47 h: no card yet
        self.approve(at="2026-12-01T12:00:00Z", state="fix")                # then Elle sends it back for a remake
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertEqual(self.cards, [])

    def test_waiting_card_names_the_gate_when_it_holds_the_row(self):
        self.seed_waiting(ny(1, 4, 0))
        self.blockers["j"] = ["R-GRID-TRY: her grid try is being judged: nothing new goes on her grid until it is"]
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertIn("grid try", self.cards[0][1])
        self.assertNotIn("R-", self.cards[0][0] + self.cards[0][1])

    def test_under_48h_no_card(self):
        self.blockers[JOB] = ["x"]
        self.approve(at="2026-11-30T14:00:00Z")
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertEqual(self.cards, [])

    def seed_waiting(self, slot):
        CP._write({"posts": [{"request_id": "autoq:j:EC-1", "kind": "carousel", "job_id": "j", "ec_id": "EC-1", "test_id": None,
                              "grid": True, "profile_id": PID, "status": "queued", "scheduled_for": slot.isoformat(),
                              "at": "2026-11-30T12:00:00Z"}],
                   "config": {"enabled": True}, "config_history": []})

    def test_queued_past_its_slot_with_the_phone_offline(self):
        self.seed_waiting(ny(1, 4, 0))                                     # 4 h before NOW
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": True, "seen_at": "2026-11-28T13:31:32Z"})
        self.assertEqual(len(self.cards), 1)
        title, body, key = self.cards[0]
        self.assertTrue(key.startswith("carwait-"))
        self.assertIn("offline", body)
        self.assertIn("@scarlett.rose.i", body)
        CAQ.run(now=NOW + timedelta(hours=2), card=self.card, phone={"known": True, "offline": True})
        self.assertEqual(len(self.cards), 1)

    def test_phone_online_names_the_poster_switch(self):
        self.seed_waiting(ny(1, 4, 0))
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertIn("poster", self.cards[0][1])

    def test_not_yet_3h_past_its_slot_no_card(self):
        self.seed_waiting(ny(1, 7, 0))                                     # 1 h before NOW
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": True})
        self.assertEqual(self.cards, [])

    def test_the_phone_working_since_the_slot_means_no_card(self):
        self.seed_waiting(ny(1, 4, 0))
        PC.STORE.write_text(json.dumps({"posts": [{"request_id": "x", "status": "posted", "dry_run": False,
                                                   "saved_at": "2026-12-01T10:00:00Z"}]}))
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": False})
        self.assertEqual(self.cards, [])

    def test_alarms_are_checked_hourly_not_every_minute(self):
        CAQ.run(now=NOW, card=self.card, phone={"known": True, "offline": True})
        self.seed_waiting(ny(1, 4, 0))
        CAQ.run(now=NOW + timedelta(minutes=10), card=self.card, phone={"known": True, "offline": True})
        self.assertEqual(self.cards, [])
        CAQ.run(now=NOW + timedelta(minutes=61), card=self.card, phone={"known": True, "offline": True})
        self.assertEqual(len(self.cards), 1)


class G(Base):
    """carousel_post.check / enqueue / _link with a grid post: every dependency stubbed, the gate's own logic real."""

    def setUp(self):
        super().setUp()
        self.p(CP, "_audit_blockers", lambda job_id: [])
        self.p(CP, "_account_alerts", lambda pid, tests: [])
        self.p(CP, "post_accounts_blocker", lambda pid, now=None: None)
        self.p(_MI, "post_problem", lambda account, test_id=None, job_id=None: None)
        self.p(COK, "carousel_ok", lambda job_id, ec_id, both: (True, "approved by Elle"))
        self.p(MG, "registry", lambda: {})
        self.p(MG, "sha_of", lambda p: "s-" + Path(p).name)
        both = {}
        for n in (1, 2, 3):
            f = self.tmp / f"both_{n}.jpg"
            f.write_bytes(b"x" * 10)
            both["s-slide_0%d.png" % n] = {"both_file": str(f), "both_sha": "b%d" % n}
        self.p(MG, "both_image", lambda sha, reg=None: both.get(sha))
        self.p(MG, "check_file", lambda p: None)
        self.hold = False
        self.p(CF, "_grid_hold", lambda pid: self.hold)
        self.ready = {"at": NOW.isoformat(), "jobs": self.jobs}

    def test_grid_post_needs_no_test(self):
        c = CP.check(JOB, "EC-1", "", caption="photo booths 4L", ready=self.ready, grid=True, account=PID)
        self.assertEqual(c["blockers"], [])
        self.assertEqual(c["profile_id"], PID)

    def test_without_grid_a_test_is_still_required(self):
        c = CP.check(JOB, "EC-1", "", caption="photo booths 4L", ready=self.ready)
        self.assertTrue(any(b.startswith("Test not found") for b in c["blockers"]), c["blockers"])

    def test_grid_post_needs_its_account(self):
        c = CP.check(JOB, "EC-1", "", ready=self.ready, grid=True, account="")
        self.assertFalse(c["ok"])

    def test_grid_post_waits_while_her_grid_try_is_judged(self):
        self.hold = True
        c = CP.check(JOB, "EC-1", "", ready=self.ready, grid=True, account=PID)
        self.assertTrue(any("grid try" in b for b in c["blockers"]), c["blockers"])

    def test_grid_post_on_another_account_is_refused(self):
        c = CP.check(JOB, "EC-1", "", ready=self.ready, grid=True, account=PID2)
        self.assertTrue(any("was made for account" in b for b in c["blockers"]), c["blockers"])

    def test_grid_post_keeps_one_a_day(self):
        CP._write({"posts": [{"request_id": "other", "job_id": "j9", "ec_id": "EC-1", "profile_id": PID, "status": "queued",
                              "scheduled_for": ny(1, 18, 45).isoformat()}], "config": {"enabled": True}, "config_history": []})
        c = CP.check(JOB, "EC-1", "", caption="x", scheduled_for=ny(1, 19, 45).isoformat(), ready=self.ready, grid=True,
                     account=PID)
        self.assertTrue(any("1 a day" in b for b in c["blockers"]), c["blockers"])

    def test_enqueue_writes_a_grid_row_and_link_skips_it(self):
        real = datetime.now(UTC)                                            # enqueue's gate reads the clock
        self.p(CP, "_ready", lambda: {**self.ready, "at": real.isoformat()})
        d = (real + timedelta(days=1)).astimezone(NY).date()
        slot = datetime(d.year, d.month, d.day, 18, 45, tzinfo=NY)
        r = CP.enqueue(JOB, "EC-1", "", caption="photo booths 4L", request_id="autoq:" + JOB + ":EC-1",
                       scheduled_for=slot.isoformat(), grid=True, account=PID, from_test="camp_0028")
        self.assertEqual((r["grid"], r["test_id"], r["from_test"], r["profile_id"]), (True, None, "camp_0028", PID))
        row = CP._save(r["request_id"], status="published", post_url="https://x", published_at=NOW.isoformat())
        CP._link(row)
        self.assertEqual(self.S.writes, [])                                # no Test gets a post row

    def test_link_never_touches_a_test_that_closed_while_it_waited(self):
        CP._write({"posts": [{"request_id": "t-row", "job_id": "j", "ec_id": "EC-1", "test_id": "camp_0028", "profile_id": PID,
                              "status": "published", "post_url": "https://x", "published_at": NOW.isoformat()}],
                   "config": {"enabled": True}, "config_history": []})
        row = CP._link(CP._read()["posts"][0])
        self.assertEqual(self.S.writes, [])
        self.assertEqual((row.get("grid"), row.get("from_test"), row.get("test_id")), (True, "camp_0028", None))


class P(Base):
    """pixel_carousels: the phone's plan passes the grid post to the gate and keeps one carousel a New York day per account."""

    def setUp(self):
        super().setUp()
        self.calls, self.pblock = [], {}

        def check(job_id, ec_id, test_id, **kw):
            self.calls.append((job_id, test_id, kw.get("grid"), kw.get("account")))
            b = list(self.pblock.get(job_id, []))
            return {"ok": not b, "blockers": b, "profile_id": kw.get("account") or PID2, "handle": "h",
                    "slides": ["slide_01.png", "slide_02.png"], "both_files": ["/both/1.jpg", "/both/2.jpg"]}
        self.p(CP, "check", check)
        self.p(PC, "_model", lambda job_id: None)

    def row(self, rid, pid, slot, status="queued", grid=True, **kw):
        return {"request_id": rid, "kind": "carousel", "job_id": "job-" + rid, "ec_id": "EC-1", "test_id": None if grid else "t1",
                "grid": grid, "profile_id": pid, "caption": "c", "scheduled_for": slot.isoformat() if slot else None,
                "status": status, "at": "2026-11-30T12:00:00Z", **kw}

    def seed(self, *rows):
        CP._write({"posts": list(rows), "config": {"enabled": True}, "config_history": []})

    def test_plan_passes_the_grid_post_to_the_gate(self):
        self.seed(self.row("g1", PID, ny(1, 8, 0)))
        out = PC.plan(now=NOW)
        self.assertEqual(self.calls, [("job-g1", "", True, PID)])
        self.assertNotIn("blocker", out["rows"][0])

    def test_one_carousel_a_new_york_day_per_account(self):
        self.seed(self.row("g1", PID, ny(1, 7, 0)), self.row("g2", PID, ny(1, 7, 30)), self.row("g3", PID2, ny(1, 7, 0)))
        rows = {r["request_id"]: r for r in PC.plan(now=NOW)["rows"]}
        self.assertNotIn("blocker", rows["g1"])
        self.assertIn("blocker", rows["g2"])
        self.assertEqual(rows["g2"]["slides"], [])
        self.assertNotIn("blocker", rows["g3"])

    def test_an_account_that_posted_today_waits_for_tomorrow(self):
        self.seed(self.row("g0", PID, ny(1, 6, 0), status="published", published_at=ny(1, 7, 0).isoformat()),
                  self.row("g1", PID, ny(1, 7, 30)))
        rows = {r["request_id"]: r for r in PC.plan(now=NOW)["rows"]}
        self.assertIn("blocker", rows["g1"])

    def test_a_late_row_waits_for_the_next_645pm_new_york(self):
        self.seed(self.row("g1", PID, ny(1, 5, 0)))                         # its slot passed while the phone was off
        self.assertEqual(PC.plan(now=NOW)["rows"], [])                      # 8:00 am New York: not now
        rows = PC.plan(now=ny(1, 18, 40).astimezone(UTC))["rows"]
        self.assertEqual([r["request_id"] for r in rows], ["g1"])
        self.assertNotIn("blocker", rows[0])

    def test_a_late_row_gets_its_20_minute_gap_checked_again(self):
        gap = "slot under 20 minutes from another feed upload on this account: Reel r at 2026-12-01T18:50"
        self.seed(self.row("g1", PID, ny(1, 5, 0)), self.row("g2", PID2, ny(1, 18, 45)))
        self.pblock = {"job-g1": [gap], "job-g2": [gap]}
        rows = {r["request_id"]: r for r in PC.plan(now=ny(1, 18, 40).astimezone(UTC))["rows"]}
        self.assertIn("slot under", rows["g1"]["blocker"])                  # late: checked now
        self.assertNotIn("blocker", rows["g2"])                             # on time: checked when queued (as before)

    def test_record_after_its_test_closed_links_no_test(self):
        self.seed(self.row("t1", PID, ny(1, 8, 0), grid=False, test_id="camp_0028"))
        PC.record({"request_id": "t1", "account": PID, "status": "posting", "dry_run": False})
        PC.record({"request_id": "t1", "account": PID, "status": "posted", "dry_run": False, "post_url": "https://x"})
        r = CP._read()["posts"][0]
        self.assertEqual((r["status"], r.get("grid"), r.get("from_test"), r.get("test_id")), ("published", True, "camp_0028", None))
        self.assertEqual(self.S.writes, [])

    def test_record_of_a_grid_post_links_no_test(self):
        self.seed(self.row("g1", PID, ny(1, 8, 0)))
        linked = []
        self.p(PC, "_link", lambda row: linked.append(row["request_id"]))
        PC.record({"request_id": "g1", "account": PID, "status": "posting", "dry_run": False})
        out = PC.record({"request_id": "g1", "account": PID, "status": "posted", "dry_run": False, "post_url": "https://x"})
        self.assertTrue(out["counted"])
        self.assertEqual(CP._read()["posts"][0]["status"], "published")
        self.assertEqual(linked, [])


class W(unittest.TestCase):
    """HoleBot Review -> Carousels: Approve says the carousel queues itself (it no longer waits for the Publisher on a Test)."""

    def test_approve_message(self):
        import review_queue as RQ
        p = Patch()
        try:
            p(RQ, "_carousel_accounts_pick", lambda accounts: None)
            p(RQ, "_log", lambda row: None)
            p(COK, "decide", lambda *a, **k: {"ok": True, "key": KEY, "state": "approved"})
            view = {"items": [{"key": "carousel:" + JOB, "ec_id": "EC-1", "job_id": JOB, "both": ["b1"], "slides": [{}],
                               "maker": "Carousel Maker"}]}
            r = RQ.content_decide("Elle", "carousel:" + JOB, "EC-1", "approve", view=view)
        finally:
            p.undo()
        self.assertTrue(r["ok"])
        self.assertNotIn("Publisher", r["message"])
        self.assertIn("queue", r["message"].lower())


if __name__ == "__main__":
    unittest.main()
