"""reel-flaws-1201: one Gemini read of a finished Reel (its source beside it) for glitches and a breaking background.

 Q1 the question: evidence (the second + what a viewer sees) before the verdict; per flaw none / minor / clear; "not this" examples
    (hands, shimmer, compression, garbled small text, camera moves, real-life movement)
 Q2 the one call: SOURCE then RENDER, both small with no sound, the schema, one model, Google only; a 402 is NoCredit, no fallback
 Q3 the evidence check: only a backed "clear" fails; "minor" never does; clear without a clear moment, a clear moment the source
    also has, or a verdict that contradicts its moments = "unsure"; a moment outside the Reel is dropped
 Q4 guards: one read per (Reel, source, question) kept; a failure waits an hour; 40 calls a day; never raises; a crash mid-call
    still counts; no source = no call
 Q5 in the Review: registered; switch off = recorded only (never decides); switch on = a clear flaw is a fail with the second;
    no answer never holds; other tests never reach Gemini
Every path is a temp folder; Gemini is a stub (Google's endpoint is replaced; a real call fails the test). No network.
Usage (repo root): .venv/bin/python -m unittest tests.test_reel_flaws_1201 -v"""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="reelflaws-test-"))
for d in (TMP / "rf", TMP / "mr", TMP / "route"):
    d.mkdir(parents=True, exist_ok=True)
os.environ.update({"REEL_FLAWS_STATE": str(TMP / "rf"), "MACHINE_REVIEW_STATE": str(TMP / "mr"),
                   "GEMINI_ROUTE_STATE_DIR": str(TMP / "route"), "GEMINI_FALLBACK_OFF": "1", "GEMINI_API_KEY": "test-key-not-real"})
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

from clients import gemini_route as GR  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError("a test tried to reach Google")


_SAVED = (GR.GOOGLE_POST, GR.OR_POST)
GR.GOOGLE_POST = _no_network
GR.OR_POST = _no_network
try:
    import reel_flaws as RF  # noqa: E402
except ImportError:
    RF = None
import face_gemini as FG  # noqa: E402
import machine_review as MR  # noqa: E402
import reel_compare as RC  # noqa: E402

if RF:
    RF.STATE, RF.STORE, RF.LOCKF = TMP / "rf", TMP / "rf" / "reel_flaws.json", TMP / "rf" / ".reel_flaws.lock"
_SAVED_SMALL, _SAVED_DUR = RC.SMALL_HOOK, FG.DURATION_HOOK
RC.SMALL_HOOK = lambda p: b"small:" + Path(p).read_bytes()


def tearDownModule():
    GR.GOOGLE_POST, GR.OR_POST = _SAVED
    RC.SMALL_HOOK, FG.DURATION_HOOK = _SAVED_SMALL, _SAVED_DUR


CLEAN = {"moments": [], "glitch": "none", "background": "none"}
HAND = {"moments": [{"second": 4.0, "flaw": "glitch", "what": "her fingers merge with the bag handle", "in_source": "no",
                     "level": "minor"}], "glitch": "minor", "background": "none"}
WALL = {"moments": [{"second": 9.5, "flaw": "background", "what": "the wall behind her slides to the left", "in_source": "no",
                     "level": "clear"}], "glitch": "none", "background": "clear"}
USAGE = {"promptTokenCount": 3000, "candidatesTokenCount": 300, "thoughtsTokenCount": 900}


def vid(name, data):
    p = TMP / name
    p.write_bytes(data)
    return str(p)


