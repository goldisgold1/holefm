"""Execution Concept cards, source-linked ingredient banks and duplicate checks."""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

try:
    from . import state as S
    from . import cluster_intelligence as CI
    from . import business_state as BS
except ImportError:
    import state as S
    import cluster_intelligence as CI
    import business_state as BS


DNA_FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
STORY_FIELDS = ("situation", "trigger", "central_action", "payoff")
OWNED_EVIDENCE_STATUSES = {"qualified", "winner", "winning", "production", "stage_a_pass", "production_confirmed"}
SOURCE_FIDELITY_SCHEMA = "execution-concept.v2"
SOURCE_FIDELITY_DIMENSIONS = (
    "setting", "camera", "action_sequence", "dialogue_rhythm", "payoff_structure",
)
DNA_SYNTHESIS_MODE = "multi_source_dna_synthesis"
DIRECT_COPY_MODE = "direct_copy"
EARLY_DIRECT_COPY_STAGES = {"account_qualification", "stage_a"}
DIRECT_COPY_CAUSAL_LOCKS = (
    "causal_story_preserved", "participant_roles_preserved", "major_beats_preserved",
    "motion_preserved", "timing_preserved", "framing_preserved", "payoff_preserved",
)
DIRECT_COPY_ALLOWED_ADAPTATIONS = {
    "identity", "face", "hair", "body", "body_proportions", "wardrobe", "outfit",
    "setting", "background", "culture", "cultural_cues", "language", "captions",
    "music", "cta", "brand_core_styling", "positioning_fit", "usr_signal_package",
}
EARLY_REQUIRED_OUTFIT_ALIASES = {"outfit", "wardrobe"}
EARLY_REQUIRED_BACKGROUND_ALIASES = {"background", "setting"}
RESOLVED_ASSET_STATUSES = {"approved", "qa_passed", "resolved"}
OUTFIT_PLAN_MODES = {"library_asset", "approved_reference", "generated_edit"}
SOURCE_SCENE_ATTRIBUTION_STATUSES = {"complete", "complete_for_cited_lines", "no_speech"}


def _text(value) -> str:
    return " ".join(str(value or "").strip().split())


def _tokens(value: str) -> set[str]:
    return {x for x in re.findall(r"[a-z0-9]+", value.lower()) if len(x) > 2}


def story_signature(card: dict) -> str:
    return " | ".join(_text((card.get("dna") or card).get(k)) for k in STORY_FIELDS).lower()


def _id(value) -> str:
    if isinstance(value, dict):
        value = value.get("id") or value.get("key") or value.get("name") or value.get("label")
    return _text(value)


def _comparable(value) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _text(value).lower()).strip()


def _stage(card: dict, business_state: dict | None = None) -> str:
    """Resolve the declared OFM stage without guessing from content."""
    raw = ((business_state or {}).get("stage") or (card.get("constraints") or {}).get("stage")
           or card.get("stage") or (card.get("qualification_bootstrap") or {}).get("stage"))
    value = _comparable(raw).replace(" ", "_")
    aliases = {
        "qualification": "account_qualification", "account_qualification": "account_qualification",
        "stage_a": "stage_a", "a": "stage_a", "stage_b": "stage_b", "b": "stage_b",
        "production": "production", "c1": "c1", "c2": "c2",
        "usr_repair": "usr_repair", "pvr_repair": "pvr_repair",
    }
    return aliases.get(value, value)


def _cluster_parts(cluster_id: str) -> tuple[str, str] | None:
    cluster = next((row for row in CI.dataset().get("clusters", [])
                    if str(row.get("id")) == str(cluster_id)), None)
    label = _text((cluster or {}).get("label") or (cluster or {}).get("name"))
    if not label:
        return None
    parts = re.split(r"\s*(?:×|\bx\b)\s*", label, maxsplit=1, flags=re.I)
    return (parts[0], parts[1]) if len(parts) == 2 else None


def similarity(a: dict, b: dict) -> float:
    aa, bb = _tokens(story_signature(a)), _tokens(story_signature(b))
    return len(aa & bb) / len(aa | bb) if aa or bb else 0.0


