"""
Onboarding readiness engine. The /onboard command drives this to walk a new operator through:
tools -> API keys -> machine paths -> browser sessions -> ready.

Run standalone for a status snapshot:  python onboard/onboard.py
Individual checks are importable so /onboard can validate one thing at a time as the user
provides it (e.g. validate a key the moment it's pasted).
"""
from __future__ import annotations
import os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients"))


def _mark(ok):  # tri-state: True/False/None(warn)
    return {True: "OK", False: "MISSING", None: "WARN"}[ok]


# ---------- 1. tools ----------
def check_tools() -> list[dict]:
    out = []
    out.append({"name": "python", "ok": sys.version_info >= (3, 8),
                "detail": sys.version.split()[0]})
    ff = shutil.which("ffmpeg")
    out.append({"name": "ffmpeg", "ok": bool(ff), "detail": ff or "install: winget install Gyan.FFmpeg"})
    try:
        import requests  # noqa
        out.append({"name": "requests", "ok": True, "detail": "installed"})
    except Exception:
        out.append({"name": "requests", "ok": False, "detail": "pip install -r clients/requirements.txt"})
    try:
        import identity_qc as QC
        b = QC._load_backend()[0]
        out.append({"name": "face-embedding (identity QC)", "ok": b or None,
                    "detail": b or "optional: pip install insightface onnxruntime  (else vision-only)"})
    except Exception as e:
        out.append({"name": "face-embedding", "ok": None, "detail": str(e)})
    return out


# ---------- 2. API keys ----------
def validate_gemini(key: str) -> tuple[bool, str]:
    import requests
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         headers={"x-goog-api-key": key}, timeout=20)
        if r.ok:
            n = len(r.json().get("models", []))
            has = any(m.get("name", "").endswith("gemini-3.1-pro-preview") for m in r.json().get("models", []))
            return True, f"valid ({n} models; 3.1-pro-preview={'yes' if has else 'no'})"
        return False, f"HTTP {r.status_code}"
    except Exception as e:
        return False, str(e)


def validate_wavespeed(key: str) -> tuple[bool, str]:
    import requests
    try:
        r = requests.get("https://api.wavespeed.ai/api/v3/balance",
                         headers={"Authorization": f"Bearer {key}"}, timeout=20)
        if r.ok:
            return True, f"valid (balance ${r.json().get('data',{}).get('balance')})"
        return False, f"HTTP {r.status_code}"
    except Exception as e:
        return False, str(e)


def write_env(updates: dict):
    """Merge keys into .env without clobbering others. Never prints values."""
    envp = ROOT / ".env"
    lines = envp.read_text(encoding="utf-8").splitlines() if envp.exists() else []
    keys = {l.split("=", 1)[0]: i for i, l in enumerate(lines) if "=" in l and not l.startswith("#")}
    for k, v in updates.items():
        if k in keys:
            lines[keys[k]] = f"{k}={v}"
        else:
            lines.append(f"{k}={v}")
    envp.write_text("\n".join(lines) + "\n", encoding="utf-8")


def check_keys() -> list[dict]:
    import config_loader as C
    out = []
    for name, validator in [("WAVESPEED_API_KEY", validate_wavespeed), ("GEMINI_API_KEY", validate_gemini)]:
        k = C.key(name)
        if not k:
            out.append({"name": name, "ok": False, "detail": "not set — get it during /onboard"})
        else:
            ok, detail = validator(k)
            out.append({"name": name, "ok": ok, "detail": detail})
    return out


# ---------- 3. machine paths ----------
def check_paths() -> list[dict]:
    import config_loader as C
    out = []
    for key_name in ["model_identity_set", "avatar_library", "holeai_automation_root"]:
        val = C.get(f"assets.{key_name}", "")
        placeholder = (not val) or str(val).startswith("TODO")
        exists = (not placeholder) and Path(val).exists()
        out.append({"name": f"assets.{key_name}", "ok": exists if not placeholder else False,
                    "detail": ("set in local.config.json" if placeholder else (val if exists else f"path missing: {val}"))})
    return out


