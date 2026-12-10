"""Unit tests for core/maker_lessons.py and its job_draft / worker_prompt wiring."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))


class TestMakerLessons(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(prefix="maker-lessons-")
        self.state = Path(self.td.name) / "state"
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "playbooks").mkdir(parents=True, exist_ok=True)
        self._env = mock.patch.dict(os.environ, {"MAKER_LESSONS_STATE_DIR": str(self.state)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.td.cleanup()

    def _seed_sources(self):
        # 1) reel_verdicts.jsonl: 2 PASS, 2 FAIL (SOURCE, AUDIO, FACE)
        verdicts = [
            {"at": "2026-12-03T06:44:39Z", "item": "rk-05.mp4", "verdict": "FAIL",
             "lines": ["SOURCE", "AUDIO"], "saw": "Removed man speaking and used AI voice."},
            {"at": "2026-12-03T07:00:00Z", "item": "rk-06.mp4", "verdict": "FAIL",
             "lines": ["FACE"], "saw": "Face drifts from Scarlett at 4-6s."},
            {"at": "2026-12-03T08:00:00Z", "item": "rk-07.mp4", "verdict": "PASS",
             "lines": [], "saw": "All good."},
            {"at": "2026-12-03T08:10:00Z", "item": "rk-08.mp4", "verdict": "PASS",
             "lines": [], "saw": "All good."},
        ]
        (self.state / "reel_verdicts.jsonl").write_text(
            "\n".join(json.dumps(v) for v in verdicts) + "\n", encoding="utf-8"
        )
        # 2) review_log.jsonl: 2 approve, 2 reject (first_frame), 1 sendback (background)
        reviews = [
            {"at": "2026-11-28T13:33:50Z", "person": "Elle", "action": "reject", "ec_id": "EC19",
             "reasons": ["first_frame"], "reason_labels": ["First frame mismatch"], "note": "Wrong opening frame"},
            {"at": "2026-11-28T14:00:00Z", "person": "Elle", "action": "reject", "ec_id": "EC20",
             "reasons": ["first_frame"], "reason_labels": ["First frame mismatch"], "note": "Late beat chosen"},
            {"at": "2026-11-29T10:00:00Z", "person": "Elle", "action": "sendback", "ec_id": "EC32",
             "reasons": ["background"], "reason_labels": ["Background warped"], "note": "Wall melted"},
            {"at": "2026-12-01T10:00:00Z", "person": "Elle", "action": "approve", "ec_id": "EC40"},
            {"at": "2026-12-02T10:00:00Z", "person": "Vincent", "action": "approve", "ec_id": "EC41"},
        ]
        (self.state / "review_log.jsonl").write_text(
            "\n".join(json.dumps(r) for r in reviews) + "\n", encoding="utf-8"
        )
        # 3) prepub_transcript.json: 2 match, 1 drift, 1 speech_missing
        prepub = {
            "schema": 1,
            "by_output": {
                "/media/a.mp4": {"ec_id": "EC1", "verdict": "match", "similarity": 0.98, "at": "2026-12-01T00:00:00Z"},
                "/media/b.mp4": {"ec_id": "EC2", "verdict": "match", "similarity": 0.95, "at": "2026-12-01T00:00:00Z"},
                "/media/c.mp4": {"ec_id": "EC13", "verdict": "drift", "similarity": 0.84, "at": "2026-12-02T00:00:00Z",
                                 "changes": [{"op": "replace", "src": "never go back", "rv": "always go back"}]},
                "/media/d.mp4": {"ec_id": "EC14", "verdict": "speech_missing", "similarity": 0.0, "at": "2026-12-02T01:00:00Z"},
            },
        }
        (self.state / "prepub_transcript.json").write_text(json.dumps(prepub), encoding="utf-8")

    def test_build_writes_json_and_md_with_kpis_and_cap_10(self):
        import maker_lessons as ML
        self._seed_sources()
        doc = ML.build(state_dir=self.state)
        self.assertEqual(doc["version"], "v1")
        self.assertTrue(doc["updated_at"])
        self.assertIsNotNone(doc["first_try_pass_rate"])
        self.assertIsNotNone(doc["redo_rate"])
        self.assertAlmostEqual(doc["word_drift_rate"], 0.5, places=3)
        self.assertGreaterEqual(len(doc["rules"]), 3)
        self.assertLessEqual(len(doc["rules"]), 10)
        for r in doc["rules"]:
            self.assertIn("do", r)
            self.assertIn("dont", r)
            self.assertIn("example", r)
            self.assertTrue(r["example"])

        jp = self.state / "maker_lessons.json"
        mp = self.state / "playbooks" / "maker_lessons.md"
        self.assertTrue(jp.is_file())
        self.assertTrue(mp.is_file())
        md = mp.read_text(encoding="utf-8")
        self.assertIn("v1", md)
        self.assertIn("word_drift_rate", md)
        self.assertIn("Do:", md)
        self.assertIn("Don't:", md)

    def test_version_increments_only_when_rules_change(self):
        import maker_lessons as ML
        self._seed_sources()
        d1 = ML.build(state_dir=self.state)
        self.assertEqual(d1["version"], "v1")
        # Rebuild with same inputs -> stays v1
        d2 = ML.build(state_dir=self.state)
        self.assertEqual(d2["version"], "v1")
        # Add a new failure cause -> bumps to v2
        with open(self.state / "reel_verdicts.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "at": "2026-12-03T09:00:00Z", "item": "rk-99.mp4", "verdict": "FAIL",
                "lines": ["CAPTIONS"], "saw": "Double baked captions on frame 2."
            }) + "\n")
        d3 = ML.build(state_dir=self.state)
        self.assertEqual(d3["version"], "v2")

    def test_cap_at_10_rules(self):
        import maker_lessons as ML
        rows = []
        for i in range(15):
            rows.append({
                "at": "2026-12-03T06:00:00Z", "item": f"rk-{i}.mp4", "verdict": "FAIL",
                "lines": [f"CAUSE_{i}"], "saw": f"Example failure {i}"
            })
        (self.state / "reel_verdicts.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
        )
        doc = ML.build(state_dir=self.state)
        self.assertEqual(len(doc["rules"]), 10)

    def test_job_draft_brief_includes_lessons_version(self):
        import maker_lessons as ML
        import job_draft as JD
        self._seed_sources()
        ML.build(state_dir=self.state)
        brief = JD._brief("C5 · Hook", {"code": "ABC123", "duration_s": 10.5}, JD.WAN, "Scarlett", "EC01")
        self.assertIn("state/playbooks/maker_lessons.md", brief)
        self.assertIn("lessons_version=v1", brief)

    def test_worker_prompt_tags_run_with_lessons_version(self):
        import maker_lessons as ML
        import worker_prompt as WP
        self._seed_sources()
        ML.build(state_dir=self.state)
        wp_state = Path(self.td.name) / "wp_state"
        wp_work = Path(self.td.name) / "wp_work"
        wp_state.mkdir()
        out_dir = wp_work / "job-20261203-test" / "output"
        out_dir.mkdir(parents=True)
        (out_dir / "plan.EC01.json").write_text(json.dumps({
            "beats": ["opening"], "start_frame_t": 0.5, "action_clothing": "pink top"
        }), encoding="utf-8")
        with mock.patch.object(WP, "STATE", wp_state), \
             mock.patch.object(WP, "STORE", wp_state / "worker_prompts.json"), \
             mock.patch.object(WP, "LOCK", wp_state / ".worker_prompts.lock"), \
             mock.patch.object(WP, "WORK", wp_work):
            d = WP.load()
            WP._ingest(d, "job-20261203-test|EC01", "job-20261203-test", "EC01")
            r = WP._reel(d, "job-20261203-test|EC01")
            self.assertEqual(r.get("lessons_version"), "v1")


if __name__ == "__main__":
    unittest.main()