def ingredient_bank(cluster_id: str) -> dict:
    """Aggregate observed source ingredients while preserving every source Reel ID."""
    data = CI.dataset()
    cluster = next((c for c in data.get("clusters", []) if str(c.get("id")) == str(cluster_id)), None)
    if not cluster:
        raise ValueError(f"unknown Strategy Cluster {cluster_id}")
    buckets = {k: [] for k in DNA_FIELDS}
    buckets.update({"mechanisms": [], "formats": [], "props": [], "environments": [], "dialogue": [],
                    "open_loop_structures": [], "visual_execution_patterns": [],
                    "cluster_fit": [], "brand_fit": [], "adaptation_value": []})
    pending_sources = []
    for reel in cluster.get("source_reels") or []:
        source_id = reel.get("content_id") or reel.get("id") or reel.get("url")
        intelligence = reel.get("reel_intelligence") or {}
        if reel.get("reel_intelligence_status") != "complete" or not intelligence:
            pending_sources.append(source_id)
            continue
        analysis = intelligence.get("analysis") or {}

        def append_block(bucket: str, block: dict) -> None:
            if not isinstance(block, dict) or block.get("status") not in {"observed", "inferred"}:
                return
            value = _text(block.get("value"))
            if not value:
                return
            buckets[bucket].append({
                "value": value, "source_reel_id": source_id, "status": block.get("status"),
                "confidence": block.get("confidence") or "unknown",
                "evidence_ref_ids": list(block.get("evidence_ref_ids") or []),
            })

        for field in DNA_FIELDS:
            append_block(field, (analysis.get("dna") or {}).get(field) or {})
        append_block("mechanisms", analysis.get("mechanism") or {})
        append_block("formats", analysis.get("format") or {})
        append_block("dialogue", analysis.get("dialogue") or {})
        append_block("open_loop_structures", analysis.get("open_loop_structure") or {})
        append_block("cluster_fit", analysis.get("cluster_fit") or {})
        append_block("brand_fit", analysis.get("brand_fit") or {})
        append_block("adaptation_value", analysis.get("adaptation_value") or {})
        for block in analysis.get("props") or []:
            append_block("props", block)
        for block in analysis.get("environments") or []:
            append_block("environments", block)
        for block in analysis.get("visual_execution_patterns") or []:
            append_block("visual_execution_patterns", block)
    return {
        "schema_version": "ingredient-bank.v1",
        "strategy_cluster": {"id": cluster.get("id"), "label": cluster.get("label") or cluster.get("name")},
        "source_reel_count": len(cluster.get("source_reels") or []),
        "analyzed_source_count": len(cluster.get("source_reels") or []) - len(pending_sources),
        "pending_source_reel_ids": pending_sources,
        "ingredients": buckets,
    }


def owned_ec_bank(cluster_id: str) -> dict:
    """Return owned ECs with mature positive evidence for this Strategy Cluster."""
    rows = []
    for card in S.get_episode_cards():
        if _id(card.get("strategy_cluster")) != str(cluster_id):
            continue
        evidence = card.get("owned_evidence") or {}
        status = _text(evidence.get("status") or card.get("evidence_status")).lower()
        if status not in OWNED_EVIDENCE_STATUSES:
            continue
        frozen = card
        if evidence.get("source") == "final_read":
            frozen = next((row.get("content") for row in
                           ((card.get("workspace") or {}).get("creative_versions") or [])
                           if row.get("digest") == evidence.get("creative_digest") and
                           int(row.get("creative_revision") or 0) ==
                           int(evidence.get("creative_revision") or 0)), None)
            if not frozen:
                continue
        rows.append({
            "execution_concept_id": card.get("id"),
            "story": frozen.get("story"),
            "dna": frozen.get("dna") or frozen.get("reel_dna") or {},
            "evidence_status": status,
            "test_id": evidence.get("test_id") or (card.get("constraints") or {}).get("test_id"),
            "measurements": evidence.get("measurements") or {},
        })
    return {"strategy_cluster_id": str(cluster_id), "count": len(rows), "execution_concepts": rows}


def _grounding(card: dict, peers: list[dict], cluster_id: str) -> dict:
    """Prove that a proposed EC uses real market evidence and, after qualification, mature owned evidence."""
    ingredients = [row for row in (card.get("source_ingredients") or []) if isinstance(row, dict)]
    market = []
    owned = []
    errors: list[str] = []
    missing: list[str] = []
    try:
        bank = ingredient_bank(cluster_id) if cluster_id else {"ingredients": {}}
    except ValueError as exc:
        bank = {"ingredients": {}}
        errors.append(str(exc))
    market_index: dict[tuple[str, str], set[str]] = {}
    for field, rows in (bank.get("ingredients") or {}).items():
        for row in rows or []:
            source_id = _text(row.get("source_reel_id"))
            if source_id:
                market_index.setdefault((source_id, field), set()).update(
                    _text(ref) for ref in (row.get("evidence_ref_ids") or []) if _text(ref))
    owned_by_id = {_text(row.get("id")): row for row in peers if _text(row.get("id"))}
    evidence_mode = _text(card.get("evidence_mode")).lower()
    bootstrap = card.get("qualification_bootstrap") or {}
    bootstrap_stage = _text(bootstrap.get("stage")).lower()
    qualification_bootstrap = evidence_mode == "qualification_bootstrap"
    source_led_stage_a = _stage(card) == "stage_a" and _text(
        (card.get("source_fidelity") or {}).get("adaptation_mode") or
        (card.get("source_fidelity") or {}).get("mode")
    ).lower() == DIRECT_COPY_MODE
    if qualification_bootstrap and bootstrap_stage != "account_qualification":
        errors.append("qualification_bootstrap is allowed only for account_qualification")

    for index, item in enumerate(ingredients, 1):
        source_type = _text(item.get("source_type")).lower()
        market_id = _text(item.get("source_reel_id"))
        owned_id = _text(item.get("source_ec_id") or item.get("execution_concept_id"))
        field = _text(item.get("field") or item.get("ingredient"))
        if market_id or source_type in {"market", "market_reel", "competitor_reel"}:
            market.append(item)
            refs = {_text(ref) for ref in (item.get("evidence_ref_ids") or []) if _text(ref)}
            if not market_id or not field or not refs:
                errors.append(f"source_ingredients[{index}] market evidence needs source_reel_id, field, and evidence_ref_ids")
                continue
            known = market_index.get((market_id, field), set())
            if not known:
                errors.append(f"source_ingredients[{index}] does not resolve to analyzed market evidence: {market_id}/{field}")
            elif not refs.issubset(known):
                errors.append(f"source_ingredients[{index}] cites unknown frame/transcript evidence for {market_id}/{field}")
        elif owned_id or source_type in {"owned", "owned_ec", "owned_winning_ec"}:
            owned.append(item)
            source = owned_by_id.get(owned_id)
            status = _text(((source or {}).get("owned_evidence") or {}).get("status") or
                           (source or {}).get("evidence_status")).lower()
            if not owned_id or not field:
                errors.append(f"source_ingredients[{index}] owned evidence needs source_ec_id and field")
            elif not source:
                errors.append(f"source_ingredients[{index}] references unknown owned EC {owned_id}")
            elif status not in OWNED_EVIDENCE_STATUSES:
                errors.append(f"source_ingredients[{index}] owned EC {owned_id} is not qualified or winning evidence")
        else:
            errors.append(f"source_ingredients[{index}] must declare market Reel or owned EC evidence")
    if not market:
        missing.append("market_reel_evidence")
    if not owned and not (qualification_bootstrap or source_led_stage_a):
        missing.append("owned_winning_ec_evidence")
    dialogue_market = [item for item in market
                       if _text(item.get("field") or item.get("ingredient")).lower() == "dialogue"]
    if not dialogue_market:
        missing.append("market_dialogue_transcript_evidence")
    for index, item in enumerate(dialogue_market, 1):
        refs = [_text(ref) for ref in (item.get("evidence_ref_ids") or []) if _text(ref)]
        if not any(ref.startswith("transcript:") for ref in refs):
            errors.append(
                f"dialogue market source {index} needs at least one transcript:* evidence reference"
            )
    distinct_market_sources = {_text(item.get("source_reel_id")) for item in market
                               if _text(item.get("source_reel_id"))}
    distinct_owned_sources = {
        _text(item.get("source_ec_id") or item.get("execution_concept_id")) for item in owned
        if _text(item.get("source_ec_id") or item.get("execution_concept_id"))
    }
    return {
        "status": "READY" if not missing and not errors else "MISSING_EVIDENCE",
        "market_source_count": len(market), "owned_ec_source_count": len(owned),
        "distinct_market_source_count": len(distinct_market_sources),
        "distinct_owned_ec_source_count": len(distinct_owned_sources),
        "dialogue_market_source_count": len(dialogue_market),
        "evidence_mode": evidence_mode or "market_plus_owned",
        "qualification_bootstrap": qualification_bootstrap,
        "missing": missing, "errors": errors,
    }


