"""AUDIT_ENG fixes3 #2 (Nov 30): the Production verdict looked up Zernio's read by reel_posts' zernio_post_id, but
state/zernio_reel_reads.json is keyed by Zernio's analytics id (a different id for the same Reel), so 0 of 18 Production Reels
ever found a reach. Setting prod_reach_by_reel_code (OFF = as before) also finds the read by the Reel code in its url.
Temp files only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import autoloop as A  # noqa: E402

TH = {"rule": "R-PROD", "window": 9, "wait_h": 72, "max_h": 96, "line": 0.025}


class ReachByCode(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "state").mkdir()
        posts = [{"status": "published", "test_id": "camp_p", "profile_id": "acc", "zernio_post_id": "POSTID1",
                  "published_at": "2026-11-06T23:16:00Z", "post_url": "https://www.instagram.com/reel/CODE1/"}]
        reads = {"acc": {"ANALYTICSID1": {"url": "https://www.instagram.com/reel/CODE1/", "published_at": "2026-11-06T23:16:00Z",
                                          "reads": {"48": {"reach": 54, "age_at_read_h": 48.1}, "72": {"reach": 56, "age_at_read_h": 72.1}}}}}
        (self.root / "state" / "reel_posts.json").write_text(json.dumps({"posts": posts}))
        (self.root / "state" / "zernio_reel_reads.json").write_text(json.dumps(reads))
        (self.root / "state" / "phone_metrics.json").write_text(json.dumps({"days": {}}))
        self.p = mock.patch.object(A, "ROOT", self.root)
        self.p.start()
        self.test = {"id": "camp_p", "profile_id": "acc"}

    def tearDown(self):
        self.p.stop()

    def setting(self, on):
        (self.root / "state" / "upstream.json").write_text(json.dumps({"settings": {"prod_reach_by_reel_code": on} if on is not None else {}}))

    def test_r1_on_finds_the_72h_reach_by_reel_code(self):
        self.setting(True)
        rows = A._prod_reels(self.test, TH, rows_join=False)
        self.assertEqual(56, rows[0]["reach"], "red: the reach at 72 h was never found (ids differ)")
        self.assertEqual("reel code", rows[0].get("reach_from"))

    def test_r2_off_or_absent_is_exactly_as_before(self):
        for v in (None, False):
            self.setting(v)
            rows = A._prod_reels(self.test, TH, rows_join=False)
            self.assertEqual([{"code": "CODE1", "reach": None, "profile_visits": None}], rows)

    def test_r3_the_post_id_still_wins_when_it_matches(self):
        self.setting(True)
        d = json.loads((self.root / "state" / "zernio_reel_reads.json").read_text())
        d["acc"]["POSTID1"] = {"url": "https://www.instagram.com/reel/CODE1/", "reads": {"72": {"reach": 99, "age_at_read_h": 73}}}
        (self.root / "state" / "zernio_reel_reads.json").write_text(json.dumps(d))
        rows = A._prod_reels(self.test, TH, rows_join=False)
        self.assertEqual(99, rows[0]["reach"])
        self.assertNotIn("reach_from", rows[0])

    def test_r4_a_late_read_is_still_not_used(self):
        self.setting(True)
        d = json.loads((self.root / "state" / "zernio_reel_reads.json").read_text())
        d["acc"]["ANALYTICSID1"]["reads"] = {"48": {"reach": 5022, "age_at_read_h": 135.7}, "72": {"reach": 5022, "age_at_read_h": 135.7}}
        (self.root / "state" / "zernio_reel_reads.json").write_text(json.dumps(d))
        rows = A._prod_reels(self.test, TH, rows_join=False)
        self.assertIsNone(rows[0]["reach"], "the rule's 72-96 h read age is unchanged")


if __name__ == "__main__":
    unittest.main()
