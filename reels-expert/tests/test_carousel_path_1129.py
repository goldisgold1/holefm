"""ap1129 C2: why the carousel line never posted, and the fixes (builder C2, Nov 29 2026).

Measured on live data (read only):
  1. No carousel bridge job ever gets a final_qa gate (the bridge's auto-approve is for Reels: it needs a Reel key and a video).
     carousel_post.check() asked for final_qa, and HoleBot Review -> Carousels only lists (job, EC) whose final_qa is approved,
     so Elle was never shown a finished carousel, never approved one, and the Publisher was blocked twice (Nov 15, Nov 19:
     "blocked on final QA ... and Elle's Approve"). The rule of record R-CAROUSEL-POST-GATE names the Analyst's audit (US fit
     70+) as the carousel's check, not a bridge final_qa. Fix: the ready snapshot takes a carousel job's QA from the Analyst's
     audit when the bridge has no final_qa row (EC id EC-1: a copy job is one carousel). Every other gate stays.
  2. The Publisher's wake (carousel_ready_to_publish) only looked at jobs of THIS week's plan: a carousel finished in an earlier
     week lost its wake when the week rolled over. Fix: a job from an earlier week whose carousel Elle approved and that is not
     posted wakes the Publisher once more (key cpub:<job>:ok), with the carousel Test the lane names for that account + cluster.
  3. R-GRID-TRY hold (asked by another builder): plan() makes no new carousel Test card and the publisher posts no test /
     repair carousel while the account's model has a grid try being judged. grid_try_open() is False until the rule is in force.
Pure: stubs and temp files only; nothing live is read or written."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import carousel_flow as CF  # noqa: E402
# ap1129 D4: this test never writes into the LIVE isolation log (state/model_iso_log.jsonl): model_iso points at a temp folder
import model_iso as _MI_D4  # noqa: E402
_MI_D4.STATE = Path(tempfile.mkdtemp(prefix="test-model-iso-"))
_MI_D4.CONFIG, _MI_D4.LOG = _MI_D4.STATE / "model_iso.json", _MI_D4.STATE / "model_iso_log.jsonl"
import carousel_plan as CPL  # noqa: E402
import carousel_post as CP  # noqa: E402
import content_ok as COK  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)
JOB = "job-20261111-ccopy-cc4-de9sr-ddr4k"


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


def bridge_db(path: Path, gates=()):
    db = sqlite3.connect(str(path))
    db.execute("create table jobs(job_id text, state text, payload text, updated_at real)")
    db.execute("create table gates(job_id text, ec_id text, gate text, decision text, by text, note text, ts real)")
    db.execute("create table artifacts(job_id text, name text, path text, size integer)")
    pl = {"workstream": "carousels", "account": "@scarlett.isz.rose", "marketing_test": None,
          "plan": {"workstream": "carousels", "title": "Copy of @x DE9sR"}}
    db.execute("insert into jobs values (?,?,?,?)", (JOB, "completed", json.dumps(pl), 1.0))
    for n in (1, 2, 3):
        db.execute("insert into artifacts values (?,?,?,?)", (JOB, f"slide_0{n}.png", f"/x/slide_0{n}.png", 1000))
    for ec, gate, dec in gates:
        db.execute("insert into gates values (?,?,?,?,?,?,?)", (JOB, ec, gate, dec, "t", "", 1.0))
    db.commit()
    db.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / "queue.sqlite"
        self.p(CP, "STATE", self.tmp / "carousel_posts.json")
        self.p(CP, "READY", self.tmp / "carousel_ready.json")
        self.audits = {}
        self.p(CPL, "load", lambda: {"audits": self.audits, "plans": {}, "jobs": {}})
        self.p(COK, "STORE", self.tmp / "content_ok.json")

    def tearDown(self):
        self.p.undo()


class QaFromAudit(Base):
    """Fix 1: the carousel's QA is the Analyst's audit when the bridge has no final_qa row (R-CAROUSEL-POST-GATE)."""

    def test_audit_approve_is_the_qa(self):
        bridge_db(self.db)
        self.audits[JOB] = {"verdict": "approve", "us_fit": 82}
        j = CP._bridge_ready(str(self.db))[JOB]
        self.assertEqual(j["qa"], {CP.AUDIT_EC: "approved"})
        self.assertEqual(CP.AUDIT_EC, "EC-1")
        self.assertIn("audit", j["qa_by"])

    def test_audit_redo_or_low_fit_is_not_approved(self):
        bridge_db(self.db)
        self.audits[JOB] = {"verdict": "redo", "us_fit": 40}
        self.assertNotEqual(CP._bridge_ready(str(self.db))[JOB]["qa"].get("EC-1"), "approved")
        self.audits[JOB] = {"verdict": "approve", "us_fit": 60}         # under US_FIT_MIN 70
        self.assertNotEqual(CP._bridge_ready(str(self.db))[JOB]["qa"].get("EC-1"), "approved")

    def test_no_audit_no_qa(self):
        bridge_db(self.db)
        self.assertEqual(CP._bridge_ready(str(self.db))[JOB]["qa"], {})

    def test_bridge_final_qa_still_wins(self):
        bridge_db(self.db, gates=[("EC-7", "final_qa", "approved")])
        self.audits[JOB] = {"verdict": "approve", "us_fit": 90}
        j = CP._bridge_ready(str(self.db))[JOB]
        self.assertEqual(j["qa"], {"EC-7": "approved"})
        self.assertEqual(j["qa_by"], "bridge final_qa")

    def test_audit_unreadable_means_no_qa(self):
        bridge_db(self.db)

        def boom():
            raise OSError("x")
        self.p(CPL, "load", boom)
        self.assertEqual(CP._bridge_ready(str(self.db))[JOB]["qa"], {})

    def test_check_no_longer_blocks_on_final_qa(self):
        bridge_db(self.db)
        self.audits[JOB] = {"verdict": "approve", "us_fit": 82}
        snap = {"at": "x", "jobs": CP._bridge_ready(str(self.db))}
        c = CP.check(JOB, "EC-1", "no-such-test", ready=snap)
        self.assertFalse(any(b.startswith("final QA") for b in c["blockers"]), c["blockers"])
        self.assertFalse(c["ok"])                                   # every other gate still stands (here: no Test, no COO OK)


def plan_doc():
    old = {"plan_id": "cp-2026-11-09", "week": "2026-11-09", "week_ict": "x", "status": "auto_confirmed", "confirm_deadline": "2026-11-10T00:00:00Z",
           "items": [{"item_id": "ci-old", "n": 3, "account": "@scarlett.isz.rose", "profile_id": "pB", "cluster_id": "CC4",
                      "cluster": "CC4 Multi-photo dumps", "status": "approved", "carousel_ids": [JOB], "target_count": 1}]}
    cur = {"plan_id": "cp-2026-11-23", "week": "2026-11-23", "week_ict": "x", "status": "auto_confirmed", "confirm_deadline": "2026-11-24T00:00:00Z",
           "items": [{"item_id": "ci-cur", "n": 1, "account": "@scarlett.isz.rose", "profile_id": "pB", "cluster_id": "CC5",
                      "cluster": "CC5 Short sets", "status": "planned", "carousel_ids": [], "target_count": 1}]}
    return {"v": 1, "plans": {"2026-11-09": old, "2026-11-23": cur}, "training": {},
            "jobs": {JOB: {"job_id": JOB, "state": "completed", "outcome": "complete", "item_id": "ci-old", "account": "@scarlett.isz.rose",
                           "cluster": "CC4 Multi-photo dumps", "cluster_id": "CC4"}},
            "audits": {JOB: {"verdict": "approve", "us_fit": 82, "at": "2026-11-12T19:31:20Z"}}}


class PublisherWakeAfterTheWeek(Base):
    """Fix 2: an approved carousel from an earlier week still wakes the Publisher once Elle approved it."""

    def setUp(self):
        super().setUp()
        self.p(CPL, "_posted", lambda: {})
        self.p(CF, "plan_lanes", lambda now=None: {"pB": {"account": "@scarlett.isz.rose", "lanes": [
            {"cluster_id": "CC4", "stage": "stage_a", "test_id": "camp_0025", "count": 1}]}})
        self.reg = {"seeded": True, "clusters": {"CC4": {"cluster_id": "CC4", "name": "Multi", "status": "confirmed", "source_carousels": [1],
                                                         "updated_at": "2026-11-27T00:00:00Z", "confirmed_at": "2026-11-27T00:00:00Z"},
                                                 "CC5": {"cluster_id": "CC5", "name": "Short", "status": "confirmed", "source_carousels": [1],
                                                         "updated_at": "2026-11-27T00:00:00Z", "confirmed_at": "2026-11-27T00:00:00Z"}}}
        self.p(CPL, "research_due", lambda reg, now: None)

    def _ok(self, state="approved"):
        COK.STORE.write_text(json.dumps({"items": {COK.carousel_key(JOB, "EC-1"): {"state": state, "by": "Elle"}}, "log": []}))

    def pubs(self):
        return [c for c in CPL.candidates(NOW, plan_doc(), self.reg) if c["event"] == "carousel_ready_to_publish"]

    def test_old_week_job_without_elles_ok_raises_nothing(self):
        self.assertEqual(self.pubs(), [])

    def test_old_week_job_with_elles_ok_wakes_the_publisher_with_its_test(self):
        self._ok()
        rows = self.pubs()
        self.assertEqual(len(rows), 1, rows)
        r = rows[0]
        self.assertEqual((r["bot"], r["key"], r["ref"]), ("publisher", f"cpub:{JOB}:ok", JOB))
        self.assertEqual(r["carousel"]["job_id"], JOB)
        self.assertEqual(r["carousel"]["ec_id"], "EC-1")
        self.assertEqual(r["carousel"]["test_id"], "camp_0025")

    def test_skipped_or_posted_raises_nothing(self):
        self._ok("skipped")
        self.assertEqual(self.pubs(), [])
        self._ok()
        self.p(CPL, "_posted", lambda: {JOB: "queued"})
        self.assertEqual(self.pubs(), [])

    def test_held_while_the_switch_is_off(self):
        self._ok()
        self.p(CPL, "post_switch_on", lambda: False)
        self.assertIn("held", self.pubs()[0])


def stage_a_test(tid, pid, cid, kind="stage_a"):
    return {"id": tid, "ofm_stage": "stage_a", "profile_id": pid, "evidence_domain": "carousel", "strategy_cluster": {"id": cid},
            "created": "2026-11-10T00:00:00Z", "carousel_version": "V3" if kind == "usr_repair" else "V1",
            "ofm_validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True}, "ofm_metrics": {"posts": []}}


class GridHold(Base):
    """Fix 3: R-GRID-TRY hold in plan() and in the publisher's check."""

    def setUp(self):
        super().setUp()
        self.p(CF, "ranked_clusters", lambda assume_confirmed=False: (
            [{"cluster_id": "CC4", "name": "Multi"}, {"cluster_id": "CC5", "name": "Short"}], {"proposed": 0, "confirmed": 2}))
        self.acc = [{"profile_id": "pA", "account": "@a", "stage": "qualified"}]

    def cards(self):
        return [c for c in CF.plan(now=NOW, tests=[], accounts=self.acc)["cards"] if c["stage"] == "stage_a"]

    def test_no_hold_makes_cards(self):
        self.p(CF, "_grid_hold", lambda pid: False)
        self.assertEqual([c["cluster_id"] for c in self.cards()], ["CC4", "CC5"])

    def test_hold_makes_no_new_test_card(self):
        self.p(CF, "_grid_hold", lambda pid: True)
        self.assertEqual(self.cards(), [])

    def test_hold_helper_reads_the_models_grid_try(self):
        import models as MD
        import iterate_view as IV
        seen = []
        self.p(MD, "accounts", lambda *a, **k: [{"profile_id": "pA", "model": "M2"}, {"profile_id": "pB", "model": "M1"}])
        self.p(IV, "grid_try_open", lambda m: seen.append(m) or m == "M2")
        self.assertTrue(CF._grid_hold("pA"))
        self.assertFalse(CF._grid_hold("pB"))
        self.assertFalse(CF._grid_hold("nobody"))
        self.assertEqual(seen[:2], ["M2", "M1"])

    def test_hold_helper_false_on_any_error(self):
        import iterate_view as IV

        def boom(m):
            raise RuntimeError("x")
        import models as MD
        self.p(MD, "accounts", lambda *a, **k: [{"profile_id": "pA", "model": "M2"}])
        self.p(IV, "grid_try_open", boom)
        self.assertFalse(CF._grid_hold("pA"))

    def _check(self, test, hold):
        import state as S
        self.p(S, "get_campaigns", lambda: [test])
        self.p(CF, "_grid_hold", lambda pid: hold)
        return CP.check("job-x", "EC-1", test["id"], ready={"at": "x", "jobs": {}})["blockers"]

    def test_publisher_holds_test_and_repair_carousels(self):
        for kind in ("stage_a", "usr_repair"):
            bl = self._check(stage_a_test("t1", "pA", "CC4", kind), True)
            self.assertTrue(any("R-GRID-TRY" in b for b in bl), (kind, bl))
        self.assertFalse(any("R-GRID-TRY" in b for b in self._check(stage_a_test("t1", "pA", "CC4"), False)))

    def test_one_post_per_test(self):
        """R-CAROUSEL-PACE: one post per open carousel Test (camp_0025 has two approved copies: only one may go up)."""
        import state as S
        t = stage_a_test("t1", "pA", "CC4")
        self.p(S, "get_campaigns", lambda: [t])
        self.p(CF, "_grid_hold", lambda pid: False)
        CP.STATE.write_text(json.dumps({"posts": [{"request_id": "r1", "job_id": "job-a", "ec_id": "EC-1", "test_id": "t1",
                                                   "profile_id": "pA", "status": "queued"}]}))
        bl = CP.check("job-b", "EC-1", "t1", ready={"at": "x", "jobs": {}})["blockers"]
        self.assertTrue(any("already has its one post" in b for b in bl), bl)
        CP.STATE.write_text(json.dumps({"posts": [{"request_id": "r1", "job_id": "job-a", "ec_id": "EC-1", "test_id": "t1",
                                                   "profile_id": "pA", "status": "failed"}]}))
        bl = CP.check("job-b", "EC-1", "t1", ready={"at": "x", "jobs": {}})["blockers"]
        self.assertFalse(any("already has its one post" in b for b in bl), bl)
        t["ofm_metrics"] = {"posts": [{"id": "phone:r0", "posted_at": "2026-11-20T00:00:00Z"}]}       # posted another way
        bl = CP.check("job-b", "EC-1", "t1", ready={"at": "x", "jobs": {}})["blockers"]
        self.assertTrue(any("already has its one post" in b for b in bl), bl)
        p = stage_a_test("t2", "pA", "CC4")
        p["ofm_stage"] = "production"
        p["ofm_metrics"] = {"posts": [{"id": "x"}]}
        self.p(S, "get_campaigns", lambda: [p])
        bl = CP.check("job-b", "EC-1", "t2", ready={"at": "x", "jobs": {}})["blockers"]
        self.assertFalse(any("already has its one post" in b for b in bl), bl)                     # a window takes many

    def test_publisher_never_holds_production(self):
        t = stage_a_test("t1", "pA", "CC4")
        t["ofm_stage"] = "production"
        self.assertFalse(any("R-GRID-TRY" in b for b in self._check(t, True)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
