"""Native video scorer behind an authenticated, hash-bound review factory.

This creates no human proof. Until a real video browser-review factory is
installed, calls reject. Agent dictionaries/ASR drafts cannot supply that proof.
"""
from dataclasses import dataclass
import types

from .contracts import require, sha


@dataclass(frozen=True)
class CurrentVideoReview:
    reference: str
    tenant: str
    subject: str
    job_id: str
    resolved_fingerprint: str
    asset_sha256: str
    inspection: dict
    probe: dict
    human_receipt_reference: str


class VideoQABridge:
    def __init__(self, engine, sources, reviews=None, *, enabled=False):
        self.engine, self.sources, self.reviews, self.enabled = engine, sources, reviews, enabled

    def qa_report(self, p, reference):
        require(self.enabled is True, "video_qa_bridge_disabled")
        self.engine.require(p, "generation.qa")
        require(self.reviews is not None, "authenticated_video_review_factory_missing")
        review = self.reviews.current(p, reference)
        require(isinstance(review, CurrentVideoReview) and review.reference == reference and review.human_receipt_reference and
                (review.tenant, review.subject) == (p.tenant, p.subject), "current_owner_video_review_required")
        sha(review.asset_sha256); sha(review.resolved_fingerprint)
        with self.engine._read() as db:
            row = self.engine._job(db, p, review.job_id)
            import json
            request = json.loads(row["request"])
            asset = db.execute("SELECT sha256 FROM job_assets WHERE job_id=? AND ordinal=0", (review.job_id,)).fetchone()
            require(row["state"] in {"qa_pending", "qa_pass", "qa_fail"} and request["stage"] == "video_master" and
                    asset and asset[0] == review.asset_sha256 and row["resolved_fingerprint"] == review.resolved_fingerprint,
                    "exact_collected_video_review_required")
        self.engine.assets.verify(p.tenant, p.subject, review.asset_sha256)
        probe = review.probe
        require(set(probe) == {"asset_sha256", "width", "height", "duration_ms", "probe_reference"} and
                probe["asset_sha256"] == review.asset_sha256 and probe["probe_reference"] and
                all(type(probe[k]) is int and probe[k] > 0 for k in ("width", "height", "duration_ms")), "hash_bound_native_video_probe_required")
        native = self.sources.get("core/finish.py", "validate_seedance_output")
        namespace = dict(native.__globals__, video_dimensions=lambda _path: (probe["width"], probe["height"]),
                         video_duration=lambda _path: probe["duration_ms"]/1000)
        # Call the exact native contract checker, supplying only trusted probe
        # observations. No ffprobe/network or fallback duration occurs here.
        types.FunctionType(native.__code__, namespace, argdefs=native.__defaults__)("internal-owned-output", request["settings"]["duration_seconds"])
        inspection = dict(review.inspection)
        require(inspection.get("output_id") == review.job_id and inspection.get("execution_concept_id") == request["ec_id"],
                "video_inspection_identity_changed")
        prepared = json.loads(row["prepared"])
        native_method = prepared["compiled"]["native_method"]
        require(inspection.get("production_route") == {"method": native_method}, "video_inspection_route_changed")
        # Native route and creative mode are frozen in the saved batch. A report
        # cannot omit direct-copy audio/motion/storyboard checks by changing them.
        with self.engine._read() as db:
            batch = self.engine._batch(db, p, row["batch_id"])
        workflow = json.loads(batch["snapshot"])["workflow"]
        require(inspection.get("intent") == workflow["creative_mode"], "video_inspection_intent_changed")
        expected = self.sources.get("core/production_qa.py", "required_checks")(inspection)
        require(set(expected) <= set(request["required_qa_locks"]), "native_video_required_qa_contract_changed")
        evaluated = self.sources.get("core/production_qa.py", "evaluate")(inspection)
        checks = {r["id"]: {"passed": r["id"] in evaluated["passed_checks"], "evidence": "; ".join(r["evidence_refs"])} for r in evaluated["checks"]}
        return {"report_id": reference, "request_fingerprint": review.resolved_fingerprint, "asset_sha256": review.asset_sha256,
                "verdict": evaluated["gate_status"], "decision": "ACCEPT_OUTPUT" if evaluated["gate_status"] == "PASS" else "REGENERATE_SCOPED",
                "checks": checks}

    def release_report(self, p, reference):
        require(False, "video_and_rv_pack_release_browser_factory_missing")
