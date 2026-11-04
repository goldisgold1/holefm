"""Canonical active Business State for Reels Expert.

The record points at active parent versions and the current test.  It does not
duplicate the detailed Campaign, Reel Intelligence, Brand Core or Position
documents.  Use :func:`snapshot` before generating creative work.
"""
from __future__ import annotations

import argparse
import json
from typing import Any

try:
    from . import state as S
except ImportError:  # ``python core/business_state.py``
    import state as S


PARENT_KEYS = {
    "active_icp", "active_position", "active_brand_core",
    "active_face", "active_relationship_role",
}


def creative_permission(decision: dict | None) -> dict:
    """Classify whether the current OFM action permits generating for this Test ID.

    Stage transitions and metric repairs must be bound as their own test/window
    before creative is queued.  ``WAIT`` permits generation only when the
    declared content sample itself is short; waiting for age or metrics does not.
    """
    if not decision:
        return {"allowed": True, "code": "UNTETHERED_CREATIVE",
                "reason": "This item is not bound to an Iterative OFM test."}
    gate = str(decision.get("gate_status") or "").upper()
    action = str(decision.get("next_action") or "").upper()
    stage = str(decision.get("stage") or "").lower()
    missing = [str(value or "").lower() for value in (decision.get("missing") or [])]
    if gate == "WAIT" and action == "FINISH_DECLARED_SAMPLE":
        count_short = any(value.startswith("reels ") or value.startswith("matched pairs ")
                          for value in missing)
        if count_short:
            return {"allowed": True, "code": "FINISH_CURRENT_SAMPLE", "ofm_action": action,
                    "reason": "The declared test is missing content units; generate only the remaining fixed slots."}
        return {"allowed": False, "code": "WAIT_FOR_EQUAL_AGE_READ", "ofm_action": action,
                "reason": "The content sample is present; wait for its declared equal-age read."}
    if action == "PRODUCE_FRESH_ECS" and stage in {"stage_b", "production"}:
        return {"allowed": True, "code": "FRESH_PRODUCTION_ECS", "ofm_action": action,
                "reason": "The active proven recipe permits fresh Execution Concepts."}
    if (action == "PRODUCE_FRESH_ECS" and stage in {"stage_a", "usr_repair", "pvr_repair"} and
            str(decision.get("evidence_result") or "").upper() == "A_PASS"):
        return {"allowed": False, "code": "START_PRODUCTION_FROM_A_PASS", "ofm_action": action,
                "reason": "Stage A passed. Start a clean Production Test ID before creating fresh episodes."}
    if gate in {"INVALID", "UNSCORED", "OWNER_REVIEW_REQUIRED", "MATURING"}:
        return {"allowed": False, "code": f"OFM_{gate}", "ofm_action": action,
                "reason": decision.get("reason") or "The current evidence state does not permit generation."}
    transition_actions = {
        "RUN_STAGE_A", "RUN_STAGE_B", "RUN_ACCOUNT_QUALIFICATION_V2", "RUN_USR_REPAIR", "RUN_PVR_REPAIR",
        "CHANGE_CLUSTER_OR_EC", "RUN_FRESH_ECS", "RUN_NEW_STAGE_A_TEST",
        "SEND_CHANGED_STORY_TO_STAGE_B",
    }
    if action in transition_actions:
        return {"allowed": False, "code": "BIND_NEXT_TEST_WINDOW", "ofm_action": action,
                "reason": "Create and activate the required next Test ID/window before queuing its creative."}
    return {"allowed": False, "code": "NON_GENERATIVE_NEXT_ACTION", "ofm_action": action,
            "reason": "The current next action is not a generation action for this Test ID."}


def snapshot() -> dict:
    return S.get_business_state()


def validate_activation(current: dict, candidate: dict, *, explicit: bool = False) -> None:
    """Fresh readiness gates selecting a Test, without changing its evidence."""
    if not isinstance(current, dict) or not isinstance(candidate, dict):
        raise ValueError("Business state must be an object")

    def pointer(value):
        account = value.get("account") or {}
        return value.get("test_id"), account.get("id") if isinstance(account, dict) else None

    if not explicit and pointer(current) == pointer(candidate):
        return
    test_id = candidate.get("test_id")
    if not test_id:
        return  # Selecting an account for setup is allowed before its Test exists.
    campaign = S.get_campaign(str(test_id))
    if campaign is None:
        return  # Existing route validation still reports an unknown Test pointer.
    try:
        from . import fresh_accounts as FA
    except ImportError:
        import fresh_accounts as FA
    FA.require_campaign_ready(campaign)


