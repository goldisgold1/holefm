"""v182 (Vincent, direct chat 2026-10-26 17:36 ICT: "we are not making any C10 jobs"): an excluded cluster is never
ranked, planned, started or put on a job-making card; the bridge refuses its jobs."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import job_exclusions as JX  # noqa: E402


class JobExclusions(unittest.TestCase):
    def setUp(self):
        self.f = Path(tempfile.mkdtemp()) / "jx.json"
        self.f.write_text(json.dumps({"no_job_clusters": {"C10": {"by": "owner", "words": "no C10 jobs"}}}))
        self.p = mock.patch.object(JX, "FILE", self.f); self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_match(self):
        self.assertTrue(JX.excluded("C10 · Small Gesture × I Thought of You"))
        self.assertTrue(JX.excluded({"id": "c10"}))
        self.assertIsNone(JX.excluded("C1")); self.assertIsNone(JX.excluded("C100")); self.assertIsNone(JX.excluded(None))
        self.assertEqual(["C10"], JX.mentioned("C1 EC-DRAFT-1, C10 EC-DRAFT-2"))
        self.assertEqual([], JX.mentioned("C1 only"))
        with self.assertRaises(ValueError):
            JX.check("C10")

    def test_no_file_excludes_nothing(self):
        self.f.unlink()
        self.assertIsNone(JX.excluded("C10"))

    def test_ranking_skips_it(self):
        import next_test as NT
        data = {"clusters": [{"id": "C10", "evidence_level": "STRONG"}, {"id": "C1", "evidence_level": "STRONG"}]}
        self.assertEqual(["C1"], [r["cluster_id"] for r in NT.rank_clusters("acct", [], data, set())])

    def test_mirror_for_the_bridge(self):
        m = self.f.with_name("mirror.json")
        with mock.patch.object(JX, "MIRROR", m):
            self.assertTrue(JX.mirror()); self.assertFalse(JX.mirror(), "unchanged: not rewritten")
            self.assertIn("C10", json.loads(m.read_text())["no_job_clusters"])


if __name__ == "__main__":
    unittest.main()


class HeldTests(unittest.TestCase):
    """v184 (Vincent 2026-10-26 19:00 ICT: "No pause that"): a Test on hold gets no autopilot action and no bridge job."""
    def setUp(self):
        self.f = Path(tempfile.mkdtemp()) / "jx.json"
        self.f.write_text(json.dumps({"no_job_clusters": {}, "no_job_tests": {"camp_0015": {"by": "owner", "words": "pause", "reason": "r"}}}))
        self.p = mock.patch.object(JX, "FILE", self.f); self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_held(self):
        self.assertTrue(JX.test_held("camp_0015"))
        self.assertTrue(JX.test_held("CAMP_0015"))
        self.assertIsNone(JX.test_held("camp_0011"))
        self.assertIsNone(JX.test_held(None))
        self.assertIsNone(JX.excluded("C2"))   # the cluster itself stays open

    def test_no_key_holds_nothing(self):
        self.f.write_text(json.dumps({"no_job_clusters": {}}))
        self.assertEqual({}, JX.held_tests())
