"""Marketing instances for HoleAI agency accounts (one agency manages many creators; renamed from "creator accounts" 2026-10-14) (owner 2026-10-14: "add my other creator his own account for chatting,
marketing and generation"). Runs as root on the VPS every 2 minutes (hfm-provision.timer) and on demand:

    sudo /srv/hfm/venv/bin/python /home/admin/reels-expert/tools/tenants/provision.py [--dry-run]

For every agency account in HoleAI (/opt/holeai/data/tenants.json) it keeps one Marketing instance in /srv/hfm/tenants/<id>:
- code: an allowlisted copy of this repo (core/*.py, dashboard UI, clients, prompts, schemas, methods), re-synced each run;
  never the owner's data (state, research, competitors, outputs, uploads), secrets, .env or local config;
- data: its own state/, a clean config.json (no owner handles, accounts, VPS login, AdsPower profiles or PC sync), its own
  .env (its HoleAI workspace id + a key derived for that workspace only) and its own port;
- runs as the unprivileged user hfm (no access to /home/admin) with the hfm-marketing@<id> service and its hourly
  hfm-read-sync@<id> timer; a code change restarts it;
- HoleAI learns where it is from /opt/holeai/data/marketing-instances.json (server/front.ts → marketingUpstream).
A switched-off account's instance is stopped (its data stays). Nothing here prints a key."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path("/home/admin/reels-expert")
BASE = Path("/srv/hfm")
TENANTS = BASE / "tenants"
VENV = BASE / "venv"
PORTS = BASE / "ports.json"
HOLEAI_DATA = Path("/opt/holeai/data")
REGISTRY = HOLEAI_DATA / "tenants.json"
MAP = HOLEAI_DATA / "marketing-instances.json"
HOLEAI_ENV = Path("/opt/holeai/app/.env")
USER = "hfm"
PORT_RANGE = range(8771, 8900)
DRY = "--dry-run" in sys.argv
CODE_DIRS = ["dashboard/assets", "clients", "prompts", "schemas", "methods"]
CODE_FILES = ["dashboard/app.py", "dashboard/index.html", "clusters/index.html", "whiteboard/index.html"]
# lights3-1202 C-LH44: data files the owner's own timers write INSIDE a code dir: never copied (the owner's data), and their change is
# not a code change (livemap.json is rewritten every few minutes and restarted the agency instance every 2 minutes).
GENERATED = {"dashboard/assets": ["hole/livemap.json", "hole/run_schedule.json"]}
EMPTY_DIRS = ["state", "core/state", "core/research", "core/competitors", "outputs", "uploads", "tmp", "logs", "cache", "work"]

UNITS = {
    "hfm-marketing@.service": """[Unit]
Description=hole.fm Marketing for agency account %i
After=network.target
[Service]
User=hfm
Group=hfm
WorkingDirectory=/srv/hfm/tenants/%i
EnvironmentFile=/srv/hfm/tenants/%i/instance.env
ExecStart=/srv/hfm/venv/bin/python -m dashboard.app
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/srv/hfm/tenants/%i
[Install]
WantedBy=multi-user.target
""",
    "hfm-read-sync@.service": """[Unit]
Description=hole.fm Marketing %i: poll Zernio for test Reels until 72 hours (core/read_sync.py)
After=network-online.target
[Service]
Type=oneshot
User=hfm
Group=hfm
WorkingDirectory=/srv/hfm/tenants/%i
EnvironmentFile=/srv/hfm/tenants/%i/instance.env
ExecStart=/srv/hfm/venv/bin/python -m core.read_sync
TimeoutStartSec=900
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/srv/hfm/tenants/%i
""",
    "hfm-read-sync@.timer": """[Unit]
Description=Hourly Zernio poll for agency account %i
[Timer]
OnCalendar=hourly
RandomizedDelaySec=300
Persistent=true
[Install]
WantedBy=timers.target
""",
    "hfm-provision.service": """[Unit]
Description=hole.fm: keep one Marketing instance per HoleAI agency account (tools/tenants/provision.py)
[Service]
Type=oneshot
ExecStart=/srv/hfm/venv/bin/python /home/admin/reels-expert/tools/tenants/provision.py
""",
    "hfm-provision.path": """[Unit]
Description=Build Marketing the moment a HoleAI agency account is created or switched (watches tenants.json)
[Path]
PathChanged=/opt/holeai/data/tenants.json
Unit=hfm-provision.service
[Install]
WantedBy=multi-user.target
""",
    "hfm-provision.timer": """[Unit]
