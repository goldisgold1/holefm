"""sample-1202 (Vincent Dec 2 2026: "Do it on a small sample isntrad of all 40 reels , and test lite as well").
The reviewer's checks are scored on a small balanced sample, on Pro and on Flash-Lite side by side, before any full run.
 M1 a balanced sample: per check up to K of the rejects it is meant to catch, plus up to K approved Reels; the same rows every time
 M2 --model: every Gemini check run is asked on that model; local checks have no model
 M3 the question version changes with the model only: a live run's version (and so every stored live score) stays exactly as before
 M4 the cost of a Flash-Lite run is priced at Flash-Lite's rate (1/8 of Pro both ways), in the estimate and on each run
 M5 a sample or other-model run never writes the live score file and never proves a check (the bar still needs the full key)
 M6 the compare line puts the two runs side by side: catches, false stops, repeat, cost, and how often the two models agree
Temp files only; the check runs are hooks or stubs (no Gemini, no network, no paid call).
Usage (repo root): .venv/bin/python -m unittest tests.test_reviewer_sample_1202 -v"""
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import test_reviewer_score_1201 as T

RS, FG, RC = T.RS, T.FG, T.RC
LITE = "gemini-3.1-flash-lite"


def hook(fail_rejects=True):
    def run(r, cache):
        bad = r["label"] == "reject" and fail_rejects
        return {"would": "fail" if bad else "pass", "usd": 0.001, "what": "stub"}
    return run


class Sample(T.Base):
    def test_m1_balanced_and_fixed(self):
        rows, _ = T.key()
        pick = RS.sample_rows(rows, ["face_gemini", "flaws"], 3)
        own = lambda n: [r for r in pick if r["label"] == "reject" and any(t in RS.OWN[n] for t in r["tags"])]  # noqa: E731
        self.assertEqual(len(own("flaws")), 3)
        self.assertEqual(len(own("face_gemini")), 1)          # the key has only one face reject
        self.assertEqual(sum(1 for r in pick if r["label"] == "approved"), 3)
        self.assertTrue(all(r["label"] in ("approved", "reject") for r in pick))
        self.assertEqual([r["rv"] for r in pick], [r["rv"] for r in RS.sample_rows(rows, ["face_gemini", "flaws"], 3)])

    def test_m2_model_reaches_the_check(self):
        self.assertEqual(RS.run_model("face_gemini"), FG.MODEL)
        self.assertIsNone(RS.run_model("words"))
        seen = {}

        def ask(small, pics, hair, dur, model=None):
            seen["model"] = model
            return {"would": "pass", "usd": 0.04, "same_woman": "yes", "hair_matches": "yes"}
        with mock.patch.object(RS, "RUN_MODEL", LITE), mock.patch.object(FG, "ask", ask), \
                mock.patch.object(FG, "locked_pictures", lambda m: (["p1", "p2"], "")), mock.patch.object(RC, "small", lambda p: b"v"), \
                mock.patch.object(FG, "current_hair", lambda m, e: {}), mock.patch.object(FG, "duration", lambda p: 10.0), \
                mock.patch.object(FG, "reason", lambda a: ""), mock.patch.object(RS, "_too_big", lambda *a: None):
            self.assertIsNone(RS.run_model("captions"))
            out = RS.run_face(T.row("EC-X-RV1", "approved"), {})
        self.assertEqual(seen["model"], LITE)
        self.assertAlmostEqual(out["usd"], 0.005, places=6)    # M4: $0.04 at Pro prices x 1/8

    def test_m3_version_changes_with_the_model_only(self):
        RS.HOOKS.pop("version", None)
        import hashlib
        import reel_flaws as RF
        old = hashlib.sha1(json.dumps([RF.MODEL, RF.ASK_V], sort_keys=True, default=str).encode()).hexdigest()[:10]
        self.assertEqual(RS.version("flaws"), old)
        with mock.patch.object(RS, "RUN_MODEL", LITE):
            self.assertNotEqual(RS.version("flaws"), old)

    def test_m4_estimate_at_lite_price(self):
        pro = RS.est_usd("flaws")
        with mock.patch.object(RS, "RUN_MODEL", LITE):
            self.assertAlmostEqual(RS.est_usd("flaws"), pro / 8, places=6)
            self.assertEqual(RS.est_usd("captions"), 0.0)

    def test_m5_own_file_and_never_proves(self):
        self.assertEqual(RS.default_out(None, None), RS.SCORE)
        self.assertNotEqual(RS.default_out(None, 10), RS.SCORE)
        lite = RS.default_out(LITE, 10)
        self.assertNotEqual(lite, RS.SCORE)
        self.assertIn("lite", lite.name)
        RS.HOOKS.update({"face_gemini": hook(), "flaws": hook()})
        out = T.TMP / "m5-lite.json"
        with mock.patch.object(RS, "RUN_MODEL", LITE), redirect_stdout(io.StringIO()):
            code = RS.score(real=True, runs=2, only=["face_gemini", "flaws"], out=out, key=T.key(), sample=3, log=lambda *a: None)
        self.assertEqual(code, 0)
        d = json.loads(out.read_text())
        self.assertEqual((d.get("model"), d.get("sample")), (LITE, 3))
        self.assertFalse(RS.proven("flaws", path=out))
        self.assertFalse(RS.SCORE.exists())

    def test_m6_compare_side_by_side(self):
        RS.HOOKS.update({"face_gemini": hook(), "flaws": hook()})
        a, b = T.TMP / "m6-pro.json", T.TMP / "m6-lite.json"
        with redirect_stdout(io.StringIO()):
            RS.score(real=True, runs=2, only=["flaws"], out=a, key=T.key(), sample=3, log=lambda *x: None)
            RS.HOOKS["flaws"] = hook(fail_rejects=False)        # the cheap model misses every reject
            with mock.patch.object(RS, "RUN_MODEL", LITE):
                RS.score(real=True, runs=2, only=["flaws"], out=b, key=T.key(), sample=3, log=lambda *x: None)
        text = "\n".join(RS.compare([a, b]))
        self.assertIn(LITE, text)
        self.assertIn("caught 3 of 3", text)
        self.assertIn("caught 0 of 3", text)
        self.assertIn("agree on 3 of 6", text)


if __name__ == "__main__":
    unittest.main()
