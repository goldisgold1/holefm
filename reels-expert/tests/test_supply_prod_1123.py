"""supplyprod-1123 (Vincent Nov 23: "I thought we only have 2 production cluster??"): supply lines called every cluster that is
set up for scraping "Production" (C1, C2, C3, C5). Production = a cluster with a live Production Test (campaigns ofm_stage
production, not archived or failed). Today: C2 and C5. C1 runs a Stage A Test (in_test); C3 has none."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import supply_need as SN  # noqa: E402

CAMPS = {"campaigns": [
    {"id": "camp_0010", "ofm_stage": "stage_a", "strategy_cluster": "C1"},
    {"id": "camp_0015", "ofm_stage": "production", "strategy_cluster": "C2"},
    {"id": "camp_0016", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}},
    {"id": "camp_0009", "ofm_stage": "production", "strategy_cluster": "C3", "archived": True}]}
SUP = {"clusters": {k: {"production": True, "usable": 40, "in_use": 10} for k in ("C1", "C2", "C3", "C5")}}
OS = {"tests": [{"id": "camp_0010", "phase": "in_progress", "stage": "stage_a"}]}


class Prod(unittest.TestCase):
    def setUp(self):
        self.orig = SN._load
        files = {"source_supply.json": SUP, "campaigns.json": CAMPS, "system_tracker_os.json": OS}
        SN._load = lambda p, default=None: files.get(Path(p).name, default)

    def tearDown(self):
        SN._load = self.orig

    def test_only_live_production_tests_count(self):
        rows = SN.compute(datetime(2026, 11, 23, tzinfo=timezone.utc))
        rows = rows.get("clusters", rows)
        kinds = {k: rows[k]["kind"] for k in ("C1", "C2", "C3", "C5")}
        self.assertEqual(kinds, {"C1": "in_test", "C2": "production", "C3": "candidate", "C5": "production"})


if __name__ == "__main__":
    unittest.main()
