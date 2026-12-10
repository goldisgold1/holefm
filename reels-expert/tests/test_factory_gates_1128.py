"""Task 5.1 (autopilot wiring, Nov 28): pins of TODAY's behaviour of the untested factory gates.

  autopost.candidates   which finished Reels are ready / waiting / dropped, and the why
  autopost.next_slot    New York slots, 20-minute spacing, 2 a day per Test, lead time, days ahead
  review_queue.approve / sendback / reject_reel   what a person's decision writes (temp store, no wakes on the live file)
  remake_ok.check       when a paid step on a Reel that already had a paid render may go ahead
No network, no live state: every reader is stubbed or pointed at a temp dir.
Run: .venv/bin/python -m unittest tests.test_factory_gates_1128
"""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import review_queue as RQ  # noqa: E402
import remake_ok as RO  # noqa: E402


def ok_check(**kw):
    g = {"us_fit": 80, "us_fit_bar": 70, "us_fit_kind": "reel", "us_fit_waived": False,
         "transcript": {"verdict": "match"}}
    g.update(kw.pop("gate", {}))
    return {"ok": True, "blockers": [], "post_gate": g, "profile_id": "p1", **kw}


class Cands(unittest.TestCase):
    """autopost.candidates(c) with every reader stubbed."""

    def setUp(self):
        self.cards, self.posts, self.held_tests = [], [], {}
        self.rq = ({}, {})
        self.checks = {}
        self.review_ok, self.bank = set(), set()
        self.camps = {"camp_1": {"id": "camp_1", "ofm_stage": "stage_a"}}
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": self.cards}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: self.rq
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: self.camps.get(tid)
        jx = types.ModuleType("job_exclusions")
        jx.held_tests = lambda: self.held_tests
        sc = types.ModuleType("autopilot_scope")   # the default scope: review = auto (today)
        sc.mode_for = lambda m, stage: "auto"
        cb = types.ModuleType("cluster_bank")
        cb.model_of_account = lambda pid, accounts=None: "M1"
        ro = types.ModuleType("remake_ok")
        ro.entries = lambda: {}
        self.calls = []

        def chk(ec, rv, tid, reason=""):
            self.calls.append((rv, reason))
            return self.checks.get(rv) or ok_check()
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx,
                                                "autopilot_scope": sc, "cluster_bank": cb, "remake_ok": ro}),
                  mock.patch.object(RP, "_read", lambda: {"posts": self.posts}),
                  mock.patch.object(RP, "check", chk),
                  mock.patch.object(RP, "publish_as_is", lambda rv, out: None),
                  mock.patch.object(RP, "review_ok", lambda rv, out: {"by": "Elle"} if rv in self.review_ok else None),
                  mock.patch.object(RP, "bank_reel", lambda rv, out, work: rv in self.bank)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def card(self, ec, variants, tests=("camp_1",), **work):
        self.cards.append({"id": ec, "workspace": {"test_assignments": [{"test_id": t, "profile_id": "p1"} for t in tests], **work},
                           "variants": variants})

    def run_c(self):
        ready, waiting = AP.candidates(AP.cfg())
        return {r["rv_id"]: r for r in ready}, {w["rv_id"]: w["why"] for w in waiting}

    def test_passed_reel_is_ready(self):
        self.card("EC1", [{"id": "RV1", "output": "/o/1.mp4", "qa_status": "passed"}])
        ready, waiting = self.run_c()
        self.assertEqual({"RV1"}, set(ready))
        self.assertEqual(("p1", 80, "camp_1", "stage_a"), (ready["RV1"]["profile_id"], ready["RV1"]["us_fit"],
                                                           ready["RV1"]["test_id"], ready["RV1"]["stage"]))
        self.assertEqual({}, waiting)

    def test_skips_deleted_archived_multi_test_held_and_other_stages(self):
        v = lambda i: [{"id": i, "output": "/o.mp4", "qa_status": "passed"}]  # noqa: E731
        self.card("ECd", v("RVd"), deleted_at="x")
        self.card("ECa", v("RVa"), archived_at="x")
        self.card("ECm", v("RVm"), tests=("camp_1", "camp_2"))
        self.card("ECh", v("RVh"), tests=("camp_h",))
        self.card("ECq", v("RVq"), tests=("camp_q",))
        self.card("ECx", v("RVx"), tests=("camp_x",))
        self.camps.update({"camp_h": {"ofm_stage": "stage_a"}, "camp_q": {"ofm_stage": "qualification"},
                           "camp_x": {"ofm_stage": "stage_a", "archived": True}})
        self.held_tests = {"camp_h": "held"}
        self.assertEqual(({}, {}), self.run_c())

    def test_variant_filters(self):
        self.card("EC1", [{"id": "RVno", "qa_status": "passed"},
                          {"id": "RVpub", "output": "/o.mp4", "qa_status": "passed", "published_url": "u"},
                          {"id": "RVfail", "output": "/o.mp4", "qa_status": "failed"},
                          {"id": "RVnr", "output": "/o.mp4", "qa_status": "needs_review"},
                          {"id": "RVnrok", "output": "/o.mp4", "qa_status": "needs_review"},
                          {"id": "RVbank", "output": "/o.mp4", "qa_status": None}])
        self.review_ok, self.bank = {"RVnrok"}, {"RVbank"}
        ready, waiting = self.run_c()
        self.assertEqual({"RVnrok", "RVbank"}, set(ready))
        self.assertEqual({}, waiting)

    def test_review_rejects_drop_sendbacks_wait(self):
        self.card("EC1", [{"id": "RVr", "output": "/o.mp4", "qa_status": "passed"},
                          {"id": "RVs", "output": "/o.mp4", "qa_status": "passed"}])
        self.rq = ({"RVr": "rejected in Review by Elle", "RVs": "held: COO review sent it back to the Producer (text)"}, {})
        ready, waiting = self.run_c()
        self.assertEqual({}, ready)
        self.assertEqual({"RVs": "held: COO review sent it back to the Producer (text)"}, waiting)

    def test_a_sent_reel_is_skipped_unless_resend(self):
        # (a redo that landed is a remake since D6 and waits for Approve: tests/test_review_scope_1128.py S4)
        self.card("EC1", [{"id": "RVs", "output": "/o.mp4", "qa_status": "passed"},
                          {"id": "RVr", "output": "/o.mp4", "qa_status": "passed"}])
        self.posts = [{"ec_id": "EC1", "rv_id": "RVs", "status": "unknown"}, {"ec_id": "EC1", "rv_id": "RVr", "status": "cancelled"},
                      {"ec_id": "EC1", "rv_id": "RVs", "kind": "bonus", "status": "queued"}]
        self.rq = ({}, {"RVr": "resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)"})
        ready, waiting = self.run_c()
        self.assertEqual({"RVr"}, set(ready))
        self.assertIn(("RVr", "resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)"), self.calls)
        self.assertEqual("resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)", ready["RVr"]["resend"])

    def test_check_blockers_wait_except_already_sent(self):
        self.card("EC1", [{"id": "RVb", "output": "/o.mp4", "qa_status": "passed"},
                          {"id": "RVa", "output": "/o.mp4", "qa_status": "passed"}])
        self.checks = {"RVb": {"ok": False, "blockers": ["not from the media tool", "R-SOURCE-VIDEO: x"]},
                       "RVa": {"ok": False, "blockers": ["already sent to Zernio (queued, request r); never post twice"]}}
        ready, waiting = self.run_c()
        self.assertEqual({"RVb": "not from the media tool; R-SOURCE-VIDEO: x"}, waiting)
        self.assertEqual({}, ready)

    def test_post_gate_and_transcript_waits(self):
        self.card("EC1", [{"id": i, "output": "/o.mp4", "qa_status": "passed"} for i in ("RVm", "RVl", "RVs", "RVw", "RVt")])
        self.checks = {"RVm": ok_check(gate={"us_fit": None, "us_fit_kind": None}),
                       "RVl": ok_check(gate={"us_fit": 60}),
                       "RVs": ok_check(gate={"us_fit": 90, "us_fit_kind": "source"}),
                       "RVw": ok_check(gate={"us_fit": None, "us_fit_kind": None, "us_fit_waived": True}),
                       "RVt": ok_check(gate={"transcript": {"verdict": "not_checked"}})}
        ready, waiting = self.run_c()
        self.assertEqual({"RVw"}, set(ready))
        self.assertIn("missing", waiting["RVm"])
        self.assertIn("60 (bar 70)", waiting["RVl"])
        self.assertIn("missing", waiting["RVs"])
        self.assertTrue(waiting["RVt"].startswith("transcript vs source not checked yet"))


