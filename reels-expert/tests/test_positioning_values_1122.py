"""poscards-1122 Task 8: new values and new clusters are handled automatically (Vincent Nov 22: "But i want automatic not me
babysitting it"): merge first, the auto-add bar (3+ creators, each 3 cites from 2+ surfaces, plus an agreeing second blind reader),
30 days provisional, automatic rollback, a weekly digest with Undo (Vincent only). A new DIMENSION stays Vincent's
(rules of record). Pure tests on stubs and temp files: the live store and codebook are never touched.
Run: sudo -u admin python3 tests/test_positioning_values_1122.py"""
import json, os, shutil, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp()
shutil.copy(ROOT / "state" / "positioning_codebook.json", os.path.join(TMP, "book.json"))
os.environ["POSITIONING_VALUES_FILE"] = os.path.join(TMP, "values.json")
os.environ["POSITIONING_CODEBOOK_FILE"] = os.path.join(TMP, "book.json")
import positioning_codebook as PC  # noqa: E402
import positioning_values as PV  # noqa: E402

BOOK = PC.load(); NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)
cr = lambda h: {"handle": h, "cites": [{"id": "reel:R1aaaa#0"}, {"id": "reel:R2aaaa#0"}, {"id": "bio"}]}
prop = lambda label="Gamer / streamer", n=3, **kw: dict({"id": "p1", "dim": "persona", "label": label, "definition": "Plays or streams games on camera as her main world", "must_see": ["gaming setup in 3+ Reels", "game words in bio"], "never": ["one game once"], "creators": [cr(f"@h{i}") for i in range(n)], "by": "market"}, **kw)
sec = lambda vals: {"by": "analyst", "answers": [{"handle": f"@h{i}", "value": v} for i, v in enumerate(vals)]}


