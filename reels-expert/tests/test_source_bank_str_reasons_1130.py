"""READY Nov 30: a Reel whose Grok read has plain-text reasons (weekly pattern batch, core/pattern_batch.py:744) must open in
the Reel detail (core/source_bank.reel_detail) instead of raising AttributeError at the reasons list."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import source_bank as SB  # noqa: E402
import state as S  # noqa: E402

ROW = {"code": "DgDTFafRHMc", "embed": "e", "poster": None, "uses": {"ec_ids": []}}


class StrReasons(unittest.TestCase):
    def setUp(self):
        self.saved = (SB.ctx, SB._row, SB.STATE, S.get_campaigns)
        self.tmp = tempfile.TemporaryDirectory()
        SB.STATE = Path(self.tmp.name)
        SB._row = lambda c, cl, cx, dual_from=None: dict(ROW)
        S.get_campaigns = lambda: []

    def tearDown(self):
        SB.ctx, SB._row, SB.STATE, S.get_campaigns = self.saved
        self.tmp.cleanup()

    def detail(self, reasons):
        SB.ctx = lambda max_age=60.0: {"banks": {}, "lib": {}, "q": {"DgDTFafRHMc": {"cluster": "C5"}},
                                       "reads": {"DgDTFafRHMc": {"fits": {"C5": 80}, "reasons": reasons, "analysis_id": "pattern-2026-W48-p1"}}}
        return SB.reel_detail("DgDTFafRHMc", "C5")

    def test_plain_text_reasons_open(self):
        d = self.detail(["weekly pattern batch 2026-W48 part 1: pattern C5"])
        self.assertEqual([{"quote": "weekly pattern batch 2026-W48 part 1: pattern C5"}], d["read"]["reasons"])

    def test_dict_reasons_unchanged(self):
        d = self.detail([{"cluster": "C5", "quote": "Grok Analyst saw a hook"}])
        self.assertEqual([{"cluster": "C5", "quote": "Analyst saw a hook"}], d["read"]["reasons"])


if __name__ == "__main__":
    unittest.main()
