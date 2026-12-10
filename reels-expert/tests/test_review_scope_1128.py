"""Task 5.2 (autopilot wiring, Nov 28): Review by exception, on purpose (autopost.candidates + autopost.review_gate).

  S1 scope review = auto (the default, today): a passed Reel posts when every check passes; nothing else changes
  S2 scope review = manual (Vincent's choice, per model): every Reel waits for a person's Approve of that file, passed ones too
  S3 shadow is not auto: it waits like manual
  S4 every mode: a remake (a Review send-back redo, or a Reel with an approved remake) needs a person's Approve (D6)
  S5 every mode: an Approve for publish (R-REMAKE-OK, a named person) counts as that Approve
  S6 the scope cannot be read (or the account has no model) = manual, never auto
  S7 the machine never rejects: no path in autopost calls review_queue.reject_reel / sendback
Run: .venv/bin/python -m unittest tests.test_review_scope_1128
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402

OK = {"ok": True, "blockers": [], "profile_id": "p1",
      "post_gate": {"us_fit": 80, "us_fit_bar": 70, "us_fit_kind": "reel", "transcript": {"verdict": "match"}}}


class Scope(unittest.TestCase):
    def setUp(self):
        self.mode = {"M1": "auto"}
        self.model = {"p1": "M1"}
        self.approved, self.as_is, self.remake_ecs = set(), set(), {}
        self.rq = ({}, {})
        self.cards = [{"id": "EC1", "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}]},
                       "variants": [{"id": "RV1", "output": "/o/1.mp4", "qa_status": "passed"}]}]
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": self.cards}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: self.rq
        rq.reject_reel = rq.sendback = lambda *a, **k: self.fail("autopost must never reject or send back")
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"ofm_stage": "production"}
        jx = types.ModuleType("job_exclusions")
        jx.held_tests = lambda: {}
        sc = types.ModuleType("autopilot_scope")
        sc.mode_for = lambda m, stage: self.mode.get(m, "manual") if stage == "review" else "manual"
        cb = types.ModuleType("cluster_bank")
        cb.model_of_account = lambda pid, accounts=None: self.model.get(pid)
        ro = types.ModuleType("remake_ok")
        ro.entries = lambda: self.remake_ecs
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx,
                                                "autopilot_scope": sc, "cluster_bank": cb, "remake_ok": ro}),
                  mock.patch.object(RP, "_read", lambda: {"posts": []}),
                  mock.patch.object(RP, "check", lambda *a, **k: dict(OK)),
                  mock.patch.object(RP, "review_ok", lambda rv, out: {"by": "Elle", "at": "t"} if (rv, out) in self.approved else None),
                  mock.patch.object(RP, "publish_as_is", lambda rv, out: {"by": "Elle"} if (rv, out) in self.as_is else None),
                  mock.patch.object(RP, "bank_reel", lambda *a: False)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def run_c(self):
        ready, waiting = AP.candidates(AP.cfg())
        return [r["rv_id"] for r in ready], {w["rv_id"]: w["why"] for w in waiting}

    def test_S1_auto_is_today(self):
        self.assertEqual((["RV1"], {}), self.run_c())

    def test_S2_manual_waits_for_approve_of_this_file(self):
        self.mode["M1"] = "manual"
        ready, waiting = self.run_c()
        self.assertEqual([], ready)
        self.assertTrue(waiting["RV1"].startswith("Review:"))
        self.assertIn("manual", waiting["RV1"])
        self.approved = {("RV1", "/o/old.mp4")}
        self.assertEqual([], self.run_c()[0], "an Approve of another file does not count")
        self.approved = {("RV1", "/o/1.mp4")}
        self.assertEqual(["RV1"], self.run_c()[0])

    def test_S3_shadow_waits(self):
        self.mode["M1"] = "shadow"
        self.assertEqual([], self.run_c()[0])

    def test_S4_a_redo_needs_approve_in_auto(self):
        self.rq = ({}, {"RV1": "resend-approved (COO review redo landed, R-AUTOPOST send-back hold)"})
        ready, waiting = self.run_c()
        self.assertEqual([], ready)
        self.assertIn("remake", waiting["RV1"])
        self.assertIn("D6", waiting["RV1"])
        self.approved = {("RV1", "/o/1.mp4")}
        self.assertEqual(["RV1"], self.run_c()[0])

    def test_S4_an_approved_remake_needs_approve_of_its_new_file(self):
        self.remake_ecs = {"EC1": {"ec_id": "EC1", "rv_id": "RV1", "state": "approved", "by": "Elle"}}
        self.assertEqual([], self.run_c()[0])
        self.remake_ecs = {"EC1": {"ec_id": "EC1", "rv_id": "RV9", "state": "approved"}}
        self.assertEqual(["RV1"], self.run_c()[0], "a remake of another version is not this Reel")
        self.remake_ecs = {"EC1": {"ec_id": "EC1", "rv_id": "RV1", "state": "skipped"}}
        self.assertEqual(["RV1"], self.run_c()[0], "a rejected remake made nothing new")

    def test_S4_a_review_release_is_not_a_remake(self):
        self.rq = ({}, {"RV1": "resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)"})
        self.assertEqual(["RV1"], self.run_c()[0])

    def test_S5_approve_for_publish_counts(self):
        self.mode["M1"] = "manual"
        self.as_is = {("RV1", "/o/1.mp4")}
        self.assertEqual(["RV1"], self.run_c()[0])

    def test_S6_no_model_or_broken_scope_is_manual(self):
        self.model = {}
        self.assertEqual([], self.run_c()[0])
        self.model = {"p1": "M1"}

        def boom(*a):
            raise ValueError("broken")
        sys.modules["autopilot_scope"].mode_for = boom
        ready, waiting = self.run_c()
        self.assertEqual([], ready)
        self.assertIn("could not be read", waiting["RV1"])

    def test_scope_is_per_model(self):
        self.cards.append({"id": "EC2", "workspace": {"test_assignments": [{"test_id": "camp_2", "profile_id": "p2"}]},
                           "variants": [{"id": "RV2", "output": "/o/2.mp4", "qa_status": "passed"}]})
        self.model["p2"] = "M2"
        self.mode["M2"] = "manual"
        with mock.patch.object(RP, "check", lambda ec, rv, tid, reason="": {**OK, "profile_id": "p2" if rv == "RV2" else "p1"}):
            self.assertEqual(["RV1"], self.run_c()[0])


if __name__ == "__main__":
    unittest.main()
