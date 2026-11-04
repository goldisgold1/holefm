"""Deterministic creative-requirement -> production-method router.

Iterative OFM decides *what* content/test is allowed.  This module decides *how*
an approved Execution Concept should be produced.  Provider selection never
changes the business stage, and an explicit operator lock always wins (with a
visible compatibility warning when required inputs are missing).
"""
from __future__ import annotations

from typing import Any


ENGINES = {"seedance", "wan3", "kling_mc", "kling3", "scail2", "carousel"}

# The operator works with Codex per Reel. Auto-routing is a recommendation that
# becomes executable only through the normal immutable-plan approval gate. A
# saved per-job engine or method selection wins. WAN and Seedance video input is
# a per-Reel creative/cost decision rather than an automatic consequence of
# having a source Reel available.
ROUTE_AUDIT = {
    "RA-01": {
        "question": "When WAN 3.0 and Seedance 2.0 can both execute a Reel, what exact rule chooses between them?",
        "status": "confirmed_operator_rule",
        "rule": "WAN 3.0 is the default for most 1:1 source copies; Seedance is reserved for complicated videos, multiple characters, complicated blocking, or long narrative stories.",
        "confirmed_at": "2026-09-21",
    },
    "RA-02": {
        "question": "For an exact 1:1 source copy, what rule chooses WAN 3.0, Kling Motion Control, or AIO SCAIL-2?",
        "status": "confirmed_operator_rule",
        "rule": "Talking-head direct copies use Kling Motion Control; dance, choreography, or movement-only copies use AIO SCAIL-2; other straightforward 1:1 copies use WAN 3.0.",
        "confirmed_at": "2026-09-21",
    },
    "RA-03": {
        "question": "For a WAN/Seedance job, when should storyboard be used instead of the direct reference-video method?",
        "status": "confirmed_operator_rule",
        "rule": "For WAN and Seedance, provider video input is optional and chosen per Reel. Use it when exact motion/camera/timing fidelity justifies the added input-duration cost; otherwise use a prepared first frame or storyboard and keep the source video as offline evidence only.",
        "confirmed_at": "2026-09-21",
    },
}

FORMAT_ALIASES = {
    "talking head": "talking_head",
    "talking-head": "talking_head",
    "cta virality": "talking_head",
    "dance": "dancing",
    "choreography": "dancing",
    "movement": "movement_only",
    "movement only": "movement_only",
    "motion only": "movement_only",
    "two person": "two_person_skit",
    "two-person": "two_person_skit",
    "multi scene": "multi_scene_skit",
    "multi-scene": "multi_scene_skit",
    "complex solo": "complex_solo",
    "static image": "carousel",
}


def _norm(value: Any) -> str:
    raw = str(value or "").strip().lower()
    raw = FORMAT_ALIASES.get(raw, raw)
    return raw.replace("-", "_").replace(" ", "_")


def _bool(value: Any) -> bool:
    return value is True or str(value).strip().lower() in {"1", "true", "yes", "high", "required"}


def _source_present(job: dict) -> bool:
    return bool(job.get("source_video") or job.get("source_asset") or job.get("ref_url") or
                job.get("has_driving_video"))


def _use_provider_video_input(job: dict) -> bool:
    """Choose whether WAN/Seedance receives the source video as a provider input."""
    choice = _norm(job.get("video_input_mode") or job.get("provider_video_input"))
    if choice in {"with_video", "use_video", "video", "true", "yes", "required"}:
        return True
    if choice in {"without_video", "no_video", "omit_video", "false", "no", "none"}:
        return False
    method = _norm(job.get("method") or "auto")
    if method in {"driving_video", "reference_video", "video_input"}:
        return True
    if method in {"storyboard", "first_frame", "direct_prompt"}:
        return False
    return _bool(job.get("exact_motion_needed") or job.get("motion_is_point"))


