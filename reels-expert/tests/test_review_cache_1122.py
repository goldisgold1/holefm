"""Review queue cache serves the last build at once and refreshes in the background when it is older than CACHE_TTL_S
(the HoleBot /review/ page got HTTP 502 while a 10-12 s rebuild ran inside the request). Pure: _build is stubbed."""
import sys, time, threading, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import review_queue as Q  # noqa: E402


class Cache(unittest.TestCase):
    def setUp(self):
        Q._MEM.clear()

    def test_expired_cache_is_served_at_once_and_refreshed_once(self):
        calls, gate = [], threading.Event()
        def slow():
            calls.append(1); gate.wait(2); return {"n": len(calls)}
        Q._MEM["build"] = (time.time() - Q.CACHE_TTL_S - 5, {"n": 0})
        with mock.patch.object(Q, "_build", slow):
            t0 = time.time()
            self.assertEqual(Q.build(), {"n": 0})
            self.assertEqual(Q.build(), {"n": 0})
            self.assertLess(time.time() - t0, 0.5)
            gate.set()
            for _ in range(50):
                if Q._MEM["build"][1] != {"n": 0}: break
                time.sleep(0.05)
        self.assertEqual(len(calls), 1)
        self.assertEqual(Q._MEM["build"][1], {"n": 1})

    def test_cold_and_forced_builds_run_inline(self):
        with mock.patch.object(Q, "_build", lambda: {"fresh": True}):
            self.assertEqual(Q.build(), {"fresh": True})
            Q._MEM["build"] = (time.time() - 999, {"old": True})
            self.assertEqual(Q.build(force=True), {"fresh": True})


if __name__ == "__main__":
    unittest.main()