def _dna_synthesis_errors(card: dict) -> tuple[list[str], list[str]]:
    """Validate a new EC assembled from several evidence-linked DNA ingredients.

    The finished episode may be wholly new. This contract prevents a synthetic EC from being a
    disguised one-source copy or an untraceable invention: every DNA field declares its inputs or is
    explicitly marked as connective material, at least three fields use evidence, and at least two
    distinct market/owned sources contribute.
    """
    fidelity = card.get("source_fidelity") or {}
    if _text(fidelity.get("adaptation_mode")).lower() != DNA_SYNTHESIS_MODE:
        return [], []
    missing: list[str] = []
    errors: list[str] = []
    ingredients = [row for row in (card.get("source_ingredients") or []) if isinstance(row, dict)]
    by_id: dict[str, dict] = {}
    for index, ingredient in enumerate(ingredients, 1):
        ingredient_id = _text(ingredient.get("id"))
        if not ingredient_id:
            missing.append(f"source_ingredients[{index}].id")
        elif ingredient_id in by_id:
            errors.append(f"duplicate source ingredient id {ingredient_id}")
        else:
            by_id[ingredient_id] = ingredient

    recipe = card.get("dna_synthesis") or {}
    if not recipe:
        missing.append("dna_synthesis")
        return missing, errors
    sourced_fields = 0
    contributing_sources: set[str] = set()
    for field in DNA_FIELDS:
        row = recipe.get(field) or {}
        if not row:
            missing.append(f"dna_synthesis.{field}")
            continue
        if not _text(row.get("transformation")):
            missing.append(f"dna_synthesis.{field}.transformation")
        refs = [_text(value) for value in (row.get("source_ingredient_ids") or []) if _text(value)]
        connector = row.get("original_connector") is True
        if not refs and not connector:
            errors.append(
                f"dna_synthesis.{field} needs source_ingredient_ids or original_connector=true"
            )
        if refs:
            sourced_fields += 1
        for ref in refs:
            ingredient = by_id.get(ref)
            if not ingredient:
                errors.append(f"dna_synthesis.{field} references unknown ingredient {ref}")
                continue
            market_id = _text(ingredient.get("source_reel_id"))
            owned_id = _text(ingredient.get("source_ec_id") or ingredient.get("execution_concept_id"))
            if market_id:
                contributing_sources.add(f"market:{market_id}")
            elif owned_id:
                contributing_sources.add(f"owned:{owned_id}")
    if sourced_fields < 3:
        errors.append("multi-source DNA synthesis must ground at least three H/S/T/A/Q/P fields")
    if len(contributing_sources) < 2:
        errors.append("multi-source DNA synthesis must combine at least two distinct evidence sources")
    return missing, errors


