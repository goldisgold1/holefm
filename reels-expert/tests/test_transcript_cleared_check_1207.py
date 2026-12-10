import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import reel_post as RP


class TestTranscriptClearedCheck1207(unittest.TestCase):
    def test_live_ec01_rv1_cleared_transcript_not_blocked(self):
        chk = RP.check("C2-PROD-20261029-EC01", "C2-PROD-20261029-EC01-RV1")
        self.assertTrue(chk["post_gate"]["transcript_cleared"])
        self.assertEqual(chk["post_gate"]["rule_blockers"], [])
        self.assertTrue(chk["ok"], chk["blockers"])
        self.assertEqual(chk["blockers"], [])

    def test_uncleared_transcript_flag_still_blocks_when_no_rule_blocker(self):
        orig = RP._post_gate

        def fake_gate(card, rv):
            g = dict(orig(card, rv))
            g["transcript_flag"] = True
            g["transcript_cleared"] = False
            g["rule_blockers"] = []
            return g

        with mock.patch.object(RP, "_post_gate", side_effect=fake_gate):
            chk = RP.check("C2-PROD-20261029-EC01", "C2-PROD-20261029-EC01-RV1")
        self.assertFalse(chk["ok"])
        self.assertTrue(any(b.startswith("transcript: ") for b in chk["blockers"]), chk["blockers"])


if __name__ == "__main__":
    unittest.main()
