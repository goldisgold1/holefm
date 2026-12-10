"""launch1202 / review: the reviewer's launch-path items (PC Claude helper, Dec 1 2026 CET).

 R1 C-RV01   every unposted Reel is read (not only the last 3 days), newest first
 R2 key      a note asking for the source's AUDIO is "Audio wrong", not "Source not followed"; real source notes still tag
 R3 key      earlier decided files of a Reel are key rows of their own; a file decided both ways is "conflict"; a drop not
             about the video stays out
 R4 C-RV05   each source compare call carries its price (Pro, Flash-Lite at 1/8, the bill's own figure, billed failures)
 R5 A04      her words pass when they come from the source; the Reel is read twice and the median decides
 R6 A03      a remake goes ahead by itself inside the caps; a person's Approve / Reject stops it; the machine's send-back is an OK
 R7 C-RV03   letters the reader sees in her face are not "words on her face"; real captions over her face still hold
 R8 C-RV02   the body / hair-length read is silent (never a reject, never "worth a look"); one call serves both scored checks
Every path is a temp folder; Gemini, speech and the Review queue are hooks or stubs. No network, no paid call, no live state.
Usage (repo root): .venv/bin/python -m unittest tests.test_review_launch_1202 -v"""
import hashlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="launch1202-review-"))
for d in ("mr", "rc", "pt", "bc", "fg", "src", "route", "files", "ro"):
    (TMP / d).mkdir(parents=True, exist_ok=True)
os.environ.update({"MACHINE_REVIEW_STATE": str(TMP / "mr"), "REVIEWER_SCORE_FILE": str(TMP / "never-live.json"),
                   "GEMINI_ROUTE_STATE_DIR": str(TMP / "route"), "GEMINI_FALLBACK_OFF": "1", "GEMINI_API_KEY": "test-key-not-real",
                   "RC_STATE_DIR": str(TMP / "rc"), "PT_STATE_DIR": str(TMP / "pt"), "PT_MANIFEST": str(TMP / "manifest.json"),
                   "PT_ASR_LOCK": str(TMP / "no-such-dir" / "asr.lock"), "BODY_CHECK_STATE": str(TMP / "bc"),
                   "FACE_GEMINI_STATE": str(TMP / "fg"), "FACE_GEMINI_SRC": str(TMP / "src")})
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from clients import gemini_route as GR  # noqa: E402

_SAVED = (GR.GOOGLE_POST, GR.OR_POST)


def _no_network(*a, **k):
    raise AssertionError("a test tried to reach Google")


GR.GOOGLE_POST = GR.OR_POST = _no_network
import machine_review as MR  # noqa: E402
import face_gemini as FG  # noqa: E402
import reel_compare as RC  # noqa: E402
import reviewer_score as RS  # noqa: E402
import prepub_transcript as PT  # noqa: E402
import prepost_shape as PS  # noqa: E402
import remake_ok as RO  # noqa: E402
try:
    import body_check as BC  # noqa: E402
except ImportError:
    BC = None


def tearDownModule():
    GR.GOOGLE_POST, GR.OR_POST = _SAVED


def _file(name: str, data: bytes = b"video") -> str:
    p = TMP / "files" / name
    p.write_bytes(data)
    return str(p)


# ------------------------------------------------------------------------------------------------ R1
class R1ReadAll(unittest.TestCase):
    def test_old_unposted_reels_are_read_newest_first(self):
        now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        cards = [{"id": "EC-OLD", "workspace": {}, "variants": [{"id": "EC-OLD-RV1", "output": "/o/old.mp4",
                                                                 "completed_at": iso(now - timedelta(days=12))}]},
                 {"id": "EC-NEW", "workspace": {}, "variants": [{"id": "EC-NEW-RV1", "output": "/o/new.mp4",
                                                                 "completed_at": iso(now - timedelta(days=1))}]},
                 {"id": "EC-POST", "workspace": {}, "variants": [{"id": "EC-POST-RV1", "output": "/o/p.mp4", "published_url": "x",
                                                                  "completed_at": iso(now - timedelta(days=20))}]}]
        rw = types.SimpleNamespace(_read=lambda: {"cards": cards})
        rq = types.SimpleNamespace(_local=lambda o: None)
        with mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq}), mock.patch.object(MR, "_model_of", lambda p: "M1"):
            got = [i["id"] for i in MR.pending_reels(now)]
        self.assertEqual(got, ["EC-NEW-RV1", "EC-OLD-RV1"], "a 12-day-old unposted Reel is read too, after the new one")


