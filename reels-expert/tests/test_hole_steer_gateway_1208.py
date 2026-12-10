"""Unit tests for hole-steer-1208 VPS CEO-only Steering Gateway + Bird's-Eye aggregators."""
from __future__ import annotations

import hashlib
import http.client
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
for _p in (str(ROOT / "core"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import birdseye_cockpit as BEC2  # noqa: E402


def _load_assistant_mcp():
    spec = importlib.util.spec_from_file_location("assistant_mcp_mod", "/opt/hole-assistant-mcp/assistant_mcp.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _make_png_bytes(w: int = 1200, h: int = 800, color=(200, 80, 120)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


class TestBirdseyeAggregators(unittest.TestCase):
    def test_profile_grid_auth_wall(self):
        for bad_person in ("Elle", None, "", "anon"):
            data, code = BEC2.api_get("/api/birdseye/v2/profile-grid", {"model": ["M1"]}, bad_person)
            self.assertEqual(code, 403, f"expected 403 for {bad_person!r}")
            self.assertFalse(data.get("ok"))

    def test_profile_grid_ceo_contract(self):
        data, code = BEC2.api_get("/api/birdseye/v2/profile-grid", {"model": ["M1"]}, "Vincent")
        self.assertEqual(code, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["model_id"], "M1")
        self.assertIsInstance(data["accounts"], list)
        self.assertGreaterEqual(len(data["accounts"]), 1)
        for acc in data["accounts"]:
            for k in ("id", "handle", "followers", "posts_count"):
                self.assertIn(k, acc)
        self.assertTrue(data["active_account"])
        prof = data["profile"]
        for k in ("handle", "name", "avatar_url", "bio", "link_cta", "highlights"):
            self.assertIn(k, prof)
        self.assertIsInstance(data["grid_items"], list)
        if data["grid_items"]:
            item = data["grid_items"][0]
            for k in ("id", "kind", "shortcode", "thumb_url", "caption", "posted_at", "views", "us_pct", "pvr_pct", "url"):
                self.assertIn(k, item)
            self.assertIn(item["kind"], ("reel", "carousel"))
        self.assertIsInstance(data["draft_carousels"], list)
        if data["draft_carousels"]:
            dc = data["draft_carousels"][0]
            for k in ("job_id", "title", "slide_count", "cover_url", "state", "caption"):
                self.assertIn(k, dc)

    def test_profile_grid_account_selector(self):
        data, code = BEC2.api_get(
            "/api/birdseye/v2/profile-grid",
            {"model": ["M1"], "account": ["scarlett.isz.rose"]},
            "Vincent",
        )
        self.assertEqual(code, 200)
        self.assertEqual(data["profile"]["handle"].lower(), "@scarlett.isz.rose")

    def test_usr_cues_auth_wall(self):
        for bad_person in ("Elle", None, ""):
            data, code = BEC2.api_get("/api/birdseye/v2/usr-cues", {"model": ["M1"]}, bad_person)
            self.assertEqual(code, 403, f"expected 403 for {bad_person!r}")
            self.assertFalse(data.get("ok"))

    def test_usr_cues_ceo_contract(self):
        data, code = BEC2.api_get("/api/birdseye/v2/usr-cues", {"model": ["M1"]}, "Vincent")
        self.assertEqual(code, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["model_id"], "M1")
        self.assertIsInstance(data["cues"], list)
        self.assertGreaterEqual(len(data["cues"]), 1)
        for c in data["cues"]:
            for k in ("key", "label", "category", "us_lift", "sample_n", "verdict", "notes"):
                self.assertIn(k, c)
        self.assertIn("persona_notes", data)
        self.assertTrue(data.get("updated_at"))


class TestSteerGateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amcp = _load_assistant_mcp()
        cls.tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmpdir.name)
        cls.ceo_tok = "test-ceo-token-1208"
        cls.coo_tok = "test-coo-token-1208"
        (tmp / "cos.sha256").write_text(hashlib.sha256(cls.ceo_tok.encode()).hexdigest(), encoding="utf-8")
        (tmp / "rosie.sha256").write_text(hashlib.sha256(cls.coo_tok.encode()).hexdigest(), encoding="utf-8")
        cls.backup_dir = tmp / "backups"
        cls.backup_dir.mkdir()

        cls.orig_key_dir = cls.amcp.KEY_DIR
        cls.orig_backup_dir = cls.amcp.STEER_BACKUP_DIR
        cls.amcp.KEY_DIR = tmp
        cls.amcp.STEER_BACKUP_DIR = cls.backup_dir

        # Mock loopback dashboard server
        cls.dash_hits = []
        png_bytes = _make_png_bytes(1200, 800)

        class MockDash(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                cls.dash_hits.append(("GET", self.path, self.headers.get("X-Holeai-Mkt-User")))
                if self.path.startswith("/api/birdseye/v2/media"):
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png_bytes)))
                    self.end_headers()
                    self.wfile.write(png_bytes)
                    return
                body = json.dumps({"ok": True, "echo_path": self.path, "method": "GET"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b"{}"
                cls.dash_hits.append(("POST", self.path, self.headers.get("X-Holeai-Mkt-User")))
                body = json.dumps({"ok": True, "echo_path": self.path, "method": "POST", "body": json.loads(raw)}).encode()
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        cls.dash_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockDash)
        cls.dash_port = cls.dash_srv.server_address[1]
        threading.Thread(target=cls.dash_srv.serve_forever, daemon=True).start()

        cls.orig_dash_base = cls.amcp.STEER_DASH_BASE
        cls.amcp.STEER_DASH_BASE = f"http://127.0.0.1:{cls.dash_port}"

        cls.gw_srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.amcp.Handler)
        cls.gw_port = cls.gw_srv.server_address[1]
        threading.Thread(target=cls.gw_srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.gw_srv.shutdown()
        cls.gw_srv.server_close()
        cls.dash_srv.shutdown()
        cls.dash_srv.server_close()
        cls.amcp.KEY_DIR = cls.orig_key_dir
        cls.amcp.STEER_BACKUP_DIR = cls.orig_backup_dir
        cls.amcp.STEER_DASH_BASE = cls.orig_dash_base
        cls.tmpdir.cleanup()

    def _req(self, method: str, path: str, token: str | None = None, body: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.gw_port, timeout=10)
        hdrs = {}
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        res_hdrs = dict(resp.getheaders())
        conn.close()
        return resp.status, res_hdrs, data

    def test_auth_401_and_coo_403_all_routes(self):
        routes = [
            ("GET", "/assistant-mcp/steer/v1/proxy?path=/api/birdseye/v2/usr-cues"),
            ("POST", "/assistant-mcp/steer/v1/proxy?path=/api/birdseye/v2/profile-bio/save"),
            ("GET", "/assistant-mcp/steer/v1/media?url=/api/birdseye/v2/media?kind=own_profile&path=a.png"),
            ("GET", "/assistant-mcp/steer/v1/bridge/config"),
            ("GET", "/assistant-mcp/steer/v1/bridge/stats"),
            ("POST", "/assistant-mcp/steer/v1/bridge/save"),
        ]
        for method, path in routes:
            st, _, _ = self._req(method, path, token=None, body={} if method == "POST" else None)
            self.assertEqual(st, 401, f"expected 401 anon on {method} {path}")
            st, _, _ = self._req(method, path, token="wrong-token", body={} if method == "POST" else None)
            self.assertEqual(st, 401, f"expected 401 bad token on {method} {path}")
            st, _, _ = self._req(method, path, token=self.coo_tok, body={} if method == "POST" else None)
            self.assertEqual(st, 403, f"expected 403 COO on {method} {path}")

    def test_proxy_allowlist_and_forwarding(self):
        for allowed in ("/api/birdseye/v2/usr-cues?model=M1", "/api/stagea/v1?model=M1", "/api/models/v1/list"):
            st, _, raw = self._req("GET", f"/assistant-mcp/steer/v1/proxy?path={allowed}", token=self.ceo_tok)
            self.assertEqual(st, 200)
            obj = json.loads(raw)
            self.assertTrue(obj["ok"])
            self.assertEqual(obj["echo_path"], allowed)

        st, _, raw = self._req(
            "POST",
            "/assistant-mcp/steer/v1/proxy?path=/api/birdseye/v2/profile-bio/save",
            token=self.ceo_tok,
            body={"model": "M1", "bio": "hi"},
        )
        self.assertEqual(st, 201)
        obj = json.loads(raw)
        self.assertEqual(obj["body"]["bio"], "hi")

        for bad in (
            "/api/admin/secret",
            "/api/birdseye/v2/../secret",
            "/api/birdseye/v2/%2e%2e/secret",
            "//evil.com/api/birdseye/v2/x",
            "http://evil.com/api/birdseye/v2/x",
            "/etc/passwd",
        ):
            st, _, _ = self._req("GET", f"/assistant-mcp/steer/v1/proxy?path={bad}", token=self.ceo_tok)
            self.assertEqual(st, 400, f"expected 400 for disallowed path {bad!r}")

    def test_media_resize_dash_and_bridge(self):
        from PIL import Image
        st, hdrs, raw = self._req(
            "GET",
            "/assistant-mcp/steer/v1/media?url=/api/birdseye/v2/media%3Fkind%3Down_profile%26path%3Da.png&kind=dash&w=360",
            token=self.ceo_tok,
        )
        self.assertEqual(st, 200)
        self.assertIn(hdrs.get("Content-Type"), ("image/webp", "image/jpeg"))
        self.assertEqual(hdrs.get("Cache-Control"), "private, max-age=3600")
        im = Image.open(io.BytesIO(raw))
        self.assertEqual(im.width, 360)
        self.assertEqual(im.height, 240)

        # Bridge media via bridge_admin.file()
        bridge_png = _make_png_bytes(800, 800, (10, 120, 200))
        with mock.patch("bridge_admin.file", return_value=(200, "image/png", bridge_png)) as mf:
            st, hdrs, raw = self._req(
                "GET",
                "/assistant-mcp/steer/v1/media?url=/media/0123456789abcdef0123456789abcdef.png&kind=bridge&w=120",
                token=self.ceo_tok,
            )
            self.assertEqual(st, 200)
            mf.assert_called_once_with("/media/0123456789abcdef0123456789abcdef.png")
            im2 = Image.open(io.BytesIO(raw))
            self.assertEqual(im2.width, 120)
            self.assertEqual(im2.height, 120)

        # Disallowed dash media path
        st, _, _ = self._req(
            "GET",
            "/assistant-mcp/steer/v1/media?url=/api/secret/x.png&kind=dash&w=360",
            token=self.ceo_tok,
        )
        self.assertEqual(st, 400)

    def test_bridge_config_stats_and_safe_patch_save(self):
        sample_cfg = {
            "schema_version": 2,
            "revision": 41,
            "shared_domain": "scarlettroses.com",
            "folders": [{"id": "f1", "name": "M1"}],
            "routes": [{"host": "scarlettroses.com", "path": "/scarlett1", "page_id": "p1"}],
            "pages": [
                {
                    "id": "p1",
                    "name": "Scarlett 1",
                    "bio": "old bio",
                    "protection": {"cloak": True, "geo_us_only": False, "keep_me": "untouched"},
                    "style": {"theme": "dark", "accent": "#ff0055"},
                    "links": [{"id": "l1", "label": "VIP", "url": "https://example.com"}],
                },
                {
                    "id": "p2",
                    "name": "Sibling Page",
                    "bio": "sibling untouched",
                },
            ],
        }
        saved_holder = {}

        def fake_save(cfg):
            saved_holder["cfg"] = cfg
            return 200, {**cfg, "revision": cfg["revision"] + 1}

        with mock.patch("bridge_admin.get_config", return_value=(200, sample_cfg)), \
             mock.patch("bridge_admin.stats", return_value=(200, {"ok": True, "accounts": []})), \
             mock.patch("bridge_admin.save_config", side_effect=fake_save):
            st, _, raw = self._req("GET", "/assistant-mcp/steer/v1/bridge/config", token=self.ceo_tok)
            self.assertEqual(st, 200)
            self.assertEqual(len(json.loads(raw)["pages"]), 2)

            st, _, raw = self._req("GET", "/assistant-mcp/steer/v1/bridge/stats?from=2026-12-01&to=2026-12-07", token=self.ceo_tok)
            self.assertEqual(st, 200)

            st, _, raw = self._req(
                "POST",
                "/assistant-mcp/steer/v1/bridge/save",
                token=self.ceo_tok,
                body={
                    "page_id": "p1",
                    "patch": {
                        "bio": "new bio",
                        "protection": {"geo_us_only": True},
                        "style": {"accent": "#00ffaa"},
                    },
                },
            )
            self.assertEqual(st, 200)
            res = json.loads(raw)
            self.assertTrue(res["ok"])
            self.assertEqual(res["revision"], 42)
            self.assertTrue(Path(res["backup_path"]).is_file())

            # Verify sibling pages, routes, folders, shared_domain, links, and untouched nested keys preserved!
            scfg = saved_holder["cfg"]
            self.assertEqual(scfg["shared_domain"], "scarlettroses.com")
            self.assertEqual(scfg["routes"], sample_cfg["routes"])
            self.assertEqual(scfg["folders"], sample_cfg["folders"])
            self.assertEqual(scfg["pages"][1], sample_cfg["pages"][1])
            p1 = scfg["pages"][0]
            self.assertEqual(p1["bio"], "new bio")
            self.assertEqual(p1["protection"]["cloak"], True)
            self.assertEqual(p1["protection"]["geo_us_only"], True)
            self.assertEqual(p1["protection"]["keep_me"], "untouched")
            self.assertEqual(p1["style"]["theme"], "dark")
            self.assertEqual(p1["style"]["accent"], "#00ffaa")
            self.assertEqual(p1["links"], sample_cfg["pages"][0]["links"])

    def test_existing_mcp_jsonrpc_untouched(self):
        st, _, raw = self._req(
            "POST",
            "/assistant-mcp",
            token=self.coo_tok,
            body={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        self.assertEqual(st, 200)
        obj = json.loads(raw)
        self.assertEqual(obj["result"]["serverInfo"]["name"], "hole-rosie-mcp")



class TestBirdseyeFullAndDecisionV2(unittest.TestCase):
    EXPECTED_STATION_IDS = {
        "creators", "scoring", "clusters", "sources", "accounts",
        "stage_a", "production", "making", "review", "posting",
        "stories", "carousels", "reads", "decisions", "chat",
    }

    def test_birdseye_full_auth_wall(self):
        for bad_person in ("Elle", None, "", "anon"):
            data, code = BEC2.api_get("/api/birdseye/v2/birdseye-full", {"model": ["M1"]}, bad_person)
            self.assertEqual(code, 403, f"expected 403 for {bad_person!r}")
            self.assertFalse(data.get("ok"))

            data2, code2 = BEC2.api_post(
                "/api/birdseye/v2/stagea-override",
                {"action": "birdseye_full", "model": "M1"},
                bad_person,
            )
            self.assertEqual(code2, 403, f"expected 403 on stagea-override birdseye_full for {bad_person!r}")
            self.assertFalse(data2.get("ok"))

    def test_birdseye_full_ceo_contract(self):
        data, code = BEC2.api_get("/api/birdseye/v2/birdseye-full", {"model": ["M1"]}, "Vincent")
        self.assertEqual(code, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["role"], "ceo")
        self.assertEqual(data["person"], "Vincent")
        self.assertEqual(data["model_id"], "M1")

        # 15 stations with required schema
        stations = data["stations"]
        self.assertEqual(len(stations), 15)
        got_ids = {s["id"] for s in stations}
        self.assertEqual(got_ids, self.EXPECTED_STATION_IDS)
        for s in stations:
            for k in ("id", "name", "state", "summary", "now", "bar"):
                self.assertIn(k, s)
            self.assertIn(s["state"], ("ok", "warn", "red", "na"))
        for k in ("tightest_station", "recommended_move", "down_alerts", "blockers"):
            self.assertIn(k, data)

        # Tests block
        tests = data["tests"]
        for k in ("reel_tests", "carousel_tests", "carousel_flow", "ab_campaigns"):
            self.assertIn(k, tests)
        self.assertIsInstance(tests["reel_tests"], list)
        self.assertIsInstance(tests["carousel_tests"], list)
        self.assertIsInstance(tests["ab_campaigns"], list)
        self.assertGreaterEqual(len(tests["reel_tests"]), 1)
        self.assertGreaterEqual(len(tests["carousel_tests"]), 1)

        req_test_keys = (
            "id", "title", "domain", "stage", "status", "account", "handle",
            "posted_n", "target_n", "us_pct", "pvr_pct", "views", "verdict", "created_at",
        )
        for rt in tests["reel_tests"][:5]:
            for k in req_test_keys:
                self.assertIn(k, rt)
            self.assertEqual(rt["domain"], "reel")
            self.assertIn(rt["status"], ("running", "planned", "passed", "failed", "archived"))
        for ct in tests["carousel_tests"][:5]:
            for k in req_test_keys:
                self.assertIn(k, ct)
            self.assertEqual(ct["domain"], "carousel")
            self.assertIn(ct["status"], ("running", "planned", "passed", "failed", "archived"))

        # Stories block
        stories = data["stories"]
        for k in ("queue_counts", "rotation_14d", "highlight_cta_cadence", "feed_status", "ready_previews"):
            self.assertIn(k, stories)

        # Decisions block
        self.assertIsInstance(data["decisions"], list)
        if data["decisions"]:
            d0 = data["decisions"][0]
            for k in ("key", "title", "question", "options", "why", "owner", "age_h"):
                self.assertIn(k, d0)

        # Archive queue block
        aq = data["archive_queue"]
        for k in ("on", "cap", "manual_flags", "accounts"):
            self.assertIn(k, aq)

        # Also reachable via stagea-override action=birdseye_full (zero MCP restart)
        via_ov, ov_code = BEC2.api_post(
            "/api/birdseye/v2/stagea-override",
            {"action": "birdseye_full", "model": "M1"},
            "Vincent",
        )
        self.assertEqual(ov_code, 200)
        self.assertTrue(via_ov["ok"])
        self.assertEqual(len(via_ov["stations"]), 15)

    def test_decision_answer_v2_auth_and_safety(self):
        for bad_person in ("Elle", None, "", "anon"):
            data, code = BEC2.api_post(
                "/api/birdseye/v2/decision/answer",
                {"key": "PB-TEST", "owner_words": "Vincent approves option 0", "option": 0},
                bad_person,
            )
            self.assertEqual(code, 403, f"expected 403 for {bad_person!r}")
            self.assertFalse(data.get("ok"))

        # Missing owner_words -> 400
        d1, c1 = BEC2.api_post(
            "/api/birdseye/v2/decision/answer",
            {"key": "PB-TEST", "owner_words": "", "option": 0},
            "Vincent",
        )
        self.assertEqual(c1, 400)
        self.assertFalse(d1["ok"])

        # Blocked posting/money switch token -> 403
        d2, c2 = BEC2.api_post(
            "/api/birdseye/v2/decision/answer",
            {"key": "story_poster.json", "owner_words": "flip story_poster on", "option": 0},
            "Vincent",
        )
        self.assertEqual(c2, 403)
        self.assertFalse(d2["ok"])

        # Valid Vincent call (mocked loopback /api/inbox/answer so live inbox is untouched)
        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                return json.dumps({"ok": True, "key": "PB-MOCK", "author": "Vincent"}).encode("utf-8")

        with mock.patch("urllib.request.urlopen", return_value=_FakeResp()) as m_open,              mock.patch("self_link.holeai_user", return_value="vincent_uid"):
            res, code = BEC2.api_post(
                "/api/birdseye/v2/decision/answer",
                {"key": "PB-MOCK", "owner_words": "Yes do option 0", "option": 0},
                "Vincent",
            )
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            self.assertEqual(res["key"], "PB-MOCK")
            self.assertEqual(res["result"]["author"], "Vincent")
            m_open.assert_called_once()

            # Also reachable via stagea-override action=answer_decision
            res2, code2 = BEC2.api_post(
                "/api/birdseye/v2/stagea-override",
                {"action": "answer_decision", "key": "PB-MOCK", "owner_words": "Yes do option 0", "option": 0},
                "Vincent",
            )
            self.assertEqual(code2, 200)
            self.assertTrue(res2["ok"])

    def test_stagea_override_archive_unflag(self):
        for bad_person in ("Elle", None, ""):
            _, code = BEC2.api_post(
                "/api/birdseye/v2/stagea-override",
                {"action": "archive_unflag", "shortcode": "TESTCODE123"},
                bad_person,
            )
            self.assertEqual(code, 403)

        with mock.patch("archive_flags.remove_manual_flag") as m_rm,              mock.patch("archive_flags.read_manual_flags", return_value={}):
            res, code = BEC2.api_post(
                "/api/birdseye/v2/stagea-override",
                {"action": "archive_unflag", "shortcode": "TESTCODE123"},
                "Vincent",
            )
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            m_rm.assert_called_once_with("TESTCODE123")




class TestRosieCooBackend1208(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amcp = _load_assistant_mcp()

    @staticmethod
    def _all_keys(obj) -> set[str]:
        keys: set[str] = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                keys.add(str(k).lower())
                keys |= TestRosieCooBackend1208._all_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                keys |= TestRosieCooBackend1208._all_keys(item)
        return keys

    def test_coo_archive_queue_list_redaction_and_ceo_full(self):
        fake_flags = {
            "on": True,
            "dry": False,
            "at": "2026-12-08T00:00:00Z",
            "n": 1,
            "reason": None,
            "cap": {"per_day": 6, "done_today": 1, "room": 5, "held_back": 0},
            "bars": {"reel_us": 30.0, "carousel_us": 30.0},
            "counts": {"flagged": 1},
            "revenue": 9999,
            "money": 1234,
            "positioning": "secret-pos",
            "accounts": [
                {
                    "account": "ig_1",
                    "handle": "@scarlett.isz.rose",
                    "posts": [
                        {
                            "code": "ABC123XYZ",
                            "link": "https://www.instagram.com/reel/ABC123XYZ/",
                            "kind": "reel",
                            "posted_at": "2026-11-25T10:00:00Z",
                            "us_share": 14.2,
                            "us_pct": 14.2,
                            "reason": "Viewers not American: US share 14.2% (bar 30%)",
                            "manual": False,
                            "revenue": 100,
                            "positioning": "pos-1",
                        }
                    ],
                }
            ],
        }
        with mock.patch("archive_flags.flags", return_value=fake_flags):
            resp_coo = self.amcp.handle_rpc("coo", "Elle", {
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "coo_archive_queue", "arguments": {"op": "list"}},
            })
            self.assertFalse(resp_coo["result"].get("isError"))
            data_coo = json.loads(resp_coo["result"]["content"][0]["text"])
            self.assertTrue(data_coo["ok"])
            self.assertTrue(data_coo["on"])
            self.assertEqual(data_coo["cap"], {"per_day": 6, "done_today": 1, "room": 5})
            self.assertEqual(data_coo["n"], 1)
            self.assertEqual(data_coo["accounts"], [
                {
                    "handle": "@scarlett.isz.rose",
                    "posts": [
                        {
                            "code": "ABC123XYZ",
                            "url": "https://www.instagram.com/reel/ABC123XYZ/",
                            "kind": "reel",
                            "action": "Archive by hand on IG",
                        }
                    ],
                }
            ])
            leaked = self._all_keys(data_coo) & {
                "us_pct", "us_share", "bars", "revenue", "money", "positioning", "reason", "why", "manual",
            }
            self.assertEqual(leaked, set(), f"COO archive queue leaked forbidden keys: {leaked}")

            resp_ceo = self.amcp.handle_rpc("ceo", "Vincent", {
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "coo_archive_queue", "arguments": {"op": "list"}},
            })
            self.assertFalse(resp_ceo["result"].get("isError"))
            data_ceo = json.loads(resp_ceo["result"]["content"][0]["text"])
            self.assertTrue(data_ceo["ok"])
            p0 = data_ceo["accounts"][0]["posts"][0]
            self.assertEqual(p0["us_share"], 14.2)
            self.assertIn("why", p0)
            self.assertIn("manual", p0)
            self.assertEqual(data_ceo["bars"], fake_flags["bars"])

    def test_coo_archive_queue_mark_done(self):
        resp_empty = self.amcp.handle_rpc("coo", "Elle", {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "coo_archive_queue", "arguments": {"op": "mark_done"}},
        })
        self.assertTrue(resp_empty["result"].get("isError"))

        fake_marked = {
            "code": "ABC123XYZ",
            "url": "https://www.instagram.com/reel/ABC123XYZ/",
            "account": "ig_1",
            "kind": "reel",
            "by": "Elle",
            "at": "2026-12-08T01:00:00Z",
            "already": False,
        }
        with mock.patch("archive_flags.mark_archived", return_value=fake_marked) as m_mark, \
             mock.patch.object(self.amcp, "_audit") as m_audit:
            resp = self.amcp.handle_rpc("coo", "Elle", {
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "coo_archive_queue", "arguments": {"op": "mark_done", "shortcode": "ABC123XYZ"}},
            })
            self.assertFalse(resp["result"].get("isError"))
            data = json.loads(resp["result"]["content"][0]["text"])
            self.assertTrue(data["ok"])
            self.assertEqual(data["marked"]["code"], "ABC123XYZ")
            m_mark.assert_called_once_with("https://www.instagram.com/reel/ABC123XYZ/", by="Elle")
            m_audit.assert_called_once()

    def test_coo_hard_blocks_preserved(self):
        # 1. tools/list omits CEO-only tools and includes coo_archive_queue
        tl = self.amcp.handle_rpc("coo", "Elle", {"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}})
        names = {t["name"] for t in tl["result"]["tools"]}
        self.assertIn("coo_archive_queue", names)
        for blocked in ("decisions_list", "decision_answer", "project_create"):
            self.assertNotIn(blocked, names)
            r = self.amcp.handle_rpc("coo", "Elle", {
                "jsonrpc": "2.0", "id": 11, "method": "tools/call",
                "params": {"name": blocked, "arguments": {}},
            })
            self.assertTrue(r["result"].get("isError"), f"expected COO blocked from {blocked}")
            self.assertIn("Permission denied", r["result"]["content"][0]["text"])

        # 2. Non-elle_agents bots remain hard-blocked for COO, while story_maker & carousel_maker are allowed
        la = self.amcp.handle_rpc("coo", "Elle", {
            "jsonrpc": "2.0", "id": 12, "method": "tools/call",
            "params": {"name": "holebot_list_agents", "arguments": {}},
        })
        self.assertFalse(la["result"].get("isError"))
        la_data = json.loads(la["result"]["content"][0]["text"])
        listed = {a.get("bot") or a.get("slug") for a in (la_data.get("agents") or [])}
        self.assertTrue({"rosie", "image_producer", "growth", "story_maker", "carousel_maker"}.issubset(listed))
        for ceo_bot in ("chief", "strategist", "publisher", "analyst"):
            self.assertNotIn(ceo_bot, listed)
            r = self.amcp.handle_rpc("coo", "Elle", {
                "jsonrpc": "2.0", "id": 13, "method": "tools/call",
                "params": {"name": "holebot_message_agent", "arguments": {"bot": ceo_bot, "message": "hi", "dry_run": True}},
            })
            self.assertTrue(r["result"].get("isError"), f"expected COO blocked from bot {ceo_bot}")

        # 3. hole-steer HTTP gateway remains hard-blocked for COO (403)
        tmpdir = tempfile.TemporaryDirectory()
        try:
            tmp = Path(tmpdir.name)
            coo_tok = "test-coo-steer-block-1208"
            (tmp / "cos.sha256").write_text(hashlib.sha256(b"test-ceo-other").hexdigest(), encoding="utf-8")
            (tmp / "rosie.sha256").write_text(hashlib.sha256(coo_tok.encode()).hexdigest(), encoding="utf-8")
            orig_kd = self.amcp.KEY_DIR
            self.amcp.KEY_DIR = tmp
            srv = ThreadingHTTPServer(("127.0.0.1", 0), self.amcp.Handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/assistant-mcp/steer/v1/health", headers={"Authorization": f"Bearer {coo_tok}"})
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 403)
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()
                self.amcp.KEY_DIR = orig_kd
        finally:
            tmpdir.cleanup()

    def test_coo_problem_defaults_and_rerouted_cards(self):
        import decision_type as DT
        import problems as PB
        self.assertEqual(DT.default_owner({"title": "Account Status check needed on IG"}), "coo")
        self.assertEqual(DT.default_owner({"title": "Approve story images for tomorrow"}), "coo")
        self.assertEqual(DT.default_owner({"title": "Approve new rule change for funnel tests"}), "ceo")
        self.assertEqual(PB.classify("Account Status check needed on IG")["owner"], "coo")

        pb_data = json.loads((ROOT / "state" / "problems.json").read_text(encoding="utf-8"))
        by_id = {p["id"]: p for p in pb_data.get("problems") or [] if isinstance(p, dict) and p.get("id")}
        for cid in (
            "PB-96D831B61D", "PB-5CE675A308", "PB-F8F61327C3", "PB-AA2BE0A30C",
            "PB-152CD8786E", "PB-D5DF4F8D5C", "PB-B0DDDFD1D1", "PB-C3BCCB90DE",
            "PB-2A47CADFF7", "PB-C555BEE720",
        ):
            self.assertIn(cid, by_id)
            self.assertEqual(by_id[cid]["owner"], "coo", f"{cid} should be owned by coo")


if __name__ == "__main__":
    unittest.main()
