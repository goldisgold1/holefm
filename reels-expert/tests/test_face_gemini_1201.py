"""face-gemini-1201 (Vincent Dec 1: the face and hair check runs on Gemini, not on local face models; the local matcher read the
"wrong woman" rejects CLOSER to her pictures than approved Reels).

 F1 the question: evidence before the verdict (schema order), "not this" examples, adult age bands only, no minor words
 F2 her locked pictures are read only through core/ref_lock's checks: a changed picture or another model's Reel = no read
 F3 her current hair comes from her look (the Reel's own hairstyle pick, else her render hair words), never the locked pictures
 F4 the one call: 2 locked pictures + the small no-sound Reel, the schema, Google only (fallback off), money errors typed
 F5 the evidence check: a "no" with no evidence, or a second outside the Reel, is stored as "unsure"
 F6 guards: one read per (Reel file, model) kept; a failure waits an hour; 40 calls a day; a call never raises
 F7 in the Review: switch off = recorded only, never decides, never holds; on = a clear "no" fails; unsure never holds
 F8 the scoring CLI: refuses without --real (prints the cost first, no call), stops cleanly on a 402, scores per field
Every path is a temp folder; Gemini is a stub (Google's endpoint is replaced; a real call would fail the test). No network.
Usage (repo root): .venv/bin/python -m unittest tests.test_face_gemini_1201 -v"""
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="facegemini-test-"))
LOCK = TMP / "refs"
SRC = TMP / "src"
for d in (LOCK, SRC, TMP / "mr", TMP / "fg", TMP / "models", TMP / "route"):
    d.mkdir(parents=True, exist_ok=True)
os.environ.update({
    "REF_LOCK_DIR": str(LOCK), "REF_LOCK_STATE": str(TMP / "ref_lock.json"),
    "MACHINE_REVIEW_STATE": str(TMP / "mr"), "FACE_GEMINI_STATE": str(TMP / "fg"), "FACE_GEMINI_SRC": str(SRC),
    "MODELS_STATE_DIR": str(TMP / "models"), "GEMINI_ROUTE_STATE_DIR": str(TMP / "route"), "GEMINI_FALLBACK_OFF": "1",
    "GEMINI_API_KEY": "test-key-not-real", "HF_STATE_DIR": str(SRC)})
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

(TMP / "models" / "models.json").write_text(json.dumps({"models": {
    "M1": {"name": "Her", "status": "live", "offer_source": "business_state"},
    "M2": {"name": "Other", "status": "draft", "offer_source": "own", "hair_words": "short black bob"}}}))
PICS = {"identity.jpg": b"identity stand-in " * 40, "face_close.jpg": b"face close stand-in " * 40}


def make_lock():
    files = []
    for n, b in PICS.items():
        (LOCK / n).write_bytes(b)
        files.append({"file": n, "sha256": hashlib.sha256(b).hexdigest()})
    (LOCK / "refs.json").write_text(json.dumps({"identity_version": "test", "files": files}))


make_lock()

from clients import gemini_route as GR  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError("a test tried to reach Google")


_SAVED = (GR.GOOGLE_POST, GR.OR_POST)
GR.GOOGLE_POST = _no_network
GR.OR_POST = _no_network
try:
    import face_gemini as FG  # noqa: E402
except ImportError:
    FG = None
import machine_review as MR  # noqa: E402
import models as MD  # noqa: E402
import reel_compare as RC  # noqa: E402
import ref_lock as RL  # noqa: E402

# pinned on the modules too, so the temp paths hold even when another test imported these first (env is read at import)
RL.LOCK_DIR, RL.MEMORY = LOCK, TMP / "ref_lock.json"
MD.STATE, MD.STORE, MD.LOCK = TMP / "models", TMP / "models" / "models.json", TMP / "models" / ".models.lock"
if FG:
    FG.STATE, FG.STORE, FG.LOCKF, FG.SRC = TMP / "fg", TMP / "fg" / "face_gemini.json", TMP / "fg" / ".face_gemini.lock", SRC
