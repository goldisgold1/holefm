"""reviewer-score-1201: ONE scoring command for every Reel check on the answer key.

 S1 the key: Elle's reasons from her buttons, note words, ticked tags and the face key; a send-back is a reject; a drop that is not
    about the video carries no truth; counts per reason and per check
 S2 refuses without --real: the cost is printed first, nothing is sent, no file is written
 S3 a 402 stops it cleanly with what was paid saved; the same command later goes on and never pays a finished run twice
 S4 per check: catch rate on its OWN reasons (caught = every run fails), false stops on approved (any run fails), repeatability,
    cost, what it could not read; Gemini checks run twice, words and captions once
 S5 the bar needs a complete run: a --limit run proves nothing
 S6 a new question version redoes the runs made under the old one
 S7 the owner's one-line summary
 S8 the source run uses the live question (with the stored card) and turns Google's 402 into a clean stop
Every path is a temp folder; the check runs are hooks (no Gemini, no OCR, no speech service). No network, no paid call.
Usage (repo root): .venv/bin/python -m unittest tests.test_reviewer_score_1201 -v"""
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="revscore-test-"))
(TMP / "mr").mkdir(parents=True, exist_ok=True)
os.environ.update({"MACHINE_REVIEW_STATE": str(TMP / "mr"), "REVIEWER_SCORE_FILE": str(TMP / "never-live.json"),
                   "GEMINI_ROUTE_STATE_DIR": str(TMP / "route"), "GEMINI_FALLBACK_OFF": "1", "GEMINI_API_KEY": "test-key-not-real"})
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from clients import gemini_route as GR  # noqa: E402

_SAVED = (GR.GOOGLE_POST, GR.OR_POST)


def _no_network(*a, **k):
    raise AssertionError("a test tried to reach Google")


GR.GOOGLE_POST = GR.OR_POST = _no_network
try:
    import reviewer_score as RS  # noqa: E402
except ImportError:
    RS = None
import face_gemini as FG  # noqa: E402
import machine_review as MR  # noqa: E402
import reel_compare as RC  # noqa: E402


def tearDownModule():
    GR.GOOGLE_POST, GR.OR_POST = _SAVED


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def row(rv, decision, reasons=(), note="", truth=None, path="/x.mp4"):
    return {"rv": rv, "ec_id": rv.rsplit("-RV", 1)[0], "decision": decision, "by": "Elle", "path": path, "model": "M1",
            "reasons": list(reasons), "note": note, "truth": truth or {}, "group": "g"}


def key():
    """6 glitch / background rejects, 1 face reject, 1 caption reject, 1 drop not about the video, 20 approved."""
    rows = [row("EC-G1-RV1", "rejected", note="khúc đầu nó bị lỗi"), row("EC-G2-RV1", "rejected", note="lỗi video bị lỗi"),
            row("EC-B1-RV1", "fix", ["background"], "the wall moves"), row("EC-B2-RV1", "rejected", ["motion"]),
            row("EC-B3-RV1", "rejected", ["background"]), row("EC-B4-RV1", "rejected", ["motion"]),
            row("EC-F1-RV1", "rejected", ["face"], truth={"same_woman": "no"}),
            row("EC-T1-RV1", "rejected", ["text"]),
            row("EC-D1-RV1", "rejected", note="Failed the posting check (her spoken words match the source 22%)")]
    rows += [row(f"EC-A{i}-RV1", "approved", truth={"same_woman": "yes", "hair": "yes"}) for i in range(20)]
    return [RS.with_reasons(r) for r in rows], ["RV1: not a full Reel id"]


