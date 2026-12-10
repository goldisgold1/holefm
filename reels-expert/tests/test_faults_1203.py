import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))


class TestFaults1203(unittest.TestCase):
    def test_pg_file_signs_local_workspace_media(self):
        import autopost
        import higgsfield_step as HF
        import review_queue as RQ

        with tempfile.TemporaryDirectory(prefix="f1203_pg_") as td:
            tdp = Path(td)
            ws_dir = tdp / "ws"
            ws_dir.mkdir()
            mp4 = ws_dir / "deadbeef1234.mp4"
            mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            media_dir = tdp / "media"
            media_dir.mkdir()

            fake_rw = mock.Mock()
            fake_rw.media_path.side_effect = lambda name: ws_dir / name

            with mock.patch.object(RQ, "MEDIA_DIR", media_dir), \
                 mock.patch.object(HF, "LINK_ROOTS", (str(media_dir),)), \
                 mock.patch("reel_post._rw", return_value=fake_rw):
                url = autopost._pg_file("/api/reel-workspace/media/deadbeef1234.mp4")
                self.assertIn("/media/h/", url, f"Expected signed /media/h/ URL, got {url}")
                self.assertNotIn("/api/reel-workspace/media/", url)
                tok = url.split("/media/h/", 1)[1]
                verified = HF.media_verify(tok)
                self.assertIsNotNone(verified, "Signed token must pass media_verify")
                self.assertTrue(verified.is_file())

                # Also works if output already has FILE_BASE prefix
                url2 = autopost._pg_file("https://ai.holeacquisition.com/api/reel-workspace/media/deadbeef1234.mp4")
                self.assertIn("/media/h/", url2)

    def test_doctor_bot_wake_includes_sample_and_refs(self):
        import doctor

        wakes = []
        now = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
        causes = [{
            "id": "parked:story_maker",
            "station": "plan",
            "owner": "story_maker",
            "recheck": None,
            "model": "M1",
            "n": 2,
            "oldest_h": 48,
            "label": "parked by the story_maker",
            "fix": "read its note and continue",
            "refs": ["story:2026-12-02:abc", "story:2026-12-02:def"],
            "sample": "needs fresh highlight source for @scarlett.rose.i",
            "holders": ["story_maker"],
        }]
        fns = {
            "wake": lambda key, bot, ref, note: wakes.append((key, bot, ref, note)) or True,
            "card": lambda *a, **kw: True,
            "now": now,
        }
        with tempfile.TemporaryDirectory(prefix="f1203_doc_") as td:
            st = Path(td) / "doctor_state.json"
            doctor.route(causes, {}, {}, fns)

        self.assertEqual(len(wakes), 1)
        _key, bot, ref, note = wakes[0]
        self.assertEqual(bot, "story_maker")
        self.assertEqual(ref, "story:2026-12-02:abc")
        self.assertIn("needs fresh highlight source", note)
        self.assertIn("story:2026-12-02:abc", note)


if __name__ == "__main__":
    unittest.main()