def _source_fidelity_errors(card: dict, stage: str = "") -> tuple[list[str], list[str]]:
    """Validate the explicit source-mechanic contract used by v2 ECs.

    Legacy cards remain readable. Every newly authored v2 card must state what the source actually
    does, how the adaptation treats each observable dimension, and which frame/transcript evidence
    supports that claim. This prevents a dialogue-only inspiration from being presented as a
    source-faithful remix.
    """
    if _text(card.get("schema_version")) != SOURCE_FIDELITY_SCHEMA:
        return [], []
    fidelity = card.get("source_fidelity") or {}
    missing: list[str] = []
    errors: list[str] = []
    mode = _text(fidelity.get("adaptation_mode")).lower()
    required_fields = ["adaptation_mode", "analysis_coverage", "background_plan", "dimensions"]
    if mode != DNA_SYNTHESIS_MODE:
        required_fields.extend(["primary_source_reel_id", "primary_source_url"])
    for field in required_fields:
        if not fidelity.get(field):
            missing.append(f"source_fidelity.{field}")
    allowed_modes = {DIRECT_COPY_MODE, "source_mechanic_remix", "new_mechanic", DNA_SYNTHESIS_MODE}
    if mode and mode not in allowed_modes:
        errors.append(
            "source_fidelity.adaptation_mode must be direct_copy, source_mechanic_remix, "
            "new_mechanic, or multi_source_dna_synthesis"
        )
    if stage in EARLY_DIRECT_COPY_STAGES and mode and mode != DIRECT_COPY_MODE:
        errors.append(
            f"{stage} permits direct_copy only; remixes, synthesis, and original concepts unlock at Stage B"
        )
    dimensions = fidelity.get("dimensions") or {}
    coverage = fidelity.get("analysis_coverage") or {}
    for field in ("frame_count", "full_duration_reviewed", "transcript_status", "on_screen_text_reviewed"):
        if field not in coverage:
            missing.append(f"source_fidelity.analysis_coverage.{field}")
    try:
        frame_count = int(coverage.get("frame_count") or 0)
    except (TypeError, ValueError):
        frame_count = 0
    if coverage and frame_count < 12:
        errors.append("source_fidelity analysis requires at least 12 distributed frames; use denser sampling for longer or fast-action Reels")
    if coverage and coverage.get("full_duration_reviewed") is not True:
        errors.append("source_fidelity analysis must review the full Reel duration")
    if coverage and _text(coverage.get("transcript_status")).lower() not in {"complete", "no_speech"}:
        errors.append("source_fidelity transcript_status must be complete or no_speech")
    if coverage and coverage.get("on_screen_text_reviewed") is not True:
        errors.append("source_fidelity analysis must review captions and on-screen text")
    background = fidelity.get("background_plan") or {}
    background_mode = _text(background.get("mode")).lower()
    allowed_background_modes = {
        "library_asset", "generated_from_source", "approved_original", "generated_for_synthesis",
    }
    if background_mode and background_mode not in allowed_background_modes:
        errors.append(
            "source_fidelity.background_plan.mode must be library_asset, generated_from_source, "
            "approved_original, or generated_for_synthesis"
        )
    if background_mode == "library_asset" and not background.get("asset_path"):
        missing.append("source_fidelity.background_plan.asset_path")
    if background_mode == "generated_from_source":
        for field in ("source_frame_id", "source_frame_path", "target_asset_path", "status"):
            if not background.get(field):
                missing.append(f"source_fidelity.background_plan.{field}")
    if background_mode in {"approved_original", "generated_for_synthesis"}:
        for field in ("asset_path", "status"):
            if not background.get(field):
                missing.append(f"source_fidelity.background_plan.{field}")
    outfit = fidelity.get("outfit_plan") or {}
    if stage in EARLY_DIRECT_COPY_STAGES and mode == DIRECT_COPY_MODE:
        if not outfit:
            missing.append("source_fidelity.outfit_plan")
        else:
            outfit_mode = _text(outfit.get("mode")).lower()
            if outfit_mode not in OUTFIT_PLAN_MODES:
                errors.append(
                    "source_fidelity.outfit_plan.mode must be library_asset, approved_reference, or generated_edit"
                )
            if not outfit.get("asset_path"):
                missing.append("source_fidelity.outfit_plan.asset_path")
            if _text(outfit.get("status")).lower() not in RESOLVED_ASSET_STATUSES:
                errors.append("Qualification and Stage A require an approved or QA-passed replacement outfit")
            if outfit.get("source_distinct") is not True:
                errors.append("Qualification and Stage A require outfit_plan.source_distinct=true")
        if _text(background.get("status")).lower() not in RESOLVED_ASSET_STATUSES:
            errors.append("Qualification and Stage A require an approved or QA-passed replacement background")
        if background.get("source_distinct") is not True:
            errors.append("Qualification and Stage A require background_plan.source_distinct=true")
    preserve_count = 0
    for name in SOURCE_FIDELITY_DIMENSIONS:
        row = dimensions.get(name) or {}
        if not row:
            missing.append(f"source_fidelity.dimensions.{name}")
            continue
        status = _text(row.get("status")).lower()
        if status not in {"preserve", "adapt", "synthesize"}:
            errors.append(f"source_fidelity.dimensions.{name}.status must be preserve, adapt, or synthesize")
        if status == "preserve":
            preserve_count += 1
        for field in ("source_observation", "adaptation", "evidence_ref_ids"):
            if not row.get(field):
                missing.append(f"source_fidelity.dimensions.{name}.{field}")
        refs = [_text(ref) for ref in (row.get("evidence_ref_ids") or []) if _text(ref)]
        frame_refs = [ref for ref in refs if ref.startswith("frame:")]
        transcript_refs = [ref for ref in refs if ref.startswith("transcript:")]
        if name in {"setting", "camera"} and len(frame_refs) < 2:
            errors.append(f"source_fidelity {name} needs evidence from at least two distributed frames")
        if name == "action_sequence" and len(frame_refs) < 3:
            errors.append("source_fidelity action_sequence needs early, middle and late frame evidence")
        if name in {"dialogue_rhythm", "payoff_structure"} and not transcript_refs:
            errors.append(f"source_fidelity {name} needs transcript evidence")
    if mode == DIRECT_COPY_MODE:
        # A direct copy may rebuild the setting for USR/Position fit. The performance and causal
        # episode remain locked, so camera/action/dialogue/payoff cannot be rewritten.
        for name in ("camera", "action_sequence", "dialogue_rhythm", "payoff_structure"):
            if _text((dimensions.get(name) or {}).get("status")).lower() != "preserve":
                errors.append(f"direct_copy must preserve source_fidelity.dimensions.{name}")
        setting_status = _text((dimensions.get("setting") or {}).get("status")).lower()
        if stage in EARLY_DIRECT_COPY_STAGES:
            if setting_status != "adapt":
                errors.append("Qualification and Stage A direct copies must change the source background/setting")
        elif setting_status not in {"preserve", "adapt"}:
            errors.append("direct_copy setting must be preserve or a declared adaptation")
        contract = fidelity.get("direct_copy_contract") or {}
        if not contract:
            missing.append("source_fidelity.direct_copy_contract")
        else:
            for lock in DIRECT_COPY_CAUSAL_LOCKS:
                if contract.get(lock) is not True:
                    errors.append(f"source_fidelity.direct_copy_contract.{lock} must be true")
            adaptations = contract.get("declared_adaptations")
            if not isinstance(adaptations, list):
                missing.append("source_fidelity.direct_copy_contract.declared_adaptations")
                adaptations = []
            invalid = sorted({_text(value).lower() for value in adaptations if _text(value)}
                             - DIRECT_COPY_ALLOWED_ADAPTATIONS)
            if invalid:
                errors.append("direct_copy contains undeclared or story-changing adaptations: " + ", ".join(invalid))
            changed = {_text(value).lower() for value in (fidelity.get("changed") or []) if _text(value)}
            declared = {_text(value).lower() for value in adaptations if _text(value)}
            if changed - declared:
                errors.append("source_fidelity.changed must be a subset of direct_copy_contract.declared_adaptations")
            if stage in EARLY_DIRECT_COPY_STAGES:
                if not (declared & EARLY_REQUIRED_OUTFIT_ALIASES):
                    errors.append("Qualification and Stage A must declare a replacement outfit")
                if not (changed & EARLY_REQUIRED_OUTFIT_ALIASES):
                    errors.append("Qualification and Stage A must mark the outfit as changed")
                if not (declared & EARLY_REQUIRED_BACKGROUND_ALIASES):
                    errors.append("Qualification and Stage A must declare a replacement background")
                if not (changed & EARLY_REQUIRED_BACKGROUND_ALIASES):
                    errors.append("Qualification and Stage A must mark the background as changed")
    if mode == "source_mechanic_remix" and preserve_count < 4:
        errors.append("source_mechanic_remix must preserve at least four of five source-fidelity dimensions")
    return missing, errors


