"""Vincent's HUD <-> the HoleBot Chief of Staff, over the team relay sender "hud" (empire-hud-1117 Task 5b, gap B).

Vincent 2026-11-17: "fix the gaps" + "the notifications need to be instant and the reply is instant".

SEND   POST https://bot.holeacquisition.com/relay/claude/chief, Bearer = the hud key (/root/hud-relay.key, 0600, a copy of
       senders.hud in the HoleBot wake-bridge team-relay.json; never printed). The bridge tags it "Vincent (HUD)", lets it reach
       the COS only (hud_allow ["chief"]) and caps it at 60 a day. NOT the PC Claude "pc" key.
INBOX  the COS answers with `team-msg hud chief "..." --reply-to <id>` -> bridge /relay/hud/inbox (append). hole.fm reads it with
       GET /relay/hud/inbox (same hud key) into state/hud_inbox.json (mirror; the bridge file is the only source of truth).
       The bridge pokes POST /api/business-sync/notify right after each append (Bearer = the same hud key), so a COS answer
       reaches the HUD in about a second; a 30 s fallback read runs only while a HUD is waiting (core/game_wait.py).
UNPINNED. No secret is ever logged or returned."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import game_events as GE  # noqa: E402

KEY_FILE = Path(os.environ.get("HUD_RELAY_KEY_FILE") or "/root/hud-relay.key")
BASE = os.environ.get("HUD_RELAY_BASE") or "https://bot.holeacquisition.com"
MIRROR = GE.STATE / "hud_inbox.json"
SEND_TIMEOUT_S = 45      # the bridge may resend a busy-host 503 for up to 30 s before it answers
READ_TIMEOUT_S = 6
KEEP_ROWS = 50
_read_lock = threading.Lock()


class NoRoute(RuntimeError):
    pass


def _key() -> str:
    try:
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        k = ""
    if not k:
        raise NoRoute("the HUD relay key is not set up on hole.fm")
    return k


def key_ok(given: str) -> bool:
    """The bridge's notify poke carries the same hud key."""
    try:
        k = _key()
    except NoRoute:
        return False
    g = (given or "").replace("Bearer ", "", 1).strip()
    return bool(g) and hmac.compare_digest(hashlib.sha256(g.encode()).digest(), hashlib.sha256(k.encode()).digest())


def _http(method: str, url: str, key: str, body: dict | None, timeout: float) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    h = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def send(text: str, reply_to: str = "", dry_run: bool = False, http=None, to: str = "chief") -> tuple[int, dict]:
    """One message to a team bot (default the COS; game-chat-1118: any bot in the bridge's hud_allow). Raises on a transport
    failure (the caller marks the reply uncertain)."""
    if to not in GE.CHAT_BOTS:
        raise ValueError(f"not a chat bot: {to}")
    body = {"from": "vincent", "text": text, "reply_to": reply_to or "", "hop": 0}
    if dry_run:
        body["dry_run"] = True
    return (http or _http)("POST", f"{BASE}/relay/claude/{to}", _key(), body, SEND_TIMEOUT_S)


def mirror() -> dict:
    return GE._rd(MIRROR, {}) or {}


def read_inbox(http=None, wait_s: float = 0) -> list:
    """Pull the hud inbox from the bridge into the mirror; returns the NEW row ids. One reader at a time: the fallback reader
    gives up at once when another read runs; the notify poke waits for it (wait_s) so its new row is never skipped."""
    if not _read_lock.acquire(timeout=wait_s) if wait_s else not _read_lock.acquire(blocking=False):
        return []
    try:
        code, d = (http or _http)("GET", f"{BASE}/relay/hud/inbox", _key(), None, READ_TIMEOUT_S)
        if code != 200 or not isinstance(d.get("rows"), list):
            raise RuntimeError(f"hud inbox read failed: {code}")
        rows = [r for r in d["rows"] if isinstance(r, dict) and r.get("id")][-KEEP_ROWS:]
        old = {r.get("id") for r in mirror().get("rows") or []}
        new = [r["id"] for r in rows if r["id"] not in old]
        if not new and len(old) == len(rows):
            return []          # unchanged: the mirror is not rewritten (its mtime is a change signal for game_wait)
        GE.STATE.mkdir(parents=True, exist_ok=True)
        tmp = MIRROR.with_name(MIRROR.name + ".tmp")
        tmp.write_text(json.dumps({"rows": rows, "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, MIRROR)
        return new
    finally:
        _read_lock.release()
