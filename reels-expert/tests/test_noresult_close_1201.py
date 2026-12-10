"""fix1201 (Dec 1): how a test closes with no result and how that is recorded. The test flow and its bars are not changed.

  N1 a no-result close stores NO_RESULT as its own value (it was stored as FAIL with "NO RESULT" only in the note);
     it is written by test_close.write_no_result (state's locked writer), because reel_schedule.save_read (pinned) only takes PASS / FAIL
  N2 a carousel Stage A test with no post past its written run time (start + prep + post days + 7-day read + R-CAROUSEL-NORESULT 12 h,
     carousel_flow's own clock) closes as NO_RESULT the same way a Reel test short of Reels does (setting noresult_when_short)
  N3 readers of the verdict value: no result is never counted as a pass or a fail, and a closed test is not planned as running
  N4 the one-off end dates: a decided test with no end gets the date of its verdict (verdict_writes_end only works going forward)
Temp files and fakes only: nothing here reads or writes live state."""
import contextlib
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import test_close as TC  # noqa: E402
import autoloop as A  # noqa: E402
import carousel_flow as CF  # noqa: E402

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
CAR = {"id": "camp_c", "ofm_stage": "stage_a", "evidence_domain": "carousel", "profile_id": "ig_t", "start": "2026-11-10",
       "created": "2026-11-10T19:20:02", "end": None, "ofm_metrics": {"posts": []}, "strategy_cluster": {"id": "CC5"}}
REEL = {"id": "camp_r", "ofm_stage": "stage_a", "profile_id": "ig_t", "start": "2026-11-20", "target_reel_count": 6,
        "qualification_read": {"version": 3, "rows": [{"n": 1, "views": 10}], "policy": {"usr_target": 30.0}, "decision": None,
                               "unmapped_readings": [], "override": None, "source": "manual"}}


class Box(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(TC, "STATE", self.d), mock.patch.object(TC, "_now", lambda: NOW)]
        for x in self.p:
            x.start()
        self.setting(noresult_when_short=True, verdict_writes_end=True)

    def tearDown(self):
        for x in self.p:
            x.stop()

    def setting(self, **kw):
        (self.d / "upstream.json").write_text(json.dumps({"settings": kw}))


class FakeS:
    """state's campaign API on a dict (campaigns_lock, get_campaign, upsert_campaign merge, archived refusal)."""
    def __init__(self, *camps):
        self.camps = {c["id"]: copy.deepcopy(c) for c in camps}
        self.writes, self.locked = [], 0

    @contextlib.contextmanager
    def campaigns_lock(self):
        self.locked += 1
        yield

    def get_campaign(self, tid):
        return copy.deepcopy(self.camps.get(tid))

    def get_campaigns(self):
        return [copy.deepcopy(c) for c in self.camps.values()]

    def upsert_campaign(self, patch):
        cur = self.camps[patch["id"]]
        if cur.get("archived"):
            raise ValueError("archived")
        self.writes.append(copy.deepcopy(patch))
        cur.update(copy.deepcopy(patch))
        return cur


