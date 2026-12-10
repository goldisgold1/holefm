"""Telegram Funnel Tracker & Bridge-to-TG Attribution (telegram-funnel-1208).

Unified 4-step funnel for Scarlett Rose / hole.fm:
  1. Bio Link Clicks (bridge visits)
  2. Card Link Clicks (bridge clicks + US clicks)
  3. Telegram Group Joins (Bot API chat_member / chat_join_request / new_chat_members OR $0 t.me subscriber delta)
  4. Messages Sent (DMs) (inbound Telegram DM/message events attributed back to joined IG account)

SAFETY:
  - Dedicated TELEGRAM_FUNNEL_BOT_TOKEN only (NEVER reads TELEGRAM_BOT_TOKEN / ClaudeJarvisss_bot).
  - Atomic JSON store at /home/admin/reels-expert/state/telegram_funnel.json.
  - Zero external paid API calls ($0 t.me HTML subscriber parsing + optional Bot API polling/webhook).
"""
from __future__ import annotations

import hmac
import html as _html
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STORE_PATH = ROOT / "state" / "telegram_funnel.json"
HOLEAI_DB_PATH = Path(os.environ.get("HOLEAI_DB_PATH") or "/opt/holeai/data/workspace.sqlite")
SALE_FEED_PATH = ROOT / "state" / "sale_feed.jsonl"
STACKED_MONTH_PATH = ROOT / "state" / "stacked_month.json"
SCHEMA_VERSION = "telegram-funnel.v1"

_LOCK = threading.RLock()
_HEALTH_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_HEALTH_CACHE_TTL = 60.0
_HOLEAI_MEMO: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_HOLEAI_MEMO_TTL = 60.0
_COMPACT_MEMO: dict[int, tuple[float, dict[str, Any]]] = {}
_COMPACT_MEMO_TTL = 60.0

