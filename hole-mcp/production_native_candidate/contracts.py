"""Internal contracts only: no owner, URL, path or approval selectors in tools."""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from hole_mcp.security import Fault
from generation_candidate.batch_mcp.validation import canonical, digest, fields, text, ID, SHA


MAX_RECEIPT = 160000


def fail(code, status=409):
    raise Fault(code, code.replace("_", " "), status)


def closed(value, required, optional=()):
    try:
        fields(value, required, optional)
        if len(canonical(value).encode("utf-8")) > MAX_RECEIPT:
            fail("native_receipt_size_limit", 413)
    except (ValueError, TypeError):
        fail("native_receipt_contract_invalid", 503)


def sha(value):
    try: text(value, 64, SHA)
    except ValueError: fail("native_digest_invalid", 503)
    return value


def identifier(value):
    try: text(value, 96, ID)
    except ValueError: fail("invalid_arguments", 400)
    return value


@dataclass(frozen=True)
class OwnedImageRecord:
    """A trusted factory's immutable saved record, never caller supplied JSON.

    Ownership proof must come from an actual owned native plan factory. Adding
    owner/user fields to legacy gen_plans does not implement that factory.
    All values remain checked against canonical current native domain readers.
    """
    native_plan: dict
    owner_proof: dict
    images: tuple[dict, ...]
    # Saved fixed request/evidence receipts, not asset-resolving callbacks.
    creative_mode: str
    qa_profile: dict


class OwnerResolver(Protocol):
    def resolve(self, principal, scopes: frozenset[str]):
        """Return fresh hole_mcp.Principal with real native bindings and modes.

        Generation Principal's subject/tenant are verified by the resource
        server, and must match. Actor/client are audit attributes, not owners.
        The current grant AND current native Generate/data scopes are required.
        """


class OwnedImageSource(Protocol):
    def read_owned(self, principal, native_plan_id: str) -> OwnedImageRecord:
        """Bounded saved-only native owner/plan/image/asset/QA projections."""


class NativeFence(Protocol):
    def hold(self, principal, native_plan_id: str) -> AbstractContextManager:
        """Actual shared native task/Test/EC/plan/asset approval lock order.

        A process-local connector mutex does not satisfy this protocol in live
        integration: all relevant native writers must participate in the lock.
        """


class HumanBridge(Protocol):
    def confirmation(self, principal, purpose: str, proposal_digest: str) -> dict:
        """Look up a genuine prior native owner UI confirmation, not tool JSON.

        Exact closed response: reference,tenant,subject,purpose,proposal_digest,
        confirmed_at,expires_at. Both timestamps are epoch integers. A model
        message, a plan's creative approval or a synthetic fixture is not proof.
        """

    def current(self, principal, confirmation: dict) -> bool:
        """Current native grant/session and exact receipt have not been revoked.

        Binding expiry limits the UI confirmation window for its durable store
        write. A stored owner instruction has independent explicit revocation;
        paid approval's short expiry is always checked again by Authority.
        """


class MissingHumanBridge:
    def confirmation(self, *args): fail("exact_native_human_bridge_missing", 503)
    def current(self, *args): return False


class MissingNativeFence:
    def hold(self, *args): fail("shared_native_admission_fence_missing", 503)


class CurrentLegacyImageSource:
    """Real current saved reader; deliberately never upgrades legacy ownership."""
    def __init__(self, contexts): self.contexts = contexts

    def read_owned(self, principal, native_plan_id):
        # Existing reader checks Marketing access and owner-only legacy reads.
        # Its extra owner fields would still not establish a native contract.
        plan = self.contexts.sources.plan(principal, native_plan_id)
        if not isinstance(plan, dict) or plan.get("id") != native_plan_id:
            fail("native_plan_identity_mismatch", 503)
        fail("legacy_plan_has_no_native_owner_task_image_receipt", 409)
