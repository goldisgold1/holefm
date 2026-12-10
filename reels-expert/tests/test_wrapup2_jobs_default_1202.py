"""wrapup2-1202 WR-3: when no Autopilot day limit for Reel jobs is saved, autoloop.mode() reads R-JOBS from the rules of record
(Vincent Nov 5: "Bridge jobs: 50 a day"), never its own copy (it said 8, the Producer's wake cap). The saved setting still wins.
Stubs only, temp policy file. Run: .venv/bin/python -m unittest tests.test_wrapup2_jobs_default_1202"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import autoloop as A  # noqa: E402
import rules_of_record as RR  # noqa: E402


class JobsDefault(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wr3_"))
        self.pol = self.d / "autoloop_policy.json"
        self.pol.write_text("{}", encoding="utf-8")
        self.p = mock.patch.object(A, "POLICY", self.pol)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def test_no_saved_limit_reads_r_jobs_from_the_rule_table(self):
        with mock.patch.object(RR, "load", lambda: {"rules": [{"id": "R-JOBS", "value": 37}]}):
            self.assertEqual(A.mode()["jobs_per_day"], 37)

    def test_an_unreadable_table_falls_back_to_its_seed(self):
        seed = next(v for _a, i, _t, v, _s, _c in RR.SEED_RULES if i == "R-JOBS")
        with mock.patch.object(RR, "load", lambda: None):
            self.assertEqual(A.mode()["jobs_per_day"], seed)
        self.assertEqual(seed, 50)

    def test_never_the_wake_cap(self):
        with mock.patch.object(RR, "load", lambda: None):
            self.assertNotEqual(A.mode()["jobs_per_day"], 8)

    def test_the_saved_setting_wins(self):
        for saved in (12, 0):   # 0 = the owner's "no limit"
            self.pol.write_text(json.dumps({"mode": {"on": False, "jobs_per_day": saved}}), encoding="utf-8")
            with mock.patch.object(RR, "load", lambda: {"rules": [{"id": "R-JOBS", "value": 37}]}):
                self.assertEqual(A.mode()["jobs_per_day"], saved)

    def test_set_mode_saves_the_rule_value(self):
        with mock.patch.object(RR, "load", lambda: {"rules": [{"id": "R-JOBS", "value": 50}]}), \
                mock.patch.object(A, "write_effective", lambda: {}):
            A.set_mode(daily_spend_usd=50)
        self.assertEqual(json.loads(self.pol.read_text())["mode"]["jobs_per_day"], 50)


if __name__ == "__main__":
    unittest.main()