_SAVED_SMALL = RC.SMALL_HOOK
RC.SMALL_HOOK = lambda p: b"small:" + Path(p).read_bytes()


def tearDownModule():
    GR.GOOGLE_POST, GR.OR_POST = _SAVED
    RC.SMALL_HOOK = _SAVED_SMALL
WORDS = "long honey-brown hair with bangs"
ANSWER_NO = {"face_differences": [{"second": 2.5, "what": "nose wider and shorter than in the pictures"}], "same_woman": "no",
             "hair_what": "Reel: light brown, long. Current: long honey-brown with bangs.", "hair_matches": "yes"}
ANSWER_YES = {"face_differences": [], "same_woman": "yes", "hair_what": "Reel: light brown, long. Current: long honey-brown.",
              "hair_matches": "yes"}
USAGE = {"promptTokenCount": 4000, "candidatesTokenCount": 200, "thoughtsTokenCount": 800}


def reel(name="r.mp4", data=b"reel"):
    p = TMP / name
    p.write_bytes(data)
    return str(p)


class Base(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(FG, "core/face_gemini.py does not exist yet")
        make_lock()
        for f in (TMP / "fg").glob("*"):
            f.unlink()
        FG.CALL_HOOK = None
        FG.HAIR_WORDS = lambda model: WORDS
        FG.DURATION_HOOK = lambda p: 8.0
        self.calls = []

    def hook(self, answer=ANSWER_YES, usage=USAGE):
        def fn(parts, model):
            self.calls.append(parts)
            return json.dumps(answer), dict(usage)
        FG.CALL_HOOK = fn


class F1Question(Base):
    def test_evidence_comes_before_the_verdict(self):
        order = ["face_differences", "same_woman", "hair_what", "hair_matches"]
        self.assertEqual(FG.SCHEMA["propertyOrdering"], order)
        self.assertEqual(FG.SCHEMA["required"], order)
        self.assertEqual(FG.SCHEMA["properties"]["same_woman"]["enum"], ["yes", "no", "unsure"])
        self.assertEqual(FG.SCHEMA["properties"]["hair_matches"]["enum"], ["yes", "no", "unsure"])
        item = FG.SCHEMA["properties"]["face_differences"]["items"]
        self.assertEqual(item["propertyOrdering"], ["second", "what"])

    def test_not_this_examples_and_adult_bands_only(self):
        t = " ".join(FG.ASK.lower().split())   # the question is wrapped; compare words, not line breaks
        for w in ("clothes", "angle", "light", "makeup", "face shape", "eyes", "nose", "lips", "skin tone", "age band",
                  "early 20s", "never against the hair in the locked pictures", "reflection"):
            self.assertIn(w, t)
        for bad in ("under 18", "minor", "teen", "child", "underage", "young girl"):
            self.assertNotIn(bad, t)
        full = " ".join(FG.question({"words": WORDS, "picture": None, "source": "x"}).lower().split())
        self.assertIn(WORDS, full)
        self.assertNotIn("under 18", full)

    def test_clear_bars_no_anchor_only_her(self):
        t = " ".join(FG.ASK.lower().split())
        different = t.split("a different woman:")[1].split("if she turns")[0]
        for w in ("clearly a different face shape", "clearly different eyes", "clearly different nose", "clearly different lips",
                  "not a colour filter"):
            self.assertIn(w, different)
        self.assertIn("other people in the reel are not her", t)
        self.assertIn('"reel: <colour>, <length>. current: <colour>, <length>."', t)


class F2LockedPictures(Base):
    def test_read_through_the_lock(self):
        got, why = FG.locked_pictures("M1")
        self.assertEqual(why, "")
        self.assertEqual([b for _, b in got], [PICS["identity.jpg"], PICS["face_close.jpg"]])

    def test_changed_picture_is_never_read(self):
        (LOCK / "face_close.jpg").write_bytes(b"someone else")
        got, why = FG.locked_pictures("M1")
        self.assertEqual(got, [])
        self.assertIn("face_close.jpg", why)

    def test_other_model_has_no_locked_pictures_here(self):
        got, why = FG.locked_pictures("M2")
        self.assertEqual(got, [])
        self.assertIn("M2", why)
        self.assertEqual(FG.locked_pictures(None)[0], [])

    def test_never_writes_the_lock(self):
        before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in LOCK.iterdir()}
        self.hook()
        FG.read(reel(), "M1", ec_id="EC1")
        after = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in LOCK.iterdir()}
        self.assertEqual(before, after)


