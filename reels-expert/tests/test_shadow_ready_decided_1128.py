"""ap1128 Q (builder K's note): autopilot_shadow.ready() counts only DECISIONS: lines where the machine acted, or where a person
answered. Lines that only record that the machine asked Vincent ("asked Vincent (Qn)"), a preview ("preview (not acted)"), a
"not acted: ..." line (sheet_picks while the scope is not auto) or a failed action are not decisions and never make a stage ready.
The 7-day clock runs from the first counted line. All paths temp.
Run: .venv/bin/python -m unittest tests.test_shadow_ready_decided_1128
"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import autopilot_shadow as SH  # noqa: E402

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


class ReadyCountsDecisions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = [T0]
        self.p = [mock.patch.object(SH, "STATE", Path(self.tmp.name)), mock.patch.object(SH, "_now", lambda: self.clock[0])]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def put(self, n, did, tag, would="road_pass:look"):
        for i in range(n):
            SH.record("M1", "look", would, did(i) if callable(did) else did, {}, f"autoloop|a{tag}{i}|{tag}")

    def test_asked_lines_are_not_decisions(self):
        self.put(12, lambda i: f"asked Vincent (Q{i})", "ask")
        self.clock[0] = T0 + timedelta(days=8)
        self.assertFalse(SH.ready("M1", "look"), "12 questions asked are 0 decisions")

    def test_previews_not_acted_and_failed_are_not_decisions(self):
        self.put(4, "preview (not acted)", "preview")
        self.put(4, "not acted: her sourcing scope is not auto", "na")
        self.put(4, lambda i: f"failed: boom {i}", "failed")
        self.clock[0] = T0 + timedelta(days=8)
        self.assertFalse(SH.ready("M1", "look"))

    def test_acted_and_answered_count(self):
        self.put(6, "road_pass:look", "acted")                      # the machine acted (did == would_do)
        self.put(4, "kept as is (Vincent answered)", "answer")      # a person's answer, different from the machine
        self.clock[0] = T0 + timedelta(days=8)
        self.assertTrue(SH.ready("M1", "look"))

    def test_clock_runs_from_the_first_counted_line(self):
        self.put(10, lambda i: f"asked Vincent (Q{i})", "ask")      # day 0: only asks
        self.clock[0] = T0 + timedelta(days=5)
        self.put(10, "road_pass:look", "acted")                     # day 5: ten decisions
        self.clock[0] = T0 + timedelta(days=8)
        self.assertFalse(SH.ready("M1", "look"), "3 days since the first decision, not 8")
        self.clock[0] = T0 + timedelta(days=12, hours=1)
        self.assertTrue(SH.ready("M1", "look"))


if __name__ == "__main__":
    unittest.main()
