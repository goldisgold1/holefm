"""Operator-editable weekly production plans for Stage A-passing Reel clusters.

The registry stores plans only: output quotas, read age and per-cluster Reel
allocations.  Measured metrics, test results, protected Production status and
stage transitions remain in campaign/lineage evidence and cannot be written
through this module.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

try:
    from . import test_design as TD
except ImportError:  # dashboard imports ``core`` modules as top-level modules
    import test_design as TD


def _qualification_design() -> dict:
    """The current Qualification Test design (ECs, RVs per EC, Reels); a setting, not code."""
    return TD.get()["stages"]["account_qualification"]


ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "state" / "production_factory.json"
SCHEMA_VERSION = "production-factory.v1"

EDITABLE_TARGETS = {
    "weekly_reel_target",
    "fresh_ec_target",
    "variant_reel_target",
    "read_age_days",
    "notes",
}
REQUESTED_STATES = {"active", "paused", "retirement_requested"}
DIRECT_COPY_STAGES = {"account_qualification", "stage_a"}
FACTORY_MIX = (
    ("faithful_adaptation", "Faithful adaptations", 70),
    ("source_mechanic_remix", "Evidence-linked remixes", 20),
    ("original_creative", "Evidence-linked originals", 10),
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _load() -> dict:
    if not REGISTRY_PATH.exists():
        return {"schema_version": SCHEMA_VERSION, "accounts": {}}
    try:
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except Exception:
        raw = {}
    accounts = raw.get("accounts") if isinstance(raw.get("accounts"), dict) else {}
    return {"schema_version": SCHEMA_VERSION, "accounts": accounts}


def _save(data: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{REGISTRY_PATH.name}.", suffix=".tmp", dir=str(REGISTRY_PATH.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(temp_name, REGISTRY_PATH)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _integer(value: Any, field: str, *, minimum: int = 0, maximum: int = 999) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a whole number")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number") from None
    if number < minimum or number > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return number


def _weighted_counts(total: int, rows: tuple[tuple[str, str, int], ...]) -> list[dict]:
    """Allocate whole items by largest remainder while preserving the exact total."""
    total = _integer(total, "mix total", maximum=999)
    allocated = [{"key": key, "label": label, "percent": percent,
                  "target": (total * percent) // 100,
                  "remainder": (total * percent) % 100}
                 for key, label, percent in rows]
    left = total - sum(row["target"] for row in allocated)
    order = sorted(range(len(allocated)), key=lambda i: (-allocated[i]["remainder"], i))
    for index in order[:left]:
        allocated[index]["target"] += 1
    for row in allocated:
        row.pop("remainder", None)
    return allocated


def content_rule(stage: str | None, *, reel_target: int = 0,
                 fresh_ec_target: int = 0) -> dict:
    """Return the deterministic concept-sourcing rule displayed by the account dashboard."""
    normalized = str(stage or "setup").strip().lower()
    reels = _integer(reel_target or 0, "reel_target", maximum=999)
    fresh = _integer(fresh_ec_target or 0, "fresh_ec_target", maximum=999)
    if normalized in DIRECT_COPY_STAGES:
        design = TD.get()["stages"].get(normalized) or {}
        rv_per_ec = int(design.get("rvs_per_ec") or 3)          # the Test design setting (3 for historical tests)
        concepts = -(-reels // rv_per_ec) if reels else 0
        return {
            "id": "direct_copy_only", "stage": normalized,
            "label": "100% direct copy", "basis": "declared_test_sample",
            "total": concepts, "reel_target": reels, "rv_per_ec": rv_per_ec,
            "allocations": [{"key": "direct_copy", "label": "Direct-copy ECs",
                             "percent": 100, "target": concepts}],
            "note": "Preserve the source premise, roles, beats, motion, timing, framing, dialogue function and payoff.",
        }
    if normalized in {"stage_b", "production", "ec_factory", "c1", "c2",
                      "usr_repair", "pvr_repair"}:
        return {
            "id": "factory_70_20_10", "stage": normalized,
            "label": "70 / 20 / 10 EC sourcing", "basis": "fresh_ec_target",
            "total": fresh, "reel_target": reels,
            "allocations": _weighted_counts(fresh, FACTORY_MIX),
            "note": "The mix divides fresh ECs. Reel variants remain a separate output KPI.",
        }
    return {
        "id": "qualification_next", "stage": normalized,
        "label": "Qualification uses 100% direct copy", "basis": "next_test",
        "total": 0, "reel_target": reels, "rv_per_ec": _qualification_design()["rvs_per_ec"],
        "allocations": [{"key": "direct_copy", "label": "Direct-copy ECs",
                         "percent": 100, "target": 0}],
        "note": "Declare the qualification test before assigning its source ECs and Reel variants "
                "(Test design: {ecs} ECs x {rvs_per_ec} RVs = {reels}).".format(**_qualification_design()),
    }


def _default(profile_id: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "profile_id": str(profile_id),
        "enabled": False,
        "weekly_reel_target": 0,
        "fresh_ec_target": 0,
        "variant_reel_target": 0,
        "read_age_days": 7,
        "notes": "",
        "cluster_allocations": [],
        "updated_at": None,
    }


def get_plan(profile_id: str) -> dict:
    pid = str(profile_id or "").strip()
    if not pid:
        raise ValueError("profile_id is required")
    stored = _load()["accounts"].get(pid) or {}
    plan = {**_default(pid), **stored, "profile_id": pid, "schema_version": SCHEMA_VERSION}
    plan["cluster_allocations"] = list(stored.get("cluster_allocations") or [])
    return plan


def update_plan(profile_id: str, patch: dict, *, allowed_cluster_ids: set[str] | None = None) -> dict:
    """Update operator planning fields while rejecting evidence/status writes.

    ``allowed_cluster_ids`` should contain protected Production cluster IDs.
    Passing it prevents a dashboard edit from promoting an unconfirmed cluster.
    """
    pid = str(profile_id or "").strip()
    if not pid:
        raise ValueError("profile_id is required")
    patch = dict(patch or {})
    forbidden = sorted(set(patch) - EDITABLE_TARGETS - {"cluster_allocations", "enabled"})
    if forbidden:
        raise ValueError("protected factory fields cannot be edited: " + ", ".join(forbidden))

    current = get_plan(pid)
    reels = _integer(patch.get("weekly_reel_target", current["weekly_reel_target"]),
                     "weekly_reel_target", maximum=100)
    fresh = _integer(patch.get("fresh_ec_target", current["fresh_ec_target"]),
                     "fresh_ec_target", maximum=100)
    variants = _integer(patch.get("variant_reel_target", current["variant_reel_target"]),
                        "variant_reel_target", maximum=100)
    read_age = _integer(patch.get("read_age_days", current["read_age_days"]),
                        "read_age_days", minimum=1, maximum=90)
    if fresh + variants != reels:
        raise ValueError("fresh EC target + variant Reel target must equal the weekly Reel target")

    allocations = patch.get("cluster_allocations", current.get("cluster_allocations") or [])
    if not isinstance(allocations, list):
        raise ValueError("cluster_allocations must be a list")
    normalized: list[dict] = []
    seen: set[str] = set()
    for raw in allocations:
        if not isinstance(raw, dict):
            raise ValueError("every vertical allocation must be an object")
        cluster_id = str(raw.get("cluster_id") or "").strip()
        if not cluster_id:
            raise ValueError("every vertical allocation needs cluster_id")
        if cluster_id in seen:
            raise ValueError(f"duplicate vertical allocation: {cluster_id}")
        if allowed_cluster_ids is not None and cluster_id not in allowed_cluster_ids:
            raise ValueError(f"vertical is not confirmed for Production: {cluster_id}")
        requested_state = str(raw.get("requested_state") or "active").strip().lower()
        if requested_state not in REQUESTED_STATES:
            raise ValueError(f"unsupported requested_state for {cluster_id}")
        normalized.append({
            "cluster_id": cluster_id,
            "weekly_reels": _integer(raw.get("weekly_reels", 0),
                                     f"weekly_reels for {cluster_id}", maximum=100),
            "requested_state": requested_state,
            "note": str(raw.get("note") or "").strip()[:500],
        })
        seen.add(cluster_id)
    if len(normalized) > 3:
        raise ValueError("an account can have at most three Production vertical allocations")
    active_allocated = sum(row["weekly_reels"] for row in normalized
                           if row["requested_state"] == "active")
    if active_allocated > reels:
        raise ValueError("active vertical allocations cannot exceed the weekly Reel target")

    updated = {
        **current,
        "enabled": bool(patch.get("enabled", current.get("enabled") or reels > 0)),
        "weekly_reel_target": reels,
        "fresh_ec_target": fresh,
        "variant_reel_target": variants,
        "read_age_days": read_age,
        "notes": str(patch.get("notes", current.get("notes") or "")).strip()[:2000],
        "cluster_allocations": normalized,
        "updated_at": _now(),
    }
    data = _load()
    data["accounts"][pid] = updated
    _save(data)
    return updated


def clear_plan(profile_id: str) -> dict:
    """Disable a plan without deleting its prior operator settings."""
    current = get_plan(profile_id)
    return update_plan(profile_id, {
        "enabled": False,
        "weekly_reel_target": 0,
        "fresh_ec_target": 0,
        "variant_reel_target": 0,
        "read_age_days": current["read_age_days"],
        "notes": current.get("notes") or "",
        "cluster_allocations": [],
    })
