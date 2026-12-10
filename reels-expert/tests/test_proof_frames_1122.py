"""poscards-1122 Task 3: proof frames that do not expire. A card cites a frame by id (reel:<code>#<n>, grid:<code>, pin:<code>, bio);
the frame must be a file on our server (competitors/<handle>/frames/<code>_<n>.jpg), kept at label time, never overwritten.
Run: sudo -u admin python3 tests/test_proof_frames_1122.py"""
import importlib, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import proof_frames as PF  # noqa: E402
import market_pack as MP  # noqa: E402


def shots(n): return [(float(i), b"\xff\xd8jpg%d" % i) for i in range(n)]


class Frames(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); os.environ["PROOF_FRAMES_ROOT"] = self.tmp; importlib.reload(PF)

    def test_store_keeps_six_spread_and_first(self):
        self.assertEqual(PF.store("amy", "Dabc12", shots(40)), [0, 1, 2, 3, 4, 5])
        self.assertEqual(open(os.path.join(self.tmp, "amy", "frames", "Dabc12_0.jpg"), "rb").read(), b"\xff\xd8jpg0")

    def test_store_fewer_shots_than_keep(self):
        self.assertEqual(PF.store("amy", "Dshort", shots(2)), [0, 1])

    def test_store_never_overwrites(self):
        PF.store("amy", "Dabc12", shots(6)); PF.store("amy", "Dabc12", [(0.0, b"other")] * 6)
        self.assertEqual(open(os.path.join(self.tmp, "amy", "frames", "Dabc12_0.jpg"), "rb").read(), b"\xff\xd8jpg0")

    def test_parse_and_resolve(self):
        PF.store("amy", "Dabc12", shots(6))
        self.assertEqual(PF.parse("reel:Dabc12#2"), {"surface": "reel", "code": "Dabc12", "n": 2})
        self.assertEqual(PF.parse("pin:Dabc12")["surface"], "pin")
        self.assertTrue(PF.resolves("amy", "reel:Dabc12#2")); self.assertFalse(PF.resolves("amy", "reel:Dabc12#9"))
        self.assertFalse(PF.resolves("amy", "reel:Dnone#0")); self.assertTrue(PF.resolves("amy", "bio"))
        for bad in ("reel:../etc#0", "http://x", "reel:Dabc12", ""):
            with self.assertRaises(ValueError): PF.parse(bad)

    def test_handle_cannot_escape_the_store(self):
        with self.assertRaises(ValueError): PF.store("../x", "Dabc12", shots(1))

    def test_missing_lists_pack_reels_without_frames(self):
        PF.store("amy", "A1aaaa", shots(1))
        packs = [{"handle": "@amy", "recent": [{"code": "A1aaaa"}, {"code": "B2bbbb"}], "outliers": []}]
        self.assertEqual(PF.missing(packs), [("amy", "B2bbbb")])

    def test_pack_carries_frames(self):
        src = {"handles": {"amy": {}}, "reels": {"1": {"code": "A1aaaa", "creator": "amy", "posted_at": "2026-11-01"}}}
        p = MP.pack_pure("amy", src, {}, 0.0, frames_of=lambda h, c: [0, 3])
        self.assertEqual(p["recent"][0]["frames"], [0, 3]); self.assertEqual(p["proof"], {"reels_with_frames": 1, "of": 1})


if __name__ == "__main__":
    unittest.main(verbosity=1)
