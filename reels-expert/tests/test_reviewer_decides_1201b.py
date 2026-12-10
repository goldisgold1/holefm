"""reviewer-decides-1201b: the reviewer decides a finished Reel on its own; Elle sees every Reel and may flip it.

Owner words, Vincent Dec 1 2026: "elle sees every reels and can double check if needed, the reviewer decide on its own and elle can
see rejects reels and approve re to correct it".

 D1 the gate: only a check that passed its score (switched on, at the bar, fresh, its scored model) may reject. Anything else (an
    unproven would-fail, an unsure, an unread check, the local eyes) never blocks: the Reel passes with a "worth a look" flag.
    There is no "Elle decides" route any more, and the old skip switch changes nothing.
 D2 posting (machine_qa on): a pass posts (today's shadow verdicts routed "elle" / "skip" count as passes); a reject never does; a
    person's Reject or Fix of the same file wins over a pass; switch off = nothing clears (shadow)
 D3 remake: only a reject goes to remake; a reject judged before the switch went on goes to remake on the next run, once
 D4 Elle's list keeps every finished Reel with the machine's verdict on it; with the switch on, what the machine decided does not
    count as waiting; off (practice) the counts stay
 D5 her flip wins and is logged: Approve on a reject = a false alarm + a flip row; Reject on a pass = a missed fault + a flip row
 D6 plain words: the held reason and the outputs view never say "with Elle" and name each check with its own reason; the pause
    counts every Reel the machine decided
 D7 her feed (core/review_cache): a Reel the machine sent back stays in her "To review" list so she can Approve it; a Reel a
    person decided goes to Reviewed as before
Temp state only; switches, scores, readers and the Review queue are hooks. No network, no paid call.
Usage (repo root): .venv/bin/python -m unittest tests.test_reviewer_decides_1201b -v"""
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
TMP = Path(tempfile.mkdtemp(prefix="revdecides-test-"))
os.environ["MACHINE_REVIEW_STATE"] = str(TMP / "mr")
os.environ["REVIEWER_SCORE_FILE"] = str(TMP / "score.json")
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import machine_review as MR  # noqa: E402


def chk(name, result="pass", would=None, read=True, reason=""):
    rd = {"read": read}
    if would is not None:
        rd["would"] = would
    return {"name": name, "result": result, "reason": reason, "readings": rd}


def eyes(result="pass", reason=""):
    return {"name": "eyes", "result": result, "reason": reason, "readings": {"fps": 30}}


class Base(unittest.TestCase):
    def setUp(self):
        self.on, self.proven = set(), set()
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS.update({"named": lambda n: n in self.on, "proven": lambda n: n in self.proven,
                              "switch": lambda k: k in self.on,
                              "deciding": lambda: ["face_gemini"]})  # machine-qa-mode-1202: this suite tests "machine decides" (a check may decide); "person approves" is in tests/test_machine_qa_mode_1202

    def tearDown(self):
        MR.TEST_HOOKS.clear()


