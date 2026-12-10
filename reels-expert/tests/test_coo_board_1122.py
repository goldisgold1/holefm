"""COO Board v4 (Vincent Nov 22 "And start making these now u have my approval", mockup docs/mockups/coo-board-v4.html).

Elle's home: Do now, Your top 3 (Rosie's MITs), Your workflow (5 steps, the stuck one red, causes with owner, lanes), Your day
(her day-plan blocks, Open + Done) and This week. core/coo_hud.board() is pure: it only re-reads the COO view (build()), her
Daily Planner day (game_events.build_planner shape) and the pipeline card (pipeline_view). A missing record is None / "not on
record", never a guess. Ticks are only Elle's (the same day_planner.tick store as her check-in, R-CHECKIN)."""
import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "core"))
sys.path.insert(0, str(HERE))
import coo_hud as CH  # noqa: E402
import test_coo_hud_1122 as BASE  # noqa: E402

NOW = BASE.NOW   # Sun Nov 22 10:30 ICT

PLANNER = {"date": "2026-11-22", "steps": [
    {"id": "sop:am-planner", "part": "am", "title": "Open the planner", "how": "", "time": "", "minutes": 1, "link": "", "done": True},
    {"id": "review", "part": "day", "title": "Review finished Reels", "how": "Done when every Reel is ticked", "time": "09:30-10:00",
     "minutes": 30, "link": "https://bot.holeacquisition.com/review/", "done": False},
    {"id": "ops", "part": "day", "title": "Accounts and logins with Rosie", "how": "", "time": "10:00-11:00", "minutes": 60,
     "link": "https://dashboard.holeacquisition.com/#conquer/coo", "done": True},
    {"id": "study", "part": "day", "title": "Read the how-to card", "how": "", "time": "11:30-11:45", "minutes": 15,
     "link": "https://evil.example/x", "done": False},
    {"id": "checkin", "part": "day", "title": "Evening check-in: tick what you did", "how": "", "time": "18:30-18:35", "minutes": 5,
     "link": "https://dashboard.holeacquisition.com/#day/evening", "done": False},
    {"id": "sop:pm-checkin", "part": "pm", "title": "Check-in", "how": "", "time": "", "minutes": 5, "link": "#day/evening", "done": False}]}

PIPE = {"strip": [{"key": "sourcing", "name": "Sourcing", "value": "521", "sub": "to sort", "stuck": False},
                  {"key": "making", "name": "Making", "value": "18/26", "sub": "finished", "stuck": True},
                  {"key": "review", "name": "Review", "value": "18", "sub": "waiting", "stuck": False},
                  {"key": "posting", "name": "Posting", "value": "0", "sub": "posted · 31 h dry", "stuck": False}],
        "stuck": {"key": "making", "station": "Making", "text": "55 Reels wait for a free worker", "owner": "Producer", "yours": False},
        "rows": [{"key": "making", "station": "Making", "text": "55 Reels wait for a free worker", "owner": "Producer", "yours": False},
                 {"key": "posting", "station": "Posting", "text": "no Reel posted in 31 hours", "owner": "Publisher", "yours": False},
                 {"key": "views", "station": "Views", "text": "Pixel: routine OFF", "owner": "Elle", "yours": True},
                 {"key": "views", "station": "Views", "text": "views low", "owner": "Analyst", "yours": False}]}


def view(viewer="Elle", src=None):
    v = CH.build(copy.deepcopy(BASE.SRC if src is None else src), NOW, infer=BASE.infer)
    return CH._decorate(v, viewer)


def board(viewer="Elle", src=None, planner=PLANNER, pipe=PIPE):
    return CH.board(view(viewer, src), copy.deepcopy(planner), copy.deepcopy(pipe), NOW)


class Inputs(unittest.TestCase):
    def test_inputs_carry_the_rows_behind_each_count(self):
        i = view()["inputs"]
        self.assertEqual(i["reels_rows"], [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14},
                                           {"cluster": "NC13", "have": 0, "need": 14}])
        self.assertEqual(i["carousel_rows"], [{"cluster": "CC4", "need": 2}, {"cluster": "CC5", "need": 2}, {"cluster": "CC6", "need": 2}])
        self.assertEqual([(r["type"], r["need"]) for r in i["story_rows"]], [("scenery_daily", 14), ("selfie", 14), ("cta_selfie", 0)])


