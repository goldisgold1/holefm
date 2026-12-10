import sys
import unittest
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))


class TestQualFlowRetired1207(unittest.TestCase):
    def test_lineage_helpers_return_false(self):
        import qual_flow as QF
        self.assertFalse(QF.lineage_ok("anything"))
        self.assertFalse(QF.lineage_ok_work("/api/reel-workspace/media/x.mp4", {}))

    def test_non_bank_reels_not_marked_bank_reel(self):
        import reel_post as RP
        self.assertFalse(RP.bank_reel("EC-DRAFT-3ADF2F33FD-RV1", "/api/reel-workspace/media/9600c36d2f55b002a9857766bf72eb1e.mp4", {}))
        chk = RP.check("C5-PROD-20261029-EC03", "C5-PROD-20261029-EC03-RV1")
        self.assertFalse(chk["ok"])
        self.assertTrue(any(b.startswith(RP.SOURCE_VIDEO_RULE) for b in chk["blockers"]), chk["blockers"])


if __name__ == "__main__":
    unittest.main()
