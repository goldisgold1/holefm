"""machine-qa-mode-1202 (PC Claude Dec 2, option (b) under Vincent's delegation; R-MACHINE-QA): what machine_qa means for Reels.
  off              machine_qa off: shadow, today's gates (unchanged).
  person approves  machine_qa on while NO Review check may decide (proven on the answer key AND switched on): every Reel needs
                   Elle's or Vincent's Approve; the machine's own passes never let a Reel post; its verdicts are a practice note;
                   it never pauses, never raises a card and never sends a Reel to remake.
  machine decides  machine_qa on and at least one check may decide: the Dec 1 behaviour (R-REEL-REVIEW).
Resume of the reviewer's pause is refused, with a plain reason, until a check may decide; the pause card says so and offers no Resume.
Temp state only (reviewer store, problems board); switches and scores are hooks. No network, no paid call.
Run: .venv/bin/python -m unittest tests.test_machine_qa_mode_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="mqmode-"))
os.environ.setdefault("MACHINE_REVIEW_STATE", str(TMP / "mr"))
os.environ.setdefault("REVIEWER_SCORE_FILE", str(TMP / "score.json"))
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import machine_review as MR  # noqa: E402
import problems as PB  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="mqm-", dir=TMP))
        self.on, self.proven, self.people, self.cards = set(), set(), {}, []
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS.update({"named": lambda n: n in self.on, "proven": lambda n: n in self.proven,
                              "switch": lambda k: k in self.on, "card": lambda **kw: self.cards.append(kw) or "card-1"})
        self.p = [mock.patch.object(MR, "STORE", self.d / "machine_review.json"), mock.patch.object(MR, "LOCKF", self.d / ".lock"),
                  mock.patch.object(MR, "LOG", self.d / "log.jsonl"), mock.patch.object(MR, "ALARMS", self.d / "alarms.jsonl"),
                  mock.patch.object(MR, "person_decision", lambda kind, i, f: self.people.get(i))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        MR.TEST_HOOKS.clear()

    def rec(self, rv, route="pass", verdict="pass", why=""):
        MR.record("reel", rv, f"/{rv}", {"verdict": verdict, "reasons": [why] if why else [],
                                         "gate": {"route": route, "why": why, "checks": [], "look": False}})

    def machine_decides(self):
        self.on |= {"reel", MR.FACE_GEMINI_SWITCH}
        self.proven.add("face_gemini")


class Mode(Base):
    def test_the_mode_is_named_from_the_switch_and_the_proven_checks(self):
        self.assertEqual(MR.reel_mode(), MR.MODE_OFF)
        self.on.add("reel")
        self.assertEqual(MR.reel_mode(), MR.MODE_PERSON)
        self.proven.add("face_gemini")                      # proven but its switch is off: it cannot decide
        self.assertEqual(MR.reel_mode(), MR.MODE_PERSON)
        self.proven.clear()
        self.on.add(MR.FACE_GEMINI_SWITCH)                  # switched on but not proven
        self.assertEqual(MR.reel_mode(), MR.MODE_PERSON)
        self.proven.add("face_gemini")
        self.assertEqual(MR.reel_mode(), MR.MODE_MACHINE)
        self.assertEqual(MR.deciding_checks(), ["face_gemini"])
        self.assertEqual(MR.status()["reel_mode"], MR.MODE_MACHINE)


class PersonApproves(Base):
    def test_a_machine_pass_never_lets_a_reel_post(self):
        self.on.add("reel")
        self.rec("P")
        self.assertIsNone(MR.machine_ok("reel", "P", "/P"))
        self.machine_decides()
        self.assertEqual((MR.machine_ok("reel", "P", "/P") or {}).get("by"), MR.BY)

    def test_the_held_reason_asks_for_a_persons_approve(self):
        self.on.add("reel")
        self.rec("P")
        h = MR.held_reason("reel", "P", "/P")
        self.assertIn("Approve", h)
        self.assertIn("Elle", h)
        self.assertIn("no Review check is proven", h)
        self.assertNotIn("resume", h.lower())
        self.people["R"] = {"decision": "rejected", "by": "Elle", "same_file": True}
        self.rec("R")
        self.assertIn("Elle rejected it", MR.held_reason("reel", "R", "/R"))

    def test_autopost_gate_waits_for_a_person_and_a_persons_approve_posts(self):
        import autopost as AP
        import reel_post as RP
        self.on.add("reel")
        self.rec("P")
        approved = {}
        with mock.patch.object(RP, "review_ok", lambda rv, out: approved.get(rv)), \
                mock.patch.object(RP, "publish_as_is", lambda rv, out: None):
            self.assertIn("Approve", AP.machine_gate({"id": "P", "output": "/P"}) or "")
            approved["P"] = {"by": "Elle"}
            self.assertIsNone(AP.machine_gate({"id": "P", "output": "/P"}))
            self.on.discard("reel")                         # off: today's gates only (unchanged)
            approved.clear()
            self.assertIsNone(AP.machine_gate({"id": "P", "output": "/P"}))

    def test_never_routes_a_reel_to_remake(self):
        self.on.add("reel")
        v = {"verdict": "fail", "reasons": ["x"], "gate": {"route": "fail", "why": "not her face"}}
        sent = []
        fake = type(sys)("review_queue")
        fake.sendback = lambda *a, **k: sent.append(a) or {"ok": True}
        with mock.patch.dict(sys.modules, {"review_queue": fake}):
            self.assertIsNone(MR.route("reel", {"id": "F", "ec_id": "EC", "file_ref": "/F"}, v))
            self.assertEqual(sent, [])
            self.machine_decides()
            self.assertEqual((MR.route("reel", {"id": "F", "ec_id": "EC", "file_ref": "/F"}, v) or {}).get("to"), "remake")

    def test_never_pauses_or_raises_a_card_it_only_records_would_pause(self):
        self.on.add("reel")
        now = datetime.now(timezone.utc)
        for i in range(8):
            self.rec(f"F{i}", route="fail", verdict="fail", why="not her face")
        cp = MR.check_pause(now)
        self.assertFalse(cp["reel"]["paused"])
        self.assertEqual(self.cards, [])
        self.assertIn("reel", MR._load().get("would_pause") or {})
        self.machine_decides()
        cp = MR.check_pause(now)
        self.assertTrue(cp["reel"]["paused"])
        self.assertEqual(len(self.cards), 1)

    def test_elles_list_keeps_its_counts_and_says_practice(self):
        self.on.add("reel")
        self.rec("P")
        b = {"tabs": {"production": [{"rv_id": "P", "output": "/P", "review": {"state": "new"}}]}, "waiting": 1,
             "waiting_by_tab": {"production": 1}}
        f = MR.review_filter(json.loads(json.dumps(b)))
        self.assertEqual(f["waiting"], 1)
        self.assertTrue(f["tabs"]["production"][0]["reviewer"]["practice"])
        self.machine_decides()
        self.assertEqual(MR.review_filter(json.loads(json.dumps(b)))["waiting"], 0)


class Resume(Base):
    def pause(self):
        with MR._locked() as d:
            d["pause"]["reel"] = {"on": True, "since": "2026-12-01T21:52:08Z", "why": "people turned down 15 of 23"}

    def test_resume_is_refused_until_a_check_may_decide(self):
        self.on.add("reel")
        self.pause()
        r = MR.resume("reel", "Vincent")
        self.assertFalse(r["ok"])
        self.assertIn("Refused", r["error"])
        self.assertIn("proven", r["error"])
        self.assertTrue(MR.paused("reel"), "the pause stays")
        self.machine_decides()
        self.assertTrue(MR.resume("reel", "Vincent")["ok"])
        self.assertIsNone(MR.paused("reel"))

    def test_stories_keep_their_resume(self):
        with MR._locked() as d:
            d["pause"]["story"] = {"on": True, "since": "2026-12-01T00:00:00Z", "why": "x"}
        self.assertTrue(MR.resume("story", "Vincent")["ok"])


class Card(Base):
    def test_person_mode_card_offers_no_resume(self):
        c = MR.pause_card("reel", "people turned down 15 of 23 rated reel passes", MR.MODE_PERSON)
        self.assertFalse(any("resume" in a.lower() for a in c["asks_for"]))
        self.assertIn("refused", c["details"])
        self.assertIn("Approve", c["details"])
        m = MR.pause_card("reel", "x", MR.MODE_MACHINE)
        self.assertTrue(any("resume" in a.lower() for a in m["asks_for"]))

    def test_the_open_pause_card_is_rewritten_once_and_others_are_left_alone(self):
        self.on.add("reel")
        with mock.patch.object(PB, "PATH", self.d / "problems.json"), mock.patch.object(PB, "LOCK", self.d / ".problems.lock"):
            old = PB.log(title="Machine reviewer paused for Reels", owner="ceo", raised_by="Machine reviewer", kind="decision",
                         details="people turned down 15 of 23 rated reel passes in 7 days (limit 10%). New passes do not post",
                         asks_for=["Look at this week's Reels outputs and resume (python core/machine_review.py resume reel)",
                                   "Leave it paused: no new Reels post"], key="mrpause:reel:2026-12-01")["problem"]
            other = PB.log(title="Something else", owner="ceo", raised_by="x", details="keep me", key="other:1")["problem"]
            with MR._locked() as d:
                d["pause"]["reel"] = {"on": True, "since": "2026-12-01T21:52:08Z",
                                      "why": "people turned down 15 of 23 rated reel passes in 7 days (limit 10%)"}
            self.assertEqual(MR.sync_pause_card(pb=PB), 1)
            self.assertEqual(MR.sync_pause_card(pb=PB), 0, "once: the same text is not written again")
            rows = {p["id"]: p for p in PB._read()["problems"]}
            p = rows[old["id"]]
            self.assertFalse(any("resume" in a.lower() for a in p["asks_for"]))
            self.assertIn("refused", p["details"])
            self.assertIn("15 of 23", p["details"])
            self.assertEqual(p["status"], "open")
            self.assertEqual([h["action"] for h in p["history"]], ["log", "note"])
            self.assertEqual(rows[other["id"]]["details"], "keep me")

    def test_sync_never_touches_the_live_board_from_a_test(self):
        self.assertEqual(MR.sync_pause_card(), 0)   # no pb given + test hooks set = the live board is not read or written


if __name__ == "__main__":
    unittest.main()
