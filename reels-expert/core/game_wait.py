"""Instant HUD texts: a long poll for Self (empire-hud-1117; Vincent 2026-11-17: "the notifications need to be instant").

  GET /api/business-sync/wait?since=<cursor>&timeout=25   (Self-only token, like reply/seen)
    -> {cursor, changed:true}  as soon as `game` has something newer than <cursor> (text, event, objective, a reply/seen)
    -> {cursor, changed:false} at the timeout (1-25 s, default 25)
    -> 429 {error, retry_after:5} when 10 waiters are already open

CURSOR "<boot>.<n>": opaque, compare only for equality. "" / unknown boot / older n -> answered at once with changed:true.
       After changed:true, GET /api/business-sync for the data, then wait again with the new cursor. On 429 / 5xx / a network
       error, keep the 10 s business-sync poll and retry the wait after retry_after (with some jitter).

CHANGE COUNTER (in this process only; reels-dash is a ThreadingHTTPServer, daemon threads):
  bump()  game_reply (reply / seen), the hud notify poke (the bridge, after the COS answers), and the ticker below.
  ticker  one daemon thread, every 1 s: stat game_events.jsonl + game_replies.json + hud_inbox.json (cheap; catches the 5-min
          timer process and the other writers). Only while a waiter is open: every 10 s a fingerprint of the Decisions texts +
          the objective (both already cached), and every 30 s a fallback hud inbox read in case a poke was lost.
UNPINNED."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import game_events as GE  # noqa: E402

MAX_WAITERS = 10          # TARGET: Self desktop + phone + headroom; each holds one reels-dash thread
MAX_TIMEOUT_S = 25
TICK_S = 1.0
FINGERPRINT_EVERY_S = 10
FALLBACK_READ_EVERY_S = 30

BOOT = uuid.uuid4().hex[:8]
_cv = threading.Condition()
_n = 0
_waiters = 0
_ticker = None
_tick_lock = threading.Lock()


def cursor() -> str:
    return f"{BOOT}.{_n}"


def bump(reason: str = "") -> str:
    global _n
    with _cv:
        _n += 1
        _cv.notify_all()
        return cursor()


def _behind(since: str) -> bool:
    b, _, n = (since or "").partition(".")
    if b != BOOT:
        return True
    try:
        return int(n) < _n
    except ValueError:
        return True


def _files():
    return [GE.LOG, GE.REPLIES, GE.STATE / "hud_inbox.json"]


def _stat_sig() -> tuple:
    out = []
    for p in _files():
        try:
            s = p.stat()
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _fingerprint() -> str:
    tx, _ = GE.texts(sources={"texts_decisions": GE._src_texts_decisions()})
    obj = GE._objective_cached()
    raw = json.dumps([[t["id"], t.get("new")] for t in tx] + [obj], sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()


def _tick_loop(tick_s: float, fingerprint=None, fallback_read=None):
    sig, fp, last_fp, last_read = _stat_sig(), None, 0.0, time.monotonic()
    while True:
        time.sleep(tick_s)
        try:
            s = _stat_sig()
            if s != sig:
                sig = s
                bump("file")
            now = time.monotonic()
            if _waiters and now - last_fp >= FINGERPRINT_EVERY_S:
                last_fp = now
                f = (fingerprint or _fingerprint)()
                if fp is not None and f != fp:
                    bump("texts")
                fp = f
            if _waiters and fallback_read and now - last_read >= FALLBACK_READ_EVERY_S:
                last_read = now
                if fallback_read():
                    bump("hud")
        except Exception:  # noqa: BLE001  the ticker never dies on one bad read
            pass


def start(tick_s: float = TICK_S, fingerprint=None, fallback_read=None) -> None:
    global _ticker
    with _tick_lock:
        if _ticker and _ticker.is_alive():
            return
        if fallback_read is None:
            def fallback_read():
                import hud_relay as HR
                return HR.read_inbox()
        _ticker = threading.Thread(target=_tick_loop, args=(tick_s, fingerprint, fallback_read), daemon=True, name="game-wait")
        _ticker.start()


def wait(since: str, timeout: float = MAX_TIMEOUT_S) -> tuple[dict, int]:
    global _waiters
    try:
        timeout = max(1.0, min(float(timeout), MAX_TIMEOUT_S))
    except (TypeError, ValueError):
        timeout = MAX_TIMEOUT_S
    with _cv:
        if _behind(since):
            return {"cursor": cursor(), "changed": True}, 200
        if _waiters >= MAX_WAITERS:
            return {"error": "too many open waits", "retry_after": 5}, 429
        _waiters += 1
    start()
    try:
        end = time.monotonic() + timeout
        with _cv:
            while not _behind(since):
                left = end - time.monotonic()
                if left <= 0:
                    return {"cursor": cursor(), "changed": False}, 200
                _cv.wait(left)
            return {"cursor": cursor(), "changed": True}, 200
    finally:
        with _cv:
            _waiters -= 1


def notify(http=None) -> tuple[dict, int]:
    """The bridge's poke after the COS wrote to the hud inbox: read it now, bump when a new row arrived."""
    import hud_relay as HR
    try:
        new = HR.read_inbox(http=http, wait_s=10)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": type(exc).__name__}, 502
    if new:
        bump("hud")
    return {"ok": True, "new": len(new)}, 200
