"""lights3-1202 C-HB15 (decision A60): Elle's login loses money and positioning pages only; her work pages stay.
Against the real dashboard Handler on a local port (the route-test pattern of tests/test_account_status_route_1129.py): the person
comes from a stubbed sign-in (X-Test-Person), the routes' own answers are whatever they are; only the guard's 403 is judged.
  E1 signed in as Elle: every money and positioning route and page answers 403 with a plain reason (GET and POST)
  E2 signed in as Elle: her work pages are NOT refused (Board, Review, COO HUD, sourcing, profile setup, her day): the guard method
  E3 signed in as Vincent, or no HoleAI sign-in header at all: nothing is refused (the guard method; no live route is run)
  E4 the guard's lists are the dashboard's own routes (each listed prefix matches a route or page that exists)
Run as root (app.py reads the root-only .env, like the dashboard): .venv/bin/python -m unittest tests.test_l3_elleguard_1202"""
import json
import re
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
import elle_guard as EG  # noqa: E402
from dashboard import app  # noqa: E402

GUARD = "it is Vincent's view"
BLOCK = ["/api/money/v1/month", "/api/business-view", "/api/goals", "/api/goals-banner", "/api/autoloop/costs", "/api/settings/v1/caps",
         "/api/chatloop/v1", "/api/conquer/v1/ceo", "/api/dash/v1/overview", "/api/funnel", "/api/funnel-period", "/api/warmap/v2/bets",
         "/api/market/v1/cockpit", "/api/market/v1/poscards", "/api/desire-pos", "/api/model-after/v1", "/api/brand-cores",
         "/api/research/market", "/assets/hole/funnel-money.html", "/assets/hole/positioning.html", "/assets/hole/pmf.html",
         "/assets/hole/goals.html", "/assets/hole/chatloop.html"]
WORK = ["/api/today/v1", "/api/coo/v1", "/api/coo/v1/board", "/api/review/v1/list", "/api/sourcing/v1/list", "/api/story-inputs/v1",
        "/api/profile-setup/v1", "/api/account-setup", "/api/day/v1", "/api/conquer/v1/me", "/api/inbox", "/api/bank/v1",
        "/api/carousels/week", "/assets/hole/board.html", "/assets/hole/coo.html", "/assets/hole/coo-sourcing.html"]


class Guard(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None)]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def ask(self, path, person, method="GET", signed=True):
        h = {"Accept": "application/json", "X-Test-Person": person or ""}
        if signed:
            h["X-Holeai-Mkt-User"] = "main.test"
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}{path}", method=method, headers=h,
                                     data=b"{}" if method == "POST" else None)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read()[:400].decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:400].decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001  a route that breaks without data is not the guard
            return 0, f"{type(e).__name__}"

    def refused_by_guard(self, code, body):
        return code == 403 and GUARD in body

    def test_e1_elle_refused(self):
        for p in BLOCK:
            code, body = self.ask(p, "Elle")
            self.assertTrue(self.refused_by_guard(code, body), (p, code, body))
        code, body = self.ask("/api/goals-banner", "Elle", method="POST")
        self.assertTrue(self.refused_by_guard(code, body), (code, body))

    # E2 / E3 ask the guard method itself (an allowed request would go on into the real route and read live state)
    def guard(self, path, person, signed=True):
        import types
        fake = types.SimpleNamespace(headers={"X-Holeai-Mkt-User": "main.test"} if signed else {}, _ops_person=lambda: person)
        return app.Handler._elle_guard(fake, path)

    def test_e2_elle_work_pages_open(self):
        for p in WORK:
            self.assertIsNone(self.guard(p, "Elle"), p)

    def test_e3_vincent_and_unsigned_untouched(self):
        for p in BLOCK:
            self.assertIsNone(self.guard(p, "Vincent"), p)
            self.assertIsNone(self.guard(p, "Elle", signed=False), p)
            self.assertIsNone(self.guard(p, None), p)

    def test_e4_lists_are_real_routes(self):
        src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
        routes = set(re.findall(r'"(/api/[A-Za-z0-9_./-]*)', src))
        for pre in EG.MONEY + EG.POSITIONING:
            self.assertTrue(any(r.startswith(pre) or pre.startswith(r) for r in routes), pre)
        for page in EG.PAGES:
            self.assertTrue((ROOT / "dashboard" / page.lstrip("/").replace("assets/", "assets/", 1)).exists(), page)


if __name__ == "__main__":
    unittest.main()
