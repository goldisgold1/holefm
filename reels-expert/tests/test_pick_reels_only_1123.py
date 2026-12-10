"""nc9-1123: approving a Reel cluster (NC9) for an account switched that account's open CAROUSEL Stage A test (camp_0023, CC5) to
NC9. A Reel pick only ever switches a Reel Stage A test; carousel tests (cluster CC*, or "Carousel" in the name) are never touched."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import tests_board as TB  # noqa: E402


class ReelsOnly(unittest.TestCase):
    def test_carousel_test_is_not_a_switch_target(self):
        car = {"id": "c", "profile_id": "p", "ofm_stage": "stage_a", "strategy_cluster": {"id": "CC5"}, "name": "@x · CC5 Short sets · Carousel Stage A"}
        reel = {"id": "r", "profile_id": "p", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}, "name": "@x · C3 · Stage A"}
        self.assertFalse(TB._is_reel_test(car))
        self.assertTrue(TB._is_reel_test(reel))
        self.assertFalse(TB._is_reel_test({**reel, "strategy_cluster": {"id": "C3"}, "name": "Carousel Stage A"}))


if __name__ == "__main__":
    unittest.main()
