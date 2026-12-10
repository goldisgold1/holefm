"""chatdue-1123 (Vincent Nov 23: "if 0 need my yes why it show up"): the weekly chat review shows as due (yellow banner, Bird's-eye
"review due") only when at least one proposal waits for his yes. A week passing with 0 proposals is not a task."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import chat_loop_view as CLV  # noqa: E402


def row(due, n):
    return {"creatorId": "c1", "fans": {}, "loop": {"reviewDue": due, "proposals": n}, "firstPpv": {"n": 1, "d": 10, "byAi": 0}}


class Due(unittest.TestCase):
    def test_zero_proposals_not_due(self):
        self.assertFalse(CLV._due({"reviewDue": True, "proposals": 0}))
        self.assertFalse(CLV._due({"reviewDue": True}))

    def test_waiting_proposal_due(self):
        self.assertTrue(CLV._due({"reviewDue": True, "proposals": 2}))
        self.assertFalse(CLV._due({"reviewDue": False, "proposals": 2}))

    def test_station_no_review_due_on_zero(self):
        self.assertNotIn("review due", CLV.station([row(True, 0)])["sub"])
        self.assertIn("review due", CLV.station([row(True, 3)])["sub"])


if __name__ == "__main__":
    unittest.main()
