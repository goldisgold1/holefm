"""Owner notifications from the Marketing dashboard (owner 2026-10-14: "hole.fm marketing can send notifications on the
phone app or the PC"). Marketing has no push service of its own: it hands each message to HoleAI (same VPS, same
login), whose Web Push reaches every phone or PC where the owner turned hole.fm notifications on. Each message is a
short title and line plus a dashboard link; never secrets or chat text.

Configured with two keys in this repo's .env on the VPS: HOLEAI_PUSH_URL (HoleAI's local internal endpoint) and
HOLEAI_PUSH_TOKEN (the shared secret HoleAI checks). Without them, push() only logs and returns False."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

DASHBOARD = "https://dashboard.holeacquisition.com/"


def push(title: str, body: str, url: str = DASHBOARD, tag: str | None = None, log=print) -> bool:
    endpoint = (C.key("HOLEAI_PUSH_URL") or "").strip()
    token = (C.key("HOLEAI_PUSH_TOKEN") or "").strip()
    if not endpoint or not token:
        log(f"notify (not configured): {title} · {body}")
        return False
    data = json.dumps({"title": title[:80], "body": body[:180], "url": url, "tag": tag}).encode()
    req = urllib.request.Request(endpoint, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "X-Internal-Token": token,
                                          **({"X-Holeai-Tenant": C.key("HOLEAI_TENANT")} if C.key("HOLEAI_TENANT") else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError) as exc:
        log(f"notify failed: {str(exc)[:120]}")
        return False