# ---------- 4. browser sessions ----------
def check_sessions() -> list[dict]:
    import config_loader as C
    out = []
    ig_cookie = C.get("browser_lanes.instagram_cookie_file", "")
    out.append({"name": "Instagram cookie (for /scan)", "ok": bool(ig_cookie) and Path(ig_cookie).exists() if ig_cookie else False,
                "detail": ig_cookie or "export IG cookies (Netscape txt), set browser_lanes.instagram_cookie_file"})
    bridge = C.get("browser_lanes.holeai_bridge_url", "")
    out.append({"name": "Hole AI bridge (Kling/AIO/GPT-web)", "ok": bool(bridge) or None,
                "detail": bridge or "optional: apply bridge/HOLE_AI_ADDITIONS.md + set holeai_bridge_url"})
    return out


# ---------- 5. the shared brain (VPS hub + two-way sync) ----------
def check_vps() -> list[dict]:
    """Can THIS machine reach the shared VPS brain? Needs the gitignored SSH key (travels with the folder
    copy) + connectivity. Without it there's no syncing data between the two of you."""
    import config_loader as C
    out = []
    vc = C.get("vps", {}) or {}
    out.append({"name": "vps configured", "ok": bool(vc.get("host")),
                "detail": f"{vc.get('name','?')} {vc.get('host','—')}" if vc.get("host") else "no vps block in config.json"})
    try:
        import vps as V
        kp = V.key_path()
        out.append({"name": "vps SSH key", "ok": bool(kp),
                    "detail": str(kp) if kp else "missing — copy secrets/ from the other PC (holds the key)"})
        if kp:
            r = V.run("echo ok", timeout=25)
            out.append({"name": "vps reachable", "ok": r.returncode == 0,
                        "detail": "connected" if r.returncode == 0 else (r.stderr or "unreachable")[:70]})
    except Exception as e:
        out.append({"name": "vps reachable", "ok": False, "detail": str(e)[:70]})
    return out


def check_machine() -> list[dict]:
    """Machine identity: who's on this box, is the daily scheduler off (only ONE machine or the VPS runs
    the cadence, else two dashboards fight over AdsPower), and the sync push scope (a 'market' machine
    reads the funnel/revenue stats but never writes them — those are owned by the operator + VPS)."""
    import config_loader as C
    out = []
    op = C.get("operator", "")
    out.append({"name": "operator (this machine)", "ok": bool(op) or None,
                "detail": op or "set operator in local.config.json (e.g. 'nate' / 'gf') for attribution"})
    sched = C.get("funnels.scheduler_enabled", True)
    out.append({"name": "daily scheduler", "ok": True,
                "detail": "ON (this machine owns the daily cadence)" if sched
                          else "OFF (VPS/other machine owns it — correct for a 2nd machine)"})
    scope = str(C.get("sync.push_scope", "full")).lower()
    out.append({"name": "sync push scope", "ok": True,
                "detail": "full (pushes everything incl. funnel/revenue stats)" if scope != "market"
                          else "market (reads stats, never writes them — stats owned by operator + VPS)"})
    return out


def set_machine(operator: str = "", scheduler_enabled: bool | None = None,
                push_scope: str | None = None) -> dict:
    """Write this machine's identity into local.config.json (gitignored, never shared/deployed).
    For the girlfriend's machine: operator='gf', scheduler_enabled=False, push_scope='market' — she then
    SEES all stats (full pull) but never UPDATES them (market push); the operator + VPS own the stats."""
    import json
    p = ROOT / "local.config.json"
    cfg = {}
    if p.exists():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    if operator:
        cfg["operator"] = operator
    if scheduler_enabled is not None:
        cfg.setdefault("funnels", {})["scheduler_enabled"] = bool(scheduler_enabled)
    if push_scope:
        cfg.setdefault("sync", {})["push_scope"] = push_scope
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return {"operator": cfg.get("operator"), "scheduler_enabled": cfg.get("funnels", {}).get("scheduler_enabled"),
            "push_scope": cfg.get("sync", {}).get("push_scope", "full")}


def first_sync(log=print) -> dict:
    """Pull the shared brain down and merge it into this machine (the first sync on a new PC)."""
    try:
        import sync as S
        return S.sync(pull_only=False, log=log)
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


# ---------- the autonomous sync daemon (constant shared-brain sync, no manual /sync) ----------
def _pythonw() -> str:
    """A no-console python to run the daemon invisibly. Prefer this project's venv, else the running
    interpreter's pythonw, else plain 'pythonw'."""
    cands = [ROOT / ".venv" / "Scripts" / "pythonw.exe",
             Path(sys.executable).with_name("pythonw.exe")]
    for c in cands:
        if c.exists():
            return str(c)
    return "pythonw"


