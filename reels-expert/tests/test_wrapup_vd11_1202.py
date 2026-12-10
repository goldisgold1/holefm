"""wrapup-1202 C-VD11: R-FIX-SIZE says a full USR repair changes the outfit and adds obvious US cues in the EXISTING background; the
background itself is never swapped (Vincent Nov 25, owner answer 8). The repair draft must declare exactly that, and usr_frame must
read the draft by its contract (US cues + outfit = full, US cues alone = the cue repair)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import fix_size as FS  # noqa: E402
import next_test as NT  # noqa: E402
import usr_frame as UF  # noqa: E402

TEST = {"id": "camp_9", "profile_id": "acct", "ofm_stage": "stage_a", "test_design": {"rvs_per_ec": 2, "reels": 6}}


def draft(kind="usr_repair"):
    return NT.repair_draft(TEST, kind, ecs={"EC-2", "EC-1", "EC-3"}, cluster="c1")


class RecipeOn(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: True)
        p.start()
        self.addCleanup(p.stop)

    def test_full_repair_never_lists_the_background_as_changed(self):
        for kind in ("usr_repair", "production_usr_repair"):
            d = draft(kind)
            self.assertEqual(d["declaration"]["changed"], ["outfit", "us_cues"], kind)
            for rv in d["rvs"]:
                self.assertNotIn("setting_background", rv["change"], kind)
                self.assertIn("setting_background", rv["keep"], kind)
                self.assertIn("presentation", rv["keep"], kind)
                for f in ("language_voice", "music", "cta", "hook"):
                    self.assertIn(f, rv["keep"])
            self.assertIn("never swapped", d["job"]["args"]["brief_text"])
            self.assertEqual(len(d["rvs"]), 6)

    def test_us_package_suggestion_and_production_proposal_follow_the_rule(self):
        with mock.patch.dict(sys.modules, {"usr_evidence": None}):   # no library: the fields to choose
            s = NT.us_package_suggestion("c1")
        self.assertEqual(s["change"], ["outfit", "us_cues"])
        self.assertIn("never swapped", s["source"])
        self.assertEqual(NT.usr_repair_fields(), ["outfit", "us_cues"])

    def test_pvr_repair_is_untouched(self):
        d = draft("pvr_repair")
        self.assertEqual(d["declaration"]["changed"], NT.CURIOSITY_FIELDS)


class RecipeOff(unittest.TestCase):
    def test_old_package_while_the_recipe_is_off(self):
        with mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: False):
            d = draft()
        self.assertEqual(d["declaration"]["changed"], ["outfit", "setting_background", "presentation"])
        self.assertNotIn("never swapped", d["job"]["args"]["brief_text"])
        self.assertEqual(d["rvs"][0]["change"]["outfit"], "owner to choose")

    def test_unreadable_switch_reads_as_off(self):
        with mock.patch.dict(sys.modules, {"upstream_switches": None}):
            self.assertFalse(NT.repair_recipe_v2())


class UsrFrameReadsTheDraft(unittest.TestCase):
    """usr_frame._repair_plan: the size it reads from a repair Test's stored draft (autoloop stores rvs/declaration/job only)."""

    def plan(self, d, fix_size=None):
        with tempfile.TemporaryDirectory() as tmp:
            camp = Path(tmp) / "campaigns.json"
            row = {"id": "camp_r", "auto_repair_draft": {k: d.get(k) for k in ("rvs", "declaration", "job")}}
            if fix_size:
                row["fix_size"] = fix_size
            camp.write_text(json.dumps({"campaigns": [row]}), encoding="utf-8")
            with mock.patch.object(UF, "CAMPAIGNS", camp):
                return UF._repair_plan({"test_id": "camp_r"}, {"stage": "usr_repair"})

    def test_full_repair_with_the_rule_recipe_is_full(self):
        with mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: True):
            d = draft()
        p = self.plan(d)
        self.assertEqual(p, {"size": "full"})
        self.assertEqual(UF.repair_route(p, True), "outfit_cues")   # a rated outfit + obvious cues, background kept

    def test_cue_repair_draft_stays_a_cue_repair(self):
        with mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: True):
            d = FS.one_part_draft(draft(), "setting_background")
        p = self.plan(d)
        self.assertEqual(p["size"], "one_part")
        self.assertEqual(p["family"], "background")
        self.assertEqual(UF.repair_route(p, True), "more_cues")   # R-FIX-SIZE 24-29.9%: scene and outfit stay, one more cue

    def test_old_full_package_is_still_full(self):
        with mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: False):
            d = draft()
        self.assertEqual(self.plan(d), {"size": "full"})

    def test_old_single_part_still_one_part(self):
        d = {"rvs": [{"ec_id": "EC-1", "change": {"outfit": "x"}}], "declaration": {}, "job": {}}
        p = self.plan(d)
        self.assertEqual((p["size"], p["family"]), ("one_part", "outfit"))

    def test_not_a_repair_card(self):
        self.assertIsNone(UF._repair_plan({"test_id": "x"}, {"stage": "stage_a"}))


if __name__ == "__main__":
    unittest.main()
