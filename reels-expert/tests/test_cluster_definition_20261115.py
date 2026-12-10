"""New clusters must follow the cluster definition (Vincent 2026-11-15: "the clusters are following the cluster definitions or
it's free styling"). Before this, NC8-NC12 were made from keyword overlap of the Analyst's free-text pattern names, none had
its DNA saved, and the Analyst never saw the definition when naming a new pattern.
Rules:
  1. a no-fit source read must carry the Reel's DNA (situation + central_action), not only a pattern name;
  2. the Analyst's cards carry the cluster definition;
  3. discover() counts only Reels with DNA, and the new cluster keeps that DNA (scoring then uses it).
Run: python3 tests/test_cluster_definition_20261115.py"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import reel_observation as RO  # noqa: E402
import verticals as _BG_VT  # noqa: E402
import upstream_switches as _BG_US  # noqa: E402
# BIRTHGATE Nov 30: this suite tests the duplicate / format / lane mechanics of a birth and was written before the Nov 30 bind
# (R-CLUSTER-BIRTH gate + 5 / 3 floor and the format_level switch). It is pinned to the pre-bind mode here; the birth gate itself is proved in
# tests/test_verticals_1130 (V1-V15).
_BG_SAVED = (_BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on)


def setUpModule():   # BIRTHGATE: pinned only while THIS module's tests run (no leak into other suites in one process)
    _BG_VT.MODE_HOOK = lambda: None
    _BG_US.birth_bar = lambda default: tuple(default)
    _BG_US.on = lambda name, *a, **k: False if name == "format_level" else _BG_SAVED[2](name, *a, **k)


import source_video_fit as F  # noqa: E402

NOFIT = {"cluster_fit": {"C2": 20, "C5": 35}}
NP = {"key": "bed goodnight pov", "premise": "She gets into bed and says goodnight to the viewer"}
HS = {"situation": {"value": "In bed at night, facing the camera"}, "central_action": {"value": "Says goodnight to the viewer"}}


class SaveNeedsDNA(unittest.TestCase):
    def test_nofit_with_only_a_name_is_refused(self):
        with self.assertRaises(ValueError):
            RO.need_pattern(NOFIT, {"new_pattern": NP})

    def test_nofit_with_dna_passes(self):
        RO.need_pattern(NOFIT, {"new_pattern": NP, "hook_structure": HS})

    def test_nofit_with_plain_string_dna_passes(self):
        RO.need_pattern(NOFIT, {"new_pattern": NP, "hook_structure": {"situation": "In bed", "action": "Says goodnight"}})

    def test_a_fit_needs_nothing_extra(self):
        RO.need_pattern({"cluster_fit": {"C2": 72}}, {})


class CardsCarryDefinition(unittest.TestCase):
    def test_facts_card(self):
        with mock.patch.object(F, "facts_for", return_value={"what_happened": "x"}), \
             mock.patch.object(F, "_facts_text", return_value="ig:A facts"), \
             mock.patch.object(F, "judge_ids", return_value=["C2", "C5"]), \
             mock.patch.object(F, "clusters", return_value=[]), \
             mock.patch.object(F, "cluster_state", return_value={"discovered": {}, "merged": {}, "archived": {}}):
            txt = F.card_details([("A", "C2")], 1)
        self.assertIn("REPEATABLE REEL STRUCTURE", txt)
        self.assertIn("central_action", txt)

    def test_watch_card(self):
        with mock.patch.object(F, "judge_ids", return_value=["C2", "C5"]), \
             mock.patch.object(F, "cluster_state", return_value={"discovered": {}, "merged": {}, "archived": {}}):
            txt = F._card_details_watch([("A", "C2")], 1)
        self.assertIn("REPEATABLE REEL STRUCTURE", txt)


def rec(key, dna):
    return {"reader": F.READER, "status": "judged", "complete": True, "fits": {"C2": 10}, "judged_against": ["C2"],
            "new_pattern": {"key": key, "label": key, "premise": "p " + key}, "what_happened": "w", "dna": dna}


DNA_OK = {"situation": "In bed at night", "central_action": "Says goodnight to the viewer", "hook": "h", "trigger": "t",
          "viewer_question": "q", "payoff": "p"}


class DiscoverUsesDNA(unittest.TestCase):
    def run_discover(self, records):
        st = {"discovered": {}, "merged": {}, "archived": {}}
        queue = {"items": [{"content_id": f"ig:{c}", "handle": f"h{i}"} for i, c in enumerate(records)]}
        cat = []
        with mock.patch.object(F, "load", return_value={"records": records}), \
             mock.patch.object(F, "_read", return_value=queue), \
             mock.patch.object(F, "cluster_state", return_value=st), \
             mock.patch.object(F, "_dump"), mock.patch.object(F, "_log_cluster"), \
             mock.patch.object(F, "_board_note", return_value=None), mock.patch.object(F, "_flag_rejudge"), \
             mock.patch.object(F, "catalog_row", side_effect=lambda cid, dna=None, log=print: cat.append(dna)), \
             mock.patch.dict(sys.modules, {"cluster_merge": None}):
            made = F.discover(log=lambda *a: None)
        return made, st, cat

    def test_no_dna_no_cluster(self):
        made, st, _ = self.run_discover({c: rec("bed goodnight pov", {}) for c in "ABC"})
        self.assertEqual(made, [])

    def test_two_of_three_with_dna_is_not_enough(self):
        r = {c: rec("bed goodnight pov", DNA_OK) for c in "AB"}
        r["C"] = rec("bed goodnight pov", {})
        made, _, _ = self.run_discover(r)
        self.assertEqual(made, [])

    def test_with_dna_cluster_keeps_it(self):
        made, st, cat = self.run_discover({c: rec("bed goodnight pov", DNA_OK) for c in "ABC"})
        self.assertEqual(len(made), 1)
        cid = made[0]["id"]
        self.assertEqual(st["discovered"][cid]["dna"]["central_action"], DNA_OK["central_action"])
        self.assertEqual((cat[0] or {}).get("situation"), DNA_OK["situation"])



def tearDownModule():   # BIRTHGATE: give the pinned functions back (other suites in the same process see the live mode)
    _BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on = _BG_SAVED

if __name__ == "__main__":
    unittest.main(verbosity=2)
