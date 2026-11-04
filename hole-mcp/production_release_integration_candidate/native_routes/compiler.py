"""One additive native route; never re-label or mutate a frozen request.

The actual pinned Kie payload builder and validator compile the same model,
literal accepted first-frame bytes, prompt, resolution, duration and audio rule.
No provider client, upload or paid call exists in this module.
"""
from dataclasses import asdict
import math
from pathlib import Path

from generation_candidate.batch_mcp.validation import canonical, digest
from production_reel_workflow_candidate.compiler import NativeVideoCompiler
from production_reel_workflow_candidate.contracts import (
    CompiledVideo, VideoFacts, VideoInput, bytes_hash, identifier, require, sha,
)
from .validation import _seedance_frame


class NativeVideoCompilerV3(NativeVideoCompiler):
    def __call__(self, request, facts, assets):
        if request.get("route") != "seedance_first_frame":
            return super().__call__(request, facts, assets)
        self.sources.check()
        _seedance_frame(request)
        require(isinstance(facts, VideoFacts), "trusted_video_facts_required")
        require((facts.engine, facts.method, facts.production_method) ==
                ("seedance2", "first_frame", "seedance_first_frame"), "native_seedance_frame_facts_changed")
        identifier(facts.native_plan_id); identifier(facts.job_key); identifier(facts.ec_id)
        sha(facts.native_plan_digest); sha(facts.request_digest); sha(facts.source_gates_digest)
        require(digest(request) == facts.request_digest and request.get("key") == facts.job_key and
                request.get("ec_id") == facts.ec_id, "exact_native_request_required")
        require(request["prompt"] and request["prompt"] == request["prompt"].strip() and
                isinstance(facts.evidence_reference, str) and facts.evidence_reference,
                "native_video_evidence_and_prompt_required")
        require(len(facts.inputs) == 1 and isinstance(facts.inputs[0], VideoInput),
                "one_explicit_seedance_first_frame_required")
        frame = facts.inputs[0]
        ref = request["inputs"][0]
        require((frame.tenant, frame.subject) == (facts.tenant, facts.subject) and
                ref == {"role": frame.role, "asset_id": frame.asset_id, "sha256": frame.sha256} and
                frame.role == "first_frame", "video_input_owner_or_role_changed")
        sha(frame.sha256); identifier(frame.receipt_id)
        require(frame.asset_id == "asset_" + frame.sha256 and frame.qa_reference and
                frame.mime.startswith("image/") and type(frame.size) is int and
                0 < frame.size <= 100*1024*1024, "original_hash_qa_receipt_required")
        # Resolve only the app-owned verified catalog path; never a caller path.
        path = Path(assets.verified_path(frame.sha256))
        require(path.is_file() and not path.is_symlink() and
                path.stat().st_size == frame.size and bytes_hash(path.read_bytes()) == frame.sha256,
                "video_input_bytes_changed")
        now = self.clock()
        require(type(now) in (int, float) and math.isfinite(now), "trusted_clock_required")
        require(frame.upload_reference and frame.upload_sha256 == frame.sha256 and
                type(frame.upload_expires_at) in (int, float) and math.isfinite(frame.upload_expires_at) and
                frame.upload_expires_at > now, "current_original_upload_receipt_required")
        self.hosts.destination(frame.upload_url)
        settings = request["settings"]
        row = {"normalized_engine": "seedance2", "method": "first_frame", "ec_id": facts.ec_id,
               "request_fingerprint": digest(request), "prompt": {"text": request["prompt"]},
               "settings": {"duration_seconds": settings["duration_seconds"], "resolution": "720p",
                            "aspect_ratio": "9:16", "nsfw_checker": False,
                            "generate_audio": settings["audio_mode"] == "generate"},
               "accepted_first_frame": {"path": frame.asset_id}}
        payload = self.sources.get("scripts/c5_video_master_dispatcher.py", "_kie_payload")(
            row, lambda asset_id: frame.upload_url if asset_id == frame.asset_id else _deny_asset())
        payload = self.sources.get("clients/kie_client.py", "KieClient").validate_input(
            payload, model="bytedance/seedance-2")
        raw = canonical(payload)
        roles = [{"role": frame.role, "asset_id": frame.asset_id, "sha256": frame.sha256,
                  "receipt": frame.receipt_id, "qa_reference": frame.qa_reference}]
        return CompiledVideo("kie", "bytedance/seedance-2", raw, bytes_hash(raw.encode()), digest(request),
                             digest(asdict(facts)), digest(roles), facts.evidence_reference,
                             "seedance_first_frame")


def _deny_asset():
    require(False, "unbound_native_video_asset")
