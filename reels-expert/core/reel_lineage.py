"""Immutable creative lineage for published Reels.

Every owned Reel that participates in an Iterative OFM test must resolve to the
exact account, test, Position, Brand Core, Strategy Cluster, Format, Execution
Concept and Reel Variant that produced it.  Unknown values stay unknown.  A
record is eligible for test scoring only when every required link is present.
"""
from __future__ import annotations

import hashlib
import json
import marshal
import os
import sys
import threading
import time
import types
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

try:
    from . import state as S
except ImportError:
    import state as S


ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "state" / "reel_lineage.json"
SCHEMA_VERSION = "reel-lineage.v1"

REQUIRED_FIELDS = (
    "profile_id",
    "test_id",
    "position_id",
    "brand_core_id",
    "strategy_cluster_id",
    "format_id",
    "execution_concept_id",
    "reel_variant_id",
)
LOCKED_FIELDS = REQUIRED_FIELDS + ("test_version", "campaign_version", "creative_revision", "creative_digest")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _load() -> dict:
    if not REGISTRY_PATH.exists():
        return {"schema_version": SCHEMA_VERSION, "records": []}
    try:
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except Exception:
        raw = {}
    return {"schema_version": SCHEMA_VERSION, "records": list(raw.get("records") or [])}


# speed2-1203 (40-account stress test, Dec 3): funnels._owned_reel_measurements calls records() once per Test,
# and each call re-parsed the whole reel_lineage.json (10% of slot_plan at 40 accounts).
# One parse per process while the file is unchanged, the same rule as state.py's campaigns memo:
# - keyed on (path, device, inode, size, mtime_ns, ctime_ns). Any write changes ctime (os.replace also the inode) and ctime cannot
#   be set back, so a changed file is always re-read;
# - stored only when the file did not change while being read and has been still for _MEMO_SETTLE_S (two writes in one clock tick
#   cannot hide);
# - readers get private copies of the rows they asked for (marshal of plain JSON values), so a caller that edits them cannot
#   touch the memo. Writers (_bind_locked) still read the file itself through _load();
# - it lives in sys.modules, so `reel_lineage` and `core.reel_lineage` in one process share one parse.
_LINEAGE_MEMO = sys.modules.setdefault(
    "_reels_lineage_memo", types.SimpleNamespace(key=None, rows=None, lock=threading.Lock()))
_MEMO_SETTLE_S = 1.0

def _memo_key(path):
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return (str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns), st


def _read_records():
    """(rows, shared). shared=True: the memo's one parse, READ ONLY (copy what you hand out). shared=False: a fresh _load()."""
    key, st = _memo_key(REGISTRY_PATH)
    if key is not None:
        with _LINEAGE_MEMO.lock:
            if _LINEAGE_MEMO.key == key:
                return _LINEAGE_MEMO.rows, True
    rows = _load()["records"]
    after, _ = _memo_key(REGISTRY_PATH)
    if key is None or after != key or time.time() - st.st_ctime_ns / 1e9 < _MEMO_SETTLE_S:
        return rows, False            # missing, changed while reading, or still being written: no memo
    if not all(isinstance(r, dict) for r in rows):
        return rows, False            # odd shape: the old behaviour exactly, no memo
    try:
        marshal.dumps(rows)
    except ValueError:                # not plain JSON values
        return rows, False
    with _LINEAGE_MEMO.lock:
        _LINEAGE_MEMO.key, _LINEAGE_MEMO.rows = key, rows
    return rows, True


def _save(data: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def canonical_url(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return raw.rstrip("/")
        path = parts.path.rstrip("/")
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))
    except Exception:
        return raw.rstrip("/")


def _value_id(value) -> str | None:
    if isinstance(value, dict):
        value = value.get("id") or value.get("key") or value.get("name") or value.get("label")
    text = str(value or "").strip()
    return text or None


def _key(profile_id: str, reel_url: str) -> str:
    return f"{str(profile_id or '').strip()}::{canonical_url(reel_url)}"


def _lineage_id(profile_id: str, reel_url: str) -> str:
    digest = hashlib.sha256(_key(profile_id, reel_url).encode("utf-8")).hexdigest()[:16]
    return f"RL-{digest}"


