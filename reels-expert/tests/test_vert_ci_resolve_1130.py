"""vert_finish re-pin test (Nov 30) for core/cluster_intelligence.py add_reel / update_reel (pinned file: re-pinned live in release v270, Dec 2;
the test runs against ROOT/core). Setting vert_ci_resolve (verticals mode only, default off = as before):
  a Reel added to a folded variation (NC8, merged into C5) lands on C5; added to a watching / archived id (NC13) it is refused;
  added to the running test's cluster (NC9) it is kept. Off: every id is taken as given (today).
Run: python -m unittest tests.test_vert_ci_resolve_1130   (CI_UNDER_TEST=path to the file under test; default the staged copy)"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(os.environ.get("REPO") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "core"))
os.environ.setdefault("VERTICALS_STATE_DIR", tempfile.mkdtemp(prefix="vert_ci_"))
import verticals as VT  # noqa: E402
import cluster_bank as CB  # noqa: E402

SRC = Path(os.environ.get("CI_UNDER_TEST") or ROOT / "core" / "cluster_intelligence.py")   # live since v270 (release2-1202)
spec = importlib.util.spec_from_file_location("ci_under_test", SRC)
CI = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CI)

ST = {"discovered": {"NC8": {"live": True}, "NC9": {"live": True}, "NC13": {"live": True}},
      "merged": {"NC8": {"into": "C5"}}, "archived": {"NC13": {"at": "2026-11-30"}}}
CAMPS = {"campaigns": [{"id": "camp_0029", "strategy_cluster": "NC9", "ofm_stage": "stage_a"}]}
REEL = {"code": "DTestCode01", "url": "https://www.instagram.com/reel/DTestCode01/", "handle": "@someone"}


class CIResolve(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "report.json").write_text(json.dumps({"clusters": [{"id": i} for i in ("C2", "C5", "NC8", "NC9", "NC13")],
                                                     "reels": []}))
        CI.REPORT_PATH = tmp / "report.json"
        CI.STATE_DIR = tmp / "ci"
        CI.OVERRIDES_PATH = CI.STATE_DIR / "overrides.json"
        CI.EVENTS_PATH = CI.STATE_DIR / "events.jsonl"
        self.saved = (CB.load, CB._read, VT.FINISH_HOOK)
        CB.load = lambda: ST
        real_read = self.saved[1]
        CB._read = lambda p, d=None: CAMPS if str(p).endswith("campaigns.json") else real_read(p, d)
        self.on = False
        VT.FINISH_HOOK = lambda n: self.on and n == "vert_ci_resolve"

    def tearDown(self):
        CB.load, CB._read, VT.FINISH_HOOK = self.saved

    def landed(self):
        st = json.loads(CI.OVERRIDES_PATH.read_text())
        return st["custom_reels"]["ig:DTestCode01"]["normalized_cluster_id"]

    def test_off_takes_the_id_as_given(self):
        CI.add_reel("NC8", dict(REEL))
        self.assertEqual(self.landed(), "NC8")

    def test_on_merged_variation_lands_on_its_vertical(self):
        self.on = True
        CI.add_reel("NC8", dict(REEL))
        self.assertEqual(self.landed(), "C5")

    def test_on_watching_id_is_refused(self):
        self.on = True
        with self.assertRaises(ValueError) as e:
            CI.add_reel("NC13", dict(REEL))
        self.assertIn("not a vertical", str(e.exception))

    def test_on_running_test_cluster_is_kept(self):
        self.on = True
        CI.add_reel("NC9", dict(REEL))
        self.assertEqual(self.landed(), "NC9")

    def test_on_update_reel_moves_to_the_vertical(self):
        CI.add_reel("C2", dict(REEL))
        self.on = True
        CI.update_reel("ig:DTestCode01", {"normalized_cluster_id": "NC8"})
        st = json.loads(CI.OVERRIDES_PATH.read_text())
        self.assertEqual(st["reel_overrides"]["ig:DTestCode01"]["normalized_cluster_id"], "C5")


if __name__ == "__main__":
    unittest.main()
