"""vert_finish fold (Nov 30): after the fold, a variation merged into a vertical (NC8 -> C5) passes the bank gate through the merge alias
(cluster_bank.in_bank resolves it to C5). Stage A ranking must then never offer the alias as its own pick: the vertical C5 is the pick.
Setting vert_rank_alias in state/upstream.json settings (verticals mode only, default off = as before). Stubs only, no live state."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(HERE))
os.environ.setdefault("VERTICALS_STATE_DIR", tempfile.mkdtemp(prefix="vert_rank_alias_"))
import verticals as VT  # noqa: E402
import cluster_bank as CB  # noqa: E402
import next_test as NT  # noqa: E402
import cluster_intelligence as CI  # noqa: E402

ST = {"discovered": {"NC8": {"live": True}, "NC20": {"live": True}}, "merged": {"NC8": {"into": "C5"}}, "archived": {},
      "catalog_bank": {"C5": {"state": "bank"}, "C2": {"state": "bank"}}}
DATA = {"clusters": [{"id": i, "evidence_level": "PROMISING"} for i in ("C2", "C5", "NC8", "NC20")]}


class RankAlias(unittest.TestCase):
    def setUp(self):
        self.saved = (CB.bank_on, CB.load, CB.main_posting, VT.FINISH_HOOK, CI.dataset)
        CI.dataset = lambda: DATA   # the live path (data=None) reads the cluster list here
        CB.bank_on = lambda: True
        CB.load = lambda: ST
        CB.main_posting = lambda *a, **k: set()
        self.on = False
        VT.FINISH_HOOK = lambda name: self.on and name == "vert_rank_alias"

    def tearDown(self):
        CB.bank_on, CB.load, CB.main_posting, VT.FINISH_HOOK, CI.dataset = self.saved

    def ids(self):
        return [x["cluster_id"] for x in NT.rank_clusters("acc1", [], None, set(), limit=10)]

    def test_off_keeps_todays_behaviour(self):
        self.assertIn("NC8", self.ids())   # today: the merged alias passes the bank gate through C5

    def test_on_never_offers_a_merged_alias(self):
        self.on = True
        got = self.ids()
        self.assertNotIn("NC8", got)
        self.assertIn("C5", got)
        self.assertIn("C2", got)
        self.assertNotIn("NC20", got)   # not in the bank: the bank gate still decides, unchanged

    def test_on_and_cluster_file_unreadable_holds_aliases_out(self):
        self.on = True
        def boom():
            raise OSError("unreadable")
        CB.load = boom
        got = self.ids()
        self.assertNotIn("NC8", got)


if __name__ == "__main__":
    unittest.main()