def update(patch: dict, *, owner_approved: bool = False) -> dict:
    """Update active pointers; changing parent records requires explicit owner approval."""
    with S.campaigns_lock():
        current = snapshot()
        changed_parents = []
        for key in PARENT_KEYS:
            if key in patch and patch[key] != current.get(key):
                changed_parents.append(key)
        if changed_parents and not owner_approved:
            raise PermissionError("owner approval required for parent changes: " + ", ".join(changed_parents))
        validate_activation(current, {**current, **patch}, explicit="test_id" in patch)
        # Explicit activation adopts one source task; ordinary reads and legacy
        # records stay unchanged. Seed and Test share the same atomic write.
        if patch.get("test_id"):
            camp = S.get_campaign(str(patch["test_id"]))
            if camp and camp.get("profile_id") and not camp.get("work_planning_seed"):
                try:
                    from . import work_planning as WP
                except ImportError:
                    import work_planning as WP
                S.upsert_campaign({**camp, "work_planning_seed": WP.test_task_seed(camp)})
        return S.set_business_state(patch)


PARENT_KINDS = {"POS": ("active_position",), "ICP": ("active_icp",), "BOTH": ("active_position", "active_icp")}


def _next_id(current: str | None, prefix: str) -> str:
    import re
    m = re.match(rf"{prefix}-(\d+)", str(current or ""))
    return f"{prefix}-{int(m.group(1)) + 1:02d}" if m else f"{prefix}-02"


