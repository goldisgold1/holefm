"""Read-only verification for the deployed Reels Expert dashboard."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import vps


def main() -> None:
    authenticated_check = r'''
import base64
import json
import subprocess
import urllib.request

pid = subprocess.check_output(
    ["systemctl", "show", "-p", "MainPID", "--value", "reels-dash"],
    text=True,
).strip()
entries = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
environment = dict(entry.split(b"=", 1) for entry in entries if b"=" in entry)
user = environment.get(b"DASH_USER", b"reels")
password = environment[b"DASH_PASSWORD"]
token = base64.b64encode(user + b":" + password).decode()
for path in ("/", "/api/control", "/api/research/trends", "/api/carousel-ofm"):
    request = urllib.request.Request(
        "http://127.0.0.1:8765" + path,
        headers={"Authorization": "Basic " + token},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        body = response.read()
        if path.startswith("/api/"):
            json.loads(body)
        print("AUTH", path, response.status, len(body))
'''
    encoded_check = base64.b64encode(authenticated_check.encode()).decode()
    command = " && ".join(
        (
            "systemctl is-active reels-dash",
            "systemctl show -p ActiveEnterTimestamp reels-dash",
            "sha256sum /home/admin/reels-expert/dashboard/index.html /home/admin/reels-expert/dashboard/app.py",
            "curl -sS -o /dev/null -w 'HOME %{http_code} %{size_download}\\n' http://127.0.0.1:8765/",
            "python3 -c \"import sys; sys.path.insert(0, '/home/admin/reels-expert'); import dashboard.app, core.carousel_intelligence, core.trend_analysis, core.control_center; print('REMOTE_IMPORTS_OK')\"",
            f"python3 -c \"import base64;exec(base64.b64decode('{encoded_check}'))\"",
        )
    )
    result = vps.run(command, timeout=60)
    print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")
    if result.returncode:
        raise SystemExit(result.returncode)



if __name__ == "__main__":
    main()
