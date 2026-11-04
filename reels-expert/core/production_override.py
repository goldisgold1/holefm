"""Owner Production override (task_v212, Vincent 2026-10-27 22:28 ICT: "No, build sth with claude so i can overrde it").

One ACTIVE Strategy Cluster counts as confirmed Production on one account WITHOUT a Stage A PASS, only on the owner's own
words. A grant creates a clean, protected Production Test whose provenance is the override itself
(production_source_evidence_result = "OWNER_OVERRIDE", production_provenance = "owner_override", owner_override = the
stored quote); no Stage A result, gate_status, evidence_result or A_PASS campaign is written or faked. Because the Test is
an ordinary protected Production row, the EC Factory view, the Production plan writer and EC assignment accept it the same
way they accept an A_PASS Production. A revoke turns the Test off (protected_production false, active false), drops the
cluster's plan allocation and keeps the full audit. Grants and revokes live in state/production_owner_overrides.json.
"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from . import state as S
    from . import funnels as F
    from . import production_factory as PF
except ImportError:  # dashboard / connector import core modules top-level
    import state as S
    import funnels as F
    import production_factory as PF

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "production_owner_overrides.json"
LOCK = ROOT / "state" / ".production_owner_overrides.lock"
SCHEMA = "production-owner-overrides.v1"
PROVENANCE = "owner_override"
EVIDENCE = "OWNER_OVERRIDE"
ICT = timezone(timedelta(hours=7))
_THREAD_LOCK = threading.RLock()


def _stamps() -> dict:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return {"utc": now.isoformat().replace("+00:00", "Z"), "ict": now.astimezone(ICT).strftime("%Y-%m-%d %H:%M ICT")}


def _read() -> dict:
    if not STORE.exists():
        return {"schema_version": SCHEMA, "overrides": []}
    data = json.loads(STORE.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA:
        raise ValueError("unknown production override store schema; nothing changed")
    data.setdefault("overrides", [])
    return data


def _write(data: dict) -> None:
    fd, name = tempfile.mkstemp(dir=STORE.parent, prefix=".production_owner_overrides-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush(); os.fsync(fh.fileno())
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _locked():
    with _THREAD_LOCK:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _id(value) -> str:
    if isinstance(value, dict):
        return str(value.get("id") or value.get("label") or "").strip()
    return str(value or "").strip()


def _label(value) -> str:
    if isinstance(value, dict):
        return str(value.get("label") or value.get("id") or "").strip()
    return str(value or "").strip()


def _words(text) -> str:
    words = str(text or "").strip()
    if len(words) < 3:
        raise ValueError("owner_instruction must be the owner's own words")
    return words[:1000]


def _cluster(cluster_id: str) -> dict:
    try:
        from . import cluster_intelligence as CI
    except ImportError:
        import cluster_intelligence as CI
    row = next((c for c in CI.dataset().get("clusters") or [] if str(c.get("id")) == cluster_id), None)
    if row is None:
        raise ValueError(f"Cluster not found: {cluster_id}")
    status = str(row.get("label") or "").split("|")[0].strip()
    if status.upper().startswith(("MERGED", "FROZEN", "ARCHIVED")):
        raise ValueError(f"Cluster {cluster_id} is not active ({status})")
    return row


def _dead(c: dict) -> bool:
    return bool(c.get("archived") or c.get("failed") or c.get("active") is False)


def list_overrides(profile_id: str | None = None, *, active: bool | None = None) -> list[dict]:
    rows = _read()["overrides"]
    return [r for r in rows if (not profile_id or r.get("profile_id") == profile_id)
            and (active is None or bool(r.get("active")) == active)]


def active_campaign_ids() -> dict:
    """{campaign_id: override record} for every active override."""
    return {r["campaign_id"]: r for r in list_overrides(active=True) if r.get("campaign_id")}


def annotate_factory(factory: dict, profile_id: str) -> dict:
    """Flag every factory cluster card: owner_override true + the quote, or provenance A_PASS."""
    if not isinstance(factory, dict):
        return factory
    by_camp = active_campaign_ids()
    for card in factory.get("clusters") or []:
        hit = next((by_camp[t] for t in card.get("test_ids") or [] if t in by_camp), None)
        card["owner_override"] = bool(hit)
        card["provenance"] = PROVENANCE if hit else "A_PASS"
        if hit:
            card["override"] = {k: hit.get(k) for k in ("override_id", "campaign_id", "granted_at_ict", "granted_by",
                                                         "owner_instruction", "reason")}
    factory["owner_overrides"] = [{k: r.get(k) for k in ("override_id", "cluster_id", "format", "campaign_id", "active",
                                                         "granted_at_ict", "owner_instruction", "revoked_at_ict")}
                                  for r in list_overrides(profile_id)]
    return factory


def _base_test(profile_id: str, cluster_id: str, fmt: str) -> dict | None:
    rows = [c for c in S.get_campaigns()
            if str(c.get("profile_id") or "") == profile_id and c.get("evidence_domain", "reel") == "reel"
            and _id(c.get("strategy_cluster")) == cluster_id and c.get("ofm_stage") != "production" and not c.get("archived")
            and (not fmt or _label(c.get("format")).lower() == fmt.lower() or _id(c.get("format")).lower() == fmt.lower())]
    rows.sort(key=lambda c: str(c.get("updated") or c.get("created") or ""))
    return rows[-1] if rows else None


def grant(profile_id: str, cluster_id: str, *, owner_instruction: str, reason: str, request_id: str,
          granted_by: str, format: str = "") -> dict:
    words, pid, cid, fmt = _words(owner_instruction), str(profile_id or "").strip(), str(cluster_id or "").strip(), str(format or "").strip()
    if not pid or not cid:
        raise ValueError("profile_id and cluster_id are required")
    with S.campaigns_lock(), _locked():
        data = _read()
        prior = next((r for r in data["overrides"] if r.get("request_id") == request_id), None)
        if prior:
            return {**prior, "replayed": True}
        live = next((r for r in data["overrides"] if r.get("active") and r["profile_id"] == pid and r["cluster_id"] == cid), None)
        if live:
            return {**live, "already_active": True}
        prof = F.profile(pid)
        if not prof:
            raise ValueError("Account not found")
        cluster = _cluster(cid)
        for c in S.get_campaigns():
            if (str(c.get("profile_id") or "") == pid and c.get("ofm_stage") == "production" and c.get("protected_production")
                    and _id(c.get("strategy_cluster")) == cid and not _dead(c)):
                raise ValueError(f"{cid} is already confirmed Production on this account ({c.get('id')}); no override needed")
        base = _base_test(pid, cid, fmt)
        if not fmt and not base:
            raise ValueError(f"format is required: this account has no Test or Qualification for {cid}")
        fmt_value = ({"label": fmt} if fmt and not (base and _label(base.get("format")).lower() == fmt.lower())
                     else dict(base.get("format") or {}))
        src = base or {}
        cluster_value = {"id": cid, "label": _label(src.get("strategy_cluster")) if base else
                         str(cluster.get("label") or cid).split("|")[-1].strip()}
        stamp = _stamps()
        override_id = "PO-" + time.strftime("%Y%m%d%H%M%S", time.gmtime()) + "-" + cid
        camp = F.create_campaign({
            "name": f"{cluster_value['label'] or cid} x {_label(fmt_value)} · Production (owner override)",
            "profile_id": pid, "platform": src.get("platform") or prof.get("platform"), "mode": "next_n",
            "evidence_domain": "reel", "ofm_stage": "production", "account_role": "production",
            "icp": src.get("icp") or {}, "position": src.get("position") or {}, "brand_core": src.get("brand_core") or {},
            "face": src.get("face") or {}, "relationship_role": src.get("relationship_role") or {},
            "strategy_cluster": cluster_value, "format": fmt_value,
        })
        quote = {"override_id": override_id, "provenance": PROVENANCE, "owner_instruction": words, "reason": str(reason or "")[:500],
                 "request_id": request_id, "granted_by": granted_by, "granted_at_utc": stamp["utc"], "granted_at_ict": stamp["ict"],
                 "based_on_test_id": src.get("id"), "note": "No Stage A PASS: Production by owner override (not A_PASS)."}
        camp.update({"protected_production": True, "production_source_test_id": src.get("id") or PROVENANCE,
                     "production_source_evidence_result": EVIDENCE, "production_provenance": PROVENANCE,
                     "owner_override": quote, "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
        camp = S.upsert_campaign(camp)
        record = {"override_id": override_id, "profile_id": pid, "cluster_id": cid, "format": _label(fmt_value),
                  "campaign_id": camp["id"], "based_on_test_id": src.get("id"), "active": True,
                  "granted_at_utc": stamp["utc"], "granted_at_ict": stamp["ict"], "granted_by": granted_by,
                  "owner_instruction": words, "reason": str(reason or "")[:500], "request_id": request_id}
        data["overrides"].append(record)
        _write(data)
        return dict(record)


def revoke(*, owner_instruction: str, reason: str, request_id: str, revoked_by: str, override_id: str = "",
           profile_id: str = "", cluster_id: str = "") -> dict:
    words = _words(owner_instruction)
    with S.campaigns_lock(), _locked():
        data = _read()
        prior = next((r for r in data["overrides"] if r.get("revoke_request_id") == request_id), None)
        if prior:
            return {**prior, "replayed": True}
        rec = next((r for r in data["overrides"] if r.get("active") and (
            (override_id and r["override_id"] == override_id) or
            (not override_id and r["profile_id"] == profile_id and r["cluster_id"] == cluster_id))), None)
        if rec is None:
            raise ValueError("No active owner override matches (override_id, or profile_id + cluster_id)")
        stamp = _stamps()
        camp = S.get_campaign(rec["campaign_id"])
        if camp and not camp.get("archived"):
            quote = dict(camp.get("owner_override") or {})
            quote.update(revoked_at_utc=stamp["utc"], revoked_at_ict=stamp["ict"], revoked_by=revoked_by,
                         revoke_instruction=words, revoke_reason=str(reason or "")[:500])
            camp.update({"protected_production": False, "active": False, "owner_override": quote,
                         "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
            S.upsert_campaign(camp)
        plan = PF._load()
        acct = plan["accounts"].get(rec["profile_id"])
        dropped = None
        if acct:
            rows = acct.get("cluster_allocations") or []
            dropped = next((r for r in rows if str(r.get("cluster_id")) == rec["cluster_id"]), None)
            if dropped:
                acct["cluster_allocations"] = [r for r in rows if r is not dropped]
                acct["history"] = (acct.get("history") or [])[-49:] + [{
                    "at": stamp["utc"], "by": revoked_by, "request_id": request_id, "reason": "owner override revoked: " + str(reason or "")[:400],
                    "owner_instruction": words[:300], "from": {"cluster_allocation": dropped}, "to": {"cluster_allocation": None}}]
                PF._save(plan)
        rec.update(active=False, revoked_at_utc=stamp["utc"], revoked_at_ict=stamp["ict"], revoked_by=revoked_by,
                   revoke_instruction=words, revoke_reason=str(reason or "")[:500], revoke_request_id=request_id,
                   dropped_allocation=dropped)
        _write(data)
        return dict(rec)
