"""ap1128 B1: POST /api/factory/attach asks core/video_link.problem() whether the output is a video file (one rule for every
attach path), instead of carrying its own inline copy of the same regexes. Proof: the route answers with whatever problem()
says, so a future change to the rule reaches this route too. Stubs only (reel_workspace calls are recorded, nothing written).
Builder O's behaviour test (tests.test_factory_attach_media_1128) must stay green with it.
Run: .venv/bin/python -m unittest tests.test_factory_attach_one_rule_1128"""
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
import video_link as VL  # noqa: E402


class AttachUsesVideoLink(unittest.TestCase):
    def setUp(self):
        self.calls = []
        card = {"id": "EC-DRAFT-AAAAAAAAAA", "workspace": {"revision": 3, "test_assignments": []}, "variants": []}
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
        body = {"ec_id": "EC-DRAFT-AAAAAAAAAA", "rv_id": "EC-DRAFT-AAAAAAAAAA-RV1", "output": output, "test_id": ""}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/factory/attach",
                                     data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def test_route_refuses_with_the_reason_video_link_gives(self):
        seen = []
        with mock.patch.object(VL, "problem", lambda out: seen.append(out) or "REASON FROM video_link"):
            code, d = self.post("/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4")
        self.assertEqual(code, 400, d)
        self.assertEqual(d["error"], "REASON FROM video_link")
        self.assertEqual(seen, ["/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4"])
        self.assertEqual(self.calls, [])

    def test_route_attaches_when_video_link_finds_no_problem(self):
        with mock.patch.object(VL, "problem", lambda out: None):
            code, d = self.post("https://example.com/some/file.mp4")
        self.assertEqual(code, 200, d)
        self.assertEqual([c[0] for c in self.calls], ["attach"])

    def test_no_inline_copy_of_the_rule_left_in_the_route(self):
        src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
        start = src.index('if u.path == "/api/factory/attach":')
        route = src[start:src.index('if u.path == "/api/reel-workspace":', start)]
        self.assertIn("problem(", route)
        self.assertNotIn("re.match(", route.replace("_re_o.", "re."))   # no regex of its own
        self.assertNotIn("mp4|mov", route)


if __name__ == "__main__":
    unittest.main()
