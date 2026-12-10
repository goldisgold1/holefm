import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import post_switch as PS  # noqa: E402
import reel_post as RP  # noqa: E402


class HeldVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = Path(self.td.name)
        self.state = self.tmp / "reel_posts.json"
        self.pw = self.tmp / "phone_watch.json"
        self.ps_file = self.tmp / "post_switch.json"
        self.zrun = self.tmp / "zernio_reads_run.json"
        self.pw.write_text(json.dumps({"offline": False, "away_min": 0}), encoding="utf-8")
        self.ps_file.write_text(json.dumps({"stopped": None, "paused": {}, "checkpoints": [], "log": []}), encoding="utf-8")
        self.zrun.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "payment": False, "ok": True}), encoding="utf-8")
        self.vid = self.tmp / "v.mp4"
        self.vid.write_bytes(b"fake-video-bytes")
        self.patches = [
            mock.patch.object(RP, "STATE", self.state),
            mock.patch.object(RP, "ZERNIO_RUN", self.zrun),
            mock.patch.object(PS, "PHONE_WATCH", self.pw),
            mock.patch.object(PS, "FILE", self.ps_file),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def _seed(self, **kw):
        row = {
            "request_id": "r1",
            "ec_id": "EC26",
            "rv_id": "EC26-RV1",
            "profile_id": "ig1",
            "caption": "hello",
            "status": "queued",
            "scheduled_for": "2026-12-08T02:15:00Z",
            "at": "2026-12-07T19:12:04Z",
        }
        row.update(kw)
        self.state.write_text(json.dumps({"posts": [row]}), encoding="utf-8")

    def _row(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["posts"][0]

    def test_pixel_offline_hold_persists_held_on_queued_row(self):
        self._seed()
        self.pw.write_text(json.dumps({"offline": True, "away_min": 306}), encoding="utf-8")
        with mock.patch.object(RP, "_upload", side_effect=AssertionError("must not upload")), \
             mock.patch.object(RP, "_call", side_effect=AssertionError("must not call Zernio")):
            out = RP._send("r1")
            out2 = RP._send("r1")
        self.assertEqual(out["status"], "queued")
        self.assertIn("Pixel phone offline", out.get("held") or "")
        self.assertEqual(out2["status"], "queued")
        saved = self._row()
        self.assertEqual(saved["status"], "queued")
        self.assertIn("Pixel phone offline", saved.get("held") or "")
        self.assertTrue(saved.get("held_at"))

    def test_hold_cleared_when_pixel_returns_and_send_proceeds(self):
        self._seed(held="Pixel phone offline (5.1h)", held_at="2026-12-08T04:00:00Z")
        with mock.patch.object(RP, "cap_wait", return_value=None), \
             mock.patch.object(RP, "check", return_value={"ok": True, "blockers": [], "output": str(self.vid), "zernio_account_id": "a" * 24, "test_id": None, "workspace_revision": 1}), \
             mock.patch.object(RP, "_local_file", return_value=(self.vid, False)), \
             mock.patch.object(RP, "same_file_post", return_value=None), \
             mock.patch.object(RP, "_upload", return_value="https://cdn.example/v.mp4"), \
             mock.patch.object(RP, "_call", return_value=(200, {"post": {"_id": "z" * 24, "platforms": [{"platform": "instagram", "platformPostUrl": ""}]}})):
            out = RP._send("r1")
        self.assertEqual(out["status"], "sent")
        saved = self._row()
        self.assertNotIn("held", saved)
        self.assertNotIn("held_at", saved)

    def test_zernio_payment_and_402_and_cap_wait_persist_held(self):
        self._seed()
        self.zrun.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "payment": True, "ok": False, "why": "payment required (402)"}), encoding="utf-8")
        out = RP._send("r1")
        self.assertIn("Zernio refuses", self._row().get("held") or "")
        self.assertTrue(self._row().get("held_at"))
        self.assertIn("Zernio refuses", out.get("held") or "")

        self._seed(kind="bonus", content_type="story", platform="instagram")
        out_b = RP._send_bonus("r1")
        self.assertIn("Zernio refuses", self._row().get("held") or "")
        self.assertIn("Zernio refuses", out_b.get("held") or "")

        self.zrun.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "payment": False, "ok": True}), encoding="utf-8")
        self._seed()
        with mock.patch.object(RP, "cap_wait", return_value={**self._row(), "held": "4 Reels already went: it waits for 2026-12-09T17:15:00-05:00", "replayed": False}):
            RP._send("r1")
        self.assertIn("4 Reels already went", self._row().get("held") or "")

        self._seed()
        with mock.patch.object(RP, "cap_wait", return_value=None), \
             mock.patch.object(RP, "check", return_value={"ok": True, "blockers": [], "output": str(self.vid), "zernio_account_id": "a" * 24, "test_id": None, "workspace_revision": 1}), \
             mock.patch.object(RP, "_local_file", return_value=(self.vid, False)), \
             mock.patch.object(RP, "same_file_post", return_value=None), \
             mock.patch.object(RP, "_upload", side_effect=ValueError("HTTP 402: payment required")):
            out_402 = RP._send("r1")
        self.assertEqual(self._row()["status"], "queued")
        self.assertIn("Zernio refused for payment", self._row().get("held") or "")
        self.assertIn("Zernio refused for payment", out_402.get("held") or "")

    def test_systemd_service_logs_held_field(self):
        unit = Path("/etc/systemd/system/reels-reel-post.service").read_text(encoding="utf-8")
        self.assertIn(r'\"held\"', unit)


if __name__ == "__main__":
    unittest.main()
