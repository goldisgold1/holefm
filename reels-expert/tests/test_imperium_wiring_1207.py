"""Unit tests for DEV-04 Imperium wiring (Dec 7 2026).

Covers:
  1. core/imperium_loop.py (orchestration, file lock, 0600 preservation on CEO-only files)
  2. core/stimulus_dna.py wired into core/judge.py & core/doctor.py
  3. core/script_translator_gate.py wired into core/worker_prompt.py for gen_mode="prompt_only"
Zero network, zero paid API spend.
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import doctor
import imperium_loop
import judge


class TestImperiumLoop(unittest.TestCase):
    def test_loop_runs_offline_and_preserves_0600(self):
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            bt = sdir / "buyer_triggers.json"
            bt.write_text(json.dumps({"updated_at": "2026-12-07T00:00:00Z", "triggers": []}), encoding="utf-8")
            os.chmod(bt, 0o644)

            res = imperium_loop.run(state_dir=sdir, offline=True, timeout=2.0)
            self.assertTrue(res["ok"], res)
            self.assertFalse(res["skipped"])
            self.assertTrue((sdir / "premise_bank.json").exists())
            self.assertTrue((sdir / "winning_plasmids.json").exists())
            self.assertTrue((sdir / "desire_money.json").exists())
            self.assertTrue((sdir / "buyer_triggers.json").exists())

            dm_mode = (sdir / "desire_money.json").stat().st_mode & 0o777
            bt_mode = (sdir / "buyer_triggers.json").stat().st_mode & 0o777
            self.assertEqual(dm_mode, 0o600)
            self.assertEqual(bt_mode, 0o600)

    def test_loop_respects_file_lock(self):
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            lock_path = sdir / ".imperium_loop.lock"
            with lock_path.open("a+") as held:
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    res = imperium_loop.run(state_dir=sdir, offline=True, blocking_lock=False)
                    self.assertFalse(res["ok"])
                    self.assertTrue(res["skipped"])
                    self.assertEqual(res["reason"], "lock_busy")
                finally:
                    fcntl.flock(held.fileno(), fcntl.LOCK_UN)


class TestStimulusDnaJudgeDoctorWiring(unittest.TestCase):
    def test_judge_build_card_includes_stimulus_dna(self):
        camp = {
            "id": "camp_dna_1",
            "ofm_stage": "stage_a",
            "profile_id": "ig_test_1",
            "format": "talking",
            "desire": "personal_invite",
            "heuristics": ["H01", "H04", "H05"],
            "us_scene": "car_daylight",
            "outfit": "white_tank",
            "qualification_read": {
                "rows": [
                    {"published_at": "2026-12-06T12:00:00Z", "views": 5000, "reach": 4200, "us_pct": 25.0, "reel_url": "https://instagram.com/reel/ABC123/"}
                ],
                "decision": {"value": "V2", "by": "code", "at": "2026-12-07T00:00:00Z", "basis": "25% US"},
            },
            "version_history": [
                {"version": "V1", "us_pct": 32.0, "reach": 4000, "changed_axis": "baseline"},
                {"version": "V2", "us_pct": 25.0, "reach": 4200, "changed_axis": "outfit"},
            ],
        }
        card = judge.build_card(camp, camp["qualification_read"]["decision"], srcs={}, meta={"model": "M1"})
        self.assertIn("stimulus_dna", card)
        sdna = card["stimulus_dna"]
        self.assertTrue(sdna["genotype"]["dna_id"].startswith("DNA-"))
        self.assertTrue(sdna["genotype"]["valid_genotype"])
        self.assertNotIn("heuristics", sdna["genotype"]["genes"])
        self.assertEqual(sdna["modification"]["level"], "slight")  # 25/30 = 83.33% >= 80%
        self.assertTrue(sdna["regression"]["backtrack"])
        self.assertEqual(sdna["regression"]["revert_to"], "V1")
        self.assertEqual(sdna["regression"]["forbid_axis"], "outfit")

    def test_judge_classify_mutation_tiers(self):
        self.assertEqual(judge.classify_mutation(33.0, 30.0)["level"], "none_in_kpi")
        self.assertEqual(judge.classify_mutation(25.0, 30.0)["level"], "slight")
        self.assertEqual(judge.classify_mutation(18.0, 30.0)["level"], "moderate")
        self.assertEqual(judge.classify_mutation(10.0, 30.0)["level"], "complete")
        self.assertEqual(judge.classify_mutation(None, 30.0)["level"], "not_measured")

    def test_judge_stage_a_us_verdict_attaches_modification(self):
        res = judge.stage_a_us_verdict(24.0, ecs_count=6)
        self.assertIn("modification", res)
        self.assertEqual(res["modification"]["level"], "slight")

    def test_doctor_diagnose_stimulus_versions_and_causes(self):
        versions_reg = [
            {"version": "camp_1", "us_pct": 34.0, "reach": 3000, "changed_axis": "baseline"},
            {"version": "camp_2", "us_pct": 21.0, "reach": 3100, "changed_axis": "background"},
        ]
        diag = doctor.diagnose_stimulus_versions(
            versions_reg,
            fmt="talking",
            desire="sweet_gf_warmth",
            heuristics=["H01", "H03", "H05"],
            target=30.0,
        )
        self.assertTrue(diag["regression"]["backtrack"])
        self.assertEqual(diag["regression"]["revert_to"], "camp_1")
        self.assertEqual(diag["regression"]["forbid_axis"], "background")
        self.assertEqual(diag["modification"]["level"], "moderate")  # 21/30 = 70%
        self.assertIn("BACKTRACK", diag["action"])

        cards_doc = {
            "cards": {
                "camp_1": {
                    "test_id": "camp_1",
                    "account": "ig_acc_1",
                    "lane": "V-1",
                    "decided_at": "2026-12-05T00:00:00Z",
                    "numbers": {"us_pct": 35.0, "reach": 4000},
                    "changed_axis": "baseline",
                },
                "camp_2": {
                    "test_id": "camp_2",
                    "account": "ig_acc_1",
                    "lane": "V-1",
                    "decided_at": "2026-12-06T00:00:00Z",
                    "numbers": {"us_pct": 20.0, "reach": 4100},
                    "changed_axis": "hook_angle",
                },
            }
        }
        causes = doctor.stimulus_regression_causes(cards_doc, target_us=30.0)
        self.assertEqual(len(causes), 1)
        self.assertEqual(causes[0]["owner"], "Strategist")
        self.assertIn("camp_1", causes[0]["fix"])
        self.assertIn("hook_angle", causes[0]["fix"])

        cards_ok = {
            "cards": {
                "camp_1": {
                    "test_id": "camp_1",
                    "account": "ig_acc_2",
                    "lane": "C5",
                    "decided_at": "2026-12-05T00:00:00Z",
                    "numbers": {"us_pct": 26.0, "reach": 3000},
                },
                "camp_2": {
                    "test_id": "camp_2",
                    "account": "ig_acc_2",
                    "lane": "C5",
                    "decided_at": "2026-12-06T00:00:00Z",
                    "numbers": {"us_pct": 33.0, "reach": 3500},
                },
            }
        }
        self.assertEqual(doctor.stimulus_regression_causes(cards_ok, target_us=30.0), [])


class TestWorkerPromptTranslatorGateWiring(unittest.TestCase):
    def _wp(self):
        import worker_prompt as WP
        return WP

    def _valid_original_plan(self, *, heuristics=None, spoken=None) -> str:
        return json.dumps({
            "start_frame_t": 0.5,
            "action_clothing": [],
            "script_plan": {
                "format": "talking",
                "angle": "personal_invite",
                "spoken": spoken or "I almost didn't text you tonight, but sitting here in my car after errands made me wonder if you're still up.",
                "heuristics": heuristics if heuristics is not None else ["H01", "H04", "H05"],
            },
        })

    def test_prompt_only_valid_original_plan_passes(self):
        WP = self._wp()
        p, why = WP.plan_check(self._valid_original_plan(), gen_mode="prompt_only")
        self.assertIsNone(why)
        self.assertIsInstance(p, dict)

    def test_prompt_only_accepts_zero_heuristics_clean_script(self):
        WP = self._wp()
        p, why = WP.plan_check(self._valid_original_plan(heuristics=[]), gen_mode="prompt_only")
        self.assertIsNone(why)
        self.assertIsInstance(p, dict)

    def test_prompt_only_rejects_corny_signoff_anti_bot_realism(self):
        WP = self._wp()
        p, why = WP.plan_check(
            self._valid_original_plan(
                spoken="I almost didn't text you tonight, anyway bye.",
            ),
            gen_mode="prompt_only",
        )
        self.assertIsNone(p)
        self.assertIsNotNone(why)
        self.assertIn("script_translator_gate", why)

    def test_prompt_only_rejects_banned_cliche_slop(self):
        WP = self._wp()
        p, why = WP.plan_check(
            self._valid_original_plan(
                spoken="No cap, plot twist, let's be real my guy, stop scrolling right now.",
            ),
            gen_mode="prompt_only",
        )
        self.assertIsNone(p)
        self.assertIsNotNone(why)
        self.assertIn("script_translator_gate", why)
        self.assertIn("slop", why.lower())

    def test_source_mode_never_blocked_by_translator_gate(self):
        WP = self._wp()
        p, why = WP.plan_check(
            self._valid_original_plan(
                heuristics=["H01"],
                spoken="No cap, plot twist, let's be real.",
            ),
            gen_mode="source",
        )
        self.assertIsNone(why)
        self.assertIsInstance(p, dict)

    def test_worker_prompt_state_enforces_gate_in_prompt_only(self):
        WP = self._wp()
        orig_state, orig_store, orig_lock, orig_work = WP.STATE, WP.STORE, WP.LOCK, WP.WORK
        try:
            with tempfile.TemporaryDirectory() as td:
                t = Path(td)
                WP.STATE = t / "state"
                WP.STORE = WP.STATE / "worker_prompts.json"
                WP.LOCK = WP.STATE / ".worker_prompts.lock"
                WP.WORK = t / "work"
                WP.STATE.mkdir(parents=True, exist_ok=True)
                out_dir = WP.WORK / "JOB1" / "output"
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "plan.EC-9.json").write_text(
                    self._valid_original_plan(spoken="No cap, plot twist, let's be real my guy, anyway bye."),
                    encoding="utf-8",
                )
                st = WP.state("JOB1", "EC-9", "video", bc={"id": "BC01", "name": "Scarlett", "hair": "blonde"}, gen_mode="prompt_only")
                self.assertEqual(st["status"], "no_plan")
                self.assertIn("script_translator_gate", st["why"])
        finally:
            WP.STATE, WP.STORE, WP.LOCK, WP.WORK = orig_state, orig_store, orig_lock, orig_work


if __name__ == "__main__":
    unittest.main()