# ---------------------------------------------------------------- N1 the value
class Value(Box):
    def _plan_reel(self, code="FINISH_SAMPLE", short=True, late=None):
        g = {"test_id": "camp_r", "stage": "stage_a", "account": "ig_t"}
        import state as S
        import next_test as NT
        with mock.patch.object(A, "_short_of_reels", lambda tid: short), mock.patch.object(S, "get_campaign", lambda tid: dict(REEL)), \
                mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)), mock.patch.object(A, "_hours_past_due", lambda tid: late), \
                mock.patch.object(A, "_reels_made", lambda camp: 0), \
                mock.patch.object(NT, "test_credit_room", lambda now=None: {"ok": True, "n": 3, "why": None}):   # simfix-1202: fakes only
            return A.plan(g, {"code": code, "title": "t", "why": "w"}, A.DEFAULT_RULES)

    def test_n1_short_of_reels_close_stores_no_result_not_fail(self):
        a = self._plan_reel()
        self.assertEqual(("NO_RESULT", "decide"), (a.get("code"), a.get("kind")))
        self.assertEqual("NO_RESULT", a.get("value"), "red: no result was planned as FAIL")

    def test_n1_due_date_close_stores_no_result_not_fail(self):
        a = self._plan_reel(code="ENTER_READINGS", short=False, late=13.0)
        self.assertEqual("NO_RESULT", a.get("code"))
        self.assertEqual("NO_RESULT", a.get("value"), "red: no result was planned as FAIL")

    def test_n1_decide_writes_its_own_value_through_the_locked_writer(self):
        S = FakeS(REEL)
        saved = []
        with mock.patch("state.campaigns_lock", S.campaigns_lock), mock.patch("state.get_campaign", S.get_campaign), \
                mock.patch("state.upsert_campaign", S.upsert_campaign), \
                mock.patch("reel_schedule.save_read", lambda *a, **k: saved.append(a)):
            out = A._decide("camp_r", "NO_RESULT", "R2", "NO RESULT (not a measured fail): short", by="rule R2 / R-NORESULT")
        self.assertEqual([], saved, "never through save_read: it refuses NO_RESULT (PASS / FAIL only)")
        c = S.camps["camp_r"]
        d = c["qualification_read"]["decision"]
        self.assertEqual(("NO_RESULT", "rule R2 / R-NORESULT"), (d["value"], d["by"]))
        self.assertEqual("2026-12-01", c["end"], "the end date follows the verdict (verdict_writes_end)")
        self.assertEqual(4, c["qualification_read"]["version"])
        self.assertEqual([{"n": 1, "views": 10}], c["qualification_read"]["rows"], "the readings are kept")
        self.assertEqual(3, c["qualification_read_history"][-1]["version"], "the previous read goes to the history")
        self.assertIn("NO_RESULT", out)
        self.assertGreaterEqual(S.locked, 1)

    def test_n1_writer_never_overwrites_a_verdict_and_is_safe_twice(self):
        S = FakeS(dict(REEL, qualification_read=dict(REEL["qualification_read"], decision={"value": "PASS", "by": "owner", "at": "x"})))
        with self.assertRaises(ValueError):
            TC.write_no_result("camp_r", "b", "rule R2", S=S)
        self.assertEqual([], S.writes)
        S2 = FakeS(REEL)
        TC.write_no_result("camp_r", "b", "rule R2", S=S2)
        TC.write_no_result("camp_r", "b", "rule R2", S=S2)
        self.assertEqual(1, len(S2.writes), "a second close changes nothing")

    def test_n1_one_off_correction_keeps_basis_by_and_time(self):
        old = {"value": "FAIL", "by": "Vincent Dec 1 in chat", "at": "2026-12-01T07:22:23+00:00", "basis": "NO RESULT (not a measured fail): x"}
        S = FakeS(dict(REEL, end="2026-12-01", qualification_read=dict(REEL["qualification_read"], decision=old)))
        TC.write_no_result("camp_r", old["basis"], old["by"], S=S, replace=("FAIL",), at=old["at"], note="stored as FAIL until Dec 1")
        d = S.camps["camp_r"]["qualification_read"]["decision"]
        self.assertEqual(("NO_RESULT", old["by"], old["at"]), (d["value"], d["by"], d["at"]))
        self.assertTrue(d["basis"].startswith(old["basis"]))
        self.assertEqual("FAIL", S.camps["camp_r"]["qualification_read_history"][-1]["decision"]["value"])


