"""ap1128 Q: the wait clock of a waiting Reel starts from the real evidence, not from the first run that recorded it.

Before: every waiting Reel's waiting_at read the time of the first run after the Task 0.4 change (10:21Z Nov 28) though the
videos were finished 8-18 days earlier, so the doctor's 48 h hold alarm was blind until Nov 30. Now:
  - candidates() rows carry finished_at = the variant's completed_at (reel_workspace sets it on every attach);
  - _hold starts the clock at the EARLIER of the first hold already kept and the output's finished time (never in the future,
    an unreadable time is ignored), and keeps it while the Reel keeps waiting;
  - backfill_hold_since() applies the same rule once to the waiting list on disk; twice = same; dry writes nothing;
    it touches only waiting_at (+ waiting_from) of records that are waiting.
Run: .venv/bin/python -m unittest tests.test_hold_since_1128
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


def w(rv, why, fin=None):
    r = {"ec_id": "EC-" + rv, "rv_id": rv, "test_id": "camp_1", "why": why}
    if fin is not None:
        r["finished_at"] = fin
    return r


class HoldSince(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="holdsince_"))
        self.waiting = []
        self.clock = ["2026-11-28T10:21:03Z"]
        self.p = [mock.patch.object(AP, "LOG", self.d / "autopost.json"), mock.patch.object(AP, "RUN_LOCK", self.d / ".lock"),
                  mock.patch.object(AP, "CFG", self.d / "cfg.json"),
                  mock.patch.object(AP, "candidates", lambda c: ([], list(self.waiting))),
                  mock.patch.object(AP, "analyst_wakes", lambda waiting, dry=False: {}),
                  mock.patch.object(AP, "_iso", lambda d=None: d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else self.clock[0]),
                  mock.patch.object(AP, "_now", lambda: AP.datetime.fromisoformat(self.clock[0].replace("Z", "+00:00"))),
                  mock.patch.object(RP, "post_gate_sweep", lambda dry=False: {"held": [], "failed": []})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def rec(self, rv):
        return (json.loads((self.d / "autopost.json").read_text(encoding="utf-8")).get("rvs") or {}).get(rv) or {}

    def test_clock_starts_when_the_output_was_finished(self):
        self.waiting = [w("RV1", "not from the media tool", "2026-11-12T18:32:11+0100")]
        out = AP.run()
        self.assertEqual("2026-11-12T17:32:11Z", self.rec("RV1").get("waiting_at"))
        self.assertEqual("output finished", self.rec("RV1").get("waiting_from"))
        self.assertGreater(out["waiting"][0]["age_h"], 48, "the doctor's 48 h alarm can now see it")

    def test_an_earlier_first_hold_is_kept(self):
        (self.d / "autopost.json").write_text(json.dumps({"rvs": {"RV2": {"waiting": "x", "waiting_at": "2026-11-05T00:00:00Z"}}}))
        self.waiting = [w("RV2", "no source caption", "2026-11-12T18:32:11+0100")]
        AP.run()
        self.assertEqual("2026-11-05T00:00:00Z", self.rec("RV2").get("waiting_at"))

    def test_future_or_bad_times_are_ignored(self):
        self.waiting = [w("RV3", "x", "2026-12-30T00:00:00Z"), w("RV4", "x", "not a time"), w("RV5", "x", "")]
        AP.run()
        for rv in ("RV3", "RV4", "RV5"):
            self.assertEqual("2026-11-28T10:21:03Z", self.rec(rv).get("waiting_at"), rv)

    def test_run_twice_same(self):
        self.waiting = [w("RV6", "x", "2026-11-20T08:49:58+0100")]
        AP.run()
        a = self.rec("RV6")
        self.clock[0] = "2026-11-28T11:00:00Z"
        AP.run()
        self.assertEqual(a, self.rec("RV6"))

    def test_backfill_once_idempotent_and_narrow(self):
        before = {"rvs": {
            "RVa": {"waiting": "media gate", "waiting_at": "2026-11-28T10:21:03Z", "waiting_reason": "media tool BOTH file missing",
                    "captioned_output": "c.mp4", "slot": "s"},
            "RVb": {"waiting": "x", "waiting_at": "2026-11-01T00:00:00Z"},           # an older first hold is kept
            "RVc": {"waiting": None, "waiting_at": None, "queued_at": "2026-11-07T13:33:44Z"},   # not waiting: untouched
            "RVd": {"waiting": "x", "waiting_at": "2026-11-28T10:21:03Z"}},          # no evidence: untouched
            "runs": [{"a": 1}], "last": {"waiting": []}}
        (self.d / "autopost.json").write_text(json.dumps(before))
        fin = {"RVa": "2026-11-12T18:32:11+0100", "RVb": "2026-11-09T23:02:07+0100", "RVc": "2026-11-01T00:00:00Z"}
        dry = AP.backfill_hold_since(dry=True, finished=fin)
        self.assertEqual(["RVa"], [x["rv_id"] for x in dry["changed"]])
        self.assertEqual(before, json.loads((self.d / "autopost.json").read_text()), "dry writes nothing")
        got = AP.backfill_hold_since(finished=fin)
        self.assertEqual(["RVa"], [x["rv_id"] for x in got["changed"]])
        after = json.loads((self.d / "autopost.json").read_text())
        self.assertEqual("2026-11-12T17:32:11Z", after["rvs"]["RVa"]["waiting_at"])
        exp = json.loads(json.dumps(before))
        exp["rvs"]["RVa"].update(waiting_at="2026-11-12T17:32:11Z", waiting_from="output finished")
        self.assertEqual(exp, after, "only waiting_at / waiting_from of waiting records change")
        again = AP.backfill_hold_since(finished=fin)
        self.assertEqual([], again["changed"])
        self.assertEqual(after, json.loads((self.d / "autopost.json").read_text()))


class CandidatesCarryFinished(unittest.TestCase):
    def setUp(self):
        cards = [{"id": "EC-RVX", "workspace": {"test_assignments": [{"test_id": "camp_1"}]},
                  "variants": [{"id": "RVX", "output": "/o.mp4", "qa_status": "passed", "completed_at": "2026-11-12T18:32:11+0100"}]}]
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": cards}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: ({}, {})
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"id": tid, "ofm_stage": "stage_a"}
        jx = types.ModuleType("job_exclusions")
        jx.held_tests = lambda: {}
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx}),
                  mock.patch.object(RP, "_read", lambda: {"posts": []}),
                  mock.patch.object(RP, "check", lambda ec, rv, tid, reason="": {"ok": False, "blockers": ["media gate: x"]})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_row_has_finished_at(self):
        _, waiting = AP.candidates(AP.cfg())
        self.assertEqual("2026-11-12T18:32:11+0100", waiting[0].get("finished_at"))


if __name__ == "__main__":
    unittest.main()