class Base(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(RF, "core/reel_flaws.py does not exist yet")
        for f in (TMP / "rf").glob("*"):
            f.unlink()
        RF.CALL_HOOK = None
        FG.DURATION_HOOK = lambda p: 12.0
        MR.TEST_HOOKS.clear()
        self.calls = []

    def tearDown(self):
        MR.TEST_HOOKS.clear()

    def hook(self, answer=CLEAN, usage=USAGE):
        def fn(parts, model):
            self.calls.append(parts)
            return json.dumps(answer), dict(usage)
        RF.CALL_HOOK = fn


class Q1Question(Base):
    def test_evidence_comes_before_the_verdicts(self):
        self.assertEqual(RF.SCHEMA["propertyOrdering"], ["moments", "glitch", "background"])
        item = RF.SCHEMA["properties"]["moments"]["items"]
        self.assertEqual(item["propertyOrdering"][:3], ["second", "flaw", "what"])
        self.assertEqual(RF.SCHEMA["properties"]["glitch"]["enum"], ["none", "minor", "clear"])
        self.assertEqual(RF.SCHEMA["properties"]["background"]["enum"], ["none", "minor", "clear"])
        self.assertIn("Write the evidence first", RF.ASK)

    def test_one_bar_and_the_not_this_examples(self):
        a = RF.ASK.lower()
        self.assertIn("a normal viewer notices it at normal speed", a)
        for words in ("hands or fingers", "shimmer", "compression", "logo", "the camera moves", "cars driving",
                      "mirror or reflection", "the source also"):
            self.assertIn(words, a, words)
        self.assertIn("never judge her face, hair, body or clothes", a)


class Q2TheCall(Base):
    def test_source_then_render_small_no_sound_google_only(self):
        sent = []

        def google(model, key, payload, timeout):
            sent.append((model, payload))
            return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(WALL)}]}}], "usageMetadata": USAGE}

        GR.GOOGLE_POST = google
        try:
            r = RF.read(vid("ren.mp4", b"RENDER"), vid("src.mp4", b"SOURCE"))
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(sent), 1)
        model, p = sent[0]
        self.assertEqual(model, RF.MODEL)
        cfg = p["generationConfig"]
        self.assertEqual(cfg["responseSchema"]["propertyOrdering"][0], "moments")
        parts = p["contents"][0]["parts"]
        vids = [base64.b64decode(x["inlineData"]["data"]) for x in parts if "inlineData" in x]
        self.assertEqual(vids, [b"small:SOURCE", b"small:RENDER"])
        texts = [x["text"] for x in parts if "text" in x]
        self.assertTrue(texts[1].startswith("SOURCE") and texts[2].startswith("RENDER"), texts)
        self.assertAlmostEqual(r["usd"], (3000 * 2 + 1200 * 12) / 1e6, places=6)
        self.assertEqual(r["would"], "fail")

    def test_402_is_no_credit_and_never_falls_back(self):
        GR.GOOGLE_POST = lambda *a: (402, {"error": {"code": 402, "message": "Your prepayment credits are depleted."}})
        try:
            with self.assertRaises(FG.NoCredit):
                RF.ask(b"r", b"s", 12.0)
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertFalse((TMP / "route" / "gemini_fallback_log.jsonl").exists())

    def test_too_big_a_video_is_never_sent(self):
        self.hook()
        with self.assertRaises(ValueError):
            RF.ask(b"x" * (RC.MAX_MB * 1024 * 1024 + 1), b"s", 12.0)
        self.assertEqual(self.calls, [])


class Q3Evidence(Base):
    def test_clean_and_minor_pass(self):
        self.assertEqual(RF.checked(CLEAN, 12.0)["would"], "pass")
        c = RF.checked(HAND, 12.0)
        self.assertEqual((c["glitch"], c["would"]), ("minor", "pass"))

    def test_a_backed_clear_fails(self):
        c = RF.checked(WALL, 12.0)
        self.assertEqual((c["background"], c["would"]), ("clear", "fail"))
        self.assertIn("at 9.5 s", RF.reason(c))

    def test_clear_without_a_clear_moment_is_unsure(self):
        c = RF.checked({"moments": [], "glitch": "clear", "background": "none"}, 12.0)
        self.assertEqual((c["glitch"], c["would"], c["said"]["glitch"]), ("unsure", "unsure", "clear"))
        c = RF.checked({**HAND, "glitch": "clear"}, 12.0)   # only a minor moment behind it
        self.assertEqual(c["would"], "unsure")

    def test_a_clear_moment_the_source_also_has_is_no_flaw(self):
        same = {"moments": [{**WALL["moments"][0], "in_source": "yes"}], "glitch": "none", "background": "clear"}
        self.assertEqual(RF.checked(same, 12.0)["would"], "unsure")
        planned = {"moments": [{**WALL["moments"][0], "in_source": "yes"}], "glitch": "none", "background": "none"}
        self.assertEqual(RF.checked(planned, 12.0)["would"], "pass")

    def test_a_verdict_that_contradicts_its_moments_is_unsure(self):
        c = RF.checked({**WALL, "background": "minor"}, 12.0)
        self.assertEqual((c["background"], c["would"]), ("unsure", "unsure"))

    def test_a_moment_outside_the_reel_is_dropped(self):
        late = {"moments": [{**WALL["moments"][0], "second": 30.0}], "glitch": "none", "background": "clear"}
        c = RF.checked(late, 12.0)
        self.assertEqual((c["dropped"], c["would"]), (1, "unsure"))
        self.assertEqual(RF.checked({**WALL, "moments": [{**WALL["moments"][0], "what": " "}]}, 12.0)["dropped"], 1)

    def test_an_answer_outside_the_lists_raises(self):
        with self.assertRaises(ValueError):
            RF.checked({"moments": [], "glitch": "big", "background": "none"}, 12.0)
        self.hook({"moments": [], "glitch": "yes", "background": "none"})
        with self.assertRaises(FG.BadAnswer) as cm:
            RF.ask(b"r", b"s", 12.0)
        self.assertGreater(cm.exception.usd, 0)