# ------------------------------------------------------------------------------------------------ R2
class R2Derive(unittest.TestCase):
    def test_source_audio_note_is_an_audio_note(self):
        note = ("use the source video audio not the regenerate audio ? keep the video but just use ffmpeg to put in the "
                "orignal video audio")
        self.assertEqual(MR.derive_tags("reel", note, []), ["Audio wrong"])

    def test_real_source_notes_still_tag(self):
        self.assertEqual(MR.derive_tags("reel", "seems like u dont even include the video in the source recreation", []),
                         ["Source not followed"])
        t = MR.derive_tags("reel", "scarlett đang bị nói chuyện một mình, video gốc là có thằng kia nói chuyện với nó", [])
        self.assertIn("Source not followed", t)
        self.assertIn("Second person missing", t)
        self.assertIn("Source not followed", MR.derive_tags("reel", "this is not the source video at all", []))


# ------------------------------------------------------------------------------------------------ R3
class R3Key(unittest.TestCase):
    def setUp(self):
        self.f = {k: _file(f"{k}.mp4", k.encode()) for k in ("f1", "f2", "f3", "f4", "f5", "f6")}
        rows = [
            {"rv_id": "C2-PROD-20261027-EC32-RV1", "action": "sendback", "person": "Vincent", "output": self.f["f1"],
             "at": "2026-11-07T15:51:12Z", "note": "Umm you didnt replace the girl into the reels?"},
            {"rv_id": "C2-PROD-20261027-EC32-RV1", "action": "sendback", "person": "Elle", "output": self.f["f2"],
             "at": "2026-11-10T16:35:25Z", "note": "cái tường bị di chuyển", "reasons": ["background"]},
            {"rv_id": "C2-PROD-20261027-EC13-RV1", "action": "approve", "person": "Vincent", "output": self.f["f3"],
             "at": "2026-11-07T13:01:11Z"},
            {"rv_id": "C2-PROD-20261027-EC13-RV1", "action": "reject", "person": "Elle", "output": self.f["f4"],
             "at": "2026-11-13T09:39:55Z", "note": "scarlett đang bị nói chuyện một mình, video gốc là có thằng kia"},
            {"rv_id": "C2-PROD-20261027-EC13-RV1", "action": "remake_reject", "person": "Elle", "output": None,
             "at": "2026-11-13T09:59:02Z", "note": "2 người"},
            {"rv_id": "C2-PROD-20261027-EC11-RV1", "action": "sendback", "person": "Vincent", "output": self.f["f5"],
             "at": "2026-11-07T15:52:46Z", "note": "u need to include the video as the referneces"},
            {"rv_id": "C2-PROD-20261027-EC11-RV1", "action": "remake_publish", "person": "Elle", "output": self.f["f5"],
             "at": "2026-11-10T16:25:12Z"},
            {"rv_id": "EC-DRAFT-0358B3F1CB-RV1", "action": "approve", "person": "Elle", "output": self.f["f6"], "at": "2026-11-13T00:00:00Z"},
            {"rv_id": "EC-DRAFT-0358B3F1CB-RV1", "action": "reject", "person": "Vincent", "output": self.f["f6"], "at": "2026-11-25T03:01:44Z",
             "note": "Old Oct 21 Reel made without the source video; its test is over. Vincent Nov 25: drop it, no remake."},
            {"rv_id": "RV1", "action": "reject", "person": "Elle", "output": self.f["f6"], "at": "2026-11-28T00:00:00Z", "note": "nhìn fake"},
        ]
        self.log = TMP / "review_log_r3.jsonl"
        self.log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        p = mock.patch.object(MR, "_only_model", lambda: "M1")
        p.start()
        self.addCleanup(p.stop)

    def key(self):
        rows, skipped = RS.answer_key(log_path=self.log, eyes_path=TMP / "no-eyes.json")
        return {r["rv"]: r for r in rows}, rows, skipped

    def hid(self, rv, f):
        return f"{rv}@{hashlib.sha1(self.f[f].encode()).hexdigest()[:8]}"

    def test_earlier_file_is_its_own_row_with_its_own_reason(self):
        g, _, _ = self.key()
        last = g["C2-PROD-20261027-EC32-RV1"]
        self.assertEqual((last["label"], last["path"]), ("reject", self.f["f2"]))
        self.assertIn("Background moves", last["tags"])
        old = g[self.hid("C2-PROD-20261027-EC32-RV1", "f1")]
        self.assertEqual((old["label"], old["path"], old["ec_id"]), ("reject", self.f["f1"], "C2-PROD-20261027-EC32"))
        self.assertIn("Source not followed", old["tags"])
        self.assertTrue(old.get("earlier_file"))

    def test_a_reject_behind_a_later_answer_with_no_file_is_kept(self):
        g, _, skipped = self.key()
        rej = g[self.hid("C2-PROD-20261027-EC13-RV1", "f4")]
        self.assertEqual(rej["label"], "reject")
        self.assertIn("Second person missing", rej["tags"])
        self.assertEqual(g[self.hid("C2-PROD-20261027-EC13-RV1", "f3")]["label"], "approved")

    def test_a_file_decided_both_ways_has_no_side(self):
        g, rows, _ = self.key()
        self.assertEqual(g["C2-PROD-20261027-EC11-RV1"]["label"], "conflict")
        self.assertEqual(g["EC-DRAFT-0358B3F1CB-RV1"]["label"], "not about the video", "a drop not about the video takes no side")
        self.assertFalse(any(r["rv"].startswith("RV1") for r in rows), "generic ids stay out")
        kc = RS.key_counts(rows)
        self.assertEqual(kc["conflict"], 1)
        self.assertEqual(kc["own"]["source"], 2, "EC32's first file + EC13's rejected file")
        self.assertNotIn("C2-PROD-20261027-EC11-RV1", [r["rv"] for r in RS.sample_rows(rows, ["source"], 10)])


