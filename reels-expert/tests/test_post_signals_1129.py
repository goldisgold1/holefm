"""ap1129 BE: per-post signal guides (R-REEL-SIGNALS, pending) read next to views, and the one "why" line. Pure + a live
loader run on a temp state folder (never the live one).
Run: cd /home/admin/reels-expert && sudo -u admin PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_post_signals_1129.py"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import post_signals as PS  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
BASE = {"reach": 1000.0, "watch_s": 8.0, "replays": None, "n": 9}


def R(**k):
    r = {"views": 400, "reach": 300, "sends": None, "saves": None, "watch_s": None, "duration_s": 12, "replays": None,
         "nonfollower_pct": None, "visits": None, "follows": None, "us_pct": None}
    r.update(k)
    return r


class Why(unittest.TestCase):
    def test_hook(self):                       # low reach and low watch time = the hook
        w = PS.why(R(reach=300, watch_s=4.0, sends=1), BASE)
        self.assertEqual(w["pattern"], "hook")
        self.assertIn("hook", w["line"].lower())

    def test_payoff(self):                     # good watch time, no replays = the payoff
        w = PS.why(R(reach=300, watch_s=9.5, replays=0, sends=9), BASE)
        self.assertEqual(w["pattern"], "payoff")

    def test_nothing_to_point_out(self):       # good watch time, low sends = nothing to point out
        w = PS.why(R(reach=300, watch_s=9.5, replays=12, sends=0), BASE)
        self.assertEqual(w["pattern"], "nothing to point out")

    def test_good_reach_needs_no_why(self):    # healthy case: the line never invents a fault
        w = PS.why(R(reach=1500, watch_s=4.0, sends=0), BASE)
        self.assertEqual(w["pattern"], "held up")

    def test_missing_reading_is_not_read(self):
        self.assertEqual(PS.why(R(reach=None), BASE)["pattern"], "not read yet")
        self.assertEqual(PS.why(R(reach=300, watch_s=None), BASE)["pattern"], "not read yet")
        self.assertEqual(PS.why(R(reach=300, watch_s=4.0), {"reach": None, "watch_s": None})["pattern"], "not read yet")
        self.assertEqual(PS.why(R(reach=300, watch_s=9.5), BASE)["pattern"], "not read yet")   # replays and sends both missing

    def test_why_never_judges(self):           # the line explains; it carries no pass/fail word
        for r in (R(reach=300, watch_s=4.0, sends=1), R(reach=300, watch_s=9.5, replays=0), R(reach=300, watch_s=9.5, replays=3, sends=0)):
            line = PS.why(r, BASE)["line"].lower()
            for bad in ("fail", "pass", "verdict", "kill"):
                self.assertNotIn(bad, line)


class Guides(unittest.TestCase):
    def test_missing_is_not_read_never_zero(self):
        rows = {g["key"]: g for g in PS.against_guides(R(reach=500))}
        for k in ("sends", "saves", "visits", "follows", "nonfollower", "watch", "replays"):
            self.assertEqual(rows[k]["state"], "not read", k)
            self.assertIsNone(rows[k]["value"], k)

    def test_per_thousand(self):
        rows = {g["key"]: g for g in PS.against_guides(R(reach=2000, sends=4, saves=30, visits=50, follows=6))}
        self.assertEqual(rows["sends"]["value"], 2.0); self.assertEqual(rows["sends"]["state"], "under")
        self.assertEqual(rows["saves"]["value"], 15.0); self.assertEqual(rows["saves"]["state"], "meets")
        self.assertEqual(rows["visits"]["value"], 25.0); self.assertEqual(rows["visits"]["state"], "meets")
        self.assertEqual(rows["follows"]["value"], 12.0); self.assertEqual(rows["follows"]["state"], "meets")

    def test_watch_without_usual_never_meets(self):   # no usual yet (under 3 posts): never shown as good or bad
        rows = {g["key"]: g for g in PS.against_guides(R(reach=500, watch_s=6.4), {"watch_s": None})}
        self.assertEqual(rows["watch"]["state"], "no usual yet"); self.assertEqual(rows["watch"]["value"], 6.4)
        rows = {g["key"]: g for g in PS.against_guides(R(reach=500, watch_s=6.4), {"watch_s": 7.0})}
        self.assertEqual(rows["watch"]["state"], "under")

    def test_zero_reach_is_not_read(self):
        rows = {g["key"]: g for g in PS.against_guides(R(reach=0, sends=3))}
        self.assertEqual(rows["sends"]["state"], "not read")

    def test_elle_sees_no_positioning_rows(self):
        keys = {g["key"] for g in PS.against_guides(R(reach=2000), person="Elle")}
        self.assertNotIn("visits", keys); self.assertNotIn("follows", keys)
        self.assertIn("sends", keys)


class Readings(unittest.TestCase):
    def test_publisher_zero_fields_are_not_read(self):
        # MEASURED Nov 28: the publisher reports profileViews 0 and completionRate 0 on all 133 posts, follows None
        m = {"views": 900, "reach": 600, "shares": 0, "saves": 2, "profileViews": 0, "completionRate": 0, "follows": None,
             "igReelsAvgWatchTime": 7550, "videoDurationSeconds": 10}
        r = PS.readings(m, None)
        self.assertIsNone(r["visits"]); self.assertIsNone(r["follows"]); self.assertIsNone(r["replays"])
        self.assertIsNone(r["nonfollower_pct"]); self.assertIsNone(r["us_pct"])
        self.assertEqual(r["sends"], 0); self.assertEqual(r["watch_s"], 7.6)

    def test_phone_row_fills_visits_and_us(self):
        r = PS.readings({"views": 900, "reach": 600}, {"profile_visits": 12, "follows": 2, "us_pct": 26.6})
        self.assertEqual((r["visits"], r["follows"], r["us_pct"]), (12, 2, 26.6))


class Live(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "my_reels").mkdir()
        (self.d / "pixel_reads").mkdir()

    def write(self, pid, reels):
        (self.d / "my_reels" / f"{pid}.json").write_text(json.dumps({"profile_id": pid, "reels": reels}))

    def test_missing_files_give_not_read(self):
        out = PS.model_posts([{"profile_id": "p1", "handle": "a"}], state_dir=self.d, now=NOW)
        self.assertEqual(out["posts"], [])
        self.assertEqual(out["accounts"][0]["state"], "not read yet")

    def test_posts_and_base(self):
        reels = []
        for i in range(6):
            reels.append({"url": f"https://www.instagram.com/reel/X{i}/", "published_at": (NOW - timedelta(days=i + 1)).isoformat(),
                          "media_type": "video", "thumbnail_url": "", "metrics": {"views": 1000 + 100 * i, "reach": 800 + 100 * i, "shares": 1,
                          "saves": 2, "igReelsAvgWatchTime": 8000, "videoDurationSeconds": 12, "profileViews": 0, "completionRate": 0}})
        self.write("p1", reels)
        (self.d / "pixel_reads" / "camp_x-1.json").write_text(json.dumps({"rows": [{"reel_url": "https://www.instagram.com/reel/X0/", "us_pct": 41.0,
                                                                                     "profile_visits": 9, "follows": 1}]}))
        out = PS.model_posts([{"profile_id": "p1", "handle": "a"}], state_dir=self.d, now=NOW, n=4)
        self.assertEqual(len(out["posts"]), 4)
        p0 = out["posts"][0]
        self.assertEqual(p0["readings"]["us_pct"], 41.0)
        self.assertEqual(p0["readings"]["visits"], 9)
        self.assertIsNone(out["posts"][1]["readings"]["visits"])
        self.assertEqual(out["accounts"][0]["base"]["n"], 6)
        before = sorted(p.name for p in (self.d / "my_reels").iterdir())
        PS.model_posts([{"profile_id": "p1", "handle": "a"}], state_dir=self.d, now=NOW)
        self.assertEqual(before, sorted(p.name for p in (self.d / "my_reels").iterdir()))   # read-only


class Route(unittest.TestCase):
    """The read route ships OFF: a missing or unreadable switch file = off; only Vincent and Elle may read."""
    def test_off_by_default_and_people_only(self):
        sw = Path(tempfile.mkdtemp()) / "birdseye_signals.json"
        d, c = PS.api_get({"model": ["M1"]}, "Vincent", switch_path=sw)
        self.assertEqual(c, 404); self.assertTrue(d.get("off"))
        sw.write_text("{broken")
        self.assertEqual(PS.api_get({"model": ["M1"]}, "Vincent", switch_path=sw)[1], 404)
        sw.write_text(json.dumps({"on": True}))
        self.assertEqual(PS.api_get({"model": ["M1"]}, "Rosie", switch_path=sw)[1], 403)
        self.assertEqual(PS.api_get({}, "Vincent", switch_path=sw)[1], 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
