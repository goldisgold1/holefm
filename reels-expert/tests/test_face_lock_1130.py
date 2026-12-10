"""face-lock-1130 (audit L4): a live model's face and body never change through POST /api/brand-cores.
  F1 a non-Vincent session (or none, or a bot) cannot change identity on a live model's core, even with the same
     identity_version and even with owner_approved: true in the body; answer 403 with a plain reason, record untouched
  F2 Vincent's own signed-in session still can (and is the approval for an identity_version change)
  F3 a draft model's core still saves as today; a non-identity field (wardrobe, behaviour) on a live core still saves
  F4 index_library + save on a live core is refused the same way; index_library without save still answers
  F5 a new core that claims a live model's character is refused for non-Vincent
Against the real Handler on a local port (pattern of tests/test_account_status_route_1129.py); the registry, models.json
and the business state are temp copies. Run as root (app.py reads the root-only .env, like the dashboard)."""
import json
import sys
import tempfile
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
import brand_assets as BA  # noqa: E402
import models as MD  # noqa: E402


def core(cid="BC-LIVE", char="ama", version="identity-v1", face="refs/face.png", dress="refs/dress.png"):
    return {"id": cid, "character_id": char, "identity_version": version, "status": "approved",
            "permanent_visual_traits": {"hair": "long honey-brown hair"},
            "never_change_without_instruction": ["long honey-brown hair with bangs"],
            "assets": [{"id": "face", "role": "identity", "path": face, "status": "approved"},
                       {"id": "body", "role": "body", "path": "refs/body.png", "status": "approved"},
                       {"id": "dress", "role": "wardrobe", "path": dress, "status": "approved"}],
            "defaults": {"identity": "face", "body": "body", "wardrobe": "dress"}}


class FaceLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.reg = t / "brand_cores.json"
        (t / "models.json").write_text(json.dumps({"v": 1, "default": "M1", "accounts": {}, "log": [], "models": {
            "M1": {"name": "Live", "status": "live", "character_id": "ama", "brand_core": "BC-LIVE", "offer_source": "business_state"},
            "M2": {"name": "Draft", "status": "draft", "character_id": "bea", "brand_core": "BC-DRAFT"}}}))
        self.reg.write_text(json.dumps({"schema_version": "brand-core-registry.v1",
                                        "cores": [core(), core("BC-DRAFT", "bea")]}))
        self.lib = t / "lib"
        (self.lib / "identity").mkdir(parents=True)
        (self.lib / "identity" / "other_face.jpg").write_bytes(b"x")
        self.p = [mock.patch.object(app, "_DASH_PASS", ""),
                  mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None),
                  mock.patch.object(BA, "REGISTRY_PATH", self.reg),
                  mock.patch.object(BA, "_configured_default", lambda: None),
                  mock.patch.object(BA.BS, "snapshot", lambda *a, **k: {}),
                  mock.patch.object(MD, "STATE", t)]
        for x in self.p:
            x.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for x in reversed(self.p):
            x.stop()
        self.tmp.cleanup()

    def post(self, body, person=None):
        url = f"http://127.0.0.1:{self.srv.server_address[1]}/api/brand-cores"
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if person:
            h["X-Test-Person"] = person
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def stored(self, cid):
        return next(c for c in json.loads(self.reg.read_text())["cores"] if c["id"] == cid)

    def face(self, cid):
        return next(a["path"] for a in self.stored(cid)["assets"] if a["id"] == "face")

    def test_f1_live_identity_refused_for_others(self):
        before = self.reg.read_bytes()
        cases = [("Elle", {}), (None, {}), ("Elle", {"owner_approved": True}), ("Dot", {"owner_approved": True})]
        for person, extra in cases:
            code, d = self.post({"action": "save", "core": core(face="refs/someone_else.png"), **extra}, person)
            self.assertEqual(403, code, (person, d))
            self.assertIn("never change", d["error"])
        for person in ("Elle", None):   # identity_version bump with the body flag
            code, d = self.post({"action": "save", "core": core(version="identity-v2"), "owner_approved": True}, person)
            self.assertEqual(403, code, d)
        for change in ({"permanent_visual_traits": {"hair": "black"}}, {"never_change_without_instruction": []},
                       {"assets": core()["assets"][1:], "defaults": {"body": "body", "wardrobe": "dress"}}):
            # traits, locked words, her face file removed
            code, d = self.post({"action": "save", "core": {**core(), **change}}, "Elle")
            self.assertEqual(403, code, (change, d))
        self.assertEqual(before, self.reg.read_bytes())

    def test_f2_vincent_can(self):
        code, d = self.post({"action": "save", "core": core(face="refs/new_face.png")}, "Vincent")
        self.assertEqual(200, code, d)
        self.assertEqual("refs/new_face.png", self.face("BC-LIVE"))
        code, d = self.post({"action": "save", "core": core(version="identity-v2")}, "Vincent")
        self.assertEqual(200, code, d)
        self.assertEqual("identity-v2", self.stored("BC-LIVE")["identity_version"])

    def test_f3_draft_and_non_identity_still_save(self):
        code, d = self.post({"action": "save", "core": core("BC-DRAFT", "bea", face="refs/draft2.png")}, "Elle")
        self.assertEqual(200, code, d)
        self.assertEqual("refs/draft2.png", self.face("BC-DRAFT"))
        code, d = self.post({"action": "save", "core": core("BC-DRAFT", "bea", version="v9"), "owner_approved": True}, "Elle")
        self.assertEqual(200, code, d)   # draft: today's flag behaviour kept
        code, d = self.post({"action": "save", "core": {**core(dress="refs/red.png"), "behavior": {"tone": "warm"}}}, "Elle")
        self.assertEqual(200, code, d)
        self.assertEqual("refs/face.png", self.face("BC-LIVE"))
        self.assertEqual({"tone": "warm"}, self.stored("BC-LIVE")["behavior"])

    def test_f4_index_library_save(self):
        before = self.reg.read_bytes()
        body = {"action": "index_library", "root": str(self.lib), "core_id": "BC-LIVE", "character_id": "ama",
                "identity_version": "identity-v1", "save": True, "owner_approved": True}
        code, d = self.post(body, "Elle")
        self.assertEqual(403, code, d)
        self.assertEqual(before, self.reg.read_bytes())
        code, d = self.post({**body, "save": False}, "Elle")
        self.assertEqual(200, code, d)
        self.assertFalse(d["saved"])
        self.assertEqual(before, self.reg.read_bytes())
        code, d = self.post(body, "Vincent")
        self.assertEqual(200, code, d)
        self.assertTrue(d["saved"])

    def test_f5_new_core_claiming_live_character(self):
        code, d = self.post({"action": "save", "core": core("BC-NEW", "ama")}, "Elle")
        self.assertEqual(403, code, d)
        code, d = self.post({"action": "save", "core": core("BC-NEW2", "zed")}, "Elle")
        self.assertEqual(200, code, d)   # a core for nobody live: as today


if __name__ == "__main__":
    unittest.main()
