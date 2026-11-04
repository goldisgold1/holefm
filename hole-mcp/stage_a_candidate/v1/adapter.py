"""Inactive fixed MCP adapter for native saved-evidence Stage A preparation."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
from pathlib import Path

from hole_mcp.security import Fault
from marketing_expansion.catalog import Definition, EDIT, ID, REV, DATE, REQUIRED, obj

SCOPE = "marketing.tests.stage_a_drafts.write"
SELECTION = {k: ID for k in ("account_id", "qualification_test_id", "strategy_cluster_id", "format_id")}
PROOF = {k: REV for k in ("account_revision", "qualification_test_revision", "business_revision", "selection_digest", "evidence_digest")}
TOOLS = (
    Definition("marketing_stage_a_creation_context", SCOPE, obj(SELECTION, list(SELECTION)),
        "Read eligibility and immutable saved baseline proof for the owner's exact account/qualification Test/saved Cluster/control Format selection. No source selection, provider top-up, sync, record creation, qualification decision, readiness or stage change.", True),
    Definition("marketing_stage_a_create_draft", SCOPE,
        obj({**SELECTION, **PROOF, **EDIT, "baseline_id": {"type": "string", "pattern": r"^baseline_[a-f0-9]{64}$"},
            "name": {"type": "string", "minLength": 1, "maxLength": 240},
            "owner_instruction": {"type": "string", "minLength": 1, "maxLength": 2000},
            "planned_start": {"anyOf": [DATE, {"type": "null"}]}},
            [*SELECTION, *PROOF, *REQUIRED, "baseline_id", "name", "owner_instruction"]),
        "Only on the owner's exact agreed instruction, create a LOCAL Preparing Stage A draft from its pinned native context and the qualification Test's own already-saved EC/post observations (its declared Reels: 6 = 3 ECs x 2 RVs for tests with a Test design, 9 for older tests). Atomically save baseline proof/Test/planning ID/audit/retry receipt. No autonomous experiment choice, provider refresh/top-up, generation, qualification/failure call, account promotion, readiness flags, launch or stage advancement."),
)
BY_NAME = {t.name: t for t in TOOLS}


class ReviewedSources:
    def __init__(self, root, pins):
        self.root = Path(root).resolve()
        self.pins = dict(pins)
        expected = {"core/" + name for name in ("mcp_stage_a.py", "test_reels.py", "mcp_admin_data.py", "funnels.py",
            "state.py", "fresh_accounts.py", "work_planning.py", "owner_workflow.py", "iterative_ofm.py", "usr_workflow.py",
            "carousel_ofm.py", "formal_repair.py", "config_loader.py", "reel_schedule.py", "cluster_intelligence.py")}
        if set(self.pins) != expected or any(not isinstance(v, str) or len(v) != 64 for v in self.pins.values()):
            raise ValueError("The complete reviewed Stage A/native dependency pins are required")

    def __call__(self):
        for relative, expected in self.pins.items():
            path = (self.root / relative).resolve()
            try:
                good = path.is_relative_to(self.root) and hashlib.sha256(path.read_bytes()).hexdigest() == expected
            except OSError:
                good = False
            if not good:
                raise Fault("source_version_changed", "A reviewed native source changed; no Stage A draft was attempted", 503)


class Adapter:
    def __init__(self, backend, source_check=None):
        self.backend, self.source_check = backend, source_check

    @property
    def enabled(self):
        return self.backend.config.get("enable_marketing_stage_a_candidate") is True

    def call(self, name, p, args):
        if name not in BY_NAME:
            raise Fault("unknown_tool", "This operation is outside the fixed Stage A candidate", 404)
        p.require(SCOPE)
        if not self.enabled:
            raise Fault("activation_required", "The separate Stage A draft candidate is inactive", 403)
        if name not in self.backend.config.get("approved_stage_a_tools", []) or p.allowed_tools is None or name not in p.allowed_tools:
            raise Fault("tool_not_granted", "This exact new Stage A tool requires separate consent", 403)
        if not p.marketing or (p.tenant, p.owner, p.role, p.task_owner_id) != ("main", "Vincent", "owner", "ceo"):
            raise Fault("forbidden", "Only the authenticated main-agency owner may direct this local draft", 403)
        self.backend._market(p)
        if self.backend.write_client:
            return self.backend.write_client.call(name, args)
        if (not self.backend.config.get("native_write_worker") or not self.backend.config.get("attested_write_worker") or
                self.source_check is None):
            raise Fault("activation_required", "The reviewed private worker and exact native source pins are required", 403)
        self.source_check()
        native, common = self.backend._m("mcp_stage_a"), self.backend._m("mcp_admin_data")
        if native.CONTRACT_VERSION != "stage-a-local-preparing.v1":
            raise Fault("native_contract_required", "The reviewed native Stage A contract is unavailable", 503)
        actor = common.Actor(p.tenant, p.subject, p.owner, p.role, p.task_owner_id)
        try:
            with self.backend._read_context() if BY_NAME[name].read_only else nullcontext():
                result = native.creation_context(args, actor=actor) if BY_NAME[name].read_only else native.create(args, actor=actor)
            if not BY_NAME[name].read_only:
                with self.backend.cache_lock:
                    self.backend.cache.clear()
            return result
        except Fault:
            raise
        except ValueError as exc:
            raise Fault(getattr(exc, "code", "native_stage_a_rejected"),
                "The native Stage A preparation contract rejected this request (" + " ".join(str(exc).split())[:600] + "); no provider refresh or launch occurred",
                getattr(exc, "status", 400)) from None


def install(catalog, adapter):
    if not adapter.enabled:
        return 0
    for t in TOOLS:
        catalog.add(t.name, t.description, t.schema, t.scope, lambda p, a, name=t.name: adapter.call(name, p, a),
            read_only=t.read_only, destructive=False, open_world=False)
    return len(TOOLS)
