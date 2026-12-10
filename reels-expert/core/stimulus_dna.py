"""stimulus_dna (Imperium Upgrade 1207 — Component 3; Pure 4-Gene Genotype).

Pure deterministic Darwinian genetics & feedback-loop primitives:
  1. encode_genotype(...)      Deterministic 4-gene DNA encoding for (format, desire, us_scene, outfit).
  2. modification_level(...)   Charlie Step 4.4 3-tier modification matrix (Slight >=80%, Moderate 50-79%, Complete <50%).
  3. check_regression(...)     Iterative Darwinian Step 4.6 regression backtrack detector (V(x) < V(x-1) -> revert & forbid axis).

Zero I/O, zero network, zero paid API calls.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any


def _norm_token(val: Any) -> str:
    s = str(val or "").strip().lower()
    s = re.sub(r"\s+", "_", s)
    return s


def encode_genotype(
    fmt: str,
    desire: str,
    heuristics: Any = None,
    us_scene: str = "",
    outfit: str = "",
) -> dict[str, Any]:
    """Encode a Reel/Creative stimulus into a deterministic 4-gene genotype dict.

    Note: `heuristics` is accepted as an optional ignored parameter so legacy
    positional/keyword callers never raise TypeError. OFM Lollapalooza H01-H14
    pin-stacking is retired; only (format, desire, us_scene, outfit) are encoded.
    """
    _ = heuristics  # intentionally ignored (legacy compatibility)
    norm_fmt = _norm_token(fmt)
    norm_desire = _norm_token(desire)
    norm_scene = _norm_token(us_scene)
    norm_outfit = _norm_token(outfit)

    genes = {
        "format": norm_fmt,
        "desire": norm_desire,
        "us_scene": norm_scene,
        "outfit": norm_outfit,
    }
    canonical = json.dumps(genes, sort_keys=True, separators=(",", ":"))
    dna_id = "DNA-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12].upper()

    parts = [p for p in (norm_fmt or "unknown_fmt", norm_desire or "unknown_desire") if p]
    if norm_scene:
        parts.append(f"scene:{norm_scene}")
    if norm_outfit:
        parts.append(f"outfit:{norm_outfit}")
    trait_summary = " | ".join(parts)

    valid_genotype = bool(norm_fmt and norm_desire)

    return {
        "dna_id": dna_id,
        "genes": genes,
        "trait_summary": trait_summary,
        "valid_genotype": valid_genotype,
    }


def modification_level(actual: float | None, target: float) -> dict[str, Any]:
    """Charlie Step 4.4: classify KPI distance into Slight (>=80%), Moderate (50-79%), or Complete (<50%)."""
    if target <= 0:
        raise ValueError("target must be > 0")
    if actual is None:
        return {
            "level": "not_measured",
            "affinity": "unknown",
            "actual": None,
            "target": float(target),
            "ratio_pct": None,
            "action_rule": "No valid KPI read yet — hold mutations until minimum sample reach is collected.",
        }

    act = float(actual)
    tgt = float(target)
    ratio = act / tgt
    ratio_pct = round(ratio * 100.0, 2)

    if act + 1e-12 >= tgt:
        return {
            "level": "none_in_kpi",
            "affinity": "winner_in_kpi",
            "actual": act,
            "target": tgt,
            "ratio_pct": ratio_pct,
            "action_rule": "In KPI — lock winning genotype and scale; do not mutate winning variables.",
        }
    if act + 1e-12 >= 0.80 * tgt:
        return {
            "level": "slight",
            "affinity": "high",
            "actual": act,
            "target": tgt,
            "ratio_pct": ratio_pct,
            "action_rule": "Slight Modification (>=80% of target): preserve core format/desire; tweak ONE micro-variable (hook phrasing, lighting, or pacing).",
        }
    if act + 1e-12 >= 0.50 * tgt:
        return {
            "level": "moderate",
            "affinity": "medium",
            "actual": act,
            "target": tgt,
            "ratio_pct": ratio_pct,
            "action_rule": "Moderate Modification (50-79% of target): keep core desire/model; overhaul framing, US scene anchor, or positioning angle (POS mutation).",
        }
    return {
        "level": "complete",
        "affinity": "low",
        "actual": act,
        "target": tgt,
        "ratio_pct": ratio_pct,
        "action_rule": "Complete Modification (<50% of target): structural mismatch — swap vertical/format or pivot positioning completely.",
    }


def check_regression(
    versions: list[dict[str, Any]],
    metric_key: str = "pvr_pct",
    min_reach: int = 3000,
) -> dict[str, Any]:
    """Iterative Darwinian Step 4.6: compare latest valid read V(x) vs previous valid read V(x-1).

    If V(x) < V(x-1), trigger a backtrack to V(x-1) and forbid the mutated axis from V(x).
    """
    valid: list[dict[str, Any]] = []
    for v in versions or []:
        if not isinstance(v, dict):
            continue
        reach = v.get("reach")
        val = v.get(metric_key)
        if reach is None or val is None:
            continue
        try:
            reach_num = float(reach)
            val_num = float(val)
        except (TypeError, ValueError):
            continue
        if reach_num >= min_reach:
            valid.append(v)

    if len(valid) < 2:
        return {
            "backtrack": False,
            "revert_to": None,
            "regressed_from": None,
            "delta": 0.0,
            "forbid_axis": None,
            "valid_reads": len(valid),
            "metric_key": metric_key,
            "min_reach": min_reach,
            "reason": "insufficient_valid_reads",
            "rule": "Iterative Darwinian Step 4.6",
        }

    prev = valid[-2]
    curr = valid[-1]
    prev_val = float(prev[metric_key])
    curr_val = float(curr[metric_key])
    delta = round(curr_val - prev_val, 4)

    prev_id = prev.get("version") or prev.get("pos_id") or prev.get("id") or prev.get("name") or "V(x-1)"
    curr_id = curr.get("version") or curr.get("pos_id") or curr.get("id") or curr.get("name") or "V(x)"
    axis = curr.get("changed_axis") or curr.get("mutated_axis") or curr.get("axis") or curr.get("changed") or "unknown"

    if curr_val < prev_val:
        return {
            "backtrack": True,
            "revert_to": prev_id,
            "regressed_from": curr_id,
            "prev_value": prev_val,
            "curr_value": curr_val,
            "delta": delta,
            "forbid_axis": axis,
            "valid_reads": len(valid),
            "metric_key": metric_key,
            "min_reach": min_reach,
            "rule": "Iterative Darwinian Step 4.6",
        }

    return {
        "backtrack": False,
        "revert_to": None,
        "regressed_from": None,
        "prev_value": prev_val,
        "curr_value": curr_val,
        "delta": delta,
        "forbid_axis": None,
        "valid_reads": len(valid),
        "metric_key": metric_key,
        "min_reach": min_reach,
        "rule": "Iterative Darwinian Step 4.6",
    }
