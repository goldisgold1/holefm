"""Imported published posts (core/imported_posts.py): exact Zernio matching, idempotent upsert, manual vs provider metrics."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import imported_posts as IP  # noqa: E402

ACC, PID = "6ac0704905b4c2dc2d964e85", "ig_zernio_6ac0704905b4c2dc2d964e85"
FEED = {"account_id": ACC, "handle": "scarlett.rose.i", "updated_at": "2026-10-18T16:12:44",
        "reels": [{"id": "6ac28081c18dd08ca646bfa0", "late_post_id": "6ac07c58ada6f424efc98cb2", "platform_post_id": "17967927881964717",
                   "url": "https://www.instagram.com/reel/DeFBIHdAPe2/", "published_at": "2026-10-04T16:03:15.000Z", "sync_status": "synced",
                   "error": None, "metrics": {"views": 288, "reach": 217, "profileViews": 0}}]}
GOOD = {"instagram_url": "https://www.instagram.com/reel/DeFBIHdAPe2/", "provider_account_id": ACC,
        "provider_post_id": "6ac07c58ada6f424efc98cb2", "status": "live", "metrics": {"usr_pct": 31.3, "views": 615},
        "source": "owner-reported Instagram insights (via Scarlett)", "measured_at": "2026-10-19T09:00:00Z"}


class Imported(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (IP.STORE, IP.LOCK, IP.S.get_my_reels, IP._profile_for)
        IP.STORE, IP.LOCK = self.tmp / "imported_posts.json", self.tmp / ".lock"
        IP.S.get_my_reels = lambda pid: FEED if pid == PID else {}
        IP._profile_for = lambda acc: PID if acc == ACC else None

    def tearDown(self):
        IP.STORE, IP.LOCK, IP.S.get_my_reels, IP._profile_for = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exact_match_saves_ids_status_and_keeps_metrics_apart(self):
        r = IP.upsert(GOOD, actor="Scarlett")["record"]
        self.assertEqual((r["zernio_feed_id"], r["platform_post_id"], r["status"]["value"]), ("6ac28081c18dd08ca646bfa0", "17967927881964717", "live"))
        self.assertEqual(r["manual"]["usr_pct"]["value"], 31.3)
        self.assertEqual(r["manual"]["views"]["value"], 615)                 # reported views stay views
        self.assertEqual(r["provider_metrics"]["values"]["views"], 288)      # provider numbers untouched, separate
        self.assertNotIn("reach", r["manual"])                               # views never become reach
        self.assertNotIn("profile_visits", r["manual"])                     # not supplied = blank
        self.assertEqual(r["manual"]["usr_pct"]["source"], GOOD["source"])

    def test_idempotent_no_duplicates(self):
        IP.upsert(GOOD, actor="Scarlett")
        again = IP.upsert(GOOD, actor="Scarlett")
        self.assertFalse(again["created"])
        self.assertTrue(again["unchanged"])
        self.assertEqual(len(IP.records()), 1)
        upd = IP.upsert({**GOOD, "metrics": {"usr_pct": 32.0}}, actor="owner")
        self.assertEqual(upd["changed_metrics"], ["usr_pct"])
        self.assertEqual(upd["record"]["manual"]["usr_pct"]["previous"]["value"], 31.3)
        self.assertEqual(len(IP.records()), 1)

    def test_refuses_anything_not_exactly_matched(self):
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "provider_post_id": "6ac9f3cc0b111dbb30e494f3"}, actor="x")          # wrong Zernio post
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "instagram_url": "https://www.instagram.com/reel/ZZZZZZZ/"}, actor="x")  # not in feed
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "provider_account_id": "6ac9f3cc0b111dbb30e494f3"}, actor="x")       # unknown account
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "status": "removed"}, actor="x")                                         # disagrees with Zernio
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "metrics": {"usr_pct": 130}}, actor="x")
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "metrics": {"profile_visits": None}}, actor="x")                       # blank only: nothing to save
        with self.assertRaises(ValueError):
            IP.upsert({**GOOD, "source": ""}, actor="x")
        self.assertEqual(IP.records(), [])

    def test_usr_reading_is_history_material_not_a_claim(self):
        r = IP.upsert(GOOD, actor="Scarlett")["record"]
        rd = IP.usr_reading(r)
        self.assertEqual(rd["reading"]["us_pct"], 31.3)
        self.assertEqual(rd["reading"]["reach"], 217)                       # Zernio accounts reached, not views
        self.assertEqual(rd["reading"]["geo_basis"], "unknown")
        self.assertIsNone(rd["reading"]["read_age_hours"])

    def test_touches_no_tests_or_lineage(self):
        import inspect
        src = inspect.getsource(IP)
        for word in ("save_campaign", "qualification_read", "bind(", "score", "publish("):
            self.assertNotIn(word, src.split('"""', 2)[2], word)


if __name__ == "__main__":
    unittest.main()
