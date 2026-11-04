"""NET attribution (core/net_attribution.py): exact link codes, the click window, Test and Reel credit, NET per 1M views."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import net_attribution as NA  # noqa: E402

CODES = {"aaa": "acct_A", "bbb": "acct_B"}
TESTS = [{"id": "camp_1", "profile_id": "acct_A", "created": "2026-10-01T00:00:00",
          "qualification_read": {"rows": [{"post_id": "p1", "views": 600000}, {"post_id": "p2", "views": 400000}]}},
         {"id": "camp_2", "profile_id": "acct_B", "created": "2026-10-01T00:00:00"}]
POSTS = [{"test_id": "camp_1", "rv_id": "RV1", "zernio_post_id": "p1", "published_at": "2026-10-20T10:00:00Z"},
         {"test_id": "camp_1", "rv_id": "RV2", "zernio_post_id": "p2", "published_at": "2026-10-20T12:00:00Z"}]


def data(*fans):
    return {"creators": [{"members": [{"fan": f, "joinedAt": j} for f, j, _, _ in fans],
                          "transactions": [{"fan": f, "at": "2026-10-21T00:00:00Z", "net": n, "code": c} for f, _, n, c in fans]}]}


class Attribution(unittest.TestCase):
    def test_exact_code_goes_to_its_account_test_and_reels(self):
        out = NA.build(data(("f1", "2026-10-21T08:00:00Z", 100.0, "aaa")), CODES, TESTS, POSTS, lambda *a: 0)
        self.assertEqual({"acct_A": 100.0}, out["by_account"])
        self.assertEqual(100.0, out["by_test"]["camp_1"]["net"])
        self.assertEqual({"RV1": 60.0, "RV2": 40.0}, out["by_reel"], "weighted by views")
        self.assertEqual(100.0, out["by_test"]["camp_1"]["net_per_1m_views"])
        self.assertEqual("high", out["fans"][0]["confidence"])

    def test_click_window_one_account_medium(self):
        clicks = lambda a, d0, d1: 5 if a == "acct_B" else 0
        out = NA.build(data(("f2", "2026-10-21T08:00:00Z", 50.0, None)), CODES, TESTS, POSTS, clicks)
        self.assertEqual({"acct_B": 50.0}, out["by_account"])
        self.assertEqual(("click_window", "medium"), (out["fans"][0]["method"], out["fans"][0]["confidence"]))
        self.assertIsNone(out["by_test"]["camp_2"]["net_per_1m_views"], "no views read: not measurable")

    def test_click_window_split_low(self):
        clicks = lambda a, d0, d1: 3 if a == "acct_A" else 1
        out = NA.build(data(("f3", "2026-10-21T08:00:00Z", 40.0, None)), CODES, TESTS, POSTS, clicks)
        self.assertEqual({"acct_A": 30.0, "acct_B": 10.0}, out["by_account"])
        self.assertEqual("low", out["fans"][0]["confidence"])

    def test_no_signal_stays_unattributed(self):
        out = NA.build(data(("f4", "2026-09-01T08:00:00Z", 70.0, "zzz")), CODES, TESTS, POSTS, lambda *a: 0)
        self.assertEqual(70.0, out["coverage"]["net_unattributed"])
        self.assertEqual(["zzz"], out["unmapped_codes"])

    def test_code_accounts_from_bio_pages(self):
        cfg = {"pages": [{"account_id": "acct_A", "links": [{"destination_url": "https://www.stacked.com/l/aaa"}]}]}
        self.assertEqual({"aaa": "acct_A"}, NA.code_accounts(cfg))


if __name__ == "__main__":
    unittest.main()