def generation_brief(cluster_id: str, business_state: dict | None = None) -> dict:
    state = business_state or S.get_business_state()
    stage = _stage({}, state)
    active_route = BS.route() if business_state is None and state.get("test_id") else None
    market = ingredient_bank(cluster_id)
    owned = owned_ec_bank(cluster_id)
    evidence_missing = []
    if not market.get("analyzed_source_count"):
        evidence_missing.append("analyzed market Reel evidence")
    if not owned.get("count") and stage not in EARLY_DIRECT_COPY_STAGES:
        evidence_missing.append("qualified or winning owned EC evidence")
    requirements = [
        "complete H/S/T/A/Q/P with an actual shown Payoff",
        "source ingredient IDs separated from proposed adaptations",
        "complete dialogue_plan with final script, market cadence notes, and transcript evidence",
        "Position proof, ICP desire served, Brand fit and production requirements",
        "use schema_version execution-concept.v2 and pass source_fidelity before storyboard work",
        "reject Hook rewrites presented as new Execution Concepts",
    ]
    allowed_modes = [DIRECT_COPY_MODE, "source_mechanic_remix", DNA_SYNTHESIS_MODE]
    if stage in EARLY_DIRECT_COPY_STAGES:
        allowed_modes = [DIRECT_COPY_MODE]
        requirements.extend([
            "select a fully reviewed market episode that already fits the locked Strategy Cluster",
            "preserve premise, roles, beats, motion, timing, framing, dialogue function and payoff",
            "declare identity, outfit, background and USR/Position adaptations",
            "keep the resolved production package fixed across the EC's three Reel Variants",
        ])
    else:
        requirements.extend([
            "new coherent causal story inside the selected Context x Core Tension when drafting a fresh EC",
            "for multi-source synthesis, map all H/S/T/A/Q/P fields to ingredient IDs or original connectors",
            "ground at least three DNA fields and combine at least two distinct evidence sources",
        ])
    return {
        "schema_version": "ec-generation-brief.v1",
        "fixed": {
            "icp": state.get("active_icp"),
            "position": state.get("active_position"),
            "brand_core": state.get("active_brand_core"),
            "strategy_cluster": cluster_id,
            "format": state.get("format"),
            "stage": state.get("stage"),
            "test_id": state.get("test_id"),
        },
        "ingredient_bank": market,
        "owned_ec_bank": owned,
        "evidence_gate": {
            "status": "READY" if not evidence_missing else "MISSING_EVIDENCE",
            "missing": evidence_missing,
            "rule": ("Qualification may bootstrap from complete market evidence; later stages also require mature owned evidence."
                     if stage == "account_qualification" else
                     "Every new EC must use traceable analyzed market and mature owned ingredients."),
        },
        "stage_source_policy": {"stage": stage, "allowed_adaptation_modes": allowed_modes},
        "business_route": active_route,
        "creative_permission": (active_route or {}).get("creative_permission") if active_route else
                               {"allowed": True, "code": "UNTETHERED_CREATIVE"},
        "requirements": requirements,
    }


