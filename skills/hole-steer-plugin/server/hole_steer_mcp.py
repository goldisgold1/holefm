#!/usr/bin/env python3
"""SEP-1865 Antigravity MCP App Server for hole-steer (Hole.fm Live Steerer).

Serves:
- UI Resource: `ui://hole-steer/cockpit.html` (`text/html;profile=mcp-app`)
- 6 model-facing entrypoint tools (`steer_birdseye`, `steer_persona_visits`, `steer_profile_grid`,
  `steer_bridge_page`, `steer_model_birth`, `steer_stage_a`)
- 16 app-only interactive tools (`_meta={"ui": {"visibility": ["app"]}}`)
- Local 500 MB LRU disk media cache (`MediaCache`) for sub-50ms WebP thumbnails
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from mcp import types
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server

# Allow running both as `python server/hole_steer_mcp.py` and imported in tests.
_SERVER_DIR = Path(__file__).resolve().parent
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

from media_cache import (  # noqa: E402
    DEFAULT_MAX_BYTES,
    MediaCache,
    load_bearer_token,
)

PLUGIN_ROOT = _SERVER_DIR.parent
DEFAULT_GATEWAY_BASE = "https://ai.holeacquisition.com/assistant-mcp/steer/v1"
DEFAULT_TOKEN_FILE = "C:/Users/Administrator/.holefm/mcp/cos.token"
UI_RESOURCE_URI = "ui://hole-steer/cockpit.html"
UI_MIME_TYPE = "text/html;profile=mcp-app"
UI_RESOURCE_META: dict[str, Any] = {"ui": {"prefersBorder": False}}
APP_ONLY_META: dict[str, Any] = {"ui": {"visibility": ["app"]}}

MAX_ENTRYPOINT_BYTES = 95_000  # Keep steer_* structuredContent < 100 KB

PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Hole.fm Live Steerer</title>
  <style>
    body {
      margin: 0;
      padding: 24px;
      font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
      background: var(--color-background-primary, #141824);
      color: var(--color-text-primary, #f8fafc);
    }
    .card {
      max-width: 560px;
      margin: 0 auto;
      padding: 18px 20px;
      border-radius: 12px;
      background: var(--color-background-secondary, #1f2438);
      border: 1px solid var(--color-border-primary, #334155);
    }
    h1 { margin: 0 0 8px; font-size: 16px; }
    p { margin: 0; font-size: 13px; color: var(--color-text-secondary, #94a3b8); }
  </style>
</head>
<body>
  <div class="card">
    <h1>Hole.fm Live Steerer</h1>
    <p>UI bundle not built yet (<code>dist/cockpit.html</code> missing). Run <code>npm run build</code> inside <code>ui/</code>.</p>
  </div>
</body>
</html>
"""


def _bool_flag(value: Any, default: bool = True) -> str:
    if value is None:
        return "1" if default else "0"
    if isinstance(value, bool):
        return "1" if value else "0"
    s = str(value).strip().lower()
    if s in ("0", "false", "no", "off"):
        return "0"
    if s in ("1", "true", "yes", "on"):
        return "1"
    return "1" if default else "0"


def _strip_data_urls(obj: Any) -> Any:
    """Recursively strip accidental inline base64 data URLs from entrypoint payloads."""
    if isinstance(obj, dict):
        return {k: _strip_data_urls(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_data_urls(v) for v in obj]
    if isinstance(obj, str) and obj.startswith("data:image/") and len(obj) > 256:
        return ""
    return obj


def _compact_entrypoint_data(payload: dict[str, Any]) -> dict[str, Any]:
    """Ensure entrypoint structuredContent has zero base64 blobs and stays < 100 KB."""
    cleaned = _strip_data_urls(payload)
    raw = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) <= MAX_ENTRYPOINT_BYTES:
        return cleaned

    # Trim large list fields (items / grid_items / creators) progressively if oversized
    data = cleaned.get("data")
    if isinstance(data, dict):
        for section in data.values():
            if isinstance(section, dict):
                for list_key, cap in (("items", 16), ("recommended", 8), ("grid_items", 18)):
                    val = section.get(list_key)
                    if isinstance(val, list) and len(val) > cap:
                        section[list_key] = val[:cap]
                        section["_truncated"] = True
    return cleaned


def _check_live_model_lock(model: str, slot: str) -> str | None:
    """Hard safety lock: live model M1 face and body are permanently read-only."""
    if str(model or "").strip().upper() == "M1" and str(slot or "").strip().lower() in ("face", "body"):
        return (
            "Safety lock: Live model M1 face and body are permanently locked. "
            "Switch to slot='hair' or use a Draft model (e.g. model='M2')."
        )
    return None


