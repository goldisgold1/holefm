"""Local editor QA with the real dashboard bridge proxy and an isolated bridge service.

Run from the project root: python scripts/bridge_editor_preview.py
Only synthetic accounts/configuration are exposed; no production worker or live state is used.
The owned loopback servers and temporary state are removed on shutdown.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))


def main():
    node = shutil.which("node")
    if not node or not (ROOT / "linkpage/.next/BUILD_ID").exists():
        raise SystemExit("Install Node and run npm run build in linkpage/ first.")
    sandbox = Path(tempfile.mkdtemp(prefix="bridge-editor-")).resolve()
    assert sandbox.is_relative_to(Path(tempfile.gettempdir()).resolve()) and sandbox.name.startswith("bridge-editor-")
    config = json.loads((ROOT / "linkpage/config/pages.example.json").read_text(encoding="utf-8"))
    page = config["pages"][0]
    page.update(id="demo-one", account_id="preview-account-one", name="Demo creator", handle="demo.creator", bio="My links, all in one place.")
    page["protection"]["human_check"] = False
    page["links"] = [
        {"id": "updates", "title": "Latest updates", "image_path": None, "destination_url": "https://destination.invalid/updates", "visible": True, "adult": False},
        {"id": "members", "title": "Members page", "image_path": None, "destination_url": "https://destination.invalid/members", "visible": True, "adult": True},
    ]
    page["socials"] = [
        {"id": "instagram", "platform": "instagram", "url": "https://social.invalid/creator", "followers": 2400, "visible": True},
        {"id": "threads", "platform": "threads", "url": "https://social.invalid/threads", "followers": 180, "visible": True},
    ]
    second = json.loads(json.dumps(page))
    second.update(id="demo-two", account_id="preview-account-two", name="Second creator", handle="second.creator")
    second["style"].update(theme="dark", accent="#db2777")
    config["pages"] = [page, second]
    config["routes"] = [{"host": host, "path": "/" if p["id"] == "demo-one" else "/second", "page_id": p["id"]}
                        for p in config["pages"] for host in ("localhost", "127.0.0.1")]
    state_file = sandbox / "pages.json"
    state_file.write_text(json.dumps(config), encoding="utf-8")
    # One harmless PNG fixture for testing the real upload route.
    (sandbox / "upload.png").write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6kWQAAAAASUVORK5CYII="))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        bridge_port = sock.getsockname()[1]
    class NetworkFixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 2048)).decode()
            ip = parse_qs(body).get("ips", [""])[0]
            payload = json.dumps({"status": "ok", ip: {"detections": dict.fromkeys(("anonymous", "vpn", "proxy", "tor", "hosting", "scraper"), False)}}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), NetworkFixture)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    env = dict(os.environ, NODE_ENV="production", NEXT_TELEMETRY_DISABLED="1", BRIDGE_STATE_FILE=str(state_file),
               BRIDGE_DB_FILE=str(sandbox / "analytics.sqlite"), BRIDGE_MEDIA_DIR=str(sandbox / "media"),
               BRIDGE_TRUST_CADDY="false", BRIDGE_SESSION_SECRET=secrets.token_hex(32),
               BRIDGE_ADMIN_TOKEN=secrets.token_hex(32), BRIDGE_STATS_TOKEN=secrets.token_hex(32),
               BRIDGE_ADMIN_URL=f"http://127.0.0.1:{bridge_port}", TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="",
               BRIDGE_TEST_MODE="true", BRIDGE_NETWORK_TEST_ORIGIN=f"http://127.0.0.1:{provider.server_port}")
    for key, value in env.items():
        if key.startswith("BRIDGE_"):
            os.environ[key] = value
    os.environ.update(BRIDGE_CLOUDFLARE_FILE=str(sandbox / "cloudflare.json"), BRIDGE_DOMAINS_FILE=str(sandbox / "domains.json"),
                      BRIDGE_PRODUCTION_ENV=str(sandbox / "bridge.env"), BRIDGE_ORIGIN_IP="192.0.2.10", BRIDGE_DOMAIN_AUTO="false",
                      BRIDGE_CLOUDFLARE_TOKEN="", BRIDGE_CLOUDFLARE_ACCOUNT_ID="")
    bridge = subprocess.Popen([node, "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "--port", str(bridge_port)],
                              cwd=ROOT / "linkpage", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    server = None
    try:
        import bridge_admin as BA
        from dashboard.app import Handler

        for _ in range(100):
            if bridge.poll() is not None:
                raise RuntimeError("The isolated bridge server stopped.")
            try:
                if BA.get_config()[0] == 200:
                    break
            except BA.BridgeError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError("The isolated bridge server did not become ready.")
        seed = """import {countEvent,database} from './src/lib/analytics.ts';
