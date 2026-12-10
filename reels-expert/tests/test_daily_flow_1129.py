"""ap1129 DAILY (owner Nov 29 "did you update ... the daily workflow to show our new flow"): the daily-workflow lines follow the
new flow, each by its own switch, so today shows today's truth and the new line comes when the switch flips. Each rule fails on a
stub that breaks it. Run: .venv/bin/python -m unittest tests.test_daily_flow_1129
 D1 Elle's Review section: routine Review words while the machine reviewer is off; held-only words + the weekly quality pass when
    it is on (switch "machine_qa" in state/upstream.json, else rule R-MACHINE-QA live); never more words than before
 D2 Elle's Review card names the carousels she approves (from the Review tabs) and shows when only carousels wait
 D3 Elle's Reel supply watch: "Vincent picks Reels" while her sourcing scope is manual; the machine picks once it is auto
 D4 source asks: the supply carries the creator feed switch so the row reads "Feed adds" (board) once the feed is on
 D5 Vincent's POS items: a step the autopilot runs (look / profile auto) keeps its line, loses the "pick / write" order, carries
    auto=True; manual = unchanged
 D6 Autopilot today never shows raw picks (braces, ids): a sourcing pick reads as plain words
 D7 Vincent's sources MIT: the old "Add creators" order while the creator feed is off; a call on the feed once it is on
 D8 Creators card payload carries the feed switch for Vincent
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import today_view as TV  # noqa: E402
import coo_hud as CH  # noqa: E402
import daily_mits as DM  # noqa: E402
import cluster_bank as CB  # noqa: E402

OLD_T, OLD_W = "Review · nothing older than 24 h", "Posting waits on this · oldest first · tap a Reel to play"
REELWATCH_OLD = "Vincent picks Reels; you keep the pipeline filled and flag him"


def words(s):
    return len(str(s).split())


def elle(flow=None):
    sup = {"ready": 0, "ready_need": 2, "clusters": [], "asks": []}
    dec = [{"key": "review", "title": "10 Reels wait for you", "n": 10, "tone": "red", "sub": "", "pics": [], "flow": []}]
    rounds = {"red": 0, "to_tick": 0, "routes": [], "fb": []}
    kw = {} if flow is None else {"flow": flow}
    return {s["key"]: s for s in TV.elle_v4([], dec, rounds, {}, {}, {}, sup, **kw)}


class Review(unittest.TestCase):
    def test_d1_off_is_todays_words(self):
        for st in (elle(), elle({"qa": False})):
            self.assertEqual((st["review"]["title"], st["review"]["why"]), (OLD_T, OLD_W))

    def test_d1_on_is_held_only_plus_weekly_pass(self):
        # REVIEWER Nov 29 (owner: the machine passes and rejects on its own; people look at outputs when they like)
        r = elle({"qa": True})["review"]
        self.assertIn("machine", r["why"])
        self.assertIn("outputs", r["title"].lower())
        self.assertNotIn("24 h", r["title"])
        self.assertLessEqual(words(r["title"]) + words(r["why"]), words(OLD_T) + words(OLD_W))

    def test_d1_switch_reader(self):
        with mock.patch.object(TV, "_us_switches", return_value={"machine_qa": True}), mock.patch.object(TV, "_rule_live", return_value=False):
            self.assertTrue(TV.machine_qa_on())
        with mock.patch.object(TV, "_us_switches", return_value={"machine_qa": False}), mock.patch.object(TV, "_rule_live", return_value=True):
            self.assertFalse(TV.machine_qa_on())   # an explicit switch wins either way
        with mock.patch.object(TV, "_us_switches", return_value={}), mock.patch.object(TV, "_rule_live", return_value=True):
            self.assertTrue(TV.machine_qa_on())
        with mock.patch.object(TV, "_us_switches", return_value={}), mock.patch.object(TV, "_rule_live", return_value=False):
            self.assertFalse(TV.machine_qa_on())   # today: no switch, no rule
        with mock.patch.object(TV, "_us_switches", side_effect=OSError), mock.patch.object(TV, "_rule_live", return_value=True):
            self.assertFalse(TV.machine_qa_on())   # unreadable = off (today's words)


class Carousels(unittest.TestCase):
    def v(self, reels, car):
        return {"review": {"reels_waiting": reels, "tabs": [{"key": "stage_a", "waiting": 0}, {"key": "production", "waiting": reels},
                                                            {"key": "carousels", "waiting": car}]}, "inputs": {}, "bonus": {}, "demand": {}}

    def rv(self, reels, car):
        with mock.patch.object(CH, "_setups", return_value=[]):
            return [x for x in CH._do_now(self.v(reels, car)) if x["key"] == "review"]

    def test_d2_card_names_carousels(self):
        rv = self.rv(10, 3)
        self.assertEqual(len(rv), 1)
        self.assertIn("carousels 3", rv[0]["sub"])
        self.assertEqual(rv[0]["title"], "10 Reels wait for you")
        self.assertEqual(rv[0]["n"], 10)
        self.assertLessEqual(words(rv[0]["sub"]), words("Stage A 0 · Production 10 · oldest first"))

    def test_d2_only_carousels_still_shows(self):
        rv = self.rv(0, 3)
        self.assertEqual(len(rv), 1)
        self.assertEqual(rv[0]["title"], "3 carousels wait for you")
        self.assertEqual(rv[0]["n"], 3)

    def test_d2_nothing_waits_no_card(self):
        self.assertEqual(self.rv(0, 0), [])


class Sourcing(unittest.TestCase):
    def test_d3_manual_keeps_words(self):
        self.assertEqual(elle({"sourcing_auto": False})["reelwatch"]["why"], REELWATCH_OLD)
        self.assertEqual(elle()["reelwatch"]["why"], REELWATCH_OLD)

    def test_d3_auto_machine_picks(self):
        w = elle({"sourcing_auto": True})["reelwatch"]["why"]
        self.assertIn("machine picks Reels", w)
        self.assertIn("passed", w)
        self.assertNotIn("Vincent picks", w)
        self.assertLessEqual(words(w), words(REELWATCH_OLD))

    def test_d4_feed_flag_on_supply(self):
        self.assertTrue(elle({"feed": True})["reelwatch"]["supply"]["feed"])
        self.assertFalse(elle({"feed": False})["reelwatch"]["supply"].get("feed"))


class Pos(unittest.TestCase):
    def items(self, auto):
        split = {"money": [], "tests": [], "pos": [], "rules": []}
        lad = [{"id": "M1", "name": "Scarlett", "status": "live"}]
        kw = {} if auto is None else {"auto": auto}
        st = {s["key"]: s for s in TV.vincent_v4(split, {"calls": []}, {"off": 0, "rows": []}, lad, {}, None, **kw)}
        return st["pos"]["items"]

    def test_d5_manual_unchanged(self):
        for it in (self.items(None), self.items(set())):
            self.assertEqual([i["label"] for i in it][:2], ["Scarlett · Pick her wardrobe + hairstyle", "Scarlett · Write her profile (0 of 7) · Elle puts it up"])
            self.assertFalse(any(i.get("auto") for i in it))

    def test_d5_auto_keeps_line_drops_order(self):
        it = self.items({"look", "profile"})
        self.assertEqual(len(it), 2)
        self.assertTrue(all(i.get("auto") for i in it))
        self.assertNotIn("Pick", it[0]["label"])
        self.assertNotIn("Write", it[1]["label"])
        self.assertIn("wardrobe", it[0]["label"].lower())
        self.assertIn("profile (0 of 7)", it[1]["label"])
        self.assertLessEqual(words(it[0]["label"]) + 1, words("Scarlett · Pick her wardrobe + hairstyle"))   # +1 = the autopilot tag
        self.assertLessEqual(words(it[1]["label"]) + 1, words("Scarlett · Write her profile (0 of 7) · Elle puts it up"))

    def test_d5_one_auto(self):
        it = self.items({"look"})
        self.assertTrue(it[0].get("auto"))
        self.assertFalse(it[1].get("auto"))


class Plain(unittest.TestCase):
    def test_d6_sourcing_pick_plain(self):
        for v, want in (({"birth": [], "rank": []}, "nothing to pick"), ({"birth": ["MR1139"], "rank": []}, "1 new cluster"),
                        ({"birth": ["a", "b"], "rank": ["c"]}, "2 new clusters · 1 re-ranked")):
            got = TV._what(v)
            self.assertEqual(got, want)
            self.assertNotRegex(got, r"[{}\[\]\"]|MR\d")

    def test_d6_label_dict_unchanged(self):
        self.assertEqual(TV._what({"label": "swap to Bed goodnight POV"}), "swap to Bed goodnight POV")


class Mits(unittest.TestCase):
    def test_d7_feed_off_old_order(self):
        with mock.patch.object(DM, "upstream_switch", side_effect=lambda n: False):
            self.assertEqual(DM.ceo_move("sources"), DM.CEO_MOVE["sources"])

    def test_d7_feed_on_feed_call(self):
        with mock.patch.object(DM, "upstream_switch", side_effect=lambda n: n == "creator_feed"):
            t = DM.ceo_move("sources")
        self.assertNotIn("Add creators", t)
        self.assertIn("feed", t)
        self.assertIn("Sources is the tightest step", t)
        self.assertRegex(t, DM.STEP_WORDS["sources"])   # still a sources-step MIT

    def test_d7_other_steps_unchanged(self):
        with mock.patch.object(DM, "upstream_switch", side_effect=lambda n: True):
            self.assertEqual(DM.ceo_move("made"), DM.CEO_MOVE["made"])
        self.assertIsNone(DM.ceo_move("nope"))


class Creators(unittest.TestCase):
    def test_d0_modules_under_test(self):   # the tests read the copies next to them, never another tree
        for m in (TV, CH, DM, CB):
            self.assertEqual(Path(m.__file__).parent.parent.resolve(), ROOT.resolve(), m.__file__)

    def test_d8_feed_flag(self):
        with mock.patch.object(CB, "_creators_feed_on", return_value=True):
            self.assertTrue(CB.with_feed({"added": 0})["feed"])
        with mock.patch.object(CB, "_creators_feed_on", return_value=False):
            self.assertFalse(CB.with_feed({"added": 0})["feed"])
        self.assertEqual(CB.with_feed({"error": "X"}), {"error": "X"})   # an unread card stays unread


if __name__ == "__main__":
    unittest.main()
