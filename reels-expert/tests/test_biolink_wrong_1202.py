"""carousel2-1202 C-LH30: link health checks the bio link in the daily read against her bridge page (a WRONG link, not only a missing one).

The check lives in core/stop_alarms (check 4, bio_problems + _bio_card, built Dec 1); no test covered the wrong-link path. Pure.
 L1 a bio link that is none of her live pages = "different" with one card ("is not her link page")
 L2 her own page (any case, http/https, www, trailing slash, query) = no problem
 L3 no link = "missing"; L4 no live page on record = a link is never judged wrong (only missing is)
 L5 since = the first day of the latest run of the same link (one card per change)
Run: sudo -u admin python3 -m unittest tests.test_biolink_wrong_1202"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import stop_alarms as SA  # noqa: E402

PAGES = {"pA": [{"live": True, "addresses": ["https://scarlettroses.com/scarlett-isz-rose"]},
                {"live": False, "addresses": ["https://scarlettroses.com/old"]}]}


def own(*links, pid="pA"):
    return {"accounts": {"her": {"profile_id": pid, "snaps": [{"day": f"2026-12-0{i + 1}", "at": f"2026-12-0{i + 1}T03:20:00Z",
                                                                 "link": ln} for i, ln in enumerate(links)]}}}


class BioLink(unittest.TestCase):
    def test_wrong_link_is_different_with_a_card(self):
        p = SA.bio_problems(own("https://linktr.ee/someone"), PAGES, None)
        self.assertEqual([(x["handle"], x["state"]) for x in p], [("her", "different")])
        card = SA._bio_card(p[0], p[0]["since"])
        self.assertIn("is not her link page", card["title"])
        self.assertIn("scarlettroses.com/scarlett-isz-rose", card["body"])

    def test_an_old_page_that_is_not_live_is_wrong_too(self):
        self.assertEqual(SA.bio_problems(own("https://scarlettroses.com/old"), PAGES, None)[0]["state"], "different")

    def test_her_own_page_in_any_spelling_is_fine(self):
        for ln in ("https://scarlettroses.com/scarlett-isz-rose", "http://www.ScarlettRoses.com/scarlett-isz-rose/",
                   "scarlettroses.com/scarlett-isz-rose?utm=bio"):
            self.assertEqual(SA.bio_problems(own(ln), PAGES, None), [], ln)

    def test_missing_and_no_page_on_record(self):
        self.assertEqual(SA.bio_problems(own(""), PAGES, None)[0]["state"], "missing")
        self.assertEqual(SA.bio_problems(own("https://linktr.ee/x", pid="pZ"), PAGES, None), [])

    def test_since_is_the_first_day_of_the_latest_run(self):
        p = SA.bio_problems(own("https://scarlettroses.com/scarlett-isz-rose", "https://bad.example/a", "https://bad.example/a"),
                            PAGES, None)
        self.assertEqual(p[0]["since"], "2026-12-02")


if __name__ == "__main__":
    unittest.main()
