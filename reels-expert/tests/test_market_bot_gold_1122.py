"""poscards-1122 Task 9 wiring in market_bot: due() carries the month's gold items (positioning_gold.due), the wake detector
words them, and card_save stamps gate_open = positioning_gold.gate()["counting"] on the saved card (fail closed: an unreadable
gold file stamps False). Pure: stub modules only (admin cannot read state/market_desire.json)."""
import contextlib
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_bot as MB  # noqa: E402

NOW = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)
FP = "f" * 16
PACK = {"handle": "@amy", "ready": True, "fingerprint": FP, "picked": 4, "creator": {"bio": "gym"},
        "recent": [{"code": c} for c in ("R1aaaa", "R2aaaa", "R3aaaa", "R4aaaa")], "outliers": []}
V2 = {"persona": {"value": "unclear", "cites": []},
      "face_body": {"face": {"value": "cant_tell"}, "build": {"value": "cant_tell"}, "chest": {"value": "cant_tell"},
                    "hair": {"colour": "cant_tell", "length": "cant_tell"}},
      "core_desire": "to be singled out", "desire_group": "singled_out", "remembered_for": "question captions",
      "role": "flirty dream girl", "confidence": "medium"}
GOLD = {"kind": "gold", "key": "market:gold:2026-12:amy", "handle": "@amy", "month": "2026-12"}


def stub_md(saved):
    def broken(*a, **k):
        raise RuntimeError("no store in a pure test")
    return SimpleNamespace(_flock=contextlib.nullcontext, load=lambda: {"history": []}, _dump=saved.append,
                           bank=broken, group_key=broken, readable=lambda: True)


class Gold(unittest.TestCase):
    def mods(self, gold):
        return mock.patch.dict(sys.modules, {
            "positioning_gold": gold,
            "market_pack": SimpleNamespace(watched=lambda: [], pack=lambda h: PACK),
            "models": SimpleNamespace(load=lambda: {"models": {}})})

    def test_due_appends_gold_items(self):
        gold = SimpleNamespace(due=lambda now=None: [dict(GOLD)], gate=lambda: {"counting": True})
        with self.mods(gold), mock.patch.object(MB, "on", lambda: True), mock.patch.object(MB, "view", lambda strict=False: {}), \
                mock.patch.object(MB, "_md", lambda: stub_md([])), mock.patch.object(MB, "_reread_cap", lambda: 0), mock.patch.object(MB, "gold_on", lambda: True):
            out = MB.due(NOW)
        self.assertIn("market:gold:2026-12:amy", [x["key"] for x in out])

    def test_gold_items_wait_while_gold_is_off(self):
        gold = SimpleNamespace(due=lambda now=None: [dict(GOLD)], gate=lambda: {"counting": True})
        patches = (mock.patch.object(MB, "on", lambda: True), mock.patch.object(MB, "view", lambda strict=False: {}),
                   mock.patch.object(MB, "_md", lambda: stub_md([])), mock.patch.object(MB, "_reread_cap", lambda: 0),
                   mock.patch.object(MB, "gold_on", lambda: False))
        with self.mods(gold), contextlib.ExitStack() as st:
            for p in patches: st.enter_context(p)
            out = MB.due(NOW)
        self.assertNotIn("market:gold:2026-12:amy", [x["key"] for x in out])

    def test_due_survives_a_broken_gold_module(self):
        def boom(now=None):
            raise OSError("gold unreadable")
        gold = SimpleNamespace(due=boom, gate=lambda: {"counting": True})
        with self.mods(gold), mock.patch.object(MB, "on", lambda: True), mock.patch.object(MB, "view", lambda strict=False: {}), \
                mock.patch.object(MB, "_md", lambda: stub_md([])), mock.patch.object(MB, "_reread_cap", lambda: 0):
            out = MB.due(NOW)
        self.assertFalse([x for x in out if x["kind"] == "gold"])

    def test_detector_words_a_gold_item(self):
        with mock.patch.object(MB, "due", lambda now=None: [dict(GOLD)]):
            rows = MB.det_market({})
        self.assertEqual(rows[0]["event"], "market_gold")
        self.assertIn("gold", rows[0]["note"].lower()); self.assertIn("@amy", rows[0]["note"])

    def save(self, gold):
        saved = []
        with self.mods(gold), mock.patch.object(MB, "_md", lambda: stub_md(saved)), \
                mock.patch.object(MB, "her_clusters", lambda h: []), mock.patch.object(MB, "_after_card", lambda rec, h: None):
            r = MB.card_save("amy", dict(V2), fingerprint_seen=FP, by="market", request_id="market-test-1")
        return r["card"], saved

    def test_card_save_stamps_gate_open(self):
        card, saved = self.save(SimpleNamespace(gate=lambda: {"counting": False, "why": "gold check 2026-11 under the bar"}))
        self.assertIs(card["gate_open"], False); self.assertTrue(saved)
        card, _ = self.save(SimpleNamespace(gate=lambda: {"counting": True}))
        self.assertIs(card["gate_open"], True)

    def test_card_save_gate_fails_closed(self):
        def boom():
            raise OSError("gold unreadable")
        card, _ = self.save(SimpleNamespace(gate=boom))
        self.assertIs(card["gate_open"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
