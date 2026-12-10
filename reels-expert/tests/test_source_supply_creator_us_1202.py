"""sourcing2-1202 H17-fix (second half): the source pick learns from our own results. Inside a vertical's usable sources, a
person's picks still head the list; then sources from creators whose Reels gave us 30%+ US share (measured on 3+ Reels with a US
read, core/source_yield.creator_us); then creators not measured yet; creators measured under 30% go last. Nothing is removed.
E12: talking-head (C5) sources have no bar of their own (same bar as every vertical, R-SOURCE-US). Stubs only; nothing live is
written."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import source_supply as SS  # noqa: E402

CUS = {"good": 41.0, "weak": 12.0}   # measured creators (3+ US reads); "new" is not measured


def lib_row(code, creator, cluster="C2"):
    return {"url": f"https://www.instagram.com/{creator}/reel/{code}/", "creator": "@" + creator, "normalized_cluster_id": cluster,
            "us_fit_score": 80}


class Order(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(SS, "person_picks", return_value={"P1": {"by": "Vincent"}}),
                  mock.patch.object(SS, "dead_codes", return_value=frozenset()),
                  mock.patch.object(SS, "_source_ok", return_value=True),
                  mock.patch.object(SS, "_resolver", return_value=lambda x: x)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_library_supply_order(self):
        lib = [lib_row("W1", "weak"), lib_row("N1", "new"), lib_row("G1", "good"), lib_row("P1", "weak"), lib_row("N2", "new")]
        out = SS.supply("C2", lib, "", 60, creator_us=CUS)
        self.assertEqual(out["usable_ids"], ["P1", "G1", "N1", "N2", "W1"])

    def test_bank_vertical_order(self):
        rows = [{"code": "W1", "creator": "weak", "posted": 5, "bars": True}, {"code": "G1", "creator": "good", "posted": 1, "bars": True},
                {"code": "N1", "creator": "new", "posted": 4, "bars": True}, {"code": "P1", "creator": "weak", "posted": 3, "bars": True}]
        out = SS.vertical_supply("V-1", rows, [], creator_us=CUS, dead=frozenset(), on_disk=lambda c: True)
        self.assertEqual(out["usable_ids"], ["P1", "G1", "N1", "W1"])

    def test_nothing_measured_keeps_the_old_order(self):
        lib = [lib_row("W1", "weak"), lib_row("N1", "new"), lib_row("G1", "good")]
        out = SS.supply("C2", lib, "", 60, creator_us={})
        self.assertEqual(out["usable_ids"], ["W1", "N1", "G1"])

    def test_a_broken_yield_read_never_stops_the_pick(self):
        with mock.patch.dict(sys.modules, {"source_yield": None}):
            SS._CUS = None
            self.assertEqual(SS._creator_us(), {})
        lib = [lib_row("W1", "weak"), lib_row("G1", "good")]
        with mock.patch.object(SS, "_creator_us", return_value={}):
            self.assertEqual(SS.supply("C2", lib, "", 60)["usable_ids"], ["W1", "G1"])


class TalkingHeadBar(unittest.TestCase):
    def test_c5_has_the_same_bar_as_every_vertical(self):
        """E12 / R-SOURCE-US: a talking-head source without a language read is judged on the same library score bar as C2."""
        with mock.patch.object(SS, "_analyst_rec", return_value=None):
            for score in (55, 60, 75):
                self.assertEqual(SS._source_ok("X", score, SS.US_MIN_BY_CLUSTER.get("C5", SS.DEFAULTS["us_fit_min"])),
                                 SS._source_ok("X", score, SS.US_MIN_BY_CLUSTER.get("C2", SS.DEFAULTS["us_fit_min"])))
        self.assertNotIn("C5", SS.US_MIN_BY_CLUSTER)


if __name__ == "__main__":
    unittest.main()