# ------------------------------------------------------------------------------------------------ R4
class R4Price(unittest.TestCase):
    ANSWER = json.dumps({"depends_on": [], "verdict": "kept", "worst": ""})
    USAGE = {"promptTokenCount": 10000, "candidatesTokenCount": 1000}

    def setUp(self):
        self.src, self.ren = _file("s.mp4", b"s"), _file(f"r-{self._testMethodName}.mp4", self._testMethodName.encode())
        RC.SMALL_HOOK = lambda p: b"x"
        self.addCleanup(setattr, RC, "SMALL_HOOK", None)
        self.addCleanup(setattr, RC, "CALL_HOOK", None)

    def test_pro_answer_has_its_price(self):
        RC.CALL_HOOK = lambda t, s, r, m: (self.ANSWER, self.USAGE)
        rec = RC.compare(self.src, self.ren)
        self.assertAlmostEqual(rec["usd"], (10000 * 2 + 1000 * 12) / 1e6, places=6)

    def test_fallback_is_priced_at_its_own_rate_and_a_billed_failure_counts(self):
        def call(t, s, r, m):
            if m == RC.MODEL:
                return "not json", self.USAGE   # answered, billed, unusable
            return self.ANSWER, self.USAGE
        RC.CALL_HOOK = call
        rec = RC.compare(self.src, self.ren)
        self.assertEqual(rec["model"], RC.FALLBACK_MODEL)
        self.assertAlmostEqual(rec["usd"], 0.032 * 0.125, places=6)
        self.assertAlmostEqual(rec["usd_failed_before"], 0.032, places=6)

    def test_the_bills_own_figure_wins(self):
        RC.CALL_HOOK = lambda t, s, r, m: (self.ANSWER, {"costUsd": 0.0123})
        self.assertEqual(RC.compare(self.src, self.ren)["usd"], 0.0123)


# ------------------------------------------------------------------------------------------------ R5
SRC20 = " ".join(f"w{i}" for i in range(20))


