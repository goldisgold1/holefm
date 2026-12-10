"""Tests for M2 Market ownership + gold-gate hold in core/system_map.py (R-CHANGE-GATE a)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_CORE = os.environ.get("TEST_CORE_DIR")
sys.path[:0] = ([_CORE] if _CORE else []) + [str(ROOT), str(ROOT / "core")]
import system_map as SM  # noqa: E402


def iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestSystemMapM2(unittest.TestCase):
    def _base_state(self, d: Path, *, owner: str | None = "market", gate_pass: bool = False,
                    hold_gate: bool = True, bot_on: bool = True, cards: dict | None = None,
                    handles: dict | None = None, wake_items: dict | None = None) -> None:
        if owner is not None:
            (d / "market_owner.json").write_text(json.dumps({"owner": owner}), encoding="utf-8")
        (d / "market_bot.json").write_text(
            json.dumps({"on": bot_on, "hold_while_gate_closed": hold_gate, "gold_on": True}),
            encoding="utf-8",
        )
        (d / "positioning_gold.json").write_text(
            json.dumps({"checks": {"2026-12": {"pass": gate_pass}}}),
            encoding="utf-8",
        )
        if cards is None:
            cards = {"a": {"v": 3, "at": iso(12)}, "b": {"v": 2, "at": iso(48)}}
        (d / "market_desire.json").write_text(
            json.dumps({"reads": {"old": {"saved_at": "2026-10-29T00:00:00Z"}}, "market": {"cards": cards}}),
            encoding="utf-8",
        )
        if handles is None:
            handles = {
                "a": {"status": "ok"},
                "b": {"status": "ok"},
                "c": {"status": "ok"},
                "gone": {"status": "ok", "removed_at": iso(10)},
            }
        (d / "sourcing.json").write_text(json.dumps({"handles": handles}), encoding="utf-8")
        (d / "wake_items.json").write_text(json.dumps({"items": wake_items or {}}), encoding="utf-8")
        (d / "push_config.json").write_text(json.dumps({"stopped_bots": {}}), encoding="utf-8")

    def test_market_owned_hold_while_gold_gate_closed_and_closes_card(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner="market", gate_pass=False, hold_gate=True, wake_items={
                "wi_1": {"bot": "market", "event": "market_gold", "key": "market:gold:2026-12:a",
                         "woken_at": iso(24), "last_ack": {"at": iso(24)}}
            })
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                C = SM.Ctx()
                r = SM.m2(C)
                self.assertEqual(r["status"], "hold", r)
                self.assertIn("2/3 watched", r["text"])
                self.assertIn("1 v3, 1 v2", r["text"])
                with mock.patch.object(SM.Ctx, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=10), "success")), \
                     mock.patch.object(SM.Ctx, "md", return_value={"competitors": {"processable": 57, "read_current": 1}}):
                    snap = SM.build()
                m2_node = next(n for s in snap["sections"] if s["id"] == "S2" for n in s["nodes"] if n["id"] == "M2")
                self.assertEqual(m2_node["owner"], "market", m2_node)
                self.assertEqual(m2_node["status"], "hold", m2_node)
                self.assertNotIn("competitor-reads", SM._wanted(snap))

    def test_market_owned_working_when_gate_open(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner="market", gate_pass=True, hold_gate=True, wake_items={
                "wi_1": {"bot": "market", "event": "market_competitor", "key": "market:card:c:abc",
                         "state": "done", "woken_at": iso(4), "last_ack": {"at": iso(4)}}
            })
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                C = SM.Ctx()
                r = SM.m2(C)
                self.assertEqual(r["status"], "working", r)
                self.assertIn("2/3 watched", r["text"])
                with mock.patch.object(C, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=15), "success")):
                    ran = SM._ran(C, "M2")
                self.assertTrue(ran["ok"], ran)

    def test_market_owned_broken_when_unheld_and_empty_or_stalled(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner="market", gate_pass=True, hold_gate=False, cards={})
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                r_empty = SM.m2(SM.Ctx())
                self.assertEqual(r_empty["status"], "broken", r_empty)

            self._base_state(st, owner="market", gate_pass=True, hold_gate=False, wake_items={
                "wi_f": {"bot": "market", "event": "market_competitor", "key": "market:card:c:abc",
                         "state": "failed", "updated_at": iso(2)}
            })
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                with mock.patch.object(SM.Ctx, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=10), "success")), \
                     mock.patch.object(SM.Ctx, "md", return_value={"competitors": {"processable": 57, "read_current": 1}}):
                    snap = SM.build()
                m2_node = next(n for s in snap["sections"] if s["id"] == "S2" for n in s["nodes"] if n["id"] == "M2")
                self.assertEqual(m2_node["status"], "broken", m2_node)
                want = SM._wanted(snap)
                self.assertEqual(want["competitor-reads"]["owner"], "market", want)

    def test_market_owned_hold_when_bot_switched_off(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner="market", bot_on=False, gate_pass=True, hold_gate=False)
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                r = SM.m2(SM.Ctx())
                self.assertEqual(r["status"], "hold", r)
                self.assertIn("switched off", r["text"])

    def test_ran_held_silent_does_not_flag_not_running(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner="market", gate_pass=False, hold_gate=True, wake_items={})
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                C = SM.Ctx()
                with mock.patch.object(C, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=10), "success")):
                    ran = SM._ran(C, "M2")
                self.assertIsNot(ran["ok"], False, ran)
                self.assertIn("cards held", ran["text"])

    def test_legacy_analyst_fallback_when_unowned(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            self._base_state(st, owner=None, wake_items={})
            with mock.patch.object(SM, "STATE", st), \
                 mock.patch.object(SM, "MAP", [s for s in SM.MAP if s["id"] == "S2"]):
                with mock.patch.object(SM.Ctx, "unit", return_value=(True, datetime.now(timezone.utc) - timedelta(minutes=10), "success")), \
                     mock.patch.object(SM.Ctx, "md", return_value={"competitors": {"processable": 57, "read_current": 1}}):
                    snap = SM.build()
                m2_node = next(n for s in snap["sections"] if s["id"] == "S2" for n in s["nodes"] if n["id"] == "M2")
                self.assertEqual(m2_node["owner"], "analyst", m2_node)
                self.assertEqual(m2_node["status"], "broken", m2_node)
                self.assertIn("Analyst competitor reads", m2_node["text"])
                self.assertEqual(SM._wanted(snap)["competitor-reads"]["owner"], "analyst")


if __name__ == "__main__":
    unittest.main()
