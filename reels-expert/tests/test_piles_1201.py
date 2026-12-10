"""piles-1201 (Vincent Dec 1 2026, "lets finish the stuff"; R-CLUSTER-BIRTH target 80): a whole open pile (format x desire cell) is
checked by the birth gate, not only its small fingerprint groups. A pile that passes the test minimum (R-CLUSTER-BIRTH as written) becomes ONE
proposal for Vincent (only he adds a vertical). Pure: temp state dir, inputs stubbed."""
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import verticals as V  # noqa: E402

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def vol(gate, good):
    return {"all": 90, "usable": 30, "creators": 9, "creators_all": 9, "weeks": [5, 5, 5, 5], "test_gate": gate,
            "test_miss": [] if gate else ["needs 4+ new sources a week"], "good": good, "good_target": 80}


class Piles(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p = [mock.patch.object(V, "mode", lambda: "verticals"), mock.patch.object(V, "verticals", lambda: {}),
                  mock.patch.object(V, "assign", lambda lab, code=None, vlist=None: lab["cell"])]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def labels(self):
        d = {f"A{i}": {"cell": "open:talking|raw"} for i in range(5)}
        d.update({f"B{i}": {"cell": "open:skit|tease"} for i in range(3)})
        d["C0"] = {"cell": "VERT1"}
        d["E0"] = {"error": "Gemini 402"}
        return d

    def inp(self):
        return {"reels": {c: {"creator": "@u" + c} for c in self.labels()}}

    def test_a_pile_that_passes_the_minimum_is_proposed_once(self):
        with mock.patch.object(V, "volume", lambda codes, inp, now, extra_rows=None: vol(True, True)):
            out = V.sweep_piles(self.labels(), self.inp(), NOW, state_dir=self.dir)
            V.sweep_piles(self.labels(), self.inp(), NOW, state_dir=self.dir)
        d = V.load(self.dir)
        self.assertEqual(sorted(d["proposals"]), ["skit|tease", "talking|raw"])
        self.assertEqual(sum(1 for x in d["log"] if x.get("kind") == "proposal"), 2)
        self.assertIn("pile:talking|raw", d["watching"])
        self.assertEqual(d["watching"]["pile:talking|raw"]["reels"], 5)
        self.assertEqual(out["piles"], 2)

    def test_under_the_minimum_is_watched_not_proposed(self):
        with mock.patch.object(V, "volume", lambda codes, inp, now, extra_rows=None: vol(False, True)):
            V.sweep_piles(self.labels(), self.inp(), NOW, state_dir=self.dir)
        self.assertEqual(V.load(self.dir)["proposals"], {})

    def test_off_when_verticals_mode_is_off(self):
        with mock.patch.object(V, "mode", lambda: None):
            self.assertEqual(V.sweep_piles(self.labels(), self.inp(), NOW, state_dir=self.dir), {"off": True})


if __name__ == "__main__":
    unittest.main()
