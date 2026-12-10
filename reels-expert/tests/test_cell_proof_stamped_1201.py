"""fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 3: "ok"): a conquest cell takes proof only from tests stamped with that cell.
Measured Dec 1: 3 test results painted 15 cells; one desire pass marked every cell with that desire "attack for her".
A test's cell = its vertical (the battlefield row it sits on, resolved to a vertical on the closed list; the vertical's desire is the
cell's desire), its look (test_meta look_version, else her persona version's look pick, as our_proof already reads it) and its persona
group (test_meta persona_group). Missing any of the three = unstamped for the map: it counts nowhere.
 P1 an unstamped pass never gives proof to the cells of its desire
 P2 a stamped pass gives proof to its own cell only (same desire with another look or persona: none)
 P3 a stamped test on a cluster that is no vertical counts nowhere; the count of tests with no cell is kept
 P4 a Reel group never takes proof from an unstamped cluster result (market_scores reads group_proof)
 P5 conquest: no "attack for her" on a cell from an unstamped desire pass
 P6 a vertical list that cannot be read is on record (vertical_error), never silent; no test gets a cell then
Temp dirs and hooks only, never live state.
Usage: .venv/bin/python -m unittest tests.test_cell_proof_stamped_1201"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cell1201-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import our_proof as OP  # noqa: E402
import conquest as CQ  # noqa: E402

BANK = {"models": [{"id": "M1", "name": "Scarlett"}],
        "rows": [{"cluster": "C5", "name": "Direct address", "cells": {"M1": {"state": "main posting",
                                                                              "tests": [{"test": "camp_1", "result": "pass"}]}}},
                 {"cluster": "C2", "name": "Near-stranger", "cells": {"M1": {"state": "main posting",
                                                                             "tests": [{"test": "camp_2", "result": "pass"}]}}},
                 {"cluster": "C1", "name": "Everyday help", "cells": {"M1": {"state": "held here",
                                                                             "tests": [{"test": "camp_3", "result": "fail"}]}}}]}
META = {"camp_1": {"model": "M1"},                                                   # unstamped (as all 29 live tests on Dec 1)
        "camp_2": {"model": "M1", "look_version": "ML17", "persona_group": "MC13"},  # stamped with its cell
        "camp_3": {"model": "M1", "look_version": "ML17", "persona_group": "MC13"}}  # stamped, but C1 is no vertical
CLUSTER = {**{f"r{i}": "C5" for i in range(3)}, **{f"s{i}": "C2" for i in range(4)}}
VERT = {"C5": ("C5", "singled"), "C2": ("C2", "chosen")}


def build():
    (TMP / "desire_map.json").write_text(json.dumps({"desires": [
        {"key": "singled", "name": "Singled out", "members": ["r0", "r1", "r2"], "outlier_rate": 0.5, "trend": "unknown", "demand": 9},
        {"key": "chosen", "name": "Chosen", "members": ["s0", "s1", "s2", "s3"], "outlier_rate": 0.5, "trend": "unknown", "demand": 8}],
        "emerging": []}))
    (TMP / "market_space.json").write_text(json.dumps({
        "reel": {"groups": {"MR1": {"level": "fine", "status": "live", "members": ["r0", "r1", "r2"]},
                            "MR2": {"level": "fine", "status": "live", "members": ["s0", "s1", "s2", "s3"]}}},
        "look": {"groups": {"ML1": {"level": "fine", "status": "live", "members": ["ann"]},
                            "ML17": {"level": "fine", "status": "live", "members": ["bea", "cat"]}}},
        "creator": {"groups": {"MC13": {"level": "fine", "status": "live", "members": ["ann", "bea", "cat"]}}}}))
    OP.BANK_HOOK = lambda: BANK
    OP.CLUSTER_HOOK = lambda code: CLUSTER.get(code)
    OP.META_HOOK = lambda tid: dict(META.get(tid) or {"model": None})
    OP.MODELS_HOOK = lambda: {}
    OP.NOW_HOOK = lambda: "2026-12-01T12:00:00Z"
    OP.VERTICAL_HOOK = lambda cid: VERT.get(str(cid).upper())
    OP._CACHE.clear()
    return OP.build()


class CellProof(unittest.TestCase):
    def setUp(self):
        self.out = build()

    def test_p1_an_unstamped_pass_gives_no_cell_proof(self):
        for cell in (("ML1", "MC13", "singled"), ("ML17", "MC13", "singled"), (None, None, "singled")):
            self.assertIsNone(OP.cell_proof(cell), cell)

    def test_p2_a_stamped_pass_proves_its_own_cell_only(self):
        self.assertEqual(OP.cell_proof(("ML17", "MC13", "chosen")), {"Scarlett": {"tested": 1, "passed": 1, "failed": 0}})
        for cell in (("ML1", "MC13", "chosen"), ("ML17", None, "chosen"), ("ML17", "MC2", "chosen"), (None, "MC13", "chosen")):
            self.assertIsNone(OP.cell_proof(cell), cell)

    def test_p3_a_test_on_no_vertical_counts_nowhere(self):
        m = self.out["models"]["M1"]
        self.assertEqual(sorted(m["cells"]), ["ML17|MC13|chosen"])
        self.assertEqual(m["no_cell"], 2)        # camp_1 (unstamped) + camp_3 (no vertical)

    def test_p4_a_reel_group_takes_no_proof_from_an_unstamped_result(self):
        self.assertIsNone(OP.group_proof("MR1"))
        self.assertIsNone(OP.group_proof("singled"))

    def test_p5_conquest_gives_no_attack_for_her_from_an_unstamped_desire_pass(self):
        CQ.REELS_HOOK = lambda: {**{f"r{i}": {"creator": "ann", "views": 1000} for i in range(3)},
                                 **{f"s{i}": {"creator": "bea", "views": 1000} for i in range(3)},
                                 "s3": {"creator": "cat", "views": 1000}}   # two creators: not a thin cell
        CQ.CREATORS_HOOK = lambda: ["ann", "bea", "cat"]
        CQ.CAPACITY_HOOK = lambda: {}
        CQ.TARGETS_HOOK = lambda: {}
        CQ.NOW_HOOK = lambda: "2026-12-01T12:00:00Z"
        CQ.OUR_PROOF_HOOK = None
        cells = {(c["look"], c["persona"], c["desire"]): c for c in CQ.build()["cells"]}
        self.assertEqual(cells[("ML1", "MC13", "singled")]["verdict_for"], {}, cells[("ML1", "MC13", "singled")])
        self.assertEqual(cells[("ML17", "MC13", "chosen")]["verdict_for"], {"Scarlett": "attack"})

    def test_p6_an_unreadable_vertical_list_is_on_record_not_silent(self):
        import types
        saved, hook = sys.modules.get("cluster_bank"), OP.VERTICAL_HOOK
        sys.modules["cluster_bank"] = types.ModuleType("cluster_bank")   # no _resolver / load: the list cannot be read
        OP.VERTICAL_HOOK = None
        try:
            out = OP.build()
        finally:
            OP.VERTICAL_HOOK = hook
            if saved is None:
                sys.modules.pop("cluster_bank", None)
            else:
                sys.modules["cluster_bank"] = saved
        self.assertTrue(out.get("vertical_error"), out.keys())
        self.assertEqual(out["models"]["M1"]["cells"], {})


if __name__ == "__main__":
    unittest.main()
