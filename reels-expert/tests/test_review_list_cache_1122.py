"""The HoleBot /review/ list answers at once from the last finished list (memory, then disk after a restart) and refreshes it
in the background: HoleBot's bridge closes a request after ~10 s, and a cold list took 10-14 s (HTTP 502). Pure: stubs."""
import importlib, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]


class ListCache(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); os.environ["REVIEW_LIST_CACHE_DIR"] = self.d
        import review_queue as Q; importlib.reload(Q); self.Q = Q

    def test_cold_builds_inline_then_serves_fast_and_refreshes_once(self):
        Q, calls, gate = self.Q, [], threading.Event()
        def make(person):
            calls.append(person)
            if len(calls) > 1: gate.wait(2)
            return {"n": len(calls)}
        with mock.patch.object(Q, "_list_payload_build", make):
            self.assertEqual(Q.list_payload("Vincent"), {"n": 1})
            Q._LIST["Vincent"] = (time.time() - Q.CACHE_TTL_S - 1, {"n": 1})
            t0 = time.time()
            self.assertEqual(Q.list_payload("Vincent"), {"n": 1})
            self.assertEqual(Q.list_payload("Vincent"), {"n": 1})
            self.assertLess(time.time() - t0, 0.5)
            gate.set()
            for _ in range(60):
                if Q._LIST["Vincent"][1] == {"n": 2}: break
                time.sleep(0.05)
        self.assertEqual(calls, ["Vincent", "Vincent"])

    def test_after_restart_the_disk_copy_is_served_at_once(self):
        Q = self.Q
        with mock.patch.object(Q, "_list_payload_build", lambda p: {"saved": p}):
            Q.list_payload("Elle")
        importlib.reload(Q)
        gate = threading.Event()
        def slow(p):
            gate.wait(2); return {"fresh": p}
        with mock.patch.object(Q, "_list_payload_build", slow):
            t0 = time.time()
            self.assertEqual(Q.list_payload("Elle"), {"saved": "Elle"})
            self.assertLess(time.time() - t0, 0.5)
            gate.set()

    def test_people_are_kept_apart(self):
        Q = self.Q
        with mock.patch.object(Q, "_list_payload_build", lambda p: {"who": p}):
            self.assertEqual(Q.list_payload("Vincent")["who"], "Vincent")
            self.assertEqual(Q.list_payload("Elle")["who"], "Elle")


if __name__ == "__main__":
    unittest.main()