def _choose_auto(job: dict) -> tuple[str, str, list[str]]:
    fmt = _norm(job.get("format"))
    intent = _norm(job.get("intent") or "direct_copy")
    requested_method = _norm(job.get("method") or "auto")
    characters = int(job.get("characters") or (2 if job.get("multi_character") else 1) or 1)
    scenes = int(job.get("scene_count") or 1)
    complex_action = _bool(job.get("complex_action") or job.get("complexity") == "high")
    exact_motion = _bool(job.get("exact_motion_needed") or job.get("motion_is_point"))
    volume = _bool(job.get("volume_priority"))
    has_source = _source_present(job)

    if fmt in {"carousel", "static", "static_image", "photo"}:
        return "carousel", "static/carousel content uses the image carousel lane", []
    if fmt in {"dancing", "dance", "movement_only", "motion_only", "choreography"}:
        return "scail2", "dance, choreography, or movement-only copies use AIO SCAIL-2", []
    long_story = _bool(job.get("long_story") or job.get("narrative_story"))
    complicated = characters >= 2 or scenes >= 3 or complex_action or long_story or fmt in {
        "skit", "skits", "two_person_skit", "multi_scene_skit", "complex_solo", "storyboard",
        "long_story", "narrative_story",
    }
    # A generic "skit" label is not enough by itself to make the story complex;
    # character count, scene count and the explicit complexity flag control it.
    if fmt in {"skit", "skits"} and characters < 2 and scenes < 3 and not complex_action:
        complicated = False

    if requested_method == "storyboard":
        if complicated:
            return "seedance", "operator-selected storyboard on a complex or multi-character story uses Seedance", []
        return "wan3", "operator-selected storyboard on a 1:1 character/outfit copy uses WAN for lower cost", []

    if complicated:
        return "seedance", "complicated video, multiple characters, blocking, or a long story uses Seedance", []

    if fmt in {"talking_head", "cta_virality", "direct_to_camera"}:
        return "kling_mc", "talking heads use Kling Motion Control; a driving performance is required", []

    if intent == "original_creative" and requested_method == "first_frame":
        return "wan3", "confirmed: straightforward single-person first-frame animation uses WAN 3.0", []
    return ("wan3", "straightforward 1:1 character/outfit copy recommends WAN 3.0 for this plan", [])


def _method_for(engine: str, job: dict) -> str:
    requested = _norm(job.get("method") or "auto")
    has_source = _source_present(job)
    use_video = _use_provider_video_input(job)
    intent = _norm(job.get("intent") or "direct_copy")
    scenes = int(job.get("scene_count") or 1)
    characters = int(job.get("characters") or (2 if job.get("multi_character") else 1) or 1)
    complex_action = _bool(job.get("complex_action") or job.get("complexity") == "high")

    if engine == "carousel":
        return "carousel_slides"
    if engine == "kling_mc":
        return "kling_motion_control"
    if engine == "scail2":
        return "scail_first_frame_motion"
    if engine == "kling3":
        return "kling_first_frame" if (requested == "first_frame" or job.get("first_frame")) else "kling_direct_prompt"
    if engine == "seedance":
        if requested == "storyboard" or (not use_video and (has_source or scenes >= 2 or characters >= 2 or complex_action)):
            return "seedance_storyboard"
        if use_video:
            return "seedance_driving_video"
        if requested == "first_frame" or job.get("first_frame"):
            return "seedance_first_frame"
        return "seedance_direct_prompt"
    if engine == "wan3":
        if use_video:
            return "wan_reference_video"
        if requested == "first_frame":
            return "wan_first_frame"
        if requested == "storyboard" or intent == "direct_copy":
            return "wan_storyboard"
        if job.get("first_frame"):
            return "wan_first_frame"
        return "wan_direct_prompt"
    raise ValueError(f"unsupported production engine {engine!r}")


def _settings(engine: str, method: str, job: dict) -> dict:
    provider_video_input = method in {
        "seedance_driving_video", "wan_reference_video", "kling_motion_control", "scail_first_frame_motion",
    }
    if engine == "seedance":
        out = {"provider": "kie", "model": "seedance-2.0", "resolution": "720p",
               "aspect_ratio": "9:16", "duration": "match_source" if _source_present(job) else "decide_in_plan",
               "nsfw_checker": False, "provider_video_input": provider_video_input,
               "billing_basis": "input_plus_output" if provider_video_input else "output_only"}
    elif engine == "wan3":
        out = {"provider": "kie", "model": "wan-3.0", "resolution": "720p",
               "aspect_ratio": "9:16", "duration": "match_source" if _source_present(job) else "decide_in_plan",
               "provider_video_input": provider_video_input,
               "billing_basis": "input_plus_output" if provider_video_input else "output_only"}
    elif engine == "kling_mc":
        out = {"provider": "kling_web_motion_control", "model": "kling-3.0-pro-mc",
               "resolution": "1080p", "aspect_ratio": "match_source", "positive_prompt": None,
               "negative_prompt": None}
    elif engine == "kling3":
        out = {"provider": "kling", "model": "kling-3.0", "resolution": "1080p"}
    elif engine == "scail2":
        out = {"provider": "aio", "model": "aio-scail-2", "aspect_ratio": "match_source",
               "duration": "match_source"}
    else:
        out = {"asset": "static_slides"}
    overrides = job.get("settings_overrides") or {}
    if isinstance(overrides, dict):
        out.update(overrides)
    return out


