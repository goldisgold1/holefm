"""carousel2-1202 money check (R-LAUNCH-HOLD): the carousel MAKING hold.

Vincent Dec 2 ~05:30 ICT: "i dont top up on purpose so we can finish upgrading so i dont waste money on unfinished and half ass
thing". R-LAUNCH-HOLD: "no bot starts a render, a paid job or a post".
MEASURED Dec 1 18:35 UTC: carousel_plan_confirmed woke the Carousel Maker with 6 "make carousel" items (it skipped: no passed
source); they re-arm Dec 2 06:37 UTC. Nothing held them. While state/carousels_hold.json says on=true, every wake that asks the
Carousel Maker to make or redo a carousel (paid: Higgsfield first, WaveSpeed fallback) is born and kept "held", never sent:
carousel_plan_confirmed, carousel_weekly_under_target, carousel_redo (core/carousel_plan) and carousel_copy_due
(core/carousel_sourcing). The Analyst's and Publisher's wakes are not touched. Missing file = no hold; unreadable = held.
Pure: temp files and stubs only, never the live stores.   Run: sudo -u admin python3 -m unittest tests.test_carousels_hold_1202"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="test-chold-"))
for k, sub in (("CP_STATE_DIR", "cp"), ("CSG_STATE_DIR", "csg"), ("CSG_MEDIA_DIR", "media"), ("CL_STATE_DIR", "cl")):
    os.environ[k] = str(TMP / sub)
    (TMP / sub).mkdir(parents=True, exist_ok=True)

import model_iso as _MI  # noqa: E402  (never write the live isolation log)
_MI.STATE = Path(tempfile.mkdtemp(prefix="test-chold-iso-"))
_MI.CONFIG, _MI.LOG = _MI.STATE / "model_iso.json", _MI.STATE / "model_iso_log.jsonl"
import carousel_flow as CF  # noqa: E402
import carousel_plan as CPL  # noqa: E402
import carousel_sourcing as CSG  # noqa: E402
import wake_dispatch as WD  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)          # Sun 00:00 ICT: the weekly pace check is on
JOB = "job-20261111-ccopy-cc4-de9sr-ddr4k"
FAILED = "job-20261120-ccopy-cc5-fail1-xxxxx"
MAKING = {"carousel_plan_confirmed", "carousel_weekly_under_target", "carousel_redo", "carousel_copy_due"}


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name, None), hasattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, old, had in reversed(self.saved):
            if had:
                setattr(obj, name, old)
            else:
                delattr(obj, name)


def plan_doc():
    """This week (2026-11-23) is confirmed: item ci-cur has no carousel yet (-> carousel_plan_confirmed), item ci-red has a failed
    job (-> carousel_redo), and item ci-aud has a finished job with no audit (-> the Analyst's carousel_audit_due, never held)."""
    cur = {"plan_id": "cp-2026-11-23", "week": "2026-11-23", "week_ict": "x", "status": "auto_confirmed",
           "confirm_deadline": "2026-11-24T00:00:00Z",
           "items": [{"item_id": "ci-cur", "n": 1, "account": "@scarlett.isz.rose", "profile_id": "pB", "cluster_id": "CC5",
                      "cluster": "CC5 Short sets", "status": "planned", "carousel_ids": [], "target_count": 1, "due_day": "2026-11-24"},
                     {"item_id": "ci-red", "n": 2, "account": "@scarlett.isz.rose", "profile_id": "pB", "cluster_id": "CC4",
                      "cluster": "CC4 Multi", "status": "planned", "carousel_ids": [FAILED], "target_count": 1, "due_day": "2026-11-25"},
                     {"item_id": "ci-aud", "n": 3, "account": "@scarlett.isz.rose", "profile_id": "pB", "cluster_id": "CC4",
                      "cluster": "CC4 Multi", "status": "made", "carousel_ids": [JOB], "target_count": 1, "due_day": "2026-11-26"}]}
    return {"v": 1, "plans": {"2026-11-23": cur}, "training": {},
            "jobs": {FAILED: {"job_id": FAILED, "state": "failed", "outcome": "failed", "item_id": "ci-red",
                              "account": "@scarlett.isz.rose", "cluster": "CC4 Multi", "cluster_id": "CC4"},
                     JOB: {"job_id": JOB, "state": "completed", "outcome": "complete", "item_id": "ci-aud",
                           "account": "@scarlett.isz.rose", "cluster": "CC4 Multi", "cluster_id": "CC4", "slides": 3}},
            "audits": {}}


REG = {"seeded": True, "clusters": {
    "CC4": {"cluster_id": "CC4", "name": "Multi", "status": "confirmed", "source_carousels": [1],
            "updated_at": "2026-11-27T00:00:00Z", "confirmed_at": "2026-11-27T00:00:00Z"},
    "CC5": {"cluster_id": "CC5", "name": "Short", "status": "confirmed", "source_carousels": [1],
            "updated_at": "2026-11-27T00:00:00Z", "confirmed_at": "2026-11-27T00:00:00Z"}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.dir = Path(tempfile.mkdtemp(prefix="test-chold-case-"))
        self.p(CPL, "STATE", self.dir)
        self.p(CSG, "STATE", self.dir)
        self.p(CPL, "_posted", lambda: {})
        self.p(CPL, "research_due", lambda reg, now: None)
        self.p(CF, "plan_lanes", lambda now=None: {})

    def tearDown(self):
        self.p.undo()

    def hold(self, body):
        (self.dir / "carousels_hold.json").write_text(body if isinstance(body, str) else json.dumps(body))

    def plan_rows(self):
        return CPL.candidates(NOW, plan_doc(), REG)


class HoldReader(Base):
    def test_missing_file_is_no_hold(self):
        self.assertIsNone(CPL.making_hold())

    def test_on_true_is_held_with_the_rule_and_words(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "by": "Vincent", "since": "2026-12-02", "words": "i dont top up on purpose"})
        why = CPL.making_hold()
        self.assertIn("R-LAUNCH-HOLD", why)
        self.assertIn("i dont top up on purpose", why)

    def test_on_false_is_no_hold(self):
        self.hold({"on": False, "held_before": {"on": True}})
        self.assertIsNone(CPL.making_hold())

    def test_unreadable_or_odd_value_is_held(self):
        for body in ("{not json", json.dumps([1, 2]), json.dumps({"on": "yes"})):
            self.hold(body)
            self.assertTrue(CPL.making_hold(), body)


class PlanWakes(Base):
    def test_no_hold_the_making_wakes_go_out(self):
        rows = [r for r in self.plan_rows() if r["event"] in MAKING]
        self.assertEqual({r["event"] for r in rows}, {"carousel_plan_confirmed", "carousel_redo", "carousel_weekly_under_target"}, rows)
        self.assertFalse([r for r in rows if r.get("held")])

    def test_hold_on_every_making_wake_is_held(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "words": "w"})
        rows = [r for r in self.plan_rows() if r["event"] in MAKING]
        self.assertEqual({r["event"] for r in rows}, {"carousel_plan_confirmed", "carousel_redo", "carousel_weekly_under_target"}, rows)
        for r in rows:
            self.assertIn("R-LAUNCH-HOLD", r.get("held") or "", r)

    def test_hold_never_touches_other_bots(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "words": "w"})
        others = [r for r in self.plan_rows() if r["event"] not in MAKING]
        self.assertIn("carousel_audit_due", {r["event"] for r in others})          # the Analyst's audit still wakes
        for r in others:
            self.assertNotIn("R-LAUNCH-HOLD", str(r.get("held") or ""), r)

    def test_weekly_under_target_is_held_too(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "words": "w"})
        fri = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)          # Sat 13:00 ICT: past the Wed check, 0 of 3 made
        rows = [r for r in CPL.candidates(fri, plan_doc(), REG) if r["event"] == "carousel_weekly_under_target"]
        self.assertTrue(rows)
        self.assertTrue(all("R-LAUNCH-HOLD" in (r.get("held") or "") for r in rows), rows)


