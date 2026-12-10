"""approve-pile-1201: a pile proposal ("format|desire") can be approved by Vincent into the closed vertical list; its Reels then sort
into it. Before: approve() only accepted the hard-coded C2 / C5. Pure: temp state dir."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import verticals as V  # noqa: E402


class ApprovePile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p = [mock.patch.object(V, "FILE", Path(self.dir) / "verticals.json"),
                  mock.patch.object(V, "LOCK", Path(self.dir) / ".verticals.lock"),
                  mock.patch.object(V, "STATE", Path(self.dir))]
        for p in self.p:
            p.start()
        d = V.load()
        d["proposals"]["talking|uninhibited_sexual_candour"] = {"at": "2026-12-01T10:27:00Z", "status": "for Vincent",
                                                               "volume": {"usable": 84, "creators": 25}}
        V._save(d)

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_vincent_approves_a_pile_and_it_joins_the_list(self):
        out = V.approve_pile("talking|uninhibited_sexual_candour", "Vincent", "yes add it")
        vid = out["id"]
        vl = V.verticals()
        self.assertIn(vid, vl)
        self.assertEqual((vl[vid]["format"], vl[vid]["desire"]), ("talking", "uninhibited_sexual_candour"))
        self.assertIn("C2", vl)
        self.assertIn("C5", vl)
        self.assertEqual(V.load()["proposals"]["talking|uninhibited_sexual_candour"]["status"], "approved")

    def test_a_reel_with_that_format_and_desire_now_sorts_into_it(self):
        vid = V.approve_pile("talking|uninhibited_sexual_candour", "Vincent", "yes add it")["id"]
        with mock.patch.object(V, "cell", lambda lab, code=None: "talking|uninhibited_sexual_candour"):
            self.assertEqual(V.assign({"format": "talking"}, "X", V.verticals()), vid)

    def test_only_vincent_and_only_a_real_proposal(self):
        with self.assertRaises(PermissionError):
            V.approve_pile("talking|uninhibited_sexual_candour", "Elle", "yes add it")
        with self.assertRaises(ValueError):
            V.approve_pile("skit|not_proposed", "Vincent", "yes add it")
        with self.assertRaises(ValueError):
            V.approve_pile("talking|uninhibited_sexual_candour", "Vincent", "")

    def test_approving_twice_keeps_one_vertical(self):
        a = V.approve_pile("talking|uninhibited_sexual_candour", "Vincent", "yes add it")["id"]
        b = V.approve_pile("talking|uninhibited_sexual_candour", "Vincent", "yes again")["id"]
        self.assertEqual(a, b)
        self.assertEqual(sum(1 for v in V.verticals().values() if v.get("desire") == "uninhibited_sexual_candour"), 1)


if __name__ == "__main__":
    unittest.main()
