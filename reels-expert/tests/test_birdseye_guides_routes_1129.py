"""ap1129BEL (Vincent approved mockup BE, Nov 29): the Bird's-eye guide routes in dashboard/app.py.

GET /api/reel-signals/v1 and GET /api/winner-milk/v1 (core/post_signals.py, core/winner_milk.py) and POST /api/winner-milk/v1 (the
"Trial Reel option shows" tick). Rules proven here, each against the real Handler on a local port with the person faked the way
test_decision_routes_who_1128 does it, and the REAL records read (state/ is only read; the tick goes to a temp file):
  R1 switch absent (or not {"on": true}) = all three answer 404 for anyone, and nothing is written;
  R2 switch on: Vincent gets 200 with profile visits / follows in each post's readings and guides (the healthy case);
  R3 Elle gets 200 with NO profile-visit or follow number anywhere (stripped server-side), and no visit-step value in milking;
  R4 nobody signed in, or someone else = 403;
  R5 a draft or unknown model = 404 (drafts stay hidden);
  R6 the tick: Vincent / Elle only, an Instagram account of a live model only; recorded by who; shows as ticked on the next read;
  R7 the GET routes write nothing (any write attempt during a GET fails the test).
Run as admin: .venv/bin/python tests/test_birdseye_guides_routes_1129.py
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent if not os.environ.get("BEL_ROOT") else Path(os.environ["BEL_ROOT"])
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from dashboard import app  # noqa: E402
import post_signals as PS  # noqa: E402
import winner_milk as WM  # noqa: E402
import models as MD  # noqa: E402

MD_DOC = MD.load()
LIVE = next(m for m, x in (MD_DOC.get("models") or {}).items() if x.get("status") == "live")
DRAFT = next((m for m, x in (MD_DOC.get("models") or {}).items() if x.get("status") == "draft"), None)
IG = next(a["profile_id"] for a in MD.accounts(MD_DOC) if a.get("model") == LIVE and a.get("platform") == "instagram")
FB = next((a["profile_id"] for a in MD.accounts(MD_DOC) if a.get("model") == LIVE and a.get("platform") != "instagram"), None)


def walk_keys(o, out=None):
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(k)
            walk_keys(v, out)
    elif isinstance(o, list):
        for v in o:
            walk_keys(v, out)
    return out


class Base(unittest.TestCase):
    switch = None   # None = no switch file

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bel_routes_")
        self.sw = Path(self.tmp) / "birdseye_signals.json"
        if self.switch is not None:
            self.sw.write_text(json.dumps(self.switch))
        self.ticks = Path(self.tmp) / "trial_reel_ticks.json"
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None),
                  mock.patch.object(PS, "SWITCH", self.sw), mock.patch.object(WM, "SWITCH", self.sw),
                  mock.patch.object(WM, "TICKS", self.ticks)]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()

    def call(self, path, person=None, body=None):
        url = f"http://127.0.0.1:{self.srv.server_address[1]}{path}"
        h = {"Accept": "application/json"}
        if person:
            h["X-Test-Person"] = person
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=h, method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")


class SwitchAbsent(Base):
    switch = None

    def test_r1_all_three_404_and_nothing_written(self):
        for who in ("Vincent", "Elle"):
            for path in ("/api/reel-signals/v1", "/api/winner-milk/v1"):
                code, d = self.call(f"{path}?model={LIVE}", who)
                self.assertEqual(code, 404, (path, who, d))
                self.assertTrue(d.get("off"), d)
        code, d = self.call("/api/winner-milk/v1", "Elle", {"account": IG, "on": True})
        self.assertEqual(code, 404, d)
        self.assertFalse(self.ticks.exists(), "a tick was written while the switch is off")


class SwitchNotOn(Base):
    switch = {"on": False}

    def test_r1_off_value_is_off(self):
        code, d = self.call(f"/api/reel-signals/v1?model={LIVE}", "Vincent")
        self.assertEqual(code, 404, d)


class SwitchOn(Base):
    switch = {"on": True}

    def test_r2_vincent_sees_visits_and_follows(self):
        code, d = self.call(f"/api/reel-signals/v1?model={LIVE}", "Vincent")
        self.assertEqual(code, 200, d)
        self.assertTrue(d.get("posts"), "no post read for the live model: the healthy case proves nothing")
        p = d["posts"][0]
        self.assertIn("visits", p["readings"])
        self.assertIn("follows", p["readings"])
        self.assertTrue({"visits", "follows"} <= {g["key"] for g in p["guides"]}, p["guides"])
        code, w = self.call(f"/api/winner-milk/v1?model={LIVE}", "Vincent")
        self.assertEqual(code, 200, w)
        self.assertIn("value", w.get("visits") or {}, w.get("visits"))
        self.assertTrue(all(len((a.get("unlock") or {}).get("chips") or []) == 3 for a in w["accounts"]), w["accounts"])

    def test_r3_elle_sees_no_positioning_numbers(self):
        code, d = self.call(f"/api/reel-signals/v1?model={LIVE}", "Elle")
        self.assertEqual(code, 200, d)
        self.assertTrue(d.get("posts"))
        for p in d["posts"]:
            self.assertFalse({"visits", "follows"} & set(p["readings"]), p["readings"])
            self.assertFalse({"visits", "follows"} & {g["key"] for g in p["guides"]}, p["guides"])
        code, w = self.call(f"/api/winner-milk/v1?model={LIVE}", "Elle")
        self.assertEqual(code, 200, w)
        self.assertNotIn("value", w.get("visits") or {}, w.get("visits"))
        self.assertTrue(all(len((a.get("unlock") or {}).get("chips") or []) == 3 for a in w["accounts"]), "Elle still sees the three chips")
        self.assertNotIn("net", walk_keys(d) | walk_keys(w))

    def test_r4_only_vincent_or_elle(self):
        for who in (None, "Rosie"):
            for path in ("/api/reel-signals/v1", "/api/winner-milk/v1"):
                code, d = self.call(f"{path}?model={LIVE}", who)
                self.assertIn(code, (401, 403), (path, who, code, d))

    def test_r5_drafts_and_unknown_stay_hidden(self):
        for mid in [m for m in (DRAFT, "M999", "") if m is not None]:
            for path in ("/api/reel-signals/v1", "/api/winner-milk/v1"):
                code, d = self.call(f"{path}?model={mid}", "Vincent")
                self.assertEqual(code, 404, (path, mid, d))

    def test_r6_tick(self):
        code, d = self.call("/api/winner-milk/v1", "Rosie", {"account": IG, "on": True})
        self.assertEqual(code, 403, d)
        self.assertFalse(self.ticks.exists())
        if FB:
            code, d = self.call("/api/winner-milk/v1", "Elle", {"account": FB, "on": True})
            self.assertEqual(code, 400, d)
        code, d = self.call("/api/winner-milk/v1", "Elle", {"account": "ig_not_ours", "on": True})
        self.assertEqual(code, 400, d)
        self.assertFalse(self.ticks.exists())
        code, d = self.call("/api/winner-milk/v1", "Elle", {"account": IG, "on": True})
        self.assertEqual(code, 200, d)
        rec = json.loads(self.ticks.read_text())["accounts"][IG]
        self.assertEqual((rec["on"], rec["by"]), (True, "Elle"))
        orig = WM.ticks
        with mock.patch.object(WM, "ticks", lambda path=None: orig(self.ticks)):   # the read side of the same (temp) tick file
            code, w = self.call(f"/api/winner-milk/v1?model={LIVE}", "Vincent")
        acc = next(a for a in w["accounts"] if a["profile_id"] == IG)
        chip = next(c for c in acc["unlock"]["chips"] if c["key"] == "tick")
        self.assertTrue(chip["ok"], acc["unlock"])
        code, d = self.call("/api/winner-milk/v1", "Elle", {"account": IG, "on": True})
        self.assertEqual(len(json.loads(self.ticks.read_text())["accounts"][IG]["history"]), 1, "a repeat tick is a no-op")

    def test_r7_get_writes_nothing(self):
        def no(*a, **k):
            raise AssertionError("a GET tried to write: %r" % (a[:1],))
        with mock.patch("os.replace", no), mock.patch("tempfile.mkstemp", no), mock.patch.object(Path, "write_text", no), \
                mock.patch.object(WM, "set_tick", no):
            for who in ("Vincent", "Elle"):
                for path in ("/api/reel-signals/v1", "/api/winner-milk/v1"):
                    code, d = self.call(f"{path}?model={LIVE}", who)
                    self.assertEqual(code, 200, (path, who, d))


if __name__ == "__main__":
    unittest.main(verbosity=1)
