"""Regression tests for Task B root-cause fixes (2026-12-09):
- core/daily_mits.py: removeCalendar=True + member_ok + fallback clearing schedule + multi-title duplicate retirement
- dashboard/wp_autoclose.py: expired daily manual:v231-noqueue-* cards auto-cancelled while today's & other manual cards stay open
- /opt/hole-assistant-mcp/assistant_mcp.py: tool_task_create idempotency dedup
"""
from __future__ import annotations

import sys
import unittest
from unittest import mock

sys.path.insert(0, "/home/admin/reels-expert/core")
sys.path.insert(0, "/home/admin/reels-expert")
sys.path.insert(0, "/opt/hole-assistant-mcp")

import daily_mits as DM
from dashboard import wp_autoclose as WA


class TestDailyMitsIdempotencyFix(unittest.TestCase):
    def test_archive_bot_task_passes_remove_calendar_true_and_member_ok(self):
        calls = []

        def fake_rpc(person, channel, *args, **kw):
            calls.append((person, channel, args, kw))
            return None

        class MinWM:
            def _as_member(self, p):
                return p != "Vincent"

            def _mits_changed(self, p):
                pass

        with mock.patch("self_link.rpc", side_effect=fake_rpc):
            ok_v = DM._archive_bot_task("Vincent", {"id": "t-v-1"}, wm=MinWM())
            ok_e = DM._archive_bot_task("Elle", {"id": "t-e-1"}, wm=MinWM())

        self.assertTrue(ok_v)
        self.assertTrue(ok_e)
        self.assertEqual(calls[0][:3], ("Vincent", "planning:archive-task", ("t-v-1", True)))
        self.assertEqual(calls[0][3].get("member_ok"), False)
        self.assertEqual(calls[1][:3], ("Elle", "planning:archive-task", ("t-e-1", True)))
        self.assertEqual(calls[1][3].get("member_ok"), True)

    def test_archive_bot_task_calendar_error_fallback_clears_schedule(self):
        calls = []

        def fake_rpc(person, channel, *args, **kw):
            calls.append((person, channel, args, kw))
            if channel == "planning:archive-task":
                raise RuntimeError("Calendar is unavailable")
            return {}

        class MinWM:
            def _as_member(self, p):
                return False

            def _mits_changed(self, p):
                pass

        task = {"id": "t-cal-1", "title": "X", "status": "Scheduled", "scheduledStart": "2026-11-20", "scheduledEnd": "2026-11-21"}
        with mock.patch("self_link.rpc", side_effect=fake_rpc):
            DM._archive_bot_task("Vincent", task, wm=MinWM())

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1], "planning:save-task")
        payload = calls[1][2][0]
        self.assertEqual(payload["status"], "Archived")
        self.assertIsNone(payload["scheduledStart"])
        self.assertIsNone(payload["scheduledEnd"])

    def test_prior_bot_clones_retires_matching_and_other_repeated_titles_and_ghosts(self):
        class FakeWM:
            def _person_tasks(self, person):
                return [
                    # Matching today's title -> retire all prior
                    {"id": "reads-1", "title": "Get reads", "holefmMitBy": "COS", "holefmMitText": "Get reads", "priority": "mit", "status": "Scheduled", "scheduledStart": "2026-12-01", "archived": False},
                    {"id": "reads-2", "title": "Get reads", "holefmMitBy": "COS", "holefmMitText": "Get reads", "priority": "mit", "status": "Scheduled", "scheduledStart": "2026-12-02", "archived": False},
                    # Non-matching repeated bot MIT -> retire older, keep newest
                    {"id": "src-1", "title": "Add sources", "holefmMitBy": "COS", "holefmMitText": "Add sources", "priority": "mit", "status": "Scheduled", "scheduledStart": "2026-11-20", "archived": False},
                    {"id": "src-2", "title": "Add sources", "holefmMitBy": "COS", "holefmMitText": "Add sources", "priority": "mit", "status": "Scheduled", "scheduledStart": "2026-11-21", "archived": False},
                    # Half-archived ghost -> retire
                    {"id": "ghost-1", "title": "Old MIT", "holefmMitBy": "COS", "holefmMitText": "Old MIT", "priority": "mit", "status": "Archived", "scheduledStart": "2026-12-04", "archived": False},
                    # Human edited -> never touch
                    {"id": "human-1", "title": "Get reads", "holefmMitBy": "", "priority": "mit", "status": "Scheduled", "scheduledStart": "2026-12-01", "archived": False},
                ]

        old_mod = DM._WM["mod"]
        DM._WM["mod"] = FakeWM()
        try:
            clones = DM._prior_bot_clones("Vincent", "2026-12-09", {"get reads"})
            ids = {c["id"] for c in clones}
        finally:
            DM._WM["mod"] = old_mod

        self.assertEqual(ids, {"reads-1", "reads-2", "src-1", "ghost-1"})


class TestWpAutocloseNoqueue(unittest.TestCase):
    def test_cancels_expired_noqueue_keeps_today_and_other_manual(self):
        fake_rows = [
            {"id": "wp_old_nq", "title": "No Reels queued", "status": "planned", "source_key": "manual:v231-noqueue-116924c82209-2026-12-01", "source_eligible": True},
            {"id": "wp_today_nq", "title": "No Reels queued today", "status": "planned", "source_key": "manual:v231-noqueue-116924c82209-2099-12-31", "source_eligible": True},
            {"id": "wp_other_manual", "title": "Human task", "status": "planned", "source_key": "manual:custom-123", "source_eligible": True},
        ]
        with mock.patch("work_planning.view", return_value={"all_tasks": fake_rows, "revision": 1}):
            res = WA.run(dry=True)

        self.assertEqual([r["task_id"] for r in res], ["wp_old_nq"])
        self.assertEqual(res[0]["status"], "cancelled")


class TestAssistantMcpTaskCreateDedup(unittest.TestCase):
    def test_tool_task_create_deduplicates_identical_open_task(self):
        import assistant_mcp as AM
        existing = [{
            "id": "existing-123",
            "title": "Launch Vivian (M2) Model Birth + pipeline setup",
            "status": "Scheduled",
            "priority": "mit",
            "projectId": None,
            "scheduledStart": "2026-12-09T11:00:00+07:00",
            "scheduledEnd": "2026-12-09T12:00:00+07:00",
            "archived": False,
        }]
        with mock.patch.object(AM, "_load_self_projects_tasks", return_value=([], existing)), \
             mock.patch.object(AM, "_self_rpc_save") as m_save, \
             mock.patch.object(AM, "_audit"):
            out = AM.tool_task_create("ceo", "Vincent", {
                "title": "  Launch Vivian (M2)   Model Birth + pipeline setup ",
                "day": "2026-12-09",
                "start_time": "11:00",
                "duration_min": 60,
                "priority": "mit",
            })
        self.assertTrue(out.get("ok"))
        self.assertTrue(out.get("deduplicated"))
        self.assertEqual(out["task"]["id"], "existing-123")
        m_save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