Description=Every 2 minutes: Marketing instances for new agency accounts and code updates
[Timer]
OnBootSec=60
OnUnitActiveSec=120
[Install]
WantedBy=timers.target
""",
}


def run(cmd: list[str], check=True) -> subprocess.CompletedProcess:
    if DRY:
        print("DRY", " ".join(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def ensure_base() -> None:
    try:
        pwd.getpwnam(USER)
    except KeyError:
        run(["useradd", "--system", "--home-dir", str(BASE), "--no-create-home", "--shell", "/usr/sbin/nologin", USER])
    TENANTS.mkdir(parents=True, exist_ok=True)
    os.chmod(BASE, 0o755)
    os.chmod(TENANTS, 0o711)
    if not (VENV / "bin" / "python").exists():
        run(["cp", "-a", str(SRC / ".venv"), str(VENV)])
    changed = False
    for name, text in UNITS.items():
        p = Path("/etc/systemd/system") / name
        if not p.exists() or p.read_text() != text:
            if not DRY:
                p.write_text(text)
            changed = True
    if changed:
        run(["systemctl", "daemon-reload"])
        run(["systemctl", "enable", "--now", "hfm-provision.timer", "hfm-provision.path"], check=False)


def env_file(path: Path) -> dict:
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def main_dash_auth() -> dict:
    """Caddy sends the main instance's Basic credentials to every Marketing upstream: instances use the same pair."""
    r = subprocess.run(["systemctl", "show", "reels-dash", "-p", "Environment", "--value"], capture_output=True, text=True)
    env = dict(x.split("=", 1) for x in r.stdout.split() if "=" in x)
    return {k: env.get(k, "") for k in ("DASH_USER", "DASH_PASSWORD")}


def clean_config() -> dict:
    c = json.loads((SRC / "config.json").read_text(encoding="utf-8"))
    c.pop("vps", None)
    c["competitors"] = []
    c.setdefault("market", {})["our_handles"] = []
    c.setdefault("watchlist", {})["handles"] = []
    f = c.setdefault("funnels", {})
    f["profiles"] = []
    f["scheduler_enabled"] = False
    a = c.setdefault("adspower", {})
    a.update(api_base="", scan_profile="", profiles={})
    c.setdefault("sync", {}).update(auto_enabled=False, daemon_enabled=False)
    bl = c.setdefault("browser_lanes", {})
    bl.update(playwright_enabled=False, holeai_bridge_url="", chrome_profile_path="", instagram_cookie_file="")
    c.setdefault("dashboard", {})["public_origin"] = "https://dashboard.holeacquisition.com"
    c.setdefault("autopilot", {}).update(telegram_chat_id=None)
    c["_comment"] = "An agency account's own Marketing instance (tools/tenants/provision.py): no owner data or logins."
    # Last pass: nothing that names the owner's creator or accounts (reference photo paths, notes) leaves her config.
    owner_words = ("scarlett", "scatlett", "rosescatlett", "scarlettrose")

    def scrub(node):
        if isinstance(node, dict):
            return {k: scrub(v) for k, v in node.items()
                    if not (k.startswith("_") and isinstance(v, str) and any(w in v.lower() for w in owner_words))}
        if isinstance(node, list):
            return [scrub(v) for v in node]
        if isinstance(node, str) and any(w in node.lower() for w in owner_words):
            return ""
        return node
    return scrub(c)


def sync_code(dest: Path) -> bool:
    """Allowlisted code into the instance. True when anything changed."""
    out = []
    (dest / "core").mkdir(parents=True, exist_ok=True)
    r = run(["rsync", "-a", "--no-owner", "--no-group", "--delete", "--itemize-changes", "--include=*.py", "--exclude=*", f"{SRC}/core/", f"{dest}/core/"])
    out.append(r.stdout)
    for d in CODE_DIRS:
        if (SRC / d).exists():
            (dest / d).mkdir(parents=True, exist_ok=True)
            r = run(["rsync", "-a", "--no-owner", "--no-group", "--delete", "--itemize-changes", "--exclude=__pycache__",
                     *[f"--exclude=/{g}" for g in GENERATED.get(d, [])], f"{SRC}/{d}/", f"{dest}/{d}/"])
            out.append(r.stdout)
    for f in CODE_FILES:
        if not (SRC / f).exists():
            continue
        (dest / f).parent.mkdir(parents=True, exist_ok=True)
        r = run(["rsync", "-a", "--no-owner", "--no-group", "--itemize-changes", f"{SRC}/{f}", f"{dest}/{f}"])
        out.append(r.stdout)
    # core/ also holds the owner's data folders: the instance gets empty ones of its own (EMPTY_DIRS), never those.
    # lights3-1202 C-LH44: an itemized line starting with "." changes attributes only (a folder's time after an atomic rewrite of
    # an excluded data file): not a code change, no restart
    return any(ln.strip() and not ln.startswith(".") for x in out for ln in str(x or "").splitlines())