const stamp=i=>{const value=new Date();value.setUTCHours(8+i%12,0,0,0);return value;};
const meta=i=>({source:i%4?'Instagram':'Facebook',device:i%4?'Mobile':'Desktop',browser:i%4?'Safari':'Chrome',url:process.env.BRIDGE_ADMIN_URL.replace('127.0.0.1',i%2?'localhost':'127.0.0.1')+'/'});
for(let i=0;i<24;i++)countEvent('visit','preview-account-one','demo-one',i<18?'US':'GB',undefined,stamp(i),undefined,meta(i));
for(let i=0;i<20;i++)countEvent('click','preview-account-one','demo-one',i<15?'US':'GB',undefined,stamp(i),i<12?'updates':'members',meta(i));
const old=new Date();old.setUTCDate(old.getUTCDate()-8);
database().prepare('INSERT INTO daily_counts VALUES (?,?,?,?,?,?,?)').run(old.toISOString().slice(0,10),'preview-account-one','demo-one','GB',8,4,old.toISOString());"""
        subprocess.run([node, "--input-type=module", "-e", seed], cwd=ROOT / "linkpage", env=env, check=True, capture_output=True)
        html = (ROOT / "dashboard/index.html").read_text(encoding="utf-8")
        html = re.sub(r"<script\b[^>]*>.*?</script\s*>", "", html, flags=re.S | re.I)
        boot = """<script>
window.tab=function(key){document.querySelectorAll('section').forEach(el=>el.classList.toggle('on',el.classList.contains(key)));};
window.toast=function(message){let el=document.getElementById('previewToast');if(!el){el=document.createElement('div');el.id='previewToast';el.setAttribute('role','status');el.style='position:fixed;bottom:20px;right:20px;background:#31363b;color:#fff;padding:14px 20px;border-radius:12px;z-index:1000;max-width:340px';document.body.append(el);}el.textContent=message;setTimeout(()=>el.remove(),4000);};
</script><script src='/assets/hole/hf-shell.js'></script><script src='/assets/hole/hf-bridge-countries.js'></script><script src='/assets/hole/hf-bridge-library.js'></script><script src='/assets/hole/hf-bridge-insights.js'></script><script src='/assets/hole/hf-bridge.js'></script><script>tab('bridge');</script>"""
        html = html.replace("</body>", boot + "</body>").encode()

        class PreviewHandler(Handler):
            # This server is loopback-only and exposes only synthetic editor data.
            def do_GET(self):
                u = urlparse(self.path)
                if u.path == "/":
                    self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html))); self.end_headers(); self.wfile.write(html)
                    return
                if u.path == "/api/accounts":
                    return self._json({"accounts": [
                        {"id": "preview-account-one", "label": "Demo account one", "ig_handle": "demo.creator"},
                        {"id": "preview-account-two", "label": "Demo account two", "ig_handle": "second.creator"}]})
                if u.path == "/api/bridge/status":
                    return self._json(dict(BA.status(), preview=True))
                if u.path.startswith("/api/bridge/"):
                    return self._bridge_get(u.path, parse_qs(u.query))
                if u.path == "/api/settings/img":
                    return self._file(ROOT / "linkpage/public/profile-placeholder.svg")
                if u.path.startswith("/assets/"):
                    file = (ROOT / "dashboard" / u.path.lstrip("/")).resolve()
                    if file.is_relative_to((ROOT / "dashboard/assets").resolve()) and file.is_file():
                        return self._file(file)
                if u.path == "/__preview/fixture":
                    return self._json({"upload": str(sandbox / "upload.png")})
                return self._json({"error": "Not part of the isolated editor preview"}, 404)

            def do_POST(self):
                u = urlparse(self.path)
                if u.path == "/api/bridge/media":
                    return self._bridge_upload()
                if u.path == "/api/bridge/config":
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                    try:
                        code, payload = BA.save_config(body.get("config"))
                        return self._json(payload, code)
                    except BA.BridgeError as error:
                        return self._json({"error": str(error)}, error.status)
                if u.path == "/api/bridge/network":
                    body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 2048)) or b"{}")
                    try:
                        code, payload = BA.network_settings(None if body.get("action") == "test" else body.get("settings", body), test=body.get("action") == "test")
                        return self._json(payload, code)
                    except BA.BridgeError as error:
                        return self._json({"error": str(error)}, error.status)
                if u.path == "/__preview/conflict":
                    _, latest = BA.get_config()
                    latest["pages"][1]["bio"] = "Saved by another synthetic editor."
                    code, payload = BA.save_config(latest)
                    return self._json({"revision": payload.get("revision")}, code)
                if u.path == "/__preview/reset":
                    _, latest = BA.get_config()
                    original = json.loads(json.dumps(config))
                    original["revision"] = latest["revision"]
                    code, payload = BA.save_config(original)
                    _, connection = BA.network_settings()
                    BA.network_settings({"revision": connection["revision"], "enabled": False, "fail_closed": True, "api_key": ""})
                    return self._json({"revision": payload.get("revision")}, code)
                if u.path == "/__preview/stop":
                    self._json({"ok": True})
                    threading.Thread(target=server.shutdown, daemon=True).start()
                    return
                return self._json({"error": "Not part of the isolated editor preview"}, 404)

        server = ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler)
        print(f"Local editor preview: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.server_close()
        provider.shutdown(); provider.server_close()
        bridge.terminate()
        try:
            bridge.wait(timeout=8)
        except subprocess.TimeoutExpired:
            bridge.kill(); bridge.wait()
        # Windows cleanup: validate the absolute target and reject reparse points before recursion.
        assert sandbox.is_relative_to(Path(tempfile.gettempdir()).resolve()) and sandbox.name.startswith("bridge-editor-") and not sandbox.is_symlink()
        shutil.rmtree(sandbox)


if __name__ == "__main__":
    main()
