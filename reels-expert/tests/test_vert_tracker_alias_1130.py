"""vert_finish fold (Nov 30): the tracker's "new clusters ready for the next Stage A" light skips archived ids but not merged ones, so after
the fold a variation merged into a vertical (NC8 -> C5) would count as a new cluster ready. Setting vert_tracker_alias (verticals mode only,
default off = as before): a merged id is skipped like an archived one. Temp folders and stubs only."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ.setdefault("VERTICALS_STATE_DIR", tempfile.mkdtemp(prefix="vert_tracker_alias_"))
import verticals as VT  # noqa: E402

spec = importlib.util.spec_from_file_location("st_alias_under_test", ROOT / "core" / "system_tracker.py")
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)
ST.STAGEA_VERT_HOOK = lambda: None   # lights2-1202: the alias setting is a cluster-mode light case (verticals mode: test_lights2_tracker_1202)


def run(on: bool):
    tmp = Path(tempfile.mkdtemp())
    sup = {"NC8": {"usable": 20, "in_use": 0, "threshold": 14}, "NC9": {"usable": 1, "in_use": 0, "threshold": 14}}
    (tmp / "source_supply.json").write_text(json.dumps({"clusters": sup}))
    (tmp / "source_clusters.json").write_text(json.dumps({"discovered": {"NC8": {"live": True}, "NC9": {"live": True}},
                                                          "merged": {"NC8": {"into": "C5"}}, "archived": {}}))
    (tmp / "stage_a_hold.json").write_text(json.dumps({"keep": ["C2", "C5"], "old": []}))
    ST.STATE = tmp
    saved = VT.FINISH_HOOK
    VT.FINISH_HOOK = lambda name: on and name == "vert_tracker_alias"
    try:
        return ST.CHECKS["stagea_ready"](ST.Ctx(), {"green_at": 2})
    finally:
        VT.FINISH_HOOK = saved


class TrackerAlias(unittest.TestCase):
    def test_off_keeps_todays_count(self):
        r = run(False)
        self.assertEqual(r["value"], 1)          # today: the merged NC8 counts as ready
        self.assertIn("NC8", r["face"])

    def test_on_skips_a_merged_alias(self):
        r = run(True)
        self.assertEqual(r["value"], 0)
        self.assertNotIn("NC8", r["face"])
        self.assertIn("NC9 1/14", r["face"])    # a live, unmerged cluster is still listed as short


if __name__ == "__main__":
    unittest.main()
