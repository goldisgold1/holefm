"""Loopback gateway for a temporary Cloudflare Quick Tunnel bridge preview.

The existing Next build runs separately with private preview keys/state/analytics.
Published profile changes are copied into that state; production configuration is
never written. Only this gateway is exposed by the tunnel.
"""
from __future__ import annotations

from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = Path(os.environ.get("BRIDGE_PREVIEW_DIR", ROOT / "linkpage/state/public-preview"))
SOURCE = ROOT / "linkpage/state/pages.json"
_lock = threading.Lock()
_last = None


def preview_config(source: dict, host: str, trust_country: bool = False) -> dict:
    value = deepcopy(source)
    value["shared_domain"] = host
    value["routes"] = []
    for page in value["pages"]:
        page["account_id"] = "preview-" + page["id"]
        page["protection"]["human_check"] = True
        page["protection"]["crawler_blocking"] = True
        if not trust_country:
            # Quick Tunnels may not supply authenticated country information.
            # Keep CIDR filtering, but reserve country checks for the explicit
            # blocked scenario until a real Cloudflare zone supplies location.
            page["protection"]["geo"] = {"mode": "off", "countries": [], "unknown": "allow"}
            page["protection"]["ip_rules"]["strict_block_unknown_country"] = False
        for link in page.get("links", []):
            if link.get("destination_url") is None:
                link["destination_url"] = "https://" + host + "/__preview/done"
        value["routes"].append({"host": host, "path": "/" + page["id"], "page_id": page["id"]})
    first = next((p for p in value["pages"] if p["enabled"]), None)
    if first:
        value["routes"].append({"host": host, "path": "/", "page_id": first["id"]})
        for name, path in [("escape", "/__preview/escape"), ("direct", "/__preview/direct"), ("blocked", "/__preview/blocked")]:
            page = deepcopy(first)
            page["id"] = "preview-" + name
            page["account_id"] = page["id"]
            page["enabled"] = True
            page["deeplink"]["mode"] = name if name == "direct" else "immediate" if name == "escape" else "off"
            if name == "blocked":
                page["protection"]["geo"] = {"mode": "allow", "countries": ["AQ"], "unknown": "block"}
            value["pages"].append(page)
            value["routes"].append({"host": host, "path": path, "page_id": page["id"]})
    return value


def upstream_headers(incoming, host: str, trust_country: bool) -> dict:
    headers = {name: incoming[name] for name in ["Accept", "Accept-Language", "Content-Type", "Cookie", "Origin", "User-Agent", "Range", "If-None-Match"] if incoming.get(name)}
    ip = incoming.get("CF-Connecting-IP", "")
    try:
        ip = str(ipaddress.ip_address(ip))
    except ValueError:
        ip = ""
    code = incoming.get("CF-IPCountry", "XX").upper() if trust_country else "XX"
    headers.update({"Host": host, "X-Forwarded-Proto": "https", "X-Bridge-Proxy": "caddy",
                    "X-Bridge-IP": ip, "X-Bridge-Country": code if re.fullmatch(r"[A-Z]{2}|T1", code) else "XX"})
    return headers


def settings() -> dict:
    return json.loads((PREVIEW / "info.json").read_text())


def sync_config(host: str, trust_country: bool = False):
    global _last
    with _lock:
        raw = SOURCE.read_bytes()
        marker = (host, raw, trust_country)
        if _last == marker:
            return
        value = preview_config(json.loads(raw), host, trust_country)
        temporary = PREVIEW / "pages.json.tmp"
        temporary.write_text(json.dumps(value))
        os.chmod(temporary, 0o600)
        temporary.replace(PREVIEW / "pages.json")
        _last = marker


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Never log cookies, token bodies or request headers.

    def reply(self, status: int, body: bytes, kind="text/html; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            body = bytearray()
            while True:
                line = self.rfile.readline(1024)
                size = int(line.split(b";", 1)[0].strip(), 16)
                if size == 0:
                    for _ in range(20):
                        if self.rfile.readline(1024) == b"\r\n":
                            return bytes(body)
                    raise ValueError("Invalid trailers")
                if size < 0 or len(body) + size > 8192:
                    raise ValueError("Body too large")
                chunk = self.rfile.read(size)
                if len(chunk) != size or self.rfile.read(2) != b"\r\n":
                    raise ValueError("Invalid body")
                body.extend(chunk)
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 <= size <= 8192:
            raise ValueError("Body too large")
        return self.rfile.read(size)

    def handle_request(self):
        try:
            info = settings()
            host = info.get("host", "")
            if not host:
                return self.reply(503, b"Preview is starting.")
            if self.headers.get("Host", "").split(":")[0].lower() != host:
                return self.reply(404, b"Not found")
            path = urlsplit(self.path).path
            if self.command in {"GET", "HEAD"} and path == "/__preview/probe":
                body = {"received_country": self.headers.get("CF-IPCountry", ""),
                        "ip_is_test_spoof": self.headers.get("CF-Connecting-IP") == "192.0.2.10",
                        "ip_supplied": bool(self.headers.get("CF-Connecting-IP"))}
                return self.reply(200, json.dumps(body).encode(), "application/json")
            if self.command in {"GET", "HEAD"} and path == "/__preview/done":
                return self.reply(200, b"<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>Bridge test complete</title><main style='max-width:440px;margin:15vh auto;padding:24px;font:18px system-ui'><h1>Bridge test complete</h1><p>The protected button and redirect worked.</p><a href='/'>Return to preview</a></main>")
            if path == "/api" or path.startswith("/api/"):
                if path != "/api/verify":
                    return self.reply(404, b"Not found")
            if self.command not in {"GET", "HEAD", "POST"}:
                return self.reply(405, b"Method not allowed")
            sync_config(host, info.get("country_trusted") is True)
            headers = upstream_headers(self.headers, host, info.get("country_trusted") is True)
            if self.command == "GET" and "text/html" in self.headers.get("Accept", "") and not self.headers.get("Next-Router-Prefetch"):
                headers["X-Bridge-Count-Visit"] = "1"
                headers["X-Bridge-Request-Id"] = uuid4().hex
            body = self.read_body() if self.command == "POST" else None
            if body is not None:
                headers["Content-Length"] = str(len(body))
            connection = http.client.HTTPConnection("127.0.0.1", int(info.get("app_port", 8789)), timeout=20)
            try:
                connection.request(self.command, self.path, body=body, headers=headers)
                response = connection.getresponse()
                data = response.read()
                self.send_response(response.status)
                for name, value in response.getheaders():
                    if name.lower() not in {"connection", "transfer-encoding", "content-length"}:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
            finally:
                connection.close()
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            self.reply(503, b"The temporary preview is unavailable. Please try again.")

    do_GET = handle_request
    do_HEAD = handle_request
    do_POST = handle_request


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8791), Handler).serve_forever()
