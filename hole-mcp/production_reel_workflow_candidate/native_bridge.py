"""Current owned-plan bridge. Legacy/native metadata never creates acceptance.

Consumes production_plan_authoring_candidate's actual saved-only record. The
separate evidence factory is deliberately mandatory: current native plan rows
do not contain authenticated video prompt/media/QA or exact paid approval.
"""
from contextlib import contextmanager
from dataclasses import dataclass

from generation_candidate.batch_mcp.validation import digest, canonical, validate_snapshot
from .contracts import require


@dataclass(frozen=True)
class VerifiedVideoPlan:
    """Reviewed service factory result; never decoded from tool parameters."""
    tenant: str
    subject: str
    native_plan_snapshot_digest: str
    workflow: dict
    gates: dict
    jobs: tuple[dict, ...]
    evidence_reference: str


class OwnedVideoPlanBridge:
    def __init__(self, owned_plans, evidence, resolver, admission, paid, assets, qa, *, pools, enabled=False):
        self.owned, self.evidence, self.resolver, self.admission = owned_plans, evidence, resolver, admission
        self.paid, self.originals, self.qa, self.pools, self.enabled = paid, assets, qa, pools, enabled

    def _owner(self, p):
        require(self.enabled is True, "owned_video_bridge_disabled")
        require(callable(self.resolver), "current_generate_owner_resolver_required")
        native = self.resolver(p, frozenset({"production.read", "generation.read"}))
        require((native.tenant, native.subject) == (p.tenant, p.subject) and native.tenant == "main" and
                native.owner == "Vincent" and native.role == "owner", "owned_native_generate_required")
        return native

    def snapshot(self, p, native_plan_id):
        self._owner(p)
        record = self.owned.read_owned(p, native_plan_id)
        require(isinstance(record, dict) and record.get("schema") == "native-owned-production-plan.v1" and
                record.get("owner") == {"tenant": p.tenant, "subject": p.subject, "native_owner_id": "ceo"}, "current_owned_native_plan_required")
        native = record["native_plan"]
        require(native["id"] == native_plan_id and record["native_plan_digest"] == digest(native), "owned_native_plan_changed")
        # Actual genqueue native digest uses json.dumps sort_keys=True,
        # ensure_ascii=False,separators=(',',':'); same canonical jobs encoding.
        require(native["digest"] == digest(native["jobs"]), "native_jobs_digest_changed")
        require(self.evidence is not None, "accepted_native_video_evidence_factory_missing")
        proof = self.evidence.read(p, record)
        require(isinstance(proof, VerifiedVideoPlan) and (proof.tenant, proof.subject) == (p.tenant, p.subject) and
                proof.native_plan_snapshot_digest == record["native_plan_digest"] and proof.evidence_reference,
                "accepted_native_video_evidence_required")
        task = record["task"]
        brief = task["brief"]
        require(brief["digest"] == digest(brief["text"]), "native_task_brief_changed")
        snapshot = {"schema": "reels-native-batch-export.v1", "native_plan_id": native_plan_id,
                    "native_digest": native["digest"], "brief": brief["text"],
                    "origin": {"system": "marketing", "task_id": task["task_id"], "task_revision": task["task_revision"],
                               "brief_digest": brief["digest"], "canonical_task_key": task["canonical_task_key"],
                               "source_lineage_digest": task["source_lineage_digest"]},
                    "workflow": proof.workflow, "gates": proof.gates, "jobs": list(proof.jobs)}
        validate_snapshot(snapshot, self.pools)
        return snapshot

    @contextmanager
    def guard(self, p, snapshot):
        require(callable(self.admission), "shared_native_admission_required")
        with self.admission():
            self._owner(p)
            self.owned.current_owned(p, snapshot["native_plan_id"])
            require(canonical(self.snapshot(p, snapshot["native_plan_id"])) == canonical(snapshot), "owned_video_source_changed")
            yield
            self._owner(p)

    def approval(self, p, exact_digest, snapshot):
        require(self.paid is not None, "exact_browser_paid_bridge_missing")
        return self.paid.approval(p, exact_digest, snapshot)

    def still_authorized(self, p, approval):
        self._owner(p)
        return self.paid is not None and self.paid.still_authorized(p, approval) is True

    def asset(self, p, native_asset_id):
        self._owner(p)
        require(self.originals is not None, "native_original_reader_required")
        return self.originals.asset(p, native_asset_id)

    def qa_report(self, p, reference):
        self._owner(p)
        require(self.qa is not None, "native_video_qa_factory_missing")
        return self.qa.qa_report(p, reference)

    def release_report(self, p, reference):
        self._owner(p)
        require(self.qa is not None, "native_video_release_factory_missing")
        return self.qa.release_report(p, reference)

    def reconciliation_report(self, p, reference):
        self._owner(p)
        require(False, "verified_video_reconciliation_factory_missing")