class Slots(unittest.TestCase):
    NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)   # 07:00 New York

    def setUp(self):
        self.posts = []
        self.p = [mock.patch.object(RP, "_read", lambda: {"posts": self.posts}), mock.patch.object(AP, "_now", lambda: self.NOW)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_first_slot_today(self):
        self.assertEqual("2026-11-28T18:15:00-05:00", AP.next_slot("p1", "camp_1", AP.cfg(), []))

    def test_two_a_day_per_test_then_next_day(self):
        self.posts = [{"profile_id": "p1", "status": "scheduled", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"},
                      {"profile_id": "p1", "status": "queued", "test_id": "camp_1", "scheduled_for": "2026-11-28T21:15:00-05:00"}]
        self.assertEqual("2026-11-29T18:15:00-05:00", AP.next_slot("p1", "camp_1", AP.cfg(), []))

    def test_other_test_same_account_takes_next_free_slot_20_min_apart(self):
        self.posts = [{"profile_id": "p1", "status": "scheduled", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"},
                      {"profile_id": "p1", "status": "scheduled", "test_id": "camp_1", "scheduled_for": "2026-11-28T21:15:00-05:00"}]
        self.assertEqual("2026-11-28T19:45:00-05:00", AP.next_slot("p1", "camp_2", AP.cfg(), []))
        self.posts.append({"profile_id": "p1", "status": "sent", "test_id": "camp_3", "scheduled_for": "2026-11-28T19:50:00-05:00"})
        self.assertEqual("2026-11-28T22:45:00-05:00", AP.next_slot("p1", "camp_2", AP.cfg(), []), "within 20 min of a post = taken")

    def test_failed_cancelled_bonus_and_other_accounts_do_not_count(self):
        self.posts = [{"profile_id": "p1", "status": "failed", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"},
                      {"profile_id": "p1", "status": "cancelled", "test_id": "camp_1", "scheduled_for": "2026-11-28T21:15:00-05:00"},
                      {"profile_id": "p1", "status": "queued", "kind": "bonus", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"},
                      {"profile_id": "p2", "status": "queued", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"}]
        self.assertEqual("2026-11-28T18:15:00-05:00", AP.next_slot("p1", "camp_1", AP.cfg(), []))

    def test_taken_this_run_counts(self):
        taken = [{"scheduled_for": "2026-11-28T18:15:00-05:00", "test_id": "camp_1"}]
        self.assertEqual("2026-11-28T21:15:00-05:00", AP.next_slot("p1", "camp_1", AP.cfg(), taken))

    def test_lead_time(self):
        with mock.patch.object(AP, "_now", lambda: datetime(2026, 11, 28, 23, 0, tzinfo=timezone.utc)):   # 18:00 NY
            self.assertEqual("2026-11-28T21:15:00-05:00", AP.next_slot("p1", "camp_1", AP.cfg(), []),
                             "slots are tried in config order (18:15, 21:15, 19:45 ...), not by clock")

    def test_no_slot_in_days_ahead(self):
        c = {**AP.cfg(), "days_ahead": 0, "per_test_per_day": 1}
        self.posts = [{"profile_id": "p1", "status": "queued", "test_id": "camp_1", "scheduled_for": "2026-11-28T18:15:00-05:00"}]
        self.assertIsNone(AP.next_slot("p1", "camp_1", c, []))


class ReviewActions(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="rq_"))
        self.item = {"rv_id": "RV1", "ec_id": "EC1", "test_id": "camp_1", "tab": "production", "lane": "copy", "output": "/o/1.mp4",
                     "slot": None, "slot_label": "", "account": "@a", "review": {"state": "new"},
                     "fix": {"job_id": "job-1", "source_url": "https://ig/x", "first_frame": {"what": "ff"}, "us_fit": {"score": 80}}}
        self.live = [False]
        self.posts = {}
        self.cancelled = []
        self.p = [mock.patch.object(RQ, "STORE", self.d / "review_queue.json"), mock.patch.object(RQ, "LOG", self.d / "log.jsonl"),
                  mock.patch.object(RQ, "LOCKF", self.d / ".lock"), mock.patch.object(RQ, "ONEOFF", self.d / "oneoff.json"),
                  mock.patch.object(RQ, "REDOS_MD", self.d / "redos.md"),
                  mock.patch.object(RQ, "_find", lambda rv, ec="": dict(self.item) if rv == self.item["rv_id"] else None),
                  mock.patch.object(RQ, "hold_live", lambda: (self.live[0], "test")),
                  mock.patch.object(RQ, "_posts_by_rv", lambda: self.posts),
                  mock.patch.object(RQ, "_cancel_post", lambda row, why: self.cancelled.append((row, why)) or {"ok": True, "was": row["status"]}),
                  mock.patch.object(RQ, "count", lambda: 0),
                  mock.patch.object(RQ, "_fix_md_lines", lambda: [])]
        ro = types.ModuleType("remake_ok")
        ro.sendback_ok = lambda *a, **k: {"ok": True}
        self.p.append(mock.patch.dict(sys.modules, {"remake_ok": ro}))
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def stored(self):
        return json.loads((self.d / "review_queue.json").read_text(encoding="utf-8"))["items"].get("RV1") or {}

    def oneoff(self):
        try:
            return json.loads((self.d / "oneoff.json").read_text(encoding="utf-8"))["tasks"]
        except OSError:
            return []

    def test_approve_records_the_person_and_the_file(self):
        r = RQ.approve("Elle", "RV1")
        self.assertTrue(r["ok"])
        self.assertFalse(r["released"])
        s = self.stored()
        self.assertEqual(("approved", "Elle", "/o/1.mp4"), (s["state"], s["by"], s["output"]))
        self.assertEqual({"by": "Elle", "at": s["at"]}, RQ.person_approved("RV1", "/o/1.mp4"))
        self.assertIsNone(RQ.person_approved("RV1", "/o/other.mp4"), "the Approve is for this file only")

    def test_approve_unknown_reel(self):
        self.assertFalse(RQ.approve("Elle", "RVX")["ok"])

    def test_approve_releases_a_send_back(self):
        RQ._save(RQ.STORE, {"items": {"RV1": {"state": "sent_back", "held_output": "/o/1.mp4"}}})
        r = RQ.approve("Elle", "RV1")
        self.assertTrue(r["released"])
        self.assertTrue(self.stored()["released"])

    def test_sendback_needs_a_reason(self):
        self.assertFalse(RQ.sendback("Elle", "RV1", reasons=[], note="")["ok"])
        self.assertFalse(RQ.sendback("Elle", "RV1", reasons=["not-a-reason"])["ok"])

    def test_sendback_dry_run_before_the_rule(self):
        r = RQ.sendback("Elle", "RV1", reasons=["text"])
        self.assertEqual("dry_run", r["mode"])
        self.assertEqual("sent_back_dry", self.stored()["state"])
        self.assertEqual([], self.oneoff(), "no Producer wake in a dry run")

    def test_sendback_live_holds_cancels_and_wakes_producer_once_per_n(self):
        self.live[0] = True
        self.posts = {"RV1": [{"request_id": "autopost-RV1", "status": "queued"}]}
        r = RQ.sendback("Elle", "RV1", reasons=["text"], note="fix the words")
        self.assertEqual("live", r["mode"])
        s = self.stored()
        self.assertEqual(("sent_back", "/o/1.mp4"), (s["state"], s["held_output"]))
        self.assertEqual(1, len(self.cancelled))
        self.assertEqual(["review-RV1-1"], [t["key"] for t in self.oneoff()])
        self.assertEqual("producer", self.oneoff()[0]["bot"])

    def test_sendback_live_with_nothing_queued_answers(self):
        """Found Nov 28: a live send-back of a Reel with no queued post saved the hold, then crashed building its message."""
        self.live[0] = True
        r = RQ.sendback("Elle", "RV1", reasons=["text"])
        self.assertTrue(r["ok"])
        self.assertEqual("sent_back", self.stored()["state"])

    def test_sendback_cap(self):
        self.live[0] = True
        for _ in range(3):
            r = RQ.sendback("Elle", "RV1", reasons=["text"])
        self.assertIn("no redo left", r["plan"]["redo"])
        self.assertEqual(2, len(self.oneoff()))

    def test_reject_needs_a_reason_and_is_final(self):
        self.assertFalse(RQ.reject_reel("Elle", "RV1")["ok"])
        r = RQ.reject_reel("Vincent", "RV1", reasons=[next(iter(RQ.REEL_REJECT_REASONS))])
        self.assertTrue(r["ok"])
        s = self.stored()
        self.assertEqual(("rejected", "Vincent"), (s["state"], s["by"]))
        self.assertEqual([], self.oneoff(), "a Production reject wakes nobody")

    def test_reject_stage_a_wakes_the_strategist(self):
        self.item["tab"] = "stage_a"
        self.posts = {"RV1": [{"request_id": "autopost-RV1", "status": "scheduled"}]}
        RQ.reject_reel("Elle", "RV1", note="no")
        self.assertEqual(1, len(self.cancelled))
        self.assertEqual(["review-reject-RV1"], [t["key"] for t in self.oneoff()])
        self.assertEqual("strategist", self.oneoff()[0]["bot"])

    def test_autopost_view_reports_a_reject_for_the_same_file_only(self):
        RQ._save(RQ.STORE, {"items": {"RV1": {"state": "rejected", "by": "Elle", "output": "/o/1.mp4"},
                                      "RV2": {"state": "rejected", "by": "Elle", "output": "/o/old.mp4"}}})
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": [{"id": "EC1", "variants": [{"id": "RV1", "output": "/o/1.mp4"}, {"id": "RV2", "output": "/o/new.mp4"}]}]}
        ro = types.ModuleType("remake_ok")
        ro.entries = lambda: {}
        with mock.patch.dict(sys.modules, {"reel_workspace": rw, "remake_ok": ro}):
            held, resend = RQ.autopost_view()
        self.assertEqual({"RV1": "rejected in Review by Elle"}, held)
        self.assertEqual({}, resend)


class RemakeCheck(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ro_"))
        hf = types.ModuleType("higgsfield_step")
        hf.ledger_ok = lambda: True
        hf.paid_renders = lambda ec: []
        hf.render_cap = lambda ec: 2
        self.p = [mock.patch.object(RO, "STORE", self.d / "remake_ok.json"), mock.patch.object(RO, "LOCKF", self.d / ".lock"),
                  mock.patch.object(RO, "STATE", self.d), mock.patch.object(RO, "RECS", self.d / "higgsfield_step.json"),
                  mock.patch.dict(sys.modules, {"higgsfield_step": hf})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def put(self, ec, **e):
        d = RO._load()
        d["ecs"][ec] = {"ec_id": ec, **e}
        RO._save(d)

    def test_no_paid_render_goes_ahead(self):
        self.assertEqual((True, "not a remake (no paid render yet)"), RO.check("EC1", "video", paid=[]))

    def test_a_remake_waits_and_is_registered(self):
        # launch1202 (decision A03, Dec 2): a remake no longer waits for Elle; the machine OKs one render inside the caps and
        # records it (tests/test_review_launch_1202 R6 covers the stops). Was: waits for Elle, registered "waiting".
        with mock.patch.dict(sys.modules, {"review_queue": types.SimpleNamespace(_store=lambda: {"items": {}})}):
            ok, why = RO.check("EC1", "video", rv_id="RV1", paid=[{"job_id": "j1"}])
        self.assertTrue(ok, why)
        self.assertIn("remake OK by the machine", why)
        self.assertEqual(("approved", RO.MACHINE_OK, 1), (RO.entry("EC1")["state"], RO.entry("EC1")["by"], RO.entry("EC1")["paid_at_ok"]))

    def test_approved_goes_ahead_once(self):
        self.put("EC1", state="approved", by="Elle", at="2026-11-28T00:00:00Z", paid_at_ok=1)
        self.assertTrue(RO.check("EC1", "video", paid=[{"job_id": "j1"}])[0])
        ok, why = RO.check("EC1", "video", paid=[{"job_id": "j1"}, {"job_id": "j2"}])
        self.assertFalse(ok, "a new paid render used the Approve up (and 2 = the render cap)")

    def test_render_cap(self):
        ok, why = RO.check("EC1", "video", paid=[{"job_id": "j1"}, {"job_id": "j2"}])
        self.assertFalse(ok)
        self.assertTrue(why.startswith("R-RENDER-CAP"))

    def test_rejected_and_published_as_is(self):
        self.put("EC1", state="skipped", by="Elle", at="2026-11-28T00:00:00Z")
        self.assertIn("rejected this remake", RO.check("EC1", "video", paid=[{"job_id": "j1"}])[1])
        self.put("EC2", state="published_as_is", by="Elle", at="2026-11-28T00:00:00Z")
        self.assertIn("approved the old version for publish", RO.check("EC2", "video", paid=[{"job_id": "j1"}])[1])

    def test_first_render_of_another_version_is_not_a_remake(self):
        (self.d / "higgsfield_step.json").write_text(json.dumps({"records": {"j1|EC1": {"rv_id": "RV1"}}}), encoding="utf-8")
        ok, why = RO.check("EC1", "video", rv_id="RV2", paid=[{"job_id": "j1"}])
        self.assertTrue(ok)
        self.assertIn("not a remake", why)

    def test_unreadable_ledger_fails_closed(self):
        sys.modules["higgsfield_step"].ledger_ok = lambda: False
        ok, why = RO.check("EC1", "video")
        self.assertFalse(ok)
        self.assertIn("server fault", why)

    def test_publish_override_is_per_file(self):
        self.put("EC1", state="published_as_is", publish_as_is={"rv_id": "RV1", "output": "/o/1.mp4", "by": "Elle"})
        self.assertEqual("Elle", RO.publish_override("RV1", "/o/1.mp4")["by"])
        self.assertIsNone(RO.publish_override("RV1", "/o/2.mp4"))


if __name__ == "__main__":
    unittest.main()