class F3CurrentHair(Base):
    def write_src(self, pick=True):
        pic = SRC / "LK-aaaaaaaa.jpg"
        pic.write_bytes(b"hairstyle picture")
        (SRC / "higgsfield_step.json").write_text(json.dumps({"records": {
            "j1": {"ec_id": "EC9", "created_at": "2026-12-01T01:00:00Z", "usr_audit": {"audit_id": "UFA-1"}}}}))
        (SRC / "usr_frame.json").write_text(json.dumps({"audits": {"UFA-1": {"audit": {"picks": ({"hair": "LK-aaaaaaaa"} if pick else {})}}}}))
        (SRC / "look_library.json").write_text(json.dumps({"entries": {"LK-aaaaaaaa": {
            "family": "hair", "status": "active", "tag": "Copper bob", "description": "copper bob, chin length",
            "image": {"path": str(pic)}}}}))
        return pic

    def test_no_pick_uses_her_render_hair_words(self):
        self.write_src(pick=False)
        h = FG.current_hair("M1", "EC9")
        self.assertEqual(h["words"], WORDS)
        self.assertIsNone(h["picture"])

    def test_the_reels_own_hairstyle_pick_wins(self):
        pic = self.write_src(pick=True)
        h = FG.current_hair("M1", "EC9")
        self.assertEqual(h["picture"], str(pic))
        self.assertIn("copper bob", h["words"])
        self.assertIn("LK-aaaaaaaa", h["source"])

    def test_never_the_locked_pictures(self):
        self.write_src(pick=False)
        h = FG.current_hair("M1", "EC9")
        self.assertFalse(str(h.get("picture") or "").startswith(str(LOCK)))
        FG.HAIR_WORDS = lambda model: (_ for _ in ()).throw(RuntimeError("not set up"))
        h = FG.current_hair("M2", "")
        self.assertEqual(h["words"], "")


class F4TheCall(Base):
    def test_payload_through_the_real_client_google_only(self):
        sent = []

        def google(model, key, payload, timeout):
            sent.append((model, payload))
            return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(ANSWER_NO)}]}}], "usageMetadata": USAGE}

        GR.GOOGLE_POST = google
        try:
            r = FG.read(reel("p.mp4", b"pvid"), "M1", ec_id="")
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertTrue(r["ok"], r)
        model, p = sent[0]
        self.assertEqual(model, FG.MODEL)
        cfg = p["generationConfig"]
        self.assertEqual(cfg["responseSchema"]["propertyOrdering"][0], "face_differences")
        self.assertEqual(cfg["responseMimeType"], "application/json")
        parts = p["contents"][0]["parts"]
        imgs = [x["inlineData"] for x in parts if "inlineData" in x and x["inlineData"]["mimeType"].startswith("image/")]
        vids = [x["inlineData"] for x in parts if "inlineData" in x and x["inlineData"]["mimeType"] == "video/mp4"]
        import base64
        self.assertEqual([base64.b64decode(i["data"]) for i in imgs], [PICS["identity.jpg"], PICS["face_close.jpg"]])
        self.assertEqual([base64.b64decode(v["data"]) for v in vids], [b"small:pvid"])
        self.assertIn(WORDS, parts[0]["text"])
        self.assertAlmostEqual(r["usd"], (4000 * 2 + 1000 * 12) / 1e6, places=6)

    def test_402_is_no_credit_and_never_falls_back(self):
        GR.GOOGLE_POST = lambda *a: (402, {"error": {"code": 402, "message": "Your prepayment credits are depleted."}})
        try:
            with self.assertRaises(FG.NoCredit):
                FG.ask(b"v", [("identity.jpg", b"a"), ("face_close.jpg", b"b")], {"words": WORDS, "picture": None}, 8.0)
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertFalse((TMP / "route" / "gemini_fallback_log.jsonl").exists())

    def test_too_big_a_video_is_never_sent(self):
        self.hook()
        with self.assertRaises(ValueError):
            FG.ask(b"x" * (RC.MAX_MB * 1024 * 1024 + 1), [("identity.jpg", b"a")], {"words": WORDS, "picture": None}, 8.0)
        self.assertEqual(self.calls, [])

    def test_a_blocked_answer_says_why_and_keeps_its_cost(self):
        GR.GOOGLE_POST = lambda *a: (200, {"candidates": [{"finishReason": "SAFETY"}], "usageMetadata": USAGE})
        try:
            r = FG.read(reel("blk.mp4", b"blk"), "M1")
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertFalse(r["ok"])
        self.assertIn("SAFETY", r["why"])
        self.assertGreater(r["usd"], 0)


