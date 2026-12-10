"""ap1129 BE: winner milking (R-WINNER-RECYCLE, pending): the winner rule, the per-account unlock, the stop conditions, and the one
writer of the Trial Reel tick. Pure functions + temp state folders only (never the live state).
Run: cd /home/admin/reels-expert && sudo -u admin PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_winner_milk_1129.py"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import winner_milk as WM  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
MED = 600.0


def reel(views=4000, days=2.0, us=35.0):
    return {"views": views, "published_at": (NOW - timedelta(days=days)).isoformat(), "us_pct": us}


class Winner(unittest.TestCase):
    def test_healthy_is_winner(self):
        w = WM.winner_check(reel(), MED, NOW)
        self.assertTrue(w["winner"]); self.assertEqual(w["fails"], []); self.assertEqual(w["missing"], [])

    def test_each_condition_alone_fails(self):
        cases = {"views under 5x her median": reel(views=2900 if MED * 5 < 2900 else int(MED * 5) - 1),
                 "under 3,000 views": None, "7 days or older": reel(days=7.0), "US share under 30%": reel(us=29.9)}
        # under 3,000 views while still 5x the median: a small account (median 500 -> 5x = 2,500)
        w = WM.winner_check(reel(views=2900), 500.0, NOW)
        self.assertFalse(w["winner"]); self.assertIn("under 3,000 views", w["fails"]); self.assertEqual(len(w["fails"]), 1)
        w = WM.winner_check(reel(views=3500), 800.0, NOW)          # 3,500 < 5 x 800
        self.assertFalse(w["winner"]); self.assertEqual(w["fails"], ["views under 5x her median"])
        for why, r in cases.items():
            if r is None or why == "views under 5x her median":
                continue
            w = WM.winner_check(r, MED, NOW)
            self.assertFalse(w["winner"], why); self.assertEqual(w["fails"], [why])

    def test_day_8_is_not_a_winner(self):
        w = WM.winner_check(reel(days=8), MED, NOW)
        self.assertFalse(w["winner"]); self.assertFalse(w["would_be"])

    def test_unknown_us_is_not_a_winner(self):
        w = WM.winner_check(reel(us=None), MED, NOW)
        self.assertFalse(w["winner"]); self.assertTrue(w["would_be"]); self.assertEqual(w["missing"], ["US share"])

    def test_unknown_median_is_not_a_winner(self):
        w = WM.winner_check(reel(), None, NOW)
        self.assertFalse(w["winner"]); self.assertIn("her 30-day median", w["missing"])

    def test_unknown_views_is_not_a_winner(self):
        w = WM.winner_check(reel(views=None), MED, NOW)
        self.assertFalse(w["winner"]); self.assertFalse(w["would_be"]); self.assertIn("views", w["missing"])

    def test_median_30d(self):
        rs = [reel(views=v, days=d) for v, d in ((100, 1), (300, 5), (500, 10), (700, 20), (99999, 40))]
        self.assertEqual(WM.median30(rs, NOW), 400.0)           # the 40-day-old Reel is outside the window
        self.assertIsNone(WM.median30(rs[:2], NOW))             # under 3 Reels: not read yet, never 0


PASSED = {"state": "passed"}


class Unlock(unittest.TestCase):
    def test_visits_not_passed_locked(self):        # re-filed rule Nov 28 20:34Z: profile visits must have passed in Production
        u = WM.unlock(250, {"on": True}, {"state": "not passed"})
        self.assertFalse(u["unlocked"]); self.assertIn("profile visits", u["why"])
        u = WM.unlock(250, {"on": True}, {"state": "not read yet"})
        self.assertFalse(u["unlocked"]); self.assertIn("not read yet", u["why"])
        self.assertFalse(WM.unlock(250, {"on": True})["unlocked"])          # no record of the step = locked
        self.assertEqual([c["key"] for c in WM.unlock(250, {"on": True}, PASSED)["chips"]], ["visits", "followers", "tick"])

    def test_visits_step_from_ladder(self):
        mk = lambda st: {"models": [{"id": "M1", "fit": {"gates": [{"key": "pos", "state": st, "value": "0 of 2 reads"}]}}]}
        self.assertEqual(WM.visits_step("M1", mk("done"))["state"], "passed")
        self.assertEqual(WM.visits_step("M1", mk("here"))["state"], "not passed")
        self.assertEqual(WM.visits_step("M1", {"models": []})["state"], "not read yet")
        self.assertEqual(WM.visits_step("M1", None)["state"], "not read yet")

    def test_followers_without_tick_locked(self):
        u = WM.unlock(250, None, PASSED)
        self.assertFalse(u["unlocked"]); self.assertIn("Trial Reel", u["why"])

    def test_tick_without_followers_locked(self):
        self.assertFalse(WM.unlock(150, {"on": True}, PASSED)["unlocked"])
        u = WM.unlock(None, {"on": True}, PASSED)
        self.assertFalse(u["unlocked"]); self.assertIn("not on record", u["why"])

    def test_both_unlocks(self):
        self.assertTrue(WM.unlock(200, {"on": True}, PASSED)["unlocked"])
        self.assertFalse(WM.unlock(200, {"on": False}, PASSED)["unlocked"])


def var(views, us=35.0, read=True):
    return {"views": views if read else None, "us_pct": us if read else None, "read": read}


class Stop(unittest.TestCase):
    def test_go(self):
        s = WM.stop_state([var(700), var(500), var(800)], MED)
        self.assertFalse(s["stop"]); self.assertIsNone(s["why"])

    def test_decline_two_in_a_row(self):
        s = WM.stop_state([var(700), var(500), var(550)], MED)
        self.assertTrue(s["stop"]); self.assertEqual(s["why"], "views declined: two in a row under her median")

    def test_one_under_is_not_decline(self):
        self.assertFalse(WM.stop_state([var(500), var(700), var(500)], MED)["stop"])

    def test_us_under_30(self):
        s = WM.stop_state([var(900, us=29.0)], MED)
        self.assertTrue(s["stop"]); self.assertEqual(s["why"], "a variant fell under US 30%")

    def test_six_variants(self):
        s = WM.stop_state([var(900)] * 6, MED)
        self.assertTrue(s["stop"]); self.assertEqual(s["why"], "6 variants: enough samples")
        self.assertFalse(WM.stop_state([var(900)] * 5, MED)["stop"])

    def test_unread_variants_never_count_as_decline(self):
        self.assertFalse(WM.stop_state([var(0, read=False), var(0, read=False)], MED)["stop"])

    def test_daily_cap(self):
        today = NOW.replace(hour=1).isoformat()
        vs = [{"posted_at": today}] * 3
        self.assertFalse(WM.room_today(vs, NOW)["may_post"])
        self.assertTrue(WM.room_today(vs[:2], NOW)["may_post"])


class Tick(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp()) / "trial_reel_ticks.json"

    def test_owner_and_coo_only(self):
        WM.set_tick("Elle", "p1", True, path=self.p)
        WM.set_tick("Vincent", "p2", True, path=self.p)
        for who in ("Rosie", "", None, "Producer"):
            with self.assertRaises(PermissionError):
                WM.set_tick(who, "p3", True, path=self.p)
        t = WM.ticks(path=self.p)
        self.assertEqual(sorted(t), ["p1", "p2"]); self.assertEqual(t["p1"]["by"], "Elle"); self.assertTrue(t["p1"]["on"])

    def test_twice_is_safe_and_untick(self):
        WM.set_tick("Elle", "p1", True, path=self.p)
        a = WM.ticks(path=self.p)
        WM.set_tick("Elle", "p1", True, path=self.p)
        self.assertEqual(WM.ticks(path=self.p)["p1"]["on"], a["p1"]["on"])
        WM.set_tick("Vincent", "p1", False, path=self.p)
        self.assertFalse(WM.ticks(path=self.p)["p1"]["on"])
        self.assertEqual(len(WM.ticks(path=self.p)["p1"]["history"]), 2)   # no-op repeat not logged

    def test_missing_or_broken_file(self):
        self.assertEqual(WM.ticks(path=self.p), {})
        self.p.write_text("{half")
        self.assertEqual(WM.ticks(path=self.p), {})


class Live(unittest.TestCase):
    def test_model_state_empty_today_shape(self):
        d = Path(tempfile.mkdtemp())
        (d / "my_reels").mkdir()
        reels = [{"url": f"https://www.instagram.com/reel/Y{i}/", "published_at": (NOW - timedelta(days=i + 1)).isoformat(),
                  "metrics": {"views": v}} for i, v in enumerate((300, 400, 9000, 350, 500))]
        (d / "my_reels" / "p1.json").write_text(json.dumps({"reels": reels}))
        out = WM.model_state([{"profile_id": "p1", "handle": "a"}], state_dir=d, now=NOW)
        a = out["accounts"][0]
        self.assertFalse(a["unlock"]["unlocked"]); self.assertIsNone(a["followers"])
        self.assertEqual(a["median"], 400.0)
        self.assertEqual([w["url"][-3:-1] for w in a["would_be"]], ["Y2"])   # 9,000 at day 3, US share never read
        self.assertEqual(a["winners"], [])
        self.assertFalse((d / "trial_reel_ticks.json").exists())             # reading never writes


class Route(unittest.TestCase):
    """The read route ships OFF: a missing or unreadable switch file = off; only Vincent and Elle may read."""
    def test_off_by_default_and_people_only(self):
        sw = Path(tempfile.mkdtemp()) / "birdseye_signals.json"
        d, c = WM.api_get({"model": ["M1"]}, "Vincent", switch_path=sw)
        self.assertEqual(c, 404); self.assertTrue(d.get("off"))
        sw.write_text("{broken")
        self.assertEqual(WM.api_get({"model": ["M1"]}, "Vincent", switch_path=sw)[1], 404)
        sw.write_text(json.dumps({"on": True}))
        self.assertEqual(WM.api_get({"model": ["M1"]}, "Rosie", switch_path=sw)[1], 403)
        self.assertEqual(WM.api_get({}, "Vincent", switch_path=sw)[1], 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
