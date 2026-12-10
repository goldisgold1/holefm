"""ap1128 Task 2.1: core/test_meta.py, the side file of test facts the pinned test record can't hold.
 T1 an unknown test answers {"model": None}
 T2 start facts (model, look_version, persona_version, rule_version) are write-once; same value again = no-op; different = raises
 T3 sample and wait_h may be corrected; each change is logged on the row
 T4 the sweep fills only tests with no row model (via cluster_bank.model_of_test), never overwrites, a second sweep changes nothing
 T5 atomic writes; a missing or half-written file reads as empty; a broken file is kept aside before the next write
All paths are temp; the real state/test_meta.json is never touched. AP1128_CORE (optional) puts a copy of core first (red proofs)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (os.environ.get("AP1128_CORE"), str(ROOT / "core")) if p]
import test_meta as TM  # noqa: E402

ACCS = [{"profile_id": "p1", "model": "M1"}, {"profile_id": "p2", "model": "M2"}, {"profile_id": "p3", "model": None}]
TESTS = [{"id": "camp_0001", "profile_id": "p1"}, {"id": "camp_0002", "profile_id": "p2"}, {"id": "camp_0003", "profile_id": "p3"},
         {"id": "camp_0004", "profile_id": "p9"}, {"id": "camp_0005", "profile_id": "p3", "model": "M2"}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.p = mock.patch.object(TM, "STATE", self.state)
        self.p.start()
        self.src = mock.patch.object(TM, "_tests_and_accounts", lambda: (TESTS, ACCS))
        self.src.start()

    def tearDown(self):
        self.src.stop()
        self.p.stop()
        self.tmp.cleanup()

    def raw(self):
        return json.loads((self.state / "test_meta.json").read_text(encoding="utf-8"))


class T1Unknown(Base):
    def test_unknown_test_is_model_none(self):
        self.assertEqual(TM.of("camp_9999"), {"model": None})
        self.assertEqual(TM.of(None), {"model": None})

    def test_stamp_then_of(self):
        TM.stamp("camp_0001", model="M1", look_version="L2", persona_version="P1", sample=6, wait_h=48, rule_version="v2026.11.24-1", by="auto_tests")
        r = TM.of("camp_0001")
        self.assertEqual((r["model"], r["look_version"], r["persona_version"], r["sample"], r["wait_h"], r["rule_version"], r["by"]),
                         ("M1", "L2", "P1", 6, 48, "v2026.11.24-1", "auto_tests"))

    def test_stamp_needs_model_and_by(self):
        with self.assertRaises(ValueError):
            TM.stamp("camp_0001", model=None, by="x")
        with self.assertRaises(ValueError):
            TM.stamp("camp_0001", model="M1", by="")
        self.assertFalse((self.state / "test_meta.json").exists())


class T2WriteOnce(Base):
    def test_same_again_is_noop(self):
        TM.stamp("camp_0001", model="M1", rule_version="r1", by="a")
        at = self.raw()["tests"]["camp_0001"]["at"]
        before = (self.state / "test_meta.json").read_bytes()
        TM.stamp("camp_0001", model="M1", rule_version="r1", by="b")
        self.assertEqual((self.state / "test_meta.json").read_bytes(), before)
        self.assertEqual(self.raw()["tests"]["camp_0001"]["at"], at)

    def test_model_never_changes(self):
        TM.stamp("camp_0001", model="M1", by="a")
        with self.assertRaises(ValueError):
            TM.stamp("camp_0001", model="M2", by="a")
        self.assertEqual(TM.of("camp_0001")["model"], "M1")

    def test_rule_version_kept_from_start(self):
        TM.stamp("camp_0001", model="M1", rule_version="r1", by="a")
        with self.assertRaises(ValueError):
            TM.stamp("camp_0001", model="M1", rule_version="r2", by="a")
        TM.stamp("camp_0001", model="M1", look_version="L1", by="a")   # a missing fact may still be added
        self.assertEqual((TM.of("camp_0001")["rule_version"], TM.of("camp_0001")["look_version"]), ("r1", "L1"))


class T3Correctable(Base):
    def test_wait_corrected_and_logged(self):
        TM.stamp("camp_0001", model="M1", sample=6, wait_h=48, by="a")
        TM.stamp("camp_0001", model="M1", wait_h=72, by="b")
        row = self.raw()["tests"]["camp_0001"]
        self.assertEqual((row["sample"], row["wait_h"]), (6, 72))
        self.assertEqual(row["log"], [{"at": row["log"][0]["at"], "by": "b", "field": "wait_h", "was": 48, "now": 72}])
        self.assertNotIn("log", TM.of("camp_0001"))

    def test_bad_numbers_refused(self):
        for bad in (-1, "48", True):
            with self.assertRaises(ValueError):
                TM.stamp("camp_0001", model="M1", wait_h=bad, by="a")


class T4Sweep(Base):
    def test_sweep_counts_and_fills(self):
        r = TM.sweep()
        self.assertEqual((r["tests"], r["filled"], r["unknown"], r["had_model"]), (5, 3, 2, 0))
        self.assertEqual(sorted(r["unknown_ids"]), ["camp_0003", "camp_0004"])
        self.assertEqual([TM.of(t)["model"] for t in ("camp_0001", "camp_0002", "camp_0003", "camp_0004", "camp_0005")],
                         ["M1", "M2", None, None, "M2"])
        self.assertEqual(self.raw()["tests"]["camp_0001"]["source"], "sweep:cluster_bank.model_of_test")

    def test_sweep_never_overwrites_a_stamp(self):
        TM.stamp("camp_0001", model="M2", rule_version="r1", by="a")   # a person's stamp disagrees with the account
        TM.sweep()
        self.assertEqual((TM.of("camp_0001")["model"], TM.of("camp_0001")["by"]), ("M2", "a"))

    def test_second_sweep_changes_nothing(self):
        TM.sweep()
        before = (self.state / "test_meta.json").read_bytes()
        r = TM.sweep()
        self.assertEqual((self.state / "test_meta.json").read_bytes(), before)
        self.assertEqual((r["filled"], r["had_model"], r["unknown"]), (0, 3, 2))

    def test_sweep_calls_cluster_bank(self):
        import cluster_bank as CB
        with mock.patch.object(CB, "model_of_test", return_value=None) as m:
            r = TM.sweep()
        self.assertEqual(m.call_count, 5)
        self.assertEqual(r["filled"], 0)


class T5Files(Base):
    def test_half_written_reads_empty_and_is_kept(self):
        (self.state / "test_meta.json").write_text('{"v": 1, "tests": {"camp_0001": {"model": "M1"', encoding="utf-8")
        self.assertEqual(TM.of("camp_0001"), {"model": None})
        TM.stamp("camp_0002", model="M2", by="a")
        self.assertEqual(TM.of("camp_0002")["model"], "M2")
        kept = list(self.state.glob("test_meta.json.broken-*"))
        self.assertEqual(len(kept), 1)
        self.assertIn('"camp_0001"', kept[0].read_text(encoding="utf-8"))

    def test_no_temp_left_behind(self):
        TM.stamp("camp_0001", model="M1", by="a")
        TM.sweep()
        self.assertEqual(sorted(p.name for p in self.state.iterdir() if not p.name.startswith(".test_meta.lock")), ["test_meta.json"])


if __name__ == "__main__":
    unittest.main()