def provision(t: dict, ports: dict, shared: str, auth: dict) -> str | None:
    tid = t["id"]
    dest = TENANTS / tid
    new = not dest.exists()
    dest.mkdir(parents=True, exist_ok=True)
    changed = sync_code(dest)
    for d in EMPTY_DIRS:
        (dest / d).mkdir(parents=True, exist_ok=True)
    if not (dest / "config.json").exists() and not DRY:
        (dest / "config.json").write_text(json.dumps(clean_config(), indent=1, ensure_ascii=False), encoding="utf-8")
    port = ports.get(tid)
    if not port:
        used = set(ports.values())
        port = next(p for p in PORT_RANGE if p not in used)
        ports[tid] = port
    own_key = hmac.new(shared.encode(), f"tenant:{tid}".encode(), hashlib.sha256).hexdigest() if len(shared) >= 24 else ""
    env = env_file(dest / ".env")
    env.update({"HOLEAI_TENANT": tid, "HOLEAI_PUSH_URL": "http://127.0.0.1:8787/api/internal/marketing-push",
                "HOLEAI_STATS_URL": "http://127.0.0.1:8787/api/internal/marketing-stats", "HOLEAI_PUSH_TOKEN": own_key,
                "HFM_PUBLIC_URL": "https://dashboard.holeacquisition.com"})
    inst = {"DASH_PORT": str(port), "DASH_BIND": "127.0.0.1", **auth, "PYTHONUNBUFFERED": "1"}
    if not DRY:
        (dest / ".env").write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
        (dest / "instance.env").write_text("".join(f"{k}={v}\n" for k, v in inst.items()), encoding="utf-8")
        run(["chown", "-R", f"{USER}:{USER}", str(dest)])
        os.chmod(dest, 0o700)
        os.chmod(dest / ".env", 0o600)
        os.chmod(dest / "instance.env", 0o600)
    svc, timer = f"hfm-marketing@{tid}.service", f"hfm-read-sync@{tid}.timer"
    active = run(["systemctl", "is-active", svc], check=False).stdout.strip() == "active"
    if new or not active:
        run(["systemctl", "enable", "--now", svc, timer], check=False)
    elif changed:
        run(["systemctl", "restart", svc], check=False)
    ok = DRY or run(["systemctl", "is-active", svc], check=False).stdout.strip() in ("active", "activating")
    return f"127.0.0.1:{port}" if ok else None


def main() -> None:
    if os.geteuid() != 0 and not DRY:
        raise SystemExit("run as root (sudo)")
    ensure_base()
    tenants = json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.exists() else []
    ports = json.loads(PORTS.read_text()) if PORTS.exists() else {}
    shared = env_file(HOLEAI_ENV).get("MARKETING_PUSH_TOKEN", "")
    auth = main_dash_auth()
    up = {}
    for t in tenants:
        tid = str(t.get("id") or "")
        if not tid.isalnum():
            continue
        if t.get("disabled"):
            run(["systemctl", "disable", "--now", f"hfm-marketing@{tid}.service", f"hfm-read-sync@{tid}.timer"], check=False)
            continue
        try:
            addr = provision(t, ports, shared, auth)
        except Exception as exc:  # one account's trouble never blocks the others
            print(f"{tid}: {str(exc)[:200]}")
            addr = None
        if addr:
            up[tid] = addr
    if not DRY:
        PORTS.write_text(json.dumps(ports, indent=1))
        old = json.loads(MAP.read_text()) if MAP.exists() else None
        if old != up:
            tmp = MAP.with_suffix(".tmp")
            tmp.write_text(json.dumps(up, indent=1))
            shutil.chown(tmp, "holeai", "holeai")
            os.chmod(tmp, 0o640)
            os.replace(tmp, MAP)
    print(json.dumps({"instances": up}))


if __name__ == "__main__":
    main()
