"""Owned native plan bridge with an explicit Reel export v3 validator."""
from generation_candidate.batch_mcp.validation import digest
from production_reel_workflow_candidate.contracts import require
from production_reel_workflow_candidate.native_bridge import OwnedVideoPlanBridge, VerifiedVideoPlan
from .validation import SCHEMA, validate_snapshot


class OwnedVideoPlanBridgeV3(OwnedVideoPlanBridge):
    def snapshot(self, p, native_plan_id):
        self._owner(p)
        record = self.owned.read_owned(p, native_plan_id)
        require(isinstance(record, dict) and record.get("schema") == "native-owned-production-plan.v1" and
                record.get("owner") == {"tenant": p.tenant, "subject": p.subject, "native_owner_id": "ceo"},
                "current_owned_native_plan_required")
        native = record["native_plan"]
        require(native["id"] == native_plan_id and record["native_plan_digest"] == digest(native),
                "owned_native_plan_changed")
        require(native["digest"] == digest(native["jobs"]), "native_jobs_digest_changed")
        require(self.evidence is not None, "accepted_native_video_evidence_factory_missing")
        proof = self.evidence.read(p, record)
        require(isinstance(proof, VerifiedVideoPlan) and (proof.tenant, proof.subject) == (p.tenant, p.subject) and
                proof.native_plan_snapshot_digest == record["native_plan_digest"] and proof.evidence_reference,
                "accepted_native_video_evidence_required")
        task = record["task"]
        brief = task["brief"]
        require(brief["digest"] == digest(brief["text"]), "native_task_brief_changed")
        snapshot = {"schema": SCHEMA, "native_plan_id": native_plan_id,
                    "native_digest": native["digest"], "brief": brief["text"],
                    "origin": {"system": "marketing", "task_id": task["task_id"],
                               "task_revision": task["task_revision"], "brief_digest": brief["digest"],
                               "canonical_task_key": task["canonical_task_key"],
                               "source_lineage_digest": task["source_lineage_digest"]},
                    "workflow": proof.workflow, "gates": proof.gates, "jobs": list(proof.jobs)}
        validate_snapshot(snapshot, self.pools)
        return snapshot
