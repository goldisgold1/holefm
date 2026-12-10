"""start-model-1122: "Start a model" = one new model (draft, through the models create path) + the heist "Launch <name>" on the
Week Board with the steps Vincent assigned in step 2 (Vincent Nov 22: "When i start a model can i assign the task to a date? Not
automatically, add that step in between so i can assign task"). Vincent only; same request_id = one model + one heist; dated + timed
steps are pins (the planner never moves them); undated steps go to Later; one heist part per week; undo within 10 min.
Every store here is a fake: no real model, heist, pin or day plan is touched.
Run: sudo -u admin python3 tests/test_model_start_1122.py"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["MODEL_START_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core")]
import model_start as MS  # noqa: E402

TPL = json.loads((ROOT / "state" / "model_launch_template.json").read_text(encoding="utf-8"))
STEPS = MS.check_template(TPL)
SUN = date(2026, 11, 22)          # a Sunday: the window is Sun Nov 22 .. Sun Nov 29 (this week + next, as week_targets allows)
WED = date(2026, 11, 18)          # a Wednesday: the suggestions span two weeks
NOW = datetime(2026, 11, 22, 5, 0, tzinfo=timezone.utc)
OKRS = ["Add 2 new Production clusters (4 total) and start Stage B", "Reach 5 qualified accounts and $3,000 NET"]


class Fake:
    """The outside world: models store, Week Board weeks, week_clock pins, Daily Planner items, day load."""

    def __init__(self, weeks=None, load=None, fail_board=False, fail_pin=False):
        self.weeks = weeks or {}
        self.models = {"M1": {"name": "Scarlett", "status": "live"}, "M2": {"name": "Vivian", "status": "draft"}}
        self.created, self.retired, self.items_off, self.pins, self.unpinned = [], [], [], {}, []
        self.load = load or {}
        self.fail_board, self.fail_pin = fail_board, fail_pin

    def deps(self):
        def create_model(person, name, notes):
            mid = f"M{len(self.models) + 1}"
            self.models[mid] = {"name": name, "status": "draft", "about": notes}
            self.created.append(mid)
            return mid

        def mutate(week, fn):
            if self.fail_board:
                raise OSError("board store down")
            rec = copy.deepcopy(self.weeks.get(week) or {"top3": [], "fix": "", "tasks": []})
            rec.setdefault("tasks", [])
            out = fn(rec)
            self.weeks[week] = rec
            return out

        def pin(person, key, ds, s, e):
            if self.fail_pin:
                raise OSError("clock store down")
            self.pins[(person, key)] = (ds, s, e)

        def unpin(person, ds, key):
            self.unpinned.append((person, key))
            self.pins.pop((person, key), None)

        return {"create_model": create_model, "mutate": mutate, "okrs": lambda mon: list(OKRS),
                "read_week": lambda week: copy.deepcopy(self.weeks.get(week) or {}),
                "models": lambda: dict(self.models), "setup_count": lambda mid: 11,
                "retire_model": lambda mid, person, why: (self.retired.append(mid), self.models[mid].update(status="retired")),
                "item_off": lambda iid: self.items_off.append(iid), "pin": pin, "unpin": unpin,
                "caps": lambda: {"Vincent": 2, "Elle": 4}, "day_load": lambda person, ds: self.load.get((person, ds), 0)}


def rows(today=SUN, **over):
    """Step 2 as it opens (suggested from tomorrow), then his changes: key -> {field: value}."""
    out = MS.suggest(STEPS, today, TPL["caps"])
    for r in out:
        r.update(over.get(r["key"].replace("-", "_"), {}))
    return out


def start(f, rid="req-000001", name="Ava", person="Vincent", rs=None, notes="", today=SUN):
    return MS.start(person, name, notes, rid, rs if rs is not None else rows(today), today=today, now=NOW, deps=f.deps())


def tasks_of(f, week):
    return {k["step"]: k for k in (f.weeks.get(week) or {}).get("tasks", []) if k.get("step")}


class Template(unittest.TestCase):
    def test_template_is_valid(self):
        self.assertEqual(len(STEPS), 14)
        for s in STEPS:
            self.assertGreaterEqual(s["minutes"], 30, s["key"])
            self.assertIn(s["owner"], MS.OWNERS, s["key"])
            self.assertTrue(s["link"].startswith("/assets/hole/"), s["key"])

    def test_sop_order(self):
        order = ["ws-desire", "ws-face", "ws-persona", "ws-position", "ws-bet", "photos", "looks", "poscards", "page", "accounts",
                 "stories", "stagea"]
        self.assertEqual([s["key"] for s in STEPS if s["key"] in order], order)

    def test_bad_template_refused(self):
        for k, v in (("minutes", 15), ("after", ["nope"]), ("owner", "Bob")):
            bad = copy.deepcopy(TPL)
            bad["steps"][1][k] = v
            with self.assertRaises(ValueError):
                MS.check_template(bad)


class Suggest(unittest.TestCase):
    def test_suggestions_keep_order_caps_and_window(self):
        rs = MS.suggest(STEPS, SUN, TPL["caps"])
        day = {r["key"]: r["day"] for r in rs}
        self.assertEqual(min(day.values()), "2026-11-23")      # from tomorrow
        for s in STEPS:
            for a in s["after"]:
                self.assertLessEqual(day[a], day[s["key"]])
        self.assertTrue(all(r["time"] is None for r in rs))     # no time is ever guessed
        per = {}
        for r in rs:
            per[(r["day"], MS._group(r["owner"]))] = per.get((r["day"], MS._group(r["owner"])), 0) + 1
        self.assertTrue(all(n <= TPL["caps"][g] for (_, g), n in per.items()))

    def test_spread_from_a_date_and_clamp(self):
        rs = MS.suggest(STEPS, SUN, TPL["caps"], start_from=date(2026, 11, 27))
        self.assertEqual(rs[0]["day"], "2026-11-27")
        self.assertTrue(all(r["day"] <= "2026-11-29" for r in rs))    # never past next Sunday
        rs = MS.suggest(STEPS, SUN, TPL["caps"], start_from=date(2026, 11, 1))
        self.assertEqual(rs[0]["day"], "2026-11-22")                  # never before today


class Rows(unittest.TestCase):
    def test_his_edits_are_checked(self):
        bad = [{"ws_desire": {"minutes": 20}}, {"ws_desire": {"owner": "Bob"}}, {"ws_desire": {"day": "2026-11-30"}},
               {"ws_desire": {"day": "2026-11-21"}}, {"ws_desire": {"day": None, "time": "09:00"}}, {"ws_desire": {"time": "9am"}},
               {"ws_desire": {"time": "23:45", "minutes": 30}}]
        for b in bad:
            with self.assertRaises(ValueError, msg=str(b)):
                MS.check_rows(rows(**b), STEPS, SUN)
        r = rows()
        with self.assertRaises(ValueError):
            MS.check_rows(r[:-1], STEPS, SUN)                          # a step missing
        with self.assertRaises(ValueError):
            MS.check_rows(r + [r[0]], STEPS, SUN)                      # a step twice
        ok = MS.check_rows(rows(ws_desire={"owner": "elle", "day": None}), STEPS, SUN)
        self.assertEqual((ok[0]["owner"], ok[0]["day"]), ("Elle", None))

    def test_over_cap_warning_on_the_row(self):
        f = Fake(load={("Vincent", "2026-11-23"): 2})                 # his Monday is already full (cap 2)
        p = MS.preview("Vincent", rows(ws_desire={"time": "09:00"}), today=SUN, deps=f.deps())
        self.assertIn("ws-desire", p["warnings"])
        self.assertIn("Allowed", p["warnings"]["ws-desire"])
        self.assertNotIn("Give it a time", p["warnings"]["ws-desire"])
        self.assertIn("Give it a time", p["warnings"]["ws-face"])     # same day, no time: told how to pin it
        self.assertNotIn("looks", p["warnings"])
        self.assertEqual(f.created, [])                                # preview writes nothing
        self.assertEqual(f.weeks, {})
        with self.assertRaises(PermissionError):
            MS.preview("Elle", rows(), today=SUN, deps=f.deps())


class StartFlow(unittest.TestCase):
    def setUp(self):
        MS._reset_for_tests()

    def test_vincent_only(self):
        f = Fake()
        for who in ("Elle", None, "chief", "rosie"):
            with self.assertRaises(PermissionError):
                start(f, person=who)
        self.assertEqual((f.created, f.weeks, f.pins), ([], {}, {}))

    def test_name_required_and_unique(self):
        f = Fake()
        for bad in ("", " ", "A", "vivian"):
            with self.assertRaises(ValueError):
                start(f, name=bad)
        self.assertEqual(f.created, [])

    def test_one_model_one_heist_one_week(self):
        f = Fake()
        r = start(f, notes="Petite brunette, gamer girl")
        self.assertEqual((f.created, r["model"], r["state"]), (["M3"], "M3", "launching"))
        self.assertEqual(f.models["M3"]["status"], "draft")
        rec = f.weeks["2026-11-23"]
        self.assertEqual(len(rec["top3"]), 1)
        t = rec["top3"][0]
        self.assertEqual((t["text"], t["kpi"], t["target"], t["model"], t["okr"]), ("Launch Ava", "model_setup:M3", 11.0, "M3", OKRS[1]))
        self.assertEqual(len(rec["tasks"]), 14)
        for k in rec["tasks"]:
            self.assertEqual((k["obj"], k["created_by"]), (0, "Vincent"))
            self.assertGreaterEqual(k["minutes"], 30)
            self.assertIn("Ava", k["text"])
            self.assertIn(k["link"], k["notes"])

    def test_dates_are_his_not_moved(self):
        f = Fake()
        start(f, rs=rows(ws_desire={"day": "2026-11-26"}, looks={"owner": "Vincent"}))
        tk = tasks_of(f, "2026-11-23")
        self.assertEqual(tk["ws-desire"]["day"], "2026-11-26")
        self.assertEqual(tk["looks"]["owner"], "Vincent")

    def test_timed_steps_are_pinned_like_his_own_moves(self):
        f = Fake()
        r = start(f, rs=rows(ws_desire={"time": "09:00", "minutes": 45}, looks={"time": "13:30"}, qual={"time": "10:00"}))
        tk = tasks_of(f, "2026-11-23")
        self.assertEqual(f.pins[("Vincent", "wt:" + tk["ws-desire"]["id"])], ("2026-11-23", "09:00", "09:45"))
        self.assertEqual(f.pins[("Elle", "wt:" + tk["looks"]["id"])][1:], ("13:30", "14:30"))
        self.assertNotIn(("rosie", "wt:" + tk["qual"]["id"]), f.pins)      # a bot has no clock: its day wakes it
        self.assertEqual(len(f.pins), 2)
        self.assertEqual(len(r["pins"]), 2)
        self.assertNotIn("due", tk["ws-desire"])                            # pinned: the pin holds it

    def test_date_without_time_is_held_to_that_day(self):
        f = Fake()
        start(f)
        tk = tasks_of(f, "2026-11-23")
        self.assertEqual(tk["ws-face"]["due"], tk["ws-face"]["day"])         # the planner may pick the time, never another day
        self.assertEqual(f.pins, {})

    def test_undated_steps_go_to_later(self):
        f = Fake()
        r = start(f, rs=rows(stories={"day": None}, qual={"day": None}))
        tk = tasks_of(f, "2026-11-23")
        self.assertEqual((tk["stories"]["day"], tk["qual"]["day"]), ("", ""))  # no day = day_shape Later ("no day set yet")
        self.assertNotIn("due", tk["stories"])
        self.assertEqual(sorted(r["later"]), ["qual", "stories"])

    def test_all_undated_sits_on_this_week(self):
        f = Fake()
        r = start(f, rs=[{**x, "day": None} for x in rows()])
        self.assertEqual([h["week"] for h in r["heists"]], ["2026-11-16"])
        self.assertTrue(all(k["day"] == "" for k in f.weeks["2026-11-16"]["tasks"]))

    def test_two_weeks_two_parts(self):
        f = Fake()
        rs = rows(WED, stories={"day": None}, qual={"time": "10:00"})
        wk2 = sorted(r["key"] for r in rs if r["day"] and r["day"] >= "2026-11-23")
        self.assertTrue(wk2)
        r = start(f, rs=rs, today=WED)
        self.assertEqual([(h["week"], h["title"]) for h in r["heists"]],
                         [("2026-11-16", "Launch Ava · wk1"), ("2026-11-23", "Launch Ava · wk2")])
        self.assertEqual(sorted(tasks_of(f, "2026-11-23")), wk2)
        self.assertIn("stories", tasks_of(f, "2026-11-16"))                  # undated: with the first part
        self.assertEqual(len(tasks_of(f, "2026-11-16")) + len(wk2), 14)
        self.assertTrue(all(k["obj"] == 0 for k in f.weeks["2026-11-23"]["tasks"]))
        self.assertEqual(f.weeks["2026-11-23"]["top3"][0]["kpi"], "model_setup:M3")

    def test_double_click_is_one(self):
        f = Fake()
        a = start(f, rs=rows(ws_desire={"time": "09:00"}))
        b = start(f, rs=rows(ws_desire={"time": "11:00"}))                 # the second click never changes the first
        self.assertTrue(b["replayed"])
        self.assertEqual((a["model"], a["task_ids"]), (b["model"], b["task_ids"]))
        self.assertEqual(f.created, ["M3"])
        self.assertEqual((len(f.weeks["2026-11-23"]["top3"]), len(f.weeks["2026-11-23"]["tasks"]), len(f.pins)), (1, 14, 1))

    def test_existing_heists_untouched(self):
        old = {"top3": [{"text": "Start Stage A on NC9", "okr": OKRS[0], "kpi": "manual", "target": 1.0, "model": "M1"}],
               "fix": "", "tasks": [{"id": "aaaa1111", "obj": 0, "text": "Pick NC9", "owner": "Vincent", "day": "2026-11-24"}]}
        f = Fake(weeks={"2026-11-23": copy.deepcopy(old)})
        start(f)
        rec = f.weeks["2026-11-23"]
        self.assertEqual((rec["top3"][0], rec["tasks"][0]), (old["top3"][0], old["tasks"][0]))
        self.assertTrue(all(k["obj"] == 1 for k in rec["tasks"][1:]))

    def test_full_week_refused_before_any_write(self):
        full = {"top3": [{"text": f"T{i}", "okr": OKRS[0], "kpi": "manual"} for i in range(3)], "fix": "", "tasks": []}
        f = Fake(weeks={"2026-11-23": copy.deepcopy(full)})
        with self.assertRaises(ValueError) as e:
            start(f, rs=rows(WED, ws_desire={"time": "09:00"}), today=WED)  # only wk2 is full: nothing at all is written
        self.assertIn("3 heists", str(e.exception))
        self.assertEqual((f.created, f.pins), ([], {}))
        self.assertNotIn("2026-11-16", f.weeks)
        f2 = Fake(weeks={"2026-11-23": {"top3": [{"text": "T", "okr": OKRS[0]}], "fix": "",
                                        "tasks": [{"id": f"t{i:07d}", "obj": 0, "owner": "Elle"} for i in range(35)]}})
        with self.assertRaises(ValueError):
            start(f2)
        self.assertEqual(f2.created, [])

    def test_halfway_failures_resume_with_the_same_request(self):
        f = Fake(fail_board=True)
        with self.assertRaises(OSError):
            start(f, rs=rows(ws_desire={"time": "09:00"}))
        self.assertEqual(f.created, ["M3"])
        f.fail_board, f.fail_pin = False, True
        with self.assertRaises(OSError):
            start(f)                                                           # rows of the FIRST press are used on resume
        self.assertEqual(len(f.weeks["2026-11-23"]["top3"]), 1)
        f.fail_pin = False
        r = start(f)
        self.assertEqual((f.created, r["model"], len(f.weeks["2026-11-23"]["top3"]), len(f.weeks["2026-11-23"]["tasks"])), (["M3"], "M3", 1, 14))
        self.assertEqual(len(f.pins), 1)
        self.assertEqual(list(f.pins.values())[0][1], "09:00")

    def test_a_new_request_cannot_reuse_the_name(self):
        f = Fake()
        start(f)
        with self.assertRaises(ValueError):
            start(f, rid="req-000002")


class Undo(unittest.TestCase):
    def setUp(self):
        MS._reset_for_tests()

    def test_undo_inside_ten_minutes(self):
        old = {"top3": [{"text": "Keep me", "okr": OKRS[0], "kpi": "manual"}], "fix": "",
               "tasks": [{"id": "keep0001", "obj": 0, "text": "keep", "owner": "Elle", "day": "2026-11-24"}]}
        f = Fake(weeks={"2026-11-23": copy.deepcopy(old)})
        r = start(f, rs=rows(ws_desire={"time": "09:00"}, qual={"day": "2026-11-22"}))   # qual on this Sunday: a wk1 part
        f.weeks["2026-11-23"]["tasks"][1]["day_items"] = {"2026-11-23": {"id": "item1"}}
        f.weeks["2026-11-23"]["top3"].append({"text": "Added later", "okr": OKRS[0], "kpi": "manual"})
        f.weeks["2026-11-23"]["tasks"].append({"id": "late0001", "obj": 2, "text": "later", "owner": "Elle", "day": "2026-11-25"})
        u = MS.undo("Vincent", r["request_id"], now=NOW + timedelta(minutes=9), deps=f.deps())
        self.assertTrue(u["undone"])
        rec = f.weeks["2026-11-23"]
        self.assertEqual([t["text"] for t in rec["top3"]], ["Keep me", "Added later"])
        self.assertEqual({k["id"]: k["obj"] for k in rec["tasks"]}, {"keep0001": 0, "late0001": 1})
        self.assertEqual((f.weeks["2026-11-16"]["top3"], f.weeks["2026-11-16"]["tasks"]), ([], []))
        self.assertEqual((f.retired, f.items_off, f.pins), (["M3"], ["item1"], {}))
        again = MS.undo("Vincent", r["request_id"], now=NOW + timedelta(minutes=9), deps=f.deps())
        self.assertTrue(again["replayed"])
        self.assertEqual(f.retired, ["M3"])

    def test_undo_too_late_or_not_vincent(self):
        f = Fake()
        r = start(f)
        with self.assertRaises(PermissionError):
            MS.undo("Elle", r["request_id"], now=NOW, deps=f.deps())
        with self.assertRaises(ValueError):
            MS.undo("Vincent", r["request_id"], now=NOW + timedelta(minutes=11), deps=f.deps())
        with self.assertRaises(ValueError):
            MS.undo("Vincent", "req-unknown1", now=NOW, deps=f.deps())
        self.assertEqual(f.retired, [])

    def test_replay_after_undo_does_not_restart(self):
        f = Fake()
        r = start(f)
        MS.undo("Vincent", r["request_id"], now=NOW + timedelta(minutes=1), deps=f.deps())
        self.assertTrue(start(f)["undone"])
        self.assertEqual(f.created, ["M3"])


class Api(unittest.TestCase):
    def setUp(self):
        MS._reset_for_tests()

    def test_get_hides_the_button_from_elle(self):
        self.assertFalse(MS.api_get("Elle")[0]["can_start"])
        self.assertNotIn("rows", MS.api_get("Elle")[0])
        self.assertEqual(MS.api_get(None)[1], 401)
        v = MS.api_get("Vincent", today=SUN, start_from="2026-11-25")[0]
        self.assertTrue(v["can_start"])
        self.assertEqual((len(v["rows"]), v["rows"][0]["day"], v["window"]), (14, "2026-11-25", ["2026-11-22", "2026-11-29"]))

    def test_post_codes(self):
        f = Fake()
        self.assertEqual(MS.api_post({"op": "start", "name": "Ava", "request_id": "req-000001", "rows": rows()}, "Elle", deps=f.deps())[1], 403)
        self.assertEqual(MS.api_post({"op": "start", "name": "", "request_id": "req-000001", "rows": rows()}, "Vincent", deps=f.deps())[1], 400)
        self.assertEqual(MS.api_post({"op": "nope"}, "Vincent", deps=f.deps())[1], 400)
        self.assertEqual(f.created, [])

    def test_launching_list(self):
        f = Fake()
        r = start(f)
        self.assertEqual(MS.api_get("Elle")[0]["launching"], ["M3"])       # Elle sees her Launching state, never the button
        MS.undo("Vincent", r["request_id"], now=NOW + timedelta(minutes=1), deps=f.deps())
        self.assertEqual(MS.api_get("Vincent", today=SUN)[0]["launching"], [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
