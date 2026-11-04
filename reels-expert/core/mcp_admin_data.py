"""Proposed native, audited account-record and local Test-draft operations.

This module is inactive until explicitly deployed and granted. It does not create
external social accounts, launch a Test, bind publications, refresh a provider,
change qualification, or edit credentials. Both native stores retain unknown
fields. Record, receipt, and audit share one existing atomic native commit.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

try:
    from . import fresh_accounts as FA, funnels as F, owner_workflow as OW, state as S, work_planning as WP, test_reels as TR
except ImportError:
    import fresh_accounts as FA
    import funnels as F
    import owner_workflow as OW
    import state as S
    import work_planning as WP
    import test_reels as TR

CONTRACT_VERSION = "marketing-admin-data.v1"
ACCOUNT_FIELDS = frozenset({"id", "label", "platform", "account_origin", "ig_handle", "fb_page_id",
    "adspower_profile", "analytics_source", "zernio_account_id", "oopsie_pages", "stacked_link_match",
    "destination_id", "destination_label"})
ACCOUNT_EDIT_FIELDS = ACCOUNT_FIELDS - {"id", "account_origin"}
TEST_FIELDS = frozenset({"profile_id", "name", "genotype_v1", "planned_start", "test_timezone", "owner_instruction"})
_RECEIPTS = "mcp_admin_requests"


class AdminError(ValueError):
    def __init__(self, message, code="INVALID_REQUEST", status=400):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass(frozen=True)
class Actor:
    tenant: str
    subject: str
    owner: str
    role: str
    owner_id: str


def _actor(actor):
    # The connector's current-SSO verifier still authenticates every call. This
    # check is repeated at the native boundary and never comes from tool input.
    if (not isinstance(actor, Actor) or actor.tenant != "main" or actor.role != "owner" or
            actor.owner != "Vincent" or actor.owner_id != "ceo" or not actor.subject or not OW.enabled()):
        raise AdminError("This native operation is restricted to the existing main-agency owner", "FORBIDDEN", 403)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _text(value, name, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise AdminError("Invalid " + name)
    return value


def _request(action, payload, expected_revision, request_id, reason, actor, target=None):
    _actor(actor)
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_revision):
        raise AdminError("Read the current creation/edit context first", "REVISION_REQUIRED", 409)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", request_id):
        raise AdminError("A unique request ID is required")
    _text(reason, "reason", 500, True)
    if not isinstance(payload, dict):
        raise AdminError("Payload must be an object")
    return _digest({"action": action, "target": target, "payload": payload,
        "expected_revision": expected_revision, "reason": reason, "actor_subject": actor.subject,
        "actor_owner_id": actor.owner_id})


def _receipts(data):
    value = data.get(_RECEIPTS, [])
    if not isinstance(value, list) or len(value) > 100000:
        raise AdminError("The native request journal needs operator review", "STORE_UNAVAILABLE", 409)
    ids = set()
    for row in value:
        if (not isinstance(row, dict) or not isinstance(row.get("request_id"), str) or
                not re.fullmatch(r"[a-f0-9]{64}", str(row.get("fingerprint", ""))) or
                not isinstance(row.get("record_id"), str) or row["request_id"] in ids):
            raise AdminError("The native request journal is malformed", "STORE_UNAVAILABLE", 409)
        ids.add(row["request_id"])
    return value


def _prior(data, request_id, fingerprint):
    row = next((r for r in _receipts(data) if r["request_id"] == request_id), None)
    if row and row["fingerprint"] != fingerprint:
        raise AdminError("Request ID already belongs to another operation", "REQUEST_ID_CONFLICT", 409)
    return row


def _audit(actor, request_id, fingerprint, action, reason, before_revision, changes):
    return {"at": _stamp(), "action": action, "by": "owner", "actor_subject": actor.subject,
        "actor_owner_id": actor.owner_id, "origin": "holefm_private_mcp", "calendar_policy": "war_map_only",
        "request_id": request_id, "fingerprint": fingerprint, "reason": reason,
        "before_revision": before_revision, "changes": copy.deepcopy(changes)}


def _safe_account(row):
    allowed = ACCOUNT_FIELDS | {"archived", "discarded", "created", "updated", "tracking_platform_label"}
    return {k: copy.deepcopy(v) for k, v in row.items() if k in allowed}


def _account_result(data, record_id, replayed):
    row = next((r for r in data["profiles"] if r["id"] == record_id), None)
    if row is None:
        raise AdminError("The original account record no longer exists; it will not be recreated", "RECEIPT_TARGET_MISSING", 409)
    return {"ok": True, "revision": _digest(data), "record_revision": _digest(row),
        "setup_task_id": (row.get("work_planning_seed") or {}).get("id"),
        "setup_task_owner": (row.get("work_planning_seed") or {}).get("owner"),
        "account": _safe_account(row), "replayed": replayed, "provider_operations_performed": False}


def _validate_account(payload, create):
    if set(payload) - (ACCOUNT_FIELDS if create else ACCOUNT_EDIT_FIELDS):
        raise AdminError("Only the named non-secret account record fields are editable")
    if create and not {"id", "label"} <= set(payload):
        raise AdminError("Account record creation needs an explicit stable ID and label")
    if not payload:
        raise AdminError("An account patch must not be empty")
    for key, value in payload.items():
        if key in {"oopsie_pages", "stacked_link_match"}:
            if (not isinstance(value, list) or len(value) > 100 or
                    any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,160}", v) for v in value)):
                raise AdminError("Invalid account attribution IDs")
        else:
            _text(value, key, 240, key in {"id", "label", "platform", "account_origin"})
    if create and not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,47}", payload["id"]):
        raise AdminError("Use a stable account ID of at most 48 lowercase letters, numbers or underscores")
    if "account_origin" in payload and payload["account_origin"] not in {"fresh", "existing"}:
        raise AdminError("Choose Fresh or imported Existing; do not infer account readiness")


@FA.serialized
def account_context(*, actor):
    _actor(actor)
    data = FA._registry()
    _receipts(data)
    return {"contract_version": CONTRACT_VERSION, "revision": _digest(data),
        "record_count": len(data["profiles"]), "create_requires": ["id", "label"],
        "account_platforms": ["instagram", "facebook", "tiktok", "x", "threads"],
        "note": "Creates a local account record only. Fresh setup remains incomplete until explicitly evidenced."}


@FA.serialized
def account_apply(action, payload, *, account_id=None, expected_revision, request_id, reason, actor):
    if action not in {"create", "update"}:
        raise AdminError("Use create or update for a local account record")
    fingerprint = _request("account." + action, payload, expected_revision, request_id, reason, actor, account_id)
    _validate_account(payload, action == "create")
    if (action == "create" and account_id is not None) or (action == "update" and not account_id):
        raise AdminError("Account target does not match the action")
    data = FA._registry()
    prior = _prior(data, request_id, fingerprint)
    if prior:
        return _account_result(data, prior["record_id"], True)
    if _digest(data) != expected_revision:
        raise AdminError("The account registry changed; read its context again", "REVISION_CONFLICT", 409)
    rows = copy.deepcopy(data["profiles"])
    if action == "create":
        row = F._create_profile_candidate(payload, rows)
        rows.append(row)
        before = {}
    else:
        target = next((r for r in rows if r["id"] == account_id), None)
        if target is None:
            raise AdminError("Account not found", "NOT_FOUND", 404)
        if target.get("archived") or target.get("discarded"):
            raise AdminError("Restore the account explicitly before editing it", "ACCOUNT_ARCHIVED", 409)
        before = copy.deepcopy(target)
        row = F._update_profile_candidate(account_id, payload, rows)
    # The existing native validator initializes Fresh checks and durable task
    # seeds, invalidates changed evidence, and preserves protected manual fields.
    candidate = FA.validate_registry_replacement(data, {**data, "profiles": rows})
    row = next(r for r in candidate["profiles"] if r["id"] == row["id"])
    changes = {key: {"before": before.get(key), "after": copy.deepcopy(row.get(key))}
               for key in ACCOUNT_FIELDS if before.get(key) != row.get(key)}
    event = _audit(actor, request_id, fingerprint, "account_record_" + action, reason, expected_revision, changes)
    history = row.get("record_admin_history", [])
    if not isinstance(history, list):
        raise AdminError("Account audit is malformed", "STORE_UNAVAILABLE", 409)
    row["record_admin_history"] = [*history, event]
    candidate[_RECEIPTS] = [*_receipts(candidate), {"request_id": request_id, "fingerprint": fingerprint,
        "record_id": row["id"], "action": "account." + action}]
    candidate["updated"] = event["at"]
    FA._write(candidate)
    F.C.cfg.cache_clear()
    return _account_result(candidate, row["id"], False)


def _test_context_data():
    campaigns = S.read_campaigns_strict()
    _receipts(campaigns)
    accounts = FA._registry()
    # Freeze the native parent-card snapshot used by the builder. No activation,
    # rescoring, provider fetch, or second write is done by this operation.
    saved = {}
    if S.BUSINESS_STATE.exists():
        try:
            saved = json.loads(S.BUSINESS_STATE.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("invalid business state")
        except (ValueError, OSError, TypeError) as exc:
            raise AdminError("The parent-card snapshot cannot be read safely", "STORE_UNAVAILABLE", 409) from exc
    business = S.get_business_state(stored_snapshot=saved)
    return campaigns, accounts, business


def _test_revision(campaigns, accounts, business):
    return _digest({"campaigns": campaigns, "accounts": accounts, "business": business})


@S.campaigns_serialized
def test_create_context(*, actor):
    _actor(actor)
    campaigns, accounts, business = _test_context_data()
    return {"contract_version": CONTRACT_VERSION,
        "revision": _test_revision(campaigns, accounts, business), "supported_stage": "account_qualification",
        "supported_evidence_domain": "reel", "required": ["profile_id", "name", "owner_instruction"],
        "launch_performed": False, "publication_bindings_allowed": False,
        "note": "A local Preparing qualification declaration. Stage A needs its separate canonical frozen-baseline contract."}


def _test_result(campaigns, accounts, business, record_id, replayed):
    row = next((r for r in campaigns["campaigns"] if r["id"] == record_id), None)
    if row is None:
        raise AdminError("The original Test no longer exists; it will not be recreated", "RECEIPT_TARGET_MISSING", 409)
    return {"ok": True, "revision": _test_revision(campaigns, accounts, business), "test_id": record_id,
        "test_revision": _digest(row), "profile_id": row.get("profile_id"), "name": row.get("name"),
        "ofm_stage": row.get("ofm_stage"), "workflow_status": row.get("workflow_status"),
        "planned_start": row.get("planned_start"), "archived": bool(row.get("archived")),
        "planning_task_id": (row.get("work_planning_seed") or {}).get("id"),
        "planning_task_owner": (row.get("work_planning_seed") or {}).get("owner"),
        "replayed": replayed, "provider_operations_performed": False, "launch_performed": False}


@S.campaigns_serialized
def test_create(payload, *, expected_revision, request_id, reason, actor):
    fingerprint = _request("test.create_qualification_draft", payload, expected_revision, request_id, reason, actor)
    if set(payload) - TEST_FIELDS or not {"profile_id", "name", "owner_instruction"} <= set(payload):
        raise AdminError("Use the local qualification-draft fields; observations, role, results and publication bindings are separate")
    for key, value in payload.items():
        if key == "planned_start" and value is None:
            continue
        _text(value, key, 2000 if key in {"genotype_v1", "owner_instruction"} else 240,
              key in {"profile_id", "name", "owner_instruction"})
    if not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,160}", payload["profile_id"]):
        raise AdminError("Invalid account ID")
    if payload.get("planned_start") is not None:
        WP._date(payload["planned_start"])
    campaigns, accounts, business = _test_context_data()
    prior = _prior(campaigns, request_id, fingerprint)
    if prior:
        return _test_result(campaigns, accounts, business, prior["record_id"], True)
    if _test_revision(campaigns, accounts, business) != expected_revision:
        raise AdminError("The Test/account context changed; reload before declaring a Test", "REVISION_CONFLICT", 409)
    account = next((r for r in accounts["profiles"] if r["id"] == payload["profile_id"]), None)
    if (account is None or account.get("archived") or account.get("discarded") or OW.qualification_failed(account) or
            account.get("enabled") is False or account.get("active") is False):
        raise AdminError("Choose an active account in this registry", "ACCOUNT_INELIGIBLE", 409)
    # Reuse the canonical local declaration guard. No Stage A/Test result is
    # evaluated here and no qualification V2 or repair is selected automatically.
    if any(not test["failed"] for test in TR._tests_for(account["id"])):
        raise AdminError("The account already has a live Reel Test; use its owner-reviewed next step", "TEST_ALREADY_DECLARED", 409)
    # Also refuse a second unarchived qualification after a failed one: that is
    # an explicit collaborative follow-up workflow outside this initial draft.
    if any(c.get("profile_id") == account["id"] and c.get("evidence_domain", "reel") == "reel" and
            c.get("ofm_stage") == "account_qualification" and not c.get("archived")
            for c in campaigns["campaigns"]):
        raise AdminError("The account already has a qualification Test; use its explicit native follow-up workflow", "TEST_ALREADY_DECLARED", 409)
    native = {k: copy.deepcopy(v) for k, v in payload.items() if k not in {"planned_start", "owner_instruction"}}
    native.update(evidence_domain="reel", ofm_stage="account_qualification")
    camp = F._campaign_candidate(native, campaign_id=F.next_campaign_id(), business_state=copy.deepcopy(business))
    camp["workflow_status"] = "preparing"
    camp["planned_start"] = payload.get("planned_start")
    # The canonical seed remains in the Test commit. The planner projects it on
    # read; a second work_planning.json write is neither needed nor attempted.
    camp["work_planning_seed"] = WP.test_task_seed(camp)
    event = _audit(actor, request_id, fingerprint, "create_qualification_draft", reason, expected_revision,
                   {"test": {"before": None, "after": {"id": camp["id"], "profile_id": camp["profile_id"], "workflow_status": "preparing"}}})
    event["owner_instruction"] = payload["owner_instruction"]
    camp["management_history"] = [event]
    with S.campaigns_transaction() as transaction:
        # The shared reentrant lock is held throughout; reject unexpected code
        # that changed the store between canonical construction and commit.
        if transaction != campaigns:
            raise AdminError("Test storage changed during construction", "REVISION_CONFLICT", 409)
        FA.require_campaign_ready(camp)
        transaction["campaigns"].append(camp)
        transaction[_RECEIPTS] = [*_receipts(transaction), {"request_id": request_id, "fingerprint": fingerprint,
            "record_id": camp["id"], "action": "test.create_qualification_draft"}]
    return _test_result(transaction, accounts, business, camp["id"], False)
