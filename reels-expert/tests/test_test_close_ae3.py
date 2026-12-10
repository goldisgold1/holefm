"""AUDIT_ENG fixes3 #3 (Nov 30): a verdict ends its test, a Stage A does not open under its stock bar, a test short of Reels gets
its no-result past its written time. Each is behind its own setting, OFF = exactly as before. Temp files and fakes only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import test_close as TC  # noqa: E402
import autoloop as A  # noqa: E402

NOW = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)


class Box(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.p = mock.patch.object(TC, "STATE", self.d)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def setting(self, **kw):
        (self.d / "upstream.json").write_text(json.dumps({"settings": kw}))


class FakeS:
    def __init__(self, camp):
        self.camp, self.writes = dict(camp), []

    def get_campaign(self, tid):
        return dict(self.camp) if tid == self.camp["id"] else None

    def upsert_campaign(self, patch):
        self.writes.append(dict(patch))


class EndWithVerdict(Box):
    CAMP = {"id": "camp_s", "ofm_stage": "stage_a", "end": None}

    def test_a1_on_a_final_verdict_writes_the_end_date(self):
        self.setting(verdict_writes_end=True)
        S = FakeS(self.CAMP)
        TC.write_end("camp_s", "PASS", NOW, S)
        self.assertEqual([{"id": "camp_s", "end": "2026-11-30"}], S.writes, "red: a verdict leaves the test running")

    def test_a2_off_writes_nothing(self):
        for kw in ({}, {"verdict_writes_end": False}):
            self.setting(**kw)
            S = FakeS(self.CAMP)
            TC.write_end("camp_s", "PASS", NOW, S)
            self.assertEqual([], S.writes)

    def test_a3_never_a_production_window_or_a_non_final_value(self):
        self.setting(verdict_writes_end=True)
        for camp, val in (({"id": "camp_s", "ofm_stage": "production"}, "PASS"), (self.CAMP, "V2"),
                          ({"id": "camp_s", "ofm_stage": "stage_a", "end": "2026-11-01"}, "FAIL")):
            S = FakeS(camp)
            TC.write_end("camp_s", val, NOW, S)
            self.assertEqual([], S.writes, (camp, val))

    def test_a4_autoloop_decide_writes_the_end_when_on(self):
        import contextlib
        self.setting(verdict_writes_end=True)
        S = FakeS(self.CAMP)
        saved = []
        with mock.patch("state.campaigns_lock", contextlib.nullcontext), mock.patch("state.get_campaign", S.get_campaign), \
                mock.patch("state.upsert_campaign", S.upsert_campaign), mock.patch("reel_schedule._read_payload", lambda c, r, w: {}), \
                mock.patch("reel_schedule.save_read", lambda tid, payload, **k: saved.append(payload)):
            A._decide("camp_s", "PASS", "R2", "basis")
        self.assertEqual("PASS", saved[0]["decision"]["value"])
        self.assertEqual(["camp_s"], [w["id"] for w in S.writes if "end" in w], "red: the verdict is written, the test never ends")
        self.setting()
        S2 = FakeS(self.CAMP)
        with mock.patch("state.campaigns_lock", contextlib.nullcontext), mock.patch("state.get_campaign", S2.get_campaign), \
                mock.patch("state.upsert_campaign", S2.upsert_campaign), mock.patch("reel_schedule._read_payload", lambda c, r, w: {}), \
                mock.patch("reel_schedule.save_read", lambda tid, payload, **k: None):
            A._decide("camp_s", "PASS", "R2", "basis")
        self.assertEqual([], S2.writes, "off: exactly as before")


class StockBar(Box):
    SUPPLY = {"clusters": {"NC9": {"usable": 2}, "C2": {"usable": 73}}}

    def test_b1_pure_refusal_under_the_bar(self):
        self.assertIn("2 usable sources, under the stock bar of 18", TC.stock_refusal("NC9", self.SUPPLY, 18))
        self.assertIsNone(TC.stock_refusal("C2", self.SUPPLY, 18))
        self.assertIn("stock unknown", TC.stock_refusal("NC77", self.SUPPLY, 18), "unknown stock refuses, never a guess")

    def test_b2_open_refusal_only_when_on(self):
        (self.d / "source_supply.json").write_text(json.dumps(self.SUPPLY))
        with mock.patch("upstream_switches.rule_value", lambda rid: {"usable": 18}):
            self.setting()
            self.assertIsNone(TC.open_refusal("NC9"), "off: opens exactly as before")
            self.setting(open_needs_stock=True)
            self.assertIn("under the stock bar", TC.open_refusal("NC9") or "", "red: a Stage A opens on 2 usable sources")
            self.assertIsNone(TC.open_refusal("C2"))


class NoResultShort(Box):
    CAMP = {"id": "camp_s", "ofm_stage": "stage_a", "start": "2026-11-20", "target_reel_count": 6}

    def test_c1_written_due(self):
        # simfix-1202 SIM-1: the clock is its start + the "short of Reels" limit (10 days by default), not start + 3 posting days
        # + 48 h + 12 h (5.5 days, no making or review time: Stage A voided itself). tests/test_simfix_1202.py covers the rest.
        due = TC.written_due(self.CAMP, 10)
        self.assertEqual(datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc), due)
        self.assertIsNone(TC.written_due({"id": "x", "start": "2026-11-20"}, 10), "no design = no due (never guessed)")

    def _plan(self):
        g = {"test_id": "camp_s", "stage": "stage_a", "account": "ig_t", "steps": []}
        step = {"code": "FINISH_SAMPLE", "title": "finish", "why": "short"}
        import state as S
        import next_test as NT
        with mock.patch.object(A, "_short_of_reels", lambda tid: True), mock.patch.object(S, "get_campaign", lambda tid: dict(self.CAMP)), \
                mock.patch.object(TC, "_rule_numbers", lambda: (2, 48, 12.0)), mock.patch.object(TC, "_now", lambda: NOW), \
                mock.patch.object(A, "_reels_made", lambda camp: 0), \
                mock.patch.object(NT, "test_credit_room", lambda now=None: {"ok": True, "n": 3, "why": None}):   # simfix-1202: fakes only
            return A.plan(g, step, A.DEFAULT_RULES)

    def test_c2_on_past_due_closes_as_no_result(self):
        self.setting(noresult_when_short=True)
        a = self._plan()
        self.assertEqual("NO_RESULT", a.get("code"), "red: a test at 0 Reels waits for the Producer forever")
        self.assertEqual("NO_RESULT", a.get("value"), "fix1201: no result is stored as its own value, never FAIL")
        self.assertIn("written time", a.get("basis"))

    def test_c3_off_is_exactly_as_before(self):
        self.setting()
        self.assertEqual("MAKE_REELS", self._plan().get("code"))

    def test_c4_on_but_not_due_yet_keeps_making_reels(self):
        self.setting(noresult_when_short=True)
        self.CAMP = dict(self.CAMP, start="2026-11-29")
        self.assertEqual("MAKE_REELS", self._plan().get("code"))


if __name__ == "__main__":
    unittest.main()
