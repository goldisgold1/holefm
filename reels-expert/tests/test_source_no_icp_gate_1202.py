"""noicp-1202 (Vincent Dec 2 2026: "the market map is the source of truth we dont filter anything we suppose to map out the
market so we can go in and pick a lane to conquer, why u keep making it scan if it fit our ICP or pos or not remove that rules").
A source pass no longer depends on ICP or positioning: the bars are the vertical from the labels, English or no speech
(R-SOURCE-US, language 18 of 30) and 30 s or shorter. ICP / positioning stay as recorded labels (creator-level labels are the
Market bot's), never a gate. Pure: hooks and patches only, temp folders only.
Run: .venv/bin/python -m unittest tests.test_source_no_icp_gate_1202"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import source_supply as SS  # noqa: E402
import source_video_fit as SVF  # noqa: E402
from tests.test_vert_labels_1201 import Base, read, L_C5, OTHER, NOW  # noqa: E402

MISS = {"pass": False, "why": "not her buyer"}


class NoIcpGate(Base):
    IDS = ["C2", "C5", "NC9"]

    def decide(self, cluster, vf):
        r = {"content_id": "ig:R1", "cluster": cluster, "status": "pending"}
        SS._decide(r, vf, dict(SS.DEFAULTS), NOW, self.IDS)
        return r

    def test_icp_and_positioning_miss_still_passes(self):
        self.labels = {"R1": L_C5}
        r = self.decide("C5", read({"C2": 0, "C5": 0, "NC9": 0}, icp=MISS, pos=MISS))
        self.assertEqual(r["status"], "recommended")
        self.assertNotIn("rejected_reason", r)

    def test_icp_and_positioning_are_kept_as_labels(self):
        self.labels = {"R1": L_C5}
        r = self.decide("C5", read({"C2": 0, "C5": 0, "NC9": 0}, icp=MISS))
        self.assertIn("label", r["checks"]["icp_fit"])
        self.assertIn("not her buyer", r["checks"]["icp_fit"])
        self.assertEqual(r["video_fit"]["icp"], MISS)

    def test_a_read_without_icp_or_positioning_passes(self):
        self.labels = {"R1": L_C5}
        vf = read({"C2": 0, "C5": 0, "NC9": 0})
        vf.pop("icp"), vf.pop("positioning")
        self.assertEqual(self.decide("C5", vf)["status"], "recommended")

    def test_language_still_rejects(self):
        self.labels = {"R1": L_C5}
        r = self.decide("C5", read({"C2": 0, "C5": 0, "NC9": 0}, us=OTHER, icp=MISS))
        self.assertEqual(r["status"], "rejected")
        self.assertIn("language", r["rejected_reason"])
        self.assertNotIn("ICP", r["rejected_reason"])

    def test_dual_credit_ignores_icp_and_positioning(self):
        self.labels = {"A": L_C5}
        row = {"url": "https://www.instagram.com/reel/A/", "content_id": "ig:A", "normalized_cluster_id": "C2", "us_fit_score": 70}
        vf = {"A": read({"C5": 0}, icp=MISS, pos=MISS)}
        self.assertEqual([r["content_id"] for r in SS.dual_credit("C5", [row], vf, dict(SS.DEFAULTS))], ["ig:A"])


class CompleteWithoutCards(unittest.TestCase):
    """A full read (every cluster + US) is complete without ICP / positioning (pattern-batch reads carry none)."""
    def test_record_complete_without_icp(self):
        d = Path(tempfile.mkdtemp(prefix="noicp_"))
        with mock.patch.object(SVF, "STORE", d / "svf.json"), mock.patch.object(SVF, "LOCK", d / ".lock"), \
                mock.patch.object(SVF, "judge_ids", lambda: ["C2", "C5"]), mock.patch.object(SVF, "refresh_card", lambda *a, **k: None, create=True):
            rec = SVF.record_analyst("ZZ1", fits={"C2": 10, "C5": 70}, us={"score": 60}, icp=None, positioning=None, analysis_id="GRA-T")
        self.assertTrue(rec["complete"])


if __name__ == "__main__":
    unittest.main()