class D1Gate(Base):
    def test_an_unproven_would_fail_passes_with_a_look_flag(self):
        self.on |= {MR.FACE_GEMINI_SWITCH}
        g = MR.gate([eyes(), chk("face_gemini", "fail", "fail", reason="not her face: at 2 s nose"), chk("flaws", would="pass")])
        self.assertEqual(g["route"], "pass")
        self.assertTrue(g["look"])
        self.assertIn("not her face", g["why"])

    def test_unsure_and_unread_never_block(self):
        for checks in ([eyes("unsure", "her face was not found")], [eyes(), chk("source", read=False)],
                       [eyes(), chk("flaws", would="unsure")]):
            g = MR.gate(checks)
            self.assertEqual(g["route"], "pass", checks)
            self.assertTrue(g["look"], checks)

    def test_all_pass_with_nothing_proven_passes_without_a_flag(self):
        g = MR.gate([eyes(), chk("source", would="pass"), chk("face_gemini", would="pass"), chk("flaws", would="pass")])
        self.assertEqual(g["route"], "pass")
        self.assertFalse(g["look"])

    def test_only_a_proven_switched_on_check_rejects(self):
        self.on.add(MR.FACE_GEMINI_SWITCH)
        self.proven.add("face_gemini")
        g = MR.gate([eyes(), chk("face_gemini", "fail", "fail", reason="not her face: at 2 s nose")])
        self.assertEqual(g["route"], "fail")
        self.assertIn("not her face", g["why"])
        self.on.discard(MR.FACE_GEMINI_SWITCH)    # proven but switched off: never rejects
        self.assertEqual(MR.gate([eyes(), chk("face_gemini", "pass", "fail", reason="x")])["route"], "pass")

    def test_the_unscored_fallback_model_and_the_local_eyes_never_reject(self):
        self.on.add(MR.SOURCE_SWITCH)
        self.proven |= {"source", "eyes"}
        c = chk("source", "fail", "fail", reason="lost from the source: the reveal")
        c["readings"]["model"] = "gemini-3.1-flash-lite"
        self.assertEqual(MR.gate([eyes(), c])["route"], "pass")
        self.assertEqual(MR.gate([eyes("fail", "not her face for 2 s"), chk("source", would="pass")])["route"], "pass")

    def test_no_elle_route_and_the_skip_switch_changes_nothing(self):
        cases = [[eyes()], [eyes("fail", "x")], [eyes("unsure", "y")], [eyes(), chk("flaws", read=False)]]
        for skip in (False, True):
            if skip:
                self.on.add(MR.SKIP_SWITCH)
            for c in cases:
                self.assertIn(MR.gate(c)["route"], ("pass", "fail"))
                self.assertEqual(MR.gate(c)["route"], "pass")


class Live(Base):
    def setUp(self):
        super().setUp()
        st = TMP / f"mr-{type(self).__name__}-{self._testMethodName}"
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
        self.people = {}
        self._pd = MR.person_decision
        MR.person_decision = lambda kind, i, f: self.people.get(i)

    def tearDown(self):
        super().tearDown()
        for x in self.p:
            x.stop()
        MR.person_decision = self._pd
        if self._rq is not None:
            sys.modules["review_queue"] = self._rq
        else:
            sys.modules.pop("review_queue", None)

    def rec(self, rv, route, verdict="pass", why="", routed=False, checks=None, look=None, rows=None):
        g = {"route": route, "why": why, "checks": rows or []} if route else None
        if g is not None and look is not None:
            g["look"] = look
        MR.record("reel", rv, f"/{rv}", {"verdict": verdict, "reasons": [why] if why else [], **({"gate": g} if g else {}),
                                         **({"checks": checks} if checks is not None else {})})
        if routed:
            with MR._locked() as d:
                d["verdicts"][MR._vk("reel", rv, f"/{rv}")]["routed"] = {"to": "remake", "ok": True}

    def person(self, rv, decision, by="Elle"):
        self.people[rv] = {"decision": decision, "by": by, "at": datetime.now(timezone.utc).isoformat(), "same_file": True}


class D2Posting(Live):
    def test_a_pass_posts_and_a_reject_never_does(self):
        self.on.add("reel")
        self.rec("P", "pass", "fail", "flaws: would fail", look=True)
        self.rec("E", "elle", "fail", "lost from the source")       # recorded today in shadow under the old route names
        self.rec("S", "skip")
        self.rec("F", "fail", "fail", "not her face", routed=True)
        for rv in ("P", "E", "S"):
            self.assertEqual((MR.machine_ok("reel", rv, f"/{rv}") or {}).get("by"), MR.BY, rv)
        self.assertIsNone(MR.machine_ok("reel", "F", "/F"))
        self.assertIsNone(MR.machine_ok("reel", "NONE", "/NONE"), "never posts unread")

    def test_a_verdict_from_before_the_gate_is_judged_by_its_stored_checks(self):
        self.on.add("reel")
        self.rec("OLD", None, "fail", "not her face for 2 s", checks=[eyes("fail", "not her face for 2 s")])
        self.assertEqual((MR.machine_ok("reel", "OLD", "/OLD") or {}).get("by"), MR.BY)
        self.rec("OLD2", None, "unsure", "x")                       # no checks stored: not judged by today's rules
        self.assertIsNone(MR.machine_ok("reel", "OLD2", "/OLD2"))

    def test_her_reject_or_fix_wins_over_a_pass(self):
        self.on.add("reel")
        for rv, dec in (("R", "rejected"), ("X", "fix")):
            self.rec(rv, "pass")
            self.person(rv, dec)
            self.assertIsNone(MR.machine_ok("reel", rv, f"/{rv}"), dec)
            self.assertIn("Elle", MR.held_reason("reel", rv, f"/{rv}"))

    def test_switch_off_clears_nothing(self):
        self.rec("P", "pass")
        self.assertIsNone(MR.machine_ok("reel", "P", "/P"))