class Base(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(RS, "core/reviewer_score.py does not exist yet")
        RS.HOOKS.clear()
        RS.HOOKS["version"] = lambda n: "v1"
        self.calls = []
        self.out = TMP / f"{self._testMethodName}.json"
        self.answers = {}

    def tearDown(self):
        RS.HOOKS.clear()

    def hook_all(self, flaws_fail=("G1", "G2", "B1", "B2", "B3", "B4"), flaky="A3"):
        def mk(name, fail_ids, unsure_ids=()):
            def fn(r, cache):
                self.calls.append((name, r["rv"]))
                tag = r["rv"].split("-")[1]
                n = sum(1 for c in self.calls if c == (name, r["rv"]))
                if name == "flaws" and tag == flaky:
                    w = "pass" if n == 1 else "fail"
                elif name == "source" and tag in ("A9",):
                    raise RS.Skip("no source clip on record")
                else:
                    w = "fail" if tag in fail_ids else ("unsure" if tag in unsure_ids else "pass")
                return {"would": w, "usd": 0.02 if name in RS.GEMINI else 0.0, "what": f"{name} {w}"}
            return fn
        RS.HOOKS.update({"flaws": mk("flaws", flaws_fail), "face_gemini": mk("face_gemini", ("F1",)),
                         "source": mk("source", ()), "words": mk("words", ()), "captions": mk("captions", ("T1",), ("A1",))})

    def score(self, **kw):
        buf = io.StringIO()
        kw.setdefault("key", key())
        with redirect_stdout(buf):
            code = RS.score(out=self.out, **kw)
        return code, buf.getvalue()


class S1Key(Base):
    def test_reasons_labels_and_counts(self):
        rows, _ = key()
        g = {r["rv"]: r for r in rows}
        self.assertEqual(g["EC-G1-RV1"]["tags"], ["Glitch"])
        self.assertEqual(g["EC-B1-RV1"]["label"], "reject", "a send-back is a reject")
        self.assertIn("Background moves", g["EC-B1-RV1"]["tags"])
        self.assertEqual(g["EC-B2-RV1"]["tags"], ["Glitch"])
        self.assertEqual(g["EC-F1-RV1"]["tags"], ["Face not hers"])
        self.assertEqual(g["EC-D1-RV1"]["label"], "not about the video")
        self.assertEqual(g["EC-D1-RV1"]["tags"], [])
        self.assertEqual(g["EC-A0-RV1"]["label"], "approved")
        kc = RS.key_counts(rows)
        self.assertEqual((kc["approved"], kc["rejects"], kc["not about the video"]), (20, 8, 1))
        self.assertEqual(kc["own"]["flaws"], 6)
        self.assertEqual(kc["own"]["face_gemini"], 1)
        self.assertEqual(kc["own"]["captions"], 1)
        self.assertEqual(kc["own"]["source"], 0)

    def test_a_tag_a_person_ticked_counts(self):
        r = RS.with_reasons(row("EC-P1-RV1", "rejected", ["other"]), {"EC-P1-RV1": ["Second person missing"]})
        self.assertEqual(r["tags"], ["Second person missing"])
        MR.record_tags("Elle", "reel", "EC-P2-RV1", "/p2", "reject", ["Audio wrong", "not a tag"])
        self.assertEqual(RS._person_tags().get("EC-P2-RV1"), ["Audio wrong"])


class S2Refuses(Base):
    def test_refuses_without_real_and_prints_the_cost_first(self):
        self.hook_all()
        code, text = self.score(real=False)
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])
        first = text.splitlines()[0]
        self.assertTrue(first.startswith("Estimated cost: ~$"), first)
        self.assertIn("fallback off", first)
        self.assertIn("--real", text)
        self.assertIn("glitches and background 6", text)
        self.assertFalse(self.out.exists())

    def test_refuses_while_the_openrouter_fallback_is_on(self):
        self.hook_all()
        with mock.patch.object(GR, "enabled", lambda: True):
            code, text = self.score(real=True)
        self.assertEqual(code, 2)
        self.assertIn("fallback is on", text)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.out.exists())

    def test_the_cli_refuses_too(self):
        self.hook_all()
        buf = io.StringIO()
        with mock.patch.object(RS, "answer_key", key), redirect_stdout(buf):
            code = RS.main(["--out", str(self.out)])
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.out.exists())


class S3Stops(Base):
    def test_402_stops_cleanly_and_resumes_without_paying_twice(self):
        self.hook_all()
        good = RS.HOOKS["flaws"]
        n = {"flaws": 0}

        def flaws(r, cache):
            n["flaws"] += 1
            if n["flaws"] == 5:
                raise FG.NoCredit("Gemini 402: Your prepayment credits are depleted.")
            return good(r, cache)
        RS.HOOKS["flaws"] = flaws
        code, text = self.score(real=True)
        self.assertEqual(code, 3, text)
        self.assertIn("STOPPED", text)
        self.assertIn("402", text)
        self.assertEqual(n["flaws"], 5, "no call after the 402")
        d = json.loads(self.out.read_text())
        self.assertFalse(d["checks"]["flaws"]["complete"])
        paid = [c for c in self.calls if c[0] == "flaws"]
        RS.HOOKS["flaws"] = good
        code, text = self.score(real=True)
        self.assertEqual(code, 0, text)
        again = [c for c in self.calls if c[0] == "flaws"][len(paid):]
        self.assertEqual(len(again), 28 * 2 - len(paid), "finished runs are not paid twice")
        self.calls.clear()
        self.score(real=True)
        self.assertEqual(self.calls, [], "a finished score sends nothing")

    def test_three_failures_in_a_row_stop(self):
        self.hook_all()
        RS.HOOKS["source"] = lambda r, c: (_ for _ in ()).throw(RuntimeError("Gemini 500: busy"))
        code, text = self.score(real=True, only=["source"])
        self.assertEqual(code, 4, text)