class SteerGatewayClient:
    """Authenticated async client for https://ai.holeacquisition.com/assistant-mcp/steer/v1/*."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_GATEWAY_BASE,
        token_file: str | Path | None = DEFAULT_TOKEN_FILE,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token_file = token_file
        self._owns_client = http_client is None
        self._client = http_client
        self._timeout = timeout_seconds

    def get_token(self) -> str:
        return load_bearer_token(self.token_file)

    def _headers(self) -> dict[str, str]:
        tok = self.get_token()
        headers = {"Accept": "application/json"}
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        return headers

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=True,
            )
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _parse_response(resp: httpx.Response, label: str) -> dict[str, Any]:
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            text = (resp.text or "")[:500]
            return {
                "ok": False,
                "status": resp.status_code,
                "error": f"{label}: HTTP {resp.status_code} ({text})",
            }
        if isinstance(data, dict):
            if resp.status_code >= 400 and "ok" not in data:
                data = {"ok": False, "status": resp.status_code, **data}
            return data
        return {"ok": resp.status_code < 400, "status": resp.status_code, "data": data}

    async def proxy_get(self, path: str, query: dict[str, Any] | None = None) -> dict[str, Any]:
        full_path = path
        if query:
            clean_q = {k: v for k, v in query.items() if v is not None and v != ""}
            if clean_q:
                sep = "&" if "?" in full_path else "?"
                full_path = f"{full_path}{sep}{urlencode(clean_q)}"
        url = f"{self.base_url}/proxy"
        try:
            resp = await self._get_client().get(
                url,
                params={"path": full_path},
                headers=self._headers(),
            )
            return self._parse_response(resp, f"GET {full_path}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"GET {full_path} failed: {exc}"}

    async def proxy_post(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        full_path = path
        if query:
            clean_q = {k: v for k, v in query.items() if v is not None and v != ""}
            if clean_q:
                sep = "&" if "?" in full_path else "?"
                full_path = f"{full_path}{sep}{urlencode(clean_q)}"
        url = f"{self.base_url}/proxy"
        try:
            resp = await self._get_client().post(
                url,
                params={"path": full_path},
                json=body or {},
                headers=self._headers(),
            )
            return self._parse_response(resp, f"POST {full_path}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"POST {full_path} failed: {exc}"}

    async def bridge_get(self, subpath: str, query: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}/bridge/{subpath.lstrip('/')}"
        clean_q = {k: v for k, v in (query or {}).items() if v is not None and v != ""}
        try:
            resp = await self._get_client().get(
                url,
                params=clean_q or None,
                headers=self._headers(),
            )
            return self._parse_response(resp, f"GET /bridge/{subpath}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"GET /bridge/{subpath} failed: {exc}"}

    async def bridge_post(self, subpath: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/bridge/{subpath.lstrip('/')}"
        try:
            resp = await self._get_client().post(
                url,
                json=body,
                headers=self._headers(),
            )
            return self._parse_response(resp, f"POST /bridge/{subpath}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"POST /bridge/{subpath} failed: {exc}"}


def build_tool_definitions() -> list[types.Tool]:
    """Return the exact 6 model-facing entrypoint tools + 16 app-only tools."""
    return [
        # ---- 6 Model-Facing Entrypoint Tools (ALL arguments optional) ----
        types.Tool(
            name="steer_birdseye",
            title="Bird's-Eye & Tests",
            description=(
                "Open the Bird's-Eye & Tests cockpit: 15-station funnel map, "
                "Reels/Carousels/A/B tests, 14-day Stories rotation, open CEO decisions, "
                "and live archive queue."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1", "description": "Model ID (default M1)."},
                    "tab": {
                        "type": "string",
                        "default": "map",
                        "enum": ["map", "tests", "desires", "stories", "decisions"],
                        "description": "Initial Bird's-Eye & Tests sub-tab.",
                    },
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [{"type": "aux_pane", "title": "Bird's-Eye & Tests"}]
                },
            },
        ),
        types.Tool(
            name="steer_persona_visits",
            title="Hole.fm Live Steerer",
            description=(
                "Open the Hole.fm Live Steerer cockpit on Persona Visits: "
                "145-model deduplicated Wardrobe Picker, Hair Lab, and US Cues Vault."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1", "description": "Model ID (e.g. M1, M2)."},
                    "tab": {
                        "type": "string",
                        "default": "outfits",
                        "enum": ["outfits", "hair", "cues"],
                        "description": "Initial Persona Visits sub-tab.",
                    },
                    "scope": {
                        "type": "string",
                        "default": "all",
                        "enum": ["all", "similar", "outliers"],
                        "description": "Market frame scope filter.",
                    },
                    "creator": {"type": "string", "default": "", "description": "Optional creator handle filter."},
                    "q": {"type": "string", "default": "", "description": "Optional text search query."},
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {"type": "aux_pane", "title": "Hole.fm Live Steerer"},
                        {"type": "global", "title": "Hole.fm Live Steerer"},
                    ]
                },
            },
        ),
        types.Tool(
            name="steer_profile_grid",
            title="IG Profile Grid",
            description=(
                "Open the live iPhone IG 3x3 Profile Grid, Draft Carousel slot simulator, "
                "Highlights editor, and Bio & CTA studio."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1", "description": "Model ID (default M1)."},
                    "account": {"type": "string", "default": "", "description": "IG account handle/id (optional)."},
                    "tab": {
                        "type": "string",
                        "default": "grid",
                        "enum": ["grid", "carousels", "highlights", "bio"],
                        "description": "Initial Profile Grid sub-tab.",
                    },
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [{"type": "aux_pane", "title": "IG Profile Grid"}]
                },
            },
        ),
        types.Tool(
            name="steer_bridge_page",
            title="Bridge Link Editor",
            description=(
                "Open the live Mobile Bridge Link Page preview and editor for scarlettroses.com "
                "pages with 7-day Telegram funnel KPIs."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "page_id": {
                        "type": "string",
                        "default": "scarlett-isz-rose",
                        "description": "Bridge page ID to load (default scarlett-isz-rose).",
                    },
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [{"type": "aux_pane", "title": "Bridge Link Editor"}]
                },
            },
        ),
        types.Tool(
            name="steer_model_birth",
            title="Model Birth Studio",
            description=(
                "Open Model Birth Studio to browse face/body/hair market inspirations, "
                "generate AI takes, compare side-by-side, and lock slots (M1 face/body locked)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M2", "description": "Model ID (default M2 draft)."},
                    "slot": {
                        "type": "string",
                        "default": "face",
                        "enum": ["face", "body", "hair"],
                        "description": "Identity slot (face, body, or hair).",
                    },
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [{"type": "aux_pane", "title": "Model Birth Studio"}]
                },
            },
        ),
        types.Tool(
            name="steer_stage_a",
            title="Stage A & A/B Lab",
            description=(
                "Open the Stage A visual vertical/lane picker and A/B Campaigns scoreboard lab."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1", "description": "Model ID (default M1)."},
                    "tab": {
                        "type": "string",
                        "default": "stage_a",
                        "enum": ["stage_a", "ab"],
                        "description": "Initial sub-tab (stage_a or ab).",
                    },
                },
                "additionalProperties": True,
            },
            _meta={
                "ui": {"resourceUri": UI_RESOURCE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [{"type": "aux_pane", "title": "Stage A & A/B Lab"}]
                },
            },
        ),
        # ---- 16 App-Only Interactive Tools (_meta={"ui": {"visibility": ["app"]}}) ----
        types.Tool(
            name="app_fetch_media_batch",
            description="Fetch and LRU-cache a batch of thumbnails as WebP data URLs.",
            inputSchema={
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "key": {"type": "string"},
                                "url": {"type": "string"},
                                "kind": {"type": "string", "default": "dash"},
                                "w": {"type": "integer", "default": 360},
                            },
                            "required": ["key", "url"],
                            "additionalProperties": True,
                        },
                    }
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_query_frames",
            description="Query deduplicated market frames across all 145 models.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "mode": {"type": "string", "default": "outfit"},
                    "scope": {"type": "string", "default": "all"},
                    "creator": {"type": "string", "default": ""},
                    "persona": {"type": "string", "default": ""},
                    "dedup": {"type": ["boolean", "integer", "string"], "default": True},
                    "diverse": {"type": ["boolean", "integer", "string"], "default": True},
                    "q": {"type": "string", "default": ""},
                    "limit": {"type": "integer", "default": 24},
                    "offset": {"type": "integer", "default": 0},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_pick_outfit",
            description="Save or remove an outfit pick in the model wardrobe.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "frame_rel": {"type": "string"},
                    "tag": {"type": "string"},
                    "desc": {"type": "string"},
                    "action": {"type": "string", "default": "pick"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_studio_state",
            description="Load current Hair / Model Birth studio state for a model and slot.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "slot": {"type": "string", "default": "hair"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_studio_generate",
            description="Trigger AI generation in Hair / Model Birth studio (M1 face/body locked).",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M2"},
                    "slot": {"type": "string", "default": "hair"},
                    "ai_model": {"type": "string"},
                    "prompt": {"type": "string"},
                    "frame_rel": {"type": "string"},
                    "params": {"type": "object"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_studio_save",
            description="Lock/save a generated take to a model identity slot (M1 face/body locked).",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M2"},
                    "slot": {"type": "string", "default": "hair"},
                    "gen_id": {"type": "string"},
                    "tag": {"type": "string"},
                    "desc": {"type": "string"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_get_usr_cues",
            description="Fetch empirical US lift cues and persona notes for a model.",
            inputSchema={
                "type": "object",
                "properties": {"model": {"type": "string", "default": "M1"}},
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_get_profile_grid",
            description="Fetch live IG profile details, highlights, 3x3 grid items, and draft carousels.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "account": {"type": "string", "default": ""},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_save_profile_bio",
            description="Save live IG profile bio and link CTA updates.",
            inputSchema={
                "type": "object",
                "properties": {"model": {"type": "string", "default": "M1"}},
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_save_highlights",
            description="Save live IG profile highlights order, titles, and covers.",
            inputSchema={
                "type": "object",
                "properties": {"model": {"type": "string", "default": "M1"}},
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_get_carousels",
            description="Fetch queued and/or market carousels for a model.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "market": {"type": ["boolean", "string"], "default": False},
                    "persona": {"type": "string", "default": ""},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_carousel_action",
            description="Approve, queue, reorder, or reject a carousel item.",
            inputSchema={
                "type": "object",
                "properties": {"model": {"type": "string", "default": "M1"}},
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_get_bridge_config",
            description="Fetch live scarlettroses.com bridge pages configuration and optional stats.",
            inputSchema={
                "type": "object",
                "properties": {
                    "include_stats": {"type": "boolean", "default": False},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_save_bridge_page",
            description="Save a bridge page patch live with automatic backup and revision bump.",
            inputSchema={
                "type": "object",
                "properties": {
                    "page_id": {"type": "string"},
                    "patch": {"type": "object"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_stagea_action",
            description="Fetch Stage A visual/funnel data or apply a Stage A lane override.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "action": {"type": "string"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_ab_campaign_save",
            description="Fetch or mutate A/B campaigns (list, add_reel, lock_winner, archive, create).",
            inputSchema={
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "model": {"type": "string", "default": "M1"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_get_market_personas",
            description="Fetch real-world Market Persona buckets, peer comparisons (bio/highlights/grid/fashion/hair/feeling), and Congruence audit.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M1"},
                    "persona": {"type": "string", "default": ""},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
        types.Tool(
            name="app_set_model_persona",
            description="Lock a model's real-world Target Persona, polish level, and Visual Identity Log (3-5 repeatable locations + USP).",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": "M2"},
                    "primary": {"type": "string"},
                    "secondary": {"type": "string", "default": ""},
                    "polish": {"type": "string", "default": ""},
                    "visual_identity_log": {"type": "object"},
                },
                "additionalProperties": True,
            },
            _meta=APP_ONLY_META,
        ),
    ]


class HoleSteerAppServer:
    """Encapsulates the lowlevel MCP Server, gateway client, and local media cache."""

    def __init__(
        self,
        *,
        data_dir: str | Path,
        token_file: str | Path | None = DEFAULT_TOKEN_FILE,
        gateway_base_url: str = DEFAULT_GATEWAY_BASE,
        ui_html_path: str | Path | None = None,
        gateway_client: SteerGatewayClient | None = None,
        media_cache: MediaCache | None = None,
        max_cache_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.ui_html_path = Path(ui_html_path) if ui_html_path else None

        self.gateway = gateway_client or SteerGatewayClient(
            base_url=gateway_base_url,
            token_file=token_file,
        )
        self.media_cache = media_cache or MediaCache(
            self.data_dir / "media_cache",
            max_bytes=max_cache_bytes,
            base_url=f"{self.gateway.base_url}/media",
            token_loader=self.gateway.get_token,
        )

        self.server = Server("hole-steer")
        self._tools = build_tool_definitions()
        self._register_handlers()

    def load_ui_html(self) -> str:
        """Load UI HTML from HOLE_STEER_UI_HTML env, CLI flag, or dist/cockpit.html."""
        candidates: list[Path] = []
        env_path = os.environ.get("HOLE_STEER_UI_HTML", "").strip()
        if env_path:
            candidates.append(Path(env_path))
        if self.ui_html_path is not None:
            candidates.append(self.ui_html_path)
        candidates.append(PLUGIN_ROOT / "dist" / "cockpit.html")

        for candidate in candidates:
            if candidate.is_file():
                try:
                    html = candidate.read_text(encoding="utf-8")
                    if html.strip():
                        return html
                except OSError:
                    continue
        return PLACEHOLDER_HTML

    def _register_handlers(self) -> None:
        @self.server.list_resources()
        async def handle_list_resources() -> list[types.Resource]:
            return [
                types.Resource(
                    uri=UI_RESOURCE_URI,
                    name="Hole.fm Live Steerer",
                    description="Interactive SEP-1865 visual steering cockpit for hole.fm.",
                    mimeType=UI_MIME_TYPE,
                    _meta=UI_RESOURCE_META,
                )
            ]

        @self.server.read_resource()
        async def handle_read_resource(uri: Any) -> list[ReadResourceContents]:
            uri_str = str(uri)
            if uri_str != UI_RESOURCE_URI:
                raise ValueError(f"Unknown resource URI: {uri_str}")
            return [
                ReadResourceContents(
                    content=self.load_ui_html(),
                    mime_type=UI_MIME_TYPE,
                    meta=UI_RESOURCE_META,
                )
            ]

        @self.server.list_tools()
        async def handle_list_tools() -> list[types.Tool]:
            return self._tools

        @self.server.call_tool(validate_input=False)
        async def handle_call_tool(name: str, arguments: dict[str, Any] | None) -> types.CallToolResult:
            args = dict(arguments or {})
            return await self.dispatch_tool(name, args)

    @staticmethod
    def _entrypoint_result(
        summary: str,
        workspace: str,
        initial_args: dict[str, Any],
        data: dict[str, Any],
    ) -> types.CallToolResult:
        structured = _compact_entrypoint_data(
            {
                "workspace": workspace,
                "initial_args": initial_args,
                "data": data,
            }
        )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=summary)],
            structuredContent=structured,
            isError=False,
        )

    @staticmethod
    def _app_result(payload: dict[str, Any], summary_text: str | None = None, is_error: bool = False) -> types.CallToolResult:
        text = summary_text if summary_text is not None else json.dumps(payload, ensure_ascii=False)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)],
            structuredContent=payload,
            isError=is_error,
        )

    async def dispatch_tool(self, name: str, args: dict[str, Any]) -> types.CallToolResult:
        # ---- 6 Model-Facing Entrypoint Tools ----
        if name == "steer_birdseye":
            model = str(args.get("model") or "M1")
            tab = str(args.get("tab") or "map")
            initial_args = {"model": model, "tab": tab}

            birdseye = await self.gateway.proxy_get(
                "/api/birdseye/v2/birdseye-full",
                {"model": model},
            )
            n_stations = len(birdseye.get("stations", [])) if isinstance(birdseye, dict) else 0
            n_decisions = len(birdseye.get("decisions", [])) if isinstance(birdseye, dict) else 0
            tg_tot = (
                (birdseye.get("telegram_funnel") or {}).get("totals")
                if isinstance(birdseye, dict) and isinstance(birdseye.get("telegram_funnel"), dict)
                else None
            )
            tg_note = ""
            if isinstance(tg_tot, dict):
                tg_note = (
                    f" TG funnel (7d): {tg_tot.get('clicks', 0)} clicks -> "
                    f"+{tg_tot.get('joins', 0)} joins ({tg_tot.get('current_subscribers', 0)} subs) -> "
                    f"{tg_tot.get('dm_fans', 0)} TG DMs -> "
                    f"${int(round(float(tg_tot.get('ppv_revenue_usd') or 0)))} PPV "
                    f"(30d ${int(round(float(tg_tot.get('ppv_revenue_30d_usd') or 0)))} / {tg_tot.get('ppv_buyers_30d', 0)}b)."
                )
            summary = (
                f"Opened Bird's-Eye & Tests ({model}, tab={tab}): "
                f"{n_stations} stations, {n_decisions} open CEO decisions.{tg_note}"
            )
            return self._entrypoint_result(
                summary,
                "birdseye",
                initial_args,
                birdseye if isinstance(birdseye, dict) else {"data": birdseye},
            )

        if name == "steer_persona_visits":
            model = str(args.get("model") or "M1")
            tab = str(args.get("tab") or "outfits")
            scope = str(args.get("scope") or "all")
            creator = str(args.get("creator") or "")
            q = str(args.get("q") or "")
            initial_args = {"model": model, "tab": tab, "scope": scope, "creator": creator, "q": q}

            frames_task = self.gateway.proxy_get(
                "/api/birdseye/v2/market-frames",
                {
                    "model": model,
                    "mode": "hair" if tab == "hair" else "outfit",
                    "scope": scope,
                    "creator": creator,
                    "q": q,
                    "dedup": "1",
                    "diverse": "1",
                    "limit": 24,
                    "offset": 0,
                },
            )
            cues_task = self.gateway.proxy_get("/api/birdseye/v2/usr-cues", {"model": model})
            frames, cues = await asyncio.gather(frames_task, cues_task)

            n_items = len(frames.get("items", [])) if isinstance(frames, dict) else 0
            n_creators = frames.get("unique_creators_total", 0) if isinstance(frames, dict) else 0
            n_cues = len(cues.get("cues", [])) if isinstance(cues, dict) else 0
            summary = (
                f"Opened Persona Visits ({model}, tab={tab}, scope={scope}): "
                f"{n_items} frames loaded across {n_creators} models, {n_cues} US cues."
            )
            return self._entrypoint_result(
                summary,
                "persona_visits",
                initial_args,
                {"frames": frames, "cues": cues},
            )

        if name == "steer_profile_grid":
            model = str(args.get("model") or "M1")
            account = str(args.get("account") or "")
            tab = str(args.get("tab") or "grid")
            initial_args = {"model": model, "account": account, "tab": tab}

            grid_task = self.gateway.proxy_get(
                "/api/birdseye/v2/profile-grid",
                {"model": model, "account": account},
            )
            carousels_task = self.gateway.proxy_get(
                "/api/birdseye/v2/carousels",
                {"model": model},
            )
            profile_grid, carousels = await asyncio.gather(grid_task, carousels_task)

            active = (profile_grid.get("active_account") or account or model) if isinstance(profile_grid, dict) else model
            n_grid = len(profile_grid.get("grid_items", [])) if isinstance(profile_grid, dict) else 0
            n_drafts = len(profile_grid.get("draft_carousels", [])) if isinstance(profile_grid, dict) else 0
            summary = (
                f"Opened IG Profile Grid ({active}, tab={tab}): "
                f"{n_grid} grid items, {n_drafts} draft carousels ready to preview."
            )
            return self._entrypoint_result(
                summary,
                "profile_grid",
                initial_args,
                {"profile_grid": profile_grid, "carousels": carousels},
            )

        if name == "steer_bridge_page":
            page_id = str(args.get("page_id") or "scarlett-isz-rose")
            model = str(args.get("model") or "").strip()
            initial_args: dict[str, Any] = {"page_id": page_id}
            if model:
                initial_args["model"] = model

            cfg_task = self.gateway.bridge_get("config")
            stats_task = self.gateway.bridge_get("stats")
            funnel_task = self.gateway.proxy_get(
                "/api/birdseye/v2/telegram-funnel",
                {"model": model} if model else None,
            )
            bridge_config, bridge_stats, telegram_funnel = await asyncio.gather(
                cfg_task, stats_task, funnel_task
            )

            pages = bridge_config.get("pages", []) if isinstance(bridge_config, dict) else []
            n_pages = len(pages) if isinstance(pages, (list, dict)) else 0
            rev = bridge_config.get("revision", "?") if isinstance(bridge_config, dict) else "?"
            summary = (
                f"Opened Bridge Link Editor (page_id={page_id}): "
                f"{n_pages} pages loaded (rev {rev}) with 7d Telegram funnel KPIs."
            )
            return self._entrypoint_result(
                summary,
                "bridge_page",
                initial_args,
                {
                    "bridge_config": bridge_config,
                    "bridge_stats": bridge_stats,
                    "telegram_funnel": telegram_funnel,
                },
            )

        if name == "steer_model_birth":
            model = str(args.get("model") or "M2")
            slot = str(args.get("slot") or "face")
            initial_args = {"model": model, "slot": slot}

            studio_task = self.gateway.proxy_get(
                "/api/birdseye/v2/studio/state",
                {"model": model, "slot": slot},
            )
            inspo_task = self.gateway.proxy_get(
                "/api/birdseye/v2/market-frames",
                {
                    "model": model,
                    "mode": "birth",
                    "scope": "all",
                    "dedup": "1",
                    "diverse": "1",
                    "limit": 24,
                    "offset": 0,
                },
            )
            studio, inspirations = await asyncio.gather(studio_task, inspo_task)
            locked_slots = ["face", "body"] if model.upper() == "M1" else []
            n_inspo = len(inspirations.get("items", [])) if isinstance(inspirations, dict) else 0
            summary = (
                f"Opened Model Birth Studio ({model}, slot={slot}): "
                f"{n_inspo} inspirations loaded"
                + (" (live M1 face/body locked)." if locked_slots else ".")
            )
            return self._entrypoint_result(
                summary,
                "model_birth",
                initial_args,
                {
                    "studio": studio,
                    "inspirations": inspirations,
                    "locked_slots": locked_slots,
                },
            )

        if name == "steer_stage_a":
            model = str(args.get("model") or "M1")
            tab = str(args.get("tab") or "stage_a")
            initial_args = {"model": model, "tab": tab}

            stagea_task = self.gateway.proxy_get(
                "/api/birdseye/v2/stagea-visual",
                {"model": model},
            )
            ab_task = self.gateway.proxy_get(
                "/api/birdseye/v2/ab-campaigns",
                {"model": model},
            )
            stagea_visual, ab_campaigns = await asyncio.gather(stagea_task, ab_task)
            n_ab = len(ab_campaigns.get("campaigns", [])) if isinstance(ab_campaigns, dict) else 0
            summary = f"Opened Stage A & A/B Lab ({model}, tab={tab}): {n_ab} A/B campaigns loaded."
            return self._entrypoint_result(
                summary,
                "stage_a",
                initial_args,
                {
                    "stagea_visual": stagea_visual,
                    "ab_campaigns": ab_campaigns,
                },
            )

        # ---- 16 App-Only Interactive Tools ----
        if name == "app_fetch_media_batch":
            items = args.get("items") or []
            if not isinstance(items, list):
                return self._app_result(
                    {"items": {}, "cached": 0, "fetched": 0, "errors": {"_batch": "items must be a list"}},
                    summary_text="Invalid items list",
                    is_error=True,
                )
            result = await self.media_cache.fetch_batch(items)
            summary = (
                f"Media batch: {len(result['items'])} ok "
                f"({result['cached']} cached, {result['fetched']} fetched, {len(result['errors'])} errors)."
            )
            return self._app_result(result, summary_text=summary)

        if name == "app_query_frames":
            query = {
                "model": str(args.get("model") or "M1"),
                "mode": str(args.get("mode") or "outfit"),
                "scope": str(args.get("scope") or "all"),
                "creator": str(args.get("creator") or ""),
                "persona": str(args.get("persona") or ""),
                "dedup": _bool_flag(args.get("dedup"), default=True),
                "diverse": _bool_flag(args.get("diverse"), default=True),
                "q": str(args.get("q") or ""),
                "limit": int(args.get("limit") or 24),
                "offset": int(args.get("offset") or 0),
            }
            res = await self.gateway.proxy_get("/api/birdseye/v2/market-frames", query)
            return self._app_result(res)

        if name == "app_pick_outfit":
            payload = {"model": str(args.get("model") or "M1"), **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/outfit/pick", payload)
            return self._app_result(res)

        if name == "app_studio_state":
            model = str(args.get("model") or "M1")
            slot = str(args.get("slot") or "hair")
            res = await self.gateway.proxy_get(
                "/api/birdseye/v2/studio/state",
                {"model": model, "slot": slot},
            )
            return self._app_result(res)

        if name == "app_studio_generate":
            model = str(args.get("model") or "M2")
            slot = str(args.get("slot") or "hair")
            lock_err = _check_live_model_lock(model, slot)
            if lock_err:
                return self._app_result({"ok": False, "error": lock_err}, summary_text=lock_err, is_error=True)
            payload = {"model": model, "slot": slot, **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/studio/generate", payload)
            return self._app_result(res)

        if name == "app_studio_save":
            model = str(args.get("model") or "M2")
            slot = str(args.get("slot") or "hair")
            lock_err = _check_live_model_lock(model, slot)
            if lock_err:
                return self._app_result({"ok": False, "error": lock_err}, summary_text=lock_err, is_error=True)
            payload = {"model": model, "slot": slot, **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/studio/save", payload)
            return self._app_result(res)

        if name == "app_get_usr_cues":
            model = str(args.get("model") or "M1")
            res = await self.gateway.proxy_get("/api/birdseye/v2/usr-cues", {"model": model})
            return self._app_result(res)

        if name == "app_get_profile_grid":
            model = str(args.get("model") or "M1")
            account = str(args.get("account") or "")
            res = await self.gateway.proxy_get(
                "/api/birdseye/v2/profile-grid",
                {"model": model, "account": account},
            )
            return self._app_result(res)

        if name == "app_save_profile_bio":
            payload = {"model": str(args.get("model") or "M1"), **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/profile-bio/save", payload)
            return self._app_result(res)

        if name == "app_save_highlights":
            payload = {"model": str(args.get("model") or "M1"), **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/highlights/save", payload)
            return self._app_result(res)

        if name == "app_get_carousels":
            model = str(args.get("model") or "M1")
            market = args.get("market")
            market_query = {
                "model": model,
                "scope": str(args.get("scope") or "all"),
                "persona": str(args.get("persona") or ""),
                "q": str(args.get("q") or ""),
                "dedup": _bool_flag(args.get("dedup"), default=True),
                "limit": int(args.get("limit") or 48),
                "offset": int(args.get("offset") or 0),
            }
            if str(market).lower() == "both":
                queued, mkt = await asyncio.gather(
                    self.gateway.proxy_get("/api/birdseye/v2/carousels", {"model": model}),
                    self.gateway.proxy_get("/api/birdseye/v2/carousels/market", market_query),
                )
                return self._app_result({"ok": True, "queued": queued, "market": mkt})
            if market in (True, "1", "true", "yes"):
                res = await self.gateway.proxy_get("/api/birdseye/v2/carousels/market", market_query)
            else:
                res = await self.gateway.proxy_get("/api/birdseye/v2/carousels", {"model": model})
            return self._app_result(res)

        if name == "app_carousel_action":
            payload = {"model": str(args.get("model") or "M1"), **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/carousels/action", payload)
            return self._app_result(res)

        if name == "app_get_bridge_config":
            if args.get("include_stats"):
                cfg, stats = await asyncio.gather(
                    self.gateway.bridge_get("config"),
                    self.gateway.bridge_get("stats"),
                )
                merged = dict(cfg) if isinstance(cfg, dict) else {"config": cfg}
                merged["stats"] = stats
                return self._app_result(merged)
            res = await self.gateway.bridge_get("config")
            return self._app_result(res)

        if name == "app_save_bridge_page":
            res = await self.gateway.bridge_post("save", args)
            return self._app_result(res)

        if name == "app_stagea_action":
            model = str(args.get("model") or "M1")
            action = str(args.get("action") or "").strip().lower()
            if action in ("", "get", "visual", "stagea_visual"):
                res = await self.gateway.proxy_get("/api/birdseye/v2/stagea-visual", {"model": model})
            elif action in ("telegram_funnel", "funnel"):
                res = await self.gateway.proxy_get("/api/birdseye/v2/telegram-funnel", {"model": model})
            elif action == "stagea_v1":
                res = await self.gateway.proxy_get("/api/stagea/v1", {"model": model})
            else:
                payload = {"model": model, **args}
                res = await self.gateway.proxy_post("/api/birdseye/v2/stagea-override", payload)
            return self._app_result(res)

        if name == "app_ab_campaign_save":
            model = str(args.get("model") or "M1")
            action = str(args.get("action") or "").strip().lower()
            if action in ("", "list", "get"):
                res = await self.gateway.proxy_get("/api/birdseye/v2/ab-campaigns", {"model": model})
            else:
                payload = {"model": model, **args}
                res = await self.gateway.proxy_post("/api/birdseye/v2/ab-campaigns", payload)
            return self._app_result(res)

        if name == "app_get_market_personas":
            model = str(args.get("model") or "M1")
            persona = str(args.get("persona") or "")
            res = await self.gateway.proxy_get("/api/birdseye/v2/personas", {"model": model, "persona": persona})
            return self._app_result(res)

        if name == "app_set_model_persona":
            payload = {"model": str(args.get("model") or "M2"), **args}
            res = await self.gateway.proxy_post("/api/birdseye/v2/personas/set", payload)
            return self._app_result(res)

        return self._app_result(
            {"ok": False, "error": f"Unknown tool: {name}"},
            summary_text=f"Unknown tool: {name}",
            is_error=True,
        )

    async def run_stdio(self) -> None:
        init_options = InitializationOptions(
            server_name="hole-steer",
            server_version="1.0.0",
            capabilities=self.server.get_capabilities(
                notification_options=NotificationOptions(),
                experimental_capabilities={},
            ),
        )
        try:
            async with stdio_server() as (read_stream, write_stream):
                await self.server.run(read_stream, write_stream, init_options)
        finally:
            await self.media_cache.close()
            await self.gateway.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hole.fm Live Steerer MCP App Server (SEP-1865)")
    parser.add_argument(
        "--data-dir",
        default=str(Path.home() / ".holefm" / "hole-steer-data"),
        help="Persistent plugin data directory (stores media_cache/)",
    )
    parser.add_argument(
        "--token-file",
        default=DEFAULT_TOKEN_FILE,
        help="Path to CEO Bearer token file (cos.token)",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("HOLE_STEER_GATEWAY_URL", DEFAULT_GATEWAY_BASE),
        help="Base URL for CEO-only steering gateway",
    )
    parser.add_argument(
        "--ui-html",
        default=None,
        help="Optional override path for cockpit.html",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    ns = parse_args(argv)
    app_server = HoleSteerAppServer(
        data_dir=ns.data_dir,
        token_file=ns.token_file,
        gateway_base_url=ns.base_url,
        ui_html_path=ns.ui_html,
    )
    asyncio.run(app_server.run_stdio())


if __name__ == "__main__":
    main()
