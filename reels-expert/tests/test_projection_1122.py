"""projection-1122: the projection engine (core/projection.py). Vincent Nov 22 ("Yeah thats good now implement", War Map week
mockup warmap-week-v3): projections from REAL data, never guesses. Pure functions only; no live state is read or written.
Run: .venv/bin/python tests/test_projection_1122.py"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["PROJECTION_STATE_DIR"] = tempfile.mkdtemp(prefix="projection_test_")
sys.path[:0] = [str(ROOT / "core")]
import projection as P  # noqa: E402

NOW = datetime(2026, 11, 22, 11, 0, tzinfo=timezone.utc)


def rng(lo, mid, hi, n=50, tag="measured"):
    return {"lo": lo, "mid": mid, "hi": hi, "n": n, "tag": tag}


class Spread(unittest.TestCase):
    def test_middle_half_of_samples(self):
        s = P.spread([100, 200, 300, 400, 500])
        self.assertEqual((s["n"], s["lo"], s["mid"], s["hi"]), (5, 200, 300, 400))

    def test_empty_is_none(self):
        self.assertIsNone(P.spread([]))

    def test_rate_zero_of_n_has_an_honest_top(self):
        r = P.rate(0, 30)
        self.assertEqual((r["lo"], r["mid"]), (0.0, 0.0))
        self.assertAlmostEqual(r["hi"], 1 - 0.5 ** (1 / 30), places=6)   # P(no success) = 1/2 at this rate

    def test_rate_brackets_the_share(self):
        r = P.rate(3, 21)
        self.assertLess(r["lo"], 3 / 21)
        self.assertGreater(r["hi"], 3 / 21)
        self.assertAlmostEqual(r["mid"], 3 / 21)

    def test_rate_no_trials_is_none(self):
        self.assertIsNone(P.rate(0, 0))


class Steps(unittest.TestCase):
    def test_enough_data_is_measured_and_unblended(self):
        st = P.step("vpr", "Views per Reel", P.spread(list(range(100, 130))), 20, prior=999)
        self.assertEqual(st["tag"], "measured")
        self.assertEqual(st["mid"], P.spread(list(range(100, 130)))["mid"])

    def test_little_data_blends_with_prior_and_widens(self):
        data = {"n": 5, "lo": 300, "mid": 400, "hi": 500}
        st = P.step("vpr", "Views per Reel", data, 20, prior=160)
        self.assertEqual(st["tag"], "rough")
        self.assertAlmostEqual(st["mid"], 0.25 * 400 + 0.75 * 160)
        self.assertLessEqual(st["lo"], 80)        # widened to the prior's low side
        self.assertGreaterEqual(st["hi"], 500)
        self.assertEqual(st["n"], 5)

    def test_little_data_no_prior_still_widens(self):
        st = P.step("x", "X", {"n": 4, "lo": 10, "mid": 20, "hi": 30}, 20)
        self.assertEqual(st["tag"], "rough")
        self.assertLess(st["lo"], 10)
        self.assertGreater(st["hi"], 30)

    def test_no_data_says_so_with_no_number(self):
        for data in (None, {"n": 0, "lo": 0, "mid": 0, "hi": 0}):
            st = P.step("tap", "Link taps per visit", data, 20, prior=0.3)
            self.assertEqual(st["tag"], "no data")
            self.assertIsNone(st["mid"])
            self.assertEqual(st["text"], "no data yet")


class Chain(unittest.TestCase):
    def test_ranges_multiply_low_with_low_high_with_high(self):
        out = P.chain(rng(10, 10, 10), [rng(100, 200, 300), rng(0.1, 0.2, 0.5)])
        self.assertEqual((out["lo"], out["mid"], out["hi"]), (100.0, 400.0, 1500.0))
        self.assertEqual(out["tag"], "measured")

    def test_worst_tag_wins(self):
        out = P.chain(rng(1, 1, 1), [rng(1, 2, 3), rng(1, 1, 1, n=3, tag="rough")])
        self.assertEqual(out["tag"], "rough")

    def test_a_no_data_step_blanks_the_rest(self):
        out = P.chain(rng(1, 1, 1), [rng(1, 2, 3), P.step("t", "T", None, 20)])
        self.assertEqual(out["tag"], "no data")
        self.assertIsNone(out["mid"])

    def test_weakest_is_no_data_first_then_least_data(self):
        a = P.step("a", "A", {"n": 30, "lo": 1, "mid": 2, "hi": 3}, 20)
        b = P.step("b", "B", {"n": 4, "lo": 1, "mid": 2, "hi": 3}, 20, prior=2)
        c = P.step("c", "C", None, 20)
        self.assertEqual(P.weakest([a, b, c])["key"], "c")
        self.assertEqual(P.weakest([a, b])["key"], "b")

    def test_weakest_by_width_when_all_measured(self):
        a = P.step("a", "A", {"n": 30, "lo": 1, "mid": 2, "hi": 3}, 20)
        b = P.step("b", "B", {"n": 30, "lo": 1, "mid": 5, "hi": 20}, 20)
        self.assertEqual(P.weakest([a, b])["key"], "b")


def rates(**over):
    r = {"views_per_reel": rng(150, 300, 800, 61), "reach_per_view": rng(0.6, 0.7, 0.8, 61),
         "pv_per_reach": rng(0.01, 0.02, 0.03, 2, "rough"), "taps_per_pv": P.step("taps_per_pv", "x", None, 20),
         "taps_per_story": rng(0.0, 0.0, 0.02, 30), "subs_per_tap": P.step("subs_per_tap", "x", None, 20),
         "fans_per_view": rng(0.0004, 0.0005, 0.0006, 21), "first_ppv": rng(0.08, 0.14, 0.2, 21),
         "repeat": rng(0.1, 0.3, 0.6, 3, "rough"), "whale": rng(0.05, 0.1, 0.15, 21), "usd_per_fan": rng(10, 27, 44, 21)}
    r.update(over)
    return r


class Funnel(unittest.TestCase):
    def test_full_chain_from_reels(self):
        f = P.funnel(rates(), reels=10, stories_per_day=3)
        self.assertEqual(f["views"]["mid"], 3000)
        self.assertEqual((f["views"]["lo"], f["views"]["hi"]), (1500, 8000))
        self.assertAlmostEqual(f["profile_visits"]["mid"], 3000 * 0.7 * 0.02)
        self.assertEqual(f["taps"]["tag"], "no data")          # profile visit -> tap is not on record

    def test_gap_is_jumped_with_measured_fans_per_view(self):
        f = P.funnel(rates(), reels=10, stories_per_day=3)
        self.assertEqual(f["fans"]["via"], "fans per view")
        self.assertAlmostEqual(f["fans"]["mid"], 3000 * 0.0005)
        self.assertAlmostEqual(f["net"]["mid"], 3000 * 0.0005 * 27)
        self.assertAlmostEqual(f["net"]["hi"], 8000 * 0.0006 * 44)

    def test_no_fans_data_means_no_money_number(self):
        f = P.funnel(rates(fans_per_view=P.step("fans_per_view", "x", None, 20)), reels=10, stories_per_day=3)
        for k in ("fans", "first_buyers", "net"):
            self.assertEqual(f[k]["tag"], "no data")
            self.assertIsNone(f[k]["mid"])

    def test_zero_reels_projects_zero_views(self):
        f = P.funnel(rates(), reels=0, stories_per_day=0)
        self.assertEqual(f["views"]["mid"], 0)

    def test_weakest_step_named(self):
        f = P.funnel(rates(), reels=10, stories_per_day=3)
        self.assertEqual(f["weakest"]["key"], "taps_per_pv")


class Money(unittest.TestCase):
    def test_goal_based_end_of_week_never_double_counts(self):
        m = P.money(month_so_far=837, week_so_far=247.5, week_goal=466.67, rest_goals=[466.67, 66.67],
                    week_days_left=0.25, month_days_after_week=8, weekly=rng(200, 280, 340, 2, "rough"))
        self.assertAlmostEqual(m["goal"]["end_of_week"], 837 + (466.67 - 247.5))   # $1,056, not 837 + 467
        self.assertAlmostEqual(m["goal"]["month_end"], 837 + (466.67 - 247.5) + 466.67 + 66.67)

    def test_week_already_over_goal_adds_nothing(self):
        m = P.money(800, 500, 466.67, [], 1, 0, rng(1, 2, 3))
        self.assertEqual(m["goal"]["end_of_week"], 800)

    def test_data_based_uses_days_left_only(self):
        m = P.money(837, 247.5, 466.67, [], 0.5, 7, rng(140, 280, 420))
        self.assertAlmostEqual(m["data"]["end_of_week"]["mid"], 837 + 280 * 0.5 / 7)
        self.assertAlmostEqual(m["data"]["month_end"]["lo"], 837 + 140 * 0.5 / 7 + 140)

    def test_no_weekly_record_no_data_number(self):
        m = P.money(837, 247.5, 466.67, [], 1, 7, P.step("weekly_net", "x", None, 4))
        self.assertIsNone(m["data"]["end_of_week"]["mid"])
        self.assertEqual(m["data"]["end_of_week"]["tag"], "no data")


class Pace(unittest.TestCase):
    def test_plain_count(self):
        self.assertEqual(P.pace(12, 3), 28)
        self.assertIsNone(P.pace(5, 0))


class Records(unittest.TestCase):
    """rates_from(): the raw records -> the engine's step rates (no file reads)."""

    def rec(self, **over):
        reads = [{"published_at": f"2026-11-{d:02d}T00:00:00Z", "age_h": 200, "views": v, "reach": int(v * 0.7)}
                 for d, v in zip(range(1, 31), range(100, 3100, 100))]
        fans = [{"arrived": "2026-11-10", "u30": 0, "repeat14": False, "whale": False}] * 18 + \
               [{"arrived": "2026-11-12", "u30": 125, "repeat14": True, "whale": False}] * 2 + \
               [{"arrived": "2026-11-12", "u30": 300, "repeat14": False, "whale": True}]
        r = {"reads": reads, "clusters": [{"reach": 5215, "pvr": 3.28}, {"reach": 4596, "pvr": 0.13}],
             "stories": {"posted": 30, "taps": 0}, "fans": fans, "views_30d": 39391, "weekly_net": [202.5, 342.0],
             "priors": {"views_per_reel": 160, "pv_per_reach": 0.025, "first_ppv": 0.12, "repeat": 0.3, "usd_per_fan": 20,
                        "weekly_net": 276}}
        r.update(over)
        return r

    def test_views_only_from_reads_seven_days_old(self):
        rec = self.rec()
        rec["reads"].append({"published_at": "2026-11-21T00:00:00Z", "age_h": 30, "views": 99999, "reach": 1})
        r = P.rates_from(rec, {"min_reels": 20, "min_fans": 20, "last_reels": 30, "min_weeks": 4})
        self.assertEqual(r["views_per_reel"]["n"], 30)
        self.assertEqual(r["views_per_reel"]["tag"], "measured")
        self.assertLess(r["views_per_reel"]["hi"], 99999)

    def test_few_clusters_are_rough_and_blended(self):
        r = P.rates_from(self.rec(), {"min_reels": 20, "min_fans": 20, "last_reels": 30, "min_weeks": 4})
        self.assertEqual(r["pv_per_reach"]["tag"], "rough")
        self.assertEqual(r["taps_per_pv"]["tag"], "no data")
        self.assertEqual(r["subs_per_tap"]["tag"], "no data")

    def test_fan_rates(self):
        r = P.rates_from(self.rec(), {"min_reels": 20, "min_fans": 20, "last_reels": 30, "min_weeks": 4})
        self.assertEqual(r["first_ppv"]["n"], 21)
        self.assertAlmostEqual(r["first_ppv"]["mid"], 3 / 21)
        self.assertEqual(r["first_ppv"]["tag"], "measured")
        self.assertEqual(r["repeat"]["tag"], "rough")              # 3 buyers < 20
        self.assertAlmostEqual(r["fans_per_view"]["mid"], 21 / 39391)
        self.assertEqual(r["weekly_net"]["tag"], "rough")          # 2 weeks < 4

    def test_no_fans_no_views_is_no_data(self):
        r = P.rates_from(self.rec(fans=[], reads=[], views_30d=0, weekly_net=[]),
                         {"min_reels": 20, "min_fans": 20, "last_reels": 30, "min_weeks": 4})
        for k in ("views_per_reel", "fans_per_view", "first_ppv", "usd_per_fan", "weekly_net"):
            self.assertEqual(r[k]["tag"], "no data", k)


class Settings(unittest.TestCase):
    def test_defaults_without_file(self):
        s = P.settings()
        self.assertEqual((s["min_reels"], s["min_fans"]), (20, 20))


if __name__ == "__main__":
    unittest.main(verbosity=1)
