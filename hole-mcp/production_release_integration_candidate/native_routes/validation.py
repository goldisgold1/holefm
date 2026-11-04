"""Explicit Reel v3 derivative. No frozen validation or route is relabelled.

All v1 field, owner-lineage, stage, cost, dependency, duplicate and QA checks are
retained. Only the Seedance first-frame route is added in this schema. Non-v3
exports delegate unchanged to the frozen Studio/Reel validator.
"""
import hashlib
import json
import re

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
ROUTES = {"image_composite", "image_storyboard", "body_correction", "carousel_slide",
          "wan_one_take", "wan_storyboard", "seedance_storyboard", "seedance_first_frame", "kling_motion_control", "scail_motion"}
STAGES = {"first_frame", "storyboard", "body_correction", "carousel_slide", "video_master"}
SETTINGS = {"aspect_ratio", "resolution", "quality", "output_format", "duration_seconds",
            "seed", "keep_original_sound", "motion_direction", "element_id", "bind_name",
            "output_count", "audio_mode", "reference_video_charge_approved"}


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def approval_digest(plan_digest, job_keys) -> str:
    """Exact serialized keys; values preserve the native job order."""
    return digest({"plan_digest": plan_digest, "job_keys": job_keys})


def fields(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError("invalid_native_export_fields")


def text(value, maximum, pattern=None):
    if not isinstance(value, str) or not value or len(value) > maximum or (pattern and not pattern.fullmatch(value)):
        raise ValueError("invalid_native_export_value")


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid_native_export_integer")


SCHEMA = "reels-native-batch-export.v3"


def _validate_v3(snapshot: dict, pool_config: dict) -> dict:
    fields(snapshot, {"schema", "native_plan_id", "native_digest", "origin", "brief", "workflow", "gates", "jobs"})
    if snapshot["schema"] != SCHEMA:
        raise ValueError("unsupported_native_export_version")
    text(snapshot["native_plan_id"], 96, ID)
    text(snapshot["native_digest"], 64, SHA)
    text(snapshot["brief"], 16000)
    fields(snapshot["origin"], {"system", "task_id", "task_revision", "brief_digest", "canonical_task_key", "source_lineage_digest"})
    if snapshot["origin"]["system"] not in {"marketing", "self"}:
        raise ValueError("native_origin_required")
    text(snapshot["origin"]["task_id"], 96, ID)
    # Native Marketing/Self task revisions are SHA-256 opaque values. Never
    # coerce them into this ledger's unrelated integer batch/job revisions.
    text(snapshot["origin"]["task_revision"], 64, SHA)
    text(snapshot["origin"]["canonical_task_key"], 256, re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$"))
    text(snapshot["origin"]["source_lineage_digest"], 64, SHA)
    if snapshot["origin"]["brief_digest"] != digest(snapshot["brief"]):
        raise ValueError("native_brief_digest_mismatch")
    workflow = snapshot["workflow"]
    fields(workflow, {"stage", "creative_mode", "pack_kind", "experiment_decision_owner", "allowed_native_action"},
           {"variants_per_ec", "account_id", "test_id", "strategy_cluster_id", "format_id"})
    for native_key in ("account_id", "test_id", "strategy_cluster_id", "format_id"):
        if native_key in workflow:
            text(workflow[native_key], 96, ID)
    if workflow["stage"] not in {"account_qualification", "stage_a", "stage_b", "stage_c1", "stage_c2", "usr_repair", "pvr_repair", "production", "untethered_approved"}:
        raise ValueError("unsupported_native_workflow_stage")
    if workflow["creative_mode"] not in {"direct_copy", "reference_led", "remix", "original_creative", "matched_retest"}:
        raise ValueError("unsupported_creative_mode")
    if workflow["stage"] in {"account_qualification", "stage_a"} and workflow["creative_mode"] != "direct_copy":
        raise ValueError("qualification_and_initial_a_require_direct_copy")
    if workflow["stage"] in {"account_qualification", "stage_a"} and not all(workflow.get(key) for key in ("account_id", "test_id")):
        raise ValueError("qualification_and_stage_a_require_native_account_and_test")
    if workflow["experiment_decision_owner"] != "human" or workflow["allowed_native_action"] != "generate_approved_assets":
        raise ValueError("test_choice_and_stage_decisions_require_owner")
    if workflow["pack_kind"] not in {"approved_assets", "full_qualification", "declared_stage_a_3x3"}:
        raise ValueError("unsupported_native_pack_kind")
    fields(snapshot["gates"], {"ec_digest", "episode_digest", "route_digest", "assets_digest", "ofm_digest", "qa_profile_digest"})
    for value in snapshot["gates"].values():
        text(value, 64, SHA)
    jobs = snapshot["jobs"]
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 128:
        raise ValueError("native_job_count_limit")
    seen, fingerprints, frame_groups, master_groups, rv_owners = {}, set(), {}, {}, {}
    for job in jobs:
        fields(job, {"key", "ec_id", "stage", "route", "provider", "pool", "model", "candidate",
                     "prompt", "negative_prompt", "settings", "inputs", "dependencies", "max_cost", "unit",
                     "required_qa_locks"}, {"only_if_failed", "reel_variant_ids"})
        for key in ("key", "ec_id", "pool"):
            text(job[key], 96, ID)
        if job["key"] in seen:
            raise ValueError("duplicate_job_key")
        if job["stage"] not in STAGES or job["route"] not in ROUTES:
            raise ValueError("unsupported_native_stage_or_route")
        config = pool_config.get(job["pool"], {})
        if config.get("provider") != job["provider"] or config.get("unit") != job["unit"]:
            raise ValueError("provider_pool_not_bound")
        provider_routes = {"wavespeed": {"image_composite", "image_storyboard", "body_correction", "carousel_slide"},
                           "kie": {"image_composite", "image_storyboard", "body_correction", "carousel_slide", "wan_one_take", "wan_storyboard", "seedance_storyboard", "seedance_first_frame"},
                           "kling": {"kling_motion_control"}, "aio": {"scail_motion"}}
        if job["route"] not in provider_routes[job["provider"]]:
            raise ValueError("provider_route_mismatch")
        text(job["model"], 160)
        if not re.fullmatch(r"[A-Za-z0-9_.:/-]+", job["model"]):
            raise ValueError("invalid_model_identifier")
        integer(job["candidate"], 1, 4)
        integer(job["max_cost"], 1, 10**12)
        # Empty prompts are valid for native no-prompt Motion Control only.
        if job["prompt"] != "" or job["route"] != "kling_motion_control":
            text(job["prompt"], 32000)
        if not isinstance(job["negative_prompt"], str) or len(job["negative_prompt"]) > 8000:
            raise ValueError("invalid_negative_prompt")
        settings = job["settings"]
        if not isinstance(settings, dict) or set(settings) - SETTINGS:
            raise ValueError("unsupported_setting")
        if any(type(value) not in (str, int, bool) for value in settings.values()):
            raise ValueError("invalid_setting_value")
        if len(canonical(settings)) > 3000:
            raise ValueError("settings_size_limit")
        if settings.get("output_count", 1) != 1:
            raise ValueError("one_output_per_costed_job_required")
        if not isinstance(job["dependencies"], list) or len(job["dependencies"]) > 16:
            raise ValueError("dependency_limit")
        if len(set(job["dependencies"])) != len(job["dependencies"]) or any(x not in seen for x in job["dependencies"]):
            raise ValueError("dependencies_must_be_prior_jobs")
        # Carousel compiler emits slide_1 first; each later slide must depend
        # on that native anchor's hash-bound acceptance. Other styles need a
        # new native policy/export version, never a silent parallel bypass.
        if job["stage"] == "carousel_slide":
            if ":slide:" not in job["ec_id"]:
                raise ValueError("carousel_slide_identity_required")
            base, ordinal = job["ec_id"].rsplit(":slide:", 1)
            if not ordinal.isdigit() or int(ordinal) < 1:
                raise ValueError("carousel_slide_identity_required")
            if int(ordinal) > 1:
                anchors = [x["key"] for x in jobs[:len(seen)] if x["ec_id"] == base + ":slide:1"]
                if not set(anchors) & set(job["dependencies"]):
                    raise ValueError("carousel_anchor_acceptance_required")
        inputs = job["inputs"]
        if not isinstance(inputs, list) or len(inputs) > 16:
            raise ValueError("input_count_limit")
        for row in inputs:
            if isinstance(row, dict) and "from_job" in row:
                fields(row, {"role", "from_job"})
                if row["from_job"] not in job["dependencies"]:
                    raise ValueError("input_must_depend_on_qa_pass")
            else:
                fields(row, {"role", "asset_id", "sha256"})
                text(row["sha256"], 64, SHA)
                if row["asset_id"] != "asset_" + row["sha256"]:
                    raise ValueError("asset_identifier_mismatch")
            text(row["role"], 96, ID)
        locks = job["required_qa_locks"]
        if not isinstance(locks, list) or not 1 <= len(locks) <= 32 or len(set(locks)) != len(locks):
            raise ValueError("required_qa_locks_missing")
        for lock in locks:
            text(lock, 96, ID)
        condition = job.get("only_if_failed", [])
        if not isinstance(condition, list) or any(x not in seen for x in condition):
            raise ValueError("invalid_conditional_attempt")
        if job["stage"] in {"first_frame", "storyboard", "carousel_slide"}:
            group = (job["ec_id"], job["stage"])
            frame_groups.setdefault(group, []).append(job)
            if job["candidate"] == 4:
                initial = [x["key"] for x in frame_groups[group] if x["candidate"] < 4]
                if len(initial) != 3 or set(condition) != set(initial):
                    raise ValueError("fourth_requires_three_declared_failures")
            elif condition:
                raise ValueError("unexpected_conditional_attempt")
        elif condition:
            raise ValueError("unexpected_conditional_attempt")
        if job["stage"] == "video_master":
            if job["ec_id"] in master_groups:
                raise ValueError("one_provider_master_per_ec")
            master_groups[job["ec_id"]] = job["key"]
            if job["candidate"] != 1:
                raise ValueError("video_retry_requires_new_exact_plan")
            if workflow["pack_kind"] == "declared_stage_a_3x3" and "reel_variant_ids" not in job:
                raise ValueError("stage_a_three_offline_variants_required")
        if "reel_variant_ids" in job:
            variants = job["reel_variant_ids"]
            if not isinstance(variants, list) or len(variants) > 6 or len(set(variants)) != len(variants):
                raise ValueError("invalid_reel_variant_ids")
            for variant in variants:
                text(variant, 96, ID)
                if variant in rv_owners and rv_owners[variant] != job["ec_id"]:
                    raise ValueError("reel_variant_ids_must_be_unique_across_ecs")
                rv_owners[variant] = job["ec_id"]
            if workflow["pack_kind"] == "declared_stage_a_3x3" and job["stage"] == "video_master" and len(variants) != 3:
                raise ValueError("stage_a_three_offline_variants_required")
        if job["route"] == "seedance_first_frame":
            _seedance_frame(job)
        material = {k: job[k] for k in ("ec_id", "stage", "route", "provider", "model", "candidate",
                                        "prompt", "negative_prompt", "settings", "inputs")}
        # A dependent request binds the parent's full contract, not a mutable name.
        material["parent_fingerprints"] = [seen[x] for x in job["dependencies"]]
        fingerprint = digest(material)
        if fingerprint in fingerprints:
            raise ValueError("duplicate_native_request")
        fingerprints.add(fingerprint)
        seen[job["key"]] = fingerprint
    # Three initial image candidates are the current operator policy. A native
    # export for previously approved legacy singles needs a separately versioned
    # adapter/policy; silently treating one candidate as the new policy is unsafe.
    for group in frame_groups.values():
        if sorted(x["candidate"] for x in group if x["candidate"] < 4) != [1, 2, 3]:
            raise ValueError("current_image_policy_requires_triplet")
    ec_count = len({x["ec_id"] for x in jobs})
    if workflow["pack_kind"] == "full_qualification" and (workflow["stage"] != "account_qualification" or ec_count != 9):
        raise ValueError("full_qualification_requires_nine_distinct_ecs")
    if workflow["pack_kind"] == "declared_stage_a_3x3" and (workflow["stage"] != "stage_a" or ec_count != 3 or workflow.get("variants_per_ec") != 3):
        raise ValueError("stage_a_matrix_requires_explicit_three_ec_three_offline_variants")
    if "variants_per_ec" in workflow and workflow["pack_kind"] != "declared_stage_a_3x3":
        raise ValueError("variant_matrix_not_declared")
    if workflow["pack_kind"] in {"full_qualification", "declared_stage_a_3x3"} and set(master_groups) != {x["ec_id"] for x in jobs}:
        raise ValueError("full_pack_requires_one_master_per_declared_ec")
    return seen


def _seedance_frame(job):
    if (job["provider"], job["model"], job["stage"]) != ("kie", "bytedance/seedance-2", "video_master"):
        raise ValueError("native_seedance_frame_route_changed")
    required = {"duration_seconds", "resolution", "aspect_ratio", "audio_mode", "output_count", "reference_video_charge_approved"}
    settings = job["settings"]
    if set(settings) != required or type(settings["duration_seconds"]) is not int or not 4 <= settings["duration_seconds"] <= 15:
        raise ValueError("native_seedance_frame_settings_changed")
    if (settings["resolution"], settings["aspect_ratio"], settings["audio_mode"], settings["output_count"], settings["reference_video_charge_approved"]) not in {
        ("720p", "9:16", "generate", 1, False), ("720p", "9:16", "no_generation_audio", 1, False)
    } or type(settings["reference_video_charge_approved"]) is not bool or type(settings["output_count"]) is not int:
        raise ValueError("native_seedance_frame_settings_changed")
    if len(job["inputs"]) != 1 or job["inputs"][0]["role"] != "first_frame":
        raise ValueError("one_explicit_seedance_first_frame_required")
    if set(job["inputs"][0]) != {"role", "asset_id", "sha256"} or job["dependencies"]:
        raise ValueError("owned_literal_seedance_first_frame_required")
    if job["negative_prompt"] or job["candidate"] != 1:
        raise ValueError("one_exact_seedance_frame_master_required")


def validate_snapshot(snapshot, pool_config):
    if not isinstance(snapshot, dict):
        raise ValueError("invalid_native_export_fields")
    if snapshot.get("schema") == SCHEMA:
        return _validate_v3(snapshot, pool_config)
    from production_workflow_gateway_candidate.validation import validate_snapshot as prior_validator
    return prior_validator(snapshot, pool_config)
