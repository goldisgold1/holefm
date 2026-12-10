"""poscards-1122 Task 7: the market map is built ONLY from checked card fields (codebook keys), with a drill-down to the Reels.
Pure: stubs only (admin cannot read state/market_desire.json). Run: sudo -u admin python3 tests/test_market_poscards_1122.py"""
import inspect
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402
import market_poscards as MPC  # noqa: E402
import market_supply as MS  # noqa: E402
import market_workshop as MW  # noqa: E402


def c(persona="glamour", face="soft", build="curvy", counted=True, group="singled_out", clusters=("C5",), v=2):
    return {"v": v, "group_key": group, "persona": {"value": persona}, "face_body": {"face": {"value": face}, "build": {"value": build}},
            "clusters": [{"id": i, "reels": ["a", "b", "c"], "n": 3} for i in clusters],
            "checks": {"counted": counted, "why_not": [] if counted else ["persona unclear"]}, "gate_open": True}


BOOK = PC.load()
GATE = {"counting": True}


class Map(unittest.TestCase):
    def test_cells_only_from_counted_cards(self):
        cards = {"amy": c(), "bea": c(), "cat": c(persona="unclear", counted=False), "dee": c(v=1)}
        g = MPC.grid(cards, {h: {"views": 1000} for h in cards}, BOOK, [], [], GATE)
        cell = g["desires"]["singled_out"]["cells"]["glamour|soft · curvy"]
        self.assertEqual(cell["supply"], 2)
        self.assertEqual({r["handle"] for r in g["not_counted"]}, {"@cat", "@dee"})
        self.assertEqual(next(r["why"] for r in g["not_counted"] if r["handle"] == "@dee"), ["not re-read yet"])

    def test_black_dress_words_never_make_a_cell(self):
        card = c()
        card["style"] = "black dress, black hair, Asian fusion cafe"
        g = MPC.grid({"amy": card}, {"amy": {"views": 1}}, BOOK, [], [], GATE)
        self.assertEqual(list(g["desires"]["singled_out"]["cells"]), ["glamour|soft · curvy"])
        self.assertNotIn("Black", json.dumps(g))
        self.assertNotIn("ethnicity", json.dumps(g))

    def test_pending_is_its_own_column_not_a_cell(self):
        g = MPC.grid({"amy": c()}, {"amy": {"views": 1}}, BOOK, [], [{"dim": "persona", "label": "Gamer", "creators": 2}], GATE)
        self.assertEqual(g["pending"], [{"dim": "persona", "label": "Gamer", "creators": 2}])
        self.assertNotIn("Gamer", json.dumps(g["desires"]))

    def test_cards_saved_while_gate_closed_do_not_count(self):
        card = c()
        card["gate_open"] = False
        g = MPC.grid({"amy": card}, {"amy": {"views": 1}}, BOOK, [], [], GATE)
        self.assertEqual(g["not_counted"][0]["why"], ["gold check under 80%"])

    def test_card_without_a_gate_stamp_fails_closed(self):
        card = c()
        del card["gate_open"]
        g = MPC.grid({"amy": card}, {"amy": {"views": 1}}, BOOK, [], [], GATE)
        self.assertEqual(g["not_counted"][0]["why"], ["gold check under 80%"])

    def test_no_cluster_block_is_not_counted_never_guessed(self):   # Review Focus 4
        card = c(clusters=(), counted=False)
        card["checks"]["why_not"] = ["under 3 Reels in any cluster"]
        g = MPC.grid({"amy": card}, {"amy": {"views": 1}}, BOOK, [], [], GATE)
        self.assertEqual(g["desires"], {})
        self.assertEqual(g["not_counted"], [{"handle": "@amy", "why": ["under 3 Reels in any cluster"], "desire": "singled_out"}])

    def test_cant_tell_build_is_not_a_cell(self):
        g = MPC.grid({"amy": c(build="cant_tell")}, {"amy": {"views": 1}}, BOOK, [], [], GATE)
        self.assertEqual(g["desires"], {})
        self.assertEqual(g["not_counted"][0]["why"], ["build can't tell"])

    def test_ours_placed_by_codebook_picks_only(self):
        ours = [{"id": "M2", "name": "Mia", "codes": {"persona": "glamour", "face": "soft", "build": "curvy"}},
                {"id": "M3", "name": "Old", "words": "girl next door, Asian, slim"}]
        g = MPC.grid({"amy": c()}, {"amy": {"views": 1}}, BOOK, ours, [], GATE)
        self.assertEqual(g["desires"]["singled_out"]["cells"]["glamour|soft · curvy"]["ours"], ["Mia"])
        self.assertNotIn("Old", json.dumps(g["desires"]))

    def test_look_of(self):
        self.assertEqual(MPC.look_of(c()), "soft · curvy")
        self.assertIsNone(MPC.look_of(c(face="cant_tell")))

    def test_drill_cluster_reels_sorted_with_stored_thumbs_and_outliers(self):
        reels = {"a": {"code": "a", "creator": "amy", "views": 10, "x": 0.9}, "b": {"code": "b", "creator": "amy", "views": 900, "x": 3.1},
                 "z": {"code": "z", "creator": "amy", "views": 5, "x": 1}}
        truth = lambda code, lab: "C5" if code in ("a", "b") else None  # noqa: E731
        d = MPC.drill_cluster("C5", {"amy": c()}, reels, {}, truth, lambda h, code: [0, 3] if code == "b" else [])
        self.assertEqual([r["code"] for r in d["reels"]], ["b", "a"])
        self.assertEqual((d["reels"][0]["img"], d["reels"][0]["outlier"], d["reels"][1]["img"], d["no_frame"]), ("/frames/amy/b_3.jpg", True, None, 1))

    def test_drill_cell_lists_the_clusters_of_those_creators(self):
        cards = {"amy": c(clusters=("C5", "C2")), "bea": c(clusters=("C5",)), "cat": c(persona="everyday")}
        rows = MPC.drill_cell(cards, {}, {}, lambda *_: None, "glamour", "soft · curvy", "singled_out", lambda h, x: [], {"C5": "fortress"})
        self.assertEqual([(r["cluster"], len(r["creators"]), r["ours"]) for r in rows], [("C5", 2, "fortress"), ("C2", 1, "not tested")])

    def test_ours_state_words(self):
        st = {"C1": {"state": "live"}, "C2": {"state": "live"}, "C3": {"state": "failed"}, "C4": {"state": "testing"}, "C6": {"state": "passed"}, "C7": {"state": "live"}}
        pull = {"C1": {"pull": "fortress"}, "C2": {"pull": "no_pull"}, "C7": {"pull": "awaiting"}}
        self.assertEqual(MPC.ours_words(st, pull), {"C1": "fortress", "C2": "views no pull", "C3": "failed", "C4": "in test", "C6": "passed", "C7": "in production"})

    def test_api_reads_the_file(self):
        f = {"desires": {}, "cards": {"amy": {"handle": "@amy"}}, "drill": {"cells": {"singled_out|glamour|soft · curvy": [{"cluster": "C5"}]}, "clusters": {"C5": {"cluster": "C5"}}}}
        self.assertEqual(MPC.api_get("/api/market/v1/poscard", {"handle": ["@Amy"]}, f)[1], 200)
        self.assertEqual(MPC.api_get("/api/market/v1/poscard", {"handle": ["zed"]}, f)[1], 404)
        self.assertEqual(MPC.api_get("/api/market/v1/drill", {"cluster": ["C5"]}, f)[0]["cluster"], "C5")
        self.assertEqual(MPC.api_get("/api/market/v1/drill", {"desire": ["singled_out"], "persona": ["glamour"], "look": ["soft · curvy"]}, f)[0]["rows"], [{"cluster": "C5"}])
        self.assertNotIn("drill", MPC.api_get("/api/market/v1/poscards", {}, f)[0])
        self.assertEqual(MPC.api_get("/api/market/v1/poscards", {}, {})[1], 503)


