"""hole.fm Marketing -> bridge link pages (linkpage/). The dashboard's Bridge links page edits the bridge
service's configuration, uploads images and reads click stats through the service's private admin API.

Connection (VPS .env or the environment; never config.json, never returned to the browser):
  BRIDGE_ADMIN_URL    default http://127.0.0.1:8788 (the bridge service on the same VPS)
  BRIDGE_ADMIN_TOKEN  the bridge's admin token (GET/PUT /api/config, /api/media)
  BRIDGE_STATS_TOKEN  the bridge's stats token (GET /api/stats)
The browser only talks to the dashboard (behind its own login); tokens stay server-side.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlencode

import config_loader as C

MEDIA_MAX = 8 * 1024 * 1024
_FILE = re.compile(r"^/(?:media/[a-f0-9]{32}\.(?:png|jpg|webp)|[A-Za-z0-9_.-]+\.(?:svg|png|jpg|jpeg|webp))$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _base() -> str:
    url = os.environ.get("BRIDGE_ADMIN_URL", "").strip() or str(C.get("bridge.admin_url", "") or "").strip()
    return (url or "http://127.0.0.1:8788").rstrip("/")


def _token(kind: str) -> str:
    return C.key("BRIDGE_STATS_TOKEN" if kind == "stats" else "BRIDGE_ADMIN_TOKEN").strip()


class BridgeError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _call(method: str, path: str, *, kind: str = "admin", body: bytes | None = None,
          content_type: str | None = None, timeout: float = 12.0) -> tuple[int, str, bytes]:
    token = _token(kind)
    if not token:
        raise BridgeError("The bridge service is not connected: set BRIDGE_ADMIN_TOKEN and BRIDGE_STATS_TOKEN.", 503)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(_base() + path, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", "") if error.headers else "", error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise BridgeError(f"The bridge service did not answer at {_base()} ({type(error).__name__}).") from error


def _json(status: int, raw: bytes) -> tuple[int, dict]:
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        payload = {"error": "The bridge service sent an unexpected response."}
        status = 502 if status < 400 else status
    return status, payload if isinstance(payload, dict) else {"data": payload}


def status() -> dict:
    """Non-secret connection summary for the editor."""
    configured = bool(_token("admin"))
    out = {"configured": configured, "stats": bool(_token("stats")), "admin_url": _base()}
    if not configured:
        return out
    try:
        code, _, raw = _call("GET", "/api/health", timeout=5)
        out["reachable"] = True
        out["healthy"] = code == 200
        out["health"] = _json(code, raw)[1]
    except BridgeError as error:
        out["reachable"] = False
        out["error"] = str(error)
    return out


def get_config() -> tuple[int, dict]:
    code, _, raw = _call("GET", "/api/config")
    return _json(code, raw)


def network_settings(body: dict | None = None, *, test: bool = False) -> tuple[int, dict]:
    """Private network-check settings; provider secrets are never returned by the bridge."""
    if test:
        code, _, raw = _call("POST", "/api/config/network", timeout=10)
    elif body is None:
        code, _, raw = _call("GET", "/api/config/network")
    else:
        if not isinstance(body, dict):
            raise BridgeError("Send valid network settings.", 400)
        code, _, raw = _call("PUT", "/api/config/network", body=json.dumps(body).encode(), content_type="application/json", timeout=10)
    return _json(code, raw)


_PAGES = {"at": 0.0, "data": None}


def pages_by_account(max_age: float = 60) -> dict:
    """Published bridge pages per Marketing account: {account_id: [{page_id, name, enabled, addresses, live}]}.
    "Published" = in the bridge's saved configuration; "live" = enabled with a public address (domain route).
    Empty when the bridge is not connected. Cached a minute; saving pages clears it."""
    import time
    if _PAGES["data"] is not None and time.time() - _PAGES["at"] < max_age:
        return _PAGES["data"]
    out: dict = {}
    try:
        if _token("admin"):
            code, cfg = get_config()
            if code == 200:
                routes = cfg.get("routes") or []
                for p in cfg.get("pages") or []:
                    aid = str(p.get("account_id") or "")
                    if not aid:
                        continue
                    addresses = [f"{r.get('host')}{'' if r.get('path') in (None, '', '/') else r.get('path')}" for r in routes
                                 if r.get("page_id") == p.get("id") and r.get("host") not in ("localhost", "127.0.0.1")]
                    out.setdefault(aid, []).append({"page_id": p.get("id"), "name": p.get("name"), "enabled": bool(p.get("enabled")),
                                                    "addresses": addresses, "live": bool(p.get("enabled") and addresses)})
    except Exception:
        out = {}
    _PAGES.update(at=time.time(), data=out)
    return out


_STATS: dict = {}


def account_stats(account_id: str, date_from: str, date_to: str, max_age: float = 300) -> dict | None:
    """One account's bridge activity for a date window (UTC days): visits, clicks, click_rate_pct, us_clicks,
    us_click_share_pct, countries. None when the bridge or its stats token is not set up or the account has no page.
    Cached five minutes per window."""
    import time
    key = (str(account_id), date_from, date_to)
    hit = _STATS.get(key)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    item = None
    try:
        if _token("stats") and account_id in pages_by_account():
            code, data = stats(date_from, date_to, account_id)
            if code == 200:
                rows = [a for a in data.get("accounts") or [] if str(a.get("account_id")) == str(account_id)]
                if rows:
                    visits = sum(int(a.get("visits") or 0) for a in rows)
                    clicks = sum(int(a.get("clicks") or 0) for a in rows)
                    us = sum(int(a.get("us_clicks") or 0) for a in rows)
                    countries: dict = {}
                    for a in rows:
                        for c in a.get("countries") or []:
                            k = c.get("country") or "XX"
                            row = countries.setdefault(k, {"country": k, "visits": 0, "clicks": 0})
                            row["visits"] += int(c.get("visits") or 0)
                            row["clicks"] += int(c.get("clicks") or 0)
                    item = {"visits": visits, "clicks": clicks, "us_clicks": us,
                            "click_rate_pct": round(clicks / visits * 100, 1) if visits else None,
                            "us_click_share_pct": round(us / clicks * 100, 1) if clicks else None,
                            "countries": sorted(countries.values(), key=lambda c: -c["clicks"])[:8],
                            "from": date_from, "to": date_to}
                else:
                    item = {"visits": 0, "clicks": 0, "us_clicks": 0, "click_rate_pct": None, "us_click_share_pct": None,
                            "countries": [], "from": date_from, "to": date_to}
    except Exception:
        item = None
    _STATS[key] = (time.time(), item)
    return item


def save_config(config: dict) -> tuple[int, dict]:
    """PUT with the revision the editor loaded; the bridge answers 409 when someone saved in between."""
    if not isinstance(config, dict) or not isinstance(config.get("revision"), int):
        raise BridgeError("Send the full configuration with its revision.", 400)
    body = json.dumps(config, ensure_ascii=False).encode("utf-8")
    if len(body) > 1024 * 1024:
        raise BridgeError("The configuration is larger than 1 MB.", 413)
    code, _, raw = _call("PUT", "/api/config", body=body, content_type="application/json")
    _PAGES["data"] = None  # a publish changes which accounts have a bio page
    return _json(code, raw)


def stats(date_from: str | None, date_to: str | None, account_id: str | None = None) -> tuple[int, dict]:
    query = {}
    for key, value in (("from", date_from), ("to", date_to)):
        if value:
            if not _DATE.match(value):
                raise BridgeError("Use YYYY-MM-DD dates.", 400)
            query[key] = value
    if account_id:
        query["account_id"] = account_id
    code, _, raw = _call("GET", "/api/stats" + ("?" + urlencode(query) if query else ""), kind="stats")
    return _json(code, raw)


def upload(data: bytes, content_type: str) -> tuple[int, dict]:
    if not data or len(data) > MEDIA_MAX:
        raise BridgeError("Upload an image of 8 MB or less.", 413)
    code, _, raw = _call("POST", "/api/media", body=data, content_type=content_type or "application/octet-stream", timeout=30)
    return _json(code, raw)


def file(path: str) -> tuple[int, str, bytes]:
    """An image for the editor preview: uploaded media through the admin API, or a public placeholder file."""
    if not _FILE.match(path or ""):
        raise BridgeError("Unknown image path.", 400)
    if path.startswith("/media/"):
        return _call("GET", "/api" + path)
    request = urllib.request.Request(_base() + path, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as error:
        return error.code, "", b""
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise BridgeError("The bridge service did not answer.") from error
