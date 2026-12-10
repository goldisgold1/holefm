"""READY Nov 30: holefm-supply-refill timed out every day (TimeoutStartSec=180): each card costs ~3 work-planning board reads
of ~16 s (1,878 tasks) and the run wanted 3 cards for clusters that, with the verticals switch on, need no supply (supply_need
'not_a_vertical', BIRTHGATE). The sent list was written only at the end, so a killed run kept nothing and tried again daily.
Now: (1) a cluster supply_need calls not_a_vertical gets no card, (2) each card's sent mark is saved at once."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import supply_refill as SR  # noqa: E402
import supply_need as SN  # noqa: E402


def src():
    row = lambda: {"live": True, "examples": [{"handle": "@a"}], "dna": {"hook": "h"}}
    return {"source_clusters": {"discovered": {"NC13": row(), "C9": row()}}, "source_supply": {"NC13": {"usable": 0}, "C9": {"usable": 1}},
            "stage_a_hold": {}, "workspace": {}}


class SupplyRefillTimeout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (SR.OWN, SN._not_vertical)
        SR.OWN = Path(self.tmp.name) / "supply_refill.json"

    def tearDown(self):
        SR.OWN, SN._not_vertical = self.saved
        self.tmp.cleanup()

    def test_no_card_for_a_cluster_that_is_not_a_vertical(self):
        SN._not_vertical = lambda k: str(k).upper() == "NC13"
        made = []
        out = SR.weekly_cards(src(), make_card=lambda o, t, d, k: made.append(k) or {"id": "x"}, week="2026-W49")
        self.assertEqual(["supply-C9-2026-W49"], made)
        self.assertEqual(["C9"], [r["cluster"] for r in out])

    def test_each_card_is_saved_at_once(self):
        SN._not_vertical = lambda k: False
        seen = []

        def make(o, t, d, k):
            if seen:   # the second card: the first one must already be on disk (a timeout kill keeps it)
                self.assertIn(seen[0], json.loads(SR.OWN.read_text())["sent"])
            seen.append(k)
            return {"id": "card-" + k}
        SR.weekly_cards(src(), make_card=make, week="2026-W49")
        self.assertEqual(2, len(seen))
        self.assertEqual(set(seen), set(json.loads(SR.OWN.read_text())["sent"]))

    def test_verticals_off_unchanged(self):
        SN._not_vertical = lambda k: False
        out = SR.weekly_cards(src(), make_card=lambda o, t, d, k: {"id": "x"}, week="2026-W49")
        self.assertEqual({"NC13", "C9"}, {r["cluster"] for r in out})


if __name__ == "__main__":
    unittest.main()
