"""pfix-1129 C: slot picking fills the account's free slots under the caps in force at run time, and queued (not yet sent) posts move
earlier into free slots.
Measured Nov 29 (/root/ap1129/POST/REPORT.txt): 7 queued camp_0015 posts on @scarlett.isz.rose spread to Dec 2 by the 2-a-day-per-Test
rule while camp_0016's slots on the same account sat empty; next_slot() places only NEW Reels, so once R-POST-CAP (4 per account)
goes live tonight the 7 would still keep their late slots.
Rules: C1 cap 4 in force: queued autopost rows move earlier into free account slots, no day over 4, spacing / windows / lead kept;
C2 no cap in force: the per-Test 2 holds (nothing moves into another Test's day); a row moves only into its own Test's free slot;
C3 sent / uploading / near-due / not-autopost / bonus rows never move, no row is added or removed, a row changed meanwhile is not
moved, a second run moves nothing, dry writes nothing; C4 next_slot with a config without per_account_day reads R-POST-CAP (the
qual_flow / qual_autoschedule callers); C5 another account's rows taken this run do not block this account's slots.
Stubs only: reel_posts read / write patched to memory, the clock fixed. Nothing live is read or written.
Run: python3 tests/test_pfix_reslot_1129.py"""
import copy
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)   # 07:00 New York


def at(day, hm):
    h, m = (int(x) for x in hm.split(":"))
    return datetime(2026, 11 if day == 30 else 12, day if day == 30 else day, h, m, tzinfo=NY).isoformat()


def row(rid, test, when, status="queued", profile="p1", **kw):
    return {"request_id": rid, "test_id": test, "requested_test_id": test, "profile_id": profile, "status": status,
            "scheduled_for": when, "ec_id": "EC-" + rid, "rv_id": "EC-" + rid + "-RV1", **kw}


class Store:
    def __init__(self, posts):
        self.posts = copy.deepcopy(posts)
        self.writes = 0

    def read(self):
        return {"posts": copy.deepcopy(self.posts)}

    def write(self, d):
        self.writes += 1
        self.posts = copy.deepcopy(d["posts"])


def day_of(s):
    return datetime.fromisoformat(s).astimezone(NY).date()


class Base(unittest.TestCase):
    cap = 4

    def run_reslot(self, posts, dry=False, cap="default", store=None):
        self.store = store or Store(posts)
        c = {**AP.cfg(), "per_account_day": self.cap if cap == "default" else cap, "days_ahead": 6}
        with mock.patch.object(RP, "_read", self.store.read), mock.patch.object(RP, "_write", self.store.write), \
                mock.patch.object(AP, "_now", lambda: NOW):
            return AP.reslot(c, dry=dry)

    def check_invariants(self, before, after, cap_acct=None, cap_test=None):
        self.assertEqual(sorted(p["request_id"] for p in before), sorted(p["request_id"] for p in after), "no row added or removed")
        live = [p for p in after if p.get("status") in AP.LIVE_POST and p.get("kind") != "bonus"]
        per_acct, per_test = {}, {}
        for p in live:
            k = (p["profile_id"], day_of(p["scheduled_for"]))
            per_acct[k] = per_acct.get(k, 0) + 1
            kt = (p["test_id"], day_of(p["scheduled_for"]))
            per_test[kt] = per_test.get(kt, 0) + 1
        if cap_acct:
            self.assertTrue(all(n <= cap_acct for n in per_acct.values()), per_acct)
        if cap_test:
            self.assertTrue(all(n <= cap_test for n in per_test.values()), per_test)
        by = {p["request_id"]: p for p in before}
        for p in after:
            b = by[p["request_id"]]
            if p["scheduled_for"] != b["scheduled_for"]:
                self.assertEqual(b["status"], "queued")
                self.assertLess(datetime.fromisoformat(p["scheduled_for"]), datetime.fromisoformat(b["scheduled_for"]))
                self.assertGreaterEqual(datetime.fromisoformat(p["scheduled_for"]), NOW + timedelta(minutes=30))
                self.assertIn(datetime.fromisoformat(p["scheduled_for"]).astimezone(NY).strftime("%H:%M"), AP.DEFAULT["slots_et"])
        ts = sorted(datetime.fromisoformat(p["scheduled_for"]) for p in live if p["profile_id"] == "p1")
        self.assertTrue(all((b - a).total_seconds() >= 20 * 60 for a, b in zip(ts, ts[1:])), ts)


