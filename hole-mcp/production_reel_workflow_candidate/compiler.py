"""Fixed native WAN/Seedance/Kling payloads; no upload or paid invocation."""
from __future__ import annotations

from dataclasses import asdict
import math
from pathlib import Path

from generation_candidate.batch_mcp.validation import canonical, digest
from production_media_candidate.media_pipeline.policy import ExactHosts
from .contracts import VideoFacts, VideoInput, CompiledVideo, require, sha, identifier, bytes_hash

MODELS = {"wan3": "wan/3-0-video", "seedance2": "bytedance/seedance-2", "kling3_mc": "kling-video-v3_0"}
CORE_ROUTES = {
    ("wan3", "wan_first_frame"): "wan_one_take",
    ("wan3", "wan_storyboard"): "wan_storyboard",
    ("seedance2", "seedance_storyboard"): "seedance_storyboard",
    ("kling3_mc", "kling_motion_control"): "kling_motion_control",
}


class NativeVideoCompiler:
    def __init__(self, sources, *, upload_hosts=(), clock):
        self.sources, self.hosts, self.clock = sources, ExactHosts(upload_hosts), clock

    def __call__(self, request, facts, assets):
        self.sources.check()
        require(isinstance(facts, VideoFacts), "trusted_video_facts_required")
        require(facts.engine in MODELS, "native_video_lane_not_implemented")
        identifier(facts.native_plan_id); identifier(facts.job_key); identifier(facts.ec_id)
        sha(facts.native_plan_digest); sha(facts.request_digest); sha(facts.source_gates_digest)
        require(digest(request) == facts.request_digest and request.get("key") == facts.job_key and
                request.get("ec_id") == facts.ec_id, "exact_native_request_required")
        require(request.get("stage") == "video_master" and type(request.get("candidate")) is int and request.get("candidate") == 1 and
                request.get("negative_prompt") == "", "one_exact_video_master_required")
        expected_route = CORE_ROUTES.get((facts.engine, facts.production_method))
        require(expected_route is not None, "native_route_needs_versioned_core_export")
        require(request.get("route") == expected_route and request.get("model") == MODELS[facts.engine], "native_route_changed")
        provider = "kling" if facts.engine == "kling3_mc" else "kie"
        require(request.get("provider") == provider, "native_provider_changed")
        require(isinstance(facts.evidence_reference, str) and facts.evidence_reference, "native_video_evidence_required")
        settings = request.get("settings")
        require(isinstance(settings, dict), "exact_video_settings_required")
        duration = settings.get("duration_seconds")
        require(type(duration) is int and 2 <= duration <= 30 and type(settings.get("output_count")) is int and settings["output_count"] == 1,
                "exact_positive_video_duration_required")
        inputs = request.get("inputs")
        require(isinstance(inputs, list) and len(inputs) == len(facts.inputs) and 1 <= len(inputs) <= 16,
                "ordered_video_inputs_required")
        rows, paths, urls = [], {}, {}
        now = self.clock()
        require(type(now) in (int, float) and math.isfinite(now), "trusted_clock_required")
        for ref, fact in zip(inputs, facts.inputs):
            require(isinstance(fact, VideoInput), "trusted_original_video_input_required")
            require(set(ref) == {"role", "asset_id", "sha256"}, "resolved_hash_bound_input_required")
            require((fact.tenant, fact.subject) == (facts.tenant, facts.subject) and
                    ref == {"role": fact.role, "asset_id": fact.asset_id, "sha256": fact.sha256}, "video_input_owner_or_role_changed")
            sha(fact.sha256); identifier(fact.receipt_id)
            require(fact.asset_id == "asset_" + fact.sha256 and fact.qa_reference and type(fact.size) is int and
                    0 < fact.size <= 100*1024*1024, "original_hash_qa_receipt_required")
            path = Path(assets.verified_path(fact.sha256)).resolve()
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == fact.size and
                    bytes_hash(path.read_bytes()) == fact.sha256, "video_input_bytes_changed")
            paths[fact.asset_id] = str(path)
            if provider == "kie":
                require(fact.upload_reference and fact.upload_sha256 == fact.sha256 and
                        type(fact.upload_expires_at) in (int, float) and math.isfinite(fact.upload_expires_at) and
                        fact.upload_expires_at > now, "current_original_upload_receipt_required")
                self.hosts.destination(fact.upload_url)
                urls[fact.asset_id] = fact.upload_url
            rows.append({"role": fact.role, "asset_id": fact.asset_id, "sha256": fact.sha256,
                         "receipt": fact.receipt_id, "qa_reference": fact.qa_reference})
        require(len({x.receipt_id for x in facts.inputs}) == len(facts.inputs), "distinct_input_receipts_required")
        row = {"normalized_engine": facts.engine, "method": facts.method, "ec_id": facts.ec_id,
               "request_fingerprint": digest(request), "prompt": {"text": request["prompt"]}, "settings": {}}
        if provider == "kie":
            require(set(settings) == {"duration_seconds", "resolution", "aspect_ratio", "audio_mode", "output_count", "reference_video_charge_approved"},
                    "unsupported_native_kie_setting")
            require(settings["resolution"].lower() == "720p" and settings["aspect_ratio"] == "9:16" and
                    settings["audio_mode"] in {"generate", "no_generation_audio"} and
                    type(settings["reference_video_charge_approved"]) is bool, "native_kie_policy_changed")
            require(isinstance(request["prompt"], str) and request["prompt"] and request["prompt"] == request["prompt"].strip(),
                    "exact_video_prompt_required")
            row["settings"] = {"duration_seconds": duration, "resolution": "720p", "aspect_ratio": "9:16",
                               "nsfw_checker": False, "audio": settings["audio_mode"] == "generate",
                               "generate_audio": settings["audio_mode"] == "generate"}
            if facts.method == "first_frame":
                require(len(facts.inputs) == 1 and facts.inputs[0].role == "first_frame" and
                        facts.inputs[0].mime.startswith("image/"), "accepted_first_frame_required")
                row["accepted_first_frame"] = {"path": facts.inputs[0].asset_id}
            else:
                require(facts.method == "multimodal_reference" and facts.inputs[0].role == "storyboard" and
                        facts.inputs[0].mime.startswith("image/"), "accepted_storyboard_first_required")
                groups = {"images": [], "videos": [], "audios": []}
                rank, prior = {"images": 0, "videos": 1, "audios": 2}, 0
                for fact in facts.inputs:
                    group = "images" if fact.mime.startswith("image/") else "videos" if fact.mime.startswith("video/") else "audios" if fact.mime.startswith("audio/") else None
                    require(group is not None and rank[group] >= prior, "native_reference_media_order_changed")
                    prior = rank[group]
                    groups[group].append({"path": fact.asset_id})
                if groups["videos"]:
                    require(settings["reference_video_charge_approved"], "input_plus_output_cost_approval_required")
                    durations = []
                    for fact in facts.inputs:
                        if fact.mime.startswith("video/"):
                            require(type(fact.duration_ms) is int and fact.duration_ms > 0, "hash_bound_video_probe_required")
                            durations.append(str(fact.duration_ms/1000))
                    if facts.engine == "wan3":
                        errors = self.sources.get("scripts/c5_wan_segment_plan.py", "validate_reference_request")(
                            video_durations=durations, output_seconds=duration, image_count=len(groups["images"]))
                        require(not errors, "native_wan_reference_caps_failed")
                    else:
                        # Native static Seedance validator has no duration/billing
                        # reference cap evidence. Do not guess current paid limits.
                        require(False, "seedance_reference_video_caps_factory_missing")
                row["reference_assets"] = groups
            payload = self.sources.get("scripts/c5_video_master_dispatcher.py", "_kie_payload")(row, lambda asset_id: urls[asset_id])
            cls = self.sources.get("clients/kie_client.py", "KieClient")
            payload = cls.validate_input(payload, model=MODELS[facts.engine])
        else:
            require(facts.method == "driving_video" and tuple(x.role for x in facts.inputs) == ("first_frame", "driving_video"),
                    "kling_frame_then_driving_video_required")
            require(facts.inputs[0].mime.startswith("image/") and facts.inputs[1].mime.startswith("video/") and
                    3000 <= facts.inputs[1].duration_ms <= 30000 and abs(duration*1000-facts.inputs[1].duration_ms)<=1250 and
                    facts.inputs[1].width>0 and facts.inputs[1].height>0 and abs(facts.inputs[1].width/facts.inputs[1].height-9/16)<=0.03,
                    "kling_original_media_probe_required")
            require(set(settings) == {"duration_seconds", "resolution", "keep_original_sound", "motion_direction", "element_id", "bind_name", "output_count"},
                    "unsupported_native_kling_setting")
            require(settings["resolution"] == "1080p" and settings["keep_original_sound"] is True and
                    settings["motion_direction"] == "motion_direction" and
                    settings["element_id"] == facts.element_id and settings["bind_name"] == facts.element_name and
                    facts.element_id.isdigit() and facts.element_name == "scarlett_1" and facts.element_reference,
                    "verified_native_kling_element_required")
            require(request["prompt"] == "<<<" + facts.element_id + ">>>", "kling_exact_element_marker_required")
            row["reuse_element"] = facts.element_name
            row["accepted_first_frame"] = {"path": paths[facts.inputs[0].asset_id], "sha256": facts.inputs[0].sha256}
            row["source_video"] = {"local_path": paths[facts.inputs[1].asset_id], "sha256": facts.inputs[1].sha256}
            row["settings"] = {"resolution": "1080p", "motionDirection": "motion_direction", "keepOriginalSound": True}
            payload = self.sources.get("scripts/c5_kling_cli_adapter.py", "build_request")(
                row, element_id=facts.element_id, element_name=facts.element_name)
        raw = canonical(payload)
        return CompiledVideo(provider, MODELS[facts.engine], raw, bytes_hash(raw.encode()), digest(request),
                             digest(asdict(facts)), digest(rows), facts.evidence_reference, facts.production_method)
