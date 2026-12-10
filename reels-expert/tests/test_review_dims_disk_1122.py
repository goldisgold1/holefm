"""Story image sizes survive a dashboard restart: _dims keeps them in a disk file (a cold start probed 152 files, ~20 s,
and HoleBot /review/ answered HTTP 502). Pure: temp file, _probe stubbed."""
import importlib, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]


class Dims(unittest.TestCase):
    def test_sizes_are_saved_and_reloaded(self):
        d = tempfile.mkdtemp(); cache = Path(d, "dims.json"); img = Path(d, "a.jpg"); img.write_bytes(b"x")
        os.environ["REVIEW_DIMS_CACHE"] = str(cache)
        import review_queue as Q; importlib.reload(Q)
        with mock.patch.object(Q, "_probe", lambda p, c: (1080, 1920)):
            self.assertEqual(Q._dims(img), (1080, 1920))
        Q._dims_save()
        self.assertTrue(cache.exists())
        importlib.reload(Q)
        with mock.patch.object(Q, "_probe", side_effect=AssertionError("probed again after restart")):
            self.assertEqual(Q._dims(img), (1080, 1920))


if __name__ == "__main__":
    unittest.main()