def validate_card(card: dict, existing: list[dict] | None = None,
                  business_state: dict | None = None) -> dict:
    dna = card.get("dna") or card.get("reel_dna") or {}
    missing = [k for k in DNA_FIELDS if not _text(dna.get(k))]
    required = {
        "id": card.get("id"), "story": card.get("story"),
        "strategy_cluster": card.get("strategy_cluster"), "format": card.get("format"),
        "context": card.get("context"), "core_tension": card.get("core_tension"),
        "material_origin": card.get("material_origin"),
        "brand_fit": card.get("brand_fit"), "position_proof": card.get("position_proof"),
        "icp_desire": card.get("icp_desire"), "production_requirements": card.get("production_requirements"),
        "dialogue_plan": card.get("dialogue_plan"),
    }
    missing += [k for k, value in required.items() if not value]
    if not card.get("source_ingredients"):
        missing.append("source_ingredients")
    constraint_errors: list[str] = []
    dialogue_plan = card.get("dialogue_plan") or {}
    if dialogue_plan:
        for key in ("script", "cadence_notes", "market_source_reel_ids"):
            if not dialogue_plan.get(key):
                missing.append(f"dialogue_plan.{key}")
        if _text(card.get("schema_version")) == SOURCE_FIDELITY_SCHEMA:
            speaker_turns = dialogue_plan.get("speaker_turns") or []
            if not speaker_turns:
                missing.append("dialogue_plan.speaker_turns")
            else:
                for index, turn in enumerate(speaker_turns):
                    if not isinstance(turn, dict) or not _text(turn.get("speaker")) or not _text(turn.get("line")):
                        constraint_errors.append(
                            f"dialogue_plan.speaker_turns[{index}] requires speaker and line"
                        )
            natural_check = dialogue_plan.get("natural_dialogue_check") or {}
            if not natural_check:
                missing.append("dialogue_plan.natural_dialogue_check")
            else:
                required_checks = {
                    "read_aloud": True,
                    "no_expository_premise_lines": True,
                    "no_generic_ad_copy": True,
                    "source_cadence_preserved": True,
                }
                for check, expected in required_checks.items():
                    if natural_check.get(check) is not expected:
                        constraint_errors.append(
                            f"dialogue_plan.natural_dialogue_check.{check} must be true"
                        )
        declared_dialogue_sources = {
            _text(value) for value in (dialogue_plan.get("market_source_reel_ids") or []) if _text(value)
        }
        ingredient_dialogue_sources = {
            _text(item.get("source_reel_id"))
            for item in (card.get("source_ingredients") or [])
            if isinstance(item, dict)
            and _text(item.get("field") or item.get("ingredient")).lower() == "dialogue"
            and _text(item.get("source_reel_id"))
        }
        if declared_dialogue_sources and not declared_dialogue_sources.issubset(ingredient_dialogue_sources):
            constraint_errors.append(
                "dialogue_plan.market_source_reel_ids must resolve to dialogue source_ingredients"
            )
        if _text(card.get("schema_version")) == SOURCE_FIDELITY_SCHEMA:
            reviews = card.get("source_scene_reviews") or []
            if not reviews:
                missing.append("source_scene_reviews")
            reviews_by_source = {
                _text(row.get("source_reel_id")): row
                for row in reviews if isinstance(row, dict) and _text(row.get("source_reel_id"))
            }
            for source_id in declared_dialogue_sources:
                review = reviews_by_source.get(source_id)
                if not review:
                    missing.append(f"source_scene_reviews[{source_id}]")
                    continue
                if _text(review.get("availability_status")).lower() != "available":
                    constraint_errors.append(
                        f"source_scene_reviews[{source_id}] cannot supply dialogue lineage because the Reel is unavailable"
                    )
                if review.get("full_sequence_reviewed") is not True:
                    constraint_errors.append(
                        f"source_scene_reviews[{source_id}] must review the full ordered sequence"
                    )
                for field in ("visible_characters", "implied_characters", "character_actions", "camera_relationship"):
                    if field not in review or review.get(field) in (None, ""):
                        missing.append(f"source_scene_reviews[{source_id}].{field}")
                attribution = _text(review.get("speaker_attribution_status")).lower()
                if attribution not in SOURCE_SCENE_ATTRIBUTION_STATUSES:
                    constraint_errors.append(
                        f"source_scene_reviews[{source_id}] has unresolved speaker attribution and cannot supply dialogue lineage"
                    )
                if attribution == "complete_for_cited_lines" and review.get("unresolved_turns_excluded") is not True:
                    constraint_errors.append(
                        f"source_scene_reviews[{source_id}] must exclude unresolved turns from dialogue lineage"
                    )
                if attribution != "no_speech":
                    observed_turns = review.get("speaker_turns") or []
                    if not observed_turns:
                        missing.append(f"source_scene_reviews[{source_id}].speaker_turns")
                    for index, turn in enumerate(observed_turns):
                        if not isinstance(turn, dict) or not _text(turn.get("speaker")) or not _text(turn.get("line")):
                            constraint_errors.append(
                                f"source_scene_reviews[{source_id}].speaker_turns[{index}] requires speaker and line"
                            )
    origin = _text(card.get("material_origin")).lower()
    if origin and origin not in {"original", "adapted", "hybrid"}:
        constraint_errors.append("material_origin must be original, adapted, or hybrid")
    fidelity_mode = _text((card.get("source_fidelity") or {}).get("adaptation_mode")).lower()
    if origin == "original" and fidelity_mode != DNA_SYNTHESIS_MODE:
        constraint_errors.append(
            "original ECs require source_fidelity.adaptation_mode=multi_source_dna_synthesis"
        )
    stage = _stage(card, business_state)
    if stage in EARLY_DIRECT_COPY_STAGES:
        if _text(card.get("schema_version")) != SOURCE_FIDELITY_SCHEMA:
            constraint_errors.append(f"{stage} requires schema_version={SOURCE_FIDELITY_SCHEMA}")
        if fidelity_mode != DIRECT_COPY_MODE:
            constraint_errors.append(f"{stage} requires source_fidelity.adaptation_mode=direct_copy")
    if stage in EARLY_DIRECT_COPY_STAGES and origin == "original":
        constraint_errors.append(f"{stage} cannot use original material; use a direct reference copy")
    fidelity_missing, fidelity_errors = _source_fidelity_errors(card, stage)
    missing.extend(fidelity_missing)
    constraint_errors.extend(fidelity_errors)
    synthesis_missing, synthesis_errors = _dna_synthesis_errors(card)
    missing.extend(synthesis_missing)
    constraint_errors.extend(synthesis_errors)
    cluster_id = _id(card.get("strategy_cluster"))
    parts = _cluster_parts(cluster_id) if cluster_id else None
    if cluster_id and not parts:
        constraint_errors.append(f"unknown or malformed Strategy Cluster {cluster_id}")
    if parts:
        expected_context, expected_tension = parts
        if _comparable(card.get("context")) != _comparable(expected_context):
            constraint_errors.append(f"Context must match {cluster_id}: {expected_context}")
        if _comparable(card.get("core_tension")) != _comparable(expected_tension):
            constraint_errors.append(f"Core Tension must match {cluster_id}: {expected_tension}")
    feasibility = card.get("production_feasibility")
    if feasibility is False or _text(feasibility).lower() in {"impossible", "blocked", "infeasible"}:
        constraint_errors.append("production is explicitly infeasible")
    if business_state:
        expected_cluster = _id(business_state.get("strategy_cluster"))
        expected_format = _id(business_state.get("format"))
        active_icp = _id(business_state.get("active_icp"))
        active_position = _id(business_state.get("active_position"))
        active_brand = _id(business_state.get("active_brand_core"))
        constraints = card.get("constraints") or {}
        if expected_cluster and cluster_id != expected_cluster:
            constraint_errors.append(f"Strategy Cluster must match active {expected_cluster}")
        if expected_format and _id(card.get("format")) != expected_format:
            constraint_errors.append(f"Format must match active {expected_format}")
        if active_icp and _id(constraints.get("icp_id")) not in {"", active_icp}:
            constraint_errors.append(f"ICP must match active {active_icp}")
        if active_position and _id(constraints.get("position_id")) not in {"", active_position}:
            constraint_errors.append(f"Position must match active {active_position}")
        if active_brand and _id(constraints.get("brand_core_id")) not in {"", active_brand}:
            constraint_errors.append(f"Brand Core must match active {active_brand}")
    peers = existing if existing is not None else S.get_episode_cards()
    grounding = _grounding(card, peers, cluster_id)
    missing.extend(grounding["missing"])
    constraint_errors.extend(grounding["errors"])
    duplicates = [{"id": row.get("id"), "similarity": round(similarity(card, row), 3)}
                  for row in peers if row.get("id") != card.get("id") and similarity(card, row) >= 0.72]
    return {"valid": not missing and not duplicates and not constraint_errors,
            "missing": sorted(set(missing)), "constraint_errors": constraint_errors,
            "duplicates": sorted(duplicates, key=lambda x: x["similarity"], reverse=True),
            "grounding": grounding,
            "story_signature": story_signature(card)}


