"""launch1202 CAP-SEND (coordinator Dec 2, from the Nov 29 finding: EC20 from its Nov 27 slot went out Nov 29 on top of four
others). Rules proven on temp files and stubs only (no live state, no network, no Zernio):
 1 the send step counts the Reels that went today (New York day) on that account before EVERY send: on time, overdue, after a
   Zernio payment hold; at the cap (R-POST-CAP) nothing is sent
 2 an over-cap post moves to the first free slot of a later day (slot times in time order, under the cap that day, 20 min from any
   other post of the account) and is never dropped: with no free slot in 14 days it stays queued where it is
 3 a Reel counts on the day it WENT (published / sent), not on its old slot day; Stories, carousels, failed and cancelled rows and
   other accounts never count; no cap in force = today's behaviour
 4 the slot picker (autopost._slot_pick) counts a post that went on the day it went, so it never offers that day back
Run: .venv/bin/python -m unittest tests.test_launch1202_capsend
"""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import send_gate as SG  # noqa: E402
import reel_post as RP  # noqa: E402
import autopost as AP  # noqa: E402

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 29, 14, 31, tzinfo=NY)          # the EC20 moment: Nov 29, 09:31 is too early, use 14:31 NY
SLOTS = ["18:15", "21:15", "19:45", "22:45", "17:15", "20:15"]


def went(i, day="2026-11-29", hm="1{}:00", acct="a", **kw):
    t = datetime.fromisoformat(f"{day}T{hm.format(i)}:00").replace(tzinfo=NY).astimezone(timezone.utc)
    return {"request_id": f"w{i}-{acct}", "profile_id": acct, "status": "published", "published_at": t.isoformat(),
            "scheduled_for": t.isoformat(), **kw}


def rec(**kw):
    return {"request_id": "ec20", "ec_id": "EC20", "rv_id": "EC20-RV1", "profile_id": "a", "status": "queued",
            "scheduled_for": "2026-11-27T21:15:00-05:00", **kw}


class CapCheck(unittest.TestCase):
    def test_overdue_post_at_the_cap_waits_for_tomorrows_first_free_slot(self):
        posts = [went(i) for i in range(4)] + [rec()]
        go, why, nxt = SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)
        self.assertEqual(go, "wait")
        self.assertIn("4 Reels already went", why)
        self.assertEqual(nxt, "2026-11-30T17:15:00-05:00", "the earliest slot time of the next day")

    def test_under_the_cap_sends(self):
        posts = [went(i) for i in range(3)] + [rec()]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)[0], "send")

    def test_a_post_counts_on_the_day_it_went_not_its_old_slot_day(self):
        old_slot = went(1, day="2026-11-27", scheduled_for="2026-11-27T21:15:00-05:00",
                        published_at=datetime(2026, 11, 29, 9, 31, tzinfo=NY).isoformat())
        posts = [went(i) for i in range(3)] + [old_slot, rec()]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)[0], "wait")

    def test_stories_carousels_failed_cancelled_and_other_accounts_never_count(self):
        posts = [went(i) for i in range(3)] + [
            went(5, kind="bonus"), went(6, route="adspower"), went(7, status="failed"), went(8, status="cancelled"),
            went(9, acct="b"), rec()]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)[0], "send")

    def test_unknown_and_sent_rows_count(self):
        posts = [went(0), went(1), went(2, status="sent", published_at=None, sent_at=went(2)["published_at"]),
                 went(3, status="unknown", published_at=None, sent_at=went(3)["published_at"]), rec()]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)[0], "wait")

    def test_a_taken_slot_and_a_full_day_are_skipped(self):
        tomorrow_full = [{"request_id": f"q{i}", "profile_id": "a", "status": "queued",
                          "scheduled_for": f"2026-11-30T{h}:00-05:00"} for i, h in enumerate(("17:15", "18:15", "19:45", "20:15"))]
        posts = [went(i) for i in range(4)] + tomorrow_full + [
            {"request_id": "q9", "profile_id": "a", "status": "queued", "scheduled_for": "2026-12-01T17:15:00-05:00"}, rec()]
        go, _, nxt = SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)
        self.assertEqual(nxt, "2026-12-01T18:15:00-05:00", "Nov 30 is full, Dec 1 17:15 is taken")

    def test_no_free_slot_keeps_it_queued_never_dropped(self):
        posts = [went(i) for i in range(4)] + [rec()]
        go, why, nxt = SG.cap_check(posts[-1], posts, NOW, 4, SLOTS, days=0)
        self.assertEqual((go, nxt), ("wait", None))

    def test_no_cap_in_force_is_todays_behaviour(self):
        posts = [went(i) for i in range(6)] + [rec()]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, None, SLOTS)[0], "send")

    def test_a_bonus_story_row_is_never_held_by_the_reel_cap(self):
        posts = [went(i) for i in range(4)] + [rec(kind="bonus", content_type="story")]
        self.assertEqual(SG.cap_check(posts[-1], posts, NOW, 4, SLOTS)[0], "send")