def validate(record: dict) -> dict:
    missing = [field for field in REQUIRED_FIELDS if not _value_id(record.get(field))]
    if not canonical_url(record.get("reel_url")):
        missing.insert(0, "reel_url")
    evidence_domain = str(record.get("evidence_domain") or "reel").strip().lower()
    if evidence_domain not in {"reel", "carousel"}:
        missing.append("valid_evidence_domain")
    return {
        "valid": not missing,
        "status": "complete" if not missing else "incomplete",
        "missing": missing,
        "score_eligible": not missing,
        "reel_ofm_eligible": not missing and evidence_domain == "reel",
    }


def records(profile_id: str | None = None, test_id: str | None = None) -> list[dict]:
    rows, shared = _read_records()   # speed2-1203: filter the shared parse, copy only what is returned
    if profile_id:
        rows = [r for r in rows if str(r.get("profile_id")) == str(profile_id)]
    if test_id:
        rows = [r for r in rows if str(r.get("test_id")) == str(test_id)]
    return [marshal.loads(marshal.dumps(r)) for r in rows] if shared else list(rows)


def get(profile_id: str, reel_url: str) -> dict | None:
    wanted = _key(profile_id, reel_url)
    return next((r for r in records() if _key(r.get("profile_id"), r.get("reel_url")) == wanted), None)


def bind(payload: dict, *, owner_approved: bool = False,
         _pending_campaign: dict | None = None) -> dict:
    """Validate the authoritative account while holding the Test writer lock.

    A new Test may bind its initial Reels before its first save, but only the
    creation path supplies the explicit pending declaration under this lock.
    Ordinary API calls cannot attach evidence to an unknown or reassigned Test.
    """
    with S.campaigns_lock():
        incoming = dict(payload or {})
        current = get(_value_id(incoming.get("profile_id")),
                      incoming.get("reel_url") or incoming.get("url")) or {}
        test_id = _value_id(incoming.get("test_id")) or _value_id(current.get("test_id"))
        if test_id:
            camp = S.get_campaign(test_id)
            if camp is None:
                pending = _pending_campaign or {}
                if pending.get("id") != test_id:
                    raise ValueError("Test is unavailable; reload before binding Reel evidence")
                camp = pending
            if camp.get("archived"):
                raise ValueError("Restore the Test before binding Reel evidence")
            if _value_id(incoming.get("profile_id")) != _value_id(camp.get("profile_id")):
                raise ValueError("Test account changed; reload before binding Reel evidence")
            version = incoming.get("test_version")
            if version is not None and str(version) != str(camp.get("test_version") or camp.get("ofm_version") or 1):
                raise ValueError("Test version changed; reload before binding Reel evidence")
        return _bind_locked(incoming, owner_approved=owner_approved)


def _bind_locked(payload: dict, *, owner_approved: bool = False) -> dict:
    """Create or enrich one Reel lineage record.

    Filling a previously unknown field is safe.  Replacing a known parent or
    creative identifier creates a new revision and requires owner approval.
    """
    incoming = dict(payload or {})
    profile_id = _value_id(incoming.get("profile_id"))
    reel_url = canonical_url(incoming.get("reel_url") or incoming.get("url"))
    if not profile_id or not reel_url:
        raise ValueError("profile_id and reel_url are required")
    incoming["profile_id"] = profile_id
    incoming["reel_url"] = reel_url
    for field in LOCKED_FIELDS:
        if field in incoming:
            incoming[field] = _value_id(incoming.get(field))

    data = _load()
    wanted = _key(profile_id, reel_url)
    idx = next((i for i, row in enumerate(data["records"])
                if _key(row.get("profile_id"), row.get("reel_url")) == wanted), None)
    current = data["records"][idx] if idx is not None else {}
    conflicts = []
    for field in LOCKED_FIELDS:
        old, new = _value_id(current.get(field)), _value_id(incoming.get(field))
        if old and new and old != new:
            conflicts.append({"field": field, "from": old, "to": new})
    if conflicts and not owner_approved:
        fields = ", ".join(c["field"] for c in conflicts)
        raise PermissionError(f"owner approval required to revise Reel lineage: {fields}")

    now = _now()
    merged = dict(current)
    for key, value in incoming.items():
        if value not in (None, "", [], {}):
            merged[key] = value
    merged.update({
        "schema_version": SCHEMA_VERSION,
        "id": current.get("id") or _lineage_id(profile_id, reel_url),
        "profile_id": profile_id,
        "reel_url": reel_url,
        "updated_at": now,
    })
    merged["evidence_domain"] = str(merged.get("evidence_domain") or "reel").strip().lower()
    merged.setdefault("created_at", now)
    history = list(current.get("revision_history") or [])
    if conflicts:
        history.append({"at": now, "changes": conflicts,
                        "reason": str(incoming.get("revision_reason") or "owner-approved lineage revision")})
    merged["revision_history"] = history
    sources = list(current.get("provenance") or [])
    source = str(incoming.get("source") or "manual")
    if not sources or sources[-1].get("source") != source:
        sources.append({"source": source, "at": now})
    merged["provenance"] = sources
    verdict = validate(merged)
    merged.update({"status": verdict["status"], "missing": verdict["missing"],
                   "score_eligible": verdict["score_eligible"],
                   "reel_ofm_eligible": verdict["reel_ofm_eligible"]})
    if idx is None:
        data["records"].append(merged)
    else:
        data["records"][idx] = merged
    _save(data)
    return merged


