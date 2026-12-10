"""reviewer-gate-1201: who decides a finished Reel (core/machine_review.gate).

Owner rules (Dec 1): a check may decide alone only when the newest score file shows it at or above the bar, it is switched on,
and the file is under 30 days old. reviewer-decides-1201b (Vincent Dec 1, later: "the reviewer decide on its own and elle can see
rejects reels and approve re to correct it"): such a proven check rejects; every other Reel passes and may post. An unproven
would-fail, an unsure or an unread check never blocks: it marks the Reel "worth a look" (a flag only). Nothing is sent to Elle to
decide; the old skip switch (machine_qa_skip_elle) is no longer read. (Before Dec 1 b: below the bar, a fail went to Elle.)

 G1 nothing proven: a would-fail or an unsure passes with the look flag; all-pass passes without it
 G2 proven AND switched on AND would fail = the machine rejects it; proven but switched off, or switched on but not proven = pass
 G3 the old skip switch changes nothing: all pass with a proven check passes, with the switch on or off
 G4 the live actions follow the gate (machine_qa on): a pass clears posting, only a reject goes to remake, Elle's list keeps every
    Reel with the machine's verdict, the held reason says rejected and why; a verdict with no gate is judged by its stored checks.
    Switch off: nothing clears or routes
 G5 proven() itself: under the bar, an incomplete run, another question version or a run older than 30 days = not proven
 G6 judge() records the gate on every Reel verdict; Stories and carousels have no gate and keep their rules
Temp state only; switches, scores and readers are hooks. No network, no paid call.
Usage (repo root): .venv/bin/python -m unittest tests.test_reviewer_gate_1201 -v"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="revgate-test-"))
os.environ["MACHINE_REVIEW_STATE"] = str(TMP / "mr")
os.environ["REVIEWER_SCORE_FILE"] = str(TMP / "score.json")
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import machine_review as MR  # noqa: E402

try:
    import reviewer_score as RS  # noqa: E402
except ImportError:
    RS = None
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def chk(name, result="pass", would=None, read=True, reason=""):
    rd = {"read": read}
    if would is not None:
        rd["would"] = would
    return {"name": name, "result": result, "reason": reason, "readings": rd}


def eyes(result="pass", reason=""):
    return {"name": "eyes", "result": result, "reason": reason, "readings": {"fps": 30}}


class Base(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(MR, "gate"), "core/machine_review.gate does not exist yet")
        self.on, self.proven = set(), set()
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS.update({"named": lambda n: n in self.on, "proven": lambda n: n in self.proven,
                              "switch": lambda k: k in self.on,
                              "deciding": lambda: ["face_gemini"]})  # machine-qa-mode-1202: this suite tests "machine decides" (a check may decide); "person approves" is in tests/test_machine_qa_mode_1202

    def tearDown(self):
        MR.TEST_HOOKS.clear()

    def g(self, checks):
        return MR.gate(checks)


class G1NothingProven(Base):
    def test_would_fail_passes_worth_a_look(self):
        self.on |= {MR.FACE_GEMINI_SWITCH, MR.SKIP_SWITCH}
        g = self.g([eyes(), chk("face_gemini", "fail", "fail", reason="not her face: at 2 s nose"), chk("flaws", would="pass")])
        self.assertEqual(g["route"], "pass")
        self.assertTrue(g["look"])
        self.assertIn("not her face", g["why"])

    def test_unsure_passes_worth_a_look(self):
        for c in ([eyes("unsure", "her face was not found")], [eyes(), chk("source", read=False)]):
            g = self.g(c)
            self.assertEqual(g["route"], "pass")
            self.assertTrue(g["look"])

    def test_all_pass_but_nothing_proven_passes(self):
        g = self.g([eyes(), chk("source", would="pass"), chk("face_gemini", would="pass"), chk("flaws", would="pass")])
        self.assertEqual(g["route"], "pass")
        self.assertFalse(g["look"])


class G2Proven(Base):
    def test_proven_and_on_and_fail_fails_alone(self):
        self.on.add(MR.FACE_GEMINI_SWITCH)
        self.proven.add("face_gemini")
        g = self.g([eyes(), chk("face_gemini", "fail", "fail", reason="not her face: at 2 s nose"), chk("flaws", would="pass")])
        self.assertEqual(g["route"], "fail")
        self.assertIn("not her face", g["why"])

    def test_proven_but_switched_off_passes(self):
        self.proven.add("face_gemini")
        g = self.g([eyes(), chk("face_gemini", "pass", "fail", reason="")])
        self.assertEqual(g["route"], "pass")
        self.assertTrue(g["look"])

    def test_switched_on_but_below_the_bar_passes(self):
        self.on.add(MR.SOURCE_SWITCH)
        g = self.g([eyes(), chk("source", "fail", "fail", reason="lost from the source: the reveal")])
        self.assertEqual(g["route"], "pass")
        self.assertIn("the reveal", g["why"])

    def test_an_answer_from_the_unscored_fallback_model_never_decides(self):
        self.on.add(MR.SOURCE_SWITCH)
        self.proven.add("source")
        c = chk("source", "fail", "fail", reason="lost from the source: the reveal")
        c["readings"]["model"] = "gemini-3.1-flash-lite"
        self.assertEqual(self.g([eyes(), c])["route"], "pass")
        c["readings"]["model"] = __import__("reel_compare").MODEL
        self.assertEqual(self.g([eyes(), c])["route"], "fail")

    def test_the_local_eyes_never_decide_alone(self):
        self.on |= {MR.FACE_GEMINI_SWITCH}
        self.proven |= {"eyes", "face_gemini"}
        g = self.g([eyes("fail", "not her face for 2 s"), chk("face_gemini", would="pass")])
        self.assertEqual(g["route"], "pass")
        self.assertTrue(g["look"])


class G3SkipSwitchRetired(Base):
    def setUp(self):
        super().setUp()
        self.on |= {MR.FACE_GEMINI_SWITCH}
        self.proven.add("face_gemini")
        self.ok = [eyes(), chk("source", would="pass"), chk("face_gemini", would="pass"), chk("flaws", would="pass")]

    def test_all_pass_with_a_proven_check_passes_with_or_without_the_skip_switch(self):
        self.assertEqual(self.g(self.ok)["route"], "pass")
        self.on.add(MR.SKIP_SWITCH)
        self.assertEqual(self.g(self.ok)["route"], "pass")
        self.assertFalse(self.g(self.ok)["look"])

    def test_an_unread_or_unsure_other_check_only_flags(self):
        for c in (self.ok[:3] + [chk("flaws", read=False)], [eyes("unsure", "blur")] + self.ok[1:],
                  self.ok[:3] + [chk("flaws", would="unsure")], self.ok[:3] + [chk("flaws", would="fail", reason="")]):
            g = self.g(c)
            self.assertEqual(g["route"], "pass")
            self.assertTrue(g["look"])


class G4LiveActions(Base):
    def setUp(self):
        super().setUp()
        st = TMP / f"mr-{self._testMethodName}"
        self.p = [mock.patch.object(MR, k, v) for k, v in (("STATE", st), ("STORE", st / "machine_review.json"),
                                                           ("LOG", st / "log.jsonl"), ("LOCKF", st / ".lock"),
                                                           ("ALARMS", st / "alarms.jsonl"))]
        for x in self.p:
            x.start()
        self.sent = []
        self.fake_rq = types.SimpleNamespace(
            sendback=lambda person, rv, ec="", reasons=None, note="": self.sent.append((rv, note)) or {"ok": True, "plan": {}})
        self._rq = sys.modules.get("review_queue")
        sys.modules["review_queue"] = self.fake_rq
        self._pd = MR.person_decision
        MR.person_decision = lambda kind, i, f: None

    def tearDown(self):
        super().tearDown()
        for x in self.p:
            x.stop()
        MR.person_decision = self._pd
        if self._rq is not None:
            sys.modules["review_queue"] = self._rq
        else:
            sys.modules.pop("review_queue", None)

    def rec(self, rv, route, verdict="pass", why="", routed=False, checks=None):
        g = {"route": route, "why": why, "checks": []} if route else None
        MR.record("reel", rv, f"/{rv}", {"verdict": verdict, "reasons": [why] if why else [], **({"gate": g} if g else {}),
                                         **({"checks": checks} if checks is not None else {})})
        if routed:
            with MR._locked() as d:
                d["verdicts"][MR._vk("reel", rv, f"/{rv}")]["routed"] = {"to": "remake", "ok": True}

    def test_a_pass_clears_posting(self):
        self.on.add("reel")
        self.rec("S", "skip")
        self.rec("E", "elle")
        self.rec("P", "pass")
        self.rec("OLD", None, checks=[eyes()])
        self.rec("BARE", None)
        for rv in ("S", "E", "P", "OLD"):
            self.assertEqual((MR.machine_ok("reel", rv, f"/{rv}") or {}).get("by"), MR.BY, rv)
        self.assertIsNone(MR.machine_ok("reel", "BARE", "/BARE"), "no checks stored: not judged")
        self.on.discard("reel")
        self.assertIsNone(MR.machine_ok("reel", "S", "/S"), "switch off: shadow")

    def test_only_a_fail_goes_to_remake(self):
        self.on.add("reel")
        v = {"verdict": "fail", "reasons": ["not her face"], "gate": {"route": "fail", "why": "not her face: at 2 s"}}
        rt = MR.route("reel", {"id": "F", "ec_id": "EC", "file_ref": "/F"}, v)
        self.assertEqual(rt["to"], "remake")
        self.assertIn("not her face", self.sent[-1][1])
        for g in ({"route": "elle", "why": "x"}, {"route": "pass", "why": "x", "look": True}, None):
            v = {"verdict": "fail", "reasons": ["x"], **({"gate": g} if g else {})}
            self.assertIsNone(MR.route("reel", {"id": "N", "file_ref": "/N"}, v))
        cnj = {"verdict": "unsure", "final": "could_not_judge", "reasons": ["blur"], "gate": {"route": "pass", "why": "blur", "look": True}}
        self.assertIsNone(MR.route("reel", {"id": "C", "file_ref": "/C"}, cnj), "could not judge passes (worth a look)")
        self.assertEqual(len(self.sent), 1)

    def test_elles_list_keeps_every_reel(self):
        self.on.add("reel")
        self.rec("S", "skip")
        self.rec("F", "fail", "fail", "not her face", routed=True)
        self.rec("E", "elle", "fail", "lost from the source")
        B = {"tabs": {"production": [{"rv_id": x, "output": f"/{x}"} for x in ("S", "F", "E", "NEW")]}, "waiting": 4,
             "waiting_by_tab": {"production": 4}}
        f = MR.review_filter(json.loads(json.dumps(B)))
        self.assertEqual([i["rv_id"] for i in f["tabs"]["production"]], ["S", "F", "E", "NEW"])
        self.assertEqual([i["reviewer"]["mark"] for i in f["tabs"]["production"]], ["passed", "rejected", "passed", "not read yet"])
        self.assertEqual(f["waiting"], 1)
        self.on.discard("reel")
        g = MR.review_filter(json.loads(json.dumps(B)))
        self.assertEqual(g["waiting"], 4, "practice: the counts stay")

    def test_held_reason_says_rejected_and_why(self):
        self.on.add("reel")
        self.rec("F", "fail", "fail", "not her face", routed=True)
        h = MR.held_reason("reel", "F", "/F")
        self.assertIn("rejected", h)
        self.assertIn("not her face", h)
        self.assertNotIn("sent it to Elle", h)

    def test_a_pass_stands_when_its_switches_or_score_change(self):
        self.on |= {"reel", MR.FACE_GEMINI_SWITCH}
        self.proven.add("face_gemini")
        checks = [eyes(), chk("source", would="pass"), chk("face_gemini", would="pass"), chk("flaws", would="pass")]
        self.rec("S", "pass", checks=checks)
        for undo in (lambda: self.proven.discard("face_gemini"), lambda: self.on.discard(MR.FACE_GEMINI_SWITCH)):
            undo()
            self.assertEqual((MR.machine_ok("reel", "S", "/S") or {}).get("by"), MR.BY)

    def test_the_pause_counts_what_the_machine_decided(self):
        cards = []
        MR.TEST_HOOKS["card"] = lambda **kw: cards.append(kw) or "card-1"
        self.on.add("reel")
        now = datetime.now(timezone.utc)
        for i in range(8):   # passes (some only worth a look)
            self.rec(f"E{i}", "elle" if i % 2 else "pass", "fail", "would fail")
        cp = MR.check_pause(now)
        self.assertFalse(cp["reel"]["paused"], cp["reel"])
        self.assertEqual(cards, [])
        for i in range(10):
            self.rec(f"F{i}", "fail", "fail", "not her face", routed=True)
        cp = MR.check_pause(now)
        self.assertTrue(cp["reel"]["paused"], cp["reel"])
        self.assertEqual((cp["reel"]["day_items"], cp["reel"]["day_bad"]), (18, 10))
        self.assertEqual(len(cards), 1)


@unittest.skipIf(RS is None, "core/reviewer_score.py does not exist yet")
class G5Proven(unittest.TestCase):
    def setUp(self):
        self.path = TMP / "g5.json"
        RS.HOOKS.clear()
        RS.HOOKS["version"] = lambda n: "v1"

    def tearDown(self):
        RS.HOOKS.clear()

    def write(self, **kw):
        s = {"name": "face_gemini", "plain": "face and hair", "version": "v1", "own_n": 10, "caught": 9, "approved_n": 20,
             "stopped": 1, "complete": True, "incomplete": 0, "runs_per_reel": 2, "first_run": "2026-12-01T10:00:00Z", **kw}
        self.path.write_text(json.dumps({"at": "2026-12-02T10:00:00Z", "checks": {"face_gemini": s}}))

    def test_at_the_bar(self):
        self.write()
        self.assertTrue(RS.proven("face_gemini", NOW, self.path))

    def test_under_the_bar(self):
        for kw in ({"caught": 8}, {"own_n": 4, "caught": 4}, {"stopped": 2}, {"approved_n": 9, "stopped": 0},
                   {"complete": False, "incomplete": 3}, {"runs_per_reel": 1}):
            self.write(**kw)
            self.assertFalse(RS.proven("face_gemini", NOW, self.path), kw)

    def test_another_question_version(self):
        self.write(version="v0")
        self.assertFalse(RS.proven("face_gemini", NOW, self.path))

    def test_older_than_30_days(self):
        self.write(first_run="2026-11-09T11:00:00Z")
        self.assertFalse(RS.proven("face_gemini", NOW, self.path))
        self.write(first_run="2026-11-11T13:00:00Z")
        self.assertTrue(RS.proven("face_gemini", NOW, self.path))

    def test_no_file_or_a_broken_file(self):
        self.assertFalse(RS.proven("face_gemini", NOW, TMP / "none.json"))
        self.path.write_text("{half")
        self.assertFalse(RS.proven("face_gemini", NOW, self.path))

    def test_the_gate_reads_it(self):
        self.write()
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS["named"] = lambda n: n == MR.FACE_GEMINI_SWITCH
        old = RS.SCORE
        RS.SCORE = self.path
        try:
            g = MR.gate([eyes(), chk("face_gemini", "fail", "fail", reason="not her face")], now=NOW)
        finally:
            RS.SCORE = old
            MR.TEST_HOOKS.clear()
        self.assertEqual(g["route"], "fail")


class G6Judge(Base):
    def test_every_reel_verdict_carries_its_gate(self):
        MR.TEST_HOOKS.update({"eyes": lambda p, m: {"band": "BROKEN", "reasons": ["not her face for 2 s"], "seconds": 1,
                                                    "readings": {}}, "source": lambda it: None})
        p = TMP / "j.mp4"
        p.write_bytes(b"x")
        v = MR.judge("reel", {"id": "J", "ec_id": "EC-J", "file_ref": "/j", "path": str(p), "model": "M1"})
        self.assertEqual(v["verdict"], "fail", "the verdict is still what the checks say")
        self.assertEqual(v["gate"]["route"], "pass", "nothing proven: it passes, worth a look")
        self.assertTrue(v["gate"]["look"])
        # launch1202 (body-check-1202): a silent check is recorded on the verdict but never in the gate
        self.assertEqual([c["name"] for c in v["gate"]["checks"]], [c["name"] for c in v["checks"] if not c.get("silent")])

    def test_stories_have_no_gate(self):
        MR.TEST_HOOKS["face"] = lambda p: {"faces": 1, "dist": 0.80}
        p = TMP / "s.jpg"
        p.write_bytes(b"x")
        v = MR.judge("story", {"id": "story:a", "file_ref": ["b"], "path": str(p), "model": "M1"})
        self.assertEqual(v["verdict"], "fail")
        self.assertNotIn("gate", v)


if __name__ == "__main__":
    unittest.main()
