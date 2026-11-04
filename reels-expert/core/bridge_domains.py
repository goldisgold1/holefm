"""Owned domain connection for the authenticated Bridge editor.

Cloudflare credentials stay in a private server file. DNS, origin config and optional
Turnstile setup are separate from the editor's draft page configuration.
"""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

import config_loader as C
from bridge_admin import BridgeError

ROOT = Path(__file__).resolve().parents[1]
_lock = threading.RLock()


def hostname(value: str) -> str:
    try:
        host = str(value or "").strip().rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise BridgeError("Enter a valid domain name.", 400)
    if len(host) > 253 or len(host.split(".")) < 2 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")):
        raise BridgeError("Enter a domain without https://, a port or a path.", 400)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise BridgeError("Use a registered domain, not an IP address.", 400)
    if host == "holeacquisition.com" or host.endswith(".holeacquisition.com"):
        raise BridgeError("Use a separate creator domain.", 400)
    return host


def _credentials_file() -> Path:
    return Path(os.environ.get("BRIDGE_CLOUDFLARE_FILE", ROOT / "secrets/bridge_cloudflare.json"))


def _domains_file() -> Path:
    return Path(os.environ.get("BRIDGE_DOMAINS_FILE", ROOT / "state/bridge_domains.json"))


def _read(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else default
    except (OSError, ValueError):
        raise BridgeError("The domain settings file could not be read.", 503)


def _write(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temporary, path)


def _credentials() -> dict:
    return _read(_credentials_file(), {"token": C.key("BRIDGE_CLOUDFLARE_TOKEN"), "account_id": C.key("BRIDGE_CLOUDFLARE_ACCOUNT_ID")})


def _cloudflare_error(path: str, status: int, body) -> BridgeError:
    # Provider messages can echo request values. Return only our own explanations
    # and numeric codes, including when Cloudflare reports failure in HTTP 200.
    errors = body.get("errors", []) if isinstance(body, dict) else []
    errors = errors if isinstance(errors, list) else []
    codes = ", ".join(str(e.get("code", "")) for e in errors[:8]
        if isinstance(e, dict) and re.fullmatch(r"\d{1,10}", str(e.get("code", ""))))
    detail = " (HTTP " + str(status) + ("; code " + codes if codes else "") + ")"
    if path == "/user/tokens/verify":
        return BridgeError("Cloudflare did not accept the token during verification" + detail + ". "
            "Paste one complete user API token from My Profile > API Tokens, without Bearer or a curl command. "
            "Check that it is active and that any token IP restrictions allow this server. "
            "This failure happens before domain or DNS permissions are checked.", 502)
    if "/dns_records" in path:
        operation, permission = "accessing DNS records", "Zone > DNS > Edit"
    elif "/settings/" in path:
        operation, permission = "configuring HTTPS or geolocation", "Zone > Zone Settings > Edit"
    elif "/challenges/widgets" in path:
        operation, permission = "setting up Human Check", "Account > Turnstile > Edit on a user API token"
    else:
        operation, permission = "accessing your domains", "Zone > Zone > Edit"
    return BridgeError("Cloudflare rejected the request while " + operation + detail + ". "
        "Check the token's " + permission + " permission and resource scope.", 502)


def _cf(method: str, path: str, data: dict | None = None, credentials: dict | None = None):
    credentials = credentials if credentials is not None else _credentials()
    token = credentials.get("token", "")
    if not token:
        raise BridgeError("Connect your Cloudflare account first.", 503)
    request = urllib.request.Request("https://api.cloudflare.com/client/v4" + path,
        data=json.dumps(data).encode() if data is not None else None, method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read())
        except (ValueError, OSError):
            body = {}
        raise _cloudflare_error(path, error.code, body) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise BridgeError("Cloudflare did not return a usable response. Try again.", 502) from None
    if not isinstance(body, dict):
        raise BridgeError("Cloudflare did not return a usable response. Try again.", 502)
    if not body.get("success"):
        raise _cloudflare_error(path, 200, body)
    return body.get("result")


def _origin() -> str:
    value = C.key("BRIDGE_ORIGIN_IP") or str(C.get("vps.host", ""))
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        raise BridgeError("The server's bridge origin IP is not configured.", 503)


def _bridge_env() -> Path:
    return Path(os.environ.get("BRIDGE_PRODUCTION_ENV", ROOT / "linkpage/.env.production.local"))


def _turnstile_ready() -> bool:
    path = _bridge_env()
    if not path.exists():
        return False
    values = dict(line.split("=", 1) for line in path.read_text().splitlines() if line and not line.startswith("#") and "=" in line)
    return bool(values.get("TURNSTILE_SITE_KEY") and values.get("TURNSTILE_SECRET_KEY"))


def settings() -> dict:
    credentials = _credentials()
    return {"configured": bool(credentials.get("token")), "account_id": credentials.get("account_id", ""),
            "origin_ip": _origin(), "automatic_server": C.key("BRIDGE_DOMAIN_AUTO") == "true",
            "turnstile_ready": _turnstile_ready(), "domains": list(_read(_domains_file(), {"domains": {}}).get("domains", {}).values())}


def save_connection(token: str, account_id: str = "") -> dict:
    token, account_id = str(token or "").strip(), str(account_id or "").strip()
    if token.startswith("cfat_"):
        raise BridgeError("This is an account API token. Automatic Human Check requires a user API token. "
            "Create one under My Profile > API Tokens and add all four permissions to that same token.", 400)
    if token.startswith("cfk_"):
        raise BridgeError("This is a Global API Key. Create a user API token under My Profile > API Tokens.", 400)
    if re.fullmatch(r"[a-fA-F0-9]{32}", token):
        raise BridgeError("This looks like a token ID or account ID. Paste the complete token secret shown when you create the token.", 400)
    if not re.fullmatch(r"[^\s\r\n'\"]{16,512}", token):
        raise BridgeError("Paste one complete Cloudflare user API token, without Bearer, quotes or a curl command.", 400)
    if account_id and not re.fullmatch(r"[a-fA-F0-9]{32}", account_id):
        raise BridgeError("The Cloudflare account ID has 32 hexadecimal characters.", 400)
    previous = _credentials()
    value = {"token": token, "account_id": account_id}
    if previous.get("account_id") == account_id and previous.get("widget_sitekey"):
        value["widget_sitekey"] = previous["widget_sitekey"]
    result = _cf("GET", "/user/tokens/verify", credentials=value)
    if not isinstance(result, dict) or result.get("status") != "active":
        raise BridgeError("This Cloudflare token is not active.", 400)
    with _lock:
        _write(_credentials_file(), value)
    return settings()


def _find_zone(host: str, zone_name: str = "") -> dict:
    candidates = [zone_name] if zone_name else [".".join(host.split(".")[i:]) for i in range(len(host.split(".")) - 1)]
    for candidate in candidates:
        zones = _cf("GET", "/zones?" + urllib.parse.urlencode({"name": candidate})) or []
        if zones:
            return zones[0]
    credentials = _credentials()
    if not credentials.get("account_id"):
        raise BridgeError("Add your Cloudflare account ID to create a new domain zone. Existing zones work without it.", 400)
    name = zone_name or host
    if host != name and not host.endswith("." + name):
        raise BridgeError("The hostname must belong to the registered domain.", 400)
    return _cf("POST", "/zones", {"name": name, "account": {"id": credentials["account_id"]}, "type": "full"})


def _dns(zone: dict, host: str, replace_existing: bool) -> None:
    origin = _origin()
    records = _cf("GET", "/zones/" + zone["id"] + "/dns_records?" + urllib.parse.urlencode({"name": host, "per_page": 100})) or []
    web = [r for r in records if r.get("type") in {"A", "AAAA", "CNAME"} and r.get("name", host).lower() == host]
    conflicting = [r for r in web if r.get("type") != "A" or r.get("content") != origin]
    if conflicting and not replace_existing:
        raise BridgeError("This hostname already has website DNS records. Enable ‘Replace existing website records’ to point it to this server. Email records are kept.", 409)
    value = {"type": "A", "name": host, "content": origin, "ttl": 1, "proxied": True}
    primary = next((r for r in web if r.get("type") in {"A", "CNAME"}), None)
    if primary:
        _cf("PUT", "/zones/" + zone["id"] + "/dns_records/" + primary["id"], value)
    else:
        _cf("POST", "/zones/" + zone["id"] + "/dns_records", value)
    for record in web:
        if primary and record["id"] == primary["id"]:
            continue
        _cf("DELETE", "/zones/" + zone["id"] + "/dns_records/" + record["id"])
    _cf("PATCH", "/zones/" + zone["id"] + "/settings/ssl", {"value": "strict"})
    _cf("PATCH", "/zones/" + zone["id"] + "/settings/ip_geolocation", {"value": "on"})


def _cloudflare_ranges() -> list[str]:
    # The public website's /ips-v4 and /ips-v6 can reject server downloads.
    # Cloudflare publishes the same current ranges through its public API.
    request = urllib.request.Request("https://api.cloudflare.com/client/v4/ips",
        headers={"Accept": "application/json", "User-Agent": "bridge-links/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = json.load(response)
        result = body.get("result") if isinstance(body, dict) and body.get("success") is True else None
        if not isinstance(result, dict):
            raise ValueError("Invalid IP response")
        ranges = []
        for family in (4, 6):
            values = result.get("ipv" + str(family) + "_cidrs")
            if not isinstance(values, list) or not values:
                raise ValueError("Missing IP family")
            for value in values:
                if not isinstance(value, str) or "/" not in value:
                    raise ValueError("Invalid network range")
                network = ipaddress.ip_network(value)
                if network.version != family or network.prefixlen == 0:
                    raise ValueError("Invalid network range")
                ranges.append(str(network))
        return list(dict.fromkeys(ranges))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
        raise BridgeError("Cloudflare's current IP ranges could not be retrieved. The server configuration was kept unchanged; reconnect to retry.", 502) from None


def _install_caddy(host: str):
    main = Path(os.environ.get("BRIDGE_CADDY_FILE", "/etc/caddy/Caddyfile"))
    directory = Path(os.environ.get("BRIDGE_CADDY_DIR", "/etc/caddy/bridge-links"))
    port = int(C.key("BRIDGE_SERVICE_PORT") or 8788)
    if not 1024 <= port <= 65535 or not main.exists():
        raise BridgeError("The bridge server configuration is unavailable.", 503)
    ranges = _cloudflare_ranges()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (host + ".caddy")
    previous = target.read_text() if target.exists() else None
    original = main.read_text()
    include = "import " + str(directory) + "/*.caddy"
    block = f'''{host} {{
    header X-Robots-Tag "noindex, nofollow, noarchive"
    @private path /api/config* /api/stats* /api/media*
    @cloudflare remote_ip {' '.join(ranges)}
    route {{
        respond @private 404
        handle @cloudflare {{
            reverse_proxy 127.0.0.1:{port} {{
                header_up X-Bridge-Proxy caddy
                header_up X-Bridge-Country {{http.request.header.CF-IPCountry}}
                header_up X-Bridge-IP {{http.request.header.CF-Connecting-IP}}
            }}
        }}
        handle {{
            respond "Page unavailable" 403
        }}
    }}
}}
'''
    target.write_text(block)
    if include not in original.splitlines():
        main.write_text(original.rstrip() + "\n\n# Managed creator bridge domains\n" + include + "\n")
    try:
        checked = subprocess.run(["caddy", "validate", "--config", str(main), "--adapter", "caddyfile"], capture_output=True, timeout=20)
        if checked.returncode:
            raise BridgeError("The domain's server configuration did not validate.", 502)
        loaded = subprocess.run(["systemctl", "reload", "caddy"], capture_output=True, timeout=20)
        if loaded.returncode:
            raise BridgeError("The web server could not load this domain.", 502)
    except Exception:
        main.write_text(original)
        if previous is None:
            target.unlink(missing_ok=True)
        else:
            target.write_text(previous)
        raise


def _tls_ready(host: str) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=2) as sock:
            with ssl.create_default_context().wrap_socket(sock, server_hostname=host):
                return True
    except (OSError, ssl.SSLError):
        return False


def _save_turnstile_keys(site_key: str, secret_key: str):
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{10,512}", str(v or "")) for v in [site_key, secret_key]):
        raise BridgeError("Enter the Turnstile site key and secret key.", 400)
    path = _bridge_env()
    if not path.exists():
        raise BridgeError("The bridge service's private environment is not installed yet.", 503)
    values = {"TURNSTILE_SITE_KEY": site_key, "TURNSTILE_SECRET_KEY": secret_key}
    lines = [line for line in path.read_text().splitlines() if line.split("=", 1)[0] not in values]
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_text("\n".join(lines + [k + "=" + v for k, v in values.items()]) + "\n")
    os.chmod(temporary, path.stat().st_mode & 0o777)
    if hasattr(os, "chown"):
        os.chown(temporary, path.stat().st_uid, path.stat().st_gid)
    os.replace(temporary, path)
    result = subprocess.run(["systemctl", "restart", "bridge-linkpage"], capture_output=True, timeout=25)
    if result.returncode:
        raise BridgeError("The keys were saved but the bridge service did not restart.", 502)


def save_turnstile(site_key: str, secret_key: str) -> dict:
    if C.key("BRIDGE_DOMAIN_AUTO") != "true":
        raise BridgeError("Automatic server setup is not enabled on this dashboard.", 503)
    with _lock:
        _save_turnstile_keys(site_key, secret_key)
    return settings()


def _ensure_widget(host: str) -> bool:
    credentials = _credentials()
    account = credentials.get("account_id")
    if not account:
        return _turnstile_ready()
    domains = list(_read(_domains_file(), {"domains": {}}).get("domains", {}))
    domains = list(dict.fromkeys(domains + [host]))
    if len(domains) > 10:
        return False
    path = "/accounts/" + account + "/challenges/widgets"
    value = {"name": "Creator bridge links", "domains": domains, "mode": "managed"}
    if credentials.get("widget_sitekey"):
        result = _cf("PUT", path + "/" + credentials["widget_sitekey"], value)
    else:
        result = _cf("POST", path, value)
    _save_turnstile_keys(result["sitekey"], result["secret"])
    credentials["widget_sitekey"] = result["sitekey"]
    _write(_credentials_file(), credentials)
    return True


def connect_domain(data: dict) -> dict:
    if C.key("BRIDGE_DOMAIN_AUTO") != "true":
        raise BridgeError("Automatic domain setup is not enabled on this dashboard server.", 503)
    host = hostname(data.get("hostname", ""))
    zone_name = hostname(data["zone_name"]) if data.get("zone_name") else ""
    with _lock:
        zone = _find_zone(host, zone_name)
        if host != zone["name"] and not host.endswith("." + zone["name"]):
            raise BridgeError("This hostname does not belong to the selected Cloudflare zone.", 400)
        _dns(zone, host, data.get("replace_existing") is True)
        item = {"hostname": host, "zone_id": zone["id"], "zone_name": zone["name"], "zone_status": zone.get("status", "pending"),
                "nameservers": zone.get("name_servers", []), "dns_configured": True, "server_configured": False, "tls_ready": False,
                "turnstile_ready": False, "status": "pending", "error": ""}
        try:
            _install_caddy(host)
            item["server_configured"] = True
            item["tls_ready"] = _tls_ready(host)
        except BridgeError as error:
            item["error"] = "DNS is configured. " + str(error)
        except Exception:
            item["error"] = "DNS is configured, but the web server setup did not complete. Reconnect to retry."
        try:
            item["turnstile_ready"] = _ensure_widget(host)
        except (BridgeError, KeyError, OSError, subprocess.SubprocessError):
            item["turnstile_ready"] = False
        item["status"] = "ready" if zone.get("status") == "active" and item["tls_ready"] and item["server_configured"] else "nameservers" if zone.get("status") != "active" else "certificate"
        state = _read(_domains_file(), {"domains": {}})
        state.setdefault("domains", {})[host] = item
        _write(_domains_file(), state)
        return item


def check_domain(value: str) -> dict:
    host = hostname(value)
    with _lock:
        state = _read(_domains_file(), {"domains": {}})
        item = state.get("domains", {}).get(host)
        if not item:
            raise BridgeError("Connect this domain first.", 404)
        zone = _cf("GET", "/zones/" + item["zone_id"])
        records = _cf("GET", "/zones/" + item["zone_id"] + "/dns_records?" + urllib.parse.urlencode({"name": host})) or []
        item["dns_configured"] = any(r.get("type") == "A" and r.get("content") == _origin() and r.get("proxied") is True for r in records)
        item["zone_status"] = zone.get("status", "pending")
        item["nameservers"] = zone.get("name_servers", [])
        item["tls_ready"] = _tls_ready(host)
        item["turnstile_ready"] = _turnstile_ready()
        item["status"] = "ready" if item["zone_status"] == "active" and item["tls_ready"] and item["server_configured"] and item["dns_configured"] else "nameservers" if item["zone_status"] != "active" else "certificate"
        if item["status"] == "ready":
            item["error"] = ""
        _write(_domains_file(), state)
        return item
