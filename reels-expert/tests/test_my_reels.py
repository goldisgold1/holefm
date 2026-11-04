import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import funnels
import zernio_insights


class MyReelsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.old_lineage = funnels.RL.REGISTRY_PATH
        funnels.RL.REGISTRY_PATH = Path(self.tmp.name) / "reel_lineage.json"

    def tearDown(self):
        funnels.RL.REGISTRY_PATH = self.old_lineage
        self.tmp.cleanup()

    def test_normalises_instagram_reel_metrics(self):
        post = {
            "_id": "row1", "mediaProductType": "REELS",
            "platformPostUrl": "https://www.instagram.com/reel/ABC/",
            "publishedAt": "2026-09-16T12:00:00Z", "thumbnailUrl": "https://img",
            "platforms": [{"platform": "instagram", "platformPostId": "ig1", "syncStatus": "synced",
                           "analytics": {"views": 123, "profileViews": 4, "engagementRate": 5.6}}],
            "mediaItems": [{"type": "video", "url": "https://video"}],
        }
        reel = zernio_insights._normalise_post(post)
        self.assertEqual(reel["url"], post["platformPostUrl"])
        self.assertEqual(reel["metrics"]["views"], 123)
        self.assertEqual(reel["metrics"]["profileViews"], 4)
        self.assertEqual(reel["media_url"], "https://video")

    def test_next_n_enrolment_ignores_old_reels_and_closes_at_target(self):
        campaign = {
            "id": "camp_1", "name": "Next two", "profile_id": "ig_main", "mode": "next_n",
            "target_reel_count": 2, "observation_days": 7, "enroll_after": "2026-09-16T10:00:00",
            "variants": [{"version": "V1", "reels": []}],
        }
        reels = [
            {"url": "old", "published_at": "2026-09-16T09:59:00Z"},
            {"url": "one", "published_at": "2026-09-16T10:01:00Z"},
            {"url": "two", "published_at": "2026-09-16T10:30:00Z"},
            {"url": "three", "published_at": "2026-09-16T11:00:00Z"},
        ]
        saved = []
        with patch.object(funnels.S, "get_campaigns", return_value=[campaign]), \
             patch.object(funnels.S, "upsert_campaign", side_effect=lambda c: saved.append(c.copy()) or c):
            assigned = funnels.auto_enroll_new_reels("ig_main", reels)
        self.assertEqual(campaign["variants"][0]["reels"], ["one", "two"])
        self.assertEqual(len(assigned), 2)
        self.assertEqual(campaign["end"], "2026-09-23")
        self.assertTrue(campaign["enrollment_closed_at"])
        self.assertTrue(saved)


if __name__ == "__main__":
    unittest.main()
