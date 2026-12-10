"""sourcing2-1202 C-SL12 / decision A30 (Dec 2, under Vincent's delegation "decide the rest yourself all of it base on our goals
visions"): a new desire the reader found by itself approves itself as a LABEL once 3+ creators share it (it changes no step: desire
stays a label until 10 tests show it predicts), logged with when, and Vincent can Undo it (an undone desire never approves itself
again). Stubs only; the state folder is a temp folder."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="dsa-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import desire_map as DM  # noqa: E402


class _SC:
    @staticmethod
    def basis(ts):
        return None

    @staticmethod
    def trend_of(rows, basis):
        return "unknown"


DM._scores = lambda: _SC
REELS = {f"r{i}": {"creator": f"c{i % 4}", "views": 100, "x": 1.0} for i in range(8)}
LAB = {f"r{i}": {"desire": "other:girl asking him to rate her outfit"} for i in range(8)}
LAB["r7"] = {"desire": "other:a rare one"}
DM.LABELS_HOOK = lambda: LAB
DM.REELS_HOOK = lambda: REELS


class SelfApprove(unittest.TestCase):
    def setUp(self):
        for p in TMP.glob("*.json"):
            p.unlink()

    def test_three_creators_approve_it_as_a_label(self):
        DM.NOW_HOOK = lambda: "2026-12-02T03:00:00Z"
        out = DM.build()
        d = next(x for x in out["desires"] if x["key"].startswith("other:girl"))
        self.assertEqual(d["status"], "approved")
        self.assertEqual(d["approved_at"], "2026-12-02T03:00:00Z")
        self.assertIn("A30", d["approved_by"])
        self.assertEqual([x["key"] for x in out["emerging"]], ["other:a rare one"])

    def test_approval_time_is_kept_across_nights(self):
        DM.NOW_HOOK = lambda: "2026-12-02T03:00:00Z"
        DM.build()
        DM.NOW_HOOK = lambda: "2026-12-03T03:00:00Z"
        d = next(x for x in DM.build()["desires"] if x["key"].startswith("other:girl"))
        self.assertEqual(d["approved_at"], "2026-12-02T03:00:00Z")

    def test_vincent_can_undo_and_it_stays_undone(self):
        DM.NOW_HOOK = lambda: "2026-12-02T03:00:00Z"
        DM.build()
        key = "other:girl asking him to rate her outfit"
        with self.assertRaises(PermissionError):
            DM.undo(key, "Elle")
        DM.undo(key, "Vincent")
        DM.NOW_HOOK = lambda: "2026-12-03T03:00:00Z"
        out = DM.build()
        d = next(x for x in out["desires"] if x["key"] == key)
        self.assertEqual(d["status"], "undone")
        self.assertEqual(out["undone"][key]["by"], "Vincent")

    def test_bank_desires_stay_bank(self):
        LAB["r0"] = {"desire": "singled_out"}
        try:
            DM.NOW_HOOK = lambda: "2026-12-02T03:00:00Z"
            d = next(x for x in DM.build()["desires"] if x["key"] == "singled_out")
            self.assertEqual(d["status"], "bank")
        finally:
            LAB["r0"] = {"desire": "other:girl asking him to rate her outfit"}


if __name__ == "__main__":
    unittest.main()