_OG_TITLE_RE = re.compile(
    r'<meta\s+[^>]*property=["\']og:title["\'][^>]*content=["\']([^"\']*)["\']',
    re.IGNORECASE,
)
_OG_TITLE_REV_RE = re.compile(
    r'<meta\s+[^>]*content=["\']([^"\']*)["\'][^>]*property=["\']og:title["\']',
    re.IGNORECASE,
)
_PAGE_TITLE_RE = re.compile(
    r'<div\s+class=["\']tgme_page_title["\'][^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_PAGE_EXTRA_RE = re.compile(
    r'<div\s+class=["\']tgme_page_extra["\'][^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_SUB_NUM_RE = re.compile(
    r"([0-9][0-9\s,\.]*)\s*([KM])?\s*(subscribers?|members?)",
    re.IGNORECASE,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _day_from_ts(ts_or_unix: Any) -> str:
    if isinstance(ts_or_unix, (int, float)) and ts_or_unix > 0:
        return datetime.fromtimestamp(float(ts_or_unix), tz=timezone.utc).date().isoformat()
    if isinstance(ts_or_unix, str) and len(ts_or_unix) >= 10 and ts_or_unix[4] == "-" and ts_or_unix[7] == "-":
        return ts_or_unix[:10]
    return _today_utc()


def _iso_from_unix(unix_ts: Any) -> str:
    if isinstance(unix_ts, (int, float)) and unix_ts > 0:
        return datetime.fromtimestamp(float(unix_ts), tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return _now_iso()


def _env_key(name: str) -> str:
    """Read dedicated secret from os.environ or config_loader (NEVER falls back to TELEGRAM_BOT_TOKEN)."""
    val = (os.environ.get(name) or "").strip()
    if val:
        return val
    try:
        import config_loader as C
        return (C.key(name) or "").strip()
    except Exception:
        return ""


def normalize_invite_url(url: str | None) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if raw.startswith("t.me/") or raw.startswith("telegram.me/"):
        raw = "https://" + raw
    raw = re.sub(r"^http://", "https://", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^https://telegram\.me/", "https://t.me/", raw, flags=re.IGNORECASE)
    return raw.rstrip("/")


def is_telegram_url(url: str | None) -> bool:
    u = normalize_invite_url(url).lower()
    return u.startswith("https://t.me/")


def _default_store() -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "updated_at": _now_iso(),
        "config": {
            "poll_enabled": False,
            "last_update_id": 0,
            "default_invite_url": "",
            "group_title": "",
            "chat_id": None,
        },
        "invite_links": {},
        "subscriber_snapshots": [],
        "joins": [],
        "messages": [],
        "sales": [],
    }


def _resolve_store_path(store_path: str | Path | None = None) -> Path:
    return Path(store_path) if store_path is not None else DEFAULT_STORE_PATH


def load_store(store_path: str | Path | None = None) -> dict[str, Any]:
    path = _resolve_store_path(store_path)
    with _LOCK:
        if not path.exists():
            return _default_store()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _default_store()
        if not isinstance(data, dict):
            return _default_store()
        base = _default_store()
        base["schema"] = SCHEMA_VERSION
        base["updated_at"] = data.get("updated_at") or base["updated_at"]
        if isinstance(data.get("config"), dict):
            base["config"].update(data["config"])
        if isinstance(data.get("invite_links"), dict):
            base["invite_links"] = data["invite_links"]
        for key in ("subscriber_snapshots", "joins", "messages", "sales"):
            if isinstance(data.get(key), list):
                base[key] = data[key]
        return base


def save_store(data: dict[str, Any], store_path: str | Path | None = None) -> Path:
    path = _resolve_store_path(store_path)
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(data)
        payload["schema"] = SCHEMA_VERSION
        payload["updated_at"] = _now_iso()
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    return path


def verify_webhook_secret(header_token: str | None) -> bool:
    """Verify X-Telegram-Bot-Api-Secret-Token against TELEGRAM_FUNNEL_WEBHOOK_SECRET.
    Returns False whenever secret is unset/empty or mismatched."""
    expected = _env_key("TELEGRAM_FUNNEL_WEBHOOK_SECRET")
    provided = str(header_token or "").strip()
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def parse_tme_subscribers(html: str) -> dict[str, Any]:
    """Parse t.me/+... or t.me/<channel> HTML for og:title and subscriber/member count."""
    text = html or ""
    title = ""
    m = _OG_TITLE_RE.search(text) or _OG_TITLE_REV_RE.search(text)
    if m:
        title = _html.unescape(m.group(1)).strip()
    if not title:
        mt = _PAGE_TITLE_RE.search(text)
        if mt:
            title = _html.unescape(_TAG_STRIP_RE.sub("", mt.group(1))).strip()

    extra = ""
    me = _PAGE_EXTRA_RE.search(text)
    if me:
        extra = _html.unescape(_TAG_STRIP_RE.sub("", me.group(1))).strip()

    subscribers: int | None = None
    kind = "unknown"
    if extra:
        ms = _SUB_NUM_RE.search(extra)
        if ms:
            num_str = re.sub(r"[\s,]", "", ms.group(1))
            suffix = (ms.group(2) or "").upper()
            unit = (ms.group(3) or "").lower()
            try:
                val = float(num_str)
                if suffix == "K":
                    val *= 1_000
                elif suffix == "M":
                    val *= 1_000_000
                subscribers = int(round(val))
            except ValueError:
                subscribers = None
            kind = "channel" if "subscriber" in unit else "group"

    valid = subscribers is not None or (
        bool(title) and not title.lower().startswith("telegram: contact")
    )
    return {
        "title": title,
        "extra": extra,
        "subscribers": subscribers,
        "kind": kind,
        "valid": valid,
    }


def _append_snapshot(store: dict[str, Any], snap: dict[str, Any]) -> bool:
    """Append deduplicated subscriber snapshot.
    Deduplicates if the latest snapshot for the same (url, day) already has the same subscriber count."""
    snaps = store.setdefault("subscriber_snapshots", [])
    url = snap.get("url") or ""
    day = snap.get("day") or _today_utc()
    subs = snap.get("subscribers")
    for prev in reversed(snaps):
        if prev.get("url") == url and prev.get("day") == day:
            if prev.get("subscribers") == subs:
                prev["ts"] = snap.get("ts") or _now_iso()
                prev["ok"] = snap.get("ok", True)
                prev["status_code"] = snap.get("status_code")
                if snap.get("title"):
                    prev["title"] = snap["title"]
                return False
            break
    snaps.append(snap)
    if len(snaps) > 2000:
        del snaps[:-2000]
    return True


def check_invite_link_health(
    url: str,
    *,
    timeout: float = 8.0,
    store_path: str | Path | None = None,
    record_snapshot: bool = True,
    use_cache: bool = False,
) -> dict[str, Any]:
    """Fetch a t.me/+... invite link (HTTP 200, og:title, tgme_page_extra) and optionally record a deduplicated snapshot."""
    norm_url = normalize_invite_url(url)
    now_ts = time.time()
    if use_cache and norm_url in _HEALTH_CACHE:
        cached_at, cached_res = _HEALTH_CACHE[norm_url]
        if now_ts - cached_at < _HEALTH_CACHE_TTL:
            return dict(cached_res)

    checked_at = _now_iso()
    if not norm_url or not (norm_url.startswith("https://") or norm_url.startswith("http://")):
        return {
            "url": norm_url,
            "ok": False,
            "status_code": 0,
            "title": "",
            "extra": "",
            "subscribers": None,
            "kind": "unknown",
            "checked_at": checked_at,
            "error": "invalid url",
        }

    req = urllib.request.Request(
        norm_url,
        method="GET",
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    status_code = 0
    raw_html = ""
    err = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = int(getattr(resp, "status", 200) or 200)
            raw_html = resp.read(256 * 1024).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status_code = int(exc.code)
        err = f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        err = f"{type(exc).__name__}: {exc}"

    parsed = parse_tme_subscribers(raw_html) if raw_html else {
        "title": "",
        "extra": "",
        "subscribers": None,
        "kind": "unknown",
        "valid": False,
    }
    ok = (status_code == 200) and bool(parsed["valid"])
    result = {
        "url": norm_url,
        "ok": ok,
        "status_code": status_code,
        "title": parsed["title"],
        "extra": parsed["extra"],
        "subscribers": parsed["subscribers"],
        "kind": parsed["kind"],
        "checked_at": checked_at,
        "error": err,
    }
    _HEALTH_CACHE[norm_url] = (now_ts, dict(result))

    if record_snapshot and store_path is not False:
        with _LOCK:
            store = load_store(store_path)
            if ok and parsed["title"] and not store["config"].get("group_title"):
                store["config"]["group_title"] = parsed["title"]
            snap = {
                "ts": checked_at,
                "day": _today_utc(),
                "url": norm_url,
                "title": parsed["title"],
                "subscribers": parsed["subscribers"],
                "ok": ok,
                "status_code": status_code,
            }
            _append_snapshot(store, snap)
            save_store(store, store_path)

    return result


def fetch_bridge_funnel(days: int = 7) -> dict[str, Any]:
    """Call core/bridge_admin.stats(...) + core/bridge_admin.get_config() for live bio visits, card clicks,
    US clicks, card_ctr_pct, destination URLs, and bridge warnings."""
    days = max(1, min(90, int(days or 7)))
    today = datetime.now(timezone.utc).date()
    date_to = today.isoformat()
    date_from = (today - timedelta(days=days - 1)).isoformat()

    out: dict[str, Any] = {
        "bridge_ok": False,
        "bridge_error": None,
        "period": {"from": date_from, "to": date_to, "days": days, "timezone": "UTC"},
        "visits": 0,
        "clicks": 0,
        "us_clicks": 0,
        "card_ctr_pct": 0.0,
        "us_click_share_pct": 0.0,
        "destination_urls": [],
        "telegram_urls": [],
        "pages": [],
        "accounts_by_id": {},
        "warnings": [],
    }

    try:
        import bridge_admin as BA
    except Exception as exc:
        out["bridge_error"] = f"bridge_admin import failed: {exc}"
        return out

    cfg: dict[str, Any] = {}
    stats_data: dict[str, Any] = {}
    errors: list[str] = []

    try:
        c_code, c_payload = BA.get_config()
        if c_code == 200 and isinstance(c_payload, dict):
            cfg = c_payload
        else:
            errors.append(f"config HTTP {c_code}")
    except Exception as exc:
        errors.append(f"config: {exc}")

    try:
        s_code, s_payload = BA.stats(date_from, date_to)
        if s_code == 200 and isinstance(s_payload, dict):
            stats_data = s_payload
        else:
            errors.append(f"stats HTTP {s_code}")
    except Exception as exc:
        errors.append(f"stats: {exc}")

    out["bridge_ok"] = bool(cfg or stats_data) and not errors
    if errors:
        out["bridge_error"] = "; ".join(errors)

    dest_seen: list[str] = []
    tg_seen: list[str] = []
    warnings: list[dict[str, Any]] = []
    accounts_by_id: dict[str, dict[str, Any]] = {}

    for p in cfg.get("pages") or []:
        if not isinstance(p, dict):
            continue
        acc_id = str(p.get("account_id") or p.get("id") or "").strip()
        page_id = str(p.get("id") or "").strip()
        handle = str(p.get("handle") or "").strip()
        name = str(p.get("name") or "").strip()
        enabled = bool(p.get("enabled"))
        prot = p.get("protection") if isinstance(p.get("protection"), dict) else {}
        human_check = bool(prot.get("human_check"))

        page_dests: list[str] = []
        adult_links: list[str] = []
        for lnk in p.get("links") or []:
            if not isinstance(lnk, dict):
                continue
            durl = normalize_invite_url(lnk.get("destination_url"))
            if durl:
                page_dests.append(durl)
                if durl not in dest_seen:
                    dest_seen.append(durl)
                if is_telegram_url(durl) and durl not in tg_seen:
                    tg_seen.append(durl)
            if lnk.get("adult") is True:
                adult_links.append(str(lnk.get("id") or lnk.get("title") or "link"))

        if enabled:
            if handle == "your.account":
                warnings.append({
                    "code": "placeholder_handle",
                    "severity": "warning",
                    "account_id": acc_id,
                    "page_id": page_id,
                    "handle": handle,
                    "message": f"Page '{page_id}' still uses placeholder handle 'your.account'.",
                })
            if adult_links:
                warnings.append({
                    "code": "adult_flag_on",
                    "severity": "warning",
                    "account_id": acc_id,
                    "page_id": page_id,
                    "handle": handle,
                    "message": f"Page '{page_id}' has adult=True on link(s): {', '.join(adult_links)}.",
                })
            if human_check:
                warnings.append({
                    "code": "human_check_on",
                    "severity": "critical",
                    "account_id": acc_id,
                    "page_id": page_id,
                    "handle": handle,
                    "message": f"Page '{page_id}' has protection.human_check=True (blocks bio traffic).",
                })

        page_info = {
            "account_id": acc_id,
            "page_id": page_id,
            "name": name,
            "handle": handle,
            "enabled": enabled,
            "human_check": human_check,
            "adult_links": adult_links,
            "destination_urls": page_dests,
            "visits": 0,
            "clicks": 0,
            "us_clicks": 0,
            "card_ctr_pct": 0.0,
            "daily": [],
        }
        out["pages"].append(page_info)
        if acc_id:
            accounts_by_id[acc_id] = page_info

    total_visits = 0
    total_clicks = 0
    total_us_clicks = 0
    for row in stats_data.get("accounts") or []:
        if not isinstance(row, dict):
            continue
        acc_id = str(row.get("account_id") or "").strip()
        page_id = str(row.get("page_id") or "").strip()
        v = int(row.get("visits") or 0)
        c = int(row.get("clicks") or 0)
        us = int(row.get("us_clicks") or 0)
        total_visits += v
        total_clicks += c
        total_us_clicks += us

        entry = accounts_by_id.get(acc_id)
        if entry is None:
            entry = {
                "account_id": acc_id or page_id or "unknown",
                "page_id": page_id,
                "name": "",
                "handle": "",
                "enabled": True,
                "human_check": False,
                "adult_links": [],
                "destination_urls": [],
                "visits": 0,
                "clicks": 0,
                "us_clicks": 0,
                "card_ctr_pct": 0.0,
                "daily": [],
            }
            accounts_by_id[entry["account_id"]] = entry
        entry["visits"] += v
        entry["clicks"] += c
        entry["us_clicks"] += us
        entry["card_ctr_pct"] = round(entry["clicks"] / entry["visits"] * 100, 1) if entry["visits"] else 0.0
        if isinstance(row.get("daily"), list):
            entry["daily"] = row["daily"]

    out["visits"] = total_visits
    out["clicks"] = total_clicks
    out["us_clicks"] = total_us_clicks
    out["card_ctr_pct"] = round(total_clicks / total_visits * 100, 1) if total_visits else 0.0
    out["us_click_share_pct"] = round(total_us_clicks / total_clicks * 100, 1) if total_clicks else 0.0
    out["destination_urls"] = dest_seen
    out["telegram_urls"] = tg_seen
    out["accounts_by_id"] = accounts_by_id
    out["warnings"] = warnings
    return out


def _attribute_invite_link(
    store: dict[str, Any],
    invite_url: str | None,
    invite_name: str | None = None,
) -> str:
    """Resolve an IG/FB account_id from an invite link URL or invite link name."""
    links = store.get("invite_links") or {}
    norm = normalize_invite_url(invite_url)
    if norm:
        for k, meta in links.items():
            if normalize_invite_url(k) == norm:
                acc = meta.get("account_id") if isinstance(meta, dict) else str(meta)
                if acc:
                    return str(acc)
        if norm.endswith("...") or norm.endswith("\u2026"):
            prefix = norm.rstrip(".\u2026")
            matches = []
            for k, meta in links.items():
                if normalize_invite_url(k).startswith(prefix):
                    acc = meta.get("account_id") if isinstance(meta, dict) else str(meta)
                    if acc:
                        matches.append(str(acc))
            if len(set(matches)) == 1:
                return matches[0]

    if invite_name:
        iname = str(invite_name).strip().lower()
        for k, meta in links.items():
            if isinstance(meta, dict):
                candidates = [
                    str(meta.get("account_id") or "").lower(),
                    str(meta.get("label") or "").lower(),
                    str(meta.get("handle") or "").lower(),
                    str(meta.get("page_id") or "").lower(),
                ]
                if iname in candidates and meta.get("account_id"):
                    return str(meta["account_id"])
    return "unattributed"


def _attribute_user_account(
    store: dict[str, Any],
    user_id: Any = None,
    username: str | None = None,
) -> str:
    """Attribute a DM/message or sale to the user's most recent joined account_id."""
    uid_str = str(user_id).strip() if user_id is not None and str(user_id).strip() else ""
    uname = str(username or "").strip().lstrip("@").lower()
    for j in reversed(store.get("joins") or []):
        if uid_str and str(j.get("user_id") or "").strip() == uid_str:
            if j.get("account_id"):
                return str(j["account_id"])
        if uname and str(j.get("username") or "").strip().lstrip("@").lower() == uname:
            if j.get("account_id"):
                return str(j["account_id"])
    return "unattributed"


def _add_join_dedup(store: dict[str, Any], rec: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    """Append join event deduplicated by (chat_id, user_id, day)."""
    joins = store.setdefault("joins", [])
    key = (str(rec.get("chat_id") or ""), str(rec.get("user_id") or ""), str(rec.get("day") or ""))
    if key[1]:
        for existing in joins:
            ekey = (
                str(existing.get("chat_id") or ""),
                str(existing.get("user_id") or ""),
                str(existing.get("day") or ""),
            )
            if ekey == key:
                if existing.get("account_id") in (None, "", "unattributed") and rec.get("account_id") not in (None, "", "unattributed"):
                    existing["account_id"] = rec["account_id"]
                return False, existing
    joins.append(rec)
    return True, rec


def ingest_telegram_update(
    update: dict[str, Any],
    *,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest a Telegram Bot API update (chat_member, chat_join_request, new_chat_members, or inbound message)."""
    if not isinstance(update, dict):
        return {"ok": False, "handled": False, "error": "invalid update payload"}

    with _LOCK:
        store = load_store(store_path)
        uid_upd = update.get("update_id")
        if isinstance(uid_upd, int) and uid_upd > int(store["config"].get("last_update_id") or 0):
            store["config"]["last_update_id"] = uid_upd

        cm = update.get("chat_member")
        if isinstance(cm, dict):
            old_m = cm.get("old_chat_member") or {}
            new_m = cm.get("new_chat_member") or {}
            old_status = str(old_m.get("status") or "").lower()
            new_status = str(new_m.get("status") or "").lower()
            was_member = old_status in ("member", "administrator", "creator") or (
                old_status == "restricted" and bool(old_m.get("is_member"))
            )
            is_now_member = new_status in ("member", "administrator", "creator") or (
                new_status == "restricted" and bool(new_m.get("is_member"))
            )
            if not was_member and is_now_member:
                user = new_m.get("user") or cm.get("from") or {}
                if user.get("is_bot"):
                    save_store(store, store_path)
                    return {"ok": True, "handled": False, "event_type": "bot_ignored", "duplicate": False}
                chat = cm.get("chat") or {}
                inv = cm.get("invite_link") if isinstance(cm.get("invite_link"), dict) else {}
                inv_url = normalize_invite_url(inv.get("invite_link"))
                inv_name = str(inv.get("name") or "").strip()
                acc_id = _attribute_invite_link(store, inv_url, inv_name)
                unix_ts = cm.get("date")
                rec = {
                    "id": f"join_{uuid.uuid4().hex[:10]}",
                    "ts": _iso_from_unix(unix_ts),
                    "day": _day_from_ts(unix_ts),
                    "chat_id": chat.get("id"),
                    "chat_title": chat.get("title") or "",
                    "user_id": user.get("id"),
                    "username": str(user.get("username") or "").lstrip("@"),
                    "first_name": str(user.get("first_name") or ""),
                    "account_id": acc_id,
                    "invite_link": inv_url,
                    "invite_name": inv_name,
                    "source": "chat_member",
                }
                added, saved_rec = _add_join_dedup(store, rec)
                if chat.get("id") and not store["config"].get("chat_id"):
                    store["config"]["chat_id"] = chat.get("id")
                save_store(store, store_path)
                return {
                    "ok": True,
                    "handled": True,
                    "event_type": "join",
                    "duplicate": not added,
                    "account_id": saved_rec.get("account_id"),
                    "record": saved_rec,
                }
            save_store(store, store_path)
            return {"ok": True, "handled": False, "event_type": "chat_member_non_join", "duplicate": False}

        cjr = update.get("chat_join_request")
        if isinstance(cjr, dict):
            user = cjr.get("from") or {}
            if user.get("is_bot"):
                save_store(store, store_path)
                return {"ok": True, "handled": False, "event_type": "bot_ignored", "duplicate": False}
            chat = cjr.get("chat") or {}
            inv = cjr.get("invite_link") if isinstance(cjr.get("invite_link"), dict) else {}
            inv_url = normalize_invite_url(inv.get("invite_link"))
            inv_name = str(inv.get("name") or "").strip()
            acc_id = _attribute_invite_link(store, inv_url, inv_name)
            unix_ts = cjr.get("date")
            rec = {
                "id": f"join_{uuid.uuid4().hex[:10]}",
                "ts": _iso_from_unix(unix_ts),
                "day": _day_from_ts(unix_ts),
                "chat_id": chat.get("id"),
                "chat_title": chat.get("title") or "",
                "user_id": user.get("id"),
                "username": str(user.get("username") or "").lstrip("@"),
                "first_name": str(user.get("first_name") or ""),
                "account_id": acc_id,
                "invite_link": inv_url,
                "invite_name": inv_name,
                "source": "chat_join_request",
            }
            added, saved_rec = _add_join_dedup(store, rec)
            save_store(store, store_path)
            return {
                "ok": True,
                "handled": True,
                "event_type": "join",
                "duplicate": not added,
                "account_id": saved_rec.get("account_id"),
                "record": saved_rec,
            }

        msg = update.get("message")
        if isinstance(msg, dict):
            chat = msg.get("chat") or {}
            unix_ts = msg.get("date")
            new_members = msg.get("new_chat_members")
            if isinstance(new_members, list) and new_members:
                added_records = []
                dup_count = 0
                for user in new_members:
                    if not isinstance(user, dict) or user.get("is_bot"):
                        continue
                    rec = {
                        "id": f"join_{uuid.uuid4().hex[:10]}",
                        "ts": _iso_from_unix(unix_ts),
                        "day": _day_from_ts(unix_ts),
                        "chat_id": chat.get("id"),
                        "chat_title": chat.get("title") or "",
                        "user_id": user.get("id"),
                        "username": str(user.get("username") or "").lstrip("@"),
                        "first_name": str(user.get("first_name") or ""),
                        "account_id": "unattributed",
                        "invite_link": "",
                        "invite_name": "",
                        "source": "new_chat_members",
                    }
                    added, saved_rec = _add_join_dedup(store, rec)
                    if added:
                        added_records.append(saved_rec)
                    else:
                        dup_count += 1
                save_store(store, store_path)
                return {
                    "ok": True,
                    "handled": True,
                    "event_type": "join",
                    "duplicate": len(added_records) == 0 and dup_count > 0,
                    "added_count": len(added_records),
                    "records": added_records,
                }

            sender = msg.get("from") or {}
            if sender.get("is_bot"):
                save_store(store, store_path)
                return {"ok": True, "handled": False, "event_type": "bot_ignored", "duplicate": False}
            msg_id = msg.get("message_id")
            chat_id = chat.get("id")
            if msg_id is not None:
                for existing in store.get("messages") or []:
                    if existing.get("message_id") == msg_id and str(existing.get("chat_id")) == str(chat_id):
                        save_store(store, store_path)
                        return {
                            "ok": True,
                            "handled": True,
                            "event_type": "message",
                            "duplicate": True,
                            "account_id": existing.get("account_id"),
                            "record": existing,
                        }
            user_id = sender.get("id")
            username = str(sender.get("username") or "").lstrip("@")
            acc_id = _attribute_user_account(store, user_id=user_id, username=username)
            text_raw = str(msg.get("text") or msg.get("caption") or "").strip()
            rec = {
                "id": f"msg_{uuid.uuid4().hex[:10]}",
                "ts": _iso_from_unix(unix_ts),
                "day": _day_from_ts(unix_ts),
                "chat_id": chat_id,
                "chat_type": str(chat.get("type") or "private"),
                "message_id": msg_id,
                "user_id": user_id,
                "username": username,
                "account_id": acc_id,
                "direction": "inbound",
                "text_preview": text_raw[:120],
                "source": "telegram_message",
            }
            store.setdefault("messages", []).append(rec)
            save_store(store, store_path)
            return {
                "ok": True,
                "handled": True,
                "event_type": "message",
                "duplicate": False,
                "account_id": acc_id,
                "record": rec,
            }

        save_store(store, store_path)
        return {"ok": True, "handled": False, "event_type": "ignored", "duplicate": False}


def sync_telegram_updates(
    *,
    store_path: str | Path | None = None,
    refresh_health: bool = True,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Sync Telegram Funnel:
      1. Refreshes t.me/+... invite link health & subscriber counts ($0).
      2. Polls Bot API getUpdates ONLY when TELEGRAM_FUNNEL_BOT_TOKEN is set in .env OR config.poll_enabled is True
         (and token is available). NEVER touches TELEGRAM_BOT_TOKEN (ClaudeJarvisss_bot)."""
    store = load_store(store_path)
    token = _env_key("TELEGRAM_FUNNEL_BOT_TOKEN")
    poll_enabled = bool(store["config"].get("poll_enabled"))

    polled = False
    updates_fetched = 0
    events_ingested = 0
    poll_error = None
    poll_reason = None

    if token:
        if poll_enabled or bool(os.environ.get("TELEGRAM_FUNNEL_BOT_TOKEN")) or bool(token):
            offset = int(store["config"].get("last_update_id") or 0) + 1
            query = urlencode({
                "offset": offset,
                "timeout": 0,
                "limit": 100,
                "allowed_updates": json.dumps(["chat_member", "chat_join_request", "message"]),
            })
            api_url = f"https://api.telegram.org/bot{token}/getUpdates?{query}"
            try:
                req = urllib.request.Request(api_url, method="GET")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8") or "{}")
                polled = True
                if payload.get("ok") and isinstance(payload.get("result"), list):
                    updates_fetched = len(payload["result"])
                    for upd in payload["result"]:
                        res = ingest_telegram_update(upd, store_path=store_path)
                        if res.get("handled") and not res.get("duplicate"):
                            events_ingested += 1
                else:
                    poll_error = str(payload.get("description") or "Telegram API returned ok=false")
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
                poll_error = f"{type(exc).__name__}: {exc}"
    else:
        poll_reason = "TELEGRAM_FUNNEL_BOT_TOKEN not configured (ClaudeJarvisss_bot untouched)"

    health_results: list[dict[str, Any]] = []
    if refresh_health:
        urls = _collect_tracked_tg_urls(load_store(store_path), fetch_bridge_funnel(days=7))
        for u in urls:
            health_results.append(
                check_invite_link_health(u, store_path=store_path, record_snapshot=True, use_cache=False)
            )

    return {
        "ok": True,
        "polled": polled,
        "poll_reason": poll_reason,
        "poll_error": poll_error,
        "updates_fetched": updates_fetched,
        "events_ingested": events_ingested,
        "health_checked": len(health_results),
        "link_health": health_results,
        "synced_at": _now_iso(),
    }


def record_event(
    payload: dict[str, Any],
    *,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Record a manual/external join, message, or sale event (auto-attributing account_id from prior joins),
    or update config / invite_links mappings."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object.")

    kind = str(payload.get("type") or payload.get("action") or "").strip().lower()
    if not kind:
        raise ValueError("Specify 'type' (join, message, sale, config, invite_link, invite_links).")

    with _LOCK:
        store = load_store(store_path)

        if kind in ("config", "update_config"):
            cfg_in = payload.get("config") if isinstance(payload.get("config"), dict) else payload
            allowed = ("poll_enabled", "default_invite_url", "group_title", "chat_id")
            for k in allowed:
                if k in cfg_in:
                    if k == "poll_enabled":
                        store["config"][k] = bool(cfg_in[k])
                    elif k == "default_invite_url":
                        store["config"][k] = normalize_invite_url(cfg_in[k])
                    else:
                        store["config"][k] = cfg_in[k]
            save_store(store, store_path)
            return {"ok": True, "type": "config", "config": store["config"]}

        if kind in ("invite_link", "invite_links", "map_invite_link"):
            links = store.setdefault("invite_links", {})
            if isinstance(payload.get("invite_links"), dict):
                for raw_url, meta in payload["invite_links"].items():
                    norm = normalize_invite_url(raw_url)
                    if not norm:
                        continue
                    if isinstance(meta, dict):
                        links[norm] = {
                            "account_id": str(meta.get("account_id") or "").strip(),
                            "label": str(meta.get("label") or "").strip(),
                            "handle": str(meta.get("handle") or "").strip(),
                            "page_id": str(meta.get("page_id") or "").strip(),
                            "updated_at": _now_iso(),
                        }
                    elif isinstance(meta, str):
                        links[norm] = {
                            "account_id": meta.strip(),
                            "label": "",
                            "handle": "",
                            "page_id": "",
                            "updated_at": _now_iso(),
                        }
            else:
                norm = normalize_invite_url(payload.get("url") or payload.get("invite_link"))
                acc_id = str(payload.get("account_id") or "").strip()
                if not norm or not acc_id:
                    raise ValueError("invite_link requires 'url' and 'account_id'.")
                links[norm] = {
                    "account_id": acc_id,
                    "label": str(payload.get("label") or "").strip(),
                    "handle": str(payload.get("handle") or "").strip(),
                    "page_id": str(payload.get("page_id") or "").strip(),
                    "updated_at": _now_iso(),
                }
            save_store(store, store_path)
            return {"ok": True, "type": "invite_links", "invite_links": links}

        ts = str(payload.get("ts") or _now_iso())
        day = _day_from_ts(payload.get("day") or ts)
        user_id = payload.get("user_id")
        username = str(payload.get("username") or "").strip().lstrip("@")
        explicit_acc = str(payload.get("account_id") or "").strip()

        if kind == "join":
            inv_url = normalize_invite_url(payload.get("invite_link") or payload.get("url"))
            inv_name = str(payload.get("invite_name") or "").strip()
            acc_id = explicit_acc or _attribute_invite_link(store, inv_url, inv_name)
            rec = {
                "id": f"join_{uuid.uuid4().hex[:10]}",
                "ts": ts,
                "day": day,
                "chat_id": payload.get("chat_id") or store["config"].get("chat_id") or "manual",
                "user_id": user_id,
                "username": username,
                "first_name": str(payload.get("first_name") or ""),
                "account_id": acc_id,
                "invite_link": inv_url,
                "invite_name": inv_name,
                "source": str(payload.get("source") or "manual"),
            }
            added, saved_rec = _add_join_dedup(store, rec)
            save_store(store, store_path)
            return {"ok": True, "type": "join", "duplicate": not added, "record": saved_rec}

        if kind in ("message", "dm"):
            acc_id = explicit_acc or _attribute_user_account(store, user_id=user_id, username=username)
            rec = {
                "id": f"msg_{uuid.uuid4().hex[:10]}",
                "ts": ts,
                "day": day,
                "chat_id": payload.get("chat_id") or "dm",
                "chat_type": str(payload.get("chat_type") or "private"),
                "user_id": user_id,
                "username": username,
                "account_id": acc_id,
                "direction": str(payload.get("direction") or "inbound"),
                "text_preview": str(payload.get("text") or payload.get("note") or "")[:120],
                "source": str(payload.get("source") or "manual"),
            }
            store.setdefault("messages", []).append(rec)
            save_store(store, store_path)
            return {"ok": True, "type": "message", "record": rec}

        if kind == "sale":
            acc_id = explicit_acc or _attribute_user_account(store, user_id=user_id, username=username)
            try:
                amount = float(payload.get("amount_usd") if payload.get("amount_usd") is not None else payload.get("amount") or 0.0)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid amount_usd for sale.") from exc
            rec = {
                "id": f"sale_{uuid.uuid4().hex[:10]}",
                "ts": ts,
                "day": day,
                "user_id": user_id,
                "username": username,
                "account_id": acc_id,
                "amount_usd": round(amount, 2),
                "product": str(payload.get("product") or "").strip(),
                "note": str(payload.get("note") or "").strip()[:160],
                "source": str(payload.get("source") or "manual"),
            }
            store.setdefault("sales", []).append(rec)
            save_store(store, store_path)
            return {"ok": True, "type": "sale", "record": rec}

        raise ValueError(f"Unsupported event type: {kind}")


def _collect_tracked_tg_urls(store: dict[str, Any], bridge: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for u in bridge.get("telegram_urls") or []:
        nu = normalize_invite_url(u)
        if nu and is_telegram_url(nu) and nu not in urls:
            urls.append(nu)
    for u in (store.get("invite_links") or {}).keys():
        nu = normalize_invite_url(u)
        if nu and is_telegram_url(nu) and nu not in urls:
            urls.append(nu)
    def_u = normalize_invite_url(store.get("config", {}).get("default_invite_url"))
    if def_u and is_telegram_url(def_u) and def_u not in urls:
        urls.append(def_u)
    return urls


def _snapshot_metrics_for_url(
    snapshots: list[dict[str, Any]],
    url: str,
    date_from: str,
    date_to: str,
) -> dict[str, Any]:
    url_snaps = [s for s in snapshots if normalize_invite_url(s.get("url")) == url and s.get("subscribers") is not None]
    if not url_snaps:
        return {"current": None, "baseline": None, "delta": 0, "latest": None}
    latest = url_snaps[-1]
    in_win = [s for s in url_snaps if date_from <= str(s.get("day") or "") <= date_to]
    baseline_snap = in_win[0] if in_win else url_snaps[0]
    current = int(latest["subscribers"])
    baseline = int(baseline_snap["subscribers"])
    return {
        "current": current,
        "baseline": baseline,
        "delta": current - baseline,
        "latest": latest,
    }



def _scarlett_creator_ids() -> list[str]:
    """Resolve live model HoleAI creator IDs from state/model_pages.json (fallback to Scarlett Rose)."""
    ids: list[str] = []
    mp_path = ROOT / "state" / "model_pages.json"
    try:
        mp = json.loads(mp_path.read_text(encoding="utf-8"))
        for _mid, page in (mp.get("pages") or {}).items():
            if isinstance(page, dict) and page.get("holeai_id"):
                cid = str(page["holeai_id"]).strip()
                if cid and cid not in ids:
                    ids.append(cid)
                tg_cid = f"tg_{cid}"
                if cid and tg_cid not in ids:
                    ids.append(tg_cid)
    except (OSError, ValueError):
        pass
    if not ids:
        ids = [
            "st_user_3Ik7qAjmpcsggcaIL8XQMxXEorf",
            "tg_st_user_3Ik7qAjmpcsggcaIL8XQMxXEorf",
        ]
    return ids


def _parse_ts_ms(val: Any, fallback_ms: int = 0) -> int:
    if isinstance(val, (int, float)) and val > 0:
        return int(val if val > 10_000_000_000 else val * 1000)
    if isinstance(val, str) and val.strip():
        s = val.strip()
        try:
            return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            pass
    return int(fallback_ms or 0)


def _ms_to_day(ts_ms: int) -> str:
    if ts_ms <= 0:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).date().isoformat()


def _ms_to_iso(ts_ms: int) -> str:
    if ts_ms <= 0:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_live_holeai_and_sales(
    days: int = 7,
    *,
    holeai_db: str | Path | None = None,
    sale_feed_path: str | Path | None = None,
    stacked_month_path: str | Path | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Strictly READ-ONLY metrics from /opt/holeai/data/workspace.sqlite (?mode=ro),
    state/sale_feed.jsonl, and state/stacked_month.json.

    Returns live Telegram DMs to Scarlett + deduplicated PPV Sold ($ & buyers)
    across the requested window, rolling 30d, and all-time.
    """
    days = max(1, min(90, int(days or 7)))
    db_p = Path(holeai_db) if holeai_db is not None else HOLEAI_DB_PATH
    sf_p = Path(sale_feed_path) if sale_feed_path is not None else SALE_FEED_PATH
    sm_p = Path(stacked_month_path) if stacked_month_path is not None else STACKED_MONTH_PATH

    cache_key = (days, str(db_p), str(sf_p), str(sm_p))
    now_mono = time.monotonic()
    if use_cache and cache_key in _HOLEAI_MEMO:
        cached_at, cached_val = _HOLEAI_MEMO[cache_key]
        if now_mono - cached_at < _HOLEAI_MEMO_TTL:
            return json.loads(json.dumps(cached_val))

    today = datetime.now(timezone.utc).date()
    date_to = today.isoformat()
    date_from = (today - timedelta(days=days - 1)).isoformat()
    date_from_30d = (today - timedelta(days=29)).isoformat()

    out: dict[str, Any] = {
        "sqlite_ok": False,
        "sqlite_error": None,
        "dm_fans": 0,
        "dm_new_fans": 0,
        "dm_inbound_messages": 0,
        "dm_fans_30d": 0,
        "dm_new_fans_30d": 0,
        "dm_inbound_messages_30d": 0,
        "dm_fans_all_time": 0,
        "dm_inbound_messages_all_time": 0,
        "recent_dm_threads": [],
        "ppv_sales": 0,
        "ppv_buyers": 0,
        "ppv_usd": 0.0,
        "ppv_gross_usd": 0.0,
        "ppv_sales_30d": 0,
        "ppv_buyers_30d": 0,
        "ppv_usd_30d": 0.0,
        "ppv_sales_all_time": 0,
        "ppv_buyers_all_time": 0,
        "ppv_usd_all_time": 0.0,
        "tg_ppv_sales_all_time": 0,
        "tg_ppv_buyers_all_time": 0,
        "tg_ppv_usd_all_time": 0.0,
        "recent_ppv_sales": [],
        "stacked_month_net_usd": None,
        "stacked_rolling_30d_net_usd": None,
        "stacked_rolling_30d_ppv_usd": None,
        "chat_summary_telegram": None,
    }

    creator_ids = _scarlett_creator_ids()
    tg_convs: dict[str, dict[str, Any]] = {}
    ppv_by_tx: dict[str, dict[str, Any]] = {}

    # 1. Read-only SQLite query against HoleAI workspace.sqlite (?mode=ro ONLY)
    if db_p.is_file():
        conn = None
        try:
            conn = sqlite3.connect(f"file:{db_p}?mode=ro", uri=True, timeout=5)
            cur = conn.cursor()
            placeholders = ",".join("?" for _ in creator_ids)

            # Meta summary cross-check
            for (_mid, raw_m) in cur.execute(
                "SELECT id, data FROM records WHERE kind='meta' AND id LIKE 'chat_loop_summary:%'"
            ):
                try:
                    md = json.loads(raw_m)
                    if str(md.get("creatorId") or "") in creator_ids:
                        tg_meta = (md.get("other") or {}).get("telegram")
                        if isinstance(tg_meta, dict):
                            out["chat_summary_telegram"] = tg_meta
                except (ValueError, TypeError):
                    pass

            # Conversations (filter platform.kind == 'telegram')
            for cid, upd, raw in cur.execute(
                f"SELECT id, updated_at, data FROM records WHERE kind='conversation' AND creator_id IN ({placeholders})",
                creator_ids,
            ):
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                plat = d.get("platform")
                if isinstance(plat, dict) and str(plat.get("kind") or "").lower() == "telegram":
                    linked_ms = _parse_ts_ms(plat.get("linkedAt"), 0)
                    upd_ms = _parse_ts_ms(d.get("updatedAt"), int(upd or 0))
                    fan_obj = d.get("fan") if isinstance(d.get("fan"), dict) else {}
                    tg_convs[str(cid)] = {
                        "conv_id": str(cid),
                        "linked_ms": linked_ms,
                        "updated_ms": upd_ms,
                        "fan_username": str(plat.get("fanUsername") or fan_obj.get("username") or "").lstrip("@"),
                        "fan_user_id": str(plat.get("fanUserId") or plat.get("chatId") or ""),
                        "stage": str((d.get("state") or {}).get("stage") or ""),
                        "purchases": int((d.get("state") or {}).get("purchases") or 0),
                    }

            # Inbound fan messages belonging to Telegram conversations
            first_fan_ms: dict[str, int] = {}
            last_fan_ms: dict[str, int] = {}
            win_fan_convs: set[str] = set()
            win30_fan_convs: set[str] = set()
            win_fan_msgs = 0
            win30_fan_msgs = 0
            all_fan_msgs = 0

            if tg_convs:
                for upd, raw in cur.execute(
                    f"SELECT updated_at, data FROM records WHERE kind='message' AND creator_id IN ({placeholders})",
                    creator_ids,
                ):
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if str(d.get("role") or "").lower() != "fan":
                        continue
                    conv_id = str(d.get("conversationId") or "")
                    if conv_id not in tg_convs:
                        continue
                    ts_ms = _parse_ts_ms(d.get("at"), int(upd or 0))
                    all_fan_msgs += 1
                    if conv_id not in first_fan_ms or (ts_ms > 0 and ts_ms < first_fan_ms[conv_id]):
                        first_fan_ms[conv_id] = ts_ms
                    if conv_id not in last_fan_ms or ts_ms > last_fan_ms[conv_id]:
                        last_fan_ms[conv_id] = ts_ms
                    day_s = _ms_to_day(ts_ms)
                    if day_s and date_from <= day_s <= date_to:
                        win_fan_msgs += 1
                        win_fan_convs.add(conv_id)
                    if day_s and date_from_30d <= day_s <= date_to:
                        win30_fan_msgs += 1
                        win30_fan_convs.add(conv_id)

            # New TG DM fans in window / 30d (by first inbound msg or linkedAt)
            win_new_convs: set[str] = set()
            win30_new_convs: set[str] = set()
            for conv_id, cinfo in tg_convs.items():
                start_ms = first_fan_ms.get(conv_id) or cinfo["linked_ms"] or 0
                start_day = _ms_to_day(start_ms)
                if start_day and date_from <= start_day <= date_to:
                    win_new_convs.add(conv_id)
                    win_fan_convs.add(conv_id)
                if start_day and date_from_30d <= start_day <= date_to:
                    win30_new_convs.add(conv_id)
                    win30_fan_convs.add(conv_id)

            out["dm_fans"] = len(win_fan_convs)
            out["dm_new_fans"] = len(win_new_convs)
            out["dm_inbound_messages"] = win_fan_msgs
            out["dm_fans_30d"] = len(win30_fan_convs)
            out["dm_new_fans_30d"] = len(win30_new_convs)
            out["dm_inbound_messages_30d"] = win30_fan_msgs
            out["dm_fans_all_time"] = len(tg_convs)
            out["dm_inbound_messages_all_time"] = all_fan_msgs

            # Recent active TG DM threads (metadata only, never raw message text)
            thread_rows = []
            for conv_id, cinfo in tg_convs.items():
                lts = last_fan_ms.get(conv_id) or cinfo["updated_ms"] or cinfo["linked_ms"] or 0
                thread_rows.append({
                    "conversation_id": conv_id[:12],
                    "username": cinfo["fan_username"] or (f"tg:{cinfo['fan_user_id'][-4:]}" if cinfo["fan_user_id"] else "fan"),
                    "stage": cinfo["stage"],
                    "purchases": cinfo["purchases"],
                    "last_active_at": _ms_to_iso(lts),
                    "last_active_day": _ms_to_day(lts),
                })
            thread_rows.sort(key=lambda r: r["last_active_at"], reverse=True)
            out["recent_dm_threads"] = thread_rows[:8]

            # PPV sales from stacked_tx (type == ppv_message)
            for rid, upd, raw in cur.execute(
                f"SELECT id, updated_at, data FROM records WHERE kind='stacked_tx' AND creator_id IN ({placeholders})",
                creator_ids,
            ):
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                tx = d.get("transaction") if isinstance(d.get("transaction"), dict) else {}
                tx_type = str(tx.get("type") or d.get("kind") or "").lower()
                if tx_type != "ppv_message":
                    continue
                tx_id = str(rid).strip()
                ts_ms = _parse_ts_ms(tx.get("occurredAt"), int(upd or 0))
                net_usd = round(float(tx.get("netCreatorUnitAmount") or 0) / 100.0, 2)
                gross_usd = round(float(tx.get("paidUnitAmount") or 0) / 100.0, 2)
                buyer_id = str(tx.get("buyerUserId") or "").strip()
                ppv_by_tx[tx_id] = {
                    "tx_id": tx_id,
                    "ts_ms": ts_ms,
                    "ts": _ms_to_iso(ts_ms),
                    "day": _ms_to_day(ts_ms),
                    "net_usd": net_usd,
                    "gross_usd": gross_usd,
                    "buyer_id": buyer_id or f"tx:{tx_id}",
                    "is_tg": False,
                    "channel": "stacked_ppv",
                    "source": "holeai_sqlite",
                }

            # Enrich / add non-simulated purchases & tg_paid_link_sale (exact TG PPV attribution)
            for rid, upd, raw in cur.execute(
                f"SELECT id, updated_at, data FROM records WHERE kind='purchase' AND creator_id IN ({placeholders})",
                creator_ids,
            ):
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if d.get("simulated"):
                    continue
                raw_tx = str(d.get("transactionId") or rid).strip()
                tx_id = raw_tx.split(":", 1)[1] if ":" in raw_tx else raw_tx
                conv_id = str(d.get("conversationId") or "")
                is_tg = conv_id in tg_convs
                ts_ms = _parse_ts_ms(d.get("at"), int(upd or 0))
                price_usd = round(float(d.get("price") or d.get("amountUsd") or 0.0), 2)
                if tx_id in ppv_by_tx:
                    if is_tg:
                        ppv_by_tx[tx_id]["is_tg"] = True
                        ppv_by_tx[tx_id]["channel"] = "telegram_ppv"
                    if conv_id and ppv_by_tx[tx_id]["buyer_id"].startswith("tx:"):
                        ppv_by_tx[tx_id]["buyer_id"] = conv_id
                else:
                    ppv_by_tx[tx_id] = {
                        "tx_id": tx_id,
                        "ts_ms": ts_ms,
                        "ts": _ms_to_iso(ts_ms),
                        "day": _ms_to_day(ts_ms),
                        "net_usd": round(price_usd * 0.9, 2),
                        "gross_usd": price_usd,
                        "buyer_id": conv_id or f"tx:{tx_id}",
                        "is_tg": is_tg,
                        "channel": "telegram_ppv" if is_tg else "ppv",
                        "source": "holeai_sqlite",
                    }

            for rid, upd, raw in cur.execute(
                f"SELECT id, updated_at, data FROM records WHERE kind IN ('tg_paid_link_sale', 'dropfans_sale', 'tip') AND creator_id IN ({placeholders})",
                creator_ids,
            ):
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                tx_id = str(rid).strip()
                conv_id = str(d.get("conversationId") or "")
                ts_ms = _parse_ts_ms(d.get("at"), int(upd or 0))
                gross_usd = round(float(d.get("cents") or 0) / 100.0, 2)
                if tx_id in ppv_by_tx:
                    ppv_by_tx[tx_id]["is_tg"] = True
                    ppv_by_tx[tx_id]["channel"] = "telegram_ppv"
                else:
                    ppv_by_tx[tx_id] = {
                        "tx_id": tx_id,
                        "ts_ms": ts_ms,
                        "ts": _ms_to_iso(ts_ms),
                        "day": _ms_to_day(ts_ms),
                        "net_usd": round(gross_usd * 0.87, 2),
                        "gross_usd": gross_usd,
                        "buyer_id": conv_id or f"tx:{tx_id}",
                        "is_tg": True,
                        "channel": "telegram_ppv",
                        "source": "holeai_sqlite",
                    }

            out["sqlite_ok"] = True
        except (sqlite3.Error, OSError) as exc:
            out["sqlite_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    # 2. Merge state/sale_feed.jsonl (dedup by tx_id; flags channel_telegram)
    if sf_p.is_file():
        try:
            for line in sf_p.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                rtype = str(r.get("type") or "").lower()
                rkind = str(r.get("kind") or "").lower()
                if rtype != "ppv_message" and rkind != "ppv":
                    continue
                tx_id = str(r.get("tx") or r.get("id") or "").strip()
                if not tx_id:
                    continue
                acc = str(r.get("account") or "").strip()
                is_tg_acc = "telegram" in acc.lower()
                ts_ms = _parse_ts_ms(r.get("at"), 0)
                net_usd = round(float(r.get("net") or 0.0), 2)
                if tx_id in ppv_by_tx:
                    if is_tg_acc:
                        ppv_by_tx[tx_id]["is_tg"] = True
                        ppv_by_tx[tx_id]["channel"] = "telegram_ppv"
                    if acc and not ppv_by_tx[tx_id].get("account"):
                        ppv_by_tx[tx_id]["account"] = acc
                else:
                    ppv_by_tx[tx_id] = {
                        "tx_id": tx_id,
                        "ts_ms": ts_ms,
                        "ts": _ms_to_iso(ts_ms),
                        "day": _ms_to_day(ts_ms),
                        "net_usd": net_usd,
                        "gross_usd": net_usd,
                        "buyer_id": f"feed:{acc or tx_id}",
                        "is_tg": is_tg_acc,
                        "channel": "telegram_ppv" if is_tg_acc else "stacked_ppv",
                        "account": acc,
                        "source": "sale_feed",
                    }
        except OSError:
            pass

    # 3. Aggregate PPV metrics for window, 30d, and all-time
    all_ppvs = sorted(ppv_by_tx.values(), key=lambda x: x["ts_ms"], reverse=True)
    win_ppvs = [x for x in all_ppvs if x["day"] and date_from <= x["day"] <= date_to]
    win30_ppvs = [x for x in all_ppvs if x["day"] and date_from_30d <= x["day"] <= date_to]
    tg_ppvs = [x for x in all_ppvs if x.get("is_tg")]

    out["ppv_sales"] = len(win_ppvs)
    out["ppv_buyers"] = len({x["buyer_id"] for x in win_ppvs if x.get("buyer_id")})
    out["ppv_usd"] = round(sum(float(x["net_usd"] or 0.0) for x in win_ppvs), 2)
    out["ppv_gross_usd"] = round(sum(float(x["gross_usd"] or 0.0) for x in win_ppvs), 2)

    out["ppv_sales_30d"] = len(win30_ppvs)
    out["ppv_buyers_30d"] = len({x["buyer_id"] for x in win30_ppvs if x.get("buyer_id")})
    out["ppv_usd_30d"] = round(sum(float(x["net_usd"] or 0.0) for x in win30_ppvs), 2)

    out["ppv_sales_all_time"] = len(all_ppvs)
    out["ppv_buyers_all_time"] = len({x["buyer_id"] for x in all_ppvs if x.get("buyer_id")})
    out["ppv_usd_all_time"] = round(sum(float(x["net_usd"] or 0.0) for x in all_ppvs), 2)

    out["tg_ppv_sales_all_time"] = len(tg_ppvs)
    out["tg_ppv_buyers_all_time"] = len({x["buyer_id"] for x in tg_ppvs if x.get("buyer_id")})
    out["tg_ppv_usd_all_time"] = round(sum(float(x["net_usd"] or 0.0) for x in tg_ppvs), 2)

    out["recent_ppv_sales"] = [
        {
            "tx_id": x["tx_id"],
            "ts": x["ts"],
            "day": x["day"],
            "net_usd": x["net_usd"],
            "gross_usd": x["gross_usd"],
            "channel": x["channel"],
            "account": x.get("account") or ("channel_telegram" if x.get("is_tg") else "stacked"),
            "source": x["source"],
        }
        for x in all_ppvs[:10]
    ]

    # 4. Read state/stacked_month.json for calendar-month & rolling-30d NET context
    if sm_p.is_file():
        try:
            sm = json.loads(sm_p.read_text(encoding="utf-8"))
            if isinstance(sm, dict):
                ict_month = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m")
                m_row = (sm.get("months") or {}).get(ict_month)
                if isinstance(m_row, dict) and m_row.get("net") is not None:
                    out["stacked_month_net_usd"] = round(float(m_row["net"]), 2)
                r30 = sm.get("rolling_30d")
                if isinstance(r30, dict):
                    if r30.get("net") is not None:
                        out["stacked_rolling_30d_net_usd"] = round(float(r30["net"]), 2)
                    by_t = r30.get("by_type") or {}
                    if by_t.get("ppv_message") is not None:
                        out["stacked_rolling_30d_ppv_usd"] = round(float(by_t["ppv_message"]), 2)
        except (OSError, ValueError, TypeError):
            pass

    _HOLEAI_MEMO[cache_key] = (now_mono, json.loads(json.dumps(out)))
    return out


def get_funnel_summary(
    days: int = 7,
    refresh_health: bool = False,
    *,
    store_path: str | Path | None = None,
    include_live_sources: bool | None = None,
) -> dict[str, Any]:
    """Return unified conversion funnel:
      Bio Link Clicks -> Bridge Card Clicks -> Telegram Group Joins -> Telegram DMs to Scarlett -> PPV Sold ($ & Buyers)
    Merges live read-only HoleAI SQLite (?mode=ro), sale_feed.jsonl, and stacked_month.json
    when running on default store (or include_live_sources=True)."""
    days = max(1, min(90, int(days or 7)))
    bridge = fetch_bridge_funnel(days=days)
    date_from = bridge["period"]["from"]
    date_to = bridge["period"]["to"]

    store = load_store(store_path)
    tracked_urls = _collect_tracked_tg_urls(store, bridge)

    link_health: list[dict[str, Any]] = []
    snaps = store.get("subscriber_snapshots") or []

    for u in tracked_urls:
        has_snap = any(normalize_invite_url(s.get("url")) == u for s in snaps)
        if refresh_health or not has_snap:
            h = check_invite_link_health(
                u,
                store_path=store_path,
                record_snapshot=True,
                use_cache=not refresh_health,
            )
            store = load_store(store_path)
            snaps = store.get("subscriber_snapshots") or []
            sm = _snapshot_metrics_for_url(snaps, u, date_from, date_to)
            link_health.append({
                "url": u,
                "ok": h["ok"],
                "status_code": h["status_code"],
                "title": h["title"],
                "extra": h["extra"],
                "subscribers": h["subscribers"],
                "baseline_subscribers": sm["baseline"],
                "joins_delta": sm["delta"],
                "checked_at": h["checked_at"],
                "error": h["error"],
            })
        else:
            sm = _snapshot_metrics_for_url(snaps, u, date_from, date_to)
            latest = sm["latest"] or [s for s in snaps if normalize_invite_url(s.get("url")) == u][-1]
            link_health.append({
                "url": u,
                "ok": bool(latest.get("ok", True)),
                "status_code": latest.get("status_code", 200),
                "title": latest.get("title") or "",
                "extra": f"{latest.get('subscribers')} subscribers" if latest.get("subscribers") is not None else "",
                "subscribers": latest.get("subscribers"),
                "baseline_subscribers": sm["baseline"],
                "joins_delta": sm["delta"],
                "checked_at": latest.get("ts") or "",
                "error": None,
            })

    win_joins = [j for j in (store.get("joins") or []) if date_from <= str(j.get("day") or "") <= date_to]
    win_msgs = [m for m in (store.get("messages") or []) if date_from <= str(m.get("day") or "") <= date_to]
    win_sales = [s for s in (store.get("sales") or []) if date_from <= str(s.get("day") or "") <= date_to]

    visits = int(bridge.get("visits") or 0)
    clicks = int(bridge.get("clicks") or 0)
    us_clicks = int(bridge.get("us_clicks") or 0)

    tracked_joins = len(win_joins)
    snapshot_delta = sum(int(lh.get("joins_delta") or 0) for lh in link_health)
    current_subscribers = sum(int(lh.get("subscribers") or 0) for lh in link_health if lh.get("subscribers") is not None)
    effective_joins = tracked_joins if tracked_joins > 0 else max(0, snapshot_delta)
    joins_source = "bot_events" if tracked_joins > 0 else "tme_snapshot_delta"

    store_messages_count = len(win_msgs)
    store_unique_messagers = len({
        str(m.get("user_id") or m.get("username") or m.get("id"))
        for m in win_msgs
    })
    store_sales_count = len(win_sales)
    store_sales_buyers = len({
        str(s.get("user_id") or s.get("username") or s.get("id"))
        for s in win_sales
    })
    store_sales_revenue_usd = round(sum(float(s.get("amount_usd") or 0.0) for s in win_sales), 2)

    use_live = (store_path is None) if include_live_sources is None else bool(include_live_sources)
    live = read_live_holeai_and_sales(days=days) if use_live else None

    if live and live.get("sqlite_ok"):
        dm_fans = int(live["dm_fans"]) + store_unique_messagers
        dm_new_fans = int(live["dm_new_fans"]) + store_unique_messagers
        dm_inbound_messages = int(live["dm_inbound_messages"]) + store_messages_count
        dm_all_time_fans = int(live["dm_fans_all_time"])
        dm_all_time_messages = int(live["dm_inbound_messages_all_time"])
        dm_step_count = dm_fans
        dm_source = "holeai_sqlite+store" if store_messages_count > 0 else "holeai_sqlite"
    else:
        dm_fans = store_unique_messagers
        dm_new_fans = store_unique_messagers
        dm_inbound_messages = store_messages_count
        dm_all_time_fans = store_unique_messagers
        dm_all_time_messages = store_messages_count
        dm_step_count = store_messages_count
        dm_source = "store"

    if live:
        ppv_sales_count = int(live["ppv_sales"]) + store_sales_count
        ppv_buyers_count = int(live["ppv_buyers"]) + store_sales_buyers
        ppv_revenue_usd = round(float(live["ppv_usd"]) + store_sales_revenue_usd, 2)
        ppv_gross_usd = round(float(live["ppv_gross_usd"]) + store_sales_revenue_usd, 2)
        ppv_30d_sales = int(live["ppv_sales_30d"]) + store_sales_count
        ppv_30d_buyers = int(live["ppv_buyers_30d"]) + store_sales_buyers
        ppv_30d_usd = round(float(live["ppv_usd_30d"]) + store_sales_revenue_usd, 2)
        ppv_all_sales = int(live["ppv_sales_all_time"]) + store_sales_count
        ppv_all_buyers = int(live["ppv_buyers_all_time"]) + store_sales_buyers
        ppv_all_usd = round(float(live["ppv_usd_all_time"]) + store_sales_revenue_usd, 2)
        ppv_source = "holeai_sqlite+sale_feed+store" if store_sales_count > 0 else "holeai_sqlite+sale_feed"
    else:
        ppv_sales_count = store_sales_count
        ppv_buyers_count = store_sales_buyers
        ppv_revenue_usd = store_sales_revenue_usd
        ppv_gross_usd = store_sales_revenue_usd
        ppv_30d_sales = store_sales_count
        ppv_30d_buyers = store_sales_buyers
        ppv_30d_usd = store_sales_revenue_usd
        ppv_all_sales = store_sales_count
        ppv_all_buyers = store_sales_buyers
        ppv_all_usd = store_sales_revenue_usd
        ppv_source = "store"

    def _pct(num: int, den: int) -> float | None:
        return round(num / den * 100.0, 1) if den > 0 else None

    steps = [
        {
            "key": "bio_visits",
            "label": "Bio Link Clicks",
            "count": visits,
            "pct_of_prev": 100.0 if visits > 0 else None,
            "pct_of_top": 100.0 if visits > 0 else None,
        },
        {
            "key": "card_clicks",
            "label": "Bridge Card Clicks",
            "count": clicks,
            "us_clicks": us_clicks,
            "pct_of_prev": _pct(clicks, visits),
            "pct_of_top": _pct(clicks, visits),
        },
        {
            "key": "tg_joins",
            "label": "Telegram Group Joins",
            "count": effective_joins,
            "tracked_joins": tracked_joins,
            "snapshot_delta": snapshot_delta,
            "current_subscribers": current_subscribers,
            "source": joins_source,
            "pct_of_prev": _pct(effective_joins, clicks),
            "pct_of_top": _pct(effective_joins, visits),
        },
        {
            "key": "dm_messages",
            "label": "Telegram DMs to Scarlett",
            "count": dm_step_count,
            "unique_users": dm_fans,
            "new_fans": dm_new_fans,
            "inbound_messages": dm_inbound_messages,
            "all_time_fans": dm_all_time_fans,
            "all_time_messages": dm_all_time_messages,
            "source": dm_source,
            "pct_of_prev": _pct(dm_step_count, effective_joins),
            "pct_of_subs": _pct(dm_fans, current_subscribers),
            "pct_of_top": _pct(dm_step_count, visits),
        },
        {
            "key": "ppv_sold",
            "label": "PPV Sold ($ & Buyers)",
            "count": ppv_sales_count,
            "buyers": ppv_buyers_count,
            "revenue_usd": ppv_revenue_usd,
            "gross_usd": ppv_gross_usd,
            "window_30d": {
                "sales": ppv_30d_sales,
                "buyers": ppv_30d_buyers,
                "revenue_usd": ppv_30d_usd,
            },
            "all_time": {
                "sales": ppv_all_sales,
                "buyers": ppv_all_buyers,
                "revenue_usd": ppv_all_usd,
            },
            "source": ppv_source,
            "pct_of_prev": _pct(ppv_buyers_count, dm_fans),
            "pct_of_top": _pct(ppv_buyers_count, visits),
        },
    ]

    chain_4step = [
        {
            "key": "bridge_clicks",
            "label": "Bio / Bridge Clicks",
            "count": clicks,
            "visits": visits,
            "clicks": clicks,
            "us_clicks": us_clicks,
            "ctr_pct": bridge["card_ctr_pct"],
            "sub": f"{visits} bio visits · {clicks} clicks ({bridge['card_ctr_pct']}% CTR · {us_clicks} US)",
        },
        {
            "key": "tg_joins",
            "label": "Telegram Group Joins",
            "count": effective_joins,
            "current_subscribers": current_subscribers,
            "pct_of_prev": _pct(effective_joins, clicks),
            "source": joins_source,
            "sub": f"+{effective_joins} in {days}d · {current_subscribers} group subs",
        },
        {
            "key": "tg_dms",
            "label": "Telegram DMs to Scarlett",
            "count": dm_fans,
            "new_fans": dm_new_fans,
            "inbound_messages": dm_inbound_messages,
            "all_time_fans": dm_all_time_fans,
            "pct_of_prev": _pct(dm_fans, effective_joins),
            "pct_of_subs": _pct(dm_fans, current_subscribers),
            "source": dm_source,
            "sub": f"{dm_fans} active ({dm_new_fans} new · {dm_inbound_messages} msgs) · {dm_all_time_fans} all-time",
        },
        {
            "key": "ppv_sold",
            "label": "PPV Sold ($ & Buyers)",
            "count": ppv_sales_count,
            "buyers": ppv_buyers_count,
            "revenue_usd": ppv_revenue_usd,
            "sales_30d": ppv_30d_sales,
            "buyers_30d": ppv_30d_buyers,
            "revenue_30d_usd": ppv_30d_usd,
            "sales_all_time": ppv_all_sales,
            "buyers_all_time": ppv_all_buyers,
            "revenue_all_time_usd": ppv_all_usd,
            "pct_of_prev": _pct(ppv_buyers_count, dm_fans),
            "source": ppv_source,
            "sub": (
                f"${ppv_revenue_usd:,.0f} ({ppv_buyers_count} buyers · {ppv_sales_count} PPVs)"
                + (f" · 30d ${ppv_30d_usd:,.0f} ({ppv_30d_buyers}b)" if days < 30 else "")
            ),
        },
    ]

    acc_map: dict[str, dict[str, Any]] = {}
    for acc_id, info in (bridge.get("accounts_by_id") or {}).items():
        acc_map[acc_id] = {
            "account_id": acc_id,
            "page_id": info.get("page_id") or "",
            "name": info.get("name") or "",
            "handle": info.get("handle") or "",
            "enabled": bool(info.get("enabled", True)),
            "human_check": bool(info.get("human_check", False)),
            "adult_flag": bool(info.get("adult_links")),
            "destination_urls": list(info.get("destination_urls") or []),
            "visits": int(info.get("visits") or 0),
            "clicks": int(info.get("clicks") or 0),
            "us_clicks": int(info.get("us_clicks") or 0),
            "card_ctr_pct": info.get("card_ctr_pct") or 0.0,
            "joins": 0,
            "messages": 0,
            "sales": 0,
            "revenue_usd": 0.0,
            "click_to_join_pct": None,
            "join_to_dm_pct": None,
        }

    def _ensure_acc(aid: str) -> dict[str, Any]:
        key = aid or "unattributed"
        if key not in acc_map:
            acc_map[key] = {
                "account_id": key,
                "page_id": "",
                "name": "Unattributed" if key == "unattributed" else key,
                "handle": "",
                "enabled": True,
                "human_check": False,
                "adult_flag": False,
                "destination_urls": [],
                "visits": 0,
                "clicks": 0,
                "us_clicks": 0,
                "card_ctr_pct": 0.0,
                "joins": 0,
                "messages": 0,
                "sales": 0,
                "revenue_usd": 0.0,
                "click_to_join_pct": None,
                "join_to_dm_pct": None,
            }
        return acc_map[key]

    for j in win_joins:
        _ensure_acc(str(j.get("account_id") or "unattributed"))["joins"] += 1
    for m in win_msgs:
        _ensure_acc(str(m.get("account_id") or "unattributed"))["messages"] += 1
    for s in win_sales:
        row = _ensure_acc(str(s.get("account_id") or "unattributed"))
        row["sales"] += 1
        row["revenue_usd"] = round(row["revenue_usd"] + float(s.get("amount_usd") or 0.0), 2)

    accounts_list = list(acc_map.values())
    for row in accounts_list:
        row["click_to_join_pct"] = _pct(row["joins"], row["clicks"])
        row["join_to_dm_pct"] = _pct(row["messages"], row["joins"])
    accounts_list.sort(key=lambda r: (-r["visits"], -r["clicks"], -r["joins"], r["account_id"]))

    bot_token_set = bool(_env_key("TELEGRAM_FUNNEL_BOT_TOKEN"))
    webhook_secret_set = bool(_env_key("TELEGRAM_FUNNEL_WEBHOOK_SECRET"))
    any_human_check = any(w.get("code") == "human_check_on" for w in bridge.get("warnings") or [])
    invite_links_mapped = len(store.get("invite_links") or {})
    any_tme_ok = any(lh.get("ok") for lh in link_health)
    sqlite_ok = bool(live and live.get("sqlite_ok"))

    setup_checklist = [
        {
            "key": "bridge_connected",
            "label": "Bridge link stats connected",
            "done": bool(bridge.get("bridge_ok")),
            "detail": bridge.get("bridge_error") or f"{len(bridge.get('pages') or [])} bridge pages loaded",
        },
        {
            "key": "human_check_off",
            "label": "Bridge Human-Check OFF on all enabled pages",
            "done": not any_human_check,
            "detail": "All enabled pages have human_check=False" if not any_human_check else "Turn off human_check on flagged page(s)",
        },
        {
            "key": "tme_health_tracking",
            "label": "Live t.me subscriber tracking ($0)",
            "done": any_tme_ok,
            "detail": f"{current_subscribers} subscribers tracked across {len(link_health)} link(s)" if any_tme_ok else "No healthy t.me invite link detected",
        },
        {
            "key": "holeai_sqlite_connected",
            "label": "HoleAI live TG DMs & PPV sales (read-only)",
            "done": sqlite_ok,
            "detail": (
                f"{dm_all_time_fans} TG DM fans ({dm_fans} active {days}d) · ${ppv_30d_usd:,.0f} PPV 30d ({ppv_30d_buyers} buyers)"
                if sqlite_ok else (live.get("sqlite_error") if live else "Disabled in isolated test mode")
            ),
        },
        {
            "key": "funnel_bot_token",
            "label": "Dedicated TELEGRAM_FUNNEL_BOT_TOKEN configured",
            "done": bot_token_set,
            "detail": "Configured (isolated from ClaudeJarvisss_bot)" if bot_token_set else "Optional: add TELEGRAM_FUNNEL_BOT_TOKEN to .env for live per-user joins",
        },
        {
            "key": "webhook_secret",
            "label": "Webhook secret (TELEGRAM_FUNNEL_WEBHOOK_SECRET)",
            "done": webhook_secret_set,
            "detail": "Ready at POST /api/telegram-funnel/webhook" if webhook_secret_set else "Optional: set TELEGRAM_FUNNEL_WEBHOOK_SECRET in .env to enable push webhook",
        },
        {
            "key": "per_account_links",
            "label": "Per-account Telegram invite links mapped",
            "done": invite_links_mapped > 0,
            "detail": f"{invite_links_mapped} invite link(s) mapped to IG/FB accounts" if invite_links_mapped else "Create 1 unique invite link per IG account for exact attribution",
        },
    ]

    return {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "days": days,
        "period": bridge["period"],
        "generated_at": _now_iso(),
        "steps": steps,
        "chain_4step": chain_4step,
        "totals": {
            "visits": visits,
            "clicks": clicks,
            "us_clicks": us_clicks,
            "card_ctr_pct": bridge["card_ctr_pct"],
            "us_click_share_pct": bridge["us_click_share_pct"],
            "joins": effective_joins,
            "tracked_joins": tracked_joins,
            "snapshot_joins_delta": snapshot_delta,
            "current_subscribers": current_subscribers,
            "messages": dm_inbound_messages,
            "unique_messagers": dm_fans,
            "dm_fans": dm_fans,
            "dm_new_fans": dm_new_fans,
            "dm_inbound_messages": dm_inbound_messages,
            "dm_fans_all_time": dm_all_time_fans,
            "dm_inbound_messages_all_time": dm_all_time_messages,
            "sales": ppv_sales_count,
            "sales_revenue_usd": ppv_revenue_usd,
            "ppv_sales": ppv_sales_count,
            "ppv_buyers": ppv_buyers_count,
            "ppv_revenue_usd": ppv_revenue_usd,
            "ppv_gross_usd": ppv_gross_usd,
            "ppv_sales_30d": ppv_30d_sales,
            "ppv_buyers_30d": ppv_30d_buyers,
            "ppv_revenue_30d_usd": ppv_30d_usd,
            "ppv_sales_all_time": ppv_all_sales,
            "ppv_buyers_all_time": ppv_all_buyers,
            "ppv_revenue_all_time_usd": ppv_all_usd,
            "stacked_month_net_usd": live.get("stacked_month_net_usd") if live else None,
            "stacked_rolling_30d_net_usd": live.get("stacked_rolling_30d_net_usd") if live else None,
        },
        "accounts": accounts_list,
        "link_health": link_health,
        "subscriber_snapshots": snaps[-30:],
        "bridge_warnings": bridge.get("warnings") or [],
        "setup_checklist": setup_checklist,
        "bot_status": {
            "token_configured": bot_token_set,
            "webhook_secret_configured": webhook_secret_set,
            "poll_enabled": bool(store["config"].get("poll_enabled")),
            "last_update_id": int(store["config"].get("last_update_id") or 0),
            "invite_links_count": invite_links_mapped,
            "invite_links": store.get("invite_links") or {},
        },
        "holeai_live": {
            "sqlite_ok": sqlite_ok,
            "recent_dm_threads": (live.get("recent_dm_threads") or []) if live else [],
            "recent_ppv_sales": (live.get("recent_ppv_sales") or []) if live else [],
            "chat_summary_telegram": live.get("chat_summary_telegram") if live else None,
        },
        "recent_events": {
            "joins": win_joins[-15:][::-1],
            "messages": win_msgs[-15:][::-1],
            "sales": win_sales[-15:][::-1],
        },
    }


def get_compact_chain(days: int = 7, *, use_cache: bool = True) -> dict[str, Any]:
    """Compact memoized (60s) Vincent-only conversion funnel payload for SteerMap & Bird's-Eye."""
    days = max(1, min(90, int(days or 7)))
    now_mono = time.monotonic()
    if use_cache and days in _COMPACT_MEMO:
        ts, payload = _COMPACT_MEMO[days]
        if now_mono - ts < _COMPACT_MEMO_TTL:
            return json.loads(json.dumps(payload))
    full = get_funnel_summary(days=days, refresh_health=False)
    compact = {
        "ok": True,
        "days": full["days"],
        "period": full["period"],
        "generated_at": full["generated_at"],
        "chain_4step": full["chain_4step"],
        "steps": full["steps"],
        "totals": full["totals"],
        "link_health": full["link_health"][:3],
        "recent_ppv_sales": (full.get("holeai_live") or {}).get("recent_ppv_sales", [])[:5],
    }
    _COMPACT_MEMO[days] = (now_mono, json.loads(json.dumps(compact)))
    return compact