class Board(unittest.TestCase):
    def test_sections_in_page_order(self):
        self.assertEqual(list(board()), ["ok", "person", "viewer", "can_tick", "read_ict", "strip", "do_now", "top3", "workflow",
                                         "review", "accounts", "lanes", "day", "week", "folds"])

    def test_do_now_one_button_each_from_records(self):
        d = {r["key"]: r for r in board()["do_now"]}
        self.assertEqual(list(d), ["review", "stories", "accounts", "setup:ig_19", "bonus"])
        self.assertEqual((d["review"]["title"], d["review"]["sub"], d["review"]["btn"], d["review"]["open"], d["review"]["tone"]),
                         ("16 Reels wait for you", "Stage A 9 · Production 7 · oldest first", "Review", "review", "red"))
        self.assertEqual((d["stories"]["btn"], d["stories"]["open"]), ("Sourcing", "sourcing"))
        self.assertIn("28", d["stories"]["title"] + d["stories"]["sub"])
        self.assertEqual((d["accounts"]["btn"], d["accounts"]["open"], d["accounts"]["tone"]), ("+ Start", "accounts", "gold"))
        self.assertIn("Scarlett: 13", d["accounts"]["sub"])
        self.assertEqual((d["setup:ig_19"]["title"], d["setup:ig_19"]["btn"]), ("IG19 setup: 3 steps left", "Checklist"))
        self.assertEqual((d["bonus"]["title"], d["bonus"]["btn"], d["bonus"]["open"]), ("Bonus: 2 Reels to clear for Facebook", "Bonus", "bonus"))

    def test_nothing_waiting_means_no_card(self):
        src = copy.deepcopy(BASE.SRC)
        for t in ("stage_a", "production"):
            src["review"][t] = BASE.review_snap(0)
        src["bonus"]["waiting"] = 0
        keys = [r["key"] for r in board(src=src)["do_now"]]
        self.assertNotIn("review", keys)
        self.assertNotIn("bonus", keys)

    def test_top3_is_rosies_mits_never_an_example(self):
        t = board()["top3"]
        self.assertEqual(t, {"by": "Rosie", "items": ["Get the Pixel reads back today", None, None]})

    def test_workflow_five_steps_review_stuck_on_elle(self):
        w = board()["workflow"]
        self.assertEqual([s["key"] for s in w["steps"]], ["inputs", "making", "review", "posting", "accounts"])
        s = {x["key"]: x for x in w["steps"]}
        self.assertEqual((s["review"]["value"], s["review"]["state"], s["review"]["owner"]), ("63", "stuck", "Elle"))   # 16 Reels + 47 Stories
        self.assertEqual((s["posting"]["value"], s["posting"]["small"], s["posting"]["state"]), ("0", "/28", "stuck"))
        self.assertEqual((s["making"]["value"], s["making"]["state"], s["making"]["owner"]), ("18/26", "stuck", "Producer"))
        self.assertEqual((s["inputs"]["value"], s["inputs"]["state"]), ("3", "warn"))
        self.assertEqual((s["accounts"]["value"], s["accounts"]["small"], s["accounts"]["state"]), ("2", "/4", "warn"))
        st = w["stuck"]
        self.assertEqual((st["key"], st["owner"]), ("review", "Elle"))   # hers first, even though Making is stuck earlier
        self.assertEqual(st["title"], "63 items wait: 16 Reels, 47 Stories")
        self.assertEqual(st["downstream"], "Posting waits on it: 0 of 28 Reels out this week")

    def test_causes_carry_an_owner_and_mark_hers(self):
        c = board()["workflow"]["causes"]
        texts = [r["text"] for r in c]
        self.assertIn("Review · 16 Reels (Stage A 9, Production 7)", texts)
        self.assertIn("Inputs · Reels clusters short: NC9 1/14 · NC11 0/14 · NC13 0/14", texts)
        self.assertIn("Inputs · Carousels: 6 needed (CC4 2 · CC5 2 · CC6 2)", texts)
        self.assertIn("Making · 55 Reels wait for a free worker", texts)
        self.assertIn("Posting · no Reel posted in 31 hours", texts)
        self.assertIn("Posting · Pixel: routine OFF", texts)          # a Views cause that is hers
        self.assertNotIn("Posting · views low", texts)                # a Views cause that is not hers stays on Vincent's card
        for r in c:
            self.assertTrue(r["owner"], r)
            self.assertEqual(r["yours"], r["owner"] in ("you", "you + Vincent"), r)
        self.assertEqual(next(r for r in c if r["text"].startswith("Making"))["owner"], "Producer")

    def test_lanes(self):
        lanes = {l["key"]: l for l in board()["lanes"]}
        self.assertEqual(list(lanes), ["reels", "stories", "carousels", "bonus", "accounts", "taps"])
        self.assertEqual((lanes["reels"]["value"], lanes["reels"]["state"]), ("0 / 28 posted", "red"))
        self.assertEqual(lanes["accounts"]["value"], "2 / 4 qualified")
        self.assertEqual(lanes["bonus"]["value"], "2 to clear")
        for l in lanes.values():
            self.assertTrue(l["open"])

    def test_day_is_her_plan_blocks_with_open_and_done(self):
        d = board()["day"]
        self.assertEqual([b["id"] for b in d["blocks"]], ["review", "ops", "study", "checkin"])   # the day's blocks, not the runs
        b = {x["id"]: x for x in d["blocks"]}
        self.assertEqual((d["done"], d["of"], d["minutes"], d["minutes_done"]), (1, 4, 110, 60))
        self.assertEqual(d["now_id"], "review")
        self.assertEqual(b["review"]["open"], {"key": "review"})        # R-COO-OPS: Review lives on the COO HUD
        self.assertEqual(b["ops"]["open"], {"url": "https://dashboard.holeacquisition.com/#conquer/coo", "title": "Accounts and logins with Rosie"})
        self.assertIsNone(b["study"]["open"])                         # a link to anywhere else opens nothing
        self.assertTrue(b["ops"]["done"])

    def test_only_elle_ticks(self):
        self.assertTrue(board("Elle")["can_tick"])
        self.assertFalse(board("Vincent")["can_tick"])
        self.assertEqual(board("Vincent")["person"], "Elle")

    def test_missing_records_say_not_on_record(self):
        src = {k: None for k in BASE.SRC}
        src["now_s"] = NOW.timestamp()
        b = board(src=src, planner=None, pipe=None)
        s = {x["key"]: x for x in b["workflow"]["steps"]}
        for k in ("inputs", "making", "review", "posting", "accounts"):
            self.assertIsNone(s[k]["value"], k)
            self.assertEqual(s[k]["state"], "na", k)
        self.assertIsNone(b["workflow"]["stuck"])
        self.assertEqual(b["day"]["blocks"], [])
        self.assertEqual(b["day"]["note"], CH.NOR)
        self.assertEqual(b["top3"]["items"], [None, None, None])
        self.assertEqual(b["do_now"], [])
        for l in b["lanes"]:
            self.assertIsNone(l["value"], l)

    def test_week_rows_with_dates(self):
        w = board()["week"]
        self.assertEqual([r["key"] for r in w], ["w-review", "w-pulse", "w-accounts", "stories"])
        r = {x["key"]: x for x in w}
        self.assertEqual((r["w-review"]["date"], r["w-pulse"]["date"], r["w-accounts"]["date"]), ("Nov 23", "Nov 26", "Nov 27"))
        self.assertEqual(r["w-pulse"]["carried"], 3)
        self.assertEqual(r["stories"]["when"], "now")                 # 28 Stories needed for the next 14 days

    def test_v8_cards_big_numbers(self):
        b = board()
        self.assertEqual([(r["key"], r["n"]) for r in b["do_now"]],
                         [("review", 16), ("stories", 28), ("accounts", 13), ("setup:ig_19", 3), ("bonus", 2)])
        self.assertEqual({k: b["review"][k] for k in ("reels", "stories", "remakes", "bonus")}, {"reels": 16, "stories": 47, "remakes": 5, "bonus": 2})
        a = b["accounts"]
        self.assertEqual((a["qualified"], a["target"], a["on_way"], a["make"], a["rate_pct"]), (2, 4, 1, 13, 14))
        self.assertEqual(a["setups"], [{"label": "IG19", "left": 3, "day": 17}])
        f = {x["key"]: x for x in b["folds"]}
        self.assertEqual(list(f), ["sourcing", "posts", "bonus", "taps", "music"])
        self.assertEqual(f["sourcing"]["sum"], "3 clusters short · 6 carousels")
        self.assertIn("Reels clusters short: NC9 1/14", f["sourcing"]["rows"])
        self.assertEqual(f["music"]["sum"], "1 tracks")
        self.assertTrue(f["posts"]["sum"].startswith("0/28"))

    def test_v8_missing_cards_say_not_on_record(self):
        src = {k: None for k in BASE.SRC}
        src["now_s"] = NOW.timestamp()
        b = board(src=src, planner=None, pipe=None)
        self.assertIsNone(b["accounts"]["qualified"])
        self.assertIsNone(b["review"]["reels"])
        self.assertEqual({x["key"]: x["sum"] for x in b["folds"]}["music"], CH.NOR)

    def test_no_forbidden_key(self):
        keys = set(BASE.walk(board()))
        self.assertFalse(keys & CH.FORBIDDEN, keys & CH.FORBIDDEN)


class Route(unittest.TestCase):
    def test_signed_out_is_401(self):
        self.assertEqual(CH.board_get(None)[1], 401)
        self.assertEqual(CH.board_get("Rosie")[1], 401)

    def test_route_joins_the_three_reads(self):
        out, code = CH.board_get("Vincent", view_fn=lambda p: view(p), planner_fn=lambda: copy.deepcopy(PLANNER),
                                 pipe_fn=lambda: copy.deepcopy(PIPE), now=NOW)
        self.assertEqual(code, 200)
        self.assertEqual((out["viewer"], out["can_tick"]), ("Vincent", False))

    def test_a_read_that_fails_leaves_its_section_not_on_record(self):
        def boom():
            raise RuntimeError("x")
        out, code = CH.board_get("Elle", view_fn=lambda p: view(p), planner_fn=boom, pipe_fn=boom, now=NOW)
        self.assertEqual(code, 200)
        self.assertEqual(out["day"]["note"], CH.NOR)


if __name__ == "__main__":
    unittest.main()
