"""tests-flight-1121: the Tests in flight page (core/tests_flight.py). Pure parts only; no live state is read or written."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import tests_flight as TF  # noqa: E402

GAME = {
    "read_at": "2026-11-21T03:00:00Z",
    "tests": [{"model": "M1", "name": "Scarlett", "lanes": [
        {"handle": "@a", "state": "stage_a", "test": {"id": "camp_1", "stage": "stage_a", "cluster": "CC4",
                                                      "window": "day 12 (window was 3 days) · decide Fri Nov 13 06:16",
                                                      "why": "1 of 6 Reels posted; so far on target: reach 3,509 (target 3,000).", "verdict": "Not yet"},
         "next": {"cluster": "NC9", "label": "bed_goodnight_pov", "by": "Strategist", "date": "2026-11-23"}},
        {"handle": "@b", "state": "qualifying", "test": None, "next": None},
        {"handle": "@c", "state": "production", "test": {"id": "camp_2", "stage": "stage_a", "cluster": "CC4",
                                                         "window": "day 22 of posting · health window 3 of 9 Reels mature",
                                                         "why": "Waiting to mature: 3 of 9 Reels mature for the first window; so far under target: US 26.6% (target 30%), PVR 1.2% (target 2.5%).",
                                                         "verdict": "Not yet"}, "next": None}]},
        {"model": "M2", "name": "Vivian", "lanes": []}],
    "doctor": [{"id": "test_starved", "model": "M1", "label": "test is short of Reels past its read", "cleared": False}],
    "positionings": [{"model": "Scarlett", "pos": "POS-01", "pos_name": "Crush", "status": "testing", "plain": "testing",
                      "rule": {"clusters": 2, "pvr": 2.5, "reach": 3000},
                      "clusters": [{"id": "C1", "reach": 5215, "pvr": 3.28, "attention": True}, {"id": "C5", "reach": 0, "pvr": None, "attention": False}],
                      "pixel": {"status": "red", "face": "newest read 9 days old"}}],
    "coo": {"barracks": [{"handle": "IG19 b", "stage": "Setup", "day": None, "next": "Finish setup (3 left)", "owner": "Elle", "state": "red"},
                         {"handle": "@a", "stage": "Stage A", "day": 21, "next": "read", "owner": "Analyst", "state": "ok"},
                         {"handle": "@c", "stage": "Production", "day": 25, "next": "6 Reels a day", "owner": "Publisher", "state": "ok"}]},
}
QUAL = {"view": {"summary": "2 of 5 qualified · 1 qualifying now (IG19) · spares ready 0 of 2", "qualified": 2, "target": 5, "gap": 3,
                 "accounts": [{"label": "IG19 b", "handle": "@b", "tag": "IG19", "setup_day": 16,
                               "account_status": {"zernio_connected": False},
                               "checklist": {"done": 1, "total": 3, "items": [
                                   {"id": "x", "label": "Email verified", "done": True, "who": "Elle"},
                                   {"id": "y", "label": "Tracking ready", "done": False, "who": "Elle"},
                                   {"id": "z", "label": "Existing inputs", "done": False, "who": "Strategist"}]}}]}}


class Numbers(unittest.TestCase):
    def test_stage_a_numbers_come_from_the_record_text(self):
        n = TF.numbers(GAME["tests"][0]["lanes"][0]["test"])
        self.assertEqual((n["posted"], n["total"], n["reach"], n["reach_target"], n["day"], n["window_days"]), (1, 6, 3509, 3000, 12, 3))

    def test_production_numbers(self):
        n = TF.numbers(GAME["tests"][0]["lanes"][2]["test"])
        self.assertEqual((n["mature"], n["mature_total"], n["us"], n["us_target"], n["pvr"], n["pvr_target"], n["day"]), (3, 9, 26.6, 30.0, 1.2, 2.5, 22))

    def test_text_that_does_not_say_a_number_gives_none_never_a_guess(self):
        n = TF.numbers({"why": "Waiting.", "window": ""})
        self.assertTrue(all(v is None for v in n.values()))


class View(unittest.TestCase):
    def setUp(self):
        self.v = TF.view(GAME, QUAL, "Vincent")

    def test_lanes_split_by_the_accounts_stage(self):
        self.assertEqual([t["handle"] for t in self.v["stage_a"]], ["@a"])
        self.assertEqual([t["handle"] for t in self.v["production"]], ["@c"])

    def test_stage_a_test_past_its_window_and_short_of_reels_is_stuck(self):
        t = self.v["stage_a"][0]
        self.assertTrue(t["stuck"])
        self.assertIn("5 Reels still to post", t["stuck_why"])
        self.assertIn("short of Reels", t["stuck_why"])     # the Doctor's own words ride along

    def test_production_test_inside_its_read_is_not_stuck(self):
        self.assertFalse(self.v["production"][0]["stuck"])

    def test_next_pick_by_a_bot_waits_on_a_person(self):
        nx = self.v["stage_a"][0]["next"]
        self.assertEqual((nx["cluster"], nx["waits"]), ("NC9", True))
        g = {**GAME, "tests": [{"model": "M1", "name": "S", "lanes": [{**GAME["tests"][0]["lanes"][0], "next": {"cluster": "NC9", "by": "Vincent"}}]}]}
        self.assertFalse(TF.view(g, QUAL, "Vincent")["stage_a"][0]["next"]["waits"])

    def test_positioning_with_a_red_read_is_stuck(self):
        p = self.v["positioning"][0]
        self.assertTrue(p["stuck"])
        self.assertEqual(p["read"]["face"], "newest read 9 days old")

    def test_counts(self):
        self.assertEqual(self.v["counts"], {"stage_a": 1, "production": 1, "positioning": 1, "stuck": 3})

    def test_accounts_track_step_and_checklist(self):
        a = self.v["accounts"]
        self.assertEqual((a["qualified"], a["target"], a["gap"]), (2, 5, 3))
        rows = {r["handle"]: r for r in a["rows"]}
        self.assertEqual((rows["IG19 b"]["step"], rows["@a"]["step"], rows["@c"]["step"]), (0, 3, 4))
        r = rows["IG19 b"]
        self.assertTrue(r["stuck"])
        self.assertEqual((r["checklist"]["done"], r["checklist"]["total"]), (1, 3))
        self.assertEqual(r["checklist"]["left"], [{"label": "Tracking ready", "who": "Elle"}, {"label": "Existing inputs", "who": "Strategist"}])
        self.assertIs(r["connected"], False)
        self.assertEqual(r["setup_day"], 16)

    def test_every_model_is_listed_and_every_row_names_its_model(self):
        self.assertEqual(self.v["models"], ["Scarlett", "Vivian"])
        rows = {r["handle"]: r["model"] for r in self.v["accounts"]["rows"]}
        self.assertEqual(rows, {"IG19 b": "Scarlett", "@a": "Scarlett", "@c": "Scarlett"})
        self.assertEqual(self.v["positioning"][0]["model"], "Scarlett")
        self.assertEqual(self.v["stage_a"][0]["name"], "Scarlett")

    def test_an_account_no_model_claims_says_so(self):
        g = {**GAME, "coo": {"barracks": [{"handle": "@zzz", "stage": "Setup", "state": ""}]}}
        self.assertIsNone(TF.view(g, QUAL, "Vincent")["accounts"]["rows"][0]["model"])

    def test_models_with_no_test_are_named(self):
        self.assertEqual(self.v["idle"], ["Vivian"])

    def test_elle_gets_no_positioning(self):
        e = TF.view(GAME, QUAL, "Elle")
        self.assertNotIn("positioning", e)
        self.assertEqual(e["counts"]["positioning"], None)
        self.assertEqual(e["counts"]["stuck"], 2)

    def test_empty_records_answer_plainly(self):
        v = TF.view({}, {}, "Vincent")
        self.assertEqual((v["stage_a"], v["production"], v["positioning"], v["accounts"]["rows"]), ([], [], [], []))
        self.assertIsNone(v["accounts"]["summary"])


if __name__ == "__main__":
    unittest.main()