class Q4Guards(Base):
    def test_one_read_per_pair_kept(self):
        self.hook(WALL)
        r, s = vid("k.mp4", b"k"), vid("ks.mp4", b"ks")
        a, b = RF.read(r, s), RF.read(r, s)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(a, b)
        RF.read(r, vid("ks2.mp4", b"other source"))
        self.assertEqual(len(self.calls), 2, "another source file is another read")

    def test_a_failure_waits_an_hour(self):
        def boom(parts, model):
            self.calls.append(1)
            raise RuntimeError("Gemini 500: busy")
        RF.CALL_HOOK = boom
        r, s = vid("w.mp4", b"w"), vid("ws.mp4", b"ws")
        t = [1000.0]
        x = RF.read(r, s, clock=lambda: t[0])
        self.assertFalse(x["ok"])
        t[0] += 1800
        self.assertIn("waits an hour", RF.read(r, s, clock=lambda: t[0])["why"])
        self.assertEqual(len(self.calls), 1)
        self.hook(CLEAN)
        t[0] += 1801
        self.assertTrue(RF.read(r, s, clock=lambda: t[0])["ok"])

    def test_daily_cap(self):
        self.hook()
        s = vid("cs.mp4", b"cs")
        for i in range(RF.MAX_CALLS_DAY):
            self.assertTrue(RF.read(vid(f"c{i}.mp4", f"c{i}".encode()), s)["ok"])
        x = RF.read(vid("c_over.mp4", b"over"), s)
        self.assertFalse(x["ok"])
        self.assertIn("daily cap", x["why"])
        self.assertEqual(len(self.calls), RF.MAX_CALLS_DAY)

    def test_never_raises_and_no_source_is_no_call(self):
        self.hook()
        self.assertFalse(RF.read(str(TMP / "missing.mp4"), vid("s.mp4", b"s"))["ok"])
        x = RF.read(vid("ns.mp4", b"ns"), None)
        self.assertFalse(x["ok"])
        self.assertIn("no source clip", x["why"])
        self.assertEqual(self.calls, [])
        RC.SMALL_HOOK = lambda p: 1 / 0
        try:
            self.assertFalse(RF.read(vid("z.mp4", b"z"), vid("zs.mp4", b"zs"))["ok"])
        finally:
            RC.SMALL_HOOK = lambda p: b"small:" + Path(p).read_bytes()

    def test_a_crash_mid_call_still_counts_and_waits(self):
        r, s = vid("m.mp4", b"m"), vid("ms.mp4", b"ms")

        def crash(parts, model):
            d = json.loads(RF.STORE.read_text())
            self.assertEqual(sum(d["calls"].values()), 1, "counted before the call")
            raise KeyboardInterrupt
        RF.CALL_HOOK = crash
        with self.assertRaises(KeyboardInterrupt):
            RF.read(r, s)
        d = json.loads(RF.STORE.read_text())
        self.assertIn("process stopped", list(d["reads"].values())[0]["why"])