def campaign_payload(profile_id: str, reel_url: str, campaign: dict, variant: dict,
                     *, supplemental: dict | None = None, source: str = "campaign_assignment") -> dict:
    """Build lineage from an explicit campaign/variant assignment without inventing blanks."""
    extra = supplemental or {}
    cluster = campaign.get("strategy_cluster") or {}
    fmt = campaign.get("format") or {}
    position = campaign.get("position") or campaign.get("position_id")
    brand_core = campaign.get("brand_core") or campaign.get("brand_core_id")
    return {
        "profile_id": profile_id,
        "account_id": profile_id,
        "reel_url": reel_url,
        "evidence_domain": extra.get("evidence_domain") or campaign.get("evidence_domain") or "reel",
        "platform_post_id": extra.get("platform_post_id"),
        "published_at": extra.get("published_at"),
        "delivery_mode": extra.get("delivery_mode"),
        "paid": extra.get("paid"),
        "test_id": campaign.get("id"),
        "test_version": campaign.get("test_version") or campaign.get("ofm_version"),
        "position_id": extra.get("position_id") or _value_id(position),
        "brand_core_id": extra.get("brand_core_id") or _value_id(brand_core),
        "strategy_cluster_id": extra.get("strategy_cluster_id") or _value_id(cluster),
        "format_id": extra.get("format_id") or _value_id(fmt),
        "execution_concept_id": extra.get("execution_concept_id") or variant.get("execution_concept_id"),
        "reel_variant_id": extra.get("reel_variant_id") or variant.get("reel_variant_id") or variant.get("version"),
        "queue_item_id": extra.get("queue_item_id"),
        "generation_plan_id": extra.get("generation_plan_id"),
        "campaign_version": extra.get("campaign_version") or variant.get("version"),
        "creative_revision": extra.get("creative_revision"),
        "creative_digest": extra.get("creative_digest"),
        "source": source,
    }


def bind_campaign(profile_id: str, reel_url: str, campaign: dict, variant: dict,
                  *, supplemental: dict | None = None, owner_approved: bool = False,
                  source: str = "campaign_assignment", _pending_campaign: dict | None = None) -> dict:
    return bind(campaign_payload(profile_id, reel_url, campaign, variant,
                                 supplemental=supplemental, source=source),
                owner_approved=owner_approved, _pending_campaign=_pending_campaign)


def coverage(profile_id: str | None = None, test_id: str | None = None) -> dict:
    rows = records(profile_id=profile_id, test_id=test_id)
    complete = [r for r in rows if validate(r)["valid"]]
    missing: dict[str, int] = {}
    for row in rows:
        for field in validate(row)["missing"]:
            missing[field] = missing.get(field, 0) + 1
    return {"records": len(rows), "complete": len(complete), "incomplete": len(rows) - len(complete),
            "coverage_pct": round(len(complete) / len(rows) * 100, 2) if rows else None,
            "missing_fields": missing}
