"""ap1129 D4 item 2 (Vincent Nov 29: "a new model starts on auto"): core/autopilot_scope.py.

Rules (each broken once on the code before the change, see /root/ap1129/D4/red_scope.txt):
 N1 a model added after the decision, with nothing stored, reads auto at every stage except scale
 N2 scale stays manual for a new model (standing owner rule)
 N3 the models on record before the decision (Scarlett M1, Vivian M2) keep exactly today's modes (nothing stored for them)
 N4 a stored cell still wins for a new model (Vincent sets it manual: manual); an unknown model is manual; a broken scope file
    reads manual for the new model too (never the auto defaults)
All paths are temp; nothing live is read or written."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import autopilot_scope as SC  # noqa: E402
import autopilot_shadow as SH  # noqa: E402

TODAY = {"qualification": "auto", "stage_a": "auto", "look": "manual", "profile": "manual", "production": "manual",
         "review": "auto", "sourcing": "manual", "scale": "manual"}
NEW = {s: ("manual" if s == "scale" else "auto") for s in TODAY}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        (self.state / "models.json").write_text(json.dumps({"models": {"M1": {"status": "live"}, "M2": {"status": "draft"},
                                                                       "M3": {"status": "draft", "created": "2026-11-30T10:00:00Z"}}}))
        self.ps = [mock.patch.object(SC, "STATE", self.state), mock.patch.object(SH, "STATE", self.state)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        self.tmp.cleanup()

    def modes(self, m):
        return {s: SC.mode_for(m, s) for s in SC.STAGES}


class NewModel(Base):
    def test_n1_n2_new_model_auto_but_scale(self):
        self.assertEqual(self.modes("M3"), NEW)

    def test_n3_existing_models_unchanged(self):
        self.assertEqual(self.modes("M1"), TODAY)
        self.assertEqual(self.modes("M2"), TODAY)
        snap = SC.snapshot()["models"]
        self.assertEqual({s: c["mode"] for s, c in snap["M1"].items()}, TODAY)
        self.assertEqual({s: c["mode"] for s, c in snap["M3"].items()}, NEW)
        self.assertTrue(all(c["source"] == "default" for c in snap["M3"].values()))
        self.assertFalse((self.state / "autopilot_scope.json").exists(), "reading writes nothing")

    def test_n4_stored_wins_unknown_and_broken_manual(self):
        SC.set_mode("M3", "look", "manual", "Vincent")
        self.assertEqual(SC.mode_for("M3", "look"), "manual")
        self.assertEqual(SC.mode_for("M3", "profile"), "auto")
        self.assertEqual(SC.mode_for("M9", "look"), "manual")
        (self.state / "autopilot_scope.json").write_text('{"models": {"M3": {"look": ', encoding="utf-8")
        self.assertEqual(self.modes("M3"), {s: "manual" for s in SC.STAGES})


if __name__ == "__main__":
    unittest.main(verbosity=2)
