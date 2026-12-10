"""poscards-1122 Task 4 follow-up: switch state/market_bot.json "card_v2_required" (default false). While false the live Market bot
keeps saving v1 cards exactly as before and check_v2 runs only when the payload carries v2 blocks; true (set at the Task 12
connector release) refuses v1. Pure: stubs and temp files only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_bot as MB  # noqa: E402

FP = "f" * 16
PACK = {"handle": "@amy", "ready": True, "fingerprint": FP, "picked": 4, "creator": {"bio": "gym & travel"},
        "recent": [{"code": c} for c in ("R1aaaa", "R2aaaa", "R3aaaa", "R4aaaa")], "outliers": []}
ok = lambda e: True  # noqa: E731
V1 = {"core_desire": "to be singled out", "desire_group": "singled_out", "remembered_for": "question captions",
      "face": "soft round face", "age_look": "mid twenties look", "hair": "long dark", "body": "curvy", "role": "flirty dream girl",
      "evidence": ["R1aaaa", "R2aaaa", "R3aaaa"], "confidence": "medium"}
V2 = {"persona": {"value": "unclear", "cites": []},
      "face_body": {"face": {"value": "cant_tell"}, "build": {"value": "cant_tell"}, "chest": {"value": "cant_tell"},
                    "hair": {"colour": "cant_tell", "length": "cant_tell"}},
      "core_desire": "to be singled out", "desire_group": "singled_out", "remembered_for": "question captions",
      "role": "flirty dream girl", "confidence": "medium"}


class Switch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.sw = Path(self.tmp) / "market_bot.json"
        self.p = mock.patch.object(MB, "SWITCH", self.sw)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def set(self, **kw):
        self.sw.write_text(json.dumps(kw), encoding="utf-8")

    def test_default_is_false(self):
        self.assertFalse(MB.card_v2_required())
        self.set(on=True)
        self.assertFalse(MB.card_v2_required())
        self.set(card_v2_required=True)
        self.assertTrue(MB.card_v2_required())

    def test_off_v1_card_saves_as_before(self):
        self.set(on=True)
        r = MB.check_card(dict(V1), PACK, FP, None, resolves=ok)
        self.assertNotIn("v", r)
        self.assertEqual((r["face"], r["age_look"], r["evidence"]), ("soft round face", "mid twenties look", ["R1aaaa", "R2aaaa", "R3aaaa"]))

    def test_off_v1_keeps_old_refusals(self):
        self.assertRaisesRegex(MB.Refused, "adult only", MB.check_card, dict(V1, age_look="16"), PACK, FP, None, resolves=ok)
        self.assertRaisesRegex(MB.Refused, "evidence", MB.check_card, dict(V1, evidence=["R1aaaa"]), PACK, FP, None, resolves=ok)
        self.assertRaisesRegex(MB.Refused, "face", MB.check_card, {k: v for k, v in V1.items() if k != "face"}, PACK, FP, None, resolves=ok)
        self.assertRaisesRegex(MB.Refused, "already read", MB.check_card, dict(V1), PACK, FP, {"fingerprint": FP}, resolves=ok)

    def test_off_v2_payload_is_checked_as_v2(self):
        r = MB.check_card(dict(V2), PACK, FP, {"fingerprint": FP}, resolves=ok)
        self.assertEqual(r["v"], 2)
        self.assertRaises(MB.Refused, MB.check_card, dict(V2, persona={"value": "baddie"}), PACK, FP, None, resolves=ok)
        self.assertRaises(MB.Refused, MB.check_card, dict(V2, clusters=[]), PACK, FP, None, resolves=ok)

    def test_on_v1_refused_v2_saves(self):
        self.set(on=True, card_v2_required=True)
        self.assertRaises(MB.Refused, MB.check_card, dict(V1), PACK, FP, None, resolves=ok)
        self.assertEqual(MB.check_card(dict(V2), PACK, FP, None, resolves=ok)["v"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
