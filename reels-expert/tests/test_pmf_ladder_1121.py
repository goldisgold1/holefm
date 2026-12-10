"""pmf-1121: one PMF ladder per model (core/pmf_ladder.py). Vincent Nov 21: "add the PMF progress to the today dashboard for every
model so we know in real time where we at", the order he set, and mockup pmf-ladder-studio v3. Pure: records handed in."""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import pmf_ladder as PL  # noqa: E402

NOW = datetime(2026, 11, 21, 14, 0, tzinfo=timezone.utc)

M1 = {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state"}
M2 = {"id": "M2", "name": "Vivian", "status": "draft", "offer_source": "own", "offer": {"icp_text": "", "position_text": "", "brand_core_text": ""},
      "hair_words": "", "workshop": {"desire": {"key": "uninhibited_sexual_candour", "label": "Uninhibited sexual candour"}}}
M2_DONE = dict(M2, hair_words="honey", offer={"icp_text": "x", "position_text": "y", "brand_core_text": "z"},
               workshop={"desire": {"key": "d"}, "persona": {"job": "nurse", "wardrobe": "LK-217fdb356c", "bio": "hi"}, "bet": {"kill_line": "30 days"}})
ACCOUNTS = {"ig_a": {"model": "M1"}, "ig_b": {"model": "M1"}}
FLIGHT = {
    "accounts": {"summary": "2 of 5 qualified · spares ready 0 of 2", "rows": [
        {"handle": "IG19 scarlett_2_rosie", "model": "Scarlett", "stage": "Setup", "step": 0, "stuck": True, "next": "Finish setup", "setup_day": 16},
        {"handle": "@scarlett.rose.i", "model": "Scarlett", "stage": "Stage A", "step": 3, "stuck": False},
        {"handle": "@scarlett.isz.rose", "model": "Scarlett", "stage": "Production", "step": 4, "stuck": False}]},
    "stage_a": [{"model": "M1", "name": "Scarlett", "cluster": "CC4", "posted": 1, "total": 6, "stuck": True,
                 "stuck_why": "5 Reels still to post, past its window."}],
    "production": [{"model": "M1", "name": "Scarlett", "cluster": "CC4", "mature": 3, "mature_total": 9, "us": 26.6, "pvr": 1.2}],
    "positioning": [{"model": "Scarlett", "pos": "POS-01", "pos_name": "Attentive first-move everyday crush", "status": "testing",
                     "rule": {"clusters": 2, "pvr": 2.5}, "clusters": [{"id": "C1", "pvr": 3.28, "attention": True},
                                                                       {"id": "C2", "pvr": 0.13, "attention": True}, {"id": "C5", "pvr": None, "attention": False}],
                     "read": {"status": "red", "face": "newest read 10 days old"}, "stuck": True}],
}
BANK = [{"profile_id": "ig_a", "cluster": "C2", "usr": 61.0, "views": 2492, "status": "active"},
        {"profile_id": "ig_b", "cluster": "C5", "usr": 40.9, "views": 328, "status": "active"},
        {"profile_id": "ig_a", "cluster": "C2", "usr": 42.8, "views": 426, "status": "active"},
        {"profile_id": "ig_a", "cluster": "C9", "usr": 12.0, "views": 900, "status": "active"},
        {"profile_id": "ig_b", "cluster": "C7", "usr": 50.0, "views": 400, "status": "removed"}]


def step(lad, key):
    return next(s for s in lad["steps"] if s["key"] == key)


class Ladder(unittest.TestCase):
    def build(self, models=(M1, M2), picks=None, person="Vincent", flight=FLIGHT, money=None):
        return {m["id"]: m for m in PL.ladders(list(models), ACCOUNTS, flight, BANK, picks or {}, person, money)}

    def test_the_eight_steps_follow_the_rules_order(self):
        # chatloop-1122 (Vincent: "our current pmf are more like VIEWS MARKET FIT"): money fit comes after the views verdict
        lad = self.build()["M1"]
        self.assertEqual([s["key"] for s in lad["steps"]], ["craft", "accounts", "qualify", "stage_a", "production", "position", "money", "keep"])
        self.assertEqual(step(lad, "position")["name"], "Views fit")

    def test_money_fit_without_a_chat_summary_is_todo(self):
        self.assertEqual(step(self.build()["M1"], "money")["state"], "todo")

    def test_money_fit_shows_its_numbers_and_waits_for_the_views_verdict_while_the_line_is_not_set(self):
        mf = {"M1": {"pos": "POS-01", "verdict": "line not set", "fans": 21, "matured": 21, "first_ppv": {"n": 3, "d": 21}, "revenue_usd": 569.0, "text": "x"}}
        s = step(self.build(money=mf)["M1"], "money")
        self.assertEqual(s["state"], "todo")
        self.assertIn("3 of 21 bought", s["value"])
        self.assertIn("line not set", s["sub"])
        self.assertEqual(self.build(money=mf)["M1"]["here"], "position", "views fit is still where she is")

    def test_money_fit_shows_this_positions_fans_and_money_before_any_fan_is_past_his_window(self):
        mf = {"M1": {"pos": "POS-01", "verdict": "collecting", "matured": 0, "first_ppv": {"n": 0, "d": 0},
                     "so_far": {"fans": 2, "usd": 125.0, "bought": 1, "whales": 0}, "text": "0/50 fans past their 30 days"}}
        s = step(self.build(money=mf)["M1"], "money")
        self.assertEqual(s["value"], "2 fans · $125 · 1 bought")
        self.assertIn("0/50", s["sub"])

    def test_money_fit_failed_flashes_draft_the_next_pos_like_a_views_fail(self):
        # chatloop-1122: views but no money is a failed position too
        fl = dict(FLIGHT, positioning=[dict(FLIGHT["positioning"][0], status="passed")])
        mf = {"M1": {"pos": "POS-01", "verdict": "fail", "matured": 60, "first_ppv": {"n": 2, "d": 60}, "per_fan_usd": 4.0, "text": "POS-01 missed"}}
        lad = self.build(flight=fl, money=mf)["M1"]
        s = step(lad, "money")
        # judge-1203 part 4 (Vincent Dec 3 "ok": the ladder is a scoreboard): red, no ask; the Strategist acts through the verdict cards
        self.assertEqual(s["state"], "warn")
        self.assertIsNone(s["ask"])
        self.assertIn("POS-02", s["sub"])
        self.assertIsNone(lad["ask"])
        self.assertIn("POS-01 money", step(lad, "keep")["sub"])
        self.assertEqual(step(lad, "keep")["value"], "1 failed on record")

    def test_money_fit_names_its_level(self):
        fl = dict(FLIGHT, positioning=[dict(FLIGHT["positioning"][0], status="passed")])
        ok = {"M1": {"pos": "POS-01", "verdict": "pass", "level": "whale_fit", "matured": 60, "first_ppv": {"n": 3, "d": 60}, "per_fan_usd": 15.0, "whales": {"n": 2}}}
        self.assertEqual(step(self.build(flight=fl, money=ok)["M1"], "money")["value"], "POS-01 · whale fit")
        self.assertTrue(step(self.build(flight=fl, money=ok)["M1"], "money")["sub"].startswith("3 of 60 bought"))
        self.assertEqual(step(self.build(flight=fl, money=ok)["M1"], "money")["state"], "done")
        bad = {"M1": {"pos": "POS-01", "verdict": "fail", "level": "one_whale", "matured": 60, "first_ppv": {"n": 3, "d": 60}, "text": "x"}}
        self.assertTrue(step(self.build(flight=fl, money=bad)["M1"], "money")["sub"].startswith("1 whale only"))

    def test_elle_never_gets_the_money_fail_ask(self):
        fl = dict(FLIGHT, positioning=[dict(FLIGHT["positioning"][0], status="passed")])
        mf = {"M1": {"pos": "POS-01", "verdict": "fail", "matured": 60, "first_ppv": {"n": 2, "d": 60}, "text": "x"}}
        lad = self.build(flight=fl, money=mf, person="Elle")["M1"]
        self.assertIsNone(lad["ask"])
        self.assertIsNone(step(lad, "money")["ask"])

    def test_money_fit_passed_is_done(self):
        fl = dict(FLIGHT, positioning=[dict(FLIGHT["positioning"][0], status="passed")])
        mf = {"M1": {"pos": "POS-01", "verdict": "pass", "fans": 60, "first_ppv": {"n": 9, "d": 60}, "revenue_usd": 900.0, "text": "POS-01 sells"}}
        self.assertEqual(step(self.build(flight=fl, money=mf)["M1"], "money")["state"], "done")

    def test_elle_gets_no_money_numbers(self):
        mf = {"M1": {"pos": "POS-01", "verdict": "running", "fans": 21, "first_ppv": {"n": 3, "d": 21}, "revenue_usd": 569.0, "text": "x"}}
        s = step(self.build(person="Elle", money=mf)["M1"], "money")
        self.assertNotIn("569", json.dumps(s))
        self.assertNotIn("first PPV", s["value"])

    def test_scarlett_is_at_the_position_verdict_with_one_yes_and_one_no(self):
        lad = self.build()["M1"]
        self.assertEqual(lad["here"], "position")
        p = step(lad, "position")
        self.assertIn("of 2 reads", p["value"])   # pmfroad-1123 (Vincent: "1 yes 1 no is weird"): reads counted like the positioning read
        self.assertIn("under", p["sub"])
        self.assertEqual(step(lad, "craft")["state"], "done")

    def test_a_stuck_stage_a_and_a_stuck_setup_show_red_not_flashing(self):
        lad = self.build()["M1"]
        self.assertEqual(step(lad, "stage_a")["state"], "done")   # pmfroad-1123: a cluster in Production = Stage A passed; the stuck next test stays In the way
        self.assertEqual(step(lad, "accounts")["state"], "warn")
        self.assertIsNone(step(lad, "stage_a").get("ask"))
        self.assertFalse(any("CC4" in w for w in lad["in_the_way"]))   # pmfroad-1123: this fixture's Stage A is a carousel test (CC4), which is not on the Reel road

    def test_vivian_is_crafting_with_her_studio_count(self):
        lad = self.build()["M2"]
        self.assertEqual(lad["here"], "craft")
        self.assertEqual(step(lad, "craft")["value"], "1 of 6")
        self.assertIn("Face", step(lad, "craft")["sub"])
        self.assertIsNone(lad["ask"])   # nothing to pick until she is crafted

    def test_bank_is_per_model(self):
        self.assertEqual(self.build()["M1"]["bank"], 3)
        self.assertEqual(self.build()["M2"]["bank"], 0)

    def test_a_crafted_model_with_an_empty_bank_flashes_for_a_qualification_cluster(self):
        lad = self.build(models=(M1, M2_DONE))["M2"]
        self.assertEqual(lad["here"], "qualify")
        self.assertEqual(lad["ask"]["kind"], "qual")
        self.assertEqual(step(lad, "qualify")["ask"]["kind"], "qual")
        self.assertIn("empty", step(lad, "qualify")["sub"])

    def test_a_recorded_pick_stops_the_flash_and_names_the_cluster(self):
        lad = self.build(models=(M1, M2_DONE), picks={"M2": {"cluster": "C2", "by": "Vincent", "at": "2026-11-21T14:00:00Z"}})["M2"]
        self.assertIsNone(lad["ask"])
        self.assertIn("C2", step(lad, "qualify")["sub"])

    def test_a_failed_position_flashes_draft_for_vincent_only(self):
        fl = dict(FLIGHT, positioning=[dict(FLIGHT["positioning"][0], status="failed")])
        lad = self.build(flight=fl)["M1"]
        self.assertIsNone(lad["ask"])   # judge-1203 part 4: no flash; the step is red and names the Strategist
        self.assertEqual(step(lad, "position")["state"], "warn")
        self.assertIn("Strategist", step(lad, "position")["sub"])
        self.assertIsNone(self.build(flight=fl, person="Elle")["M1"]["ask"])

    def test_elle_gets_no_positioning_numbers(self):
        p = step(self.build(person="Elle")["M1"], "position")
        self.assertNotIn("yes", p["value"])

    def test_keep_or_drop_says_after_two_failed_positions(self):
        self.assertIn("2 failed positions", step(self.build()["M1"], "keep")["sub"])


class QualPick(unittest.TestCase):
    def test_options_are_clusters_with_banked_reels_at_us_30_plus_best_first(self):
        o = PL.qual_options(BANK)
        self.assertEqual([x["cluster"] for x in o], ["C2", "C5"])
        self.assertEqual(o[0]["best_usr"], 61.0)
        self.assertEqual(o[0]["reels"], 2)

    def test_a_pick_is_stored_and_wakes_the_producer_once(self):
        sent, store = [], {}
        out = PL.pick(store, {"M2": M2_DONE}, "M2", "C2", "Vincent", NOW, BANK, sent.append)
        self.assertTrue(out["ok"])
        self.assertEqual(store["M2"]["cluster"], "C2")
        self.assertEqual(len(sent), 1)
        t = sent[0]
        self.assertEqual(t["bot"], "producer")
        self.assertIn("C2", t["note"])
        self.assertIn("6", t["note"])
        self.assertLessEqual(len(t["note"]), 200)

    def test_refused_for_a_bot_an_unknown_model_or_a_cluster_that_is_not_high_usr(self):
        add = lambda t: self.fail("must not wake")  # noqa: E731
        self.assertFalse(PL.pick({}, {"M2": M2_DONE}, "M2", "C2", "producer", NOW, BANK, add)["ok"])
        self.assertFalse(PL.pick({}, {"M2": M2_DONE}, "M9", "C2", "Vincent", NOW, BANK, add)["ok"])
        self.assertFalse(PL.pick({}, {"M2": M2_DONE}, "M2", "C9", "Vincent", NOW, BANK, add)["ok"])

    def test_the_same_pick_twice_does_not_wake_twice(self):
        sent, store = [], {}
        PL.pick(store, {"M2": M2_DONE}, "M2", "C2", "Elle", NOW, BANK, sent.append)
        PL.pick(store, {"M2": M2_DONE}, "M2", "C2", "Elle", NOW, BANK, sent.append)
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
