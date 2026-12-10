"""AUDIT_ENG fixes3 #4 (Nov 30): every fix in the fix ledger and every autopilot scope change also lands in the change log
(state/change_log.json, written only by change_log.add), and a backfill adds the missing ones once (idempotent by key).
Temp dirs only: the change log, the ledger and the scope file all live in the same temp state dir."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import change_log as CL  # noqa: E402


class AddPath(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.store = self.d / "change_log.json"

    def rows(self):
        return json.loads(self.store.read_text())["changes"]

    def test_c1_backfilled_row_has_no_invented_baseline(self):
        r = CL.add("fix F-001: x", None, 14, "PC Claude", key="eng:F-001", at="2026-11-27T10:00:00+00:00", store=self.store)
        self.assertTrue(r["ok"], r)
        row = self.rows()[0]
        self.assertIsNone(row["baseline"])
        self.assertIn("not recorded at the time", row["baseline_note"])
        self.assertEqual("2026-11-27T10:00:00Z", row["at"])
        self.assertEqual("2026-12-11T10:00:00Z", row["read_on"])

    def test_c2_same_key_twice_adds_nothing(self):
        for _ in range(2):
            CL.add("w", None, 14, "b", key="k1", at="2026-11-27T10:00:00Z", store=self.store)
        self.assertEqual(1, len(self.rows()))

    def test_c3_unknown_metric_still_refused_and_old_call_unchanged(self):
        self.assertFalse(CL.add("w", "nope", 14, "b", store=self.store)["ok"])
        with mock.patch.dict(CL.METRICS, {"m": ("label", True, lambda: (7, 3), None)}):
            CL.add("w", "m", 3, "b", key="k2", store=self.store)
        self.assertEqual(7, self.rows()[0]["baseline"], "a live add still reads the metric now as its baseline")


class LedgerWrites(unittest.TestCase):
    def setUp(self):
        import eng_loop as EL
        self.EL = EL
        self.d = Path(tempfile.mkdtemp())
        (self.d / "proof.txt").write_text("p")
        self.p = mock.patch.multiple(EL, STATE=self.d, TICKETS=self.d / "eng_tickets.json", LEDGER=self.d / "eng_ledger.json",
                                     LOCK=self.d / ".eng_loop.lock")
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_l1_a_recorded_fix_adds_one_change_row(self):
        e = self.EL.record_fix("T-1", "autoloop judges", "owner_change", "a rule change", "proof.txt", "", "docs/MODULES.md autoloop",
                               "proof.txt", "PC Claude", seeded=True)
        rows = json.loads((self.d / "change_log.json").read_text())["changes"]
        self.assertEqual([f"eng:{e['id']}"], [r["key"] for r in rows], "red: the fix ledger never writes the change log")


class ScopeWrites(unittest.TestCase):
    def test_s1_a_scope_change_adds_one_change_row(self):
        import autopilot_scope as SC
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(SC, "STATE", d), mock.patch.object(SC, "_known_models", lambda: {"M1"}):
            SC.set_mode("M1", "sourcing", "auto", "Vincent", override="test reason")
            SC.set_mode("M1", "sourcing", "auto", "Vincent", override="test reason")   # no change = no second row
        rows = json.loads((d / "change_log.json").read_text())["changes"]
        self.assertEqual(1, len(rows), "red: the autopilot switch is not in the change log")
        self.assertTrue(rows[0]["key"].startswith("scope:"))
        self.assertIn("manual -> auto", rows[0]["what"])


class Backfill(unittest.TestCase):
    def test_b1_backfill_is_idempotent(self):
        CB = type("CB", (), {"run": staticmethod(lambda d: CL.backfill(d))})
        d = Path(tempfile.mkdtemp())
        (d / "eng_ledger.json").write_text(json.dumps({"fixes": [{"id": "F-001", "at": "2026-11-27T09:00:00+00:00", "part": "autoloop judges",
                                                                   "what_changed": "x", "by": "PC Claude"}]}))
        (d / "autopilot_scope.json").write_text(json.dumps({"log": [{"at": "2026-11-29T23:20:01Z", "by": "Vincent", "model": "M1",
                                                                     "stage": "review", "was": "manual", "now": "auto"}]}))
        self.assertEqual(2, CB.run(d)["added"])
        self.assertEqual(0, CB.run(d)["added"], "a re-run adds nothing")
        before = (d / "eng_ledger.json").read_text() + (d / "autopilot_scope.json").read_text()
        CB.run(d)
        self.assertEqual(before, (d / "eng_ledger.json").read_text() + (d / "autopilot_scope.json").read_text(), "sources untouched")


if __name__ == "__main__":
    unittest.main()
