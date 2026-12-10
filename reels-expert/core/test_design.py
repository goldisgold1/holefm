"""Test design settings: how many source ECs a test uses and how many RVs each EC gets.

Owner decision 2026-10-18: Qualification and Stage A are 3 distinct source ECs x 2 RVs = 6 Normal Reels, made as
one approved master per EC plus controlled RV edits on one declared axis. The numbers are settings, not code:
the dashboard changes them in state/test_design.json.

Each new test copies the current design into its record (``test_design``) when it is created, so changing the
setting later never rewrites a launched test's scoring. Tests created before this setting existed carry no
snapshot and keep their original rules (9 x 1 Qualification, 3 x 3 Stage A).

``passing_rvs_per_strong_ec`` is the within-EC rule (how many of an EC's RVs must pass Attention for the EC to be
strong). Owner decision 2026-10-18: 1 of 2. If it is cleared (None), Stage A results stay PENDING and are never passed
automatically.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# coder 2026-11-12 (taskwrite-speed): parse-once state reads inside the MCP gateway/workers (core/read_cache.py).
# Lives here because the modules on the build path are pinned; this one is not. Never blocks an import.
try:
    try:
        from . import read_cache as _read_cache
    except ImportError:
        import read_cache as _read_cache
    _read_cache.install()
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "state" / "test_design.json"

DESIGN_STAGES = ("account_qualification", "stage_a")
# Owner 2026-10-19: V2 retests, USR/PVR repairs, Stage B and C2 use the same EC x RV design as Stage A.
FOLLOWS_STAGE_A = ("stage_b", "c2", "usr_repair", "pvr_repair")
LIMITS = {"ecs": (1, 12), "rvs_per_ec": (1, 6)}
DEFAULTS = {
    "account_qualification": {"ecs": 3, "rvs_per_ec": 2},
    "stage_a": {"ecs": 3, "rvs_per_ec": 2, "passing_rvs_per_strong_ec": 1, "strong_ecs_for_attention": 1},  # v195: Vincent 2026-10-26 20:13 ICT
}
DECIDED = ("owner decisions 2026-10-18/19: 3 distinct source ECs x 2 RVs for Qualification and Stage A; a Stage A EC "
           "is strong when at least 1 of its 2 RVs passes Attention; the Stage A baseline is the Qualification Reels; "
           "V2 retests, USR/PVR repairs, Stage B and C2 use the same 3 x 2 design (repair cap 12 Reels = Stage A 6 + USR repair 6, Vincent 2026-10-27; attention gate 1 strong EC)")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_stage(stage: str, raw: dict, base: dict) -> dict:
    out = dict(base)
    for key, (low, high) in LIMITS.items():
        if key in raw and raw[key] not in (None, ""):
            try:
                value = int(raw[key])
            except (TypeError, ValueError):
                raise ValueError(f"{stage}.{key} must be a whole number")
            if not low <= value <= high:
                raise ValueError(f"{stage}.{key} must be between {low} and {high}")
            out[key] = value
    if stage == "stage_a" and "passing_rvs_per_strong_ec" in raw:
        value = raw["passing_rvs_per_strong_ec"]
        if value in (None, "", "pending"):
            out["passing_rvs_per_strong_ec"] = None
        else:
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ValueError("stage_a.passing_rvs_per_strong_ec must be a whole number or empty (pending)")
            if not 1 <= value <= out["rvs_per_ec"]:
                raise ValueError(f"stage_a.passing_rvs_per_strong_ec must be between 1 and {out['rvs_per_ec']}")
            out["passing_rvs_per_strong_ec"] = value
    if stage == "stage_a" and "strong_ecs_for_attention" in raw:
        # v187 (Vincent 2026-10-26: "Yes, attention gate at 1 strong EC"): strong ECs the Attention gate needs
        try:
            value = int(raw["strong_ecs_for_attention"])
        except (TypeError, ValueError):
            raise ValueError("stage_a.strong_ecs_for_attention must be a whole number")
        if not 1 <= value <= out["ecs"]:
            raise ValueError(f"stage_a.strong_ecs_for_attention must be between 1 and {out['ecs']}")
        out["strong_ecs_for_attention"] = value
    if stage == "stage_a" and out.get("strong_ecs_for_attention") and out["strong_ecs_for_attention"] > out["ecs"]:
        out["strong_ecs_for_attention"] = out["ecs"]
    if stage == "stage_a" and out.get("passing_rvs_per_strong_ec") and out["passing_rvs_per_strong_ec"] > out["rvs_per_ec"]:
        out["passing_rvs_per_strong_ec"] = None          # RVs per EC went down: the old pass count no longer fits
    return out


def get(path: Path | None = None) -> dict:
    """The current design for every stage (defaults filled in)."""
    path = path or PATH
    saved = {}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    stages = {}
    for stage in DESIGN_STAGES:
        stages[stage] = _clean_stage(stage, (saved.get("stages") or {}).get(stage) or {}, DEFAULTS[stage])
        stages[stage]["reels"] = stages[stage]["ecs"] * stages[stage]["rvs_per_ec"]
    return {"version": int(saved.get("version") or 1), "stages": stages,
            "updated_at": saved.get("updated_at"), "updated_by": saved.get("updated_by"),
            "decision": saved.get("decision") or DECIDED}


def save(body: dict, by: str = "dashboard", path: Path | None = None) -> dict:
    """Validate and store a new design. Only affects tests created afterwards."""
    path = path or PATH
    current = get(path)
    stages_in = (body or {}).get("stages") or {}
    if not isinstance(stages_in, dict):
        raise ValueError("stages must be an object")
    unknown = set(stages_in) - set(DESIGN_STAGES)
    if unknown:
        raise ValueError("unknown stage: " + ", ".join(sorted(unknown)))
    stages = {}
    for stage in DESIGN_STAGES:
        base = {k: v for k, v in current["stages"][stage].items() if k != "reels"}
        stages[stage] = _clean_stage(stage, stages_in.get(stage) or {}, base)
    record = {"version": current["version"] + 1, "stages": stages, "updated_at": _now(),
              "updated_by": str(by or "dashboard")[:80], "decision": str(body.get("decision") or current["decision"])[:300]}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".test_design.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
    os.chmod(tmp, 0o644)              # v187: readable by the connector read process and the dashboard (mkstemp makes 0600)
    os.replace(tmp, path)
    return get(path)


def snapshot(stage: str, path: Path | None = None) -> dict | None:
    """The design a new test of this stage copies into its record; None for stages without a design."""
    if stage not in DESIGN_STAGES + FOLLOWS_STAGE_A:
        return None
    design = get(path)
    row = design["stages"]["stage_a" if stage in FOLLOWS_STAGE_A else stage]
    qualification = design["stages"]["account_qualification"]
    out = {"stage": stage, "ecs": row["ecs"], "rvs_per_ec": row["rvs_per_ec"], "reels": row["reels"],
           "passing_rvs_per_strong_ec": row.get("passing_rvs_per_strong_ec"),
           "strong_ecs_for_attention": row.get("strong_ecs_for_attention"),
           "settings_version": design["version"], "taken_at": _now(),
           "label": f"{row['ecs']} ECs x {row['rvs_per_ec']} RVs = {row['reels']} Normal Reels"}
    if stage == "account_qualification":
        out["v2_reels"] = row["reels"]                       # the one matched V2 retest uses the same design
    else:
        out["baseline_reels"] = qualification["reels"]       # the attention baseline is the Qualification Reels
    return out


def of(record: dict | None) -> dict | None:
    """The design a test was created with, or None for tests created before the setting existed."""
    design = (record or {}).get("test_design")
    if not isinstance(design, dict):
        return None
    try:
        ecs, rvs = int(design["ecs"]), int(design["rvs_per_ec"])
    except (KeyError, TypeError, ValueError):
        return None
    passing = design.get("passing_rvs_per_strong_ec")
    return {**design, "ecs": ecs, "rvs_per_ec": rvs, "reels": ecs * rvs,
            "passing_rvs_per_strong_ec": int(passing) if passing not in (None, "") else None}


def reels(record: dict | None, legacy: int = 9) -> int:
    """Normal Reels a test needs: its own design, else the legacy size."""
    design = of(record)
    return design["reels"] if design else legacy