class D3Remake(Live):
    def test_only_a_reject_goes_to_remake(self):
        self.on.add("reel")
        rt = MR.route("reel", {"id": "F", "ec_id": "EC", "file_ref": "/F"},
                      {"verdict": "fail", "reasons": ["x"], "gate": {"route": "fail", "why": "not her face: at 2 s"}})
        self.assertEqual(rt["to"], "remake")
        self.assertIn("not her face", self.sent[-1][1])
        for g in ({"route": "pass", "why": "flaws: would fail", "look": True}, {"route": "elle", "why": "x"}, None):
            self.assertIsNone(MR.route("reel", {"id": "N", "file_ref": "/N"},
                                       {"verdict": "fail", "reasons": ["x"], **({"gate": g} if g else {})}))
        self.assertEqual(len(self.sent), 1)

    def test_a_reject_judged_in_shadow_goes_to_remake_once_the_switch_is_on(self):
        self.rec("F", "fail", "fail", "not her face")               # judged while machine_qa was off: never routed
        items = [{"id": "F", "ec_id": "EC-F", "file_ref": "/F", "path": None, "model": "M1"}]
        with mock.patch.object(MR, "pending_reels", lambda now=None: items), \
                mock.patch.object(MR, "check_pause", lambda now=None: {}), \
                mock.patch.object(MR, "write_daily", lambda now=None: 0):
            MR.run(("reel",))
            self.assertEqual(self.sent, [], "switch off: nothing is routed")
            self.on.add("reel")
            MR.run(("reel",))
            MR.run(("reel",))
        self.assertEqual([s[0] for s in self.sent], ["F"], "routed once")
        self.assertEqual((MR.verdict("reel", "F", "/F").get("routed") or {}).get("to"), "remake")


class D4ElleList(Live):
    def build(self):
        ids = ("P", "L", "F", "NEW")
        return {"tabs": {"production": [{"rv_id": x, "output": f"/{x}", "review": {"state": "new"}} for x in ids]},
                "waiting": 4, "waiting_by_tab": {"production": 4}}

    def test_every_reel_stays_with_the_machines_verdict(self):
        self.on.add("reel")
        self.rec("P", "pass")
        self.rec("L", "pass", "fail", "flaws: would fail (glitch at 3 s)", look=True,
                 rows=[{"name": "eyes", "would": "pass", "switch": False, "proven": False, "why": ""},
                       {"name": "flaws", "would": "fail", "switch": False, "proven": False, "why": "glitch at 3 s"}])
        self.rec("F", "fail", "fail", "not her face", routed=True,
                 rows=[{"name": "face_gemini", "would": "fail", "switch": True, "proven": True, "why": "not her face: at 2 s nose"}])
        f = MR.review_filter(self.build())
        items = {i["rv_id"]: i for i in f["tabs"]["production"]}
        self.assertEqual(sorted(items), ["F", "L", "NEW", "P"], "nothing leaves her list")
        self.assertEqual(items["P"]["reviewer"]["mark"], "passed")
        self.assertFalse(items["P"]["reviewer"]["look"])
        self.assertEqual(items["L"]["reviewer"]["mark"], "passed")
        self.assertTrue(items["L"]["reviewer"]["look"])
        self.assertIn("glitch", items["L"]["reviewer"]["why"])
        self.assertEqual(items["F"]["reviewer"]["mark"], "rejected")
        self.assertIn("not her face", items["F"]["reviewer"]["why"])
        self.assertEqual(items["NEW"]["reviewer"]["mark"], "not read yet")
        self.assertIn("Glitches", items["L"]["reviewer"]["words"])
        self.assertIn("Her face", items["F"]["reviewer"]["words"])
        self.assertIn("Approve posts it anyway", items["F"]["reviewer"]["words"])
        self.assertEqual(f["waiting"], 1, "only the unread Reel waits")
        self.assertEqual(f["waiting_by_tab"]["production"], 1)

    def test_practice_keeps_the_counts(self):
        self.rec("P", "pass")
        f = MR.review_filter(self.build())
        self.assertEqual(f["waiting"], 4)
        self.assertEqual(len(f["tabs"]["production"]), 4)
        self.assertTrue(f["tabs"]["production"][0]["reviewer"]["practice"])


