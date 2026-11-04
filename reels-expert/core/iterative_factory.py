"""Construct generation batches that obey the declared Iterative OFM stage.

This module never calls a provider.  It validates the experimental shape and
places each approved Execution Concept/treatment in the normal generation
queue, where :mod:`core.genqueue` creates an immutable, cost-reviewable plan.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

try:
    from . import episode_cards as EC
    from . import iterative_ofm as OFM
    from . import test_design as TD
except ImportError:
    import episode_cards as EC
    import iterative_ofm as OFM
    import test_design as TD


THREE_BY_THREE = {"account_qualification", "stage_a", "stage_b", "usr_repair", "pvr_repair"}
LEGACY = "legacy_3x3"


def matrix(stage: str, payload: dict) -> tuple[int, int]:
    """(ECs, RVs per EC) for a batch: the test's own design, else the current Test design setting for
    Qualification and Stage A; the legacy 3 x 3 for the other stages or when the batch declares legacy_3x3."""
    declared = payload.get("test_design")
    if stage in OFM.DESIGN_STAGES and declared != LEGACY:
        design = OFM.test_design({"test_design": declared}) if isinstance(declared, dict) else TD.snapshot(stage)
        if design:
            return int(design["ecs"]), int(design["rvs_per_ec"])
    return 3, 3


def v2_size(payload: dict) -> int:
    """Matched Normal Reels in a Qualification V2 retest: the test's design (owner 2026-10-19: same 3 x 2), else nine."""
    declared = payload.get("test_design")
    if declared == LEGACY:
        return 9
    design = OFM.test_design({"test_design": declared}) if isinstance(declared, dict) else TD.snapshot("account_qualification")
    return int(design.get("v2_reels") or design["reels"]) if design else 9
EARLY_DIRECT_COPY_STAGES = {"account_qualification", "stage_a"}