def save_card(card: dict) -> dict:
    state = S.get_business_state()
    constraints = {
        "icp_id": _id((card.get("constraints") or {}).get("icp_id") or state.get("active_icp")),
        "position_id": _id((card.get("constraints") or {}).get("position_id") or state.get("active_position")),
        "brand_core_id": _id((card.get("constraints") or {}).get("brand_core_id") or state.get("active_brand_core")),
        "strategy_cluster_id": _id(card.get("strategy_cluster")),
        "format_id": _id(card.get("format")), "test_id": state.get("test_id"), "stage": state.get("stage"),
    }
    candidate = {**card, "constraints": constraints}
    verdict = validate_card(candidate, business_state=state)
    if not verdict["valid"]:
        raise ValueError(json.dumps(verdict, ensure_ascii=False))
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    stored = {**candidate, "dna": {k: _text((card.get("dna") or card.get("reel_dna") or {}).get(k))
                               for k in DNA_FIELDS}, "updated_at": now}
    stored.setdefault("created_at", now)
    # Keep the source-fidelity schema and save through the same revisioned EC
    # registry used by the Work page. A validated card awaits operator review.
    if "workspace" not in stored:
        stored["workspace"] = {"status": "in_review", "title": card.get("premise") or card.get("id")}
    stored["workspace"] = {k: v for k, v in (stored.get("workspace") or {}).items()
                           if k not in {"revision", "updated_at", "created_at", "history", "test_assignments"}}
    for controlled in ("owned_evidence", "evidence_status", "approved_plan", "approved_plan_id"):
        stored.pop(controlled, None)
    try:
        from . import reel_workspace as RW
    except ImportError:
        import reel_workspace as RW
    previous = RW.get_card(str(card.get("id") or ""))
    revision = int((previous.get("workspace") or {}).get("revision") or 0) if previous else None
    return RW.save_card(stored, expected_revision=revision, actor="episode_cards")