class D5Flips(Live):
    def test_approve_on_a_reject_is_a_false_alarm_and_a_flip(self):
        self.on.add("reel")
        self.rec("F", "fail", "fail", "not her face", routed=True)
        self.person("F", "approved")
        self.assertEqual(MR.feedback_scan(), 1)
        d = MR._load()
        self.assertEqual([x["id"] for x in d["false_alarms"]], ["F"])
        fl = d.get("flips") or []
        self.assertEqual([(x["id"], x["machine"], x["person"], x["by"]) for x in fl], [("F", "fail", "approved", "Elle")])

    def test_reject_on_a_pass_is_a_missed_fault_and_a_flip(self):
        self.on.add("reel")
        self.rec("P", "pass", "fail", "flaws: would fail", look=True)   # raw checks said fail; the machine passed it
        self.person("P", "rejected")
        MR.feedback_scan()
        d = MR._load()
        self.assertEqual([x["id"] for x in d["missed"]], ["P"])
        self.assertEqual([(x["id"], x["machine"], x["person"]) for x in d.get("flips") or []], [("P", "pass", "rejected")])
        MR.feedback_scan()
        self.assertEqual(len(MR._load().get("flips") or []), 1, "logged once")

    def test_agreeing_is_not_a_flip(self):
        self.rec("P", "pass")
        self.person("P", "approved")
        MR.feedback_scan()
        self.assertEqual(MR._load().get("flips") or [], [])


class D6Words(Live):
    def test_held_reason_and_outputs_never_say_with_elle(self):
        self.on.add("reel")
        self.rec("F", "fail", "fail", "not her face", routed=True)
        self.rec("L", "elle", "fail", "lost from the source")
        h = MR.held_reason("reel", "F", "/F")
        self.assertIn("rejected", h)
        self.assertIn("not her face", h)
        card = MR.outputs_card(media=lambda r: (None, None, []))
        marks = {i["id"]: i for i in card["items"]}
        self.assertEqual(marks["F"]["mark"], "rejected")
        self.assertEqual(marks["L"]["mark"], "passed")
        self.assertTrue(marks["L"].get("look"))
        self.assertNotIn("with Elle", json.dumps(card))

    def test_the_pause_counts_every_reel_the_machine_decided(self):
        cards = []
        MR.TEST_HOOKS["card"] = lambda **kw: cards.append(kw) or "card-1"
        self.on.add("reel")
        now = datetime.now(timezone.utc)
        for i in range(3):
            self.rec(f"P{i}", "pass")
        for i in range(2):
            self.rec(f"F{i}", "fail", "fail", "not her face", routed=True)
        cp = MR.check_pause(now)
        self.assertEqual((cp["reel"]["day_items"], cp["reel"]["day_bad"]), (5, 2))
        self.assertFalse(cp["reel"]["paused"])
        for i in range(2, 6):
            self.rec(f"F{i}", "fail", "fail", "not her face", routed=True)
        cp = MR.check_pause(now)
        self.assertTrue(cp["reel"]["paused"], cp["reel"])
        self.assertEqual(len(cards), 1)


class D7Feed(Live):
    def test_a_machine_send_back_stays_in_her_feed(self):
        import review_cache as RC
        def item(rv, state, by=None):
            return {"rv_id": rv, "ec_id": "EC-" + rv, "output": f"/{rv}", "tab": "production", "review": {"state": state, "by": by}}
        self.fake_rq.build = lambda: {"tabs": {"production": [
            item("P", "new"), item("F", "sent_back", MR.BY), item("D", "sent_back_dry", MR.BY), item("E", "sent_back", "Elle"),
            item("A", "approved", "Elle"), item("X", "rejected", "Vincent"), item("R", "redo_ready", MR.BY)]}, "reviewed": {}}
        feed = [i["rv_id"] for i in RC._reels("production")["items"]]
        self.assertEqual(feed, ["P", "F", "D", "R"])


if __name__ == "__main__":
    unittest.main()
