"""simfix-1202 (Dec 2): two Stage A machine-logic defects found by the stress-test simulation (tools/sim_loop, SIM_REPORT findings 2, 3).
Decided under Vincent's delegation (Dec 2: "decide the rest yourself all of it base on our goals visions").

  SIM-1 the R-NORESULT "short of Reels" clock counted no making or review time (start + 3 posting days + 48 h + 12 h = 5.5 days), so most
        Stage A tests voided themselves while the Producer was still making their Reels. Now: a test short of Reels gets its own limit,
        start + N days (setting stagea_short_days, default 10, a GUESS); the read itself stays 48 h after the last Reel. Its close says
        "Reels never made: Making" and its owner is Making, never the vertical (stored on the decision; no card for Elle).
  SIM-2 a Stage A batch under the 3,000 combined-reach floor waited for reach forever (AWAIT_REACH) and blocked the account's test slot.
        Now (setting reach_floor_close, OFF = as before): once every Reel is posted and read, and its last Reel is N days old (setting
        stagea_reach_wait_days, default 7), the batch closes as an attention FAIL and the vertical swaps (the same park as any attention
        fail, R-STAGEA-SWAP). Never on an account with a health or mapping hold.
Temp files and fakes only: nothing here reads or writes live state."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import test_close as TC  # noqa: E402
import autoloop as A  # noqa: E402

UTC = timezone.utc
CAMP = {"id": "camp_s", "ofm_stage": "stage_a", "profile_id": "ig_t", "start": "2026-11-20", "target_reel_count": 6,
        "strategy_cluster": {"id": "V-1"}}


class Box(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.p = mock.patch.object(TC, "STATE", self.d)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def setting(self, **kw):
        (self.d / "upstream.json").write_text(json.dumps({"settings": kw}))


# ---------------------------------------------------------------- SIM-1 the short-of-Reels clock
class ShortClock(Box):
    def test_s1_written_due_is_its_start_plus_the_limit(self):
        self.assertEqual(datetime(2026, 11, 30, tzinfo=UTC), TC.written_due(CAMP, 10),
                         "red: the old clock was start + 3 posting days + 48 h + 12 h (Nov 25 12:00)")
        self.assertIsNone(TC.written_due({"id": "x", "start": "2026-11-20"}, 10), "no design = no due (never guessed)")
        self.assertIsNone(TC.written_due({"id": "x", "target_reel_count": 6}, 10), "no start = no due (never guessed)")

    def test_s1_clock_starts_at_the_later_of_its_start_day_and_its_creation(self):
        made_late = dict(CAMP, created="2026-11-20T21:00:00")      # made at 21:00 on its start day: not charged for the hours before
        self.assertEqual(datetime(2026, 11, 30, 21, 0, tzinfo=UTC), TC.written_due(made_late, 10))
        planned_later = dict(CAMP, start="2026-11-23", created="2026-11-20T09:00:00")   # planned to start later: counted from its start
        self.assertEqual(datetime(2026, 12, 3, tzinfo=UTC), TC.written_due(planned_later, 10))

    def test_s1_the_limit_is_a_setting_default_10_days(self):
        self.setting()
        self.assertEqual(10.0, TC.setting_num(TC.SHORT_DAYS, TC.DEFAULT_SHORT_DAYS))
        self.setting(stagea_short_days=14)
        self.assertEqual(14.0, TC.setting_num(TC.SHORT_DAYS, TC.DEFAULT_SHORT_DAYS))
        for bad in (True, "ten", -3, 0, None, 1e9):
            self.setting(stagea_short_days=bad)
            self.assertEqual(10.0, TC.setting_num(TC.SHORT_DAYS, TC.DEFAULT_SHORT_DAYS), bad)
        (self.d / "upstream.json").write_text('{"settings": {"stagea_short_days": Infinity}}')   # Python's JSON reader accepts it
        self.assertEqual(10.0, TC.setting_num(TC.SHORT_DAYS, TC.DEFAULT_SHORT_DAYS), "red: Infinity overflowed the clock")

    def test_s1_times_are_converted_to_utc(self):
        t = TC.last_post_at([{"published_at": "2026-11-20T17:00:00-05:00"}])
        self.assertEqual("2026-11-20 22:00:00+00:00", str(t), "red: a -05:00 time was labelled UTC unconverted")

    def test_s1_short_past_due_names_making_as_the_owner(self):
        self.setting(noresult_when_short=True)
        with mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)):
            past, due, why = TC.short_past_due(CAMP, datetime(2026, 11, 26, 6, 0, tzinfo=UTC))
            self.assertFalse(past, "red: day 6 is past the old 5.5-day clock while the Producer is still making")
            self.assertEqual(datetime(2026, 11, 30, tzinfo=UTC), due)
            past, due, why = TC.short_past_due(CAMP, datetime(2026, 11, 30, 1, 0, tzinfo=UTC))
            self.assertTrue(past)
            self.assertTrue(why.startswith("Reels never made: Making"), why)
            self.assertIn("written time", why)

    def _plan(self, now, made=2, room=None):
        g = {"test_id": "camp_s", "stage": "stage_a", "account": "ig_t", "steps": []}
        step = {"code": "FINISH_SAMPLE", "title": "finish", "why": "short"}
        import state as S
        import next_test as NT
        room = room or {"ok": True, "n": 3, "why": None}
        counted = []
        with mock.patch.object(A, "_short_of_reels", lambda tid: True), mock.patch.object(S, "get_campaign", lambda tid: dict(CAMP)), \
                mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)), mock.patch.object(TC, "_now", lambda: now), \
                mock.patch.object(A, "_reels_made", lambda camp: counted.append(1) or made), \
                mock.patch.object(NT, "test_credit_room", lambda now=None: room):
            a = A.plan(g, step, A.DEFAULT_RULES)
        self.counted = len(counted)
        return a

    def test_s1_ready_rvs_counts_made_reels_waiting_for_their_slot(self):
        mine = {"test_assignments": [{"test_id": "camp_s"}]}
        cards = [{"id": "EC1", "workspace": mine, "variants": [
                     {"id": "RV1", "output": "a.mp4", "qa_status": "passed"},                  # made, waiting: counts
                     {"id": "RV2", "output": "b.mp4", "published_url": "https://x"},           # posted: counted elsewhere
                     {"id": "RV3"}]},                                                          # not made yet
                 {"id": "EC2", "workspace": mine, "variants": [
                     {"id": "RV4", "output": "c.mp4", "qa_status": "failed"},                  # failed its check
                     {"id": "RV5", "output": "d.mp4"},                                         # rejected in Review (held)
                     {"id": "RV6", "output": "e.mp4", "qa_status": "needs_review"}]},          # sent to Zernio already (counted)
                 {"id": "EC3", "workspace": {"test_assignments": [{"test_id": "camp_s"}, {"test_id": "camp_x"}]},
                  "variants": [{"id": "RV7", "output": "f.mp4"}]},                             # two tests: autopost never posts it
                 {"id": "EC4", "workspace": {**mine, "archived_at": "2026-11-21"}, "variants": [{"id": "RV8", "output": "g.mp4"}]},
                 {"id": "EC5", "workspace": {"test_assignments": [{"test_id": "camp_x"}]}, "variants": [{"id": "RV9", "output": "h"}]}]
        self.assertEqual(["RV1"], TC.ready_rvs("camp_s", cards, {"RV5": "rejected in Review by Elle"}, {"RV6"}))

    def test_s1_sample_coverage_names_the_reels_it_counts(self):
        import next_test as NT
        root = Path(tempfile.mkdtemp())
        (root / "state").mkdir()
        (root / "state" / "reel_posts.json").write_text(json.dumps({"posts": [
            {"test_id": "camp_s", "rv_id": "RV2", "status": "published", "published_at": "2026-11-22T22:00:00Z"},
            {"test_id": "camp_s", "rv_id": "RV6", "status": "sent", "scheduled_for": "2026-11-23T22:00:00Z"},
            {"test_id": "camp_x", "rv_id": "RV9", "status": "sent"}]}))
        (root / "state" / "episode_cards.json").write_text(json.dumps({"cards": []}))
        with mock.patch.object(NT, "ROOT", root):
            cov = NT.sample_coverage(dict(CAMP))
        self.assertEqual((1, 1, ["RV2"], ["RV6"]), (cov["published"], cov["scheduled"], cov.get("published_rvs"), cov.get("scheduled_rvs")))

    def test_s1_reels_made_adds_the_ones_waiting_for_their_slot(self):
        import next_test as NT
        import reel_workspace as RW
        import review_queue as RQ
        mine = {"test_assignments": [{"test_id": "camp_s"}]}
        cards = [{"id": "EC1", "workspace": mine, "variants": [{"id": "RV1", "output": "a"}, {"id": "RV2", "output": "b",
                                                                                              "published_url": "u"}]},
                 {"id": "EC2", "workspace": mine, "variants": [{"id": "RV5", "output": "d"}, {"id": "RV6", "output": "e"}]}]
        cov = {"want": 6, "published": 2, "scheduled": 1, "published_rvs": ["RV2", "RVx"], "scheduled_rvs": ["RV6"]}
        root = Path(tempfile.mkdtemp())
        (root / "state").mkdir()
        (root / "state" / "reel_posts.json").write_text(json.dumps({"posts": []}))
        (root / "state" / "episode_cards.json").write_text(json.dumps({"cards": cards}))
        with mock.patch.object(NT, "ROOT", root), mock.patch.object(RW, "CARDS", root / "state" / "episode_cards.json"), \
                mock.patch.object(NT, "sample_coverage", lambda camp: cov), mock.patch.object(RW, "_read", lambda: {"cards": cards}), \
                mock.patch.object(RQ, "autopost_view", lambda: ({"RV5": "rejected in Review by Elle"}, {})):
            self.assertEqual(4, A._reels_made(dict(CAMP)), "2 posted + 1 sent + RV1 made and waiting")
            with mock.patch.object(NT, "sample_coverage", side_effect=OSError("unreadable")):
                self.assertIsNone(A._reels_made(dict(CAMP)), "unreadable = None, never a guess")
            (root / "state" / "reel_posts.json").unlink()
            self.assertIsNone(A._reels_made(dict(CAMP)), "red: a missing post queue was counted as zero Reels")

    def test_s1_made_reels_waiting_to_post_are_not_short(self):
        with mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)):
            past, due, why = TC.short_past_due(CAMP, datetime(2026, 12, 1, tzinfo=UTC), made=6)
            self.assertFalse(past, "red: Reels made and waiting for their posting slot were voided as never made")
            self.assertIn("made", why)
            self.assertTrue(TC.short_past_due(CAMP, datetime(2026, 12, 1, tzinfo=UTC), made=5)[0])

    def test_s1_plan_keeps_a_test_whose_reels_are_made_and_holds_one_it_cannot_count(self):
        self.setting(noresult_when_short=True)
        self.assertEqual("MAKE_REELS", self._plan(datetime(2026, 12, 1, tzinfo=UTC), made=6).get("code"))
        a = self._plan(datetime(2026, 12, 1, tzinfo=UTC), made=None)
        self.assertEqual("wait", a.get("kind"), "red: an uncountable test was closed as 'Reels never made' on the clock alone")
        self.assertIn("could not be counted", a.get("summary"))
        self.assertNotIn("value", a)

    def test_s1_reels_are_counted_only_once_the_clock_is_up(self):
        self.setting(noresult_when_short=True)
        self._plan(datetime(2026, 11, 26, 6, 0, tzinfo=UTC))
        self.assertEqual(0, self.counted, "inside its limit nothing is counted (the hourly run stays light)")
        self._plan(datetime(2026, 11, 30, 1, 0, tzinfo=UTC))
        self.assertEqual(1, self.counted)

    def test_s1_hourly_plan_keeps_making_on_day_6_and_closes_after_the_limit(self):
        self.setting(noresult_when_short=True)
        self.assertEqual("MAKE_REELS", self._plan(datetime(2026, 11, 26, 6, 0, tzinfo=UTC)).get("code"),
                         "red: the old clock voided the test on day 5.5")
        a = self._plan(datetime(2026, 11, 30, 1, 0, tzinfo=UTC))
        self.assertEqual(("NO_RESULT", "NO_RESULT", "decide"), (a.get("code"), a.get("value"), a.get("kind")))
        self.assertEqual("Making", a.get("miss_owner"))
        self.assertTrue(a.get("basis", "").startswith("Reels never made: Making"), a.get("basis"))
        self.assertIn("NO RESULT (not a measured fail)", a.get("basis"))
        self.assertNotIn("fix_owner", a, "the Making owner never writes Elle's phone card")

    # ---------------------------------------------------------------- SIM-4b the Production credit floor binds on test Reels
    def test_s4_credit_room_is_asked_of_the_job_starter_as_a_test(self):
        import job_starter as JS
        import next_test as NT
        seen, got = [], []
        for room, ok in (({"n": 0, "why": "credit cap: 105 of 150 used, 45 kept for Production"}, False), ({"n": None}, True),
                         ({"n": 2}, True)):
            with mock.patch.object(JS, "credit_room", lambda now=None, kind="production", **k: seen.append(kind) or room):
                got.append(NT.test_credit_room())
            self.assertEqual(ok, got[-1]["ok"], room)
        self.assertEqual({"test"}, set(seen), "red: a test start must ask as kind 'test' (the floor binds only there)")
        self.assertIn("kept for Production", got[0]["why"], "the reason travels as written")
        with mock.patch.object(JS, "credit_room", side_effect=RuntimeError("ledger")):
            self.assertFalse(NT.test_credit_room()["ok"], "a room that cannot be asked releases nothing")

    def test_s4_make_reels_waits_while_production_keeps_its_floor(self):
        self.setting(noresult_when_short=True)
        held = {"ok": False, "n": 0, "why": "credit cap: 105 of 150 Higgsfield credits used today (UTC), 45 kept for Production"}
        a = self._plan(datetime(2026, 11, 26, 6, 0, tzinfo=UTC), room=held)
        self.assertEqual("wait", a.get("kind"), "red: the Producer was handed test Reel jobs past the Production floor")
        self.assertNotEqual("bot", a.get("kind"))
        self.assertIn("kept for Production", a.get("why"))
        self.assertEqual("MAKE_REELS", self._plan(datetime(2026, 11, 26, 6, 0, tzinfo=UTC)).get("code"), "room = as before")
        late = self._plan(datetime(2026, 11, 30, 1, 0, tzinfo=UTC), room=held)
        self.assertEqual("NO_RESULT", late.get("code"), "the short-of-Reels clock still closes a test past its limit")

    def test_s1_the_owner_is_stored_on_the_decision(self):
        read, _hist = TC.no_result_read(dict(CAMP), "Reels never made: Making", "rule R2", datetime(2026, 11, 30, tzinfo=UTC),
                                        owner="Making")
        self.assertEqual("Making", read["decision"].get("owner"))
        read2, _ = TC.no_result_read(dict(CAMP), "no numbers", "rule R2", datetime(2026, 11, 30, tzinfo=UTC))
        self.assertNotIn("owner", read2["decision"], "other no-result closes are unchanged")

    def test_s1_execute_passes_the_owner_through_and_writes_no_card(self):
        got = {}

        def fake_write(test_id, basis, by, now=None, S=None, replace=(), at=None, note="", owner=None):
            got.update(test_id=test_id, by=by, owner=owner)
            return {"value": "NO_RESULT"}
        a = {"id": "camp_s:NO_RESULT", "test_id": "camp_s", "code": "NO_RESULT", "kind": "decide", "rule": "R2", "value": "NO_RESULT",
             "by": "rule R2 / R-NORESULT", "basis": "NO RESULT: Reels never made: Making", "miss_owner": "Making"}
        with mock.patch.object(TC, "write_no_result", fake_write), \
                mock.patch.object(A, "_fix_owner_card", side_effect=AssertionError("no card for a Making miss")):
            out = A.execute(a)
        self.assertEqual("Making", got.get("owner"), "red: the owner was not stored")
        self.assertIn("NO_RESULT", out)


# ---------------------------------------------------------------- SIM-2 the reach floor never closes
LAST = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)


class ReachFloor(Box):
    def test_r1_pure_close_only_after_the_wait(self):
        f = TC.reach_floor_due
        self.assertEqual((False, None), f(LAST, 3200, 3000, LAST + timedelta(days=30), 7)[:2], "the floor met never closes this way")
        self.assertEqual((False, None), f(None, 1800, 3000, LAST + timedelta(days=30), 7)[:2], "nothing posted = nothing to close")
        self.assertEqual((False, None), f(LAST, None, 3000, LAST + timedelta(days=30), 7)[:2], "unread reach = never a guess")
        past, due, why = f(LAST, 1800, 3000, LAST + timedelta(days=6, hours=23), 7)
        self.assertEqual((False, LAST + timedelta(days=7)), (past, due))
        past, due, why = f(LAST, 1800, 3000, LAST + timedelta(days=7), 7)
        self.assertTrue(past)
        self.assertIn("1,800", why)
        self.assertIn("attention", why)
        self.assertEqual(LAST + timedelta(hours=48), f(LAST, 1800, 3000, LAST, 1)[1], "never before its own 48 h read")

    def test_r1_last_post_at_reads_the_rows(self):
        rows = [{"published_at": "2026-11-18T22:00:00Z"}, {"published_at": "2026-11-20T22:00:00+00:00"},
                {"published_at": "2026-11-25T22:00:00Z", "status": "removed"}, {"n": 4}]
        self.assertEqual(LAST, TC.last_post_at(rows))
        self.assertIsNone(TC.last_post_at([{"n": 1}]))

    def camp(self, days_since_last=8, reach_each=300.0):
        last = NOW_R - timedelta(days=days_since_last)
        rows = [{"n": i + 1, "post_id": f"p{i}", "published_at": (last - timedelta(hours=12 * (5 - i))).isoformat(),
                 "locked_at": (last + timedelta(hours=48)).isoformat(), "views": reach_each * 1.4, "reach": reach_each,
                 "us_pct": 25.0, "ec_id": f"EC{i // 2 + 1}", "rv_id": f"RV{i}"} for i in range(6)]
        return {**CAMP, "qualification_read": {"version": 2, "rows": rows, "policy": {"usr_target": 30.0, "reach_floor": 3000.0,
                                                                                         "sample_size": 6}, "decision": None}}

    def _plan(self, camp, steps=()):
        g = {"test_id": "camp_s", "stage": "stage_a", "account": "ig_t", "steps": [{"code": c} for c in steps]}
        step = {"code": "AWAIT_REACH", "title": "Wait: combined reach is under 3,000", "why": "Keep the Reels up; no new batch."}
        import state as S
        with mock.patch.object(S, "get_campaign", lambda tid: dict(camp)), mock.patch.object(TC, "_now", lambda: NOW_R):
            return A.plan(g, step, A.DEFAULT_RULES)

    def test_r2_off_is_exactly_as_before(self):
        self.setting()
        self.assertIsNone(self._plan(self.camp()))

    def test_r2_on_a_weak_batch_7_days_after_its_last_reel_is_an_attention_fail_that_swaps(self):
        self.setting(reach_floor_close=True)
        a = self._plan(self.camp())
        self.assertIsNotNone(a, "red: a weak batch waits for reach forever and blocks the account's test slot")
        self.assertEqual(("park", "R2", "REACH_FLOOR_FAIL", True), (a.get("kind"), a.get("rule"), a.get("code"), a.get("owner_call")))
        self.assertIn("attention", a.get("why", "").lower())
        self.assertIn("1,800", a.get("why", ""))
        self.assertLessEqual(len(a.get("why", "")), 250, "the park reason is stored to 250 characters")

    def test_r2_on_but_waiting(self):
        self.setting(reach_floor_close=True)
        self.assertIsNone(self._plan(self.camp(days_since_last=5)))
        self.setting(reach_floor_close=True, stagea_reach_wait_days=4)
        self.assertIsNotNone(self._plan(self.camp(days_since_last=5)), "the wait is a setting")

    def test_r2_never_before_the_tests_own_read_age_and_never_a_crash(self):
        self.setting(reach_floor_close=True, stagea_reach_wait_days=1)
        import reel_schedule as RS
        with mock.patch.object(RS, "read_age_for", lambda camp: 200):
            self.assertIsNone(self._plan(self.camp(days_since_last=8)), "red: the FAIL fired before the test's own 200 h read")
        with mock.patch.object(RS, "read_summary", side_effect=ValueError("bad read")):
            self.assertIsNone(self._plan(self.camp()), "red: a bad read raised (it would become a new question every hour)")

    def test_r2_never_on_an_account_or_mapping_hold_or_another_lane(self):
        self.setting(reach_floor_close=True)
        for hold in ("CHECK_ACCOUNT_STATUS", "ACCOUNT_RESTRICTED", "FIX_TRACKING", "RECONNECT_OR_RETIRE", "CONFIRM_REEL_MAPPING"):
            self.assertIsNone(self._plan(self.camp(), steps=(hold,)), hold)
        self.assertIsNone(self._plan({**self.camp(), "evidence_domain": "carousel"}))
        g = {"test_id": "camp_s", "stage": "account_qualification", "account": "ig_t", "steps": []}
        import state as S
        with mock.patch.object(S, "get_campaign", lambda tid: self.camp()), mock.patch.object(TC, "_now", lambda: NOW_R):
            self.assertIsNone(A.plan(g, {"code": "AWAIT_REACH"}, A.DEFAULT_RULES), "Qualification has no reach floor")


NOW_R = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)


if __name__ == "__main__":
    unittest.main()
