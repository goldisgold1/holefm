"""Stacked webhook receiver: a real sale reaches Vincent's HUD in about a second (empire-hud-1117 Task 6).

  POST /api/stacked/webhook   (dashboard/app.py; Caddy @stackedWebhook lets only this path + POST skip the HoleAI sign-in)

AUTHORITY Stacked's API docs (api.stacked.com/external-service/openapi.json, "Webhook setup and delivery"), then HoleAI's
          read-only port (/opt/holeai/app/server/stacked/webhooks.ts + events.ts), ported here; nothing of HoleAI is imported.
VERIFY    Svix / Standard Webhooks: secret "whsec_<base64 key>" from /root/stacked-webhook.secret (0600, written only by
          core/stacked_webhook_setup.py). Headers svix-id / svix-timestamp / svix-signature, or the unbranded webhook-* ones
          (docs; HoleAI reads svix-* only). HMAC-SHA256 over "<id>.<timestamp>.<raw body>", any "v1,<base64>" entry may match.
          Timestamp more than 300 s off now = 401 (replay). No secret file = 503 "webhook not set up", nothing accepted.
ONCE      the body `id` (deterministic per Stacked: "payment.succeeded:<tx>") is stored in state/stacked_webhook_seen.json
          (flock, 8 days; Stacked retries for 7) BEFORE the 200: a repeat = 200 duplicate. Money is once-only on its own key
          too: rows go through core/sale_feed.py (record / record_refund) under the poll's lock with the poll's "sale:<tx>"
          / "sale:<tx>:refund" ids, so webhook + 5-min poll can never double-count. The poll stays the reconciler.
EVENTS    payment.succeeded -> after the 200, ONE narrow /net_period read (event time - 30 min .. now) for Stacked's NET
          (the webhook only carries the paid gross); tried at 0 / 3 / 10 s, then left to the poll. Buyer -> account via
          state/stacked_net.json (same fan hash as the read helper), no ledger call. payment.refunded with the whole amount
          refunded -> one sale:<tx>:refund at minus the counted NET (only for a sale we counted, like the poll). Partial
          refunds and payment.failed write nothing. subscription.* is accepted and counted, never money (the membership
          payment carries it). Everything else (fan messages included) = 200 ignored, never stored, never forwarded.
AFTER     a written row -> core/game_wait.bump("sale") so the HUD long poll wakes.
LIMITS    body 256 KB; 30 requests/s (429 over it, Stacked retries); queue of 50 jobs, one worker thread (full = dropped,
          the poll catches it); 3 Stacked reads per sale max.
HEALTH    state/stacked_webhook_health.json (counts + last event; never a body, header or secret) -> System Tracker sale_feed.
UNPINNED."""
from __future__ import annotations

import base64
import binascii
import fcntl
import hashlib
import hmac
import json
import os
import queue
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("STACKED_WEBHOOK_STATE_DIR") or ROOT / "state")
SECRET = Path(os.environ.get("STACKED_WEBHOOK_SECRET_FILE") or "/root/stacked-webhook.secret")
SEEN = STATE / "stacked_webhook_seen.json"
HEALTH = STATE / "stacked_webhook_health.json"
LOCK = STATE / "stacked_webhook.lock"
TOLERANCE_S = 300            # Svix default; Stacked docs: "Reject invalid or stale signatures"
MAX_BODY = 256 * 1024
KEEP_SEEN_DAYS = 8           # Stacked retries a failed delivery for 7 days
RATE_PER_S = 30
QUEUE_MAX = 50
FETCH_DELAYS_S = (0, 3, 10)  # one narrow /net_period read each
WINDOW_BEFORE = timedelta(minutes=30)
FAN_SALT = "holefm-attr:"    # = /opt/hole-mcp/stacked-read/helper.mjs fan(): sha256('holefm-attr:'+id) hex[:16]
SUB_KINDS = {"subscription.created": "created", "subscription.renewed": "renewed",
             "subscription.cancelled": "cancelled", "subscription.expired": "expired"}
PAYMENT_TYPES = ("payment.succeeded", "payment.failed", "payment.refunded")


class VerifyError(Exception):
    pass


