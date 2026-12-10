"""poscards-1122 Task 4: Card v2 check. The server refuses what breaks a codebook rule; the cluster block is filled by the server
from the Analyst's Reel labels (the Market bot never writes clusters). Pure: stubs only (admin cannot read state/market_desire.json)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402
import positioning_card as PCARD  # noqa: E402

BOOK = PC.load()
PACK = {"handle": "@amy", "ready": True, "fingerprint": "f" * 16, "creator": {"bio": "california girl / gym & travel"},
        "recent": [{"code": c} for c in ("R1aaaa", "R2aaaa", "R3aaaa", "R4aaaa")], "outliers": []}
ok = lambda e: True  # noqa: E731


def card(**kw):
    c = {"persona": {"value": "glamour", "cites": [{"id": "reel:R1aaaa#0", "note": "studio"}, {"id": "reel:R2aaaa#1", "note": "hotel"}, {"id": "pin:R3aaaa", "note": "portrait"}]},
         "face_body": {"face": {"value": "soft", "cites": [{"id": f"reel:R{i}aaaa#0", "note": "soft jaw"} for i in (1, 2, 3)]},
                       "build": {"value": "curvy", "cites": [{"id": "reel:R1aaaa#2", "note": "full body"}, {"id": "reel:R2aaaa#2", "note": "full body"}]},
                       "chest": {"value": "cant_tell", "cites": []}, "hair": {"colour": "dark_brown", "length": "long", "cites": [{"id": "reel:R1aaaa#0", "note": ""}, {"id": "reel:R2aaaa#0", "note": ""}]}},
         "core_desire": "to be singled out", "desire_group": "singled_out", "remembered_for": "question captions", "role": "flirty dream girl", "confidence": "medium"}
    c.update(kw)
    return c


class Card(unittest.TestCase):
    def test_good_card_counts(self):
        r = PCARD.check_v2(card(), PACK, BOOK, ok, [{"id": "C5", "reels": ["R1aaaa", "R2aaaa", "R3aaaa"], "n": 3}])
        self.assertEqual(r["v"], 2); self.assertTrue(r["checks"]["counted"]); self.assertEqual(r["clusters"][0]["id"], "C5")

    def test_persona_needs_two_surfaces(self):
        c = card(); c["persona"]["cites"] = [{"id": f"reel:R{i}aaaa#0", "note": "x"} for i in (1, 2, 3)]
        self.assertRaisesRegex(PC.Refused, "2\\+ surfaces", PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_persona_needs_three_cites(self):
        c = card(); c["persona"]["cites"] = c["persona"]["cites"][1:]
        self.assertRaisesRegex(PC.Refused, "3\\+", PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_unclear_and_cant_tell_always_save_but_do_not_count(self):
        c = card(persona={"value": "unclear", "cites": []}); c["face_body"]["face"] = {"value": "cant_tell", "cites": []}
        r = PCARD.check_v2(c, PACK, BOOK, ok, [])
        self.assertFalse(r["checks"]["counted"]); self.assertEqual(set(r["checks"]["why_not"]), {"persona unclear", "face can't tell", "under 3 Reels in any cluster"})

    def test_face_needs_three_frames_build_two(self):
        c = card(); c["face_body"]["face"]["cites"] = c["face_body"]["face"]["cites"][:2]
        self.assertRaises(PC.Refused, PCARD.check_v2, c, PACK, BOOK, ok, [])
        c = card(); c["face_body"]["build"]["cites"] = c["face_body"]["build"]["cites"][:1]
        self.assertRaises(PC.Refused, PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_dead_frame_refused_and_named(self):
        self.assertRaisesRegex(PC.Refused, "reel:R2aaaa#1", PCARD.check_v2, card(), PACK, BOOK, lambda e: e != "reel:R2aaaa#1", [])

    def test_cite_outside_her_pack_refused(self):
        c = card(); c["persona"]["cites"][0]["id"] = "reel:ZZZZZZ#0"
        self.assertRaises(PC.Refused, PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_banned_words_and_fields_refused(self):
        c = card(); c["face_body"]["face"]["cites"][0]["note"] = "soft Latina face"
        self.assertRaises(PC.Refused, PCARD.check_v2, c, PACK, BOOK, ok, [])
        for k in ("age_look", "ethnicity", "clusters"):
            self.assertRaises(PC.Refused, PCARD.check_v2, card(**{k: "x"}), PACK, BOOK, ok, [])

    def test_black_dress_in_a_note_is_fine(self):
        c = card(); c["persona"]["cites"][0]["note"] = "black dress, studio"
        self.assertEqual(PCARD.check_v2(c, PACK, BOOK, ok, [])["persona"]["value"], "glamour")

    def test_bio_cite_must_quote_her_bio(self):
        c = card(); c["persona"]["cites"][2] = {"id": "bio", "note": "bio says: gym & travel"}
        PCARD.check_v2(c, PACK, BOOK, ok, [])
        c["persona"]["cites"][2]["note"] = "bio says: runway model"
        self.assertRaises(PC.Refused, PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_format_named_as_pattern_refused(self):
        c = card(outside_patterns=[{"name": "thirst trap", "reels": ["R1aaaa", "R2aaaa"]}])
        self.assertRaisesRegex(PC.Refused, "format", PCARD.check_v2, c, PACK, BOOK, ok, [])

    def test_cluster_block_from_labels_only(self):
        reels = [{"code": f"R{i}aaaa"} for i in range(1, 8)]
        truth = lambda code, lab: {"R1aaaa": "C5", "R2aaaa": "C5", "R3aaaa": "C5", "R4aaaa": "C2", "R5aaaa": "C2", "R6aaaa": "new"}.get(code)  # noqa: E731
        self.assertEqual(PCARD.cluster_block(reels, {}, truth, {"C5", "C2"}, 3, 3), [{"id": "C5", "lane": "reel", "reels": ["R1aaaa", "R2aaaa", "R3aaaa"], "n": 3}])   # T13: rows carry the lane

    def test_cluster_block_ignores_ids_outside_the_bank_and_caps_at_three(self):
        reels = [{"code": f"{c}{i}aaaa"} for c in "ABCD" for i in range(3)] + [{"code": f"X{i}aaaa"} for i in range(3)]
        truth = lambda code, lab: {"A": "C1", "B": "C2", "C": "C3", "D": "C4", "X": "ZZ9"}[code[0]]  # noqa: E731
        out = PCARD.cluster_block(reels, {}, truth, {"C1", "C2", "C3", "C4"}, 3, 3)
        self.assertEqual(len(out), 3); self.assertNotIn("ZZ9", [o["id"] for o in out])


if __name__ == "__main__":
    unittest.main(verbosity=2)
