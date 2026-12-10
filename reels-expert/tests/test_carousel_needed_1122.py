"""COO HUD plan Task 16 (Nov 22): Sourcing -> Carousels "needed" counter per cluster.

The week's need (carousel_sourcing.runway()["need"]) is split over Elle's confirmed carousel clusters so the counters always sum
to it: each confirmed cluster's share of the week's target minus what it already has (queued with the Analyst, passed, or made
this week); proposed clusters show need None. Pure: stub store, stub clusters, stub runway."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import carousel_sourcing as CSG  # noqa: E402

NOW = datetime(2026, 11, 22, 4, 0, tzinfo=timezone.utc)
CLUSTERS = {"CC1": {"name": "Selfie dumps", "format": "selfie_dumps", "status": "proposed"},
            "CC2": {"name": "Mirror selfies", "format": "mirror_selfies", "status": "proposed"},
            "CC3": {"name": "Photo dumps", "format": "photo_dumps", "status": "proposed"},
            "CC4": {"name": "Multi-photo dumps (4-7 slides)", "format": "multi_photo_dumps", "status": "confirmed"},
            "CC5": {"name": "Short sets (2-3 slides)", "format": "short_sets", "status": "confirmed"},
            "CC6": {"name": "Single photo posts", "format": "single_photo", "status": "confirmed"}}


def rw(need, target=6):
    return {"need": need, "target": target, "week_of": "2026-11-23", "week": "next week", "made": 0}


class Needed(unittest.TestCase):
    def test_nov22_splits_six_over_three(self):
        rows = CSG.needed_by_cluster(NOW, store={"items": {}}, clusters=CLUSTERS, rw=rw(6))
        conf = [r for r in rows if r["state"] == "confirmed"]
        self.assertEqual([(r["cluster"], r["need"]) for r in conf], [("CC4", 2), ("CC5", 2), ("CC6", 2)])
        self.assertEqual(sum(r["need"] for r in conf), 6)
        self.assertEqual(conf[0]["name"], "Multi-photo dumps (4-7 slides)")
        self.assertEqual({(r["queued"], r["made"]) for r in conf}, {(0, 0)})

    def test_proposed_cluster_need_none(self):
        rows = CSG.needed_by_cluster(NOW, store={"items": {}}, clusters=CLUSTERS, rw=rw(6))
        prop = [r for r in rows if r["state"] == "proposed"]
        self.assertEqual([r["cluster"] for r in prop], ["CC1", "CC2", "CC3"])
        self.assertTrue(all(r["need"] is None for r in prop))
        self.assertEqual([r["cluster"] for r in rows][:3], ["CC4", "CC5", "CC6"])   # confirmed first

    def test_cluster_at_its_share_shows_zero(self):
        items = {"a": {"status": "queued", "cluster": "CC4"}, "b": {"status": "queued", "cluster": "CC4"}}
        rows = CSG.needed_by_cluster(NOW, store={"items": items}, clusters=CLUSTERS, rw=rw(4))
        got = {r["cluster"]: (r["queued"], r["need"]) for r in rows if r["state"] == "confirmed"}
        self.assertEqual(got, {"CC4": (2, 0), "CC5": (0, 2), "CC6": (0, 2)})

    def test_sum_always_equals_runway_need(self):
        items = {"a": {"status": "queued", "cluster": "CC5"}, "c": {"status": "cancelled", "cluster": "CC6"}}
        for need in range(0, 10):
            for target in (0, 3, 6, 9):
                rows = CSG.needed_by_cluster(NOW, store={"items": items}, clusters=CLUSTERS, rw=rw(need, target))
                self.assertEqual(sum(r["need"] or 0 for r in rows), need, (need, target))
                self.assertTrue(all(r["need"] is None or r["need"] >= 0 for r in rows))

    def test_no_confirmed_cluster_all_none(self):
        only_prop = {k: v for k, v in CLUSTERS.items() if v["status"] == "proposed"}
        rows = CSG.needed_by_cluster(NOW, store={"items": {}}, clusters=only_prop, rw=rw(6))
        self.assertTrue(all(r["need"] is None for r in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)