def start_parent_version(kind: str, reason: str, *, evidence: str = "", override: bool = False) -> dict:
    """Open the next ICP and/or Position version as a draft (POS-02 × ICP-01, POS-01 × ICP-02 or both). Nothing active
    changes until the owner freezes it; ordinary tests keep the current pair meanwhile."""
    import time
    kind = str(kind or "").upper()
    if kind not in PARENT_KINDS:
        raise ValueError("kind must be POS, ICP or BOTH")
    if not str(reason or "").strip():
        raise ValueError("say what changes and why")
    cur = snapshot()
    if any(d.get("status") == "draft" for d in cur.get("parent_drafts") or []):
        raise ValueError("a new version is already being prepared: freeze or cancel it first")
    ids = {"icp": (cur.get("active_icp") or {}).get("id"), "position": (cur.get("active_position") or {}).get("id")}
    new = {"icp": _next_id(ids["icp"], "ICP") if kind in ("ICP", "BOTH") else ids["icp"],
           "position": _next_id(ids["position"], "POS") if kind in ("POS", "BOTH") else ids["position"]}
    draft = {"id": f"{new['position']}×{new['icp']}", "kind": kind, "from": ids, "to": new, "status": "draft",
             "reason": str(reason).strip()[:600], "evidence": str(evidence or "")[:600], "override": bool(override),
             "brand_core_version_needed": None, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    drafts = [d for d in cur.get("parent_drafts") or [] if d.get("status") == "draft"] + [draft]
    S.set_business_state({"parent_drafts": drafts})
    try:  # the new card(s) start as a copy of the current one, edited on the ICP & Position page
        import parent_cards as PC
        if new["position"] != ids["position"]:
            PC.draft_version("POS", new["position"], ids["position"])
        if new["icp"] != ids["icp"]:
            PC.draft_version("ICP", new["icp"], ids["icp"])
    except Exception:
        pass
    return draft


def freeze_parent_version(draft_id: str, *, brand_core: str = "") -> dict:
    """The owner freezes the drafted pair: it becomes active (owner-approved parent change), the old pair goes to the
    history. Healthy accounts, the Face, old evidence and production winners stay; Gate 3 restarts for the new pair."""
    import time
    cur = snapshot()
    draft = next((d for d in cur.get("parent_drafts") or [] if d.get("id") == draft_id and d.get("status") == "draft"), None)
    if not draft:
        raise ValueError("no draft with that id")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    patch = {"active_position": {**(cur.get("active_position") or {}), "id": draft["to"]["position"], "frozen_at": now},
             "active_icp": {**(cur.get("active_icp") or {}), "id": draft["to"]["icp"], "frozen_at": now}}
    if brand_core:
        patch["active_brand_core"] = {**(cur.get("active_brand_core") or {}), "id": str(brand_core)[:40], "frozen_at": now}
    history = list(cur.get("parent_history") or []) + [{**draft, "status": "frozen", "frozen_at": now,
                                                         "brand_core": patch.get("active_brand_core", cur.get("active_brand_core"))}]
    patch.update(parent_drafts=[d for d in cur.get("parent_drafts") or [] if d.get("id") != draft_id], parent_history=history[-30:])
    try:
        import parent_cards as PC
        PC.lock_pair(draft["to"]["icp"], draft["to"]["position"])
    except Exception:
        pass
    return update(patch, owner_approved=True)


def cancel_parent_version(draft_id: str) -> dict:
    cur = snapshot()
    draft = next((d for d in cur.get("parent_drafts") or [] if d.get("id") == draft_id), None)
    if draft:
        try:
            import parent_cards as PC
            for k in ("position", "icp"):
                if draft["to"][k] != draft["from"].get(k):
                    PC.drop_draft(draft["to"][k])
        except Exception:
            pass
    return S.set_business_state({"parent_drafts": [d for d in cur.get("parent_drafts") or [] if d.get("id") != draft_id]})


def log_parent_refinement(note: str) -> dict:
    """A same-version refinement of ICP-01 (language, context details, triggers or objections sharpened by owned
    evidence; same Adult market and Core desire). Logged, no new version."""
    import time
    if not str(note or "").strip():
        raise ValueError("write what was refined")
    cur = snapshot()
    log = list(cur.get("parent_refinements") or []) + [{"icp": (cur.get("active_icp") or {}).get("id"),
                                                       "note": str(note).strip()[:600], "at": time.strftime("%Y-%m-%dT%H:%M:%S")}]
    return S.set_business_state({"parent_refinements": log[-50:]})


def bind_campaign(campaign: dict, *, owner_approved: bool = False) -> dict:
    """Point the active state at a campaign without manufacturing missing parent values."""
    patch: dict[str, Any] = {
        "test_id": campaign.get("id"),
        "stage": campaign.get("ofm_stage") or campaign.get("stage"),
        "account": {"id": campaign.get("profile_id"), "mode": campaign.get("mode"),
                    "role": campaign.get("account_role")},
        "strategy_cluster": campaign.get("strategy_cluster") or {},
        "format": campaign.get("format") or {},
        "sample": campaign.get("ofm_sample") or {},
        "read_window": {
            "declared_read_age_days": campaign.get("observation_days"),
            "final_read_at": campaign.get("final_read_at") or campaign.get("end"),
            "equal_age_complete": (campaign.get("ofm_sample") or {}).get("equal_age_complete"),
        },
        "current_kpi": campaign.get("target_kpi") or campaign.get("primary_metric"),
        "repairs_used": campaign.get("repairs_used") or snapshot().get("repairs_used") or {},
        "protected_production": campaign.get("protected_production") or {},
        "baseline": campaign.get("baseline") or {},
        "downstream": {
            "buyer_window_open": campaign.get("buyer_window_open"),
            "first_failed_gate": campaign.get("first_failed_downstream_gate"),
            "maturity_status": campaign.get("downstream_maturity"),
        },
    }
    for state_key, campaign_key in (("active_icp", "icp"),
                                    ("active_position", "position"),
                                    ("active_brand_core", "brand_core"),
                                    ("active_face", "face"),
                                    ("active_relationship_role", "relationship_role")):
        if campaign.get(campaign_key):
            patch[state_key] = campaign[campaign_key]
    return update(patch, owner_approved=owner_approved)


def route() -> dict:
    """Return the canonical current state and its deterministic OFM route."""
    state = snapshot()
    test_id = state.get("test_id")
    if not test_id:
        return {
            "schema_version": "business-state-route.v1", "business_state": state,
            "test": None, "gate_status": "UNSCORED", "evidence_result": None,
            "next_action": "SELECT_OR_CREATE_TEST",
            "reason": "No current Test ID is bound to Business State.",
        }
    campaign = S.get_campaign(str(test_id))
    if not campaign:
        return {
            "schema_version": "business-state-route.v1", "business_state": state,
            "test": None, "gate_status": "INVALID", "evidence_result": None,
            "next_action": "RESTORE_TEST_RECORD",
            "reason": f"The active Test ID {test_id} does not resolve to a campaign.",
        }
    active_account = (state.get("account") or {}).get("id")
    if active_account and campaign.get("profile_id") and str(active_account) != str(campaign.get("profile_id")):
        return {
            "schema_version": "business-state-route.v1", "business_state": state,
            "test": {"id": campaign.get("id"), "stage": campaign.get("ofm_stage")},
            "gate_status": "INVALID", "evidence_result": None,
            "next_action": "ACTIVATE_MATCHING_TEST_ACCOUNT",
            "reason": "The active account does not match the selected test account.",
        }
    try:
        from . import funnels as F
    except ImportError:
        import funnels as F
    decision = F.evaluate_campaign(campaign)
    result = {
        "schema_version": "business-state-route.v1", "business_state": state,
        "test": {"id": campaign.get("id"), "stage": campaign.get("ofm_stage"),
                 "account_id": campaign.get("profile_id")},
        **decision,
    }
    result["creative_permission"] = creative_permission(result)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read or update Reels Expert Business State")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    sub.add_parser("route")
    p = sub.add_parser("update")
    p.add_argument("json_patch")
    p.add_argument("--owner-approved", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "show":
        out = snapshot()
    elif args.cmd == "route":
        out = route()
    else:
        out = update(json.loads(args.json_patch), owner_approved=args.owner_approved)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