def generation_blueprint(payload: dict) -> dict:
    """Return deterministic EC/RV slots and invariants for the declared stage.

    This is a planning artifact. Codex fills the creative fields from the
    source-linked ingredient bank; no model or provider is called here.
    """
    stage = OFM.normalize_stage(payload.get("stage"))
    cluster_id = payload.get("strategy_cluster_id")
    format_id = payload.get("format_id")
    fixed = list(OFM.MUST_STAY_FIXED.get(stage, []))
    slots: list[dict] = []
    qualification_v2 = stage == "account_qualification" and str(payload.get("qualification_phase") or "v1").lower() == "v2"
    if qualification_v2:
        controls = list(payload.get("matched_controls") or [])
        package_id = str(payload.get("us_signal_package_id") or "").strip()
        if len(controls) < v2_size(payload):
            raise ValueError(f"Qualification V2 needs at least {v2_size(payload)} matched V1 control Reels")
        if not package_id:
            raise ValueError("Qualification V2 needs one declared US-signal package")
        for index, control in enumerate(controls, 1):
            if not all(control.get(key) for key in ("id", "execution_concept_id", "source_reel_id", "story_signature")):
                raise ValueError("every V2 control needs id, execution_concept_id, source_reel_id and story_signature")
            slots.append({"execution_concept_id": control.get("execution_concept_id"),
                          "reel_variant_slot": f"V2-RV-{index}", "matched_control_id": control["id"],
                          "source_reel_id": control["source_reel_id"],
                          "story_signature": control["story_signature"],
                          "control_story_signature": control["story_signature"],
                          "us_signal_package_id": package_id, "delivery_mode": "normal_reel",
                          "adaptation_mode": "direct_copy", "variant_axis": "fixed_us_signal_package"})
    elif stage in THREE_BY_THREE:
        axis = {"account_qualification": "hook", "stage_a": payload.get("variant_axis") or "hook",
                "stage_b": "preserved_winning_variant_jobs",
                "usr_repair": "us_signal_package", "pvr_repair": "personality_curiosity_profile_package"}[stage]
        n_ecs, n_rvs = matrix(stage, payload)
        for ec in range(1, n_ecs + 1):
            for rv in range(1, n_rvs + 1):
                slot = {"execution_concept_slot": f"EC-{ec}", "reel_variant_slot": f"RV-{ec}-{rv}",
                        "variant_axis": axis}
                if stage in EARLY_DIRECT_COPY_STAGES:
                    slot.update({
                        "adaptation_mode": "direct_copy",
                        "source_reel_id": f"REQUIRED-DISTINCT-SOURCE-{ec}",
                        "production_package_id": f"REQUIRED-FIXED-PACKAGE-{ec}",
                    })
                slots.append(slot)
    elif stage == "c1":
        controls = list(payload.get("controls") or [])
        if len(controls) < 3:
            raise ValueError("C1 blueprint needs at least three control EC/story records")
        axis = str(payload.get("treatment_axis") or "").strip()
        if not axis:
            raise ValueError("C1 blueprint needs one treatment_axis")
        for index, control in enumerate(controls, 1):
            signature = control.get("story_signature")
            if not signature:
                raise ValueError("every C1 control needs story_signature")
            pair_id = f"PAIR-{index}"
            for role in ("control", "challenger"):
                slots.append({"pair_id": pair_id, "pair_role": role,
                              "execution_concept_id": control.get("execution_concept_id"),
                              "story_signature": signature, "story_fixed": True,
                              "treatment_axis": axis,
                              "changed_fields": [] if role == "control" else [axis]})
    elif stage == "c2":
        controls = list(payload.get("controls") or [])
        want = matrix("c2", payload)[0] * matrix("c2", payload)[1]
        if len(controls) != want:
            raise ValueError(f"C2 blueprint needs exactly {want} matched control stories")
        for index, control in enumerate(controls, 1):
            signature = control.get("story_signature")
            if not signature:
                raise ValueError("every C2 control needs story_signature")
            slots.append({"execution_concept_id": control.get("execution_concept_id"),
                          "matched_control_id": control.get("id") or f"CONTROL-{index}",
                          "story_signature": signature, "control_story_signature": signature,
                          "story_fixed": True, "challenger_format_id": payload.get("challenger_format_id")})
    elif stage == "production":
        count = max(1, int(payload.get("count") or 9))
        slots = [{"execution_concept_slot": f"FRESH-PRODUCTION-EC-{n}",
                  "reel_variant_slot": f"PRODUCTION-RV-{n}"} for n in range(1, count + 1)]
    requirements = [
        "fill complete H/S/T/A/Q/P", "cite source ingredient IDs or declare original material",
        "write the final dialogue from analyzed market transcript cadence, vocabulary, and escalation patterns",
        "attach dialogue transcript evidence and dialogue_plan lineage to every EC",
        "preserve active ICP, Position and Brand Core", "reject duplicate stories",
        "resolve required assets before provider handoff",
    ]
    if qualification_v2:
        requirements.extend([
            f"match at least {v2_size(payload)} V1 Normal Reels; read 72 h after the V2's own last Reel",
            "preserve each matched source story while changing one fixed US-signal package",
        ])
    elif stage in EARLY_DIRECT_COPY_STAGES:
        requirements.extend([
            "use three materially distinct fully reviewed market source episodes",
            "use direct_copy only; preserve source story, roles, beats, motion, timing, framing and payoff",
            "declare identity, outfit, background and USR/Position adaptations before production",
            "freeze each EC production package across its three Reel Variants",
        ])
    elif stage == "stage_b":
        requirements.extend([
            "fresh ECs may be faithful adaptations, coherent remixes, or evidence-linked original concepts",
            "plan the ongoing supply toward 70% faithful reference-led, 20% coherent remixes, 10% originals",
        ])
    return {
        "schema_version": "iterative-generation-blueprint.v1", "stage": stage,
        "qualification_phase": "v2" if qualification_v2 else "v1" if stage == "account_qualification" else None,
        "strategy_cluster_id": cluster_id, "format_id": format_id,
        "fixed": fixed, "slots": slots, "slot_count": len(slots),
        "creative_requirements": requirements,
        "next_step": "Codex drafts and validates EC cards, then validate_batch() checks the completed slots",
    }


def _jobs(spec: dict) -> list[dict]:
    return list(spec.get("jobs") or [])