# ---------------------------------------------------------------- N2 the carousel close
class Carousel(Box):
    def _plan(self, camp, code="LANE_CAROUSEL_WAIT"):
        import state as S
        with mock.patch.object(S, "get_campaign", lambda tid: copy.deepcopy(camp)):
            return A.plan({"test_id": camp["id"], "stage": camp.get("ofm_stage"), "account": camp.get("profile_id")},
                          {"code": code, "title": "Carousel Maker: make and post this Test's one carousel", "why": "w"}, A.DEFAULT_RULES)

    def test_n2_written_due_is_the_carousel_flows_own_clock(self):
        due = TC.carousel_written_due(CAR, 2, 1, 168, 12)
        self.assertEqual(datetime(2026, 11, 21, 7, 20, 2, tzinfo=timezone.utc), due)   # created + 3 days + 168 h + 12 h
        self.assertIsNone(TC.carousel_written_due({"id": "x"}, 2, 1, 168, 12), "no start = no due (never guessed)")

    def test_n2_no_post_past_written_time_closes_as_no_result(self):
        a = self._plan(CAR)
        self.assertIsNotNone(a, "red: a carousel test with no post waits for the Carousel Maker forever")
        self.assertEqual(("NO_RESULT", "decide", "NO_RESULT", "R2"), (a["code"], a["kind"], a["value"], a["rule"]))
        self.assertEqual("camp_c:NO_RESULT", a["id"])
        self.assertIn("written run time", a["basis"])

    def test_n2_never_with_a_post_before_due_when_off_or_when_decided(self):
        with_post = dict(CAR, ofm_metrics={"posts": [{"id": "p1", "posted_at": "2026-11-12T00:00:00Z"}]})
        self.assertIsNone(self._plan(with_post), "a posted carousel is judged by carousel_flow's read clock")
        self.assertIsNone(self._plan(dict(CAR, created="2026-11-29T10:00:00")), "not past its written time yet")
        self.assertIsNone(self._plan(dict(CAR, ofm_stage="production")), "Production windows have their own rule")
        self.assertIsNone(self._plan(dict(CAR, end="2026-11-30")), "an ended test is not closed again")
        self.assertIsNone(self._plan(dict(CAR, qualification_read={"decision": {"value": "NO_RESULT"}})))
        self.assertIsNone(self._plan(dict(CAR, failed={"reason": "x"})))
        self.setting()
        self.assertIsNone(self._plan(CAR), "setting off = exactly as before")

    def test_n2_the_hourly_run_plans_it_from_the_guides_carousel_lane(self):
        import next_test as NT
        import state as S
        tests = {"camp_c": copy.deepcopy(CAR)}
        g = {"tests": [], "lanes": [{"code": "LANE_CAROUSEL_WAIT", "test_id": "camp_c", "lane": "carousel", "title": "t", "why": "w"}]}
        groups = A._carousel_lane_groups(g, tests)
        self.assertEqual([("camp_c", "stage_a", "ig_t", "LANE_CAROUSEL_WAIT")],
                         [(x["test_id"], x["stage"], x["account"], x["steps"][0]["code"]) for x in groups])
        self.assertEqual([], A._carousel_lane_groups({"lanes": [{"code": "LANE_CAROUSEL_WAIT", "test_id": "camp_9", "lane": "formal_repair"}]}, tests))
        self.assertTrue(NT and S)

    def test_n2_carousel_flow_honours_the_recorded_close(self):
        closed = dict(CAR, qualification_read={"decision": {"value": "NO_RESULT", "basis": "no post past its written run time"}}, end="2026-12-01")
        d = CF.decide(closed, [closed], now=NOW)
        self.assertEqual("NO_RESULT", d["code"], "red: the carousel flow kept asking the Carousel Maker for a closed test")
        self.assertIn(d["code"], CF.FINAL)
        self.assertEqual("WAIT", CF.decide(CAR, [CAR], now=NOW)["code"], "an open test is unchanged")

    def test_n2_would_lists_the_carousel(self):
        with mock.patch.object(TC, "_camps", lambda: [copy.deepcopy(CAR)]), mock.patch.object(TC, "stock_refusal_live", lambda c: None):
            rows = TC.would(NOW)["c_noresult"]
        self.assertEqual([("camp_c", True)], [(r["test"], r["would_close"]) for r in rows])


