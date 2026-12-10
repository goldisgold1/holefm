"""sample-trim-1202 (Vincent Dec 2: "Dont fuckin depelte it"): in a sample run each Gemini check is asked only on the Reels it can
learn from: its own kind of reject plus the approved Reels. Before: every check ran on every sampled Reel.
Usage (repo root): .venv/bin/python -m unittest tests.test_reviewer_sample_trim_1202 -v"""
import io
import unittest
from contextlib import redirect_stdout

from tests import test_reviewer_score_1201 as T

RS = T.RS


class Trim(T.Base):
    def test_each_check_only_on_its_own_rejects_and_approvals(self):
        calls = {"face_gemini": [], "flaws": []}

        def hook(n):
            def run(r, cache):
                calls[n].append(r["rv"])
                return {"would": "pass", "usd": 0.001, "what": "stub"}
            return run
        RS.HOOKS.update({"face_gemini": hook("face_gemini"), "flaws": hook("flaws")})
        with redirect_stdout(io.StringIO()):
            RS.score(real=True, runs=2, only=["face_gemini", "flaws"], out=T.TMP / "trim.json", key=T.key(), sample=3,
                     log=lambda *a: None)
        self.assertEqual(len(calls["face_gemini"]), 8)    # 1 face reject + 3 approved, 2 runs each
        self.assertEqual(len(calls["flaws"]), 12)         # 3 glitch/background rejects + 3 approved, 2 runs each
        self.assertNotIn("EC-F1-RV1", calls["flaws"])
        self.assertTrue(all(not rv.startswith(("EC-G", "EC-B")) for rv in calls["face_gemini"]))


if __name__ == "__main__":
    unittest.main()
