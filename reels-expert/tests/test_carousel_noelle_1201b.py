"""carq-noelle-1201b: a carousel the Analyst's audit passed posts without Elle's Approve; Elle sees it in Review and may flip it.

Owner words, Vincent Dec 1 2026: "so elle need to approve carousels? what r u talking about".

 N1 the gate (carousel_post.check): the audit decides (R-CAROUSEL-POST-GATE: approve, US fit 70+). No Approve from Elle is needed;
    her (or Vincent's) Reject or Fix in Review holds it; a remake back on the same job after her Fix posts only once the audit is
    newer than the Fix; her Approve never overrides a failed audit
 N2 the queue (carousel_autoqueue): an audit-passed carousel with no decision queues ONCE by itself; her Reject or Fix keeps it out;
    the 48 h "approved, not queued" alarm counts from when the server first saw it cleared, never from the old audit date
 N3 Elle's list (review_queue.carousels_view): an undecided carousel stays in her feed, queued or not, with a plain note that it
    posts by itself; it leaves once it is going out; her Reject there holds the queued row at post time (phone plan)
Temp files and stubs only (tests.test_carousel_autoqueue_1201 helpers): nothing reads or writes live state, raises a card or posts.
Usage (repo root): .venv/bin/python -m unittest tests.test_carousel_noelle_1201b -v"""
from __future__ import annotations

import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT / "core"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import tests.test_carousel_autoqueue_1201 as T  # noqa: E402  (temp-state fixtures, fakes and the stubbed gate)

CP, CAQ, COK, MG, CF, PC, MI = T.CP, T.CAQ, T.COK, T.MG, T.CF, T.PC, T._MI
JOB, PID, NOW = T.JOB, T.PID, T.NOW
import carousel_plan as CPL  # noqa: E402
import review_queue as RQ  # noqa: E402


class GateBase(T.Base):
    """carousel_post.check with its outside reads stubbed; the COO step and the audit step are the real code."""

    def setUp(self):
        super().setUp()
        self.audits = {JOB: {"verdict": "approve", "us_fit": 72, "at": "2026-11-16T19:04:20Z", "fails": []}}
        self.p(CPL, "load", lambda: {"audits": self.audits})
        self.p(CP, "_account_alerts", lambda pid, tests: [])
        self.p(CP, "post_accounts_blocker", lambda pid, now=None: None)
        self.p(MI, "post_problem", lambda account, test_id=None, job_id=None: None)
        self.p(MG, "registry", lambda: {})
        self.p(MG, "sha_of", lambda p: "s-" + Path(p).name)
        both = {}
        for n in (1, 2, 3):
            f = self.tmp / f"both_{n}.jpg"
            f.write_bytes(b"x" * 10)
            both["s-slide_0%d.png" % n] = {"both_file": str(f), "both_sha": "b%d" % n}
        self.p(MG, "both_image", lambda sha, reg=None: both.get(sha))
        self.p(MG, "check_file", lambda p: None)
        self.p(CF, "_grid_hold", lambda pid: False)
        self.ready = {"at": NOW.isoformat(), "jobs": self.jobs}

    def blockers(self):
        return CP.check(JOB, "EC-1", "", caption="photo booths 4L", ready=self.ready, grid=True, account=PID)["blockers"]


class N1Gate(GateBase):
    def test_an_audit_pass_needs_no_approve_from_elle(self):
        self.assertEqual(COK.load()["items"], {})
        self.assertEqual(self.blockers(), [])

    def test_her_reject_holds_it(self):
        self.approve(state="skipped", at="2026-12-01T12:00:00Z")
        b = self.blockers()
        self.assertTrue(any("Elle rejected it in Review" in x for x in b), b)

    def test_her_fix_holds_it(self):
        self.approve(state="fix", at="2026-12-01T12:00:00Z")
        b = self.blockers()
        self.assertTrue(any("sent it back for a remake" in x for x in b), b)

    def test_a_remake_back_on_the_same_job_waits_for_a_newer_audit(self):
        self.approve(state="fix", at="2026-12-01T12:00:00Z")
        d = COK.load()
        d["items"][T.KEY]["both"] = ["old1", "old2", "old3"]             # the Fix was for the old files: these are new ones
        COK._save(d)
        b = self.blockers()
        self.assertTrue(any("remake is back" in x for x in b), b)
        self.audits[JOB]["at"] = "2026-12-01T13:00:00Z"                  # the Analyst audited the remake after her Fix
        self.assertEqual(self.blockers(), [])

    def test_her_approve_never_overrides_a_failed_audit(self):
        self.approve()
        self.audits[JOB] = {"verdict": "redo", "us_fit": 40, "fails": ["US fit 40 under 70"], "at": "2026-11-16T19:04:20Z"}
        b = self.blockers()
        self.assertTrue(any("redo" in x for x in b), b)
        self.audits.pop(JOB)
        self.assertTrue(any("has not audited" in x for x in self.blockers()))

    def test_her_old_approve_of_other_files_still_posts(self):
        self.approve()
        d = COK.load()
        d["items"][T.KEY]["both"] = ["old1", "old2", "old3"]             # "changed": the audit decides, not a new Approve
        COK._save(d)
        self.assertEqual(self.blockers(), [])