def _video_input_summary(engine: str, method: str, job: dict) -> dict:
    provider_input = method in {
        "seedance_driving_video", "wan_reference_video", "kling_motion_control", "scail_first_frame_motion",
    }
    if engine in {"kling_mc", "scail2"}:
        reason = "required by the selected motion-copy engine"
    elif provider_input:
        reason = "selected for stronger source motion, camera, and timing fidelity"
    else:
        reason = "omitted to reduce cost and allow first-frame/storyboard control; source remains offline evidence"
    return {
        "provider_input": provider_input,
        "source_available": _source_present(job),
        "selection": "with_video" if provider_input else "without_video",
        "reason": reason,
    }


def _recipe(engine: str, method: str, job: dict) -> tuple[list[str], list[str], str, dict, list[str]]:
    has_source = _source_present(job)
    prep: list[str] = []
    required: list[str] = []
    post: list[str] = []
    prompt_family = "operator_confirmed_prompt"

    if method in {"kling_motion_control", "scail_first_frame_motion"}:
        required += ["driving_video", "identity_reference"]
        prep += ["extract_or_select_source_first_frame", "gpt_identity_faceswap", "image_qa"]
        if job.get("outfit_reference") or job.get("outfit_instruction"):
            prep += ["gpt_outfit_edit_from_accepted_faceswap", "image_qa"]
        if job.get("background_instruction"):
            prep += ["gpt_background_edit_from_accepted_image", "image_qa"]
        prep += ["use_accepted_character_frame"]
        prompt_family = "no_prompt_unless_operator_requests_adjustment" if engine == "kling_mc" else "saved_scail2_recipe"
    elif method in {"seedance_storyboard", "wan_storyboard"}:
        required += ["identity_reference", "approved_execution_concept"]
        if has_source:
            required.append("source_video")
            prep += ["gemini_source_video_analysis", "extract_eight_storyboard_frames"]
        prep += ["codex_storyboard_prompt", "generate_storyboard_image", "storyboard_identity_and_continuity_qa"]
        prompt_family = "seedance_storyboard_json" if engine == "seedance" else "wan_storyboard_json"
    elif method in {"seedance_driving_video", "wan_reference_video"}:
        required += ["source_video", "identity_reference"]
        prep += ["map_reference_roles", "preserve_source_performance_and_timing"]
        prompt_family = "seedance_easymode_copy" if engine == "seedance" else "wan_identity_outfit_reference"
    elif method.endswith("first_frame"):
        required += ["approved_first_frame", "approved_execution_concept"]
        prep += ["gpt_first_frame_preparation", "image_qa"]
        prompt_family = f"{engine}_first_frame_motion"
    elif method.endswith("direct_prompt"):
        required += ["approved_execution_concept", "identity_reference"]
        prep += ["creative_scene_compiler" if engine in {"seedance", "wan3"} else "prompt_from_episode_card"]
        prompt_family = f"{engine}_direct_prompt"
    elif method == "carousel_slides":
        required += ["approved_slide_plan", "identity_reference"]
        prep += ["carousel_slide_assets", "per_slide_identity_qa"]
        prompt_family = "carousel_image_pack"

    audio = {
        "generation": "provider_generated" if not has_source else "reference_or_generated_per_endpoint",
        "final": "restore_source_audio" if has_source else "keep_generated_audio",
    }
    if has_source:
        post.append("restore_or_verify_source_audio")
    if job.get("needs_captions"):
        post += ["chatcut_transcribe", "chatcut_caption_style"]
    post += ["production_qa", "export_vertical_reel"] if engine != "carousel" else ["carousel_qa"]
    return prep, required, prompt_family, audio, post


