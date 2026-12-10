"""ap1128 Q: market_workshop.autopilot_swap(model, to_version, by, why) - the executor of builder K's Look verdict.

It switches a model back to a look version Vincent ALREADY approved (a version he saved that did not fail for her), through the
look picker's own save path (plan_save -> plan_version -> _lookpick_checks with who = autopilot). It never saves a new look
(new looks are always Vincent's approval) and never touches face / body or her profile half: only the Reel look fields
(outfit, hair picture, hairstyle) of that version are copied back. Who and why are recorded on the new version entry.
Safe twice: a model already on that look is not saved again. Stubs only (models / persona_reads), no live state.
Run: .venv/bin/python -m unittest tests.test_autopilot_swap_1128
"""
import copy
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import market_workshop as MW  # noqa: E402


def F(w, h="", **kw):
    return {k: "" for k in MW.REEL_HALF + MW.PROFILE_HALF} | {"wardrobe": w, "hair_ref": h} | kw


def model():
    vers = [{"n": 1, "half": "first", "by": "Vincent", "fields": F("LK-aaaaaaaaaa", "LK-hhhhhhhhh1", hairstyle="long waves", bio="b1"),
             "read": {"verdict": "pass"}, "accounts": [{"profile_id": "ig_a", "from_day": "2026-11-01", "until_day": "2026-11-20"}]},
            {"n": 2, "half": "reel", "by": "Vincent", "fields": F("LK-bbbbbbbbbb", "LK-hhhhhhhhh2", bio="b1"), "read": {"verdict": "fail"},
             "accounts": [{"profile_id": "ig_a", "from_day": "2026-11-20", "until_day": None}]},
            {"n": 3, "half": "reel", "by": "existing", "fields": F("LK-cccccccccc", bio="b1"), "read": {"verdict": "pass"}, "accounts": []}]
    persona = F("LK-bbbbbbbbbb", "LK-hhhhhhhhh2", bio="her own bio now", job="nurse")
    return {"id": "M1", "name": "Scarlett", "face": {"face": "F1"},
            "workshop": {"persona": persona, "persona_versions": vers, "face": {"face": "her face", "body": "her body"}}}


class Swap(unittest.TestCase):
    def setUp(self):
        self.d = {"models": {"M1": model()}}
        self.saves = []
        mods = types.ModuleType("models")
        mods.PEOPLE = ("Vincent", "Elle")
        mods.load = lambda: copy.deepcopy(self.d)

        def save_model(mid, who, **f):
            self.saves.append((mid, who, copy.deepcopy(f)))
            self.d["models"][mid].update(copy.deepcopy(f))
            return "model " + mid
        mods.save_model = save_model
        prd = types.ModuleType("persona_reads")
        prd.with_reads = lambda mid, m: m
        self.mode = ["auto"]
        self.pick = [True]
        ctx = {"ig": ["ig_a"], "accounts": None, "money_guard": None, "position": None, "override_words": "", "modeled_after": None,
               "open_tests": set(), "blind": set(), "today": "2026-11-28", "model": "M1", "look_pick": None}
        self.p = [mock.patch.dict(sys.modules, {"models": mods, "persona_reads": prd}),
                  mock.patch.object(MW, "persona_ctx", lambda mid, body: dict(ctx)),
                  mock.patch.object(MW, "halves_on", lambda: True),
                  mock.patch.object(MW, "_look_arm", lambda: True),
                  mock.patch.object(MW, "_picks_look", lambda: self.pick[0]),
                  mock.patch.object(MW, "_look_mode", lambda mid: self.mode[0]),
                  mock.patch.object(MW, "_failed_versions", lambda mid: {"2"})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def refused(self, *a, **k):
        with self.assertRaises((PermissionError, ValueError)) as cm:
            MW.autopilot_swap(*a, **k)
        self.assertEqual([], self.saves, "nothing saved on a refusal")
        return str(cm.exception)

    def test_switches_back_to_an_approved_look(self):
        out = MW.autopilot_swap("M1", 1, by="autopilot", why="look test v2 failed (R-LOOK)")
        self.assertEqual(1, len(self.saves))
        mid, who, f = self.saves[0]
        p = f["workshop"]["persona"]
        self.assertEqual(("LK-aaaaaaaaaa", "LK-hhhhhhhhh1", "long waves"), (p["wardrobe"], p["hair_ref"], p["hairstyle"]))
        self.assertEqual(("her own bio now", "nurse"), (p["bio"], p["job"]), "her profile half and words are untouched")
        self.assertEqual({"face": "her face", "body": "her body"}, f["workshop"]["face"], "face and body never change")
        e = f["workshop"]["persona_versions"][-1]
        self.assertEqual((4, "autopilot", 1, "reel"), (e["n"], e["by"], e["swap_of"], e["half"]))
        self.assertEqual("autopilot", e.get("swap_by"))
        self.assertIn("R-LOOK", e.get("swap_why") or "")
        self.assertEqual(["hair_ref", "hairstyle", "wardrobe"], e["changed"])
        self.assertIn("version 1", str(out))

    def test_refuses_a_failed_version(self):
        self.assertIn("version 2", self.refused("M1", 2, by="autopilot"))

    def test_refuses_a_version_vincent_did_not_save(self):
        self.assertIn("version 3", self.refused("M1", 3, by="autopilot"))

    def test_refuses_an_unknown_version_or_model(self):
        self.refused("M1", 9, by="autopilot")
        self.refused("M9", 1, by="autopilot")

    def test_refuses_when_the_look_stage_is_not_auto(self):
        self.mode[0] = "manual"
        self.assertIn("auto", self.refused("M1", 1, by="autopilot"))

    def test_refuses_when_picks_look_is_off(self):
        self.pick[0] = False
        self.assertIn("picks_look", self.refused("M1", 1, by="autopilot"))

    def test_twice_is_one_save(self):
        MW.autopilot_swap("M1", 1, by="autopilot")
        out = MW.autopilot_swap("M1", 1, by="autopilot")
        self.assertEqual(1, len(self.saves))
        self.assertIn("already", str(out))


if __name__ == "__main__":
    unittest.main()