class S4Numbers(Base):
    def test_per_check_numbers(self):
        self.hook_all()
        code, text = self.score(real=True)
        self.assertEqual(code, 0, text)
        d = json.loads(self.out.read_text())
        f = d["checks"]["flaws"]
        self.assertEqual((f["own_n"], f["caught"]), (6, 6))
        self.assertEqual(f["by_reason"]["Background moves"], {"n": 2, "caught": 2})
        self.assertEqual(f["by_reason"]["Glitch"], {"n": 4, "caught": 4})
        self.assertEqual((f["approved_n"], f["stopped"]), (20, 1), "the flaky approved Reel counts as a stop")
        self.assertEqual((f["repeat_n"], f["repeat_differ"]), (28, 1))
        self.assertEqual(f["calls"], 56)
        self.assertAlmostEqual(f["usd"], 1.12, places=4)
        self.assertEqual(f["other_rejects_n"], 2)
        self.assertTrue(f["complete"])
        self.assertTrue(f["meets_bar"], f["bar_why"])
        c = d["checks"]["captions"]
        self.assertEqual((c["runs_per_reel"], c["calls"], c["own_n"], c["caught"]), (1, 28, 1, 1))
        self.assertEqual((c["stopped"], c["approved_unsure"]), (0, 1))
        self.assertFalse(c["meets_bar"])
        self.assertIn("only 1 of its own rejects", c["bar_why"])
        s = d["checks"]["source"]
        self.assertEqual((s["not_read"], s["approved_n"]), (1, 19))
        self.assertIn("no source clip on record", json.dumps(s["not_read_why"]))
        self.assertEqual([x for x in self.calls if x[1] == "EC-D1-RV1"], [], "a drop not about the video is not run")
        self.assertIn("caught 6 of 6", text)
        self.assertIn("repeatability: 1 of 28", text)
        self.assertIn("cost $", text)

    def test_a_reject_caught_on_one_run_only_is_not_caught(self):
        self.hook_all(flaws_fail=("G1", "G2", "B1", "B2", "B3"))
        good = RS.HOOKS["flaws"]
        seen = {}

        def flaws(r, cache):
            out = good(r, cache)
            if r["rv"] == "EC-B4-RV1":
                seen[r["rv"]] = seen.get(r["rv"], 0) + 1
                out["would"] = "fail" if seen[r["rv"]] == 1 else "pass"
            return out
        RS.HOOKS["flaws"] = flaws
        self.score(real=True)
        f = json.loads(self.out.read_text())["checks"]["flaws"]
        self.assertEqual((f["own_n"], f["caught"]), (6, 5))
        self.assertFalse(f["meets_bar"])


class S5Complete(Base):
    def test_a_limit_run_proves_nothing(self):
        self.hook_all(flaky="none")
        self.score(real=True, limit=21)   # every reject and 12 approvals: the counts alone would meet the bar
        d = json.loads(self.out.read_text())
        f = d["checks"]["flaws"]
        self.assertEqual((f["own_n"], f["caught"], f["approved_n"], f["stopped"]), (6, 6, 12, 0))
        self.assertFalse(f["complete"])
        self.assertFalse(f["meets_bar"])
        self.assertIn("not every Reel of the key is scored", f["bar_why"])
        self.assertFalse(RS.proven("flaws", NOW, self.out))
        self.score(real=True)
        d = json.loads(self.out.read_text())
        self.assertTrue(d["checks"]["flaws"]["meets_bar"])
        first = d["checks"]["flaws"]["first_run"]
        self.assertTrue(RS.proven("flaws", datetime.fromisoformat(first.replace("Z", "+00:00")), self.out))
        self.assertFalse(RS.proven("face_gemini", NOW, self.out))


class S5bRuns(Base):
    def test_one_run_a_reel_never_proves_a_gemini_check(self):
        self.hook_all(flaky="none")
        self.score(real=True)
        self.assertTrue(json.loads(self.out.read_text())["checks"]["flaws"]["meets_bar"])
        self.calls.clear()
        self.score(real=True, runs=1)
        self.assertEqual(self.calls, [], "nothing new to pay")
        f = json.loads(self.out.read_text())["checks"]["flaws"]
        self.assertEqual(f["runs_per_reel"], 1)
        self.assertFalse(f["meets_bar"])
        self.assertIn("needs 2", f["bar_why"])


class S6Version(Base):
    def test_a_new_question_redoes_the_old_runs(self):
        self.hook_all()
        self.score(real=True, only=["flaws"])
        self.assertEqual(len(self.calls), 56)
        self.calls.clear()
        RS.HOOKS["version"] = lambda n: "v2" if n == "flaws" else "v1"
        self.score(real=True, only=["flaws"])
        self.assertEqual(len(self.calls), 56)