class F5Evidence(Base):
    def test_no_without_evidence_is_unsure(self):
        c = FG.checked({**ANSWER_NO, "face_differences": []}, 8.0, True)
        self.assertEqual(c["same_woman"], "unsure")
        self.assertEqual(c["said"]["same_woman"], "no")

    def test_second_outside_the_reel_is_dropped(self):
        c = FG.checked({**ANSWER_NO, "face_differences": [{"second": 31, "what": "eyes"}]}, 8.0, True)
        self.assertEqual(c["face_differences"], [])
        self.assertEqual(c["same_woman"], "unsure")
        self.assertEqual(c["dropped"], 1)

    def test_a_backed_no_stays_no(self):
        c = FG.checked(ANSWER_NO, 8.0, True)
        self.assertEqual(c["same_woman"], "no")
        self.assertEqual(c["would"], "fail")

    def test_hair_no_without_words_or_without_her_hair_is_unsure(self):
        self.assertEqual(FG.checked({**ANSWER_YES, "hair_matches": "no", "hair_what": " "}, 8.0, True)["hair_matches"], "unsure")
        self.assertEqual(FG.checked({**ANSWER_YES, "hair_matches": "no"}, 8.0, False)["hair_matches"], "unsure")

    def test_a_bad_answer_raises(self):
        with self.assertRaises(ValueError):
            FG.checked({**ANSWER_YES, "same_woman": "maybe"}, 8.0, True)