def validate_batch(spec: dict) -> dict:
    stage = OFM.normalize_stage(spec.get("stage"))
    jobs = _jobs(spec)
    errors: list[str] = []
    warnings: list[str] = []
    ids = [str(j.get("execution_concept_id") or "").strip() for j in jobs]
    if any(not x for x in ids):
        errors.append("every job needs execution_concept_id")
    counts = Counter(ids)
    qualification_v2 = stage == "account_qualification" and str(spec.get("qualification_phase") or "v1").lower() == "v2"

    if qualification_v2:
        if len(jobs) < v2_size(spec):
            errors.append(f"Qualification V2 needs at least {v2_size(spec)} matched Normal Reels")
        controls = [str(job.get("matched_control_id") or "").strip() for job in jobs]
        if any(not control for control in controls) or len(set(controls)) != len(controls):
            errors.append("Qualification V2 needs distinct matched V1 control Reel IDs")
        packages = {str(job.get("us_signal_package_id") or "").strip() for job in jobs}
        if "" in packages or len(packages) != 1:
            errors.append("Qualification V2 must freeze one declared US-signal package")
        for job in jobs:
            if str(job.get("adaptation_mode") or "").lower() != "direct_copy":
                errors.append("Qualification V2 must preserve each source story")
            if not job.get("source_reel_id") or not job.get("story_signature"):
                errors.append("Qualification V2 needs source Reel and story signature for every match")
            if (not job.get("control_story_signature") or
                    str(job.get("story_signature")) != str(job.get("control_story_signature"))):
                errors.append("Qualification V2 must preserve each matched control story signature")
            if str(job.get("delivery_mode") or "").strip().lower() != "normal_reel":
                errors.append("Qualification V2 requires Normal Reels")
    elif stage in THREE_BY_THREE:
        n_ecs, n_rvs = matrix(stage, spec)
        if len(jobs) != n_ecs * n_rvs or sorted(counts.values()) != [n_rvs] * n_ecs:
            errors.append(f"{stage} requires exactly {n_ecs} Execution Concepts x {n_rvs} Reel Variants "
                          f"({n_ecs * n_rvs} jobs)")
        for ec_id in counts:
            variants = [str(job.get("reel_variant_id") or "").strip()
                        for job in jobs if str(job.get("execution_concept_id") or "").strip() == ec_id]
            if len(set(variants)) != n_rvs or any(not value for value in variants):
                errors.append(f"{ec_id} needs {n_rvs} distinct reel_variant_id values")
        if stage in EARLY_DIRECT_COPY_STAGES:
            source_by_ec: dict[str, set[str]] = {}
            package_by_ec: dict[str, set[str]] = {}
            for job in jobs:
                ec_id = str(job.get("execution_concept_id") or "").strip()
                source_id = str(job.get("source_reel_id") or "").strip()
                package_id = str(job.get("production_package_id") or "").strip()
                mode = str(job.get("adaptation_mode") or "").strip().lower()
                if mode != "direct_copy":
                    errors.append(f"{stage} job {ec_id or '?'} must use adaptation_mode=direct_copy")
                if not source_id:
                    errors.append(f"{stage} job {ec_id or '?'} needs source_reel_id")
                if not package_id:
                    errors.append(f"{stage} job {ec_id or '?'} needs production_package_id")
                source_by_ec.setdefault(ec_id, set()).add(source_id)
                package_by_ec.setdefault(ec_id, set()).add(package_id)
            for ec_id in counts:
                if "" in source_by_ec.get(ec_id, set()) or len(source_by_ec.get(ec_id, set())) != 1:
                    errors.append(f"{ec_id} must keep one source Reel across its variants")
                if "" in package_by_ec.get(ec_id, set()) or len(package_by_ec.get(ec_id, set())) != 1:
                    errors.append(f"{ec_id} must keep one identity/outfit/background production package across its variants")
            distinct_sources = {next(iter(values)) for values in source_by_ec.values()
                                if len(values) == 1 and "" not in values}
            if len(distinct_sources) != n_ecs:
                errors.append(f"{stage} requires {n_ecs} materially distinct source Reels, one per EC")
        if stage == "stage_b":
            prior = {str(value).strip() for value in (spec.get("prior_execution_concept_ids") or [])
                     if str(value).strip()}
            if not prior:
                errors.append("Stage B needs prior_execution_concept_ids to prove all three ECs are fresh")
            reused = sorted(set(ids) & prior)
            if reused:
                errors.append("Stage B reuses prior EC IDs: " + ", ".join(reused))
    elif stage == "c1":
        pairs = Counter(str(j.get("pair_id") or "").strip() for j in jobs)
        axes = {str(j.get("treatment_axis") or "").strip() for j in jobs if j.get("treatment_axis")}
        roles = {str(j.get("pair_role") or "").strip().lower() for j in jobs}
        if len(pairs) < 3 or any(not key or count != 2 for key, count in pairs.items()):
            errors.append("C1 requires at least 3 complete matched pairs")
        if len(axes) != 1:
            errors.append("C1 must declare exactly one treatment axis for the whole batch")
        if not {"control", "challenger"}.issubset(roles):
            errors.append("C1 pairs need control and challenger roles")
        if any(j.get("story_fixed") is not True for j in jobs):
            errors.append("C1 requires story_fixed=true on every treatment")
        for pair_id in pairs:
            rows = [job for job in jobs if str(job.get("pair_id") or "").strip() == pair_id]
            signatures = {str(job.get("story_signature") or "").strip() for job in rows}
            pair_roles = {str(job.get("pair_role") or "").strip().lower() for job in rows}
            if "" in signatures or len(signatures) != 1:
                errors.append(f"C1 pair {pair_id} must preserve one explicit story_signature")
            if pair_roles != {"control", "challenger"}:
                errors.append(f"C1 pair {pair_id} must contain one control and one challenger")
            for job in rows:
                changed = {str(value).strip() for value in (job.get("changed_fields") or [])}
                if changed and changed != axes:
                    errors.append(f"C1 pair {pair_id} changes fields outside the declared treatment axis")
    elif stage == "c2":
        want = matrix("c2", spec)[0] * matrix("c2", spec)[1]
        if len(jobs) != want:
            errors.append(f"C2 requires exactly {want} challenger-Format Reels")
        if any(not j.get("matched_control_id") for j in jobs):
            errors.append("every C2 job must name its matched control story")
        if any(j.get("story_fixed") is not True for j in jobs):
            errors.append("C2 changes Format only; story_fixed=true is required")
        for job in jobs:
            control_story = str(job.get("control_story_signature") or "").strip()
            challenger_story = str(job.get("story_signature") or "").strip()
            if not control_story or not challenger_story or control_story != challenger_story:
                errors.append("every C2 job must prove the challenger story matches its control story")
    elif stage == "production":
        if len(counts) != len(jobs):
            errors.append("Production requires fresh EC supply; repeated EC IDs are not new evidence")

    return {
        "valid": not errors, "stage": stage, "job_count": len(jobs),
        "execution_concept_count": len(counts), "errors": errors, "warnings": warnings,
        "shape": ("matched_v2" if qualification_v2 else
                  "{}x{}".format(*matrix(stage, spec)) if stage in THREE_BY_THREE else stage),
    }


def queue_batch(spec: dict, cards: list[dict]) -> dict:
    """Validate a stage batch and queue it without generating or spending."""
    verdict = validate_batch(spec)
    if not verdict["valid"]:
        raise ValueError(json.dumps(verdict, ensure_ascii=False))
    by_id = {str(card.get("id")): card for card in cards}
    queued = []
    for job in _jobs(spec):
        ec_id = str(job.get("execution_concept_id"))
        if ec_id not in by_id:
            raise ValueError(f"missing approved Execution Concept card {ec_id}")
        route = dict(job.get("route") or {})
        route["reel_variant_id"] = job.get("reel_variant_id")
        queued.append(EC.queue_card(by_id[ec_id], route))
    return {"schema_version": "iterative-batch.v1", "validation": verdict,
            "queued_ids": [row.get("id") for row in queued],
            "next_step": "create immutable queue plan and obtain operator approval"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate an Iterative OFM generation batch")
    parser.add_argument("spec", help="JSON batch specification")
    args = parser.parse_args(argv)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    print(json.dumps(validate_batch(spec), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