class R5Words(unittest.TestCase):
    def test_a_reel_that_keeps_part_of_the_source_passes(self):
        r = PT.compare(SRC20, " ".join(f"w{i}" for i in range(10)))
        self.assertLess(r["similarity"], PT.MATCH_MIN)
        self.assertEqual((r["verdict"], r["from_source"]), ("match", 1.0))

    def test_invented_lines_still_drift(self):
        r = PT.compare(SRC20, " ".join(f"w{i}" for i in range(10)) + " " + " ".join(f"x{i}" for i in range(10)))
        self.assertEqual(r["verdict"], "drift")

    def test_two_reads_the_median_decides(self):
        good, bad = " ".join(f"w{i}" for i in range(10)), " ".join(f"w{i}" for i in range(5)) + " a b c d e"
        j = PT.judge(SRC20, [good, bad])
        self.assertEqual((j["verdict"], len(j["reads"]), j["rule"]), ("drift", 2, PT.RULE))
        self.assertEqual(PT.judge(SRC20, [good, good])["verdict"], "match")

    def test_check_one_reads_the_reel_twice(self):
        src, rv = _file("src.mp4", b"src"), _file("rv.mp4", b"rv")
        Path(os.environ["PT_MANIFEST"]).write_text(json.dumps({"items": {"ig:abc": {"path": src}}}))
        seen = []
        PT.TRANSCRIBE_HOOK = lambda p: seen.append(Path(p).name) or (SRC20 if Path(p).name == "src.mp4" else "w0 w1 w2 w3 w4 w5")
        self.addCleanup(setattr, PT, "TRANSCRIBE_HOOK", None)
        rp = types.SimpleNamespace(_local_file=lambda o: (Path(rv), False))
        with mock.patch.dict(sys.modules, {"reel_post": rp}), mock.patch.object(PT, "MANIFEST", Path(os.environ["PT_MANIFEST"])):
            r = PT.check_one({"ec_id": "EC-1", "output": "/o/rv.mp4", "source_id": "ig:abc"}, {"sources": {}})
        self.assertEqual(seen.count("rv.mp4"), 2, seen)
        self.assertEqual(seen.count("src.mp4"), 1, seen)
        self.assertEqual((r["verdict"], len(r["reads"])), ("match", 2))


