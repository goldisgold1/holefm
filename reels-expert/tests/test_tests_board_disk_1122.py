"""After a dashboard restart the Stage A picks board shows the last saved board at once (not "building" for minutes) and
rebuilds in the background. Pure: build stubbed, temp disk file."""
import os, sys, tempfile, threading, time, unittest, json
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import tests_board as T  # noqa: E402


class Disk(unittest.TestCase):
    def test_cold_memo_serves_saved_board(self):
        saved = {"model": "M1", "lanes": [{"handle": "@a"}]}
        gate = threading.Event()
        def slow(mid):
            gate.wait(2); return {"model": mid, "lanes": []}
        with mock.patch.dict(T._MEMO, {}, clear=True), mock.patch.object(T, "_BUSY", set()), \
             mock.patch.object(T, "_load", lambda name, default=None: {"M1": {"at": time.time() - 60, "board": saved}}), \
             mock.patch.object(T, "build", slow), mock.patch.object(T, "_save_disk", lambda *a: None):
            out = T.cached("M1")
            gate.set()
        self.assertEqual(out, saved)


if __name__ == "__main__":
    unittest.main()
