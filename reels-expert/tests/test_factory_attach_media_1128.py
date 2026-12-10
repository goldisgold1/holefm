"""ap1128 builder O: POST /api/factory/attach (the bridge's auto-attach of a finished Reel) refuses a bridge job PAGE link
(https://.../bridge/jobs/<job_id>) or any link that is not a video file, with a plain message saying to attach the video file.
Measured Nov 28: 5 Reels carried a /bridge/jobs/<id> page as their output and waited for ever ("no server job made this file").
Every output on record ends in .mp4 (workspace media, bridge files, hosted links), so those still attach.
Stubs only (reel_workspace calls are recorded, nothing is written).
Run: .venv/bin/python -m unittest tests.test_factory_attach_media_1128"""
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from dashboard import app  # noqa: E402
import reel_workspace as RW  # noqa: E402


class FactoryAttach(unittest.TestCase):
    def setUp(self):
        self.calls = []
        card = {"id": "EC-DRAFT-AAAAAAAAAA", "workspace": {"revision": 3, "test_assignments": [{"test_id": "camp_0016"}]}, "variants": []}
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(RW, "_read", lambda: {"cards": [card]}),
                  mock.patch.object(RW, "assign_test", lambda *a, **k: self.calls.append(("assign", a, k)) or card),
                  mock.patch.object(RW, "attach_output", lambda *a, **k: self.calls.append(("attach", a, k)) or card)]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def post(self, output):
        body = {"ec_id": "EC-DRAFT-AAAAAAAAAA", "rv_id": "NEW-RV1", "output": output, "test_id": "camp_0016"}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/factory/attach", data=json.dumps(body).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def test_bridge_job_page_is_refused_with_a_plain_message(self):
        code, d = self.post("https://ai.holeacquisition.com/bridge/jobs/job-20261128-camp0016-c5-4f7b2c38f4-rv1")
        self.assertEqual(code, 400, d)
        self.assertIn("job page", d["error"])
        self.assertIn("attach the video file", d["error"])
        self.assertEqual(self.calls, [])                          # nothing attached, no Test assigned

    def test_other_non_media_links_are_refused(self):
        for out in ("https://ai.holeacquisition.com/bridge/jobs/live", "https://example.com/watch?v=1", "/api/reel-workspace/media/",
                    "https://bot.holeacquisition.com/report.html", "not a link", ""):
            self.calls.clear()
            code, d = self.post(out)
            self.assertEqual(code, 400, (out, d))
            self.assertIn("attach the video file", d["error"], out)
            self.assertEqual(self.calls, [], out)

    def test_video_files_still_attach(self):
        for out in ("/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4",
                    "https://ai.holeacquisition.com/bridge/files/AbCdEfGh12345678/C1-REPAIR-20261108-EC01-higgsfield-wan3_0-66c3dca335.mp4",
                    "https://bot.holeacquisition.com/hosted/x/clip.MP4?dl=1",
                    "https://ai.holeacquisition.com/bridge/jobs/job-20261128-x/files/out.mp4"):
            self.calls.clear()
            code, d = self.post(out)
            self.assertEqual(code, 200, (out, d))
            self.assertEqual([c[0] for c in self.calls], ["attach"], out)
            self.assertEqual(self.calls[-1][2]["output"], out)


if __name__ == "__main__":
    unittest.main()