class F6Guards(Base):
    def test_one_read_per_file_and_model_kept(self):
        self.hook(ANSWER_NO)
        p = reel("g.mp4", b"g")
        a, b = FG.read(p, "M1"), FG.read(p, "M1")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(a, b)
        self.assertEqual(a["same_woman"], "no")

    def test_a_failure_waits_an_hour(self):
        def boom(parts, model):
            self.calls.append(1)
            raise RuntimeError("Gemini 500: busy")
        FG.CALL_HOOK = boom
        p, t = reel("f.mp4", b"f"), [1_000_000.0]
        r1 = FG.read(p, "M1", clock=lambda: t[0])
        r2 = FG.read(p, "M1", clock=lambda: t[0] + 60)
        self.assertFalse(r1["ok"])
        self.assertFalse(r2["ok"])
        self.assertEqual(len(self.calls), 1)
        self.hook()
        r3 = FG.read(p, "M1", clock=lambda: t[0] + FG.RETRY_S + 1)
        self.assertTrue(r3["ok"])

    def test_daily_cap(self):
        self.hook()
        t = 2_000_000.0
        for i in range(FG.MAX_CALLS_DAY):
            FG.read(reel(f"c{i}.mp4", b"c%d" % i), "M1", clock=lambda: t)
        r = FG.read(reel("over.mp4", b"over"), "M1", clock=lambda: t)
        self.assertEqual(len(self.calls), FG.MAX_CALLS_DAY)
        self.assertFalse(r["ok"])
        self.assertIn("40", r["why"])

    def test_never_raises(self):
        FG.CALL_HOOK = lambda parts, model: (_ for _ in ()).throw(KeyError("x"))
        self.assertFalse(FG.read(reel("n.mp4", b"n"), "M1")["ok"])
        self.assertFalse(FG.read(str(TMP / "missing.mp4"), "M1")["ok"])
        self.hook()
        self.assertFalse(FG.read(reel("m2.mp4", b"m2"), "M2")["ok"])
        self.assertEqual(self.calls, [])

    def test_a_crash_mid_call_still_counts_and_waits(self):
        def crash(parts, model):
            self.calls.append(1)
            raise KeyboardInterrupt   # stands for the process being stopped mid-call
        FG.CALL_HOOK = crash
        p, t = reel("crash.mp4", b"crash"), 3_000_000.0
        with self.assertRaises(KeyboardInterrupt):
            FG.read(p, "M1", clock=lambda: t)
        self.hook()
        r = FG.read(p, "M1", clock=lambda: t + 60)
        self.assertFalse(r["ok"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(FG.load()["calls"][FG._now(lambda: t)[:10]], 1)

    def test_a_billed_bad_answer_keeps_its_cost(self):
        FG.CALL_HOOK = lambda parts, model: ("{not json", dict(USAGE))
        r = FG.read(reel("bad.mp4", b"bad"), "M1")
        self.assertFalse(r["ok"])
        self.assertGreater(r["usd"], 0)

    def test_402_recorded_and_waits(self):
        FG.CALL_HOOK = lambda parts, model: (_ for _ in ()).throw(FG.NoCredit("Gemini 402: Your prepayment credits are depleted"))
        r = FG.read(reel("cr.mp4", b"cr"), "M1")
        self.assertFalse(r["ok"])
        self.assertIn("402", r["why"])


class F7InTheReview(Base):
    item = {"id": "EC1-RV1", "ec_id": "EC1", "model": "M1"}

    def setUp(self):
        super().setUp()
        self.item = {**self.item, "path": reel("rv.mp4", b"rv")}
        MR.TEST_HOOKS.clear()

    def tearDown(self):
        MR.TEST_HOOKS.clear()

    def run_check(self, read, on):
        MR.TEST_HOOKS.update({"face_gemini": lambda it: read, "named": lambda n: on and n == MR.FACE_GEMINI_SWITCH})
        return MR.check_reel_face_gemini(self.item)

    def test_registered(self):
        self.assertEqual(MR.FACE_GEMINI_SWITCH, "machine_qa_face_gemini")
        self.assertIn(MR.check_reel_face_gemini, MR.CHECKS["reel"])

    def test_switch_off_records_only(self):
        rec = {"ok": True, **FG.checked(ANSWER_NO, 8.0, True), "model": FG.MODEL, "usd": 0.02, "hair": {"source": "s"}}
        o = self.run_check(rec, False)
        self.assertEqual(o["result"], "pass")
        self.assertEqual(o["reason"], "")
        self.assertEqual(o["readings"]["would"], "fail")
        self.assertIs(o["readings"]["counted"], False)
        self.assertIn("nose wider", o["readings"]["why"])

    def test_switch_on_a_clear_no_fails_unsure_never_holds(self):
        rec = {"ok": True, **FG.checked(ANSWER_NO, 8.0, True), "model": FG.MODEL, "usd": 0.02, "hair": {"source": "s"}}
        o = self.run_check(rec, True)
        self.assertEqual(o["result"], "fail")
        self.assertIn("not her face", o["reason"])
        uns = {"ok": True, **FG.checked({**ANSWER_NO, "same_woman": "unsure", "face_differences": []}, 8.0, True), "hair": {}}
        self.assertEqual(self.run_check(uns, True)["result"], "pass")
        self.assertEqual(self.run_check({"ok": False, "why": "Gemini 402"}, True)["result"], "pass")

    def test_the_verdict_with_eyes_pass_and_face_no_switch_off(self):
        rec = {"ok": True, **FG.checked(ANSWER_NO, 8.0, True), "model": FG.MODEL, "usd": 0.02, "hair": {"source": "s"}}
        MR.TEST_HOOKS.update({"eyes": lambda p, m: {"band": "CLEAN", "reasons": [], "seconds": 1, "readings": {}},
                              "source": lambda it: None, "face_gemini": lambda it: rec, "named": lambda n: False})
        v = MR.judge("reel", self.item)
        self.assertEqual(v["verdict"], "pass")
        fg = [c for c in v["checks"] if c["name"] == "face_gemini"][0]
        self.assertEqual(fg["readings"]["would"], "fail")

    def test_a_broken_read_never_breaks_the_review(self):
        MR.TEST_HOOKS.update({"face_gemini": lambda it: 1 / 0, "named": lambda n: True})
        o = MR.check_reel_face_gemini(self.item)
        self.assertEqual(o["result"], "pass")
        self.assertFalse(o["readings"]["read"])

    def test_other_tests_never_reach_gemini(self):
        self.hook()
        MR.TEST_HOOKS.update({"eyes": lambda p, m: {"band": "CLEAN", "reasons": [], "seconds": 1, "readings": {}},
                              "named": lambda n: True})
        v = MR.judge("reel", self.item)
        self.assertEqual(self.calls, [])
        fg = [c for c in v["checks"] if c["name"] == "face_gemini"][0]
        self.assertFalse(fg["readings"]["read"])

    def test_live_path_reads_once(self):
        self.hook(ANSWER_NO)
        MR.TEST_HOOKS.clear()
        named = MR._named_on
        MR._named_on = lambda n: False
        try:
            o1 = MR.check_reel_face_gemini(self.item)
            o2 = MR.check_reel_face_gemini(self.item)
        finally:
            MR._named_on = named
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(o1["result"], "pass")
        self.assertEqual(o1["readings"]["would"], "fail")
        self.assertEqual(o2["readings"], o1["readings"])


class F8Scoring(Base):
    def make_key(self):
        files = {n: reel(n + ".mp4", n.encode()) for n in ("a1", "a2", "f1", "f2", "h1", "o1", "n1")}
        log = TMP / "review_log.jsonl"
        rows = [
            {"person": "Elle", "action": "approve", "rv_id": "EC-DRAFT-AAAAAAAAA1-RV1", "output": files["a1"], "reasons": None},
            {"person": "Vincent", "action": "approve", "rv_id": "EC-DRAFT-AAAAAAAAA2-RV1", "output": files["a2"]},
            {"person": "Elle", "action": "reject", "rv_id": "EC-DRAFT-885239A023-RV1", "output": files["f1"], "reasons": ["face"],
             "reason_labels": ["Wrong woman or face"]},
            {"person": "Elle", "action": "reject", "rv_id": "EC-DRAFT-77CAE53443-RV1", "output": files["f2"], "reasons": [],
             "note": "mặt kh giống scarlett"},
            {"person": "Elle", "action": "reject", "rv_id": "EC-DRAFT-11B336F5CD-RV1", "output": files["h1"], "reasons": [],
             "note": "cái gương phản chiếu đằng sau tóc nó màu đen"},
            {"person": "Elle", "action": "reject", "rv_id": "EC-DRAFT-6291F0536A-RV1", "output": files["o1"], "reasons": ["other"]},
            {"person": "Elle", "action": "reject", "rv_id": "C2-PROD-20261027-EC19-RV1", "output": files["n1"], "reasons": ["first_frame"]},
            {"person": "system", "action": "redo_landed", "rv_id": "EC-DRAFT-BBBBBBBBB1-RV1", "output": files["a1"]},
            {"person": "Elle", "action": "reject", "rv_id": "RV1", "output": files["o1"], "reasons": ["other"]},
        ]
        log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        eyes = TMP / "shadow_eyes.json"
        eyes.write_text(json.dumps([{"rv": "RV1", "person": "rejected"}, {"rv": "EC-DRAFT-885239A023-RV1", "person": "rejected"}]))
        return FG.answer_key(log_path=log, eyes_path=eyes, verdicts={})

    def test_repair_reels_count_too(self):
        log = TMP / "review_log_repair.jsonl"
        log.write_text(json.dumps({"person": "Vincent", "action": "remake_approve", "rv_id": "C1-REPAIR-20261108-EC03-RV2",
                                   "output": reel("rp.mp4", b"rp")}) + "\n", encoding="utf-8")
        rows, skipped = FG.answer_key(log_path=log, eyes_path=TMP / "none.json", verdicts={})
        self.assertEqual([r["rv"] for r in rows], ["C1-REPAIR-20261108-EC03-RV2"], skipped)

    def test_note_rules_are_narrow_and_the_reels_own_model_is_used(self):
        log = TMP / "review_log_notes.jsonl"
        rows = [("EC-DRAFT-CCCCCCCCC1-RV1", "doesn't look like the source at all"),
                ("EC-DRAFT-CCCCCCCCC2-RV1", "hair ok, body wrong"),
                ("EC-DRAFT-CCCCCCCCC3-RV1", "her face don’t look like her"),
                ("EC-DRAFT-CCCCCCCCC4-RV1", "the girl doesnt look like Her"),
                ("EC-DRAFT-CCCCCCCCC5-RV1", "")]
        log.write_text("\n".join(json.dumps({"person": "Elle", "action": "reject", "rv_id": rv, "note": n, "reasons": ["other"],
                                             "output": reel(rv + ".mp4", rv.encode())}, ensure_ascii=False) for rv, n in rows) + "\n",
                       encoding="utf-8")
        (SRC / "higgsfield_step.json").write_text(json.dumps({"records": {
            "j5": {"ec_id": "EC-DRAFT-CCCCCCCCC5", "model_id": "M2", "created_at": "2026-12-01T01:00:00Z"}}}))
        got, _ = FG.answer_key(log_path=log, eyes_path=TMP / "none.json", verdicts={})
        g = {r["rv"]: r for r in got}
        self.assertEqual(g["EC-DRAFT-CCCCCCCCC1-RV1"]["group"], "other reject")
        self.assertIsNone(g["EC-DRAFT-CCCCCCCCC2-RV1"]["truth"]["hair"])
        self.assertEqual(g["EC-DRAFT-CCCCCCCCC3-RV1"]["truth"]["same_woman"], "no")
        self.assertEqual(g["EC-DRAFT-CCCCCCCCC4-RV1"]["truth"]["same_woman"], "no")
        self.assertEqual(g["EC-DRAFT-CCCCCCCCC5-RV1"]["model"], "M2")
        self.assertEqual(g["EC-DRAFT-CCCCCCCCC1-RV1"]["model"], "M1")

    def test_limit_zero_means_no_reel(self):
        key = self.make_key()
        out = io.StringIO()
        with redirect_stdout(out):
            FG.score(real=False, limit=0, out=TMP / "score0.json", key=key)
        self.assertIn("0 calls", out.getvalue().splitlines()[0])

    def test_billed_bad_answers_count_in_the_cost(self):
        key = self.make_key()
        FG.CALL_HOOK = lambda parts, model: ("{not json", dict(USAGE))
        out = io.StringIO()
        with redirect_stdout(out):
            code = FG.score(real=True, runs=2, out=TMP / "score_bad.json", key=key)
        self.assertEqual(code, 4)
        self.assertIn("$0.060 for 3 billed answers", out.getvalue())

    def test_answer_key_rules(self):
        rows, skipped = self.make_key()
        g = {r["rv"]: r for r in rows}
        self.assertEqual(g["EC-DRAFT-885239A023-RV1"]["truth"]["same_woman"], "no")
        self.assertEqual(g["EC-DRAFT-77CAE53443-RV1"]["truth"]["same_woman"], "no")
        self.assertEqual(g["EC-DRAFT-11B336F5CD-RV1"]["truth"]["hair"], "no")
        self.assertEqual(g["EC-DRAFT-AAAAAAAAA1-RV1"]["truth"], {"same_woman": "yes", "hair": "yes"})
        self.assertEqual(g["C2-PROD-20261027-EC19-RV1"]["group"], "first frame (neutral face)")
        self.assertIsNone(g["C2-PROD-20261027-EC19-RV1"]["truth"]["same_woman"])
        self.assertIsNone(g["EC-DRAFT-6291F0536A-RV1"]["truth"]["same_woman"])
        self.assertNotIn("EC-DRAFT-BBBBBBBBB1-RV1", g)
        self.assertNotIn("RV1", g)
        self.assertTrue(any("RV1" in s for s in skipped))

    def test_refuses_without_real_and_prints_the_cost_first(self):
        key = self.make_key()
        self.hook()
        out = io.StringIO()
        with redirect_stdout(out):
            code = FG.score(real=False, runs=2, out=TMP / "score.json", key=key)
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])
        text = out.getvalue()
        self.assertIn("$", text.splitlines()[0] + text.splitlines()[1])
        self.assertIn("--real", text)
        self.assertIn("fallback off", text.splitlines()[0])
        self.assertFalse((TMP / "score.json").exists())

    def test_stops_cleanly_on_a_402(self):
        key = self.make_key()
        n = []

        def google(model, k, payload, timeout):
            n.append(1)
            return 402, {"error": {"code": 402, "message": "Your prepayment credits are depleted."}}

        GR.GOOGLE_POST = google
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = FG.score(real=True, runs=2, out=TMP / "score402.json", key=key)
        finally:
            GR.GOOGLE_POST = _no_network
        self.assertEqual(code, 3)
        self.assertEqual(len(n), 1)
        self.assertIn("402", out.getvalue())
        self.assertTrue((TMP / "score402.json").exists())
        self.assertFalse((TMP / "route" / "gemini_fallback_log.jsonl").exists())

    def test_scores_per_field_with_counts_repeatability_and_cost(self):
        key = self.make_key()
        answers = {b"small:f1": ANSWER_NO, b"small:f2": ANSWER_YES, b"small:a1": ANSWER_YES, b"small:a2": ANSWER_YES,
                   b"small:h1": {**ANSWER_YES, "hair_matches": "no", "hair_what": "mirror: black hair"},
                   b"small:o1": ANSWER_YES, b"small:n1": ANSWER_YES}
        flip = {"n": 0}

        def fn(parts, model):
            import base64
            vid = base64.b64decode([p for p in parts if "inlineData" in p][-1]["inlineData"]["data"])
            self.calls.append(vid)
            a = answers[vid]
            if vid == b"small:a2":
                flip["n"] += 1
                a = ANSWER_YES if flip["n"] == 1 else {**ANSWER_NO}
            return json.dumps(a), dict(USAGE)

        FG.CALL_HOOK = fn
        out = io.StringIO()
        with redirect_stdout(out):
            code = FG.score(real=True, runs=2, out=TMP / "score_ok.json", key=key)
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertEqual(len(self.calls), 14)
        self.assertIn("face rejects said no: 1 of 2", text)
        self.assertIn("hair rejects said no: 1 of 1", text)
        self.assertIn("same_woman: 1 of 7 Reels differ", text)
        self.assertIn("cost $", text)
        self.calls = []
        self.hook()
        with redirect_stdout(io.StringIO()):
            FG.score(real=True, runs=2, out=TMP / "score_ok.json", key=key)
        self.assertEqual(self.calls, [], "finished Reels are not paid for twice")


if __name__ == "__main__":
    unittest.main()
