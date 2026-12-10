"""posmap-1202 C-PS09 (decision A23, Dec 2, under Vincent's "decide the rest yourself"): the Market bot's weekly memo and its bets are
HELD until the positioning rebuild's exam passes (state/persona_exam.json pass true, core/persona_exam). New key beside
hold_while_gate_closed in state/market_bot.json: hold_memo_bets (absent = held: fails closed). While held: the memo wake item is
marked held (never woken, never closed as done) and memo_save refuses before touching the store, so no bet reaches the ledger.
Card jobs keep their own hold (hold_while_gate_closed); this key never touches them.
Stubs and temp dirs only. Usage: .venv/bin/python tests/test_market_bot_memo_hold_1202.py"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="mbh-"))
os.environ["PERSONA_MAP_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_bot as MB  # noqa: E402

SW = TMP / "market_bot.json"
EXAM = TMP / "persona_exam.json"


def switch(**kw):
    SW.write_text(json.dumps({"on": True, "hold_while_gate_closed": True, **kw}), encoding="utf-8")


def exam(passed):
    """A real-shaped exam record for the map on disk (core/persona_exam.passed needs the map stamp and the pair floor)."""
    import persona_exam as PE
    groups = {"MP1": {"level": "group", "members": ["a", "b", "c"]}}
    (TMP / "persona_map.json").write_text(json.dumps({"groups": groups}), encoding="utf-8")
    if passed is None:
        EXAM.write_text("{not json", encoding="utf-8")
    else:
        EXAM.write_text(json.dumps({"pass": passed, "at": "2026-12-02T00:00:00Z", "min_together": PE.MIN_TOGETHER,
                                    "map_stamp": PE.map_stamp(groups)}), encoding="utf-8")


class MemoHold(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(MB, "SWITCH", SW)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        for f in (SW, EXAM):
            if f.exists():
                f.unlink()

    def test_held_while_exam_not_passed(self):
        switch(hold_memo_bets=True)
        exam(False)
        self.assertIn("exam", MB.memo_hold() or "")

    def test_absent_key_is_held(self):
        switch()
        exam(False)
        self.assertTrue(MB.memo_hold())

    def test_key_off_is_the_old_behaviour(self):
        switch(hold_memo_bets=False)
        exam(False)
        self.assertIsNone(MB.memo_hold())

    def test_exam_passed_lifts_the_hold(self):
        switch(hold_memo_bets=True)
        exam(True)
        self.assertIsNone(MB.memo_hold())

    def test_unreadable_exam_is_held(self):
        switch(hold_memo_bets=True)
        exam(None)
        self.assertTrue(MB.memo_hold())
        EXAM.unlink()
        self.assertTrue(MB.memo_hold())

    def test_memo_save_refuses_before_the_store(self):
        switch(hold_memo_bets=True)
        exam(False)
        with mock.patch.object(MB, "_md") as md:
            with self.assertRaises(MB.Refused):
                MB.memo_save({"bets": [{"kind": "cluster", "target": "C2", "n": 5}]}, by="bot", request_id="market-memo-x1")
            md.assert_not_called()

    def test_memo_save_passes_the_hold_when_lifted(self):
        switch(hold_memo_bets=True)
        exam(True)
        sentinel = RuntimeError("past the hold")
        with mock.patch.object(MB, "check_memo", side_effect=sentinel), \
                mock.patch.dict(sys.modules, {"market_pack": types.SimpleNamespace(watched=lambda *a: [])}), \
                mock.patch.object(MB, "_md"):
            with self.assertRaises(RuntimeError) as cm:
                MB.memo_save({}, by="bot", request_id="market-memo-x2")
            self.assertIs(cm.exception, sentinel)

    def test_apply_marks_memo_only_and_keeps_a_first_reason(self):
        items = [{"kind": "memo", "key": "m"}, {"kind": "competitor", "key": "c"}, {"kind": "memo", "key": "m2", "held": "gold"}]
        out = MB.apply_memo_hold(items, "waits for the exam")
        self.assertEqual(out[0]["held"], "waits for the exam")
        self.assertNotIn("held", out[1])
        self.assertEqual(out[2]["held"], "gold")

    def test_due_marks_the_memo_held(self):
        switch(hold_memo_bets=True, hold_while_gate_closed=False)
        exam(False)
        now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)   # a Wednesday: the memo is due
        fakes = {"market_pack": types.SimpleNamespace(watched=lambda *a: []),
                 "models": types.SimpleNamespace(load=lambda: {"models": {}})}
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(MB, "_md") as md, \
                mock.patch.object(MB, "gold_on", return_value=False), mock.patch.object(MB, "gate_open", return_value=(True, "")):
            md.return_value.readable.return_value = True
            md.return_value.load.return_value = {}
            got = [x for x in MB.due(now) if x["kind"] == "memo"]
        self.assertEqual(len(got), 1)
        self.assertIn("exam", got[0].get("held", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