class SupplyNoGuessing(unittest.TestCase):
    def test_no_ethnicity_dimension_left(self):
        self.assertNotIn("ethnicity", [k for k, *_ in MS.DIMS])
        self.assertNotIn("ethnicity", inspect.getsource(MS.build))
        self.assertFalse(hasattr(MS, "traits"))

    def test_build_moved_the_grid(self):
        v = MS.build([{"handle": "@amy", "views": 10, "persona": "black dress baddie", "face_body": "Asian, slim", "desire": "D"}])
        self.assertIsNone(v["grid"])
        self.assertEqual(v["moved"], "/api/market/v1/poscards")
        self.assertNotIn("Asian", json.dumps(v))

    def test_old_keyword_combos_never_served(self):
        pos = {"days": {"2026-11-15": {"M1": {"placed": True, "combo": "Girl next door · Asian · Slim"}},
                        "2026-11-22": {"M1": {"placed": True, "combo": "glamour|soft · slim"}}}}
        self.assertEqual([t["combo"] for t in MS.trail(pos, "M1")], ["glamour|soft · slim"])
        self.assertNotIn("Asian", json.dumps(MS.moves(pos, "M1", "2026-11-22")))

    def test_look_clean_takes_codebook_keys_and_refuses_ethnicity(self):
        self.assertEqual(MS.look_clean({"persona": "glamour", "face": "soft", "build": "slim", "chest": "medium"})["persona"], "glamour")
        for bad in ({"ethnicity": "x"}, {"persona": "glamour", "face": "soft", "build": "slim", "chest": "medium", "ethnicity": "x"},
                    {"persona": "baddie", "face": "soft", "build": "slim", "chest": "medium"}):
            with self.assertRaises(ValueError):
                MS.look_clean(bad)


class WorkshopReadsV2(unittest.TestCase):
    def test_v2_card_gives_codebook_labels_v1_drops_joined_text(self):
        p = {"handle": "@amy", "persona": "old read", "face_body": "old fb", "remembered_for": "", "bio": "", "format": "", "desire": "", "confidence": None}
        v2 = dict(c(), face_body={"face": {"value": "soft"}, "build": {"value": "curvy"}, "chest": {"value": "cant_tell"},
                                  "hair": {"colour": "dark_brown", "length": "long"}})
        out = MW._with_card(p, v2)
        self.assertEqual(out["persona"], BOOK["dims"]["persona"]["values"]["glamour"]["label"])
        self.assertIn("Soft", out["face_body"])
        v1 = {"age_look": "early 20s", "face": "Latina", "job": "nurse", "remembered_for": "x"}
        out1 = MW._with_card(p, v1)
        self.assertEqual((out1["persona"], out1["face_body"], out1["remembered_for"]), ("old read", "old fb", "x"))

    def test_no_brand_core_wording(self):
        self.assertNotIn("Brand Core", json.dumps(MW.STEPS) + json.dumps(MW.FIELDS))


if __name__ == "__main__":
    unittest.main()
