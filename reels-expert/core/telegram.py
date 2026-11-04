"""
Telegram control surface (core/telegram.py) — the operator's phone remote for autopilot.

The configured Telegram bot is how the autonomous loop talks to the operator: it sends the daily
plan + staged reels and asks for approval via inline buttons, and reads the button taps back. Token is
read from TELEGRAM_BOT_TOKEN (.env, never committed). The operator's chat_id is captured the first time
they message the bot (capture_chat_id) and cached in state/telegram.json.

NOTHING here posts to Instagram/Fanvue — it only messages the operator. Approvals gate SPEND + staging,
never publishing (posting stays manual by operator rule).
"""
from __future__ import annotations
import json, os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import requests

ROOT = Path(__file__).resolve().parent.parent
TG_STATE = ROOT / "state" / "telegram.json"


def _token() -> str:
    t = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or (C.key("TELEGRAM_BOT_TOKEN") or "")
    if not t:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not set (.env)")
    return t


def _api(method: str, params: dict | None = None, files: dict | None = None, timeout: int = 40) -> dict:
    r = requests.post(f"https://api.telegram.org/bot{_token()}/{method}",
                      data=params or {}, files=files, timeout=timeout)
    try:
        return r.json()
    except Exception:
        return {"ok": False, "error": r.text[:200]}


