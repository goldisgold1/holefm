"""Unit & stdio JSON-RPC protocol tests for hole-steer MCP App plugin."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

import httpx

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = PLUGIN_ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from hole_steer_mcp import (  # noqa: E402
    APP_ONLY_META,
    HoleSteerAppServer,
    MAX_ENTRYPOINT_BYTES,
    SteerGatewayClient,
    UI_MIME_TYPE,
    UI_RESOURCE_META,
    UI_RESOURCE_URI,
    _compact_entrypoint_data,
)
from media_cache import MediaCache, cache_digest  # noqa: E402


EXPECTED_ENTRYPOINT_TOOLS = {
    "steer_birdseye": [{"type": "aux_pane", "title": "Bird's-Eye & Tests"}],
    "steer_persona_visits": [
        {"type": "aux_pane", "title": "Hole.fm Live Steerer"},
        {"type": "global", "title": "Hole.fm Live Steerer"},
    ],
    "steer_profile_grid": [{"type": "aux_pane", "title": "IG Profile Grid"}],
    "steer_bridge_page": [{"type": "aux_pane", "title": "Bridge Link Editor"}],
    "steer_model_birth": [{"type": "aux_pane", "title": "Model Birth Studio"}],
    "steer_stage_a": [{"type": "aux_pane", "title": "Stage A & A/B Lab"}],
}

EXPECTED_APP_ONLY_TOOLS = {
    "app_fetch_media_batch",
    "app_query_frames",
    "app_pick_outfit",
    "app_studio_state",
    "app_studio_generate",
    "app_studio_save",
    "app_get_usr_cues",
    "app_get_profile_grid",
    "app_save_profile_bio",
    "app_save_highlights",
    "app_get_carousels",
    "app_carousel_action",
    "app_get_bridge_config",
    "app_save_bridge_page",
    "app_stagea_action",
    "app_ab_campaign_save",
    "app_get_market_personas",
    "app_set_model_persona",
}


class TestPluginManifestAndAssets(unittest.TestCase):
    def test_plugin_json_valid(self) -> None:
        manifest = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "hole-steer")
        self.assertEqual(manifest["displayName"], "Hole.fm Live Steerer")
        self.assertTrue(manifest["description"])
        self.assertEqual(manifest["logo"], "assets/logo.svg")
        prompts = manifest["suggestedPrompts"]
        self.assertIsInstance(prompts, list)
        self.assertEqual(len(prompts), 3)
        self.assertTrue(all(isinstance(p, str) and p.strip() for p in prompts))

    def test_mcp_config_json_valid(self) -> None:
        cfg = json.loads((PLUGIN_ROOT / "mcp_config.json").read_text(encoding="utf-8"))
        steer = cfg["mcpServers"]["steer"]
        self.assertEqual(
            steer["command"],
            "C:/Users/Administrator/AppData/Local/Programs/Python/Python311/python.exe",
        )
        self.assertEqual(
            steer["args"],
            [
                "-B",
                "${PLUGIN_ROOT}/server/hole_steer_mcp.py",
                "--data-dir",
                "${PLUGIN_DATA}",
                "--token-file",
                "C:/Users/Administrator/.holefm/mcp/cos.token",
            ],
        )

    def test_logo_svg_exists_and_square(self) -> None:
        svg_path = PLUGIN_ROOT / "assets" / "logo.svg"
        self.assertTrue(svg_path.is_file())
        svg = svg_path.read_text(encoding="utf-8")
        self.assertIn("<svg", svg)
        self.assertIn('viewBox="0 0 128 128"', svg)


class TestMediaCacheLRU(unittest.TestCase):
    def test_lru_eviction_respects_recent_access(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = MediaCache(Path(tmp) / "media_cache", max_bytes=2500)
            payload_a = b"A" * 1000
            payload_b = b"B" * 1000
            payload_c = b"C" * 1000

            pa = cache.put_cached_bytes("/media/a.jpg", payload_a, mime="image/webp")
            pb = cache.put_cached_bytes("/media/b.jpg", payload_b, mime="image/webp")
            # Set explicit mtimes so A is older than B initially
            now = time.time()
            os.utime(pa, (now - 100, now - 100))
            os.utime(pb, (now - 50, now - 50))

            # Touch A via get_cached_bytes -> now B is the least recently used!
            hit = cache.get_cached_bytes("/media/a.jpg")
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit[0], payload_a)
            self.assertEqual(hit[1], "image/webp")

            # Insert C (total would be 3000 > 2500) -> B must be evicted, A and C remain
            cache.put_cached_bytes("/media/c.jpg", payload_c, mime="image/webp")
            self.assertLessEqual(cache.current_size_bytes(), 2500)
            self.assertIsNotNone(cache.get_cached_bytes("/media/a.jpg"))
            self.assertIsNone(cache.get_cached_bytes("/media/b.jpg"))
            self.assertIsNotNone(cache.get_cached_bytes("/media/c.jpg"))

    def test_fetch_batch_parallel_and_disk_cached(self) -> None:
        calls: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(
                {
                    "url": str(request.url),
                    "auth": request.headers.get("authorization"),
                    "params": dict(request.url.params),
                }
            )
            return httpx.Response(
                200,
                content=b"RIFF\x00\x00\x00\x00WEBPfake",
                headers={"content-type": "image/webp"},
            )

        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                cache = MediaCache(
                    Path(tmp) / "media_cache",
                    max_bytes=5_000_000,
                    token_loader=lambda: "secret-ceo-token",
                    http_client=client,
                )
                req_items = [
                    {"key": "k1", "url": "/api/birdseye/v2/media/1.jpg", "kind": "dash", "w": 360},
                    {"key": "k2", "url": "/media/bridge/avatar.png", "kind": "bridge", "w": 720},
                ]
                res1 = await cache.fetch_batch(req_items)
                self.assertEqual(res1["fetched"], 2)
                self.assertEqual(res1["cached"], 0)
                self.assertEqual(res1["errors"], {})
                self.assertTrue(res1["items"]["k1"].startswith("data:image/webp;base64,"))
                self.assertTrue(res1["items"]["k2"].startswith("data:image/webp;base64,"))
                self.assertEqual(len(calls), 2)
                self.assertTrue(all(c["auth"] == "Bearer secret-ceo-token" for c in calls))

                # Second batch must hit disk cache with zero new HTTP calls
                res2 = await cache.fetch_batch(req_items)
                self.assertEqual(res2["cached"], 2)
                self.assertEqual(res2["fetched"], 0)
                self.assertEqual(len(calls), 2)
                self.assertEqual(res2["items"]["k1"], res1["items"]["k1"])

                # Verify SHA-256 keyed file exists on disk
                d1 = cache_digest("/api/birdseye/v2/media/1.jpg", "dash", 360)
                self.assertTrue((Path(tmp) / "media_cache" / f"{d1}.webp").is_file())
                await client.aclose()

        asyncio.run(run())


class TestStdioJsonRpcProtocol(unittest.TestCase):
    def _send_rpc(self, proc: subprocess.Popen[str], msg: dict[str, Any]) -> None:
        assert proc.stdin is not None
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()

    def _recv_rpc(self, proc: subprocess.Popen[str]) -> dict[str, Any]:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        self.assertTrue(line, "Server exited without responding on stdout")
        return json.loads(line)

    def test_stdio_initialize_resources_and_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_html = Path(tmp) / "custom_cockpit.html"
            custom_html.write_text("<!doctype html><html><body>OK-CUSTOM</body></html>", encoding="utf-8")

            env = os.environ.copy()
            env["HOLE_STEER_UI_HTML"] = str(custom_html)

            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    str(PLUGIN_ROOT / "server" / "hole_steer_mcp.py"),
                    "--data-dir",
                    str(Path(tmp) / "data"),
                    "--token-file",
                    str(Path(tmp) / "missing.token"),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
            )
            try:
                # 1. initialize
                self._send_rpc(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "test-client", "version": "1.0.0"},
                        },
                    },
                )
                init_resp = self._recv_rpc(proc)
                self.assertEqual(init_resp["id"], 1)
                caps = init_resp["result"]["capabilities"]
                self.assertIn("resources", caps)
                self.assertIn("tools", caps)

                # Send initialized notification
                self._send_rpc(proc, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

                # 2. resources/list
                self._send_rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "resources/list", "params": {}})
                res_list = self._recv_rpc(proc)["result"]["resources"]
                self.assertEqual(len(res_list), 1)
                res0 = res_list[0]
                self.assertEqual(res0["uri"], UI_RESOURCE_URI)
                self.assertEqual(res0["mimeType"], UI_MIME_TYPE)
                self.assertEqual(res0["_meta"], UI_RESOURCE_META)

                # 3. resources/read
                self._send_rpc(
                    proc,
                    {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": UI_RESOURCE_URI}},
                )
                contents = self._recv_rpc(proc)["result"]["contents"]
                self.assertEqual(len(contents), 1)
                self.assertEqual(contents[0]["mimeType"], UI_MIME_TYPE)
                self.assertEqual(contents[0]["_meta"], UI_RESOURCE_META)
                self.assertIn("OK-CUSTOM", contents[0]["text"])

                # 4. tools/list
                self._send_rpc(proc, {"jsonrpc": "2.0", "id": 4, "method": "tools/list", "params": {}})
                tools = self._recv_rpc(proc)["result"]["tools"]
                by_name = {t["name"]: t for t in tools}
                self.assertEqual(len(tools), 24)
                self.assertEqual(
                    set(by_name.keys()),
                    set(EXPECTED_ENTRYPOINT_TOOLS.keys()) | EXPECTED_APP_ONLY_TOOLS,
                )

                # Verify 6 entrypoint tools
                for name, expected_eps in EXPECTED_ENTRYPOINT_TOOLS.items():
                    t = by_name[name]
                    self.assertEqual(t["_meta"]["ui"]["resourceUri"], UI_RESOURCE_URI)
                    self.assertEqual(t["_meta"]["com.google.antigravity/ui"]["entrypoints"], expected_eps)
                    # All arguments optional so {} launches default view
                    self.assertFalse(t["inputSchema"].get("required"), f"{name} must not have required args")

                # Verify 16 app-only tools
                for name in EXPECTED_APP_ONLY_TOOLS:
                    t = by_name[name]
                    self.assertEqual(t["_meta"], APP_ONLY_META, f"{name} missing app-only visibility")
            finally:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()


class TestToolDispatchAndSafetyLocks(unittest.TestCase):
    def _make_app(self, tmp: str, handler: Any) -> tuple[HoleSteerAppServer, httpx.AsyncClient]:
        token_path = Path(tmp) / "cos.token"
        token_path.write_text("ceo-test-token\n", encoding="utf-8")
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        gw = SteerGatewayClient(
            base_url="https://ai.holeacquisition.com/assistant-mcp/steer/v1",
            token_file=token_path,
            http_client=client,
        )
        mc = MediaCache(
            Path(tmp) / "media_cache",
            max_bytes=5_000_000,
            base_url="https://ai.holeacquisition.com/assistant-mcp/steer/v1/media",
            token_loader=gw.get_token,
            http_client=client,
        )
        return HoleSteerAppServer(
            data_dir=Path(tmp) / "data",
            token_file=token_path,
            gateway_client=gw,
            media_cache=mc,
        ), client

    def test_entrypoint_tools_return_structured_content_with_empty_args(self) -> None:
        seen_requests: list[tuple[str, str, str | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            path_param = request.url.params.get("path", "")
            seen_requests.append((request.method, request.url.path + ("?" + path_param if path_param else ""), request.headers.get("authorization")))
            if "birdseye-full" in path_param:
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "model_id": "M1",
                        "stations": [{"id": "creators", "key": "creators", "state": "ok"}],
                        "decisions": [],
                    },
                )
            if "market-frames" in path_param:
                return httpx.Response(200, json={"ok": True, "unique_creators_total": 145, "items": [{"id": "f1", "url": "/api/birdseye/v2/media/1.jpg"}]})
            if "usr-cues" in path_param:
                return httpx.Response(200, json={"ok": True, "cues": [{"key": "us1", "label": "Warm sun"}]})
            if "profile-grid" in path_param:
                return httpx.Response(200, json={"ok": True, "active_account": "scarlett.isz.rose", "grid_items": [{"id": "g1"}], "draft_carousels": [{"job_id": "c1"}]})
            if "carousels" in path_param:
                return httpx.Response(200, json={"ok": True, "carousels": []})
            if request.url.path.endswith("/bridge/config"):
                return httpx.Response(200, json={"ok": True, "revision": 38, "pages": [{"id": "scarlett-isz-rose"}]})
            if request.url.path.endswith("/bridge/stats"):
                return httpx.Response(200, json={"ok": True, "clicks_7d": 420})
            if "telegram-funnel" in path_param:
                return httpx.Response(200, json={"ok": True, "joins_7d": 88})
            if "studio/state" in path_param:
                return httpx.Response(200, json={"ok": True, "slot": "face", "takes": []})
            if "stagea-visual" in path_param:
                return httpx.Response(200, json={"ok": True, "lanes": []})
            if "ab-campaigns" in path_param:
                return httpx.Response(200, json={"ok": True, "campaigns": [{"id": "ab1"}]})
            return httpx.Response(200, json={"ok": True})

        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                app, client = self._make_app(tmp, handler)
                expected_workspaces = {
                    "steer_birdseye": "birdseye",
                    "steer_persona_visits": "persona_visits",
                    "steer_profile_grid": "profile_grid",
                    "steer_bridge_page": "bridge_page",
                    "steer_model_birth": "model_birth",
                    "steer_stage_a": "stage_a",
                }
                for tool_name, expected_ws in expected_workspaces.items():
                    res = await app.dispatch_tool(tool_name, {})
                    self.assertFalse(res.isError)
                    self.assertTrue(res.content and res.content[0].text)
                    sc = res.structuredContent
                    self.assertIsInstance(sc, dict)
                    assert sc is not None
                    self.assertEqual(sc["workspace"], expected_ws)
                    self.assertIn("initial_args", sc)
                    self.assertIn("data", sc)
                    serialized = json.dumps(sc)
                    self.assertLess(len(serialized.encode("utf-8")), 100_000)
                    self.assertNotIn("data:image/", serialized)

                self.assertTrue(all(auth == "Bearer ceo-test-token" for _, _, auth in seen_requests))
                await client.aclose()

        asyncio.run(run())

    def test_m1_face_body_safety_lock_enforced(self) -> None:
        http_calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            http_calls.append(str(request.url))
            return httpx.Response(200, json={"ok": True, "gen_id": "g-123"})

        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                app, client = self._make_app(tmp, handler)

                # Blocked: M1 face & M1 body
                for tool in ("app_studio_generate", "app_studio_save"):
                    for slot in ("face", "body"):
                        res = await app.dispatch_tool(tool, {"model": "M1", "slot": slot})
                        self.assertTrue(res.isError)
                        assert res.structuredContent is not None
                        self.assertFalse(res.structuredContent["ok"])
                        self.assertIn("locked", res.structuredContent["error"].lower())
                self.assertEqual(len(http_calls), 0, "Safety lock must block before any HTTP request")

                # Allowed: M1 hair, M2 face, and slot="desires" (Wire #1)
                res_hair = await app.dispatch_tool("app_studio_generate", {"model": "M1", "slot": "hair", "prompt": "waves"})
                self.assertFalse(res_hair.isError)
                res_m2 = await app.dispatch_tool("app_studio_save", {"model": "M2", "slot": "face", "gen_id": "g-123"})
                self.assertFalse(res_m2.isError)
                res_desires = await app.dispatch_tool(
                    "app_studio_save",
                    {
                        "model": "M2",
                        "slot": "desires",
                        "starting_desires": [
                            "uninhibited_sexual_candour",
                            "chosen_by_a_woman_who_makes_the_first_move",
                        ],
                    },
                )
                self.assertFalse(res_desires.isError)
                self.assertEqual(len(http_calls), 3)
                await client.aclose()

        asyncio.run(run())

    def test_app_only_tools_routing(self) -> None:
        routed: list[tuple[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            path_param = request.url.params.get("path", "")
            routed.append((request.method, path_param or request.url.path))
            return httpx.Response(200, json={"ok": True, "revision": 39})

        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                app, client = self._make_app(tmp, handler)
                await app.dispatch_tool("app_query_frames", {"model": "M1", "creator": "k8.tierain", "dedup": True, "diverse": False})
                await app.dispatch_tool("app_pick_outfit", {"model": "M1", "frame_rel": "a/b.jpg", "tag": "beach"})
                await app.dispatch_tool("app_get_usr_cues", {"model": "M1"})
                await app.dispatch_tool("app_get_profile_grid", {"model": "M1", "account": "scarlett.isz.rose"})
                await app.dispatch_tool("app_save_profile_bio", {"model": "M1", "bio": "new bio"})
                await app.dispatch_tool("app_save_highlights", {"model": "M1", "highlights": []})
                await app.dispatch_tool("app_get_carousels", {"model": "M1", "market": True})
                await app.dispatch_tool("app_carousel_action", {"model": "M1", "action": "approve", "job_id": "j1"})
                await app.dispatch_tool("app_get_bridge_config", {"include_stats": True})
                await app.dispatch_tool("app_save_bridge_page", {"page_id": "scarlett-isz-rose", "patch": {"name": "Scarlett"}})
                await app.dispatch_tool("app_stagea_action", {"model": "M1", "action": "override", "lane": "beach"})
                await app.dispatch_tool("app_ab_campaign_save", {"action": "add_reel", "url": "https://instagram.com/reel/abc"})

                joined = "\n".join(f"{m} {p}" for m, p in routed)
                self.assertIn("GET /api/birdseye/v2/market-frames", joined)
                self.assertIn("creator=k8.tierain", joined)
                self.assertIn("diverse=0", joined)
                self.assertIn("POST /api/birdseye/v2/outfit/pick", joined)
                self.assertIn("GET /api/birdseye/v2/usr-cues", joined)
                self.assertIn("GET /api/birdseye/v2/profile-grid", joined)
                self.assertIn("POST /api/birdseye/v2/profile-bio/save", joined)
                self.assertIn("POST /api/birdseye/v2/highlights/save", joined)
                self.assertIn("GET /api/birdseye/v2/carousels/market", joined)
                self.assertIn("POST /api/birdseye/v2/carousels/action", joined)
                self.assertIn("/bridge/config", joined)
                self.assertIn("/bridge/stats", joined)
                self.assertIn("/bridge/save", joined)
                self.assertIn("POST /api/birdseye/v2/stagea-override", joined)
                self.assertIn("POST /api/birdseye/v2/ab-campaigns", joined)
                await client.aclose()

        asyncio.run(run())

    def test_compatibility_stacks_passthrough_and_compaction(self) -> None:
        sample_compat = {
            "singled_out_a_personal_invitation_to_him": {
                "adored_and_praised_girlfriend_warmth": {
                    "shared_creators": 31,
                    "overlap_pct": 91.2,
                    "tier": "proven_stack",
                }
            }
        }
        sample_stacks = [
            {
                "id": "STK-1",
                "label": "Warm Approachable Lover/GF",
                "desire_keys": [
                    "chosen_by_a_woman_who_makes_the_first_move",
                    "singled_out_a_personal_invitation_to_him",
                    "adored_and_praised_girlfriend_warmth",
                ],
                "shared_creators_2plus": 42,
                "has_verified_buyers": True,
                "top_creators": ["@ferrari_kerr", "@k8.tierain", "@lisaphan.13"],
            }
        ]
        sample_top_creators = [
            {"handle": "@ferrari_kerr", "desires": [{"key": "singled_out_a_personal_invitation_to_him", "count": 12}]}
        ]
        sample_coherence = {"status": "ok", "clashes": [], "thin": [], "proven_pairs": [{"a": "d1", "b": "d2"}]}

        def handler(request: httpx.Request) -> httpx.Response:
            path_param = request.url.params.get("path", "")
            if "studio/state" in path_param:
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "slot": "face",
                        "takes": [],
                        "compatibility": sample_compat,
                        "stacks": sample_stacks,
                        "top_creator_stacks": sample_top_creators,
                        "stack_coherence": sample_coherence,
                    },
                )
            if "market-frames" in path_param:
                # Oversized items list + accidental inline base64 blob to exercise compaction
                big_items = [
                    {
                        "id": f"f{i}",
                        "url": f"/api/birdseye/v2/media/{i}.jpg",
                        "thumb_b64": "data:image/webp;base64," + ("A" * 5000),
                        "pad": "x" * 2500,
                    }
                    for i in range(60)
                ]
                return httpx.Response(200, json={"ok": True, "items": big_items})
            if "birdseye-full" in path_param:
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "model_id": "M1",
                        "stations": [{"id": "creators", "key": "creators", "state": "ok"}],
                        "decisions": [],
                        "desire_board": {
                            "desires": [{"key": "singled_out_a_personal_invitation_to_him", "name": "Wanted"}],
                            "compatibility": sample_compat,
                            "stacks": sample_stacks,
                        },
                    },
                )
            return httpx.Response(200, json={"ok": True})

        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                app, client = self._make_app(tmp, handler)

                # 1. steer_model_birth preserves compatibility/stacks/top_creator_stacks/stack_coherence & compacts < 95 KB
                res_mb = await app.dispatch_tool("steer_model_birth", {"model": "M2", "slot": "face"})
                self.assertFalse(res_mb.isError)
                sc_mb = res_mb.structuredContent
                assert sc_mb is not None
                studio = sc_mb["data"]["studio"]
                self.assertEqual(studio["compatibility"], sample_compat)
                self.assertEqual(studio["stacks"], sample_stacks)
                self.assertEqual(studio["top_creator_stacks"], sample_top_creators)
                self.assertEqual(studio["stack_coherence"], sample_coherence)
                serialized_mb = json.dumps(sc_mb, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                self.assertLessEqual(len(serialized_mb), MAX_ENTRYPOINT_BYTES)
                self.assertNotIn(b"data:image/", serialized_mb)
                self.assertTrue(sc_mb["data"]["inspirations"].get("_truncated"))

                # 2. steer_birdseye preserves desire_board.stacks & desire_board.compatibility
                res_be = await app.dispatch_tool("steer_birdseye", {"model": "M1", "tab": "desires"})
                self.assertFalse(res_be.isError)
                sc_be = res_be.structuredContent
                assert sc_be is not None
                self.assertEqual(sc_be["data"]["desire_board"]["stacks"], sample_stacks)
                self.assertEqual(sc_be["data"]["desire_board"]["compatibility"], sample_compat)

                # 3. Direct _compact_entrypoint_data sanity check
                compacted = _compact_entrypoint_data(
                    {
                        "workspace": "model_birth",
                        "data": {
                            "studio": {"stacks": sample_stacks, "compatibility": sample_compat},
                            "inspirations": {
                                "items": [{"id": i, "img": "data:image/png;base64," + ("B" * 4000)} for i in range(40)]
                            },
                        },
                    }
                )
                self.assertEqual(compacted["data"]["studio"]["stacks"], sample_stacks)
                self.assertNotIn("data:image/", json.dumps(compacted))
                await client.aclose()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