class Reslot(Base):
    # today's picture: Test camp_0015 at 2 a day out to Dec 2, camp_0016 (same account) empty
    POSTS = [row("autopost-a1", "camp_0015", at(30, "18:15")), row("autopost-a2", "camp_0015", at(30, "21:15")),
             row("autopost-a3", "camp_0015", at(1, "18:15")), row("autopost-a4", "camp_0015", at(1, "21:15")),
             row("autopost-a5", "camp_0015", at(2, "18:15"))]

    def test_c1_cap_live_rows_move_earlier_no_day_over_cap(self):
        r = self.run_reslot(self.POSTS)
        moved = {m["request_id"] for m in r["moved"]}
        self.assertTrue({"autopost-a3", "autopost-a4"} <= moved, r)
        after = {p["request_id"]: p["scheduled_for"] for p in self.store.posts}
        self.assertEqual(sum(1 for s in after.values() if day_of(s) == day_of(at(30, "18:15"))), 4, after)
        self.check_invariants(self.POSTS, self.store.posts, cap_acct=4)
        self.assertTrue(all(p.get("rescheduled_from") for p in self.store.posts if p["request_id"] in moved))

    def test_c1_other_tests_rows_count_toward_the_account_cap(self):
        posts = self.POSTS + [row("x-b1", "camp_0016", at(30, "19:45"), status="scheduled"),
                              row("x-b2", "camp_0016", at(30, "22:45"), status="sent")]
        self.run_reslot(posts)
        self.check_invariants(posts, self.store.posts, cap_acct=4)

    def test_c2_no_cap_per_test_two_holds(self):
        r = self.run_reslot(self.POSTS, cap=None)
        self.assertEqual(r["moved"], [], "camp_0015 is full at 2 a day; camp_0016's slots are not its own")
        posts = [row("autopost-a1", "camp_0015", at(30, "18:15")), row("autopost-a3", "camp_0015", at(1, "18:15"))]
        r = self.run_reslot(posts, cap=None)
        self.assertEqual([m["request_id"] for m in r["moved"]], ["autopost-a3"], r)
        self.check_invariants(posts, self.store.posts, cap_test=2)

    def test_c3_never_moves_sent_near_due_foreign_or_bonus(self):
        posts = [row("autopost-u", "camp_0015", at(2, "18:15"), status="uploading"),
                 row("autopost-s", "camp_0015", at(2, "21:15"), status="sent"),
                 row("manual-q", "camp_0015", at(3, "18:15")),
                 row("autopost-bonus", "camp_0015", at(3, "21:15"), kind="bonus"),
                 row("autopost-due", "camp_0015", (NOW + timedelta(minutes=10)).isoformat())]
        r = self.run_reslot(posts)
        self.assertEqual(r["moved"], [], r)
        self.assertEqual(self.store.posts, posts)

    def test_c3_twice_is_same_and_dry_writes_nothing(self):
        self.run_reslot(self.POSTS, dry=True)
        self.assertEqual((self.store.writes, self.store.posts), (0, self.POSTS))
        self.run_reslot(self.POSTS)
        once = copy.deepcopy(self.store.posts)
        r = self.run_reslot(once)
        self.assertEqual(r["moved"], [])
        self.assertEqual(self.store.posts, once)

    def test_c3_row_changed_meanwhile_is_not_moved(self):
        store = Store(self.POSTS)
        reads = {"n": 0}
        orig = store.read

        def read():   # the 2nd read (just before the write) sees a3 being sent
            reads["n"] += 1
            d = orig()
            if reads["n"] >= 2:
                for p in d["posts"]:
                    if p["request_id"] == "autopost-a3":
                        p["status"] = "uploading"
            return d
        store.read = read
        self.run_reslot(self.POSTS, store=store)
        a3 = next(p for p in store.posts if p["request_id"] == "autopost-a3")
        self.assertEqual((a3["status"], a3["scheduled_for"]), ("uploading", at(1, "18:15")))


class NextSlot(unittest.TestCase):
    def test_c4_config_without_the_key_reads_the_live_cap(self):
        c = {k: v for k, v in AP.cfg().items() if k != "per_account_day"}
        c["days_ahead"] = 1
        taken, got = [], []
        with mock.patch.object(RP, "_read", lambda: {"posts": []}), mock.patch.object(AP, "_now", lambda: NOW), \
                mock.patch.object(AP, "post_cap", lambda: 4):
            for _ in range(4):
                s = AP.next_slot("p1", "camp_1", c, taken)
                got.append(s)
                taken.append({"scheduled_for": s, "test_id": "camp_1", "profile_id": "p1"})
        self.assertEqual([day_of(s) for s in got], [day_of(at(30, "18:15"))] * 4, got)

    def test_c5_other_account_taken_rows_do_not_block(self):
        c = {**AP.cfg(), "per_account_day": 4, "days_ahead": 1}
        with mock.patch.object(RP, "_read", lambda: {"posts": []}), mock.patch.object(AP, "_now", lambda: NOW):
            s = AP.next_slot("p1", "camp_1", c, [{"scheduled_for": at(30, "18:15"), "test_id": "camp_9", "profile_id": "p2"}])
        self.assertEqual(s, at(30, "18:15"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