class S7Summary(Base):
    def test_one_plain_line(self):
        self.assertIn("not scored yet", RS.summary(TMP / "none.json"))
        self.hook_all()
        self.score(real=True)
        first = json.loads(self.out.read_text())["checks"]["flaws"]["first_run"]
        line = RS.summary(self.out, now=datetime.fromisoformat(first.replace("Z", "+00:00")),
                          switch=lambda n: False)
        self.assertNotIn("\n", line)
        self.assertIn("glitches and background: caught 6 of 6, stopped 1 of 20 good - ready", line)
        self.assertIn("face and hair: 1 of its rejects on file (needs 5)", line)
        self.assertIn("May decide alone: glitches and background (switch off).", line)
        for code in ("face_gemini", "machine_qa", "EC-"):
            self.assertNotIn(code, line)

    def test_a_check_that_is_not_in_the_review_is_scored_only(self):
        first = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cap = {"name": "captions", "plain": "captions", "version": "v1", "own_n": 6, "caught": 6, "approved_n": 20, "stopped": 0,
               "complete": True, "incomplete": 0, "runs_per_reel": 1, "first_run": first}
        p = TMP / "scored_only.json"
        p.write_text(json.dumps({"at": first, "key_counts": {"reels": 26}, "checks": {"captions": cap}}))
        line = RS.summary(p)
        self.assertIn("captions: caught 6 of 6, stopped 0 of 20 good - scored only, not a Review check", line)
        self.assertIn("May decide alone: none.", line)


class S8SourceRun(Base):
    def test_live_question_with_the_stored_card_and_402(self):
        sent = []

        def call(text, sb, rb, model):
            sent.append((text, sb, rb, model))
            return json.dumps({"depends_on": [{"thing": "the reveal", "in_source": "a", "in_render": "b", "kept": "no"}],
                               "verdict": "lost", "worst": "the reveal"}), {"promptTokenCount": 1000, "candidatesTokenCount": 100}
        r = row("EC-S1-RV1", "rejected", path=str(TMP / "ren.mp4"))
        (TMP / "ren.mp4").write_bytes(b"R")
        with mock.patch.object(MR, "_source_input", lambda item, make_card=True: (str(TMP / "ren.mp4"), "About: x")), \
                mock.patch.object(RC, "_call", call), mock.patch.object(RC, "SMALL_HOOK", lambda p: b"s"):
            a = RS.run_source(r, {})
        self.assertEqual(a["would"], "fail")
        self.assertEqual(sent[0][0], RC.question("About: x"))
        self.assertEqual(sent[0][3], RC.MODEL)
        self.assertTrue(a["hinted"])

        def money(text, sb, rb, model):
            raise RuntimeError("Gemini 402: Your prepayment credits are depleted.")
        with mock.patch.object(MR, "_source_input", lambda item, make_card=True: (str(TMP / "ren.mp4"), "")), \
                mock.patch.object(RC, "_call", money), mock.patch.object(RC, "SMALL_HOOK", lambda p: b"s"):
            with self.assertRaises(FG.NoCredit):
                RS.run_source(r, {})
        with mock.patch.object(MR, "_source_input", lambda item, make_card=True: (None, "")):
            with self.assertRaises(RS.Skip):
                RS.run_source(r, {})

    def test_the_scorer_never_writes_a_new_card(self):
        made = []
        fake = mock.MagicMock()
        fake.card = lambda *a, **k: made.append(a) or {"ok": True}
        fake.cached = lambda code: None
        fake.text = lambda c: ""
        with mock.patch.dict(sys.modules, {"reel_vars": fake}), \
                mock.patch.object(MR, "_source_of", lambda ec: "/src.mp4"), mock.patch.object(MR, "_source_code", lambda ec: "C1"):
            src, hint = MR._source_input({"ec_id": "EC"}, make_card=False)
        self.assertEqual((src, hint, made), ("/src.mp4", "", []))


class S9Captions(Base):
    def test_captions_run_through_the_reviewer_with_its_bars(self):
        seen = {}
        fake = types.SimpleNamespace(CONFIG={"caption_dup_broken": 2}, text_read=lambda p: seen.setdefault("read", p) and {"dup_frames": 3},
                                     text_verdict=lambda tx: (["the same caption is on screen twice at once (3 reads)"], [], []))
        with mock.patch.dict(sys.modules, {"qa_eyes": fake}):
            a = RS.run_captions({"path": "/x.mp4"}, {})
            bars = MR.caption_bars()
        self.assertEqual((a["would"], a["usd"], seen["read"]), ("fail", 0.0, "/x.mp4"))
        self.assertIn("twice at once", a["what"])
        self.assertEqual(bars, {"caption_dup_broken": 2})


if __name__ == "__main__":
    unittest.main()
