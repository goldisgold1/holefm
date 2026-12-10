"""ap1128 Task 3.1: core/autopilot_scope.py, manual | shadow | auto per model and per stage.
 C1 nothing stored = exactly today: qualification, stage_a, review = auto; every other stage = manual
 C2 an unknown model or unknown stage is always manual (also when models.json is missing)
 C3 only Vincent sets a mode; anyone else raises PermissionError and nothing is written
 C4 auto only when autopilot_shadow.ready(model, stage) or an override reason is given; the reason is kept
 C5 a bad stored mode reads manual; a half-written file reads manual everywhere (never the auto defaults); kept aside on write
 C6 atomic writes; setting the same mode twice changes nothing; snapshot() reads only and never writes autopilot_effective.json
All paths are temp. AP1128_CORE (optional) puts a copy of core first (red proofs)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (os.environ.get("AP1128_CORE"), str(ROOT / "core")) if p]
import autopilot_scope as SC  # noqa: E402
import autopilot_shadow as SH  # noqa: E402

TODAY = {"qualification": "auto", "stage_a": "auto", "look": "manual", "profile": "manual", "production": "manual",
         "review": "auto", "sourcing": "manual", "scale": "manual"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        (self.state / "models.json").write_text(json.dumps({"models": {"M1": {"status": "live"}, "M2": {"status": "draft"}}}), encoding="utf-8")
        self.ps = [mock.patch.object(SC, "STATE", self.state), mock.patch.object(SH, "STATE", self.state)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        self.tmp.cleanup()

    def scope_file(self):
        return self.state / "autopilot_scope.json"


class C1Defaults(Base):
    def test_stages_exact(self):
        self.assertEqual(SC.STAGES, ("qualification", "stage_a", "look", "profile", "production", "review", "sourcing", "scale"))

    def test_defaults_are_today(self):
        for m in ("M1", "M2"):
            self.assertEqual({s: SC.mode_for(m, s) for s in SC.STAGES}, TODAY)
        self.assertFalse(self.scope_file().exists())

    def test_snapshot_defaults(self):
        snap = SC.snapshot()
        self.assertEqual({s: c["mode"] for s, c in snap["models"]["M1"].items()}, TODAY)
        self.assertTrue(all(c["source"] == "default" for c in snap["models"]["M1"].values()))
        self.assertEqual(snap["stages"], list(SC.STAGES))


class C2Unknown(Base):
    def test_unknown_model_or_stage_manual(self):
        self.assertEqual(SC.mode_for("M9", "qualification"), "manual")
        self.assertEqual(SC.mode_for(None, "review"), "manual")
        self.assertEqual(SC.mode_for("M1", "stage_b"), "manual")
        self.assertEqual(SC.mode_for("M1", None), "manual")

    def test_models_file_missing_all_manual(self):
        (self.state / "models.json").unlink()
        self.assertEqual({s: SC.mode_for("M1", s) for s in SC.STAGES}, {s: "manual" for s in SC.STAGES})

    def test_set_unknown_refused(self):
        with self.assertRaises(ValueError):
            SC.set_mode("M9", "look", "shadow", "Vincent")
        with self.assertRaises(ValueError):
            SC.set_mode("M1", "stage_b", "shadow", "Vincent")
        with self.assertRaises(ValueError):
            SC.set_mode("M1", "look", "on", "Vincent")
        self.assertFalse(self.scope_file().exists())


class C3Owner(Base):
    def test_only_vincent(self):
        for who in ("Elle", "dot", "vincent", None, ""):
            with self.assertRaises(PermissionError):
                SC.set_mode("M1", "look", "shadow", who)
        self.assertFalse(self.scope_file().exists())
        SC.set_mode("M1", "look", "shadow", "Vincent")
        self.assertEqual(SC.mode_for("M1", "look"), "shadow")
        self.assertEqual(SC.mode_for("M2", "look"), "manual")   # per model


class C4AutoNeedsShadow(Base):
    def test_auto_refused_without_shadow(self):
        with self.assertRaises(ValueError):
            SC.set_mode("M1", "look", "auto", "Vincent")
        self.assertEqual(SC.mode_for("M1", "look"), "manual")

    def test_auto_with_override_reason_recorded(self):
        SC.set_mode("M1", "look", "auto", "Vincent", override="Vincent: test it on Scarlett now")
        self.assertEqual(SC.mode_for("M1", "look"), "auto")
        cell = json.loads(self.scope_file().read_text())["models"]["M1"]["look"]
        self.assertEqual(cell["override"], "Vincent: test it on Scarlett now")
        self.assertEqual(SC.snapshot()["models"]["M1"]["look"]["override"], "Vincent: test it on Scarlett now")
        self.assertEqual(json.loads(self.scope_file().read_text())["log"][-1]["override"], "Vincent: test it on Scarlett now")

    def test_blank_override_is_no_override(self):
        with self.assertRaises(ValueError):
            SC.set_mode("M1", "look", "auto", "Vincent", override="   ")

    def test_auto_after_shadow_ready(self):
        t0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
        with mock.patch.object(SH, "_now", return_value=t0):
            for i in range(10):
                SH.record("M1", "look", "keep", "keep", {"i": i}, f"k{i}")
        with mock.patch.object(SH, "_now", return_value=t0 + timedelta(days=7, minutes=1)):
            SC.set_mode("M1", "look", "auto", "Vincent")
            self.assertEqual(SC.mode_for("M1", "look"), "auto")
        self.assertNotIn("override", json.loads(self.scope_file().read_text())["models"]["M1"]["look"])

    def test_back_to_default_auto_also_needs_shadow(self):
        SC.set_mode("M1", "qualification", "manual", "Vincent")
        with self.assertRaises(ValueError):
            SC.set_mode("M1", "qualification", "auto", "Vincent")
        self.assertEqual(SC.mode_for("M1", "qualification"), "manual")


class C5Broken(Base):
    def test_bad_mode_reads_manual(self):
        self.scope_file().write_text(json.dumps({"v": 1, "models": {"M1": {"look": {"mode": "AUTO"}, "qualification": "auto"}}}))
        self.assertEqual(SC.mode_for("M1", "look"), "manual")
        self.assertEqual(SC.mode_for("M1", "qualification"), "manual")
        self.assertEqual(SC.mode_for("M1", "review"), "auto")

    def test_half_written_reads_manual_everywhere(self):
        self.scope_file().write_text('{"v": 1, "models": {"M1": {"look": {"mo')
        self.assertEqual({s: SC.mode_for("M1", s) for s in SC.STAGES}, {s: "manual" for s in SC.STAGES})
        self.assertFalse(SC.snapshot()["readable"])
        SC.set_mode("M1", "look", "shadow", "Vincent")
        self.assertEqual(len(list(self.state.glob("autopilot_scope.json.broken-*"))), 1)
        self.assertEqual(SC.mode_for("M1", "look"), "shadow")


class C6Twice(Base):
    def test_same_twice_no_change(self):
        SC.set_mode("M1", "look", "shadow", "Vincent")
        before = self.scope_file().read_bytes()
        SC.set_mode("M1", "look", "shadow", "Vincent")
        self.assertEqual(self.scope_file().read_bytes(), before)
        self.assertEqual(len(json.loads(before)["log"]), 1)

    def test_snapshot_writes_nothing(self):
        names = sorted(p.name for p in self.state.iterdir())
        SC.snapshot()
        SC.mode_for("M1", "look")
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), names)
        self.assertFalse((self.state / "autopilot_effective.json").exists())


if __name__ == "__main__":
    unittest.main()