class Values(unittest.TestCase):
    def test_near_duplicate_merges_never_adds(self):
        p = prop(label="Girl next door everyday", definition="Ordinary settings, casual outfits, relatable bio")
        self.assertEqual(PV.decide_pure(p, None, BOOK, NOW), {"action": "merge", "into": "everyday"})

    def test_new_value_is_not_merged_by_accident(self):
        self.assertIsNone(PV.merge_first_pure(prop(), BOOK))

    def test_second_reader_picking_an_existing_value_merges(self):
        self.assertEqual(PV.decide_pure(prop(), {"blind": sec(["hobby_host", "hobby_host", "unclear"]), "shown": None}, BOOK, NOW)["into"], "hobby_host")

    def test_waits_under_three_creators_or_without_second_reader(self):
        self.assertEqual(PV.decide_pure(prop(n=2), None, BOOK, NOW)["action"], "wait")
        self.assertEqual(PV.decide_pure(prop(), None, BOOK, NOW)["action"], "wait")

    def test_creator_needs_three_cites_from_two_surfaces(self):
        p = prop(); p["creators"][0]["cites"] = [{"id": "reel:R1aaaa#0"}, {"id": "reel:R2aaaa#0"}, {"id": "reel:R3aaaa#1"}]
        d = PV.decide_pure(p, {"blind": sec(["unclear"] * 3), "shown": sec(["gamer_streamer"] * 3)}, BOOK, NOW)
        self.assertEqual(d["action"], "wait")

    def test_adds_provisional_with_full_entry_when_second_reader_agrees(self):
        d = PV.decide_pure(prop(), {"blind": sec(["unclear"] * 3), "shown": sec(["gamer_streamer"] * 3)}, BOOK, NOW)
        self.assertEqual(d["action"], "add")
        e = d["entry"]; self.assertEqual((e["state"], e["until"][:10], len(e["examples"])), ("provisional", "2026-12-22", 2))
        self.assertTrue(e["definition"] and e["must_see"] and e["never"])

    def test_entry_without_never_is_refused(self):
        d = PV.decide_pure(prop(never=[]), {"blind": sec(["unclear"] * 3), "shown": sec(["gamer_streamer"] * 3)}, BOOK, NOW)
        self.assertEqual(d["action"], "wait")

    def test_disagreeing_second_reader_blocks_the_add(self):
        d = PV.decide_pure(prop(), {"blind": sec(["unclear"] * 3), "shown": sec(["gamer_streamer", "unclear", "unclear"])}, BOOK, NOW)
        self.assertEqual(d["action"], "wait")

    def test_same_agent_cannot_be_the_second_reader(self):
        with self.assertRaises(PC.Refused): PV.second_read_check(prop(), by="market", request_id="second-1")
        with self.assertRaises(PC.Refused): PV.second_read_check(prop(), by="analyst", request_id="analyst-1")
        PV.second_read_check(prop(), by="analyst", request_id="second-1")

    def test_new_dimension_refused(self):
        with self.assertRaisesRegex(PC.Refused, "Vincent"): PV.propose_check("tattoos", "Sleeve")

    def test_banned_or_format_labels_refused(self):
        with self.assertRaises(PC.Refused): PV.propose_check("persona", "Latina spicy")
        with self.assertRaises(PC.Refused): PV.propose_check("cluster", "thirst trap")
        with self.assertRaises(PC.Refused): PV.propose_check("persona", "unclear")

    def test_provisional_review(self):
        e = {"state": "provisional", "until": "2026-12-22T00:00:00Z"}
        self.assertEqual(PV.review_pure(e, 70.0, 5, NOW), "rollback")
        self.assertEqual(PV.review_pure(e, 70.0, 4, NOW), "keep")
        self.assertEqual(PV.review_pure(e, 90.0, 9, datetime(2026, 12, 23, tzinfo=timezone.utc)), "promote")

    def test_rereads_after_add_merge_and_rollback(self):
        cards = {"h0": {"v": 2, "persona": {"value": "unclear", "candidates": []}}, "zz": {"v": 2, "persona": {"value": "unclear", "candidates": ["gamer_streamer"]}},
                 "ok": {"v": 2, "persona": {"value": "glamour"}}, "rb": {"v": 2, "persona": {"value": "gamer_streamer"}}}
        added = {"events": [{"kind": "added", "dim": "persona", "value": "gamer_streamer", "cards": ["@h0"]}]}
        self.assertEqual(PV.rereads(added, cards), {"h0", "zz"})
        rolled = {"events": [{"kind": "rolled_back", "dim": "persona", "value": "gamer_streamer", "cards": []}]}
        self.assertEqual(PV.rereads(rolled, cards), {"rb"})

    def test_card_read_after_the_event_is_not_due_again(self):
        cards = {"h0": {"v": 2, "at": "2026-11-23T00:00:00Z", "persona": {"value": "unclear"}}}
        st = {"events": [{"kind": "added", "at": "2026-11-22T00:00:00Z", "dim": "persona", "value": "gamer_streamer", "cards": ["@h0"]}]}
        self.assertEqual(PV.rereads(st, cards), set())

    def test_shares_and_alarm_levels(self):
        mk = lambda n_unclear, n: {f"h{i}": {"v": 2, "persona": {"value": "unclear" if i < n_unclear else "glamour"}, "face_body": {"face": {"value": "soft"}}} for i in range(n)}
        self.assertEqual(PV.shares(mk(4, 20), BOOK)["level"], "green")     # 20%
        self.assertEqual(PV.shares(mk(5, 20), BOOK)["level"], "yellow")    # 25%
        self.assertEqual(PV.shares(mk(8, 20), BOOK)["level"], "red")       # 40%
        self.assertEqual(PV.shares(mk(10, 19), BOOK)["level"], "green")    # under 20 cards: no alarm

    def test_undo_is_vincent_only(self):
        with self.assertRaises(PermissionError): PV.undo("e1", "Elle")

    def test_digest_one_line_per_event_with_its_id(self):
        st = {"events": [{"id": "e1", "at": "2026-11-17T01:00:00Z", "kind": "added", "dim": "persona", "value": "gamer_streamer"}, {"id": "e2", "at": "2026-11-10T01:00:00Z", "kind": "merged", "dim": "persona", "value": "x", "into": "everyday"}]}
        self.assertEqual([l["event_id"] for l in PV.digest_pure(st, "2026-W47")], ["e1"])


