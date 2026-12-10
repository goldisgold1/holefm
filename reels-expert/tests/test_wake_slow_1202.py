"""lights2-1202 C-LH06: the slow v240 loop detectors run at most every SLOW_EVERY_S; in between the tick gets their last rows (an item
never looks gone); an unreadable cache = run every time; an error still reaches detect(). Temp files only.
Run: .venv/bin/python -m unittest tests.test_wake_slow_1202"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import wake_events as WE  # noqa: E402


class Slow(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="wslow-")) / "wake_detector_cache.json"
        self.calls = 0

    def fn(self):
        self.calls += 1
        return [{"key": f"desire:{self.calls}", "ref": "x"}]

    def test_runs_once_per_window_and_keeps_its_rows(self):
        a = WE._slow("det_x", self.fn, now=1000.0, path=self.p)
        b = WE._slow("det_x", self.fn, now=1000.0 + WE.SLOW_EVERY_S - 1, path=self.p)
        self.assertEqual(self.calls, 1)
        self.assertEqual(a, b)
        c = WE._slow("det_x", self.fn, now=1000.0 + WE.SLOW_EVERY_S, path=self.p)
        self.assertEqual(self.calls, 2)
        self.assertEqual(c[0]["key"], "desire:2")

    def test_unreadable_cache_runs_every_time(self):
        self.p.write_text("{broken")
        WE._slow("det_x", self.fn, now=1.0, path=self.p)
        self.assertEqual(self.calls, 1)

    def test_error_reaches_detect(self):
        def boom():
            raise RuntimeError("loop broke")
        with self.assertRaises(RuntimeError):
            WE._slow("det_y", boom, now=1.0, path=self.p)

    def test_a_clock_going_back_reruns(self):
        WE._slow("det_x", self.fn, now=5000.0, path=self.p)
        WE._slow("det_x", self.fn, now=4000.0, path=self.p)
        self.assertEqual(self.calls, 2)


if __name__ == "__main__":
    unittest.main()