# ------------------------------------------------------------------------------------------------ R6
class R6Remake(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp(dir=TMP / "ro"))
        for k, v in (("STATE", d), ("STORE", d / "remake_ok.json"), ("LOCKF", d / ".remake_ok.lock"), ("RECS", d / "none.json"),
                     ("_requeue_frames", lambda ec: [])):
            p = mock.patch.object(RO, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.paid = []
        hs = types.SimpleNamespace(render_cap=lambda ec: 2, ledger_ok=lambda: True, paid_renders=lambda ec: list(self.paid))
        self.items = {}
        rq = types.SimpleNamespace(_store=lambda: {"items": self.items})
        p = mock.patch.dict(sys.modules, {"higgsfield_step": hs, "review_queue": rq})
        p.start()
        self.addCleanup(p.stop)

    def test_a_remake_goes_ahead_inside_the_cap_once_per_render(self):
        ok, why = RO.check("EC-A", "video", rv_id="EC-A-RV1", paid=[{"job_id": "j1", "credits": 10}])
        self.assertTrue(ok, why)
        e = RO.entry("EC-A")
        self.assertEqual((e["state"], e["by"], e["paid_at_ok"]), ("approved", RO.MACHINE_OK, 1))
        ok2, why2 = RO.check("EC-A", "video", rv_id="EC-A-RV1", paid=[{"job_id": "j1"}, {"job_id": "j2"}])
        self.assertFalse(ok2, "at the render cap nothing more is made")
        self.assertIn("R-RENDER-CAP", why2)

    def test_a_persons_word_stops_it(self):
        self.items["EC-B-RV1"] = {"state": "rejected", "by": "Vincent", "ec_id": "EC-B", "at": "2026-11-25T03:00:00Z"}
        ok, why = RO.check("EC-B", "video", rv_id="EC-B-RV1", paid=[{"job_id": "j1"}])
        self.assertFalse(ok)
        self.assertIn("Vincent rejected", why)
        self.items["EC-C-RV1"] = {"state": "approved", "by": "Elle", "ec_id": "EC-C", "at": "2026-11-25T03:00:00Z"}
        self.assertFalse(RO.check("EC-C", "video", rv_id="EC-C-RV1", paid=[{"job_id": "j1"}])[0])
        with RO._locked() as d:
            d["ecs"]["EC-D"] = {"ec_id": "EC-D", "state": "skipped", "by": "Elle", "at": "2026-11-25T03:00:00Z"}
        self.assertFalse(RO.check("EC-D", "video", rv_id="EC-D-RV1", paid=[{"job_id": "j1"}])[0])

    def test_a_generic_id_of_another_card_is_not_her_word(self):
        self.items["RV1"] = {"state": "rejected", "by": "Elle", "ec_id": "EC-OTHER", "at": "2026-11-28T00:00:00Z"}
        self.assertTrue(RO.check("EC-E", "video", rv_id="RV1", paid=[{"job_id": "j1"}])[0])

    def test_a_short_version_id_finds_the_full_review_item(self):
        # live Dec 1: the remake entry of EC-DRAFT-DAADECF3D5 carries rv "RV1"; Vincent approved "EC-DRAFT-DAADECF3D5-RV1" on Nov 9
        self.items["EC-F-RV1"] = {"state": "approved", "by": "Vincent", "ec_id": "EC-F", "at": "2026-11-09T17:05:35Z"}
        ok, why = RO.check("EC-F", "video", rv_id="RV1", paid=[{"job_id": "j1"}])
        self.assertFalse(ok, why)
        self.assertIn("Vincent approved", why)

    def test_the_machine_reviewers_send_back_is_an_ok(self):
        self.paid = [{"job_id": "j1", "credits": 10}]
        self.assertTrue(RO.sendback_ok(RO.MACHINE, "EC-M", rv_id="EC-M-RV1", reasons=["other"], note="machine")["ok"])
        self.assertFalse(RO.sendback_ok("Grok", "EC-N", rv_id="EC-N-RV1", reasons=["other"])["ok"])


# ------------------------------------------------------------------------------------------------ R7
class R7Shape(unittest.TestCase):
    FACE = (0.3, 0.2, 0.7, 0.6)

    def rd(self, words):
        ts = [1.0, 1.5, 2.0, 4.0, 8.0]
        return {"duration": 10.0, "faces": [{"t": t, "box": self.FACE} for t in ts],
                "text": [{"t": t, "words": words} for t in ts], "loud": [[0, 10]], "motion": [], "cuts": []}

    def test_letters_read_in_her_face_are_not_words_on_her_face(self):
        noise = [{"text": "ad", "conf": 55, "box": (0.4, 0.3, 0.5, 0.35)}, {"text": "ye", "conf": 68, "box": (0.45, 0.4, 0.55, 0.45)}]
        r = PS.decide(self.rd(noise), {"viewer_question": "q", "payoff": "p"}, {}, "she talks a lot here")
        self.assertTrue(r["parts"]["text"]["ok"], r)
        sure2 = [{"text": "ay", "conf": 72, "box": (0.4, 0.3, 0.5, 0.35)}, {"text": "XY", "conf": 82, "box": (0.45, 0.4, 0.55, 0.45)}]
        r = PS.decide(self.rd(sure2), {"viewer_question": "q", "payoff": "p"}, {}, "she talks a lot here")
        self.assertTrue(r["parts"]["text"]["ok"], "2-letter reads in her face are not words")

    def test_real_captions_over_her_face_still_hold(self):
        cap = [{"text": "You", "conf": 90, "box": (0.35, 0.4, 0.45, 0.45)}, {"text": "know", "conf": 95, "box": (0.46, 0.4, 0.6, 0.45)}]
        r = PS.decide(self.rd(cap), {"viewer_question": "q", "payoff": "p"}, {}, "she talks a lot here")
        self.assertFalse(r["parts"]["text"]["ok"])
        self.assertIn("words on screen sit on her face around 1.0 s", r["reasons"])


# ------------------------------------------------------------------------------------------------ R8
class R8Body(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(BC, "core/body_check.py does not exist yet")

    def test_the_body_read_is_silent_in_the_gate(self):
        MR.TEST_HOOKS.update({
            "eyes": lambda p, m: {"band": "CLEAN", "reasons": []},
            "source": lambda it: {"ok": True, "verdict": "kept", "depends_on": [], "model": RC.MODEL},
            "face_gemini": lambda it: {"ok": True, "would": "pass", "same_woman": "yes", "hair_matches": "yes", "model": FG.MODEL},
            "flaws": lambda it: {"ok": True, "would": "pass", "glitch": "no", "background": "no", "model": RC.MODEL},
            "body": lambda it: {"ok": True, "body_would": "fail", "hair_length_would": "fail", "chest_matches": "no",
                                "hair_length_matches": "no", "body_what": "much bigger", "hair_length_what": "Reel: short. Current: long."}})
        self.addCleanup(MR.TEST_HOOKS.clear)
        path = _file("judge.mp4")
        v = MR.judge("reel", {"id": "EC-J-RV1", "ec_id": "EC-J", "path": path, "model": "M1"})
        body = next(c for c in v["checks"] if c["name"] == "body")
        self.assertTrue(body.get("silent"))
        self.assertEqual(body["result"], "pass")
        self.assertEqual(body["readings"]["body_would"], "fail", "what it saw is recorded")
        self.assertEqual(v["verdict"], "pass")
        self.assertNotIn("body", [r["name"] for r in v["gate"]["checks"]])
        self.assertFalse(v["gate"]["look"], "a silent read never makes a Reel worth a look")

    def test_a_no_without_evidence_is_unsure(self):
        c = BC.checked({"body_what": "", "chest_matches": "no", "hair_length_what": "Reel: long. Current: long.",
                        "hair_length_matches": "yes"}, True)
        self.assertEqual((c["body_would"], c["hair_length_would"]), ("unsure", "pass"))

    def test_one_call_serves_both_scored_checks_and_a_default_run_skips_them(self):
        calls = []
        BC.CALL_HOOK = lambda parts, model: calls.append(model) or (json.dumps(
            {"body_what": "same", "chest_matches": "yes", "hair_length_what": "Reel: long. Current: long.", "hair_length_matches": "yes"}),
            {"promptTokenCount": 1000, "candidatesTokenCount": 100})
        self.addCleanup(setattr, BC, "CALL_HOOK", None)
        RC.SMALL_HOOK = lambda p: b"x"
        self.addCleanup(setattr, RC, "SMALL_HOOK", None)
        rows = [RS.with_reasons({"rv": "EC-B1-RV1", "ec_id": "EC-B1", "decision": "rejected", "by": "Elle", "path": _file("b1.mp4"),
                                 "model": "M1", "reasons": ["body"], "note": "ngực nhỏ quá", "truth": {}, "group": "g"}),
                RS.with_reasons({"rv": "EC-A1-RV1", "ec_id": "EC-A1", "decision": "approved", "by": "Elle", "path": _file("a1.mp4"),
                                 "model": "M1", "reasons": [], "note": "", "truth": {}, "group": "approved"})]
        out = TMP / "body_score.json"
        with mock.patch.object(FG, "locked_pictures", lambda m: ([("identity.jpg", b"i"), ("face_close.jpg", b"f")], "")), \
                mock.patch.object(FG, "current_hair", lambda m, ec="": {"words": "long honey-brown hair with bangs"}), \
                mock.patch.dict(RS.HOOKS, {"version": lambda n: "v1"}), redirect_stdout(io.StringIO()):
            code = RS.score(real=True, runs=2, only=["body", "hair_length"], key=(rows, []), out=out)
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 4, "2 Reels x 2 runs: one call per run serves both checks")
            doc = json.loads(out.read_text())
            self.assertEqual(doc["checks"]["body"]["own_n"], 1)
            self.assertEqual(doc["checks"]["hair_length"]["approved_n"], 1)
            calls.clear()
            RS.HOOKS.update({n: (lambda r, c: {"would": "pass", "usd": 0.0, "what": ""}) for n in ("source", "words", "captions",
                                                                                                    "face_gemini", "flaws")})
            RS.score(real=True, runs=2, key=(rows, []), out=TMP / "default_score.json")
            for n in ("source", "words", "captions", "face_gemini", "flaws"):
                RS.HOOKS.pop(n, None)
        self.assertEqual(calls, [], "a default run never calls the silent read")


if __name__ == "__main__":
    unittest.main()