class Flow(unittest.TestCase):
    """End to end on temp files: propose -> second reads -> add provisional -> Undo by Vincent."""
    def setUp(self):
        shutil.copy(ROOT / "state" / "positioning_codebook.json", os.environ["POSITIONING_CODEBOOK_FILE"])
        if os.path.exists(os.environ["POSITIONING_VALUES_FILE"]):
            os.remove(os.environ["POSITIONING_VALUES_FILE"])
        PV.AUTO_ON_HOOK = lambda dim: True

    def tearDown(self):
        PV.AUTO_ON_HOOK = None

    def test_full_cycle_add_then_undo(self):
        for i in range(3):
            p = PV.propose("persona", "Gamer / streamer", "Plays or streams games on camera as her main world",
                           ["gaming setup in 3+ Reels", "game words in bio"], ["one game once"], cr(f"@h{i}"), by="market-worker",
                           request_id=f"market-{i}aaa", now=NOW)
        self.assertEqual(len(p["creators"]), 3)
        need = PV.needs_second_read(PV.load_store())
        self.assertEqual([(x["id"], x["stage"]) for x in need], [(p["id"], "blind")])
        self.assertNotIn("label", need[0])          # blind: the proposal is hidden
        with self.assertRaises(PC.Refused):          # the proposer cannot be its own second reader
            PV.second_read_save(p["id"], [{"handle": "@h0", "value": "unclear"}], by="market-bot", request_id="second-x")
        PV.second_read_save(p["id"], [{"handle": f"@h{i}", "value": "unclear"} for i in range(3)], by="analyst", request_id="second-b1", now=NOW)
        need = PV.needs_second_read(PV.load_store())
        self.assertEqual(need[0]["stage"], "shown")
        r = PV.second_read_save(p["id"], [{"handle": f"@h{i}", "value": "gamer_streamer"} for i in range(3)], by="analyst",
                                request_id="second-s1", now=NOW)
        self.assertEqual(r["decision"]["action"], "add")
        book = PC.load(os.environ["POSITIONING_CODEBOOK_FILE"])
        self.assertEqual(book["dims"]["persona"]["values"]["gamer_streamer"]["state"], "provisional")
        self.assertEqual(PC.check_value(book, "persona", "Gamer / streamer"), "gamer_streamer")
        self.assertEqual(book["version"], BOOK["version"] + 1)
        ev = [e for e in PV.load_store()["events"] if e["kind"] == "added"][0]
        self.assertEqual(sorted(ev["cards"]), ["@h0", "@h1", "@h2"])
        self.assertEqual([l["event_id"] for l in PV.digest_pure(PV.load_store(), "2026-W47")], [ev["id"]])
        PV.undo(ev["id"], "Vincent", now=NOW)
        book = PC.load(os.environ["POSITIONING_CODEBOOK_FILE"])
        with self.assertRaises(PC.Refused):
            PC.check_value(book, "persona", "gamer_streamer")
        self.assertTrue(any(e["kind"] == "undone" and e["of"] == ev["id"] for e in PV.load_store()["events"]))

    def test_nothing_applied_before_the_rule_is_promoted(self):
        PV.AUTO_ON_HOOK = lambda dim: False
        for i in range(3):
            p = PV.propose("persona", "Gamer / streamer", "Plays or streams games on camera as her main world",
                           ["gaming setup in 3+ Reels"], ["one game once"], cr(f"@h{i}"), by="market", request_id=f"market-{i}bbb", now=NOW)
        PV.second_read_save(p["id"], [{"handle": f"@h{i}", "value": "unclear"} for i in range(3)], by="analyst", request_id="second-b2", now=NOW)
        r = PV.second_read_save(p["id"], [{"handle": f"@h{i}", "value": "gamer_streamer"} for i in range(3)], by="analyst",
                                request_id="second-s2", now=NOW)
        self.assertEqual(r["decision"]["action"], "add")
        self.assertFalse(r["applied"])
        self.assertNotIn("gamer_streamer", PC.load(os.environ["POSITIONING_CODEBOOK_FILE"])["dims"]["persona"]["values"])

    def test_cluster_second_read_request_and_answer(self):
        self.assertIsNone(PV.second_read("cluster", "gym_question", {"codes": ["a", "b", "c"], "handles": ["x", "y"], "name": "Gym Q"}))
        need = [x for x in PV.needs_second_read(PV.load_store()) if x["stage"] == "cluster"]
        self.assertEqual(need[0]["id"], "cluster:gym_question"); self.assertNotIn("name", json.dumps(need[0]))
        PV.second_read_save("cluster:gym_question", [{"same_as": "none"}], by="analyst", request_id="second-c1", now=NOW)
        self.assertEqual(PV.second_read("cluster", "gym_question", {}), {"same_as": "none", "by": "analyst"})

    def test_proposals_on_cards_are_picked_up(self):
        cards = {f"h{i}": {"v": 2, "by": "market", "request_id": f"market-{i}ccc", "persona": {"value": "unclear", "cites": cr("x")["cites"],
                 "proposed": {"label": "Gamer / streamer", "definition": "Streams games", "must_see": ["setup"], "never": ["once"]}}} for i in range(3)}
        PV.tick(NOW, cards=cards)
        st = PV.load_store()
        self.assertEqual(len(st["proposals"]["persona:gamer_streamer"]["creators"]), 3)
        self.assertIn("shares", st)


if __name__ == "__main__":
    unittest.main(verbosity=1)
