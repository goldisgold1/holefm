"""READY Nov 30: a Grok read whose reasons are plain strings (the weekly pattern batch writes
reasons=["weekly pattern batch 2026-W48 part 1: pattern C5"], core/pattern_batch.py:744) must not crash the
source supply decision (reels-source-supply + reels-source-reads failed with AttributeError from 01:36 CET)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import source_supply as SS  # noqa: E402
import source_video_fit as SVF  # noqa: E402
import verticals as V  # noqa: E402

NOW = datetime(2026, 11, 30, 3, 0, tzinfo=timezone.utc)
CFG = {"us_fit_min": 70, "cluster_fit_min": 70}


def vf(reasons):
    return {"reader": SVF.READER, "status": "judged", "model": "grok-analyst (video)", "analysis_id": "pattern-2026-W48-p1",
            "judged_at": "2026-11-30T00:35:53Z", "complete": True, "fits": {"C5": 82, "C2": 40}, "us": {"score": 81},
            "icp": {"pass": True, "why": "ok"}, "positioning": {"pass": True, "why": "ok"}, "reasons": reasons}


class StringReasons(unittest.TestCase):
    def setUp(self):
        self._resolve = SVF.resolve
        SVF.resolve = lambda c: c   # no live cluster file in the test
        self._mode = V.MODE_HOOK   # vert-labels-1201: these reads are about the cluster-fit reasons; pin verticals mode off
        V.MODE_HOOK = lambda: None  # (in verticals mode the labels decide: tests/test_vert_labels_1201.py)

    def tearDown(self):
        SVF.resolve = self._resolve
        V.MODE_HOOK = self._mode

    def test_string_reasons_do_not_crash_and_decide(self):
        r = {"content_id": "ig:DgDTFafRHMc", "cluster": "C5", "status": "pending"}
        SS._decide(r, vf(["weekly pattern batch 2026-W48 part 1: pattern C5"]), CFG, NOW, ["C5", "C2"])
        self.assertEqual("recommended", r["status"])
        self.assertEqual([], r["video_fit"]["reasons"])   # a plain string has no cluster: not carried as a cluster reason

    def test_string_reasons_on_a_failing_read_keep_the_quote_path(self):
        r = {"content_id": "ig:X1", "cluster": "C5", "status": "pending"}
        v = vf(["weekly pattern batch 2026-W48 part 1: a one-off (no pattern)", {"cluster": "C5", "kind": "hook", "at": "0:01", "quote": "hi"}])
        v["fits"] = {"C5": 30, "C2": 20}
        SS._decide(r, v, CFG, NOW, ["C5", "C2"])
        self.assertEqual("rejected", r["status"])
        self.assertIn("hook @0:01", r["rejected_reason"])
        self.assertEqual([{"cluster": "C5", "kind": "hook", "at": "0:01", "quote": "hi"}], r["video_fit"]["reasons"])

    def test_dict_reasons_unchanged(self):
        r = {"content_id": "ig:X2", "cluster": "C5", "status": "pending"}
        SS._decide(r, vf([{"cluster": "C5", "kind": "hook", "at": "0:01", "quote": "hi"}, {"cluster": "C9", "quote": "x"}]), CFG, NOW, ["C5", "C2"])
        self.assertEqual("recommended", r["status"])
        self.assertEqual(1, len(r["video_fit"]["reasons"]))


if __name__ == "__main__":
    unittest.main()
