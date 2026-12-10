"""fix1201 (Vincent Dec 1 2026, "yeah"): the map counts a card PER FIELD. A field (persona, face, build, ...) counts when the cards
agree with his gold labels (state/positioning_gold.json) on 80%+ of 8+ gold creators; a field under the bar stays "do not count".
This replaces the whole-card stamp (gate_open) on the map build. Pure: stubs, a temp gold file; no live store is read or written."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402
import positioning_gold as PG  # noqa: E402
import market_poscards as MPC  # noqa: E402

BOOK = PC.load()


def gold(n=10, persona="everyday", face="cant_tell", build="cant_tell", **kw):
    return {f"h{i}": dict({"persona": persona, "face": face, "build": build, "chest": "cant_tell", "hair_colour": "cant_tell",
                           "hair_length": "cant_tell", "clusters": []}, **kw) for i in range(n)}


def card(persona="everyday", face="soft", build="curvy", v=2, group="singled_out", counted=True, gate_open=False, hair=None):
    fb = {"face": {"value": face}, "build": {"value": build}, "chest": {"value": "cant_tell"}}
    if hair:
        fb["hair"] = {"colour": hair[0], "length": hair[1], "cites": []}
    return {"v": v, "group_key": group, "persona": {"value": persona, "cites": []}, "face_body": fb,
            "clusters": [{"id": "C5", "reels": ["a", "b", "c"], "n": 3}],
            "checks": {"counted": counted, "why_not": [] if counted else ["persona unclear"]}, "gate_open": gate_open}


def passing(*names):
    return {f: {"agree": 9, "n": 10, "pct": 90, "bar": 80, "min_items": 8, "counts": True} for f in names}


FAIL_PERSONA = dict(passing("face", "build", "desire"), persona={"agree": 5, "n": 21, "pct": 24, "bar": 80, "min_items": 8, "counts": False})
ALL = passing("persona", "face", "build", "desire")


class Scores(unittest.TestCase):
    def test_eighty_percent_of_ten_counts_seventy_does_not(self):
        cards = {f"h{i}": card() for i in range(8)}
        cards.update({"h8": card(persona="glamour"), "h9": card(persona="glamour")})
        s = PG.field_scores_pure(gold(), cards, BOOK)["persona"]
        self.assertEqual((s["agree"], s["n"], s["pct"], s["counts"]), (8, 10, 80, True))
        cards["h7"] = card(persona="glamour")
        s = PG.field_scores_pure(gold(), cards, BOOK)["persona"]
        self.assertEqual((s["agree"], s["n"], s["counts"]), (7, 10, False))

    def test_under_eight_gold_items_never_counts(self):
        s = PG.field_scores_pure(gold(7), {f"h{i}": card() for i in range(7)}, BOOK)["persona"]
        self.assertEqual((s["agree"], s["n"], s["counts"]), (7, 7, False))

    def test_unclear_card_is_a_miss_unlabelled_gold_and_old_cards_are_skipped(self):
        g = gold(10); g["h9"]["persona"] = "unclear"
        cards = {f"h{i}": card() for i in range(7)}
        cards["h7"] = card(persona="unclear"); cards["h8"] = card(v=None)          # h8: v1 card, no codebook read
        s = PG.field_scores_pure(g, cards, BOOK)["persona"]
        self.assertEqual((s["agree"], s["n"]), (7, 8))
        self.assertEqual(s["misses"], [{"handle": "@h7", "gold": "everyday", "card": "unclear"}])

    def test_codebook_examples_never_score(self):   # the bot reads codebook.md, which names them: a prompt example never scores
        book = json.loads(json.dumps(BOOK))
        book["dims"]["persona"]["values"]["everyday"]["examples"] = [{"handle": "@h0"}, {"handle": "@h1"}]
        s = PG.field_scores_pure(gold(), {f"h{i}": card() for i in range(10)}, book)["persona"]
        self.assertEqual((s["n"], s["skipped_examples"]), (8, 2))

    def test_no_gold_labels_for_face_means_it_cannot_count(self):
        s = PG.field_scores_pure(gold(), {f"h{i}": card() for i in range(10)}, BOOK)["face"]
        self.assertEqual((s["n"], s["counts"]), (0, False))

    def test_hair_and_desire_read_their_own_card_paths(self):
        g = gold(8, hair_colour="blonde", hair_length="long", desire="singled_out")
        cards = {f"h{i}": card(hair=("blonde", "long")) for i in range(8)}
        sc = PG.field_scores_pure(g, cards, BOOK)
        self.assertEqual([(sc[f]["agree"], sc[f]["n"]) for f in ("hair_colour", "hair_length", "desire")], [(8, 8)] * 3)
        self.assertTrue(all(sc[f]["counts"] for f in ("hair_colour", "hair_length", "desire")))


class MapPerField(unittest.TestCase):
    def grid(self, cards, fields):
        return MPC.grid(cards, {h: {"views": 100} for h in cards}, BOOK, [], [], {"counting": False}, fields=fields)

    def test_fields_at_the_bar_fill_the_cell_v2_and_v3_cards(self):
        g = self.grid({"amy": card(), "bea": card(v=3)}, ALL)
        self.assertEqual(g["desires"]["singled_out"]["cells"]["everyday|soft · curvy"]["supply"], 2)
        self.assertEqual(g["not_counted"], [])

    def test_persona_under_the_bar_keeps_every_card_out_with_a_plain_gold_reason(self):
        g = self.grid({"amy": card(), "bea": card(v=3)}, FAIL_PERSONA)
        self.assertEqual(g["desires"], {})
        why = g["not_counted"][0]["why"]
        self.assertIn("persona: 5 of 21 agree with his research (24%), gold bar 80%", why)
        self.assertTrue(all("gold" in w for w in why))      # line_live counts 'gold' reasons ("cards wait for the gold check")

    def test_a_field_with_no_gold_labels_says_so(self):
        f = dict(ALL, face={"agree": 0, "n": 0, "pct": None, "bar": 80, "min_items": 8, "counts": False})
        self.assertIn("face: no gold labels in his research yet (needs 8 to count)", self.grid({"amy": card()}, f)["not_counted"][0]["why"])

    def test_the_old_whole_card_stamp_no_longer_decides(self):
        self.assertEqual(self.grid({"amy": card(gate_open=False)}, ALL)["not_counted"], [])
        self.assertEqual(len(self.grid({"amy": card(gate_open=True)}, FAIL_PERSONA)["not_counted"]), 1)

    def test_desire_under_the_bar_puts_the_cell_in_the_no_desire_row(self):
        f = dict(passing("persona", "face", "build"), desire={"agree": 0, "n": 0, "pct": None, "bar": 80, "min_items": 8, "counts": False})
        g = self.grid({"amy": card()}, f)
        self.assertEqual(list(g["desires"]), [MPC.NO_DESIRE])

    def test_drill_and_card_view_follow_the_same_fields(self):
        cards = {"amy": card()}
        args = (cards, {}, {}, lambda *_: None, "everyday", "soft · curvy", "singled_out", lambda h, x: [], {})
        self.assertEqual([r["cluster"] for r in MPC.drill_cell(*args, bank={}, book=BOOK, fields=ALL)], ["C5"])
        self.assertEqual(MPC.drill_cell(*args, bank={}, book=BOOK, fields=FAIL_PERSONA), [])
        self.assertFalse(MPC.card_view("amy", card(), BOOK, {}, fields=FAIL_PERSONA)["counted"])
        self.assertTrue(MPC.card_view("amy", card(), BOOK, {}, fields=ALL)["counted"])
        d = MPC.drill_cluster("C5", cards, {"a": {"code": "a", "creator": "amy", "views": 9}}, {}, lambda c, l: "C5", lambda h, c: [],
                              bank={}, book=BOOK, fields=FAIL_PERSONA)
        self.assertEqual([c["counted"] for c in d["creators"]], [False])


class BuildLive(unittest.TestCase):
    """The live builder measures the fields from the cards it maps and hands them to every part (grid, drill, card view)."""
    def build(self, gold_rows, cards):
        with tempfile.TemporaryDirectory() as td:
            gp = Path(td) / "positioning_gold.json"
            gp.write_text(json.dumps({"creators": gold_rows, "reads": {}, "checks": {}, "conflicts": []}), encoding="utf-8")
            mods = {"market_trends": SimpleNamespace(cluster_truth=lambda code, lab: None),
                    "carousel_labels": SimpleNamespace(drill_inputs=lambda: ({}, {})),
                    "proof_frames": SimpleNamespace(have=lambda h, c: [], have_slides=lambda h, c: [], evidence_url=lambda h, c: None)}
            with mock.patch.dict(os.environ, {"POSITIONING_GOLD": str(gp)}), mock.patch.dict(sys.modules, mods), \
                    mock.patch.object(MPC, "_cards_live", lambda: cards), mock.patch.object(MPC, "_people_live", lambda: {}), \
                    mock.patch.object(MPC, "_reels_live", lambda: {}), mock.patch.object(MPC, "_ours_live", lambda: []), \
                    mock.patch.object(MPC, "_ours_state_live", lambda: {}), mock.patch.object(MPC, "_pending_live", lambda: []), \
                    mock.patch.object(MPC, "_gate_live", lambda: {"counting": False}), mock.patch.object(MPC, "_bank", lambda: {}), \
                    mock.patch.object(MPC, "_read", lambda p, default: default):
                return MPC.build_live()

    def test_today_like_persona_under_the_bar_and_no_face_labels_count_nothing(self):
        cards = {f"h{i}": card(persona="everyday" if i < 5 else "unclear", gate_open=True) for i in range(10)}
        g = self.build(gold(), cards)
        self.assertEqual((g["field_gate"]["persona"]["agree"], g["field_gate"]["persona"]["n"]), (5, 10))
        self.assertFalse(g["field_gate"]["persona"]["counts"]); self.assertEqual(g["field_gate"]["face"]["n"], 0)
        self.assertEqual((g["totals"]["counted"], g["totals"]["cells"]), (0, 0))
        self.assertIn("persona: 5 of 10 agree with his research (50%), gold bar 80%", g["cards"]["h0"]["why"])

    def test_fields_that_pass_fill_the_map_even_for_cards_saved_while_the_old_gate_was_closed(self):
        cards = {f"h{i}": card(gate_open=False) for i in range(10)}
        g = self.build(gold(face="soft", build="curvy", desire="singled_out"), cards)
        self.assertTrue(all(g["field_gate"][f]["counts"] for f in ("persona", "face", "build", "desire")))
        self.assertEqual((g["totals"]["counted"], g["totals"]["cells"]), (10, 1))
        self.assertTrue(g["cards"]["h0"]["counted"])

    def test_unreadable_gold_file_counts_nothing(self):
        with mock.patch.object(PG, "load", side_effect=OSError("unreadable")):
            g = self.build(gold(face="soft", build="curvy"), {f"h{i}": card() for i in range(10)})
        self.assertEqual(g["totals"]["counted"], 0)
        self.assertTrue(any("unreadable" in w for w in g["not_counted"][0]["why"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
