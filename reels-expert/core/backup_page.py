"""Backup page for HoleBot (PC Claude 2026-11-10). Vincent: "expose thoss setting in the holebot apps so i can login with my
drive as backup cause i dont want when it expire i just call u up, i wanna see backup status in system as well".

Serves /api/backup/v1/{status,drive/start,drive/finish,drive/upload} to the HoleBot wake-bridge (/backup/ page), guarded by the
Review sync token (review_queue._authorized). Owner only: the bridge sends person=Vincent; anyone else is refused here too.

status         read-only: disk, server backups, PC copy, Google Drive copy of Reels, nightly job folder cleaning, open alerts.
drive/start    starts rclone's own Google sign-in on this server and returns the Google address to open (scope drive.file: the
               server only sees files it uploaded itself).
drive/finish   takes the address the browser lands on after "Allow" (http://127.0.0.1:53682/?state=..&code=..) and hands it to
               the waiting rclone, which stores the token in root's rclone.conf. The token never leaves this server.
drive/upload   starts the nightly upload now (holefm-drive-upload.service).
Nothing here deletes anything. State: /var/lib/holefm-drive/auth.json (pid + log path of the waiting sign-in)."""
from __future__ import annotations

import configparser
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

RCLONE = "/usr/bin/rclone"
CONF = Path(os.environ.get("BP_RCLONE_CONF") or "/root/.config/rclone/rclone.conf")
STATE = Path(os.environ.get("BP_STATE") or "/var/lib/holefm-drive")
HEALTH = Path(os.environ.get("BP_HEALTH") or "/var/lib/holefm-health/status.json")
BACKUPS = Path(os.environ.get("BP_BACKUPS") or "/var/backups/holefm")
JOBCLEAN_LOG = Path(os.environ.get("BP_JOBCLEAN") or "/var/lib/holefm-jobclean/log.jsonl")
REMOTE = "gdrive"
PORT = 53682
OWNER = "Vincent"
ALERT_IDS = ("backup:", "disk:", "drive:", "jobclean:")
LANDING = re.compile(r"^http://(127\.0\.0\.1|localhost):53682/\?[A-Za-z0-9_.~%&=+/\-:]{20,3000}$")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def connected() -> bool:
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(CONF)
    except configparser.Error:
        return False
    return cp.has_section(REMOTE) and bool(cp.get(REMOTE, "token", fallback="").strip())


def _iso(ts) -> str | None:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts))) if ts else None


def status() -> dict:
    now = time.time()
    h = _load(HEALTH, {})
    checks = h.get("checks") or {}
    age_min = round((now - float(h.get("checked_at") or 0)) / 60) if h.get("checked_at") else None
    alerts = [{"title": str(a.get("title") or "")[:140], "detail": str(a.get("detail") or "")[:240], "level": a.get("level") or "warning"}
              for a in h.get("alerts") or [] if str(a.get("id") or "").startswith(ALERT_IDS)]
    if age_min is None or age_min > 30:
        alerts.insert(0, {"title": "The server health check is not running", "detail": "backups and disk space are not being watched", "level": "critical"})
    files = []
    try:
        for f in sorted(BACKUPS.glob("holefm-*.tar.zst.gpg"), key=lambda x: x.stat().st_mtime, reverse=True):
            st = f.stat()
            files.append({"kind": "weekly" if "-weekly-" in f.name else "nightly", "at": _iso(st.st_mtime), "gb": round(st.st_size / 1e9, 1)})
    except OSError:
        pass
    try:
        sv = os.statvfs("/")
        disk = {"used_pct": round(100 * (1 - sv.f_bavail / sv.f_blocks), 1), "free_gb": round(sv.f_bavail * sv.f_frsize / 1e9, 1),
                "total_gb": round(sv.f_blocks * sv.f_frsize / 1e9)}
    except OSError:
        disk = {}
    du = _load(STATE / "uploaded.json", {})
    last = ([x for x in du.get("log") or [] if isinstance(x, dict)] or [{}])[-1]
    conn = connected()
    jc = None
    try:
        for line in JOBCLEAN_LOG.read_text().splitlines()[-40:]:
            x = json.loads(line)
            if "run" in x:
                jc = x["run"]
    except (OSError, ValueError):
        pass
    auth = _load(STATE / "auth.json", {})
    waiting = bool(auth.get("pid")) and _alive(auth.get("pid")) and now - float(auth.get("at") or 0) < 1500
    return {"v": 1, "at": _iso(now), "health_age_min": age_min, "alerts": alerts, "disk": disk,
            "server_backups": {"files": files[:12], "total_gb": round(sum(f["gb"] for f in files), 1), "keep": "3 nightly + 2 weekly, none older than 10 days",
                               "pc_copy_age_h": checks.get("pc_copy_age_h")},
            "drive": {"connected": conn, "signin_waiting": waiting and not conn, "reels_on_drive": len(du.get("files") or {}),
                      "last_run": last.get("at") if last.get("connected") is not False else None, "last_uploaded": last.get("uploaded"),
                      "last_failed": last.get("failed") if conn else None, "left": last.get("left_for_next_run") if conn else None,
                      "folder": "hole.fm Reels", "sees": "only the files this server uploaded itself",
                      "backups_on_drive": len(du.get("backups") or {}), "backup_skipped": ((last.get("backups") or {}).get("skipped_no_space") or [None])[0] if conn else None},
            "jobclean": jc}


