"""Guard final_check scoring so omitting ACTION CLOTHING raises Refused without burning the attempt,
and compact() keeps _final_next_for / SKILL_SCORE_NEXT instead of overwriting out["next"].
Usage (repo root): .venv/bin/python -m unittest tests.test_usr_final_check_guard_1205 -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="uf-final-guard-"))
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import usr_frame as UF  # noqa: E402


class FinalCheckGuardTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="uf-case-", dir=str(TMP)))
        self.store = self.d / "usr_frame.json"
        self.lock = self.d / ".usr_frame.lock"
        self.kick = self.d / "kick.json"
        au = {
            "audit_id": "UFA-test0001",
            "ec_id": "EC-TEST-0001",
            "job_id": "job-test-1",
            "status": "awaiting_score",
            "skill_flow": True,
            "final_attempt": 2,
            "flags": ["usr_frame_producer_pick"],
            "feedback": [],
            "created_at": "2026-12-05T03:00:00Z",
            "face_check": {"attempt": 2, "distance": 0.30, "ok": True},
            "attempts": [
                {"n": 1, "image": "/tmp/a1.png", "provider": "higgsfield", "score": 88, "feedback": "good"},
                {"n": 2, "image": "/tmp/a1.png", "provider": "final_check", "score": None},
            ],
        }
        self.store.write_text(json.dumps({
            "config": {"enabled": True, "face_check": True, "face_max_distance": 0.40, "final_check": True},
            "audits": {"UFA-test0001": au},
            "log": [],
        }))

    def _patches(self):
        return mock.patch.multiple(
            UF,
            STORE=self.store,
            LOCK=self.lock,
            KICK=self.kick,
            kick=lambda *a, **k: None,
            _worker_on=lambda: True,
            _final_next_for=lambda au: "FINAL CHECK (Analyst ONLY — Producer/Reel Worker NEVER scores final_check) ACTION CLOTHING: OK",
        )

    def test_missing_action_clothing_refused_without_burning_attempt(self):
        with self._patches():
            with self.assertRaises(UF.Refused):
                UF.score(
                    "UFA-test0001",
                    2,
                    value=88,
                    breakdown={"cultural_specificity": 22, "western_aesthetic": 13, "persona": 9},
                    feedback="Looks great, no ACTION CLOTHING line",
                    by="mcp:Vincent",
                    request_id="grok-analyst-ufs-UFA-test0001-a2",
                )
            d = UF.load()
            au = d["audits"]["UFA-test0001"]
            self.assertEqual(au["status"], "awaiting_score")
            self.assertNotIn("usr_frame_final_failed", au["flags"])
            self.assertIsNone(au["attempts"][1].get("score"))

            res = UF.score(
                "UFA-test0001",
                2,
                value=88,
                breakdown={"cultural_specificity": 22, "western_aesthetic": 13, "persona": 9},
                feedback="ACTION CLOTHING: OK. Clean car interior and glasses.",
                by="mcp:Vincent",
                request_id="grok-analyst-ufs-UFA-test0001-a2-analyst1",
            )
            self.assertEqual(res["status"], "pass")

    def test_explicit_missing_action_clothing_still_flags(self):
        with self._patches():
            res = UF.score(
                "UFA-test0001",
                2,
                value=88,
                breakdown=None,
                feedback="ACTION CLOTHING: MISSING bikini bottom",
                by="mcp:Vincent",
                request_id="grok-analyst-ufs-UFA-test0001-a2-analyst",
            )
            self.assertEqual(res["status"], "flagged")
            self.assertIn("usr_frame_final_failed", res["flags"])

    def test_compact_preserves_final_next_and_skill_source_next(self):
        with self._patches():
            d = UF.load()
            c_final = UF.compact(d["audits"]["UFA-test0001"])
            self.assertIn("FINAL CHECK (Analyst ONLY", c_final["next"])
            self.assertIn("ACTION CLOTHING", c_final["next"])
            au_src = {
                "audit_id": "UFA-src1",
                "ec_id": "EC-SRC-1",
                "status": "awaiting_source_score",
                "skill_flow": True,
                "attempts": [],
                "flags": [],
            }
            c_src = UF.compact(au_src)
            self.assertEqual(c_src["next"], UF.SKILL_SCORE_NEXT.format(aid="UFA-src1"))


if __name__ == "__main__":
    unittest.main()
