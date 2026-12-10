"""AUDIT_ENG fix 1 (Nov 30): a missing profile-visit number stays missing.

 V1 arm_verdict: a Reel with no visit number is left out of the visit rate (not 0 visits on its reach) and counted as no_visits
 V2 arm_verdict: a Reel with no visit number does not count toward the compared sample
 V3 diag_grid: a Reel with no visit number is left out of the rate and of n, counted as no_visits
 V4 zernio daily record: Zernio's per-Reel profileViews 0 is stored as None (unknown), its raw value kept beside it
 V5 zernio daily record: a real positive profileViews is kept
Temp folders only. ZI_PATH = path of the zernio_insights.py to test (it is pinned: the patched copy is staged, not live).
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="ae1-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT / "core"))
import persona_reads as PR  # noqa: E402


def r(arm, pv, reach=1000, us=50, cluster="C5"):
    return {"arm": arm, "cluster": cluster, "us_pct": us, "profile_visits": pv, "reach": reach}


class ArmVerdict(unittest.TestCase):
    def test_v1_missing_left_out_of_rate(self):
        reels = [r("current", 20), r("new", 30), r("new", None)]
        v = PR.arm_verdict(reels, need=1)
        self.assertEqual(v["by_look"]["new"]["pvr"], 0.03)
        self.assertEqual(v["by_look"]["new"]["no_visits"], 1)

    def test_v2_missing_not_in_sample(self):
        reels = [r("current", 20), r("new", 30), r("new", None)]
        v = PR.arm_verdict(reels, need=1)
        self.assertEqual(v["by_look"]["new"]["compared"], 1)


class DiagGrid(unittest.TestCase):
    def test_v3_missing_left_out(self):
        reels = [{"cluster": "C5", "version": 1, "us_pct": 50, "reach": 1000, "profile_visits": 30, "read_72h": True},
                 {"cluster": "C5", "version": 1, "us_pct": 50, "reach": 1000, "profile_visits": None, "read_72h": True}]
        c = PR.diag_grid(reels)["C5"][1]
        self.assertEqual(c["pvr"], 0.03)
        self.assertEqual(c["n"], 1)
        self.assertEqual(c.get("no_visits"), 1)


def _zi():
    path = os.environ.get("ZI_PATH") or str(ROOT / "core" / "zernio_insights.py")
    spec = importlib.util.spec_from_file_location("zi_under_test", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.S.get_funnel = lambda pid: {}
    return m


class ZernioDaily(unittest.TestCase):
    def test_v4_zero_is_unknown(self):
        m = _zi()
        rec = m._daily_record("p", [{"url": "u1", "metrics": {"views": 100, "profileViews": 0, "reach": 90}}], {})
        self.assertIsNone(rec["reels"]["u1"]["profile_visits"])
        self.assertEqual(rec["reels"]["u1"].get("zernio_profile_views_raw"), 0)

    def test_v5_positive_kept(self):
        m = _zi()
        rec = m._daily_record("p", [{"url": "u1", "metrics": {"views": 100, "profileViews": 7, "reach": 90}}], {})
        self.assertEqual(rec["reels"]["u1"]["profile_visits"], 7)


if __name__ == "__main__":
    unittest.main()
