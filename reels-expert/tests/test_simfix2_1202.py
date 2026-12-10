"""simfix2-1202 SIM-7 (Dec 2): the Production credit floor binds on every Stage A job, not once per hand-out.

Stress test, SIM_REPORT section 8: autoloop asked next_test.test_credit_room() once before handing a Stage A batch (MAKE_REELS) to the
Producer, and the Producer then made the whole batch: 53% of Stage A jobs started past the room, and Production's share of credits rose
only from 6% to 9%, not to the 30% floor. Now the hand-out carries the room: the hourly MAKE_REELS action and its bot to-do carry
max_reels (the test credit room n: how many test Reel jobs fit today), and the Producer's MAKE_REELS wake line (job_preflight.label)
names at most that many Reels to start; the rest wait for the next day's room. n None (no caps file) = as before.
Decided under Vincent's delegation (Dec 2: "decide the rest yourself all of it base on our goals visions").
Fakes only: nothing here reads or writes live state."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import job_preflight as JP  # noqa: E402
import next_test as NT  # noqa: E402
import state as S  # noqa: E402
import test_close as TC  # noqa: E402

UTC = timezone.utc
CAMP = {"id": "camp_s", "ofm_stage": "stage_a", "profile_id": "ig_t", "start": "2026-11-20", "target_reel_count": 6,
        "strategy_cluster": {"id": "V-1"}}
NOW = datetime(2026, 11, 26, 6, 0, tzinfo=UTC)          # inside the short-of-Reels limit: the test is still being made
SIX = [{"rv": f"camp_s-EC{i // 2 + 1}-RV{i % 2 + 1}", "why": "can start", "who": ""} for i in range(6)]


def plan(room, camp=None):
    g = {"test_id": "camp_s", "stage": (camp or CAMP)["ofm_stage"], "account": "ig_t", "steps": []}
    step = {"code": "FINISH_SAMPLE", "title": "finish", "why": "short"}
    with mock.patch.object(A, "_short_of_reels", lambda tid: True), mock.patch.object(S, "get_campaign", lambda tid: dict(camp or CAMP)), \
            mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)), mock.patch.object(TC, "_now", lambda: NOW), \
            mock.patch.object(TC, "on", lambda key: False), mock.patch.object(A, "_reels_made", lambda camp: 2), \
            mock.patch.object(NT, "test_credit_room", lambda now=None: room):
        return A.plan(g, step, A.DEFAULT_RULES)


def label(room, camp=CAMP, lines=None, asked=None):
    def ask(now=None):
        if asked is not None:
            asked.append(1)
        if isinstance(room, Exception):
            raise room
        return room
    getc = (lambda tid: dict(camp)) if not isinstance(camp, Exception) else mock.Mock(side_effect=camp)
    with mock.patch.object(JP, "test_lines", lambda tid, limit=12: lines or {"startable": list(SIX), "blocked": []}), \
            mock.patch.object(S, "get_campaign", getc), mock.patch.object(NT, "test_credit_room", ask):
        return JP.label("camp_s")


class HandOut(unittest.TestCase):
    def test_s7_the_hand_out_carries_the_room(self):
        a = plan({"ok": True, "n": 3, "why": None})
        self.assertEqual(("bot", "MAKE_REELS", "Producer"), (a.get("kind"), a.get("code"), a.get("bot")))
        self.assertEqual(3, a.get("max_reels"), "red: the hand-out did not say how many test Reel jobs fit today")
        self.assertIn("at most today's test credit room", a.get("summary"))
        self.assertIn("next day's room", a.get("summary"))
        self.assertNotIn("3", a.get("summary"), "the number lives on the to-do and the wake line, never in a card title that is "
                                                "reopened on later days")

    def test_s7_no_caps_file_is_as_before(self):
        a = plan({"ok": True, "n": None, "why": None})
        self.assertEqual("MAKE_REELS", a.get("code"))
        self.assertIsNone(a.get("max_reels"), "no credit limit written = no room to carry")
        self.assertTrue(a.get("summary", "").startswith("make and post this Test's remaining Reels (camp_s): same stories"), a.get("summary"))

    def test_s7_a_room_of_0_still_holds_the_hand_out(self):
        a = plan({"ok": False, "n": 0, "why": "credit cap: 105 of 150 used, 45 kept for Production"})
        self.assertEqual("wait", a.get("kind"))
        self.assertNotIn("max_reels", a)

    def test_s7_the_bot_to_do_keeps_the_room(self):
        a = plan({"ok": True, "n": 3, "why": None})
        t = A._bot_task(a)
        self.assertEqual(3, t.get("max_reels"), "red: the hourly to-do list dropped the room on its way to the Producer")
        self.assertEqual({"id", "test_id", "code", "bot", "summary", "why", "max_reels"}, set(t))
        self.assertEqual({"id": "x", "test_id": "t", "code": "C", "bot": "Producer", "summary": "s", "why": "w", "max_reels": None},
                         A._bot_task({"id": "x", "test_id": "t", "code": "C", "bot": "Producer", "summary": "s", "why": "w",
                                      "kind": "bot", "rule": "R6"}), "other to-dos: the same keys as before, max_reels None")


class WakeLine(unittest.TestCase):
    def test_s7_the_wake_line_names_at_most_the_room(self):
        s = label({"ok": True, "n": 2, "why": None})
        self.assertTrue(s.startswith("Today at most 2 (test credit room"), "red: the Producer's line asked for every missing Reel: " + s)
        self.assertTrue(s.endswith("Start now: EC1-RV1, EC1-RV2"), s)
        self.assertNotIn("EC2-RV1", s, "only as many as the room")
        self.assertIn("next day's room", s[:140], "the wake shows the first 140 characters")
        self.assertLessEqual(len(s), 200)

    def test_s7_a_room_wider_than_the_list_lists_up_to_6_as_before(self):
        s = label({"ok": True, "n": 9, "why": None})
        self.assertIn("EC3-RV2", s)
        self.assertLessEqual(len(s), 200)

    def test_s7_no_room_starts_none(self):
        s = label({"ok": False, "n": 0, "why": "credit cap: 105 of 150 used, 45 kept for Production"})
        self.assertTrue(s.startswith("No test credit room today"), s)
        self.assertIn("Start now: none", s)
        self.assertNotIn("EC1-RV1", s)
        s = label(RuntimeError("ledger"))
        self.assertIn("Start now: none", s, "a room that cannot be asked releases nothing (fail closed)")

    def test_s7_no_caps_file_is_as_before(self):
        s = label({"ok": True, "n": None, "why": None})
        self.assertEqual("Start now: EC1-RV1, EC1-RV2, EC2-RV1, EC2-RV2, EC3-RV1, EC3-RV2", s)

    def test_s7_production_reels_never_ask_the_test_room(self):
        asked = []
        s = label({"ok": True, "n": 1, "why": None}, camp={**CAMP, "ofm_stage": "production"}, asked=asked)
        self.assertEqual([], asked, "Production may use the whole cap: its line is as before")
        self.assertTrue(s.startswith("Start now: EC1-RV1"), s)
        asked = []
        label({"ok": True, "n": 1, "why": None}, camp={**CAMP, "ofm_stage": "usr_repair", "repair_of_stage": "production"}, asked=asked)
        self.assertEqual([], asked, "a Production US repair is Production work (autoloop runs it as R6)")

    def test_s7_a_test_that_cannot_be_read_asks_the_room(self):
        s = label({"ok": True, "n": 1, "why": None}, camp=OSError("campaigns unreadable"))
        self.assertTrue(s.startswith("Today at most 1"), "unknown stage = the stricter line: " + s)
        s = label({"ok": True, "n": 1, "why": None}, camp={})
        self.assertTrue(s.startswith("Today at most 1"), "a Test not found = the stricter line: " + s)

    def test_s7_blocked_reels_still_named(self):
        lines = {"startable": list(SIX[:3]), "blocked": [{"rv": "camp_s-EC3-RV2", "why": "at the render limit (2 paid renders)",
                                                           "who": "Vincent: render-limit card in Decisions"}]}
        s = label({"ok": True, "n": 1, "why": None}, lines=lines)
        self.assertIn("Start now: EC1-RV1.", s)
        self.assertIn("Do NOT start 1: EC3-RV2", s)
        self.assertLessEqual(len(s), 200)


if __name__ == "__main__":
    unittest.main()