class CopyWake(Base):
    def setUp(self):
        super().setUp()
        self.p(CSG, "_posts", lambda: {"DE9sR": {"creator": "x", "slides": 3}})
        self.p(CSG, "copy_job", lambda code, d=None, now=None: {"job_id": "job-x", "plan": {"account_handle": "@scarlett.isz.rose",
                                                                                          "copy_mode": "usr"}})
        self.p(CSG, "model_gate", lambda args: (True, ""))
        self.p(CSG, "_slides_payload", lambda code, d, p, now_s: [])
        self.p(CSG, "_model_name", lambda args: "Scarlett")
        self.d = {"items": {"DE9sR": {"code": "DE9sR", "status": "pass", "creator": "x", "slides": 3, "sent_at": "2026-11-27T00:00:00Z",
                                      "review": {"at": "2026-11-27T01:00:00Z", "score": 80}}}, "media": {}}

    def rows(self):
        return [r for r in CSG.candidates(NOW, self.d) if r["event"] == "carousel_copy_due"]

    def test_no_hold_the_copy_wake_goes_out(self):
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0].get("held"))

    def test_hold_on_the_copy_wake_is_held(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "words": "w"})
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertIn("R-LAUNCH-HOLD", rows[0].get("held") or "")


class DispatcherNeverWakesAHeldItem(Base):
    """End to end on the dispatcher's own reconcile: a held candidate becomes a held item (never ready), a skipped item that
    re-arms stays held, and lifting the hold makes it ready again."""

    def cfg(self):
        return {"max_attempts": 5}

    def test_held_item_is_never_ready(self):
        self.hold({"on": True, "rule": "R-LAUNCH-HOLD", "words": "w"})
        cands = [r for r in self.plan_rows() if r["event"] == "carousel_plan_confirmed"]
        d = {"items": {}}
        WD.reconcile(d, cands, NOW, self.cfg())
        states = {it["state"] for it in d["items"].values()}
        self.assertEqual(states, {"held"})
        it = next(iter(d["items"].values()))
        it.update(state="skipped", rearm_at=(NOW - timedelta(hours=1)).isoformat())   # the 06:37 UTC re-arm case
        WD.reconcile(d, cands, NOW, self.cfg())
        self.assertEqual(it["state"], "held")
        (self.dir / "carousels_hold.json").unlink()
        WD.reconcile(d, [r for r in self.plan_rows() if r["event"] == "carousel_plan_confirmed"], NOW, self.cfg())
        self.assertEqual(it["state"], "ready")


if __name__ == "__main__":
    unittest.main()
