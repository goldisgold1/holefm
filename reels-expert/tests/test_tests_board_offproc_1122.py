"""The Stage A picks board is built by its own timer process, never inside the dashboard (a build is 4+ min of CPU and froze
every other page). With TESTS_BOARD_OFFPROC on, cached() only reads the saved board and never starts a build thread."""
import os, sys, time, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import tests_board as T  # noqa: E402


class OffProc(unittest.TestCase):
    def test_dashboard_never_builds_when_offproc(self):
        called = []
        with mock.patch.dict(os.environ, {"TESTS_BOARD_OFFPROC": "1"}), mock.patch.dict(T._MEMO, {}, clear=True), \
             mock.patch.object(T, "build", lambda m: called.append(m) or {}), \
             mock.patch.object(T, "_load", lambda n, d=None: {"M1": {"at": time.time() - 100, "board": {"model": "M1", "lanes": [1]}}}):
            out = T.cached("M1"); time.sleep(0.2)
        self.assertEqual(called, [])
        self.assertEqual(out["lanes"], [1])

    def test_refresh_all_builds_and_saves_each_model(self):
        saved = []
        with mock.patch.object(T, "build", lambda m: {"model": m, "lanes": []}), \
             mock.patch.object(T, "_save_disk", lambda m, b: saved.append(m)):
            T.refresh_all(["M1", "M2"])
        self.assertEqual(saved, ["M1", "M2"])


if __name__ == "__main__":
    unittest.main()
