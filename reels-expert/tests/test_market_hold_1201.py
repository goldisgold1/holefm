"""fix1201 (Vincent Dec 1 2026, "yeah"): while the gold accuracy gate is closed, the Market bot gets no new card jobs; it is offered
ONLY its gold blind reads. Every other item stays listed but HELD (wake row "held"), so the wake queue never closes it as done or
loses it; it comes back ready when the gate opens. Switch: state/market_bot.json "hold_while_gate_closed" (default true).
Pure: stub modules and a temp switch file only; no live store is read or written."""
import contextlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_bot as MB  # noqa: E402
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)
PACK = {"handle": "@amy", "ready": True, "fingerprint": "f" * 16, "picked": 4, "recent": [], "outliers": []}
GOLD = {"kind": "gold", "key": "market:gold:2026-12:bea", "handle": "@bea", "month": "2026-12"}


class Hold(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.switch = Path(self.tmp.name) / "market_bot.json"
        self.switch.write_text(json.dumps({"on": True, "gold_on": True}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def due(self, counting, switch=None, gate_boom=False):
        if switch is not None:
            self.switch.write_text(json.dumps(dict({"on": True, "gold_on": True}, **switch)), encoding="utf-8")
        def gate():
            if gate_boom:
                raise OSError("gold unreadable")
            return {"counting": counting, "why": "gold check 2026-11 under the agreement bar"}
        gold = SimpleNamespace(due=lambda now=None: [dict(GOLD)], gate=gate)
        mods = {"positioning_gold": gold, "market_pack": SimpleNamespace(watched=lambda: [PACK], pack=lambda h: PACK),
                "models": SimpleNamespace(load=lambda: {"models": {}}),
                "positioning_values": SimpleNamespace(tick=lambda *a, **k: None, rereads=lambda *a, **k: set(), load_store=lambda: {}),
                "model_after": SimpleNamespace(due_items=lambda: [{"kind": "options_model", "key": "market:options:M2:persona:reel",
                                                                    "model": "M2", "half": "reel", "handles": ["@amy"]}])}
        with mock.patch.dict(sys.modules, mods), mock.patch.object(MB, "SWITCH", self.switch), \
                mock.patch.object(MB, "view", lambda strict=False: {"cards": {}, "memos": {}}), \
                mock.patch.object(MB, "_md", lambda: SimpleNamespace(load=lambda: {"market": {}}, readable=lambda: True)), \
                mock.patch.object(MB, "_reread_cap", lambda: 0):
            return MB.due(NOW)

    def test_gate_closed_holds_everything_but_gold_reads(self):
        out = self.due(counting=False)
        by = {x["kind"]: x for x in out}
        self.assertIn("competitor", by); self.assertIn("memo", by); self.assertIn("options_model", by); self.assertIn("gold", by)
        self.assertFalse(by["gold"].get("held"), "gold reads are the one job still offered")
        for k in ("competitor", "memo", "options_model"):
            self.assertTrue(by[k].get("held"), f"{k} must wait while the gate is closed")
            self.assertIn("gold", by[k]["held"])

    def test_gate_open_holds_nothing(self):
        self.assertFalse([x for x in self.due(counting=True) if x.get("held")])

    def test_switch_off_is_the_old_behaviour(self):
        self.assertFalse([x for x in self.due(counting=False, switch={"hold_while_gate_closed": False}) if x.get("held")])

    def test_unreadable_gold_file_holds(self):   # fails closed, like gate_open()
        out = self.due(counting=True, gate_boom=True)
        self.assertTrue(all(x.get("held") for x in out if x["kind"] != "gold"))
        self.assertTrue([x for x in out if x["kind"] == "competitor"])

    def test_wake_rows_carry_the_hold(self):
        with mock.patch.object(MB, "due", lambda now=None: [dict(GOLD), {"kind": "competitor", "key": "market:card:amy:ff", "handle": "@amy",
                                                                         "fingerprint": "ff", "held": MB.HOLD_WHY}]):
            rows = {r["event"]: r for r in MB.det_market({})}
        self.assertEqual(rows["market_competitor"]["held"], MB.HOLD_WHY)
        self.assertNotIn("held", rows["market_gold"])

    def test_wake_queue_holds_then_reoffers_never_closes_as_done(self):
        """The real reconcile (core/wake_dispatch, read only): a held card item is never woken, an already-ready one moves to held,
        and when the gate opens it is ready again. Nothing is closed as done without a card."""
        card = {"key": "market:card:amy:ff", "bot": "market", "event": "market_competitor", "kind": "routine", "ref": "market:card:amy:ff",
                "account": "the market", "cluster": "", "due": "2026-12-02", "gone_means": "done", "note": "Read competitor @amy"}
        cfg = {"max_attempts": 3, "rearm_h": 6}
        d = {"items": {}, "episodes": {}}
        with mock.patch.object(WD, "_needs_yes", lambda: False):
            WD.reconcile(d, [dict(card)], NOW, cfg)                         # offered before the hold: ready
            it = next(iter(d["items"].values())); self.assertEqual(it["state"], "ready")
            WD.reconcile(d, [dict(card, held=MB.HOLD_WHY)], NOW, cfg)     # gate closed: held, not cancelled, not done
            self.assertEqual(it["state"], "held"); self.assertEqual(it["held_reason"], MB.HOLD_WHY)
            d2 = {"items": {}, "episodes": {}}
            WD.reconcile(d2, [dict(card, held=MB.HOLD_WHY)], NOW, cfg)    # a new item made while closed starts held
            self.assertEqual(next(iter(d2["items"].values()))["state"], "held")
            WD.reconcile(d, [dict(card)], NOW, cfg)                         # gate open again: offered again
            self.assertEqual(it["state"], "ready")
        self.assertIsNone(it.get("done_at"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
