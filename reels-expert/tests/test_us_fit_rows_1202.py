"""stagea2-1202 C-RR05: each posted Reel's features beside its real US share (the US-fit learner's input). Stubs and a temp folder only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import us_fit_rows as U  # noqa: E402

NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
CAMPS = [{"id": "camp_0010", "ofm_stage": "stage_a", "profile_id": "acct1", "strategy_cluster": {"id": "C1"}, "format": {"id": "pov"},
          "qualification_read": {"rows": [
              {"post_id": "z1", "reel_url": "https://www.instagram.com/reel/AAA/", "us_pct": 9.8, "views": 1331, "reach": 900,
               "published_at": "2026-11-01T23:00:00Z", "caption": "hey"},
              {"post_id": "zz", "reel_url": "https://www.instagram.com/reel/BBB/", "us_pct": 41.0, "views": None, "published_at": "2026-11-02T01:00:00Z"},
              {"post_id": "z3", "reel_url": "https://www.instagram.com/reel/CCC/", "us_pct": None, "views": 50},
              {"post_id": "z4", "us_pct": 30, "status": "removed"}]}},
         {"id": "camp_0099", "ofm_stage": "production", "profile_id": "acct2", "strategy_cluster": {"id": "V-1"}}]
POSTS = [{"status": "published", "zernio_post_id": "z1", "ec_id": "EC-1", "rv_id": "EC-1-RV1", "post_url": "https://www.instagram.com/reel/AAA/"},
         {"status": "published", "zernio_post_id": "q", "ec_id": "EC-2", "rv_id": "EC-2-RV2", "post_url": "https://www.instagram.com/reel/BBB/"},
         {"status": "published", "kind": "bonus", "zernio_post_id": "z3"}]
CARDS = [{"id": "EC-1", "format": "single-woman-pov", "variants": [{"id": "EC-1-RV1", "changed": ["caption_presentation"], "treatment": "t1"}]}]


class Join(unittest.TestCase):
    def test_rows_only_with_real_us_share(self):
        o = U.join(CAMPS, POSTS, CARDS, NOW)
        self.assertEqual(o["counts"], {"rows": 2, "with_post": 2, "with_card": 1})
        self.assertEqual([r["us_pct"] for r in o["rows"]], [9.8, 41.0])

    def test_features_joined_and_missing_is_none(self):
        a, b = U.join(CAMPS, POSTS, CARDS, NOW)["rows"]
        self.assertEqual(a["features"]["format"], "single-woman-pov")
        self.assertEqual(a["features"]["changed"], ["caption_presentation"])
        self.assertEqual(a["features"]["vertical"], "C1")
        self.assertEqual(a["features"]["caption_chars"], 3)
        self.assertEqual(a["features"]["posted_hour_et"], 18)   # 23:00 UTC Nov 1 2026 = 18:00 EST (daylight time ended that morning)
        self.assertIsNone(b["views"])                             # missing stays missing, never 0
        self.assertEqual(b["features"]["format"], "pov")          # no card: the test's own format
        self.assertTrue(b["joined_post"])                          # joined by the shortcode, not the Zernio id

    def test_snapshot_writes_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            keep = U.STATE
            try:
                U.STATE = Path(tmp)
                (Path(tmp) / "campaigns.json").write_text(json.dumps({"campaigns": CAMPS}))
                (Path(tmp) / "reel_posts.json").write_text(json.dumps({"posts": POSTS}))
                (Path(tmp) / "episode_cards.json").write_text(json.dumps({"cards": CARDS}))
                self.assertFalse((Path(tmp) / U.OUT).exists())
                U.snapshot(write=False, now=NOW)
                self.assertFalse((Path(tmp) / U.OUT).exists())
                U.snapshot(write=True, now=NOW)
                self.assertEqual(json.loads((Path(tmp) / U.OUT).read_text())["counts"]["rows"], 2)
            finally:
                U.STATE = keep


if __name__ == "__main__":
    unittest.main()