def _load() -> dict:
    try:
        return json.loads(TG_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    TG_STATE.parent.mkdir(parents=True, exist_ok=True)
    TG_STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")


# ---------------- identity / chat_id ----------------
def me() -> dict:
    return _api("getMe").get("result", {})


def chat_ids() -> list:
    """ALL subscriber chat_ids (operator + girlfriend + …). Anyone who /starts the bot is added; daily
    plans broadcast to everyone. Falls back to the single legacy chat_id / config override."""
    d = _load()
    ids = list(d.get("chat_ids") or [])
    single = d.get("chat_id") or C.get("autopilot.telegram_chat_id")
    if single and single not in ids:
        ids.append(single)
    return ids


def add_chat_id(cid) -> list:
    """Add a subscriber (idempotent, multi-user — does NOT evict existing subscribers)."""
    d = _load()
    ids = set(d.get("chat_ids") or [])
    if d.get("chat_id"):
        ids.add(d["chat_id"])
    ids.add(cid)
    d["chat_ids"] = sorted(ids)
    d["chat_id"] = cid   # most-recent, kept for back-compat
    _save(d)
    return d["chat_ids"]


def set_chat_id(cid) -> int:   # back-compat alias -> add (never evicts)
    add_chat_id(cid)
    return cid


def chat_id() -> int | None:
    """Primary (first) subscriber — for single-target callers."""
    ids = chat_ids()
    return ids[0] if ids else None


def capture_chat_id() -> dict:
    """Find the operator's chat_id from recent messages to the bot. The operator must send the bot a
    message (e.g. /start) first. Caches the newest chat.id into state/telegram.json."""
    up = _api("getUpdates", {"limit": 10})
    ids = []
    for u in up.get("result", []):
        msg = u.get("message") or u.get("edited_message") or u.get("channel_post") or {}
        ch = msg.get("chat", {})
        if ch.get("id"):
            ids.append({"chat_id": ch["id"], "who": ch.get("username") or ch.get("first_name")})
    if ids:
        set_chat_id(ids[-1]["chat_id"])
    return {"ok": bool(ids), "captured": ids[-1] if ids else None, "seen": ids}


# ---------------- outbound ----------------
def buttons(*rows) -> list:
    """rows = ([label, data], [label, data]) → inline keyboard. Each arg is one row of (label,data) pairs."""
    return [[{"text": lbl, "callback_data": data} for lbl, data in row] for row in rows]


def _targets(cid) -> list:
    return [cid] if cid else chat_ids()


def _collapse(out: list) -> dict:
    if not out:
        return {"ok": False, "error": "no chat_id — someone must /start the bot"}
    return out[0] if len(out) == 1 else {"ok": all(r.get("ok") for r in out), "sent": len(out), "results": out}


def send_message(text: str, keyboard: list | None = None, cid=None) -> dict:
    out = []
    for t in _targets(cid):
        params = {"chat_id": t, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
        if keyboard:
            params["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
        out.append(_api("sendMessage", params))
    return _collapse(out)


def send_video(path_or_url: str, caption: str = "", keyboard: list | None = None, cid=None) -> dict:
    targets = _targets(cid)
    is_url = str(path_or_url).startswith("http")
    data = None if is_url else open(path_or_url, "rb").read()
    out = []
    for t in targets:
        params = {"chat_id": t, "caption": caption[:1024], "parse_mode": "HTML"}
        if keyboard:
            params["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
        if is_url:
            params["video"] = path_or_url
            out.append(_api("sendVideo", params))
        else:
            out.append(_api("sendVideo", params, files={"video": ("reel.mp4", data)}, timeout=180))
    return _collapse(out)


def send_photo(path_or_url: str, caption: str = "", cid=None) -> dict:
    targets = _targets(cid)
    is_url = str(path_or_url).startswith("http")
    data = None if is_url else open(path_or_url, "rb").read()
    out = []
    for t in targets:
        params = {"chat_id": t, "caption": caption[:1024], "parse_mode": "HTML"}
        if is_url:
            params["photo"] = path_or_url
            out.append(_api("sendPhoto", params))
        else:
            out.append(_api("sendPhoto", params, files={"photo": ("img.jpg", data)}, timeout=120))
    return _collapse(out)


def answer_callback(cb_id: str, text: str = "") -> dict:
    return _api("answerCallbackQuery", {"callback_query_id": cb_id, "text": text})


# ---------------- inbound (button taps) ----------------
def get_updates(offset=None, long_poll: int = 0) -> list:
    p = {"timeout": long_poll}
    if offset is not None:
        p["offset"] = offset
    return _api("getUpdates", p, timeout=long_poll + 15).get("result", [])


def poll_callbacks(handler, long_poll: int = 30, rounds: int | None = 1, on_start=None) -> int:
    """Long-poll for inline-button taps AND self-onboard. For each callback, call handler(data, cb). For
    any plain message, auto-capture the sender's chat_id (so the operator is onboarded just by messaging
    the bot) and, on /start, call on_start(msg). Persists the update offset. rounds=None = daemon."""
    d = _load(); off = d.get("update_offset")
    n, seen = 0, 0
    while rounds is None or n < rounds:
        # NORMAL long-poll timeouts must not kill the daemon (audit: reels-tg-poller crash-looped
        # NRestarts=203 on routine ReadTimeouts — a timeout just means "no updates this round").
        try:
            updates = get_updates(offset=off, long_poll=long_poll)
        except Exception:
            import time as _t
            _t.sleep(2)
            n += 1
            continue
        for u in updates:
            off = u["update_id"] + 1
            cb = u.get("callback_query")
            if cb:
                try:
                    handler(cb.get("data", ""), cb)
                finally:
                    answer_callback(cb["id"])
                    seen += 1
                continue
            msg = u.get("message") or u.get("edited_message") or {}
            ch = msg.get("chat", {})
            if ch.get("id"):
                first = not chat_id()
                set_chat_id(ch["id"])                      # auto-onboard on first contact
                if (msg.get("text") or "").strip().lower().startswith("/start") or first:
                    if on_start:
                        on_start(msg)
        d = _load(); d["update_offset"] = off; _save(d)
        n += 1
    return seen


if __name__ == "__main__":
    import sys as _s
    if len(_s.argv) > 1 and _s.argv[1] == "capture":
        print(capture_chat_id())
    elif len(_s.argv) > 1 and _s.argv[1] == "ping":
        print(send_message("✅ reels-expert autopilot connected."))
    else:
        print("bot:", me().get("username"), "| chat_id:", chat_id())
