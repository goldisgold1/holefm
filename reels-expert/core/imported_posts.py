"""Imported published posts: canonical records for Instagram Reels that are live and exactly matched to Zernio but have
no EC/RV lineage (yet). Owner 2026-10-19: record reported metrics (organic US share / USR, profile visits) for these
posts WITHOUT inventing EC/RV/Test bindings and WITHOUT re-scoring any historical Test.

- Identity: provider "zernio" + provider account id + provider post id (Zernio's post id, My Reels `late_post_id`).
  Saving again for the same identity updates that one record; there are never duplicates.
- Exact matching: the post must be in that account's My Reels (Zernio) feed with the same Instagram shortcode AND the
  same Zernio post id; the record stores the Instagram link, the Zernio feed id, the Instagram (platform) post id and
  the post's current sync status. Anything that does not match exactly is refused.
- Manual (reported) metrics are kept per metric with provenance (who, source, when, note) and a change history.
  Provider metrics are stored separately as a snapshot of the Zernio feed at save time. Views are never used as reach.
- Not supplied = blank (absent), never zero. Nothing here touches Tests, scoring, lineage, generation or publishing.
The store is state/imported_posts.json.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import stat
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    from . import state as S, reel_lineage as RLN
except ImportError:
    import state as S
    import reel_lineage as RLN

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "imported_posts.json"
LOCK = ROOT / "state" / ".imported_posts.lock"
SCHEMA = "imported-posts.v1"
# Manual metrics accepted here: what was reported, in its own units. Views stay views (not reach).
MANUAL = {"usr_pct": ("Organic US share (USR) %", 0, 100), "profile_visits": ("Profile visits", 0, None),
          "views": ("Views (reported)", 0, None), "reach": ("Accounts reached (reported)", 0, None)}
SHORTCODE = re.compile(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]{5,40})")
HEX_ID = re.compile(r"^[0-9a-f]{24}$")
_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema_version": SCHEMA, "posts": {}}
    if not isinstance(data, dict) or not isinstance(data.get("posts"), dict):
        raise ValueError("imported_posts.json is malformed; nothing was changed")
    return data


def _keep_access(target, temp) -> None:
    try:
        os.chmod(temp, stat.S_IMODE(os.stat(target).st_mode))
    except FileNotFoundError:
        os.chmod(temp, 0o640)
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(target, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".imported_posts-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        _keep_access(STORE, name)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _locked():
    with _LOCK:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as handle:
            if fcntl:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def shortcode(url: str) -> str | None:
    m = SHORTCODE.search(str(url or ""))
    return m.group(1) if m else None


def _profile_for(account_id: str) -> str | None:
    try:
        profiles = json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8")).get("profiles") or []
    except Exception:
        return None
    hit = next((p for p in profiles if p.get("zernio_account_id") == account_id), None)
    return (hit or {}).get("id")


def _feed_post(profile_id: str, account_id: str, code: str, post_id: str) -> tuple[dict, dict]:
    feed = S.get_my_reels(profile_id) or {}
    if feed.get("account_id") and feed["account_id"] != account_id:
        raise ValueError("this account's My Reels feed belongs to a different Zernio account")
    same_code = [r for r in feed.get("reels") or [] if shortcode(r.get("url")) == code]
    if not same_code:
        raise ValueError(f"no post with Instagram code {code} in this account's My Reels (Zernio) feed; refresh My Reels first")
    exact = [r for r in same_code if r.get("late_post_id") == post_id]
    if not exact:
        raise ValueError(f"Instagram code {code} is in My Reels, but with Zernio post id {same_code[0].get('late_post_id')}, not {post_id}")
    return exact[0], feed


def _clean_manual(raw: dict) -> dict:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("give at least one reported metric")
    unknown = set(raw) - set(MANUAL)
    if unknown:
        raise ValueError("unknown metrics: " + ", ".join(sorted(unknown)) + "; accepted: " + ", ".join(MANUAL))
    out = {}
    for k, v in raw.items():
        if v is None or v == "":
            continue                                   # not supplied = blank, never zero
        if isinstance(v, bool):
            raise ValueError(f"{k} must be a number")
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{k} must be a number") from None
        lo, hi = MANUAL[k][1], MANUAL[k][2]
        if not math.isfinite(f) or f < lo or (hi is not None and f > hi):
            raise ValueError(f"{k} must be between {lo} and {hi}" if hi is not None else f"{k} cannot be negative")
        out[k] = round(f, 4)
    if not out:
        raise ValueError("every metric given was blank; nothing to save")
    return out


def upsert(record: dict, *, actor: str) -> dict:
    """Create or update the canonical record for one exactly-matched Zernio post. Idempotent: the same values again
    change nothing; a changed value is kept with its previous value in history."""
    if not isinstance(record, dict):
        raise ValueError("record is an object")
    url = str(record.get("instagram_url") or "").strip()
    code = shortcode(url)
    if not code:
        raise ValueError("instagram_url must be an Instagram Reel/post link")
    account_id = str(record.get("provider_account_id") or "").strip().lower()
    post_id = str(record.get("provider_post_id") or "").strip().lower()
    if not HEX_ID.fullmatch(account_id) or not HEX_ID.fullmatch(post_id):
        raise ValueError("provider_account_id and provider_post_id are Zernio ids (24 hex characters)")
    profile_id = record.get("profile_id") or _profile_for(account_id)
    if not profile_id:
        raise ValueError("no Marketing account is connected to this Zernio account")
    post, feed = _feed_post(profile_id, account_id, code, post_id)
    status = str(record.get("status") or "").strip().lower() or None
    current = {"sync_status": post.get("sync_status"), "error": post.get("error")}
    if status and status not in ("live", "published") and post.get("sync_status") == "synced":
        raise ValueError(f"status '{status}' disagrees with Zernio (synced, live); refresh My Reels before recording a different status")
    manual = _clean_manual(record.get("metrics") or {})
    source = str(record.get("source") or "").strip()[:300]
    if not source:
        raise ValueError("say where the reported numbers come from (source)")
    measured_at = str(record.get("measured_at") or "").strip()[:40] or None
    note = str(record.get("note") or "").strip()[:1000]
    key = f"zernio:{account_id}:{post_id}"
    with _locked():
        data = _read()
        row = data["posts"].get(key)
        created = row is None
        if created:
            row = {"id": "IMP-" + post_id[-12:], "key": key, "provider": "zernio", "provider_account_id": account_id,
                   "provider_post_id": post_id, "created_at": _now(), "created_by": str(actor)[:80], "manual": {}, "history": []}
            data["posts"][key] = row
        before = copy.deepcopy(row)
        row.update(instagram_url=RLN.canonical_url(post.get("url") or url), shortcode=code, profile_id=profile_id,
                   handle=feed.get("handle"), zernio_feed_id=post.get("id"), platform_post_id=post.get("platform_post_id"),
                   published_at=post.get("published_at"))
        st = {"value": "live" if post.get("sync_status") == "synced" else (post.get("sync_status") or "unknown"), **current}
        if {k: v for k, v in (row.get("status") or {}).items() if k != "checked_at"} != st:
            row["status"] = {**st, "checked_at": _now()}
        changed = []
        for k, v in manual.items():
            old = row["manual"].get(k)
            if old and old["value"] == v:
                continue
            row["manual"][k] = {"value": v, "label": MANUAL[k][0], "source": source, "by": str(actor)[:80], "at": _now(),
                                "measured_at": measured_at, "note": note, "previous": old}
            changed.append(k)
        # Provider numbers are a separate snapshot; reported numbers never overwrite them.
        prov = {k: post.get("metrics", {}).get(k) for k in ("views", "reach", "impressions", "likes", "comments", "shares", "saves",
                                                            "profileViews", "follows", "reelsSkipRate", "igReelsAvgWatchTime")}
        if row.get("provider_metrics", {}).get("values") != prov:
            row["provider_metrics"] = {"values": prov, "source": "Zernio My Reels feed", "feed_updated_at": feed.get("updated_at"), "at": _now()}
        if changed or created:
            row["history"].append({"at": _now(), "by": str(actor)[:80], "event": "created" if created else "metrics_updated",
                                   "metrics": changed, "source": source})
            row["history"] = row["history"][-100:]
        if row != before:
            row["updated_at"] = _now()
            _write(data)
        return {"record": copy.deepcopy(row), "created": created, "changed_metrics": changed, "unchanged": row == before}


def usr_reading(row: dict, *, geo_basis: str = "unknown", read_age_hours=None) -> dict | None:
    """The USR feedback loop's reading for this post (core/usr_evidence.ingest record), or None without a reported USR.
    Reach is Zernio's accounts-reached number (never views). Geography basis stays 'unknown' unless stated, so the post
    enters the complete result history; it can only become a positive-library signal once every rule there is met."""
    usr = (row.get("manual") or {}).get("usr_pct")
    if not usr:
        return None
    reach = (row.get("provider_metrics") or {}).get("values", {}).get("reach")
    return {"profile_id": row["profile_id"], "reel_url": row["instagram_url"], "published_at": row.get("published_at"),
            "post_ref": row["id"], "account": ("@" + row["handle"]) if row.get("handle") else None,
            "reading": {"captured_at": usr.get("measured_at") or usr["at"], "us_pct": usr["value"], "reach": reach,
                        "views": ((row.get("manual") or {}).get("views") or {}).get("value"), "read_age_hours": read_age_hours,
                        "profile_visits": ((row.get("manual") or {}).get("profile_visits") or {}).get("value"),   # READFIX ap1130
                        "geo_basis": geo_basis, "source": f"imported post {row['id']}: {usr.get('source')}"}}


def get(provider_account_id: str, provider_post_id: str) -> dict | None:
    return copy.deepcopy(_read()["posts"].get(f"zernio:{str(provider_account_id).lower()}:{str(provider_post_id).lower()}"))


def records(profile_id: str | None = None) -> list[dict]:
    rows = list(_read()["posts"].values())
    return [copy.deepcopy(r) for r in rows if profile_id in (None, r.get("profile_id"))]


def by_url() -> dict:
    """Canonical Instagram URL -> record, for the Reel Library."""
    return {r["instagram_url"]: r for r in records()}