class N2Queue(T.QBase):
    def setUp(self):
        super().setUp()
        self.p(CPL, "load", lambda: {"audits": {JOB: {"verdict": "approve", "us_fit": 72, "at": "2026-11-16T19:04:20Z"}}})
        self.p(MG, "registry", lambda: {})                               # never the live media registry
        self.p(MG, "sha_of", lambda p: None)

    def test_an_audit_pass_queues_once_by_itself(self):
        for i in range(3):
            self.run_q(now=NOW + timedelta(minutes=20 * i))
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["status"], rows[0]["request_id"]), ("queued", "autoq:" + JOB + ":EC-1"))
        self.assertIn("the Analyst's audit", rows[0]["actor"])

    def test_her_reject_or_fix_keeps_it_out(self):
        for st in ("skipped", "fix"):
            self.approve(state=st)
            self.run_q()
            self.assertEqual(self.rows(), [], st)

    def test_a_carousel_the_audit_did_not_pass_is_never_queued(self):
        self.jobs[JOB]["qa"] = {"EC-1": "redo"}
        CP._dump(CP.READY, {"at": NOW.isoformat(), "jobs": self.jobs})
        self.run_q()
        self.assertEqual(self.rows(), [])

    def test_the_48h_alarm_counts_from_when_it_was_first_seen_cleared(self):
        cards = []
        card = lambda title, body, key: cards.append((title, body, key)) or {"id": "wp_x"}  # noqa: E731
        self.blockers[JOB] = ["R-GRID-TRY: her grid try is being judged: nothing new goes on her grid until it is"]
        CAQ.run(now=NOW, card=card, phone={"known": True, "offline": False})
        self.assertEqual(cards, [], "the audit is 15 days old, but it was cleared to queue only now")
        CAQ.run(now=NOW + timedelta(hours=49), card=card, phone={"known": True, "offline": False})
        self.assertEqual(len(cards), 1)
        self.assertIn("The Analyst's audit approved", cards[0][1])
        self.assertIn("grid try", cards[0][1])
        self.assertNotIn("R-", cards[0][0] + cards[0][1])


class N3ElleList(GateBase):
    def setUp(self):
        super().setUp()
        self.p(RQ, "STATE", self.tmp)
        self.p(RQ, "CONTENT_TEST", self.tmp / "review_content_test.json")
        self.p(RQ, "_dims", lambda p: (1080, 1350))
        self.p(RQ, "_content_img", lambda p, tag: "/img/" + tag)
        self.p(RQ, "_carousel_accounts_ticks", lambda: None)
        self.p(RQ, "_log", lambda row: None)
        self.p(RQ, "_write_redos", lambda: None)
        import state as ST
        self.p(ST, "get_campaign", lambda tid: {})                       # never the live Test list
        CP._dump(self.tmp / "carousel_ready.json", {"at": NOW.isoformat(), "jobs": self.jobs})

    def seed_post(self, status):
        CP._write({"posts": [{"request_id": "autoq:" + JOB + ":EC-1", "kind": "carousel", "job_id": JOB, "ec_id": "EC-1",
                              "test_id": None, "grid": True, "profile_id": PID, "status": status,
                              "scheduled_for": T.ny(2, 18, 45).isoformat(), "at": "2026-12-01T13:00:00Z"}],
                   "config": {"enabled": True}, "config_history": []})

    def feed(self):
        return {i["job_id"]: i for i in RQ.carousels_view("Elle")["items"]}

    def test_undecided_stays_in_her_feed_with_a_plain_note(self):
        it = self.feed()[JOB]
        self.assertIn("by itself", it["auto"])
        self.assertIn("Reject or Fix", it["auto"])
        self.seed_post("queued")
        it = self.feed()[JOB]
        self.assertIn("queued and posts by itself", it["auto"])
        self.assertNotIn("R-", it["auto"])

    def test_it_leaves_her_feed_once_it_is_going_out(self):
        for st in ("phone_posting", "published"):
            self.seed_post(st)
            self.assertNotIn(JOB, self.feed(), st)

    def test_her_reject_in_review_holds_the_queued_row_at_post_time(self):
        self.seed_post("queued")
        view = RQ.carousels_view("Elle")
        r = RQ.content_decide("Elle", "carousel:" + JOB, "EC-1", "reject", note="her face looks off", view=view)
        self.assertTrue(r["ok"], r)
        self.assertNotIn(JOB, self.feed())
        self.p(PC, "_phone", lambda: True)
        self.p(PC, "_model", lambda job_id: None)
        self.p(CP, "_ready", lambda: self.ready)
        row = next(x for x in PC.plan(now=T.ny(2, 18, 40), ready=self.ready)["rows"] if x["job_id"] == JOB)
        self.assertIn("rejected it in Review", row.get("blocker") or "")
        self.assertEqual(row["slides"], [])


if __name__ == "__main__":
    unittest.main()