# ---------------------------------------------------------------- N3 readers of the value
class Readers(unittest.TestCase):
    NR = {"value": "NO_RESULT", "by": "rule R2", "at": "2026-12-01T09:00:00Z", "basis": "NO RESULT"}

    def test_n3_guide_treats_a_no_result_test_as_finished(self):
        import next_test as NT
        t = dict(REEL, qualification_read=dict(REEL["qualification_read"], decision=self.NR))
        g = NT.guide_test(t, [t], verdict={"gate_status": "BELOW_TARGET"}, lessons={"camp_r"})
        self.assertEqual("done", g["status"], "red: a closed test was planned as running")
        self.assertEqual("NO_RESULT", g["verdict"])
        self.assertEqual([], [s["code"] for s in g["steps"]])

    def test_n3_dashboard_status_is_never_passed_or_failed(self):
        import auto_verdict as AV
        import dash_v2 as DV
        with mock.patch.object(AV, "follow_on_text", lambda tid: {"text": "closed", "decision": "NO_RESULT"}):
            t = DV._fix_test({"id": "camp_r", "stage": "stage_a", "status": "decision_due"})
        self.assertNotIn(t["status"], ("passed", "failed"), "red: no result showed as passed")
        self.assertIn(t["status"], DV.FINISHED, "it is a finished test")
        with mock.patch.object(AV, "follow_on_text", lambda tid: {"text": "x", "decision": "FAIL"}):
            self.assertEqual("failed", DV._fix_test({"id": "camp_r", "stage": "stage_a", "status": "decision_due"})["status"])

    def test_n3_tracker_phase_is_decided_not_failed(self):
        import state as S
        import system_tracker as ST
        camp = dict(REEL, qualification_read=dict(REEL["qualification_read"], decision=self.NR))
        with mock.patch.object(S, "get_campaign", lambda tid: camp):
            rows = ST._ctrlfix_tests([{"id": "camp_r", "stage": "stage_a", "read": {"rows": 1}, "phase": "in_progress"}])
        self.assertEqual(("decided", "NO_RESULT"), (rows[0]["phase"], rows[0]["decision"]), "red: no result counted as failed")
        fail = dict(camp, qualification_read={"decision": dict(self.NR, value="FAIL")})
        with mock.patch.object(S, "get_campaign", lambda tid: fail):
            self.assertEqual("failed", ST._ctrlfix_tests([{"id": "camp_r", "stage": "stage_a", "read": {"rows": 1}}])[0]["phase"])

    def test_n3_test_name_status_is_not_a_miss(self):
        import reel_factory as RF
        t = dict(REEL, qualification_read={"decision": self.NR})
        s = RF.test_status(t, {"gate_status": "BELOW_TARGET", "first_failed_kpi": "USR"})
        self.assertNotIn("Missed", s, "red: no result read as a missed target")
        self.assertIn("no result", s.lower())


# ---------------------------------------------------------------- N4 the end dates
class Ends(unittest.TestCase):
    def test_n4_backfill_uses_the_verdict_date_once(self):
        q = {"id": "camp_q", "ofm_stage": "account_qualification", "end": None,
             "qualification_read": {"decision": {"value": "REPLACE", "at": "2026-11-15T17:36:44"}}}
        S = FakeS(q, {"id": "camp_o", "ofm_stage": "stage_a", "end": "2026-11-06", "qualification_read": {"decision": {"value": "FAIL", "at": "2026-11-06T06:00:00"}}},
                  {"id": "camp_p", "ofm_stage": "production", "end": None, "qualification_read": {"decision": {"value": "PASS", "at": "2026-11-01T00:00:00"}}},
                  {"id": "camp_u", "ofm_stage": "stage_a", "end": None})
        plan = TC.backfill_ends(S=S, dry=True)
        self.assertEqual([("camp_q", None, "2026-11-15")], [(x["test"], x["end_before"], x["end_after"]) for x in plan])
        self.assertEqual([], S.writes, "dry writes nothing")
        TC.backfill_ends(S=S, dry=False)
        TC.backfill_ends(S=S, dry=False)
        self.assertEqual([{"id": "camp_q", "end": "2026-11-15"}], S.writes, "written once, only the decided test with no end")


if __name__ == "__main__":
    unittest.main()
