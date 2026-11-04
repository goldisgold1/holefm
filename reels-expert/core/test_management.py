"""Audited Test planning and recoverable archive; never edits measurements or publishes.

All writes use state.campaigns_transaction. Account changes are deliberately limited
to unused Reel declarations; existing evidence and account-bound references stay put.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import date, datetime, timezone

try:
    from . import state as S
    from . import test_workflow as WF
except ImportError:
    import state as S
    import test_workflow as WF


class ManagementError(ValueError):
    def __init__(self, message: str, code: str = "INVALID_REQUEST", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _campaigns() -> list[dict]:
    try:
        return S.read_campaigns_strict()["campaigns"]
    except (OSError, ValueError, TypeError) as exc:
        raise ManagementError("Test storage cannot be read safely", "STORE_UNAVAILABLE", 409) from exc


def _find(campaigns, test_id):
    camp = next((row for row in campaigns if row.get("id") == test_id), None)
    if camp is None:
        raise ManagementError("Test not found", "NOT_FOUND", 404)
    return camp


def _profiles() -> list[dict]:
    # The registry is local. No provider refresh or account-health request is made.
    try:
        from . import funnels as F
    except ImportError:
        import funnels as F
    return F.profiles(include_archived=True)


_REFERENCE_KEYS = {"test_id", "campaign_id", "source_test_id", "reference_test_id",
                   "supersedes_test_id", "production_source_test_id", "acquisition_source_test_id"}
_REFERENCE_FILES = ("reel_lineage.json", "usr_workflow.json", "episode_cards.json",
                    "gen_queue.json", "gen_plans.json", "business_state.json")


def _references(value, test_id) -> bool:
    if isinstance(value, dict):
        return any((key in _REFERENCE_KEYS and child == test_id) or _references(child, test_id)
                   for key, child in value.items())
    return isinstance(value, list) and any(_references(child, test_id) for child in value)


def _reference_reasons(test_id, campaigns) -> list[str]:
    reasons = []
    for filename in _REFERENCE_FILES:
        path = S.CAMPAIGNS.parent / filename
        if not path.exists():
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, (dict, list)):
                raise ValueError("invalid reference store")
            required_list = {"reel_lineage.json": "records", "episode_cards.json": "cards",
                             "gen_queue.json": "items", "gen_plans.json": "plans"}.get(filename)
            if required_list and (not isinstance(value, dict) or not isinstance(value.get(required_list), list)):
                raise ValueError("invalid reference collection")
            if filename in {"usr_workflow.json", "business_state.json"} and not isinstance(value, dict):
                raise ValueError("invalid reference object")
            if filename == "usr_workflow.json" and any(key in value and not isinstance(value[key], list)
                    for key in ("bindings", "produced", "observations", "jobs", "snapshots", "reel_schedule_batches")):
                raise ValueError("invalid workflow collection")
        except (OSError, ValueError, TypeError):
            reasons.append("Cannot verify account links: " + filename)
            continue
        if _references(value, test_id):
            reasons.append("Linked test reference in " + filename)
    if any(row.get("id") != test_id and _references(row, test_id) for row in campaigns):
        reasons.append("Another Test refers to this Test")
    return reasons


def _lock_reasons(camp, campaigns) -> list[str]:
    try:
        return _validated_lock_reasons(camp, campaigns)
    except (ValueError, TypeError, AttributeError):
        return ["Test setup is malformed; account links cannot be verified"]


def _validated_lock_reasons(camp, campaigns) -> list[str]:
    reasons = []
    if camp.get("archived"):
        reasons.append("Restore the Test before changing its account")
    if camp.get("failed"):
        reasons.append("A failed Test keeps its original account")
    if camp.get("evidence_domain", "reel") != "reel" or len(camp.get("profile_ids") or []) > 1:
        reasons.append("Only a single-account Reel Test can be reassigned")
    if camp.get("ofm_stage") not in {"account_qualification", "stage_a"}:
        reasons.append("This stage requires a new Test on the target account")
    for key, label in (
        ("reels", "Linked Reels"), ("qualification_read", "Saved Reel readings"),
        ("qualification_read_history", "Reading history"), ("qualification_schedule", "Declared schedule"),
        ("baseline", "Frozen baseline"), ("ofm_metrics", "Metrics or attention baseline"),
        ("protected_production", "Protected Production"), ("production_source_test_id", "Production provenance"),
        ("production_source_evidence_result", "Production result"), ("supersedes_test_id", "Test version provenance"),
        ("acquisition_source_test_id", "Acquisition provenance"), ("funnel_metrics_by_account", "Funnel results"),
        ("funnel_evidence_by_account", "Funnel evidence"), ("formal_repair", "Repair evidence"),
        ("buyer_window_open", "Buyer clock"), ("final_read_at", "Declared final read"),
        ("provider_account", "Provider account evidence"), ("usr_package", "Frozen USR package"),
        ("first_published_at", "Publication clock"), ("published_at", "Publication clock"),
        ("result", "Saved result"), ("results", "Saved results"), ("decision", "Saved decision"),
        ("history", "Test history"), ("notes", "Saved notes"),
    ):
        if camp.get(key):
            reasons.append(label + " bind this Test to its account")
    if int(camp.get("test_version") or 1) != 1 or int(camp.get("ofm_version") or 1) != 1:
        reasons.append("A versioned Test keeps its account")
    sample = camp.get("ofm_sample") or {}
    defaults = {"reels": 0, "posts": 0, "combined_reach": None,
                "equal_age_complete": False, "sample_complete": False}
    if any(key not in defaults or value != defaults[key] for key, value in sample.items()):
        reasons.append("Measured or non-default sample")
    if any(value not in (0, None, False) for value in (camp.get("repairs_used") or {}).values()):
        reasons.append("Repair history")
    window_defaults = {"phase": "v1", "day1": None, "deadline": None, "matched_retest": False}
    if any(key not in window_defaults or value != window_defaults[key]
           for key, value in (camp.get("qualification_window") or {}).items()):
        reasons.append("Frozen qualification clock or retest")
    variants = camp.get("variants") or []
    if len(variants) > 1:
        reasons.append("Multiple Test variants")
    for variant in variants:
        if any(variant.get(key) for key in ("reels", "metrics", "note", "history", "results", "baseline")):
            reasons.append("Variant Reels, results, notes or history")
            break
    reasons.extend(_reference_reasons(camp["id"], campaigns))
    return list(dict.fromkeys(reasons))


def _evaluation(camp) -> dict:
    try:
        try:
            from . import funnels as F
        except ImportError:
            import funnels as F
        result = F.evaluate_campaign(camp)
        return result if isinstance(result, dict) else {}
    except Exception:
        # Failure to read/evaluate local evidence never establishes a passed gate.
        return {}


def _target_reason(camp, target, campaigns) -> str | None:
    if not target or not target.get("id"):
        return "Account is not in the registry"
    try:
        from . import fresh_accounts as FA
    except ImportError:
        import fresh_accounts as FA
    try:
        FA.require_campaign_ready({**camp, "profile_id": target["id"], "profile_ids": [target["id"]]})
    except FA.Error as exc:
        return str(exc)
    if target.get("archived") or target.get("discarded") or target.get("enabled") is False or target.get("active") is False:
        return "Account is inactive or discarded"
    if not target.get("platform") or (camp.get("platform") and target["platform"] != camp["platform"]):
        return "Account platform does not match the Test"
    qualified = False
    for other in campaigns:
        if other.get("id") == camp["id"]:
            continue
        scope = {other.get("profile_id"), *(other.get("profile_ids") or [])}
        if target["id"] not in scope:
            continue
        decision = _evaluation(other)
        terminal = decision.get("gate_status") in {"PASS", "BELOW_TARGET"}
        if not other.get("archived") and not other.get("failed") and not terminal:
            return "Account already has active Test " + str(other.get("id"))
        if (not other.get("archived") and not other.get("failed") and
                other.get("ofm_stage") == "account_qualification" and decision.get("gate_status") == "PASS" and
                decision.get("evidence_result") in {"QUALIFIED", "QUALIFIED_BY_OWNER", "BASELINE"}):
            qualified = True
        if ((other.get("account_usr_policy") or {}).get("limit") == 2 and
                (camp.get("account_usr_policy") or {}).get("limit") != 2):
            return "Account has a fixed two-batch USR limit; this Test has a different policy"
    if camp.get("ofm_stage") == "stage_a" and not qualified:
        return "Stage A requires a valid passed qualification on the target account"
    return None


def _view(camp, campaigns, profiles=None) -> dict:
    profiles = _profiles() if profiles is None else profiles
    reasons = _lock_reasons(camp, campaigns)
    accounts = []
    for target in profiles:
        reason = _target_reason(camp, target, campaigns)
        if not reason and reasons and target.get("id") != camp.get("profile_id"):
            reason = reasons[0]
        accounts.append({"id": target.get("id"),
                         "label": target.get("label") or target.get("name") or target.get("ig_handle") or target.get("id"),
                         "eligible": reason is None, "reason": reason})
    if camp.get("profile_id") and not any(row["id"] == camp["profile_id"] for row in accounts):
        accounts.append({"id": camp["profile_id"], "label": camp["profile_id"],
                         "eligible": False, "reason": "Account is not in the registry"})
    flow = WF.workflow(camp)
    return {"ok": True, "test_id": camp["id"], "name": camp.get("name") or camp["id"],
            "revision": _digest(camp), "profile_id": camp.get("profile_id"),
            "planned_start": camp.get("planned_start", camp.get("start")),
            "archived": bool(camp.get("archived")), "accounts": accounts,
            "workflow_status": flow["workflow_status"], "workflow_phase": flow["phase"],
            "workflow_label": WF.WORKFLOW_LABELS[flow["phase"]], "workflow_source": flow["source"],
            "can_change_workflow": not camp.get("archived") and not camp.get("failed"),
            "can_reassign": not reasons, "lock_reasons": reasons,
            "history": copy.deepcopy(camp.get("management_history") or [])}


def view(test_id: str) -> dict:
    campaigns = _campaigns()
    return _view(_find(campaigns, test_id), campaigns)


def list_archived() -> dict:
    campaigns = _campaigns()
    profiles = _profiles()
    return {"ok": True, "tests": [_view(row, campaigns, profiles) for row in campaigns if row.get("archived")]}


def _normalize_patch(action, patch):
    if not isinstance(patch, dict):
        raise ManagementError("patch must be an object")
    if action not in {"update", "archive", "restore"}:
        raise ManagementError("action must be update, archive or restore")
    if set(patch) - {"planned_start", "profile_id", "workflow_status"}:
        raise ManagementError("Only planned_start, profile_id and workflow_status may be updated")
    if action != "update" and patch:
        raise ManagementError("Archive and Restore do not accept a patch")
    if action == "update" and not patch:
        raise ManagementError("No changes supplied")
    patch = dict(patch)
    if "workflow_status" in patch:
        value = patch["workflow_status"]
        if not isinstance(value, str) or value not in WF.WORKFLOW_STATUSES:
            raise ManagementError("Choose Automatic, Preparing, Ready for launch or In progress")
    if "planned_start" in patch:
        value = patch["planned_start"]
        if value in (None, ""):
            patch["planned_start"] = None
        elif not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ManagementError("Planned start must be YYYY-MM-DD or empty")
        else:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise ManagementError("Planned start is not a valid date") from exc
    if "profile_id" in patch and (not isinstance(patch["profile_id"], str) or not patch["profile_id"].strip()):
        raise ManagementError("Choose an account ID")
    return patch


def apply(test_id: str, action: str, patch=None, expected_revision=None, request_id=None, reason="") -> dict:
    """Apply one atomic, revision-checked operation; identical request retries are no-ops."""
    patch = _normalize_patch(action, {} if patch is None else patch)
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_revision):
        raise ManagementError("A current Test revision is required", "REVISION_REQUIRED", 409)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", request_id):
        raise ManagementError("A unique request_id is required")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise ManagementError("Provide a reason of 1 to 500 characters")
    reason = reason.strip()
    fingerprint = _digest({"test_id": test_id, "action": action, "patch": patch,
                           "expected_revision": expected_revision, "reason": reason})
    try:
        with S.campaigns_transaction() as data:
            campaigns = data["campaigns"]
            camp = _find(campaigns, test_id)
            history = camp.get("management_history") or []
            previous = next((row for row in history if row.get("request_id") == request_id), None)
            if previous:
                if previous.get("fingerprint") != fingerprint:
                    raise ManagementError("request_id was already used for a different change", "REQUEST_ID_CONFLICT", 409)
                return {**_view(camp, campaigns), "replayed": True}
            if _digest(camp) != expected_revision:
                raise ManagementError("The Test changed. Reload before saving.", "REVISION_CONFLICT", 409)
            profiles = _profiles()
            changes = {}
            if action == "update":
                if "workflow_status" in patch:
                    if camp.get("archived") or camp.get("failed"):
                        raise ManagementError("Restore the Test or Undo its Failed mark before changing workflow status", "WORKFLOW_LOCKED", 409)
                    changes["workflow_status"] = None if patch["workflow_status"] == "auto" else patch["workflow_status"]
                if "profile_id" in patch and patch["profile_id"] != camp.get("profile_id"):
                    reasons = _lock_reasons(camp, campaigns)
                    if reasons:
                        raise ManagementError("Account cannot change: " + "; ".join(reasons), "ACCOUNT_LOCKED", 409)
                    target = next((row for row in profiles if row.get("id") == patch["profile_id"]), None)
                    blocked = _target_reason(camp, target, campaigns)
                    if blocked:
                        raise ManagementError(blocked, "ACCOUNT_INELIGIBLE", 409)
                    changes.update(profile_id=patch["profile_id"], profile_ids=[patch["profile_id"]])
                    checks = dict(camp.get("ofm_validation") or {})
                    checks.update(tracking_valid=None, account_healthy=None, fixed_conditions_valid=None)
                    changes["ofm_validation"] = checks
                if "planned_start" in patch:
                    changes["planned_start"] = patch["planned_start"]
            else:
                terminal = _evaluation(camp).get("gate_status") in {"PASS", "BELOW_TARGET"}
                if action == "restore" and camp.get("archived") and not camp.get("failed") and not terminal:
                    target = next((row for row in profiles if row.get("id") == camp.get("profile_id")), None)
                    blocked = _target_reason(camp, target, campaigns)
                    if blocked:
                        raise ManagementError("Cannot restore: " + blocked, "RESTORE_CONFLICT", 409)
                changes["archived"] = action == "archive"
            now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            event = {"request_id": request_id, "fingerprint": fingerprint, "action": action,
                     "at": now, "by": "owner", "reason": reason, "before_revision": expected_revision,
                     "changes": {key: {"before": copy.deepcopy(camp.get(key)), "after": value}
                                 for key, value in changes.items()}}
            camp.update(changes)
            camp["management_history"] = [*history, event]
            camp["updated"] = now
            return {**_view(camp, campaigns, profiles), "replayed": False}
    except ManagementError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise ManagementError("Test storage could not be updated safely", "STORE_UNAVAILABLE", 409) from exc