def route_job(job: dict) -> dict:
    """Return a complete, reviewable production route for one queue job."""
    explicit = _norm(job.get("engine_preference") or job.get("lane") or "auto")
    legacy_alias = explicit == "kling_web"
    if legacy_alias:
        explicit = "kling3"
    policy = _norm(job.get("engine_policy") or "preferred")
    if explicit and explicit != "auto":
        if explicit not in ENGINES:
            raise ValueError(f"unknown production engine: {explicit}")
        engine = explicit
        reason = "operator-locked engine" if policy == "locked" else "operator-preferred engine retained for plan review"
        audit_ids: list[str] = []
    else:
        engine, reason, audit_ids = _choose_auto(job)
        policy = "auto"

    method = _method_for(engine, job)
    prep, required, prompt_family, audio, post = _recipe(engine, method, job)
    stage = _norm(job.get("ofm_stage") or job.get("stage"))
    early_direct_copy = stage in {"account_qualification", "stage_a"}
    if early_direct_copy:
        required += ["replacement_outfit", "replacement_background"]
        prep += ["resolve_and_qa_replacement_outfit", "resolve_and_qa_replacement_background"]
    missing: list[str] = []
    has_source = _source_present(job)
    if "driving_video" in required and not has_source:
        missing.append("driving_video")
    if "approved_first_frame" in required and not (job.get("first_frame") or job.get("reference_assets")):
        missing.append("approved_first_frame")
    refs = job.get("identity_images") or job.get("reference_assets") or []
    if "identity_reference" in required and not refs and not job.get("character_profile"):
        missing.append("identity_reference")
    if "approved_execution_concept" in required:
        dna = job.get("reel_dna") or {}
        if not all(str(dna.get(k) or "").strip() for k in
                   ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")):
            missing.append("complete_HSTAQP_execution_concept")
    reference_assets = [row for row in (job.get("reference_assets") or []) if isinstance(row, dict)]
    selected_assets = job.get("asset_selections") or {}
    fidelity = job.get("source_fidelity") or {}
    outfit_plan = fidelity.get("outfit_plan") or {}
    background_plan = fidelity.get("background_plan") or {}
    has_outfit_change = bool(
        job.get("outfit_reference") or job.get("outfit_instruction")
        or any(_norm(row.get("role")) == "wardrobe" for row in reference_assets)
        or selected_assets.get("wardrobe")
        or (outfit_plan.get("source_distinct") is True and outfit_plan.get("asset_path"))
    )
    has_background_change = bool(
        job.get("setting_reference") or job.get("background_instruction")
        or any(_norm(row.get("role")) == "setting" for row in reference_assets)
        or selected_assets.get("setting")
        or (background_plan.get("source_distinct") is True and
            (background_plan.get("asset_path") or background_plan.get("target_asset_path")))
    )
    if "replacement_outfit" in required and not has_outfit_change:
        missing.append("replacement_outfit")
    if "replacement_background" in required and not has_background_change:
        missing.append("replacement_background")

    warnings: list[str] = []
    if legacy_alias:
        warnings.append("Legacy kling_web selection is represented as the current Kling 3.0 generation lane.")
    requested_method = _norm(job.get("method") or "auto")
    if engine == "kling_mc" and requested_method in {"storyboard", "direct_prompt"}:
        warnings.append("Kling Motion Control copies a driving performance; storyboard/direct-prompt intent needs another engine or a driving video.")
    if engine == "scail2" and _norm(job.get("format")) not in {"dancing", "dance"}:
        warnings.append("SCAIL-2 is the saved dancing preset; confirm this explicit non-dance use before approval.")
    if method in {"seedance_storyboard", "wan_storyboard"} and not job.get("storyboard"):
        warnings.append("Storyboard generation is a required preparation step and is not yet complete.")

    audit_items = [{"id": item_id, **ROUTE_AUDIT[item_id]} for item_id in audit_ids]
    return {
        "schema_version": "production-route.v1",
        "engine": engine,
        "lane": engine,
        "method": method,
        "method_id": f"{engine}:{method}",
        "policy": policy,
        "status": ("missing_inputs" if missing else
                   "route_audit_pending" if audit_items else
                   ("review_required" if warnings else "ready_to_plan")),
        "reason": reason,
        "prompt_family": prompt_family,
        "preproduction": prep,
        "required_inputs": required,
        "missing_inputs": missing,
        "settings": _settings(engine, method, job),
        "video_input": _video_input_summary(engine, method, job),
        "audio": audio,
        "postproduction": post,
        "warnings": warnings,
        "route_audit": audit_items,
        "decision_trace": {
            "explicit_engine": explicit if explicit and explicit != "auto" else None,
            "operator_policy": policy,
            "audit_pending": bool(audit_items),
            "per_job_plan_approval_required": True,
        },
    }


def explain_matrix() -> list[dict]:
    """Compact route matrix for the dashboard/skill reference."""
    return [
        {"need": "dance, choreography, or movement-only copy", "engine": "scail2", "method": "scail_first_frame_motion"},
        {"need": "1:1 source talking head / exact performance", "engine": "kling_mc recommendation", "method": "kling_motion_control"},
        {"need": "other straightforward 1:1 character/outfit/background copy", "engine": "wan3 recommendation", "method": "first_frame by default; reference_video when exact motion justifies input cost"},
        {"need": "complicated video, long story, blocking, or multiple characters", "engine": "seedance recommendation", "method": "storyboard by default; driving_video when exact motion justifies input cost"},
        {"need": "storyboard explicitly selected", "engine": "wan3 for simple 1:1; seedance for complex/multi-character", "method": "storyboard"},
        {"need": "static carousel", "engine": "carousel", "method": "carousel_slides"},
    ]


def audit_registry() -> list[dict]:
    """Return the recorded routing-policy decisions."""
    return [{"id": key, **value} for key, value in ROUTE_AUDIT.items()]
