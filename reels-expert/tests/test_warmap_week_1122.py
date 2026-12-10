"""warmap-week-1122: the War Map week panel (core/warmap_week.py, dashboard/assets/hole/warmap-week-math.js). Vincent Nov 22
("Yeah thats good now implement", mockup warmap-week-v3). Pure pieces on made-up rows, writes through stubbed tools, never the
live goals or War Map files. Run: .venv/bin/python tests/test_warmap_week_1122.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="warmap_week_test_"))
os.environ["WARMAP_WEEK_STATE_DIR"] = str(TMP)
os.environ["PROJECTION_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT / "core")]
import projection as P  # noqa: E402
import warmap_week as WW  # noqa: E402

NOW = datetime(2026, 11, 22, 11, 0, tzinfo=timezone.utc)     # Sun 18:00 ICT, week of Nov 16
JS = ROOT / "dashboard" / "assets" / "hole" / "warmap-week-math.js"


def rng(lo, mid, hi, n=50, tag="measured", key=None):
    return {"lo": lo, "mid": mid, "hi": hi, "n": n, "tag": tag, "min": 20, **({"key": key} if key else {})}


RATES = {"views_per_reel": rng(150, 300, 800, 61), "reach_per_view": rng(0.6, 0.7, 0.8, 61),
         "pv_per_reach": rng(0.01, 0.02, 0.03, 2, "rough"), "taps_per_pv": P.step("taps_per_pv", "x", None, 20),
         "taps_per_story": rng(0.0, 0.0, 0.02, 30), "subs_per_tap": P.step("subs_per_tap", "x", None, 20),
         "fans_per_view": rng(0.0004, 0.0005, 0.0006, 21), "first_ppv": rng(0.08, 0.14, 0.2, 21),
         "repeat": rng(0.1, 0.3, 0.6, 3, "rough"), "whale": rng(0.05, 0.1, 0.15, 21), "usd_per_fan": rng(10, 27, 44, 21),
         "weekly_net": rng(200, 280, 340, 2, "rough")}


def board():
    def cell(week, target, actual, bm=None, state="now", draft=False):
        return {"week": week, "state": state, "target": target, "actual": actual, "draft": draft,
                **({"by_model": [{"id": "M1", "actual": bm}, {"id": "M2", "actual": None}]} if bm is not None else {})}
    return {"current_week": "2026-11-16", "groups": [
        {"name": "OUTPUT", "rows": [{"metric": "reels_per_day", "cells": [cell("2026-11-16", 6.0, 0.0, 0.0)]},
                                    {"metric": "views", "cells": [cell("2026-11-16", 40833.33, 0, 0.0)]}]},
        {"name": "PIPELINE", "rows": [{"metric": "accounts_qualified", "cells": [cell("2026-11-16", 3.0, 2, 2)]},
                                      {"metric": "tests_decided", "cells": [cell("2026-11-16", 2.57, 4, 4)]}]},
        {"name": "MONEY", "rows": [{"metric": "net", "cells": [cell("2026-11-02", 466.67, 202.5, state="past"),
                                                               cell("2026-11-09", 466.67, 342.0, state="past"),
                                                               cell("2026-11-16", 466.67, 247.5),
                                                               cell("2026-11-23", 466.67, None, state="future"),
                                                               cell("2026-11-30", 1421.5, None, state="future")]}]}],   # mostly December
        "cards": [{"month": "2026-11", "krs": [{"metric": "net", "target": 2000.0, "actual": 837.0}]}]}


class Clock(unittest.TestCase):
    def test_sunday_evening(self):
        c = WW.week_clock(NOW)
        self.assertEqual((c["key"], c["next"], c["month"], c["month_after_week"]), ("2026-11-16", "2026-11-23", "2026-11", 8))
        self.assertAlmostEqual(c["gone"] + c["left"], 7)
        self.assertGreater(c["gone"], 6.7)


class Cards(unittest.TestCase):
    def setUp(self):
        self.clock = WW.week_clock(NOW)
        self.cells = WW.board_cells(board(), "2026-11-16")

    def card(self, goals=None, person="Vincent"):
        return WW.model_card({"id": "M1", "name": "Scarlett"}, self.cells, goals or {}, RATES, self.clock, 0.0, person)

    def test_rows_from_business_plan_when_she_has_no_goal(self):
        c = self.card()
        reels = next(r for r in c["rows"] if r["metric"] == "reels_per_day")
        self.assertEqual((reels["label"], reels["target"], reels["now"], reels["source"]), ("Reels posted", 42.0, 0.0, "business week plan"))
        self.assertEqual(reels["proj"]["mid"], 42.0)
        self.assertEqual(c["status"], "draft")
        self.assertNotIn("net", [r["metric"] for r in c["rows"]])      # NET is the business Money card's

    def test_views_projection_from_her_views_per_reel(self):
        v = next(r for r in self.card()["rows"] if r["metric"] == "views")
        self.assertEqual((v["proj"]["lo"], v["proj"]["mid"], v["proj"]["hi"]), (42 * 150, 42 * 300, 42 * 800))
        self.assertEqual(v["proj"]["tag"], "measured")

    def test_levels_have_no_invented_projection(self):
        q = next(r for r in self.card()["rows"] if r["metric"] == "accounts_qualified")
        self.assertIsNone(q["proj"])
        self.assertIsNone(q["pace"])

    def test_pace_is_a_plain_count(self):
        t = next(r for r in self.card()["rows"] if r["metric"] == "tests_decided")
        self.assertAlmostEqual(t["pace"], 4 / self.clock["gone"] * 7)

    def test_her_own_signed_goal_wins(self):
        g = {"reels_per_day": {"id": "g-1", "target": 4.0, "draft": False, "signed_by": "Vincent", "signed_at": "x"},
             "views": {"id": "g-2", "target": 30000.0, "draft": False, "signed_by": "Vincent", "signed_at": "x"},
             "accounts_qualified": {"id": "g-3", "target": 3.0, "draft": False, "signed_by": "Vincent", "signed_at": "x"},
             "tests_decided": {"id": "g-4", "target": 3.0, "draft": False, "signed_by": "Vincent", "signed_at": "x"}}
        c = self.card(g)
        self.assertEqual(next(r for r in c["rows"] if r["metric"] == "reels_per_day")["target"], 28.0)
        self.assertEqual(c["status"], "signed")

    def test_elle_sees_no_money(self):
        c = WW.strip_money(self.card(person="Elle"))
        self.assertFalse(set(c["rates"]) & set(WW.MONEY_KEYS))
        self.assertNotIn("net", c["funnel_week"])
        self.assertNotIn("fans", c["funnel_week"])

    def test_model_goals_named_week_beats_every_week(self):
        plan = {"goals": [{"id": "e", "metric": "views", "model": "M1", "period": {"kind": "week", "every": True}, "target": 1},
                          {"id": "n", "metric": "views", "model": "M1", "period": {"kind": "week", "week": "2026-11-16"}, "target": 2},
                          {"id": "x", "metric": "views", "model": "M2", "period": {"kind": "week", "week": "2026-11-16"}, "target": 3},
                          {"id": "a", "metric": "subs", "model": "M1", "period": {"kind": "week", "week": "2026-11-16"}, "state": "archived"}]}
        g = WW.model_goals(plan, "M1", "2026-11-16")
        self.assertEqual(g["views"]["id"], "n")
        self.assertNotIn("subs", g)


class Money(unittest.TestCase):
    def test_end_of_week_is_1056_with_todays_numbers(self):
        clock = WW.week_clock(NOW)
        b = board()
        m = WW.money_card(b, WW.board_cells(b, clock["key"]), clock, RATES["weekly_net"], [])
        self.assertAlmostEqual(m["goal"]["end_of_week"], 837 + (466.67 - 247.5), places=2)      # $1,056.17, not $1,304
        self.assertEqual(m["rest_goals"], [466.67, 66.67])     # Nov 30 = 1 November day at November's $2,000 / 30
        self.assertAlmostEqual(m["goal"]["month_end"], 1056.17 + 466.67 + 66.67, places=2)


class Heists(unittest.TestCase):
    def test_progress_pace_and_accepted(self):
        clock = WW.week_clock(NOW)
        out = WW.heists([{"text": "a", "accepted": {"by": "Vincent", "at": "t"}}, {"text": "b"}],
                        [{"i": 0, "text": "Post 42 Reels", "kpi": "reels_posted", "now": 7.0, "target": 42.0},
                         {"i": 1, "text": "Stage A", "kpi": "manual", "now": 0.0, "target": 1.0}], clock)
        self.assertEqual(out[0]["accepted"]["by"], "Vincent")
        self.assertAlmostEqual(out[0]["pace"], 7 / clock["gone"] * 7)
        self.assertIsNone(out[1]["pace"])
        self.assertIsNone(out[1]["accepted"])

    def test_next_week_without_draft_says_so(self):
        nw = WW.next_week(None, {"plan": "batches Thu"})
        self.assertEqual((nw["draft"], nw["text"], nw["plan_note"]), (False, "no COS draft yet", "batches Thu"))
        nw = WW.next_week({"top3": [{"text": "x"}], "by": "COS"}, None)
        self.assertTrue(nw["draft"])


class Auth(unittest.TestCase):
    def test_signed_out_gets_403(self):
        self.assertEqual(WW.view(None, NOW)[1], 403)
        self.assertEqual(WW.post(None, {"op": "accept_heist", "i": 0}, NOW)[1], 403)

    def test_elle_cannot_write(self):
        for op in ("accept_goals", "edit_goal", "add_goal", "accept_heist", "add_heist", "accept_next"):
            self.assertEqual(WW.post("Elle", {"op": op, "model": "M1", "i": 0}, NOW)[1], 403, op)

    def test_unknown_op(self):
        self.assertEqual(WW.post("Vincent", {"op": "nope"}, NOW)[1], 400)


class Writes(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._tool, self._mut = WW._tool, WW._wt_mutate

        def tool(name, args):
            self.calls.append((name, args))
            return {"ok": True, "change": {"goal": f"g-new{len(self.calls)}"}}
        WW._tool = tool
        self.rec = {"top3": [{"text": "a"}, {"text": "b"}]}
        WW._wt_mutate = lambda key, fn: fn(self.rec)

    def tearDown(self):
        WW._tool, WW._wt_mutate = self._tool, self._mut

    def test_accept_turns_plan_rows_into_her_signed_goals(self):
        rows = [{"metric": "reels_per_day", "label": "Reels posted", "metric_target": 6.0, "goal_id": None},
                {"metric": "views", "label": "Views", "metric_target": 40833.33, "goal_id": "g-old"}]
        out = WW.accept_goals("Vincent", "M1", rows, "2026-11-16", "Scarlett")
        names = [c[0] for c in self.calls]
        self.assertEqual(names, ["goal_create", "goal_sign"])
        create = self.calls[0][1]
        self.assertEqual((create["model"], create["metric"], create["target"], create["draft"], create["period"]),
                         ("M1", "reels_per_day", 6.0, False, {"kind": "week", "week": "2026-11-16"}))
        self.assertEqual(self.calls[1][1]["goal_ids"], ["g-new1", "g-old"])
        self.assertEqual(self.calls[1][1]["signed_by"], "Vincent")
        self.assertTrue(self.calls[1][1]["owner_instruction"])
        self.assertEqual(out["signed"], ["g-new1", "g-old"])

    def test_accept_heist_sets_flag(self):
        out, code = WW.post("Vincent", {"op": "accept_heist", "i": 1}, NOW)
        self.assertEqual(code, 200)
        self.assertEqual(self.rec["top3"][1]["accepted"]["by"], "Vincent")
        self.assertNotIn("accepted", self.rec["top3"][0])

    def test_accept_heist_out_of_range(self):
        self.assertEqual(WW.post("Vincent", {"op": "accept_heist", "i": 5}, NOW)[1], 400)

    def test_accept_next_needs_a_draft(self):
        self.rec = {"top3": []}
        WW._wt_mutate = lambda key, fn: fn(self.rec)
        out, code = WW.post("Vincent", {"op": "accept_next"}, NOW)
        self.assertEqual(code, 400)
        self.assertIn("no COS draft", out["error"])


@unittest.skipUnless(JS.exists(), "page math not deployed next to the tests")
class SliderMath(unittest.TestCase):
    """The page's what-if slider recomputes with the same math as the engine (no writes)."""

    def js(self, reels, stories, days=7):
        code = (f"const M=require({json.dumps(str(JS))});"
                f"process.stdout.write(JSON.stringify(M.funnel({json.dumps(RATES)},{reels},{stories},{days})))")
        return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20, check=True).stdout)

    def test_same_as_engine(self):
        for reels, stories in ((42, 3), (10, 0), (0, 5), (120, 3)):
            want, got = P.funnel(RATES, reels, stories), self.js(reels, stories)
            for k in ("views", "reach", "profile_visits", "taps", "fans", "first_buyers", "repeat_buyers", "whales", "net"):
                for e in ("lo", "mid", "hi"):
                    if want[k][e] is None:
                        self.assertIsNone(got[k][e], (k, e))
                    else:
                        self.assertAlmostEqual(got[k][e], want[k][e], places=6, msg=(reels, stories, k, e))
                self.assertEqual(got[k]["tag"], want[k]["tag"], k)

    def test_row_projection_after_slider(self):
        code = (f"const M=require({json.dumps(str(JS))});"
                f"process.stdout.write(JSON.stringify(M.rowProj('views', 1000, M.funnel({json.dumps(RATES)}, 20, 0, 7), 30)))")
        got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20, check=True).stdout)
        self.assertEqual((got["lo"], got["mid"], got["hi"]), (1000 + 20 * 150, 1000 + 20 * 300, 1000 + 20 * 800))


if __name__ == "__main__":
    unittest.main(verbosity=1)
