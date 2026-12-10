"""codefix-1129 FIX B: an autopilot hold has a `since` and a watcher (audit /root/ap1129/CODEAUDIT/AUDIT.txt risk 1).
 B1 content_autopilot._hold_rows: a new hold gets since=now; the same (model, part) keeps its since when its words change;
    an old row with first_at and no since reads since=first_at; nothing at all = first seen now
 B2 auto_tests.slot_wait_since: a slot plan "waits" line keeps the since of the same (account, cluster) wait; a new one = now;
    other error rows are untouched
 B3 stuck_watch.hold_rows: only current holds (ledger holds + slot plan waits of the LAST auto_tests run); since falls back to
    the watch's own first-seen memory, then now; a cleared hold drops out of the memory
 B4 a hold under HOLD_STALE_H (48 h DEFAULT) raises nothing; over it raises ONE card; the next runs (same hold) make no second card
 B5 owner from core/autopilot_scope: carousel grid -> Elle (coo); words are plain (no M1 / C5 codes in the title)
 B6 break: words that change every run do not reset the age (a since keyed on the words would never reach 48 h)
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import content_autopilot as CA  # noqa: E402
import auto_tests as AT  # noqa: E402
import stuck_watch as SW  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeBoard:
    """auto_verdict._card twin: one card per key, a second call with the same key returns the first card."""
    def __init__(self):
        self.cards = {}

    def __call__(self, kind, owner, title, details, tid, key, live, links_ok=True, notice=False):
        if key in self.cards:
            return self.cards[key]
        self.cards[key] = {"id": f"task_{len(self.cards) + 1}", "owner": owner, "title": title, "details": details}
        return self.cards[key]


def wait_row(c, at, pid="p1", acct="@a"):
    return {"stage": "stage_a", "profile_id": pid, "account": acct, "cluster": c, "via": "slot plan",
            "error": f"slot plan lane {c} waits: camp_1 runs on this account", "at": at}


class HoldSince(unittest.TestCase):
    def test_b1_hold_rows_since(self):
        new = CA._hold_rows([], [{"model": "M1", "part": "grid", "why": "a"}], T0)
        self.assertEqual(new[0]["since"], iso(T0))
        later = CA._hold_rows(new, [{"model": "M1", "part": "grid", "why": "b (words changed)"}], T0 + timedelta(hours=5))
        self.assertEqual(later[0]["since"], iso(T0))
        old = [{"model": "M1", "part": "grid", "why": "x", "first_at": "2026-11-20T00:00:00Z", "last_at": "2026-11-21T00:00:00Z"}]
        self.assertEqual(CA._hold_rows(old, [{"model": "M1", "part": "grid", "why": "x"}], T0)[0]["since"], "2026-11-20T00:00:00Z")
        self.assertEqual(CA._hold_rows(old, [{"model": "M2", "part": "grid", "why": "x"}], T0)[0]["since"], iso(T0))

    def test_b2_slot_wait_since(self):
        prev = [wait_row("C5", "2026-11-26T10:00:00Z"), {"account": "@b", "error": "other", "at": "2026-11-26T10:00:00Z"}]
        got = AT.slot_wait_since(prev, [wait_row("C5", iso(T0)), wait_row("C9", iso(T0)), {"account": "@b", "error": "other", "at": iso(T0)}],
                                 iso(T0))
        self.assertEqual(got[0]["since"], iso(T0), "an old row with no since: first seen now")
        t1 = iso(T0 + timedelta(hours=1))
        got2 = AT.slot_wait_since(prev + got, [wait_row("C5", t1)], t1)
        self.assertEqual(got2[0]["since"], iso(T0))
        self.assertEqual(got[1]["since"], iso(T0))
        self.assertNotIn("since", got[2])


class Watch(unittest.TestCase):
    def setUp(self):
        self.led = {"holds": [{"model": "M1", "part": "grid", "why": "no single girl has 6 usable carousels", "since": iso(T0)}]}
        t50 = iso(T0 + timedelta(hours=50))
        self.log = {"last_run": t50, "errors": [wait_row("C5", t50), wait_row("C7", iso(T0), pid="p2", acct="@b")]}   # C7: an older run

    def test_b3_rows_current_and_memory(self):
        now = T0 + timedelta(hours=50)
        rows, seen = SW.hold_rows(self.led, self.log, {}, now)
        self.assertEqual({r["key"] for r in rows}, {"content_autopilot|M1|grid", "slot_plan|p1|C5"})
        sp = next(r for r in rows if r["key"] == "slot_plan|p1|C5")
        self.assertEqual(sp["since"], iso(now), "no since anywhere: first seen now")
        rows2, seen2 = SW.hold_rows(self.led, self.log, seen, now + timedelta(hours=3))
        self.assertEqual(next(r for r in rows2 if r["key"] == "slot_plan|p1|C5")["since"], iso(now), "memory keeps first seen")
        _r, seen3 = SW.hold_rows({"holds": []}, {"last_run": "x", "errors": []}, seen2, now)
        self.assertEqual(seen3, {}, "a cleared hold leaves the memory")

    def test_b4_one_card_no_repeat_and_line(self):
        board = FakeBoard()
        rows, _ = SW.hold_rows(self.led, self.log, {}, T0 + timedelta(hours=47))
        self.assertEqual(SW.stale_holds(rows), [], "47 h < 48 h default: nothing")
        self.assertIsNone(SW.hold_line([]))
        rows, _ = SW.hold_rows(self.led, self.log, {}, T0 + timedelta(hours=50))
        st = SW.stale_holds(rows)
        self.assertEqual([r["key"] for r in st], ["content_autopilot|M1|grid"])
        self.assertEqual(len(SW.hold_cards(st, card=board)), 1)
        self.assertEqual(len(board.cards), 1)
        for h in (51, 90):
            SW.hold_cards(SW.stale_holds(SW.hold_rows(self.led, self.log, {}, T0 + timedelta(hours=h))[0]), card=board)
        self.assertEqual(len(board.cards), 1, "the same hold never makes a second card")
        self.assertIn("48 h", SW.hold_line(st)["title"])

    def test_b5_owner_and_plain_words(self):
        board = FakeBoard()
        rows, _ = SW.hold_rows(self.led, self.log, {}, T0 + timedelta(hours=50))
        SW.hold_cards(SW.stale_holds(rows), card=board)
        c = next(iter(board.cards.values()))
        self.assertEqual(c["owner"], "coo", "carousel grid = Elle (autopilot_scope carousels)")
        self.assertNotIn("M1", c["title"])
        self.assertIn("default", c["details"].lower())

    def test_b6_break_changing_words_keep_age(self):
        led = {"holds": []}
        t = T0
        for i in range(60):   # the hourly run; the words change every hour (counts inside the reason)
            led["holds"] = CA._hold_rows(led["holds"], [{"model": "M1", "part": "grid", "why": f"only {i % 7} of 6 ready"}], t)
            t += timedelta(hours=1)
        rows, _ = SW.hold_rows(led, {}, {}, t)
        self.assertEqual(len(SW.stale_holds(rows)), 1, rows)


if __name__ == "__main__":
    unittest.main()