class Q5InTheReview(Base):
    def setUp(self):
        super().setUp()
        self.item = {"id": "EC-X-RV1", "ec_id": "EC-X", "file_ref": "/o", "path": vid("rv.mp4", b"rv"), "model": "M1"}

    def run_check(self, rec, on):
        MR.TEST_HOOKS.update({"flaws": lambda it: rec, "named": lambda n: on and n == MR.FLAWS_SWITCH})
        return MR.check_reel_flaws(self.item)

    def test_registered(self):
        self.assertEqual(MR.FLAWS_SWITCH, "machine_qa_flaws")
        self.assertIn(MR.check_reel_flaws, MR.CHECKS["reel"])

    def test_switch_off_records_only(self):
        rec = {"ok": True, **RF.checked(WALL, 12.0), "model": RF.MODEL, "usd": 0.02}
        o = self.run_check(rec, False)
        self.assertEqual((o["result"], o["reason"]), ("pass", ""))
        self.assertEqual(o["readings"]["would"], "fail")
        self.assertIs(o["readings"]["counted"], False)
        self.assertIn("wall", o["readings"]["why"])

    def test_switch_on_a_clear_flaw_fails_minor_and_no_answer_pass(self):
        rec = {"ok": True, **RF.checked(WALL, 12.0), "model": RF.MODEL, "usd": 0.02}
        o = self.run_check(rec, True)
        self.assertEqual(o["result"], "fail")
        self.assertIn("background breaks at 9.5 s", o["reason"])
        minor = {"ok": True, **RF.checked(HAND, 12.0)}
        self.assertEqual(self.run_check(minor, True)["result"], "pass")
        self.assertEqual(self.run_check({"ok": False, "why": "Gemini 402"}, True)["result"], "pass")

    def test_a_broken_read_never_breaks_the_review(self):
        MR.TEST_HOOKS.update({"flaws": lambda it: 1 / 0, "named": lambda n: True})
        o = MR.check_reel_flaws(self.item)
        self.assertEqual(o["result"], "pass")
        self.assertFalse(o["readings"]["read"])

    def test_other_tests_never_reach_gemini(self):
        self.hook(WALL)
        MR.TEST_HOOKS.update({"eyes": lambda p, m: {"band": "CLEAN", "reasons": [], "seconds": 1, "readings": {}},
                              "source": lambda it: None, "named": lambda n: True})
        (TMP / "mr" / "higgsfield_step.json").write_text(json.dumps({"records": {"a": {   # a source exists: only the guard stops it
            "ec_id": "EC-X", "created_at": "2026-12-01T10:00:00Z", "source": {"clip": vid("guard_src.mp4", b"gs")}}}}))
        try:
            with mock.patch.object(MR, "STATE", TMP / "mr"):
                v = MR.judge("reel", self.item)
        finally:
            (TMP / "mr" / "higgsfield_step.json").unlink()
        self.assertEqual(self.calls, [])
        fl = [c for c in v["checks"] if c["name"] == "flaws"][0]
        self.assertFalse(fl["readings"]["read"])

    def test_live_path_reads_the_cards_source_once(self):
        self.hook(WALL)
        src = vid("live_src.mp4", b"live source")
        (TMP / "mr" / "higgsfield_step.json").write_text(json.dumps({"records": {"a": {
            "ec_id": "EC-X", "created_at": "2026-12-01T10:00:00Z", "source": {"clip": src}}}}))
        try:
            with mock.patch.object(MR, "STATE", TMP / "mr"):
                o1 = MR.check_reel_flaws(self.item)
                o2 = MR.check_reel_flaws(self.item)
        finally:
            (TMP / "mr" / "higgsfield_step.json").unlink()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(o1["readings"]["would"], "fail")
        self.assertEqual(o2["readings"]["would"], "fail")
        vids = [base64.b64decode(x["inlineData"]["data"]) for x in self.calls[0] if "inlineData" in x]
        self.assertEqual(vids, [b"small:live source", b"small:rv"])

    def test_no_source_clip_is_no_read(self):
        self.hook(WALL)
        with mock.patch.object(MR, "STATE", TMP / "mr"):
            o = MR.check_reel_flaws(self.item)
        self.assertEqual(self.calls, [])
        self.assertFalse(o["readings"]["read"])
        self.assertIn("no source clip", o["readings"]["why"])


if __name__ == "__main__":
    unittest.main()
