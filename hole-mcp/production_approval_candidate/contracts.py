from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Protocol

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
PURPOSES = frozenset({"bind_task_plan", "paid_batch"})
SCOPES = {
    "bind_task_plan": frozenset({"production.read", "production.bind", "generation.read", "generation.plan"}),
    "paid_batch": frozenset({"production.read", "generation.read", "generation.approve", "generation.run"}),
}
MAX_PACKAGE = 160000


class ApprovalError(Exception):
    def __init__(self, code, status=409):
        self.code, self.status = code, status
        super().__init__(code)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def token_hash(domain, value):
    return hashlib.sha256((domain + "\x00" + value).encode("utf-8")).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value): raise ApprovalError("invalid_identifier", 400)
    return value


def sha(value):
    if not isinstance(value, str) or not SHA.fullmatch(value): raise ApprovalError("invalid_digest", 400)
    return value


@dataclass(frozen=True)
class ClientGrant:
    """Existing signed-grant row projection supplied by trusted authentication.

    Not a tool input, new grant, boolean approval, or client selected owner.
    session_binding is the native session's existing SHA256, never its cookie.
    """
    tenant: str
    subject: str
    client_id: str
    session_binding: str = field(repr=False)
    expires_at: int
    scopes: frozenset[str]
    grant_reference: str  # opaque audit reference, no access/refresh token
    actor: str | None = None
    active: bool = True


@dataclass(frozen=True)
class Access:
    tenant: str
    subject: str
    owner: str
    client_id: str
    session_hash: str = field(repr=False)
    expires_at: int
    scopes: frozenset[str]
    actor: str | None = None


class ExistingClientAuthority(Protocol):
    def current(self, identity: dict, session_binding: str, client_id: str, purpose: str) -> ClientGrant:
        """Read the exact existing signed grant/client/profile + current native scopes.

        No grant creation or material expansion is allowed. Verify subject,
        tenant, original session, resource audience, expiry, revocation and the
        exact approved client. Missing generation scope mapping must block.
        """


class RequestClientContext(Protocol):
    def for_principal(self, principal) -> ClientGrant:
        """Current verified original request grant; never read a tool client field.

        NativeImageAuthority's native Principal drops client_id, so middleware
        must retain this proof in a reviewed request context or per-client bridge.
        """


@dataclass(frozen=True)
class Package:
    purpose: str
    target_json: str
    proposal_json: str
    view_json: str
    source_json: str

    @property
    def proposal_digest(self): return digest(json.loads(self.proposal_json))
    @property
    def package_digest(self):
        return digest({"purpose": self.purpose, "target": json.loads(self.target_json), "proposal": json.loads(self.proposal_json),
                       "view": json.loads(self.view_json), "source": json.loads(self.source_json)})

    def validate(self, access):
        if self.purpose not in PURPOSES: raise ApprovalError("unsupported_review_purpose", 400)
        if sum(len(x.encode()) for x in (self.target_json, self.proposal_json, self.view_json, self.source_json)) > MAX_PACKAGE:
            raise ApprovalError("review_package_size_limit", 413)
        try:
            parsed = [json.loads(x) for x in (self.target_json, self.proposal_json, self.view_json, self.source_json)]
            if any(not isinstance(x, dict) or canonical(x) != raw for x, raw in zip(parsed, (self.target_json, self.proposal_json, self.view_json, self.source_json))):
                raise ValueError()
            proposal, view = parsed[1], parsed[2]
            expected_schema = "production-task-plan-binding.v1" if self.purpose == "bind_task_plan" else "production-exact-paid-approval.v1"
            if proposal.get("schema") != expected_schema or proposal.get("owner") != {"tenant": access.tenant, "subject": access.subject}:
                raise ValueError()
            required = {"task", "brief", "native_plan", "ordered_subset", "costs", "caps", "instruction", "effects"}
            if set(view) != required or not isinstance(view["ordered_subset"], list): raise ValueError()
            if view["effects"] != {"paid_approval": self.purpose == "paid_batch", "dispatch": False, "publication": False,
                                   "stage_change": False, "experiment_decision": False}: raise ValueError()
            if self.purpose == "bind_task_plan":
                if view["brief"] != proposal["brief"] or view["native_plan"] != proposal["native_plan"] or view["task"] != proposal["origin"]:
                    raise ValueError()
                if view["instruction"] != proposal["instruction"]: raise ValueError()
            else:
                if [x["key"] for x in view["ordered_subset"]] != proposal["limits"]["job_keys"]:
                    raise ValueError()
                if view["costs"] != proposal["limits"]["max_cost_by_unit"] or view["native_plan"]["id"] != proposal["limits"]["native_plan_id"]:
                    raise ValueError()
        except (ValueError, TypeError, KeyError):
            raise ApprovalError("invalid_server_review_package", 503) from None
        return self


class ReviewSource(Protocol):
    def guard(self, access: Access, purpose: str, target: dict, *, phase: str) -> AbstractContextManager[Package]:
        """Rebuild exact saved native source/brief/plan/cost/cap projection.

        Hold the shared native admission fence while the caller commits its
        approval transaction. All relevant native writers must participate;
        a connector-local mutex is not sufficient. Join an existing native
        fence without acquiring locks in an inverted order. No provider I/O,
        refresh, new plan, asset resolution, upload or data repair is allowed.
        phase=current allows normal batch integer revision increments only if
        its frozen plan/subset/caps/source remain identical. Never renew a paid
        receipt or retry an uncertain attempt.
        """


class MissingReviewSource:
    def guard(self, *args, **kwargs): raise ApprovalError("live_source_authority_missing", 503)