def _alive(pid) -> bool:
    try:
        return "rclone" in Path(f"/proc/{int(pid)}/cmdline").read_bytes().decode("utf-8", "replace")
    except (OSError, ValueError, TypeError):
        return False


def _stop_waiting() -> None:
    """Stops a sign-in that is still waiting: the pid we started, or whatever rclone holds the sign-in port. Only rclone."""
    pids = {(_load(STATE / "auth.json", {}) or {}).get("pid")}
    try:
        out = subprocess.run(["ss", "-ltnpH", f"sport = :{PORT}"], capture_output=True, text=True, timeout=10).stdout
        pids |= {int(m) for m in re.findall(r"pid=(\d+)", out)}
    except Exception:  # noqa: BLE001
        pass
    for pid in pids:
        if pid and _alive(pid):
            try:
                os.kill(int(pid), 15)
            except OSError:
                pass
    time.sleep(0.6)


def drive_start() -> tuple[dict, int]:
    STATE.mkdir(parents=True, exist_ok=True)
    _stop_waiting()
    subprocess.run([RCLONE, "config", "delete", REMOTE], capture_output=True, timeout=20)   # a fresh sign-in replaces the old one
    log = STATE / "auth.log"
    with open(log, "w") as fh:
        p = subprocess.Popen(["timeout", "1500", RCLONE, "config", "create", REMOTE, "drive", "scope=drive.file", "config_is_local=true"],
                             stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
                             env={**os.environ, "BROWSER": "/bin/true", "DISPLAY": "", "HOME": "/root"})
    os.chmod(log, 0o600)
    link = None
    for _ in range(40):
        time.sleep(0.25)
        m = re.search(r"(http://127\.0\.0\.1:%d/auth\?state=[A-Za-z0-9_\-]+)" % PORT, log.read_text(errors="replace"))
        if m:
            link = m.group(1)
            break
    if not link:
        return {"error": "The sign-in could not start on the server. Try again in a minute."}, 502

    class _No(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    google = None
    try:
        urllib.request.build_opener(_No).open(link, timeout=10)
    except urllib.error.HTTPError as e:
        google = e.headers.get("Location")
    except Exception:  # noqa: BLE001
        google = None
    if not google or not google.startswith("https://accounts.google.com/"):
        return {"error": "The sign-in could not start on the server. Try again in a minute."}, 502
    (STATE / "auth.json").write_text(json.dumps({"pid": _rclone_pid(p.pid), "at": time.time()}))
    return {"ok": True, "url": google, "minutes": 25,
            "next": "Open the address, pick your Google account and press Allow. The browser then shows a page that cannot load: that is expected. Copy the whole address from the address bar and paste it here."}, 200


def _rclone_pid(parent: int) -> int:
    try:
        out = subprocess.run(["pgrep", "-P", str(parent), "rclone"], capture_output=True, text=True, timeout=5).stdout.split()
        return int(out[0]) if out else parent
    except Exception:  # noqa: BLE001
        return parent


def drive_finish(landing: str) -> tuple[dict, int]:
    landing = str(landing or "").strip()
    if not LANDING.match(landing) or "code=" not in landing or "state=" not in landing:
        return {"error": "That is not the address from the sign-in. It starts with http://127.0.0.1:53682/?state= ... Copy the whole address bar after you press Allow."}, 400
    try:
        urllib.request.urlopen(landing.replace("//localhost:", "//127.0.0.1:"), timeout=30).read(2000)
    except urllib.error.HTTPError as e:
        return {"error": f"Google refused the sign-in ({e.code}). Press Connect Google Drive and try again."}, 400
    except Exception:  # noqa: BLE001
        return {"error": "The sign-in is no longer waiting (it lasts 25 minutes). Press Connect Google Drive again."}, 409
    for _ in range(40):
        if connected():
            break
        time.sleep(0.25)
    if not connected():
        return {"error": "Google answered but no sign-in was saved. Press Connect Google Drive and try again."}, 502
    try:
        os.chmod(CONF, 0o600)
    except OSError:
        pass
    drive_upload()
    return {"ok": True, "message": "Google Drive is connected. The first upload has started."}, 200


def drive_upload() -> tuple[dict, int]:
    if not connected():
        return {"error": "Google Drive is not connected yet."}, 409
    r = subprocess.run(["systemctl", "start", "--no-block", "holefm-drive-upload.service"], capture_output=True, text=True, timeout=15)
    return ({"ok": True, "message": "Upload started. It shows here in a few minutes."}, 200) if r.returncode == 0 else ({"error": "The upload could not start."}, 502)


def http(method: str, path: str, query: dict | None, body: dict | None, auth_header: str) -> tuple[dict, int]:
    import review_queue as RQ
    if not RQ._authorized(auth_header):
        return {"error": "unauthorized"}, 401
    person = ((query or {}).get("person") or [""])[0] if method == "GET" else str((body or {}).get("person") or "")
    if person != OWNER:
        return {"error": "Only Vincent can open Backup."}, 403
    try:
        if method == "GET" and path == "/api/backup/v1/status":
            return status(), 200
        if method == "POST" and path == "/api/backup/v1/drive/start":
            return drive_start()
        if method == "POST" and path == "/api/backup/v1/drive/finish":
            return drive_finish((body or {}).get("landing"))
        if method == "POST" and path == "/api/backup/v1/drive/upload":
            return drive_upload()
    except Exception as e:  # noqa: BLE001
        return {"error": f"Backup page error: {type(e).__name__}"}, 500
    return {"error": "not_found"}, 404
