"""AUDIT_ENG fix 5 (Nov 30): the Production verdict can also read profile visits from the test's own rows (where the Analyst's
phone reads are saved), behind the setting upstream.json settings.prod_visits_from_test_rows (absent = OFF = as before).

 P1 setting off: no phone_metrics read -> visits None, row exactly as before (no new keys)
 P2 join on: the test row's visits are used when its read age (lock age) is inside the rule's 72-96 h
 P3 join on: a test row read outside the read age is not used (None, with why)
 P4 join on: a phone_metrics read at the read age still wins
 P5 the setting is off when absent
No live files: autoloop._load is pointed at in-memory fixtures.
"""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import autoloop as AL  # noqa: E402

TH = {"wait_h": 72, "max_h": 96, "window": 1, "line": 0.025}
POSTS = {"posts": [{"status": "published", "test_id": "T", "published_at": "2026-11-01T00:00:00Z", "post_url": "https://www.instagram.com/reel/AAA/",
                    "zernio_post_id": "z1", "profile_id": "P"}]}
ZR = {"P": {"z1": {"reads": {"r1": {"age_at_read_h": 80, "reach": 1000}}}}}


def test_rec(lock="2026-11-04T08:00:00Z"):
    return {"id": "T", "profile_id": "P", "qualification_read": {"rows": [
        {"reel_url": "https://www.instagram.com/reel/AAA/", "profile_visits": 30, "published_at": "2026-11-01T00:00:00Z", "locked_at": lock}]}}


class Join(unittest.TestCase):
    def setUp(self):
        self._load = AL._load
        self.files = {"reel_posts.json": POSTS, "zernio_reel_reads.json": ZR, "phone_metrics.json": {"days": {}}, "upstream.json": {}}
        AL._load = lambda path, default: copy.deepcopy(self.files.get(Path(path).name, default))

    def tearDown(self):
        AL._load = self._load

    def test_p1_off_as_before(self):
        self.assertEqual(AL._prod_reels(test_rec(), TH), [{"code": "AAA", "reach": 1000, "profile_visits": None}])

    def test_p2_on_row_used(self):
        r = AL._prod_reels(test_rec(), TH, rows_join=True)[0]
        self.assertEqual(r["profile_visits"], 30)
        self.assertIn("test row", r["visits_from"])

    def test_p3_on_outside_age(self):
        r = AL._prod_reels(test_rec("2026-11-06T08:00:00Z"), TH, rows_join=True)[0]
        self.assertIsNone(r["profile_visits"])
        self.assertIn("outside", r["visits_from"])

    def test_p4_phone_wins(self):
        self.files["phone_metrics.json"] = {"days": {"2026-11-04": {"P": {"reels": {"AAA": {"reads": [
            {"read_at": "2026-11-04T06:00:00Z", "profile_visits": 44}]}}}}}}
        r = AL._prod_reels(test_rec(), TH, rows_join=True)[0]
        self.assertEqual((r["profile_visits"], r["visits_from"]), (44, "phone_metrics"))

    def test_p5_setting_default_off(self):
        self.assertFalse(AL.prod_rows_join_on())
        self.files["upstream.json"] = {"settings": {"prod_visits_from_test_rows": True}}
        self.assertTrue(AL.prod_rows_join_on())


if __name__ == "__main__":
    unittest.main()