class SendStep(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.calls = []
        sw = types.SimpleNamespace(held=lambda r, a: None)
        pats = {"STATE": self.tmp / "reel_posts.json", "ZERNIO_RUN": self.tmp / "zernio_reads_run.json", "_ps": lambda: sw,
                "check": lambda *a, **k: (_ for _ in ()).throw(AssertionError("check() reached: the cap did not stop it")),
                "_upload": lambda p: self.calls.append("upload"), "_call": lambda *a, **k: self.calls.append("call") or (500, {})}
        for name, val in pats.items():
            m = mock.patch.object(RP, name, val)
            m.start()
            self.addCleanup(m.stop)
        for name, val in {"post_cap": lambda: 4, "cfg": lambda: {"slots_et": SLOTS}}.items():
            m = mock.patch.object(AP, name, val)
            m.start()
            self.addCleanup(m.stop)

    def write(self, rows):
        (self.tmp / "reel_posts.json").write_text(json.dumps({"posts": rows}))

    def row(self, rid):
        return next(p for p in json.loads((self.tmp / "reel_posts.json").read_text())["posts"] if p["request_id"] == rid)

    def today_went(self, n):
        now = datetime.now(timezone.utc)
        return [{"request_id": f"w{i}", "profile_id": "a", "status": "published",
                 "published_at": (now - timedelta(minutes=i)).isoformat()} for i in range(n)]

    def test_send_at_the_cap_moves_the_post_and_calls_nothing(self):
        self.write(self.today_went(4) + [rec()])
        out = RP._send("ec20")
        self.assertEqual(self.calls, [])
        r = self.row("ec20")
        self.assertEqual(r["status"], "queued")
        self.assertEqual(r["rescheduled_from"], "2026-11-27T21:15:00-05:00")
        self.assertGreater(datetime.fromisoformat(r["scheduled_for"]).astimezone(NY).date(), datetime.now(NY).date())
        self.assertIn("R-POST-CAP", out.get("held") or "")

    def test_a_retry_after_the_payment_hold_is_counted_too(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        self.write(self.today_went(4) + [rec(pay_held_at=old, pay_error="HTTP 402")])
        RP._send("ec20")
        self.assertEqual(self.calls, [])
        self.assertTrue(self.row("ec20").get("rescheduled_from"))

    def test_under_the_cap_the_send_goes_on(self):
        self.write(self.today_went(3) + [rec()])
        with self.assertRaises(AssertionError):   # it reached check(): the cap let it through
            RP._send("ec20")


class SlotPick(unittest.TestCase):
    def test_slot_picker_counts_a_post_on_the_day_it_went(self):
        fixed = datetime(2026, 12, 2, 8, 0, tzinfo=NY)   # 8 am New York: every slot of the day is still ahead
        today = fixed.date()
        t = lambda h: datetime(today.year, today.month, today.day, h, 0, tzinfo=NY).isoformat()
        posts = [{"request_id": f"p{i}", "profile_id": "a", "status": "published", "test_id": "T", "scheduled_for": t(1),
                  "published_at": t(1 + i)} for i in range(3)]
        posts.append({"request_id": "ec20", "profile_id": "a", "status": "published", "test_id": "T",
                      "scheduled_for": (fixed - timedelta(days=2)).isoformat(), "published_at": t(5)})
        c = {**AP.DEFAULT, "per_account_day": 4, "lead_min": 0, "days_ahead": 3}
        with mock.patch.object(AP, "_held_by_others", lambda *a, **k: None), \
                mock.patch.object(AP, "_now", lambda: fixed.astimezone(timezone.utc)):
            slot = AP._slot_pick("a", "T", c, posts)
        self.assertGreater(datetime.fromisoformat(slot).astimezone(NY).date(), today, "today already has 4")


if __name__ == "__main__":
    unittest.main()
