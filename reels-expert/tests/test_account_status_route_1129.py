"""ap1129 L1 item 4: POST /api/accounts {action: account_status} passes Instagram's "can be recommended to non-followers" answer
through to core/tracking_check.record_account_status (the field the posting status guard, core/post_switch, acts on).
  A1 sent true or false (top level, or inside "check") = passed as check={"recommended_to_non_followers": <bool>}; false is kept
  A2 not sent (or null) = absent: no check field at all, exactly as before
  A3 a value that is not true/false is refused (400) by tracking_check's own check, nothing written
  A4 the other account actions and the route's answer shape are unchanged
Against the real Handler on a local port (the route-test pattern of tests/test_birdseye_guides_routes_1129.py); the record writer
and the accounts view are replaced by spies, so no account is written. Run as root (app.py reads the root-only .env, like the
dashboard): PYTHONPATH=. .venv/bin/python tests/test_account_status_route_1129.py"""
import json
import os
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
import funnels as F  # noqa: E402
import tracking_check as TCK  # noqa: E402


class Route(unittest.TestCase):
    def setUp(self):
        self.calls = []
        real_clean = TCK._clean_check

        def spy(profile_id, value, note="", check=None):
            real_clean(check)   # tracking_check's own field check (A3), then nothing is written
            self.calls.append({"profile_id": profile_id, "value": value, "note": note, "check": check})
            return {"id": profile_id}

        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None),
                  mock.patch.object(TCK, "record_account_status", spy),
                  mock.patch.object(F, "accounts_view", lambda *a, **k: {"spy": True})]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def post(self, body, person="Vincent"):
        url = f"http://127.0.0.1:{self.srv.server_address[1]}/api/accounts"
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json", "X-Test-Person": person})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def test_a1_true_and_false_pass_through(self):
        for v in (False, True):
            code, d = self.post({"action": "account_status", "profile_id": "ig_x", "value": "ok", "note": "n",
                                 "recommended_to_non_followers": v})
            self.assertEqual(200, code, d)
            self.assertEqual({"recommended_to_non_followers": v}, self.calls[-1]["check"])
        code, d = self.post({"action": "account_status", "profile_id": "ig_x", "value": "ok",
                             "check": {"recommended_to_non_followers": False}})
        self.assertEqual(200, code, d)
        self.assertEqual({"recommended_to_non_followers": False}, self.calls[-1]["check"])
        self.assertEqual(("ig_x", "ok"), (self.calls[-1]["profile_id"], self.calls[-1]["value"]))

    def test_a2_absent_stays_absent(self):
        for body in ({}, {"recommended_to_non_followers": None}, {"check": {}}):
            code, d = self.post({"action": "account_status", "profile_id": "ig_x", "value": "ok", "note": "n", **body})
            self.assertEqual(200, code, d)
            self.assertFalse(self.calls[-1]["check"], self.calls[-1])
            self.assertEqual("n", self.calls[-1]["note"])

    def test_a3_not_a_bool_refused(self):
        code, d = self.post({"action": "account_status", "profile_id": "ig_x", "value": "ok", "recommended_to_non_followers": "no"})
        self.assertEqual(400, code, d)
        self.assertIn("true or false", d.get("error", ""))
        self.assertEqual([], self.calls)

    def test_a4_shape_and_other_actions(self):
        code, d = self.post({"action": "account_status", "profile_id": "ig_x", "value": "ok"})
        self.assertEqual((200, True, {"id": "ig_x"}, {"spy": True}), (code, d.get("ok"), d.get("account"), d.get("view")))
        code, d = self.post({"action": "no such action"})
        self.assertEqual(400, code, d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
