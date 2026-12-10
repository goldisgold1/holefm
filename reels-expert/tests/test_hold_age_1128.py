"""Task 0.4 hold part (autopilot wiring, Nov 28): every waiting Reel carries the age of its hold.

autopost._hold keeps the FIRST waiting_at (rp-1127). Until now only two holds went through it (garbled caption, no source
caption); the post-check holds from candidates() and "no free slot" were only listed, with no age. Now:
  - every hold in the waiting list goes through _hold (first waiting_at kept while the Reel keeps waiting, reason may change);
  - a Reel that is no longer waiting loses its waiting / waiting_at (no stale age);
  - Reels rejected in Review are dropped from the waiting list (a permanent reject is not a hold);
  - dry runs write nothing.
Run: .venv/bin/python -m unittest tests.test_hold_age_1128
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402


def w(rv, why):
    return {"ec_id": "EC-" + rv, "rv_id": rv, "test_id": "camp_1", "why": why}


class RunHolds(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hold_"))
        self.ready, self.waiting = [], []
        self.clock = ["2026-11-28T01:00:00Z"]
        self.slot = None
        self.p = [mock.patch.object(AP, "LOG", self.d / "autopost.json"), mock.patch.object(AP, "RUN_LOCK", self.d / ".lock"),
                  mock.patch.object(AP, "CFG", self.d / "cfg.json"),
                  mock.patch.object(AP, "candidates", lambda c: (list(self.ready), list(self.waiting))),
                  mock.patch.object(AP, "analyst_wakes", lambda waiting, dry=False: {}),
                  mock.patch.object(AP, "caption", lambda row, c, log, dry: "captioned"),
                  mock.patch.object(AP, "source_caption", lambda url, log, dry, ec_id=None: ("post text", "fetched")),
                  mock.patch.object(AP, "next_slot", lambda *a: self.slot),
                  mock.patch.object(AP, "_iso", lambda d=None: self.clock[0]),
                  mock.patch.object(RP, "post_gate_sweep", lambda dry=False: {"held": [], "failed": []}),
                  mock.patch.object(RP, "enqueue", lambda *a, **k: {"request_id": "autopost-" + a[1]})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def rec(self, rv):
        return (json.loads((self.d / "autopost.json").read_text(encoding="utf-8")).get("rvs") or {}).get(rv) or {}

    def test_post_check_holds_get_an_age_and_keep_the_first(self):
        self.waiting = [w("RV1", "R-POST-GATE: no Analyst pre-publish read of this finished Reel")]
        AP.run()
        self.assertEqual("2026-11-28T01:00:00Z", self.rec("RV1").get("waiting_at"))
        self.assertIn("R-POST-GATE", self.rec("RV1").get("waiting"))
        self.clock[0] = "2026-11-29T05:00:00Z"
        self.waiting = [w("RV1", "R-SOURCE-VIDEO: no record that job job-x sent the source video")]
        AP.run()
        self.assertEqual("2026-11-28T01:00:00Z", self.rec("RV1").get("waiting_at"), "first waiting_at kept, reason may change")
        self.assertIn("R-SOURCE-VIDEO", self.rec("RV1").get("waiting"))

    def test_no_free_slot_goes_through_hold(self):
        self.ready = [{**w("RV2", ""), "output": "o.mp4", "profile_id": "p1", "us_fit": 80, "source_url": "u"}]
        AP.run()
        self.assertEqual("no free slot in the next days", self.rec("RV2").get("waiting"))
        self.assertEqual("2026-11-28T01:00:00Z", self.rec("RV2").get("waiting_at"))
        self.clock[0] = "2026-11-28T09:00:00Z"
        AP.run()
        self.assertEqual("2026-11-28T01:00:00Z", self.rec("RV2").get("waiting_at"))
        self.slot = "2026-11-29T23:15:00Z"
        AP.run()
        self.assertIsNone(self.rec("RV2").get("waiting_at"), "queued: the hold is over")
        self.assertIsNone(self.rec("RV2").get("waiting"))

    def test_a_reel_no_longer_waiting_loses_its_age(self):
        self.waiting = [w("RV3", "not from the media tool")]
        AP.run()
        self.assertTrue(self.rec("RV3").get("waiting_at"))
        self.waiting = []
        AP.run()
        self.assertIsNone(self.rec("RV3").get("waiting_at"))
        self.assertIsNone(self.rec("RV3").get("waiting"))

    def test_waiting_list_still_reported(self):
        self.waiting = [w("RV4", "no server job made this file")]
        out = AP.run()
        self.assertEqual(["RV4"], [x["rv_id"] for x in out["waiting"]])

    def test_dry_run_writes_nothing(self):
        self.waiting = [w("RV5", "R-POST-GATE: x")]
        AP.run(dry=True)
        self.assertFalse((self.d / "autopost.json").exists())

    def test_twice_is_the_same(self):
        self.waiting = [w("RV6", "R-POST-GATE: x")]
        AP.run()
        a = self.rec("RV6")
        AP.run()
        self.assertEqual(a, self.rec("RV6"))

    def test_other_record_fields_are_kept(self):
        (self.d / "autopost.json").write_text(json.dumps({"rvs": {"RV7": {"captioned_output": "c.mp4", "captioned_from": "o.mp4"}}}),
                                              encoding="utf-8")
        self.waiting = [w("RV7", "R-POST-GATE: x")]
        AP.run()
        self.waiting = []
        AP.run()
        r = self.rec("RV7")
        self.assertEqual(("c.mp4", "o.mp4"), (r.get("captioned_output"), r.get("captioned_from")))


class RejectedDropped(unittest.TestCase):
    """candidates(): a Reel rejected in Review is not on the waiting list; a send-back hold still is."""

    def setUp(self):
        cards = [{"id": "EC-" + rv, "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}]},
                  "variants": [{"id": rv, "output": f"/o/{rv}.mp4", "qa_status": "passed"}]} for rv in ("RVR", "RVS", "RVC")]
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": cards}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: ({"RVR": "rejected in Review by Elle",
                                     "RVS": "held: COO review sent it back to the Producer (text)"}, {})
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"id": tid, "ofm_stage": "stage_a"}
        jx = types.ModuleType("job_exclusions")
        jx.held_tests = lambda: {}
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx}),
                  mock.patch.object(RP, "_read", lambda: {"posts": []}),
                  mock.patch.object(RP, "check", lambda ec, rv, tid, reason="": {"ok": False, "blockers": ["R-POST-GATE: x"]})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_rejected_is_dropped_sendback_stays(self):
        ready, waiting = AP.candidates(AP.cfg())
        got = {x["rv_id"]: x["why"] for x in waiting}
        self.assertNotIn("RVR", got, "a permanent reject is not a hold")
        self.assertIn("RVS", got)
        self.assertIn("RVC", got)


if __name__ == "__main__":
    unittest.main()
