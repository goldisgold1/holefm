"""fitladder-1123 B (R-FIT-LADDER): a funnel test (bridge page = plumbing) started while plumbing is frozen is recorded as
`locked` and put straight back; a restore is allowed; an open ladder runs it normally."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import funnel_tests as FT  # noqa: E402

FIELDS = FT.FIELDS


class Lock(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.orig = (FT._load, FT._save, FT.rollback, FT._fit_lock)
        self.store = {"tests": []}
        FT._load = lambda: self.store
        FT._save = lambda d: None
        self.rolled = []
        FT.rollback = lambda t: self.rolled.append(t["id"]) or "rolled back"

    def tearDown(self):
        FT._load, FT._save, FT.rollback, FT._fit_lock = self.orig

    def start(self, hyp="cta words"):
        k = FIELDS[0]
        return FT.start(test_id="t1", page_id="p", account_id="acc", before={k: "a"}, after={k: "b"}, hypothesis=hyp, by="Growth")

    def test_frozen_plumbing_locks_and_rolls_back(self):
        FT._fit_lock = lambda a, h: "Bridge plumbing is frozen until POS fit passes (R-FIT-LADDER)"
        rec = self.start()
        self.assertEqual(rec["status"], "locked")
        self.assertIn("R-FIT-LADDER", rec["fit_locked"])
        self.assertEqual(self.rolled, ["t1"])

    def test_open_ladder_runs(self):
        FT._fit_lock = lambda a, h: None
        rec = self.start()
        self.assertEqual(rec["status"], "running")
        self.assertEqual(self.rolled, [])

    def test_restore_skips_the_lock(self):
        FT._fit_lock = self.orig[3]
        self.assertIsNone(FT._fit_lock("acc", "Restore the broken bridge link"))


if __name__ == "__main__":
    unittest.main()