def queue_card(card: dict, route_spec: dict | None = None) -> dict:
    """Stage an approved EC for the normal immutable-plan workflow; make no provider call."""
    state = S.get_business_state()
    verdict = validate_card(card, [r for r in S.get_episode_cards() if r.get("id") != card.get("id")],
                            business_state=state)
    if not verdict["valid"]:
        raise ValueError(json.dumps(verdict, ensure_ascii=False))
    spec = route_spec or {}
    active_route = BS.route() if state.get("test_id") else None
    permission = ((active_route or {}).get("creative_permission") or
                  BS.creative_permission(active_route)) if active_route else {
                      "allowed": True, "code": "UNTETHERED_CREATIVE"}
    if not permission.get("allowed"):
        raise PermissionError(json.dumps({"creative_permission": permission,
                                          "business_route": active_route}, ensure_ascii=False))
    try:
        from . import reel_workspace as RW
    except ImportError:
        import reel_workspace as RW
    saved = (RW._remote("get", {"ec_id": str(card.get("id") or ""), "section": "full"})
             if os.name == "nt" else RW.get_card(str(card.get("id") or "")))
    test_id = str(state.get("test_id") or "")
    packet_fields = {}
    if test_id:
        if not saved or (saved.get("workspace") or {}).get("status") != "approved":
            raise ValueError("save and approve this EC in Work before test-bound production")
        rv_id = str(spec.get("reel_variant_id") or ((saved.get("variants") or [{}])[0].get("id") or ""))
        packet_fields = RW.queue_fields(saved, RW.production_packet(saved, test_id, rv_id))
    return S.add_gen_item({
        "source": "episode_card", "status": "queued", "intent": spec.get("intent") or "original_creative",
        "method": spec.get("method") or "auto", "lane": spec.get("engine") or "auto",
        "engine_preference": spec.get("engine") or "auto", "engine_policy": spec.get("engine_policy") or "preferred",
        "format": card.get("format"), "scene_count": spec.get("scene_count"),
        "characters": spec.get("characters"), "complex_action": spec.get("complex_action"),
        "volume_priority": spec.get("volume_priority"), "needs_captions": spec.get("needs_captions"),
        "instructions": card.get("story") or "", "strategy_cluster": card.get("strategy_cluster"),
        "dna_mode": "manual", "reel_dna": card.get("dna") or card.get("reel_dna"),
        "test_id": state.get("test_id"), "ofm_stage": state.get("stage"),
        "ofm_action": (active_route or {}).get("next_action"),
        "ofm_gate_snapshot": active_route,
        "profile_id": (state.get("account") or {}).get("id"),
        "position_id": (state.get("active_position") or {}).get("id"),
        "brand_core_id": (state.get("active_brand_core") or {}).get("id"),
        "execution_concept_id": card.get("id"), "reel_variant_id": (spec.get("reel_variant_id") or rv_id) if test_id else spec.get("reel_variant_id"),
        "reference_assets": spec.get("reference_assets") or [], "source_video": spec.get("source_video"),
        "first_frame": spec.get("first_frame"), "storyboard": spec.get("storyboard"),
        "storyboard_package_id": spec.get("storyboard_package_id"),
        "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
        **packet_fields,
    })


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Execution Concept card tools")
    sub = parser.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("ingredients"); q.add_argument("cluster_id")
    q = sub.add_parser("brief"); q.add_argument("cluster_id")
    q = sub.add_parser("validate"); q.add_argument("card")
    q = sub.add_parser("save"); q.add_argument("card")
    args = parser.parse_args(argv)
    if args.cmd == "ingredients": out = ingredient_bank(args.cluster_id)
    elif args.cmd == "brief": out = generation_brief(args.cluster_id)
    else:
        card = json.loads(Path(args.card).read_text(encoding="utf-8"))
        out = validate_card(card) if args.cmd == "validate" else save_card(card)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