# ------------------------------------------------------------------ helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _rd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, d: dict) -> None:
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, indent=1, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _nonblank(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _uint(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 2 ** 53 - 1


def fan_hash(user_id: str | None) -> str | None:
    return hashlib.sha256((FAN_SALT + user_id).encode()).hexdigest()[:16] if user_id else None


def _read_secret() -> str | None:
    try:
        s = SECRET.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return s or None


# ------------------------------------------------------------------ verify (port of webhooks.ts verifyWebhook)
def _b64(value: str) -> bytes | None:
    if not value or not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", value) or len(value) % 4 == 1:
        return None
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None
    if base64.b64encode(raw).decode().rstrip("=") != value.rstrip("="):
        return None
    return raw


def _header(headers, name: str) -> str | None:
    """Exactly one value or None (webhooks.ts header(): a repeated header is refused)."""
    if hasattr(headers, "get_all"):
        vals = headers.get_all(name) or []
    else:
        vals = [v for k, v in (headers or {}).items() if str(k).lower() == name]
    if len(vals) != 1 or not isinstance(vals[0], str):
        return None
    return vals[0]


def verify(raw: bytes, headers, secret: str, now_s: int | None = None) -> dict:
    """Authenticate the exact raw bytes, then parse. Returns the envelope {id, type, createdAt, data}."""
    key = _b64(secret[6:]) if secret.startswith("whsec_") else None
    if not key:
        raise VerifyError("invalid webhook secret")
    prefix = "svix" if _header(headers, "svix-id") is not None else "webhook"
    mid, ts, sigs = (_header(headers, f"{prefix}-{h}") for h in ("id", "timestamp", "signature"))
    if not mid or not ts or not sigs or not re.fullmatch(r"\d+", ts):
        raise VerifyError("missing or invalid webhook headers")
    now_s = int(time.time()) if now_s is None else now_s
    if abs(now_s - int(ts)) > TOLERANCE_S:
        raise VerifyError("webhook timestamp outside tolerance")
    expected = hmac.new(key, f"{mid}.{ts}.".encode() + raw, hashlib.sha256).digest()
    ok = False
    for entry in sigs.split():
        parts = entry.split(",")
        if len(parts) != 2 or parts[0] != "v1":
            continue
        got = _b64(parts[1])
        if got is not None and len(got) == len(expected) and hmac.compare_digest(expected, got):
            ok = True
    if not ok:
        raise VerifyError("invalid webhook signature")
    try:
        v = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise VerifyError("verified body is not JSON") from None
    if (not isinstance(v, dict) or not _nonblank(v.get("id")) or not _nonblank(v.get("type"))
            or not _ts(v.get("createdAt")) or not isinstance(v.get("data"), dict)
            or not _nonblank(v["data"].get("creatorUserId"))):
        raise VerifyError("invalid webhook envelope")
    return {"id": v["id"], "type": v["type"], "createdAt": v["createdAt"], "data": v["data"]}


# ------------------------------------------------------------------ parse (port of events.ts toInternalEvent, money part only)
def parse(env: dict) -> dict:
    d, t = env.get("data") or {}, env.get("type")
    if not _nonblank(d.get("creatorUserId")) or not _nonblank(env.get("id")):
        return {"event": "ignored", "reason": "missing envelope or creator identity"}
    if t in PAYMENT_TYPES:
        at = _ts(env.get("createdAt"))
        if not (_nonblank(d.get("transactionId")) and _nonblank(d.get("buyerUserId")) and _nonblank(d.get("type"))
                and _nonblank(d.get("currency")) and _uint(d.get("paidUnitAmount")) and at):
            return {"event": "ignored", "reason": "incomplete payment identity, amount or timestamp"}
        ev = {"event": "payment", "eventId": env["id"], "creatorUserId": d["creatorUserId"], "eventType": t, "type": d["type"],
              "buyerUserId": d["buyerUserId"], "transactionId": d["transactionId"], "paidUnitAmount": d["paidUnitAmount"],
              "currency": d["currency"], "at": _z(at)}
        if isinstance(d.get("status"), str):
            ev["status"] = d["status"]
        if _uint(d.get("refundedUnitAmount")):
            ev["refundedUnitAmount"] = d["refundedUnitAmount"]
        return ev
    if t in SUB_KINDS:
        if not _nonblank(d.get("userId")):
            return {"event": "ignored", "reason": "subscription lacks user identity"}
        ev = {"event": "subscription", "eventId": env["id"], "creatorUserId": d["creatorUserId"], "kind": SUB_KINDS[t],
              "userId": d["userId"], "at": _z(_ts(env.get("createdAt")) or _now())}
        if isinstance(d.get("isFirstSubscription"), bool):
            ev["isFirstSubscription"] = d["isFirstSubscription"]
        return ev
    return {"event": "ignored", "reason": "not a payment or subscription event"}   # no body kept (fan messages never stored)


# ------------------------------------------------------------------ state (seen ids + health), one flock
def _locked(fn):
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return fn()


def _health_update(**inc_and_set) -> None:
    def go():
        h = _rd(HEALTH, {}) or {}
        for k, v in inc_and_set.items():
            if k.startswith("n_"):
                h[k[2:]] = int(h.get(k[2:]) or 0) + int(v)
            else:
                h[k] = v
        _write_json(HEALTH, h)
    _locked(go)


def _accept(ev: dict, env_type: str, now: datetime) -> bool:
    """Store the body id once (before the 200). False = already seen."""
    def go():
        seen = _rd(SEEN, {}) or {}
        if ev["eventId"] in seen:
            h = _rd(HEALTH, {}) or {}
            h["duplicates"] = int(h.get("duplicates") or 0) + 1
            _write_json(HEALTH, h)
            return False
        cut = now - timedelta(days=KEEP_SEEN_DAYS)
        seen = {k: v for k, v in seen.items() if (_ts((v or {}).get("at")) or now) >= cut}
        seen[ev["eventId"]] = {"at": _z(now), "type": env_type, "tx": ev.get("transactionId")}
        _write_json(SEEN, seen)
        h = _rd(HEALTH, {}) or {}
        h.update(last_event_at=_z(now), last_type=env_type, accepted=int(h.get("accepted") or 0) + 1)
        _write_json(HEALTH, h)
        return True
    return _locked(go)


_RATE = {"t": 0.0, "n": 0}
_RATE_LOCK = threading.Lock()
_REJ = {"n": 0, "written": 0.0, "last": None}


def _rate_ok() -> bool:
    with _RATE_LOCK:
        t = int(time.monotonic())
        if t != _RATE["t"]:
            _RATE.update(t=t, n=0)
        _RATE["n"] += 1
        return _RATE["n"] <= RATE_PER_S


def _note_reject(why: str, now: datetime) -> None:
    """Counted in memory; written at most once a minute so a flood of bad POSTs cannot hammer the disk."""
    with _RATE_LOCK:
        _REJ["n"] += 1
        _REJ["last"] = why
        if time.monotonic() - _REJ["written"] < 60:
            return
        _REJ["written"] = time.monotonic()
        n, _REJ["n"] = _REJ["n"], 0
    try:
        _health_update(n_rejected=n, last_reject=why, last_reject_at=_z(now))
    except OSError:
        pass


# ------------------------------------------------------------------ the endpoint
def handle(raw: bytes | None, headers, now: datetime | None = None, spawn=None) -> tuple[dict, int]:
    """Fast path only (no Stacked call): verify, dedupe, store the id, queue the money work, answer."""
    now = (now or _now()).astimezone(timezone.utc)
    if not _rate_ok():
        return {"ok": False, "error": "too many requests"}, 429
    secret = _read_secret()
    if not secret:
        return {"ok": False, "error": "webhook not set up"}, 503
    if raw is None or len(raw) > MAX_BODY:
        return {"ok": False, "error": "body too large"}, 413
    try:
        env = verify(raw, headers, secret, int(now.timestamp()))
    except VerifyError as exc:
        _note_reject(str(exc), now)
        return {"ok": False, "error": "timestamp too old or too new" if "tolerance" in str(exc) else "signature not valid"}, 401
    ev = parse(env)
    if ev["event"] not in ("payment", "subscription"):
        try:
            _health_update(n_ignored=1)
        except OSError:
            pass
        return {"ok": True, "ignored": True}, 200
    try:
        fresh = _accept(ev, env["type"], now)
    except OSError:
        return {"ok": False, "error": "could not store the event; retry"}, 503      # non-2xx = Stacked retries
    if not fresh:
        return {"ok": True, "duplicate": True}, 200
    (spawn or _enqueue)(ev)
    return {"ok": True, "accepted": env["id"]}, 200


# ------------------------------------------------------------------ after the 200
def _sf():
    sys.path.insert(0, str(HERE))
    import sale_feed as SF
    return SF


def _default_fetch(start: datetime, end: datetime) -> dict:
    return _sf()._fetch_period(start, end)


def _default_bump(why: str = "") -> None:
    sys.path.insert(0, str(HERE))
    import game_wait as GW
    GW.bump(why)


def process(ev: dict, fetch=None, bump=None, sleep=time.sleep, now=None) -> dict:
    """Write the sale through sale_feed (same key as the poll), then bump. Never raises."""
    SF = _sf()
    fetch, bump = fetch or _default_fetch, bump or _default_bump
    written, out = [], {"event": ev.get("eventType") or ev.get("kind"), "written": 0}
    try:
        if ev["event"] == "payment" and ev["eventType"] == "payment.succeeded":
            want = str(ev["transactionId"])
            at = _ts(ev.get("at")) or _now()
            found = None
            for delay in FETCH_DELAYS_S:
                if delay:
                    sleep(delay)
                end = max((now or _now()).astimezone(timezone.utc), at) + timedelta(seconds=5)
                r = fetch(at - WINDOW_BEFORE, end) or {}
                found = next((t for t in r.get("transactions") or [] if str(t.get("id")) == want), None)
                if found:
                    break
            if found:
                row = SF.record(found, buyer_fan=fan_hash(ev.get("buyerUserId")), source="webhook")
                if row:
                    written.append(row)
            else:
                _health_update(n_left_to_poll=1, last_left_to_poll=want)
        elif ev["event"] == "payment" and ev["eventType"] == "payment.refunded":
            paid, refunded = ev.get("paidUnitAmount"), ev.get("refundedUnitAmount")
            if refunded is not None and paid is not None and refunded < paid:
                _health_update(n_partial_refunds=1)                  # partial: the poll's rule decides (today: nothing)
            else:
                row = SF.record_refund(str(ev["transactionId"]), source="webhook")
                if row:
                    written.append(row)
        # payment.failed / subscription.*: accepted and counted, no money row
        if written:
            _health_update(n_sales_written=len(written), last_sale_at=_z(_now()))
            try:
                bump("sale")
            except Exception:  # noqa: BLE001  the row is written; the 1 s file ticker / 10 s poll still shows it
                pass
        out["written"] = len(written)
    except Exception as exc:  # noqa: BLE001  the 5-min poll reconciles anything this missed
        try:
            _health_update(last_error=f"{type(exc).__name__}: {str(exc)[:160]}", last_error_at=_z(_now()))
        except OSError:
            pass
        out["error"] = type(exc).__name__
    return out


_Q: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
_W = {"t": None}
_W_LOCK = threading.Lock()


def _work():
    while True:
        ev = _Q.get()
        try:
            process(ev)
        finally:
            _Q.task_done()


def _enqueue(ev: dict) -> None:
    with _W_LOCK:
        if not (_W["t"] and _W["t"].is_alive()):
            _W["t"] = threading.Thread(target=_work, daemon=True, name="stacked-webhook")
            _W["t"].start()
    try:
        _Q.put_nowait(ev)
    except queue.Full:
        _health_update(n_dropped=1)


# ------------------------------------------------------------------ status (System Tracker)
def status(now: datetime | None = None) -> dict:
    now = now or _now()
    h = _rd(HEALTH, {}) or {}
    le = _ts(h.get("last_event_at"))
    try:
        set_up = bool(_read_secret())
    except Exception:  # noqa: BLE001
        set_up = False
    return {"set_up": set_up, "last_event_at": h.get("last_event_at"),
            "age_min": round((now - le).total_seconds() / 60, 1) if le else None,
            **{k: h.get(k) for k in ("accepted", "duplicates", "ignored", "rejected", "sales_written", "left_to_poll", "dropped",
                                     "last_error")}}