def _startup_dir() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft/Windows/Start Menu/Programs/Startup"


def install_autostart() -> dict:
    """Make syncd start on login WITHOUT admin (schtasks is blocked): drop a hidden .vbs in the user's
    Startup folder that launches `pythonw -m core.syncd` from this project, no console window. Windows
    only; the VPS/Linux uses systemd instead."""
    if os.name != "nt":
        return {"ok": False, "detail": "autostart is Windows-only; on Linux use a systemd unit"}
    sd = _startup_dir()
    sd.mkdir(parents=True, exist_ok=True)
    vbs = sd / "reels-syncd.vbs"
    body = ('Set sh = CreateObject("WScript.Shell")\r\n'
            f'sh.CurrentDirectory = "{str(ROOT)}"\r\n'
            f'sh.Run "{_pythonw()} -m core.syncd", 0, False\r\n')
    vbs.write_text(body, encoding="utf-8")
    return {"ok": True, "detail": f"installed {vbs}", "path": str(vbs)}


def remove_autostart() -> dict:
    vbs = _startup_dir() / "reels-syncd.vbs"
    if vbs.exists():
        vbs.unlink()
        return {"ok": True, "detail": "removed"}
    return {"ok": True, "detail": "was not installed"}


def start_daemon_now() -> dict:
    """Launch the daemon immediately (detached) if it isn't already running — so constant sync begins
    now, not just after the next login. Single-instance is enforced by syncd's lockfile."""
    import subprocess
    sys.path.insert(0, str(ROOT / "core"))
    import syncd
    if syncd.already_running():
        return {"ok": True, "detail": f"already running (pid {syncd.already_running()})"}
    try:
        exe = _pythonw()
        flags = 0x08000000 if os.name == "nt" else 0            # CREATE_NO_WINDOW
        subprocess.Popen([exe, "-m", "core.syncd"], cwd=str(ROOT), creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "detail": "started"}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:120]}


def check_sync_daemon() -> list[dict]:
    """Is the constant-sync daemon running + set to auto-start on login?"""
    sys.path.insert(0, str(ROOT / "core"))
    out = []
    try:
        import syncd
        pid = syncd.already_running()
        out.append({"name": "sync daemon (constant)", "ok": bool(pid) or None,
                    "detail": f"running (pid {pid})" if pid else "not running — run onboard.start_daemon_now() or open the dashboard"})
    except Exception as e:
        out.append({"name": "sync daemon", "ok": False, "detail": str(e)[:70]})
    auto = (_startup_dir() / "reels-syncd.vbs").exists() if os.name == "nt" else False
    out.append({"name": "daemon autostart (on login)", "ok": True,
                "detail": "installed (always-on mode)" if auto
                          else "not installed — dashboard-only mode (operator's choice): sync runs while the dashboard is open"})
    return out


def readiness() -> dict:
    groups = {"tools": check_tools(), "keys": check_keys(), "paths": check_paths(),
              "sessions": check_sessions(), "vps": check_vps(), "machine": check_machine(),
              "sync_daemon": check_sync_daemon()}
    # v1 (API autopilot) needs: python, ffmpeg, requests, both keys, avatar_library. identity_set for QC.
    critical = (all(t["ok"] for t in groups["tools"] if t["name"] in ("python", "ffmpeg", "requests"))
                and all(k["ok"] for k in groups["keys"]))
    # syncing with the partner additionally needs the VPS reachable
    sync_ready = all(v["ok"] for v in groups["vps"] if v["name"] in ("vps configured", "vps SSH key", "vps reachable"))
    return {"groups": groups, "v1_ready": bool(critical), "sync_ready": bool(sync_ready)}


def print_report():
    r = readiness()
    for g, items in r["groups"].items():
        print(f"\n[{g.upper()}]")
        for it in items:
            print(f"  {_mark(it['ok']):8} {it['name']:34} {it['detail']}")
    print("\n==> v1 (API autopilot) ready:" , "YES" if r["v1_ready"] else "NO — fill MISSING above")
    print("==> data-sync with partner ready:", "YES" if r["sync_ready"] else "NO — see [VPS] above")


if __name__ == "__main__":
    print_report()
