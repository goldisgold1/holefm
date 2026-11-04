"""Compact weekly-control read model for the Reels Expert dashboard.

The detailed campaign, funnel and generation records remain canonical.  This
module only turns those records into the few decisions an operator needs on the
landing page: current stage, next action, workload, account state and upcoming
reads.  Missing evidence remains missing; the summary never manufactures a
stage or metric.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import mean, median
from typing import Any

try:
    from . import business_state as BS
    from . import funnels as F
    from . import production_factory as PF
    from . import reel_lineage as RL
    from . import state as S
except ImportError:  # dashboard imports ``core`` modules as top-level modules
    import business_state as BS
    import funnels as F
    import production_factory as PF
    import reel_lineage as RL
    import state as S



def _q_target() -> float:
    try:
        try:
            from . import reel_schedule as RS
        except ImportError:
            import reel_schedule as RS
        return float(RS.QUALIFICATION_POLICY["usr_target"])
    except Exception:
        return 30.0


MACROS = {
    "account_qualification": (3, "Account Qualification"),
    "stage_a": (4, "Qualify Content"),
    "usr_repair": (4, "Qualify Content"),
    "pvr_repair": (4, "Qualify Content"),
    "c1": (4, "Qualify Content"),
    "c2": (4, "Qualify Content"),
    "stage_b": (5, "Stable Content Engine"),
    "production": (5, "Production"),
}

FUNNEL_MACROS = {
    "link_clicks": (7, "Link & Destination Path"),
    "card_clicks": (7, "Link & Destination Path"),
    "fanvue_clicks": (7, "Link & Destination Path"),
    "subs": (8, "Destination Conversion"),
    "first_buyers": (9, "First Buyer"),
    "repeat_buyers": (9, "Repeat Buyer"),
    "net": (10, "30-Day Economics"),
}


def _iso_day(value: Any) -> date | None:
    try:
        return datetime.fromisoformat(str(value or "")[:10]).date()
    except Exception:
        return None


def _label(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("label") or value.get("id") or "")
    return ""


def _value_id(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("id") or value.get("key") or value.get("label") or value.get("name")
    return str(value or "").strip()


def _profile_ids(campaign: dict) -> list[str]:
    ids = [str(v) for v in (campaign.get("profile_ids") or []) if v]
    primary = campaign.get("profile_id")
    if primary and str(primary) not in ids:
        ids.insert(0, str(primary))
    return ids


def _assigned(campaign: dict) -> int:
    return sum(len(v.get("reels") or []) for v in (campaign.get("variants") or []))


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _ratio(numerator: Any, denominator: Any) -> float | None:
    n, d = _num(numerator), _num(denominator)
    return round(n / d * 100, 4) if n is not None and d is not None and d > 0 else None


def _test_scoreboard(campaign: dict | None, decision: dict, funnel: dict) -> dict:
    """Return the compact gate card for an account drill-down.

    The evaluator is the authority. This view shows only the sample and KPI rules that apply to the
    declared stage, with current percentages from raw numerators/denominators. A live percentage can
    be displayed before maturity, but it remains unscored until the declared equal-age read completes.
    """
    if not campaign:
        return {
            "kind": "setup", "stage": "account_qualification", "gate_label": "Qualification gate",
            "scored": False, "first_failed_kpi": None,
            "bottleneck": {"label": "Declare the qualification test",
                           "detail": f"Lock one Cluster x Format, {F.TD.get()['stages']['account_qualification']['reels']} Reels "
                                     "(Test design), 100+ views per Reel (no reach floor) and an equal-age read."},
            "sample": {"reels": 0, "reels_required": F.TD.get()["stages"]["account_qualification"]["reels"], "combined_reach": None,
                       "combined_reach_required": None, "equal_age_complete": None,
                       "sample_complete": None},
            "metrics": [{"key": "usr", "label": "Organic USR", "value": None,
                         "target": _q_target(), "target_label": f">= {_q_target():g}%", "unit": "%",
                         "progress_pct": 0, "scored": False,
                         "detail": "Qualification uses reach-weighted organic US reach only; PVR is not a qualification gate."}],
            "repair_budget": {"qualification_v2_remaining": 1},
        }

    if campaign.get("evidence_domain") == "funnel":
        scope = campaign.get("funnel_scope") or {}
        step = str(scope.get("changed_step") or campaign.get("primary_metric") or "")
        rows = (decision.get("measurements") or {}).get("accounts") or []
        bottleneck = funnel.get("bottleneck") or {}
        return {
            "kind": "funnel", "stage": campaign.get("ofm_stage"), "gate_label": "Funnel gate",
            "scored": str(decision.get("gate_status") or "").upper() in {"PASS", "BELOW_TARGET"},
            "first_failed_kpi": decision.get("first_failed_kpi") or step or None,
            "bottleneck": ({"label": bottleneck.get("label") or step.replace("_", " ").title(),
                            "detail": bottleneck.get("diagnosis") or decision.get("reason")}
                           if bottleneck or step else None),
            "sample": {"accounts": len(rows), "sample_required": scope.get("sample_required"),
                       "views_required": scope.get("views_sample_required")},
            "metrics": rows, "repair_budget": {},
        }

    payload = F.iterative_campaign_payload(campaign)
    sample = payload.get("sample") or {}
    raw = payload.get("metrics") or {}
    measured = decision.get("measurements") or {}
    required = decision.get("required") or {}
    stage = str(decision.get("stage") or campaign.get("ofm_stage") or "")
    usr_num = raw.get("usr_numerator", raw.get("organic_us_reach"))
    usr_den = raw.get("usr_denominator", raw.get("total_reach"))
    pvr_num = raw.get("pvr_numerator", raw.get("profile_visits"))
    pvr_den = raw.get("pvr_denominator", raw.get("reach", raw.get("combined_reach")))
    if stage == "c1" and isinstance(measured.get("c1"), dict):
        c1 = measured["c1"]
        usr_num, usr_den = c1.get("usr_numerator"), c1.get("usr_denominator")
        pvr_num, pvr_den = c1.get("pvr_numerator"), c1.get("pvr_denominator")
    usr = measured.get("usr") if measured.get("usr") is not None else _ratio(usr_num, usr_den)
    pvr = measured.get("pvr") if measured.get("pvr") is not None else _ratio(pvr_num, pvr_den)
    rows = raw.get("reel_variants") or raw.get("rv_metrics") or []
    gate_status = str(decision.get("gate_status") or "UNSCORED").upper()
    scored = gate_status in {"PASS", "BELOW_TARGET", "OWNER_REVIEW_REQUIRED"}

    def metric(key: str, label: str, value: Any, target: Any = None, unit: str = "",
               target_label: str | None = None, detail: str = "", numerator: Any = None,
               denominator: Any = None, passed: bool | None = None) -> dict:
        progress = 0.0
        if isinstance(value, bool):
            progress = 100.0 if value else 0.0
        elif _num(value) is not None and _num(target) not in (None, 0):
            progress = min(100.0, max(0.0, float(value) / float(target) * 100.0))
        return {"key": key, "label": label, "value": value, "target": target, "unit": unit,
                "target_label": target_label, "detail": detail,
                "numerator": _num(numerator), "denominator": _num(denominator),
                "progress_pct": round(progress, 2), "passed": passed,
                "scored": scored and value is not None}

    attention = metric(
        "attention", "Attention", measured.get("attention_pass"), True, "",
        "1.5x · watch 60% · skip <=40%",
        "Each RV also needs reached/views <= its account's frozen baseline reached/views (baseline reach median / views median; signed by Vincent 2026-10-25), valid data and the frozen baseline (the account's Qualification Reels: 6 under the Test design, nine for older tests).")
    qualified = metric("qualified_ecs", "Qualified ECs", measured.get("qualified_ecs"),
                       required.get("qualified_ecs", 2), "", f">= {required.get('qualified_ecs', 2)} EC" + ("s" if required.get("qualified_ecs", 2) != 1 else ""),
                       "An EC is qualified when it is strong and its USR passes (Stage A: 1 qualified EC passes, owner 2026-10-26); from Stage B its PVR must pass too.")
    usr_metric = metric("usr", "USR", usr, required.get("usr", 30.0), "%",
                        f">= {required.get('usr', 30):g}%", "Reach-weighted organic-US reach.",
                        usr_num, usr_den)
    pvr_metric = metric("pvr", "PVR", pvr, required.get("pvr", 2.5), "%",
                        f">= {required.get('pvr', 2.5):g}%", "Profile visits / accounts reached.",
                        pvr_num, pvr_den)
    if stage in {"stage_a", "usr_repair"}:   # v180 (owner 2026-10-26): recorded and shown, never a Stage A gate
        pvr_metric.update({"label": "PVR (evidence)", "target": None, "target_label": "evidence · Stage B KPI",
                           "detail": "Profile visits / accounts reached. Not a Stage A KPI: PVR (2.5%) applies from Stage B."})

    gate_label = {
        "account_qualification": "Qualification gate", "stage_a": "Stage A gate",
        "stage_b": "Stage B guardrails", "c1": "C1 treatment gate", "c2": "C2 Format gate",
        "usr_repair": "USR repair gate",
        "pvr_repair": "PVR repair gate", "production": "Production protection",
    }.get(stage, "Gate score")

    if stage == "account_qualification":
        # The declared target travels with the read; otherwise the owner policy (30% since 2026-10-13; playbook 40%).
        q_target = float(required.get("usr") or _q_target())
        usr_metric.update({"label": "Organic USR", "target": q_target,
                           "target_label": f">= {q_target:g}%",
                           "progress_pct": min(100.0, max(0.0, float(usr or 0) / q_target * 100.0)),
                           "detail": "Qualification baseline only. PVR, uplift and strong-EC counts are not required."})
        metrics = [usr_metric]
    elif stage in {"stage_a", "stage_b", "usr_repair", "pvr_repair"}:
        metrics = [attention, qualified, usr_metric, pvr_metric]
    elif stage == "c1":
        uplift = measured.get("primary_uplift_pct")
        guardrails = measured.get("guardrails_pass")
        metrics = [
            metric("primary_uplift", "Matched uplift", uplift,
                   required.get("primary_uplift", 20.0), "%", ">= 20%"),
            usr_metric, pvr_metric,
            metric("guardrails", "Guardrails", guardrails, True, "", "Attention + validity",
                   "Same story, one treatment axis, USR >=30%, PVR >=2.5% and attention/validity intact."),
        ]
    elif stage == "c2":
        f1 = measured.get("f1_median_kpi", raw.get("f1_median_kpi", raw.get("control_median")))
        f2 = measured.get("f2_median_kpi", raw.get("f2_median_kpi", raw.get("challenger_median")))
        format_pass = None if f1 is None or f2 is None else float(f2) >= float(f1)
        metrics = [
            metric("format_median", "F2 vs F1", f2, None, "", f">= {f1:g}" if _num(f1) is not None else ">= F1 median",
                   "Matched stories; only the Format changes.", passed=format_pass),
            qualified, usr_metric, pvr_metric, attention,
        ]
    elif stage == "production":
        protected = bool(decision.get("protected_production") or campaign.get("protected_production"))
        metrics = [metric("protected", "Winner lock", protected, True, "", "Protected",
                          "Produce fresh ECs under the Stage A-passing recipe; repair downstream failures downstream.")]
    else:
        metrics = [attention, qualified, usr_metric, pvr_metric]

    failed = decision.get("first_failed_kpi")
    if failed:
        bottleneck = {"label": str(failed).replace("_", " ").title(), "detail": decision.get("reason")}
    elif gate_status == "WAIT":
        bottleneck = {"label": "Sample maturity", "detail": ", ".join(decision.get("missing") or []) or decision.get("reason")}
    elif gate_status == "UNSCORED":
        bottleneck = {"label": "Missing evidence", "detail": ", ".join(decision.get("missing") or []) or decision.get("reason")}
    elif gate_status == "INVALID":
        bottleneck = {"label": "Test validity", "detail": decision.get("reason")}
    else:
        bottleneck = None
    return {
        "kind": "reel", "stage": stage, "gate_label": gate_label, "scored": scored,
        "first_failed_kpi": failed, "bottleneck": bottleneck,
        "sample": {
            "reels": measured.get("reels", sample.get("reels", sample.get("reel_count"))),
            "reels_required": required.get("reels"),
            "combined_reach": measured.get("combined_reach", sample.get("combined_reach", raw.get("combined_reach"))),
            "combined_reach_required": required.get("combined_reach"),
            "matched_pairs": sample.get("matched_pairs"),
            "matched_pairs_required": required.get("matched_pairs"),
            "equal_age_complete": sample.get("equal_age_complete", sample.get("equal_age")),
            "sample_complete": sample.get("sample_complete", sample.get("complete")),
            "rv_rows": len(rows) if rows else None,
        },
        "metrics": metrics,
        "repair_budget": decision.get("repair_budget") or {},
    }

def _macro_for(campaign: dict | None, state: dict) -> tuple[int, str]:
    if not all(state.get(k) for k in ("active_icp", "active_position", "active_brand_core")):
        return 2, "ICP, Position, Brand Core & Reel Intelligence"
    if not campaign:
        return 3, "Account Qualification"
    if campaign.get("evidence_domain") == "funnel":
        step = ((campaign.get("funnel_scope") or {}).get("changed_step") or
                campaign.get("primary_metric"))
        return FUNNEL_MACROS.get(str(step), (7, "Funnel Test"))
    return MACROS.get(str(campaign.get("ofm_stage") or ""), (3, "Account Qualification"))


def _account_auth(profile_id: str) -> dict:
    """Summarize persisted source-login failures for one account's drill-down."""
    sources = []
    try:
        cache = S.get_my_reels(profile_id) or {}
        affected = sum(1 for reel in (cache.get("reels") or [])
                       if (reel.get("instagram_insights") or {}).get("status") == "LOGIN_REQUIRED")
        if affected:
            sources.append({"source": "instagram", "label": "Instagram Insights",
                            "status": "LOGIN_REQUIRED", "affected_reels": affected,
                            "reason": "Log into Instagram in the account's mapped AdsPower profile, then retry those Reels."})
    except Exception:
        pass
    try:
        stored = S.get_funnel(profile_id) or {}
        for key, label in (("oopsie", "Oopsie"), ("stacked", "Stacked")):
            record = (stored.get("by_source") or {}).get(key) or {}
            if str(record.get("status") or "").upper() == "LOGIN_REQUIRED":
                sources.append({"source": key, "label": label, "status": "LOGIN_REQUIRED",
                                "reason": record.get("reason") or f"Log into {label} in its shared AdsPower profile."})
    except Exception:
        pass
    return {"login_required": bool(sources), "sources": sources}


def _portfolio_actions(accounts: list[dict], campaigns: list[dict]) -> list[dict]:
    """Return a compact, deterministic work queue across every account and test lane."""
    items: list[dict] = []
    for account in accounts:
        account_id = account.get("id")
        label = account.get("label") or account_id
        auth = account.get("auth") or {}
        if auth.get("login_required"):
            sources = ", ".join(row.get("label") or row.get("source") or "source"
                                for row in (auth.get("sources") or []))
            items.append({"priority": 1, "kind": "relogin", "account_id": account_id,
                          "account": label, "label": "Relogin required",
                          "detail": sources or "A metric source session expired.",
                          "action": "RELOGIN", "action_kind": "accounts"})
        if not account.get("test_id"):
            items.append({"priority": 0, "kind": "qualification", "account_id": account_id,
                          "account": label, "label": "Create qualification test",
                          "detail": "Lock one Cluster x Format and declare the Test design's Reel window.",
                          "action": "CREATE_TEST", "action_kind": "create_test"})
            continue
        gate = str(account.get("status") or "UNSCORED").upper()
        action = str(account.get("next_action") or "REVIEW_TEST")
        progress = account.get("progress") or {}
        assigned, target = int(progress.get("assigned") or 0), int(progress.get("target") or 0)
        if gate in {"PASS", "BELOW_TARGET", "INVALID", "OWNER_REVIEW_REQUIRED"}:
            items.append({"priority": 2, "kind": "decision", "account_id": account_id,
                          "account": label, "label": "Decision ready",
                          "detail": f"{account.get('test_name') or account.get('test_id')} · {gate}",
                          "action": action, "action_kind": "open_test",
                          "test_id": account.get("test_id")})
        elif gate == "WAIT" and action == "FINISH_DECLARED_SAMPLE" and target > assigned:
            missing = target - assigned
            items.append({"priority": 3, "kind": "sample", "account_id": account_id,
                          "account": label, "label": f"Publish {missing} more Reel{'s' if missing != 1 else ''}",
                          "detail": f"{assigned}/{target} in {account.get('test_name') or account.get('test_id')}",
                          "action": action, "action_kind": "production",
                          "test_id": account.get("test_id")})
        elif gate in {"UNSCORED", "INVALID"}:
            items.append({"priority": 2, "kind": "evidence", "account_id": account_id,
                          "account": label, "label": "Fix test evidence",
                          "detail": (account.get("gate") or {}).get("reason") or gate,
                          "action": action, "action_kind": "open_test",
                          "test_id": account.get("test_id")})
        elif gate in {"WAIT", "MATURING"}:
            items.append({"priority": 5, "kind": "read", "account_id": account_id,
                          "account": label, "label": "Await equal-age read",
                          "detail": f"Final read {account.get('final_read_at') or 'pending'}",
                          "action": action, "action_kind": "open_test",
                          "test_id": account.get("test_id")})
        factory = account.get("factory") or {}
        weekly = factory.get("weekly") or {}
        deficit = max(0, int(weekly.get("reel_target") or 0) - int(weekly.get("reels") or 0))
        if factory.get("available") and deficit:
            items.append({"priority": 4, "kind": "factory", "account_id": account_id,
                          "account": label, "label": f"Produce {deficit} weekly Reel{'s' if deficit != 1 else ''}",
                          "detail": f"EC Factory · {weekly.get('reels') or 0}/{weekly.get('reel_target') or 0}",
                          "action": "PRODUCE_FRESH_ECS", "action_kind": "production"})
    # Independent funnel tests never replace the account's content stage, but mature funnel
    # decisions still enter the same portfolio work queue.
    main_ids = {str(account.get("test_id") or "") for account in accounts}
    for campaign in campaigns:
        if campaign.get("evidence_domain") != "funnel" or str(campaign.get("id") or "") in main_ids:
            continue
        decision = F.evaluate_campaign(campaign)
        gate = str(decision.get("gate_status") or "UNSCORED").upper()
        if gate not in {"PASS", "BELOW_TARGET", "INVALID", "OWNER_REVIEW_REQUIRED"}:
            continue
        ids = _profile_ids(campaign)
        items.append({"priority": 2, "kind": "funnel_decision",
                      "account_id": ids[0] if ids else None,
                      "account": f"{len(ids)} account{'s' if len(ids) != 1 else ''}",
                      "label": "Funnel decision ready",
                      "detail": f"{campaign.get('name') or campaign.get('id')} · {gate}",
                      "action": decision.get("next_action") or "REVIEW_TEST",
                      "action_kind": "open_test", "test_id": campaign.get("id")})
    items.sort(key=lambda row: (row.get("priority", 99), str(row.get("account") or ""),
                                str(row.get("test_id") or "")))
    return items


def _primary_message(state: dict, accounts: list[dict], actions: list[dict]) -> dict:
    if not all(state.get(k) for k in ("active_icp", "active_position", "active_brand_core")):
        return {
            "status": "SETUP INCOMPLETE",
            "headline": "Complete the creative foundation",
            "explanation": "ICP, Position and Brand Core must be active before a controlled Reel test starts.",
            "next_action": "Complete and activate the missing foundation records.",
            "action_kind": "research",
        }
    if not accounts:
        return {
            "status": "SETUP NEEDED", "headline": "Add the first account",
            "explanation": "Portfolio Control will build the work queue after an account exists.",
            "next_action": "Add an account and connect its metric sources.",
            "action_kind": "accounts",
        }
    if not actions:
        return {
            "status": "ON TRACK", "headline": "No portfolio action is blocked",
            "explanation": f"All {len(accounts)} accounts are either on plan or waiting for valid evidence.",
            "next_action": "Review account details or prepare the next weekly content batch.",
            "action_kind": "accounts",
        }
    first = actions[0]
    same_kind = [row for row in actions if row.get("kind") == first.get("kind")]
    if first.get("kind") == "qualification":
        return {
            "status": "SETUP NEEDED",
            "headline": "Run account qualification tests",
            "explanation": f"{len(same_kind)} account{'s' if len(same_kind) != 1 else ''} need a declared qualification Test ID.",
            "next_action": "Start with " + ", ".join(str(row.get("account")) for row in same_kind[:3]) + ".",
            "action_kind": "create_test",
        }
    return {
        "status": str(first.get("label") or "ACTION NEEDED").upper(),
        "headline": first.get("label"),
        "explanation": (f"{len(same_kind)} portfolio item{'s' if len(same_kind) != 1 else ''} need this action. "
                        f"First: {first.get('account')} · {first.get('detail')}"),
        "next_action": str(first.get("action") or "REVIEW").replace("_", " ").title(),
        "action_kind": first.get("action_kind") or "accounts",
        "test_id": first.get("test_id"),
    }


def _campaign_summary(campaign: dict, decision: dict) -> dict:
    assigned = _assigned(campaign)
    target = int(campaign.get("target_reel_count") or F.TD.reels(campaign))
    return {
        "id": campaign.get("id"),
        "name": campaign.get("name") or campaign.get("id"),
        "kind": ("funnel" if campaign.get("evidence_domain") == "funnel" else
                 "carousel" if campaign.get("evidence_domain") == "carousel" else "content"),
        "stage": decision.get("stage") or campaign.get("ofm_stage"),
        "cluster_id": _value_id(campaign.get("strategy_cluster")),
        "cluster": _label(campaign.get("strategy_cluster")),
        "format": _label(campaign.get("format")),
        "status": decision.get("gate_status") or "UNSCORED",
        "evidence_result": decision.get("evidence_result"),
        "next_action": decision.get("next_action") or "REVIEW_TEST",
        "first_failed_kpi": decision.get("first_failed_kpi"),
        "assigned": assigned,
        "target": target,
        "final_read_at": campaign.get("final_read_at") or campaign.get("end"),
    }


def _row_metric(row: dict, *keys: str) -> float | None:
    nested = row.get("metrics") or {}
    for key in keys:
        value = row.get(key)
        if value is None:
            value = nested.get(key)
        number = _num(value)
        if number is not None:
            return number
    return None


def _cycle_summary(campaign: dict, decision: dict) -> dict | None:
    """Summarize one completed equal-age Production cycle without inventing metrics."""
    payload = F.iterative_campaign_payload(campaign)
    sample = payload.get("sample") or {}
    if sample.get("equal_age_complete", sample.get("equal_age")) is not True:
        return None
    raw = payload.get("metrics") or {}
    measured = decision.get("measurements") or {}
    rows = raw.get("reel_variants") or raw.get("rv_metrics") or []
    views = [_num(row.get("views")) for row in rows]
    views = [value for value in views if value is not None]
    usr_num = measured.get("usr_numerator", raw.get("usr_numerator", raw.get("organic_us_reach")))
    usr_den = measured.get("usr_denominator", raw.get("usr_denominator", raw.get("total_reach")))
    pvr_num = measured.get("pvr_numerator", raw.get("pvr_numerator", raw.get("profile_visits")))
    pvr_den = measured.get("pvr_denominator", raw.get("pvr_denominator", raw.get("reach", raw.get("combined_reach"))))
    usr = measured.get("usr") if measured.get("usr") is not None else _ratio(usr_num, usr_den)
    pvr = measured.get("pvr") if measured.get("pvr") is not None else _ratio(pvr_num, pvr_den)
    qualified = measured.get("qualified_ecs", raw.get("qualified_ecs"))
    ec_ids = {str(row.get("execution_concept_id") or "").strip() for row in rows
              if str(row.get("execution_concept_id") or "").strip()}
    miss = None
    if usr is not None and pvr is not None and qualified is not None:
        miss = bool(float(usr) < 30.0 or float(pvr) < 2.5 or int(qualified) < 2)
    return {
        "test_id": campaign.get("id"),
        "read_at": campaign.get("final_read_at") or campaign.get("end") or campaign.get("updated"),
        "reels": sample.get("reels", sample.get("reel_count", len(rows) or None)),
        "ec_count": len(ec_ids) or None,
        "ecs_passed": qualified,
        "views": views,
        "median_views": round(median(views), 2) if views else None,
        "average_views": round(mean(views), 2) if views else None,
        "usr": usr,
        "usr_numerator": _num(usr_num), "usr_denominator": _num(usr_den),
        "pvr": pvr,
        "pvr_numerator": _num(pvr_num), "pvr_denominator": _num(pvr_den),
        "miss": miss,
        "gate_status": decision.get("gate_status"),
        "first_failed_kpi": decision.get("first_failed_kpi"),
    }


def _weekly_cluster_output(profile_id: str, test_ids: set[str], cluster_id: str,
                           cached_reels: list[dict]) -> dict:
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    cached = {RL.canonical_url(row.get("url")): row for row in cached_reels}
    records = []
    earliest_by_ec: dict[str, date] = {}
    for lineage in RL.records(profile_id=profile_id):
        if str(lineage.get("test_id") or "") not in test_ids:
            continue
        if _value_id(lineage.get("strategy_cluster_id")) != cluster_id:
            continue
        reel = cached.get(RL.canonical_url(lineage.get("reel_url"))) or {}
        published = _iso_day(lineage.get("published_at") or reel.get("published_at"))
        ec_id = str(lineage.get("execution_concept_id") or "").strip()
        if ec_id and published is not None:
            earliest_by_ec[ec_id] = min(earliest_by_ec.get(ec_id, published), published)
        if published is None or not (week_start <= published <= today):
            continue
        records.append((lineage, reel))
    ec_ids = {str(lineage.get("execution_concept_id") or "").strip()
              for lineage, _ in records if str(lineage.get("execution_concept_id") or "").strip()}
    fresh_ecs = {ec_id for ec_id in ec_ids if earliest_by_ec.get(ec_id, week_start) >= week_start}
    return {
        "week_start": week_start.isoformat(),
        "reels": len(records),
        "fresh_ecs": len(fresh_ecs),
        "variant_reels": max(0, len(records) - len(fresh_ecs)),
        "lineage_gaps": 0,
    }


def _weekly_account_output(profile_id: str, test_ids: set[str], cached_reels: list[dict]) -> dict:
    """Count this account's published weekly output, including visible lineage gaps."""
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    lineages = list(RL.records(profile_id=profile_id))
    by_url = {RL.canonical_url(row.get("reel_url")): row for row in lineages
              if RL.canonical_url(row.get("reel_url"))}
    cached = {RL.canonical_url(row.get("url")): row for row in cached_reels
              if RL.canonical_url(row.get("url"))}
    earliest_by_ec: dict[str, date] = {}
    for lineage in lineages:
        ec_id = str(lineage.get("execution_concept_id") or "").strip()
        reel = cached.get(RL.canonical_url(lineage.get("reel_url"))) or {}
        published = _iso_day(lineage.get("published_at") or reel.get("published_at"))
        if ec_id and published is not None:
            earliest_by_ec[ec_id] = min(earliest_by_ec.get(ec_id, published), published)

    current: list[tuple[dict, dict]] = []
    urls = set(by_url) | set(cached)
    for url in urls:
        lineage, reel = by_url.get(url) or {}, cached.get(url) or {}
        published = _iso_day(lineage.get("published_at") or reel.get("published_at"))
        if published is not None and week_start <= published <= today:
            current.append((lineage, reel))
    # Some lineage records have no canonical URL; keep them visible rather than silently dropping output.
    for lineage in lineages:
        if RL.canonical_url(lineage.get("reel_url")):
            continue
        published = _iso_day(lineage.get("published_at"))
        if published is not None and week_start <= published <= today:
            current.append((lineage, {}))

    classified = []
    gaps = 0
    for lineage, _ in current:
        test_id = str(lineage.get("test_id") or "")
        ec_id = str(lineage.get("execution_concept_id") or "").strip()
        if not lineage or test_id not in test_ids or not ec_id:
            gaps += 1
            continue
        classified.append(ec_id)
    fresh_ecs = {ec_id for ec_id in classified if earliest_by_ec.get(ec_id, week_start) >= week_start}
    return {
        "week_start": week_start.isoformat(), "reels": len(current),
        "fresh_ecs": len(fresh_ecs),
        "variant_reels": max(0, len(classified) - len(fresh_ecs)),
        "lineage_gaps": gaps,
    }


def _factory_view(profile_id: str, related: list[dict], *, stage: str | None = None,
                  reel_target: int = 0) -> dict:
    """Build the persistent EC Factory lane beside independent test lanes."""
    plan = PF.get_plan(profile_id)
    cached_reels = (S.get_my_reels(profile_id) or {}).get("reels") or []
    evaluated = [(campaign, F.evaluate_campaign(campaign)) for campaign in related]
    production: dict[str, dict] = {}
    for campaign, decision in evaluated:
        if str(campaign.get("ofm_stage") or "") != "production":
            continue
        if not bool(campaign.get("protected_production") or decision.get("protected_production")):
            continue
        cluster_id = _value_id(campaign.get("strategy_cluster"))
        if not cluster_id:
            continue
        item = production.setdefault(cluster_id, {
            "id": cluster_id,
            "label": _label(campaign.get("strategy_cluster")) or cluster_id,
            "format": _label(campaign.get("format")),
            "campaigns": [], "decisions": [],
        })
        item["campaigns"].append(campaign)
        item["decisions"].append(decision)

    allocation_by_id = {str(row.get("cluster_id")): row
                        for row in (plan.get("cluster_allocations") or [])}
    cluster_cards = []
    all_latest_views: list[float] = []
    usr_pairs: list[tuple[float, float]] = []
    pvr_pairs: list[tuple[float, float]] = []
    completed_ecs = passed_ecs = 0
    for cluster_id, item in production.items():
        pairs = sorted(zip(item["campaigns"], item["decisions"]),
                       key=lambda pair: pair[0].get("updated") or pair[0].get("created") or "")
        cycles = [cycle for campaign, decision in pairs
                  if (cycle := _cycle_summary(campaign, decision)) is not None]
        latest = cycles[-1] if cycles else None
        previous = cycles[-2] if len(cycles) > 1 else None
        if latest:
            all_latest_views.extend(latest.get("views") or [])
            if latest.get("usr_numerator") is not None and latest.get("usr_denominator"):
                usr_pairs.append((latest["usr_numerator"], latest["usr_denominator"]))
            if latest.get("pvr_numerator") is not None and latest.get("pvr_denominator"):
                pvr_pairs.append((latest["pvr_numerator"], latest["pvr_denominator"]))
            completed_ecs += int(latest.get("ec_count") or 0)
            passed_ecs += int(latest.get("ecs_passed") or 0)
        recent_misses = [cycle.get("miss") for cycle in cycles[-2:] if cycle.get("miss") is not None]
        repairs = [campaign for campaign, repair_decision in evaluated
                   if _value_id(campaign.get("strategy_cluster")) == cluster_id and
                   campaign.get("ofm_stage") in {"usr_repair", "pvr_repair"} and
                   str(repair_decision.get("gate_status") or "").upper() in
                   {"WAIT", "UNSCORED", "INVALID", "MATURING"}]
        view_delta = None
        if latest and previous and previous.get("median_views") not in (None, 0):
            view_delta = round((latest["median_views"] - previous["median_views"]) /
                               previous["median_views"] * 100, 2)
        if repairs:
            health = "repairing"
        elif len(recent_misses) == 2 and all(recent_misses):
            health = "declining"
        elif recent_misses and recent_misses[-1] is True:
            health = "watch"
        elif view_delta is not None and view_delta <= -20:
            health = "watch"
        elif latest:
            health = "healthy"
        else:
            health = "awaiting_read"
        allocation = allocation_by_id.get(cluster_id) or {}
        campaigns = item["campaigns"]
        weekly = _weekly_cluster_output(profile_id,
                                         {str(c.get("id")) for c in campaigns},
                                         cluster_id, cached_reels)
        cluster_cards.append({
            "id": cluster_id, "label": item["label"], "format": item["format"],
            "protected": True, "health": health,
            "weekly_target": int(allocation.get("weekly_reels") or 0),
            "requested_state": allocation.get("requested_state") or "active",
            "note": allocation.get("note") or "", "weekly": weekly,
            "performance": latest, "previous_performance": previous,
            "view_trend_pct": view_delta,
            "test_ids": [campaign.get("id") for campaign in campaigns],
        })
    cluster_cards.sort(key=lambda row: row.get("label") or row.get("id"))

    # A completed Stage-B PASS unlocks the operator's factory planning surface.
    # Merely declaring a Stage-B label cannot bypass the earlier gates. Until a
    # protected Production row exists, show the latest mature B_PASS cycle.
    stage_b_ready = False
    if not all_latest_views:
        latest_stage_b: dict[str, tuple[dict, dict]] = {}
        for campaign, decision in evaluated:
            if str(campaign.get("ofm_stage") or "") != "stage_b":
                continue
            if (str(decision.get("gate_status") or "").upper() != "PASS" or
                    str(decision.get("evidence_result") or "").upper() != "B_PASS"):
                continue
            stage_b_ready = True
            cluster_id = _value_id(campaign.get("strategy_cluster")) or str(campaign.get("id"))
            previous = latest_stage_b.get(cluster_id)
            stamp = str(campaign.get("updated") or campaign.get("created") or "")
            if previous is None or stamp >= str(previous[0].get("updated") or previous[0].get("created") or ""):
                latest_stage_b[cluster_id] = (campaign, decision)
        for campaign, decision in latest_stage_b.values():
            cycle = _cycle_summary(campaign, decision)
            if not cycle:
                continue
            all_latest_views.extend(cycle.get("views") or [])
            if cycle.get("usr_numerator") is not None and cycle.get("usr_denominator"):
                usr_pairs.append((cycle["usr_numerator"], cycle["usr_denominator"]))
            if cycle.get("pvr_numerator") is not None and cycle.get("pvr_denominator"):
                pvr_pairs.append((cycle["pvr_numerator"], cycle["pvr_denominator"]))
            completed_ecs += int(cycle.get("ec_count") or 0)
            passed_ecs += int(cycle.get("ecs_passed") or 0)

    content_tests = []
    funnel_tests = []
    for campaign, decision in evaluated:
        if str(campaign.get("ofm_stage") or "") == "production":
            continue
        summary = _campaign_summary(campaign, decision)
        if summary["kind"] == "funnel":
            funnel_tests.append(summary)
        elif summary["kind"] == "content":
            content_tests.append(summary)
    order = lambda row: str(next((c.get("updated") or c.get("created") or ""
                                  for c in related if c.get("id") == row.get("id")), ""))
    content_tests.sort(key=order, reverse=True)
    funnel_tests.sort(key=order, reverse=True)

    production_ids = set(production)
    challenger_ids = {row["cluster_id"] for row in content_tests if row.get("cluster_id")}
    active_slot_ids = production_ids | challenger_ids
    if any(row.get("health") == "declining" for row in cluster_cards):
        health = "declining"
    elif any(row.get("health") == "repairing" for row in cluster_cards):
        health = "repairing"
    elif any(row.get("health") == "watch" for row in cluster_cards):
        health = "watch"
    elif cluster_cards:
        health = "healthy" if all(row.get("health") == "healthy" for row in cluster_cards) else "awaiting_read"
    else:
        health = "setup"
    content_test_ids = {str(campaign.get("id")) for campaign in related
                        if (campaign.get("evidence_domain") or "reel") == "reel"}
    weekly = _weekly_account_output(profile_id, content_test_ids, cached_reels)
    weekly.update({
        "reel_target": int(plan.get("weekly_reel_target") or 0),
        "fresh_ec_target": int(plan.get("fresh_ec_target") or 0),
        "variant_reel_target": int(plan.get("variant_reel_target") or 0),
    })
    usr_num, usr_den = sum((p[0] for p in usr_pairs), 0.0), sum((p[1] for p in usr_pairs), 0.0)
    pvr_num, pvr_den = sum((p[0] for p in pvr_pairs), 0.0), sum((p[1] for p in pvr_pairs), 0.0)
    aggregate = {
        "median_views": round(median(all_latest_views), 2) if all_latest_views else None,
        "average_views": round(mean(all_latest_views), 2) if all_latest_views else None,
        "usr": round(usr_num / usr_den * 100, 4) if usr_den else None,
        "usr_numerator": usr_num if usr_den else None, "usr_denominator": usr_den or None,
        "pvr": round(pvr_num / pvr_den * 100, 4) if pvr_den else None,
        "pvr_numerator": pvr_num if pvr_den else None, "pvr_denominator": pvr_den or None,
        "ecs_passed": passed_ecs or None, "ecs_completed": completed_ecs or None,
        "ec_pass_rate": (round(passed_ecs / completed_ecs * 100, 2) if completed_ecs else None),
    }
    # Preserve a previously unlocked plan only while its evidence still exists.
    # A saved UI flag is capacity configuration, never proof of a stage result.
    if not stage_b_ready:
        stage_b_ready = any(
            str(campaign.get("ofm_stage") or "") == "stage_b" and
            str(decision.get("gate_status") or "").upper() == "PASS" and
            str(decision.get("evidence_result") or "").upper() == "B_PASS"
            for campaign, decision in evaluated
        )
    available = bool(cluster_cards or stage_b_ready)
    rule_stage = "production" if cluster_cards else stage
    content_rule = PF.content_rule(
        rule_stage,
        reel_target=reel_target or int(plan.get("weekly_reel_target") or 0),
        fresh_ec_target=int(plan.get("fresh_ec_target") or 0),
    )
    return {
        "available": available, "enabled": bool(plan.get("enabled")),
        "mode": "ec_factory" if cluster_cards else ("ready_to_configure" if available else "locked"),
        "health": health, "plan": plan, "weekly": weekly, "aggregate": aggregate,
        "content_rule": content_rule,
        "clusters": cluster_cards, "production_cluster_count": len(production_ids),
        "content_slot_count": len(active_slot_ids), "content_slot_limit": 3,
        "content_slots_free": max(0, 3 - len(active_slot_ids)),
        "content_tests": content_tests, "funnel_tests": funnel_tests,
        "editable_fields": ["weekly_reel_target", "fresh_ec_target", "variant_reel_target",
                            "read_age_days", "notes", "cluster_allocations"],
        "protected_fields": ["measured_metrics", "test_results", "test_ids",
                             "protected_production", "stage_transitions"],
    }


def _current_content_campaign(rows):
    choices = rows
    if F.OW.enabled():
        live = [c for c in rows if not c.get("failed") and c.get("active") is not False]
        if live:
            choices = live
    non_production = [c for c in choices if c.get("ofm_stage") != "production"]
    return non_production[0] if non_production else (choices[0] if choices else None)


def _account_rows(campaigns: list[dict]) -> list[dict]:
    rows = []
    mappings = {str(row.get("profile_id") or ""): row
                for row in (F.account_source_mappings().get("profiles") or [])}
    for profile in F.profiles():
        pid = str(profile.get("id") or "")
        related = [c for c in campaigns if F.is_deterministic_campaign(c)
                   and pid in _profile_ids(c) and not c.get("archived")]
        related.sort(key=lambda c: c.get("updated") or c.get("created") or "", reverse=True)
        content_related = [c for c in related if (c.get("evidence_domain") or "reel") == "reel"]
        carousel_related = [c for c in related if c.get("evidence_domain") == "carousel"]
        current = _current_content_campaign(content_related)
        carousel_current = carousel_related[0] if carousel_related else None
        carousel_decision = F.evaluate_campaign(carousel_current) if carousel_current else {}
        view = F.campaign_view(current["id"]) if current else None
        decision = (view or {}).get("iterative") or {}
        assigned = _assigned(current) if current else 0
        target = int((current or {}).get("target_reel_count") or F.TD.reels(current)) if current else 0
        funnel = F.profile_funnel(pid)
        bottleneck = funnel.get("bottleneck") or {}
        scoreboard = _test_scoreboard(current, decision, funnel)
        mapping = mappings.get(pid) or {}
        if current:
            gate = {
                "status": decision.get("gate_status") or "UNSCORED",
                "evidence_result": decision.get("evidence_result"),
                "next_action": decision.get("next_action") or "REVIEW_TEST",
                "reason": decision.get("reason") or "Review the declared test evidence.",
                "missing": decision.get("missing") or [],
                "required": decision.get("required") or {},
                "measurements": decision.get("measurements") or {},
            }
        else:
            gate = {
                "status": "SETUP",
                "evidence_result": None,
                "next_action": "CREATE_TEST",
                "reason": "This account has no declared deterministic Test ID.",
                "missing": ["Test ID", "Strategy Cluster x Format",
                            "declared Test-design sample and equal-age read"],
                "required": {"reels": F.TD.get()["stages"]["account_qualification"]["reels"]},
                "measurements": {},
            }
        account_stage = decision.get("stage") or (current or {}).get("ofm_stage")
        # Test creation inherits the account's content-gate stage. A brand-new
        # account always begins at Account Qualification.
        master_stage = account_stage or "account_qualification"
        factory = _factory_view(pid, related, stage=account_stage, reel_target=target)
        carousel_measurements = carousel_decision.get("measurements") or {}
        carousel_sample = (carousel_current or {}).get("ofm_sample") or {}
        carousel_metrics = []
        for key, label, target_value, unit in (
                ("attention_ratio", "Attention", 1.5, "x"),
                ("usr", "USR", 30.0, "%"),
                ("pvr", "PVR", 2.5, "%")):
            value = carousel_measurements.get(key)
            carousel_metrics.append({"key": key, "label": label, "value": value,
                                     "target": target_value, "unit": unit,
                                     "scored": value is not None,
                                     "passed": None if value is None else float(value) >= target_value})
        carousel_lane = {
            "test_id": (carousel_current or {}).get("id"),
            "test_name": (carousel_current or {}).get("name"),
            "stage": carousel_decision.get("stage") or (carousel_current or {}).get("ofm_stage") or "baseline",
            "status": carousel_decision.get("gate_status") if carousel_current else "SETUP",
            "next_action": (carousel_decision.get("next_action") or "CREATE_CAROUSEL_TEST")
                           if carousel_current else "CREATE_CAROUSEL_TEST",
            "reason": carousel_decision.get("reason") if carousel_current else
                      "No declared carousel test. Reels may continue while this lane is set up.",
            "progress": {"assigned": _assigned(carousel_current) if carousel_current else 0,
                         "target": int((carousel_current or {}).get("target_reel_count") or 9)},
            "cluster": _label((carousel_current or {}).get("strategy_cluster")),
            "format": _label((carousel_current or {}).get("format")) or "Carousel",
            "scoreboard": {
                "gate_label": "Carousel-only gate", "scored": bool(carousel_current and
                    str(carousel_decision.get("gate_status") or "") not in {"WAIT", "UNSCORED"}),
                "sample": {"reels": carousel_sample.get("posts", carousel_sample.get("reels", 0)),
                           "reels_required": 9,
                           "combined_reach": carousel_sample.get("combined_reach"),
                           "combined_reach_required": 3000,
                           "equal_age_complete": carousel_sample.get("equal_age_complete")},
                "metrics": carousel_metrics,
                "bottleneck": ({"label": carousel_decision.get("first_failed_kpi"),
                                "detail": carousel_decision.get("reason")}
                               if carousel_decision.get("first_failed_kpi") else None),
            },
            "reel_cluster_pass_eligible": False,
        }
        rows.append({
            "id": pid,
            **({"qualification_failure": profile.get("qualification_failure"), "qualification_decision": profile.get("qualification_decision")} if F.OW.enabled() else {}),
            "label": profile.get("label") or pid,
            "platform": profile.get("platform"),
            "fresh_setup_summary": F.fresh_setup_summary(pid),
            "role": (current or {}).get("account_role") or "unassigned",
            "test_id": (current or {}).get("id"),
            "test_name": (current or {}).get("name"),
            "stage": account_stage,
            "master_stage": master_stage,
            "cluster": _label((current or {}).get("strategy_cluster")),
            "format": _label((current or {}).get("format")),
            "progress": {"assigned": assigned, "target": target},
            "status": decision.get("gate_status") if current else "SETUP",
            "next_action": (decision.get("next_action") or "CREATE_TEST") if current else "CREATE_TEST",
            "final_read_at": (current or {}).get("final_read_at") or (current or {}).get("end"),
            "funnel_bottleneck": bottleneck.get("label") or bottleneck.get("key"),
            "gate": gate,
            "scoreboard": scoreboard,
            "funnel": {
                "steps": [{k: step.get(k) for k in
                           ("key", "label", "value", "pct", "pct_name", "kpi",
                            "kpi_kind", "kpi_ratio", "kpi_status", "is_bottleneck")}
                          for step in (funnel.get("steps") or [])],
                "macro_cr": funnel.get("macro_cr"),
                "bottleneck": bottleneck,
                "updated": funnel.get("updated"),
                "universal": funnel.get("universal") or {},
            },
            "mapping": {
                "integrity": mapping.get("integrity") or {"ok": False, "issues": ["mapping unavailable"]},
                "oopsie_page_ids": mapping.get("oopsie_page_ids") or [],
                "bridge_pages": mapping.get("bridge_pages") or [],
                "stacked_link_ids": mapping.get("stacked_link_ids") or [],
                "destination_id": mapping.get("destination_id") or profile.get("destination_id") or "platform:shared",
                "destination_label": mapping.get("destination_label") or profile.get("destination_label") or "Shared Platform destination",
            },
            "auth": _account_auth(pid),
            "factory": factory,
            "carousel_lane": carousel_lane,
            "tests": factory.get("content_tests") or [],
            "funnel_tests": factory.get("funnel_tests") or [],
        })
    return rows


def _destinations(accounts: list[dict]) -> list[dict]:
    groups: dict[str, dict] = {}
    profiles = {str(p.get("id")): p for p in F.profiles()}
    for account in accounts:
        profile = profiles.get(account["id"]) or {}
        destination_id = str(profile.get("destination_id") or "platform:shared")
        group = groups.setdefault(destination_id, {
            "id": destination_id,
            "label": profile.get("destination_label") or "Shared Platform destination",
            "account_ids": [],
        })
        group["account_ids"].append(account["id"])
    for group in groups.values():
        group["accounts"] = len(group["account_ids"])
    return list(groups.values())


def build() -> dict:
    state = S.get_business_state()
    raw_campaigns = [c for c in S.get_campaigns()
                     if F.is_deterministic_campaign(c) and not c.get("archived")]
    accounts = _account_rows(raw_campaigns)
    accounts_without_test = sum(1 for row in accounts if not row.get("test_id"))
    actions = _portfolio_actions(accounts, raw_campaigns)
    stage_counts: dict[str, int] = {}
    for account in accounts:
        stage = str(account.get("stage") or "setup")
        stage_counts[stage] = stage_counts.get(stage, 0) + 1
    factory_count = sum(1 for row in accounts if (row.get("factory") or {}).get("available"))
    if factory_count:
        stage_counts["ec_factory"] = factory_count
    target = sum(int((row.get("factory") or {}).get("weekly", {}).get("reel_target") or 0)
                 for row in accounts)
    assigned = sum(int((row.get("factory") or {}).get("weekly", {}).get("reels") or 0)
                   for row in accounts)
    factory_accounts = sum(1 for row in accounts
                           if (row.get("factory") or {}).get("available"))
    production_clusters = sum(int((row.get("factory") or {}).get("production_cluster_count") or 0)
                              for row in accounts)
    live = 0
    ready = 0
    waiting = 0
    setup = 0
    reads = []
    for c in raw_campaigns:
        d = F.evaluate_campaign(c)
        gate = str(d.get("gate_status") or "").upper()
        if gate in {"PASS", "BELOW_TARGET", "INVALID"}:
            ready += 1
        elif gate in {"WAIT", "MATURING"}:
            waiting += 1
        elif gate in {"UNSCORED", ""}:
            setup += 1
        else:
            live += 1
        read = c.get("final_read_at") or c.get("end")
        read_day = _iso_day(read)
        if read and (read_day is None or read_day >= date.today() or gate in {"PASS", "BELOW_TARGET", "INVALID"}):
            reads.append({"test_id": c.get("id"), "name": c.get("name"),
                          "date": read, "status": gate,
                          "account_ids": _profile_ids(c)})
    reads.sort(key=lambda row: row.get("date") or "")
    primary = _primary_message(state, accounts, actions)
    return {
        "schema_version": "weekly-control.v1",
        "today": date.today().isoformat(),
        "macro": {"number": None, "name": "Portfolio Control"},
        "primary": primary,
        "summary": {
            "tests_live": live,
            "tests_waiting": waiting,
            "tests_setup": setup + accounts_without_test,
            "decisions_ready": ready,
            "content_assigned": assigned,
            "content_target": target,
            "content_missing": max(0, target - assigned),
            "factory_accounts": factory_accounts,
            "production_clusters": production_clusters,
            "content_tests": sum(1 for c in raw_campaigns
                                 if (c.get("evidence_domain") or "reel") == "reel"),
            "carousel_tests": sum(1 for c in raw_campaigns
                                  if c.get("evidence_domain") == "carousel"),
            "funnel_tests": sum(1 for c in raw_campaigns if c.get("evidence_domain") == "funnel"),
            "accounts": len(accounts),
        },
        "stage_counts": stage_counts,
        "priority_items": actions,
        "accounts": accounts,
        "destinations": _destinations(accounts),
        "upcoming_reads": reads[:5],
        "business_state": state,
    }


def _demo_metric(key: str, label: str, value: Any, target: Any = None, unit: str = "",
                 target_label: str | None = None, *, passed: bool | None = None,
                 numerator: Any = None, denominator: Any = None, detail: str = "") -> dict:
    """Build one explicitly fake metric for the read-only stage gallery."""
    if passed is None:
        if isinstance(value, bool) and isinstance(target, bool):
            passed = value is target
        elif _num(value) is not None and _num(target) is not None:
            passed = float(value) >= float(target)
    if isinstance(value, bool):
        progress = 100.0 if value else 0.0
    elif _num(value) is not None and _num(target) not in (None, 0):
        progress = min(100.0, max(0.0, float(value) / float(target) * 100.0))
    elif passed is True:
        progress = 100.0
    else:
        progress = 0.0
    return {
        "key": key, "label": label, "value": value, "target": target, "unit": unit,
        "target_label": target_label, "passed": passed, "progress_pct": round(progress, 2),
        "numerator": numerator, "denominator": denominator, "detail": detail, "scored": True,
    }


def _demo_funnel(multiplier: int = 1) -> dict:
    """Return coherent sample counts that make the weakest funnel step visible."""
    views = 120_000 * multiplier
    values = {
        "views": views,
        "profile_visits": int(views * 0.045),
        "link_clicks": int(views * 0.045 * 0.26),
        "card_clicks": int(views * 0.045 * 0.26 * 0.60),
        "fanvue_clicks": int(views * 0.045 * 0.26 * 0.60 * 0.85),
        "subs": int(views * 0.045 * 0.26 * 0.60 * 0.85 * 0.06),
    }
    steps = F.compute_steps(values, kpis=F.DEFAULT_STAGE_KPIS)
    bottleneck = next(({
        "key": step.get("key"), "label": step.get("label"), "pct": step.get("pct"),
        "pct_name": step.get("pct_name"), "kpi": step.get("kpi"),
    } for step in steps if step.get("is_bottleneck")), None)
    return {"steps": steps, "bottleneck": bottleneck, "macro_cr": None,
            "updated": "DEMO", "universal": {}}


def build_demo() -> dict:
    """Read-only gallery for reviewing every account-stage card with coherent fake data.

    Nothing here is written to state and none of these IDs can be used by the generation or
    measurement pipelines. The dashboard labels the entire payload as sample data.
    """
    attention_target = "1.5x · watch ≥60% · skip ≤40%"
    stages: list[dict] = []

    def add(*, slug: str, label: str, stage: str, status: str, next_action: str,
            metrics: list[dict], sample: dict | None = None, bottleneck: str | None = None,
            test_id: str | None = None, stage_display: str | None = None,
            repairs: dict | None = None, role: str = "Tester") -> None:
        sample = sample or {}
        if status == "SETUP":
            for row in metrics:
                row["scored"] = False
        target = (sample.get("reels_required") or sample.get("sample_required") or
                  ((sample.get("matched_pairs_required") or 0) * 2))
        assigned = (sample.get("reels") or sample.get("accounts") or
                    ((sample.get("matched_pairs") or 0) * 2))
        first_failed = bottleneck.upper().replace(" ", "_") if bottleneck else None
        scoreboard = {
            "kind": "setup" if status == "SETUP" else "reel",
            "stage": stage,
            "gate_label": label,
            "scored": status in {"PASS", "BELOW_TARGET", "OWNER_REVIEW_REQUIRED", "PROTECTED"},
            "first_failed_kpi": first_failed,
            "bottleneck": ({"label": bottleneck, "detail": "Sample explanation for layout review."}
                           if bottleneck else None),
            "sample": sample,
            "metrics": metrics,
            "repair_budget": repairs or {},
        }
        factory = {
            "available": False, "enabled": False, "mode": "locked", "health": "setup",
            "plan": {"weekly_reel_target": 0, "fresh_ec_target": 0,
                     "variant_reel_target": 0, "read_age_days": 7,
                     "cluster_allocations": [], "notes": ""},
            "weekly": {"reels": 0, "fresh_ecs": 0, "variant_reels": 0,
                       "reel_target": 0, "fresh_ec_target": 0, "variant_reel_target": 0},
            "aggregate": {}, "clusters": [], "production_cluster_count": 0,
            "content_slot_count": 1 if test_id else 0, "content_slot_limit": 3,
            "content_slots_free": 2 if test_id else 3,
            "content_tests": [], "funnel_tests": [],
        }
        if test_id and stage not in {"stage_b", "production"}:
            factory["content_tests"] = [{
                "id": test_id, "name": label, "kind": "content", "stage": stage,
                "cluster": "C5 · Direct Everyday Address", "format": "Talking head",
                "status": status, "next_action": next_action,
                "assigned": assigned or 0, "target": target or 0,
            }]
        if stage == "stage_b":
            factory.update({
                "available": True, "enabled": True, "mode": "ready_to_configure",
                "health": "setup", "content_slot_count": 1, "content_slots_free": 2,
                "plan": {"weekly_reel_target": 12, "fresh_ec_target": 6,
                         "variant_reel_target": 6, "read_age_days": 7,
                         "cluster_allocations": [], "notes": "Sample weekly capacity."},
                "weekly": {"reels": 4, "fresh_ecs": 2, "variant_reels": 2,
                           "reel_target": 12, "fresh_ec_target": 6, "variant_reel_target": 6},
                "content_tests": [{"id": test_id, "name": label, "kind": "content",
                                   "stage": stage, "cluster": "C5 · Direct Everyday Address",
                                   "format": "Talking head", "status": status,
                                   "next_action": next_action, "assigned": assigned or 0,
                                   "target": target or 0}],
            })
        elif stage == "production":
            performance = {"ec_count": 4, "ecs_passed": 3, "median_views": 18_400,
                           "average_views": 21_600, "usr": 37.2, "pvr": 3.1}
            factory.update({
                "available": True, "enabled": True, "mode": "ec_factory", "health": "healthy",
                "plan": {"weekly_reel_target": 12, "fresh_ec_target": 6,
                         "variant_reel_target": 6, "read_age_days": 7,
                         "cluster_allocations": [{"cluster_id": "C5", "weekly_reels": 6,
                                                  "requested_state": "active"}],
                         "notes": "Sample production plan."},
                "weekly": {"reels": 8, "fresh_ecs": 4, "variant_reels": 4,
                           "reel_target": 12, "fresh_ec_target": 6, "variant_reel_target": 6},
                "aggregate": {**performance, "ecs_completed": 4, "ec_pass_rate": 75.0},
                "clusters": [{"id": "C5", "label": "C5 · Direct Everyday Address",
                              "format": "Talking head", "protected": True, "health": "healthy",
                              "weekly_target": 6, "requested_state": "active", "note": "",
                              "weekly": {"reels": 5, "fresh_ecs": 3, "variant_reels": 2},
                              "performance": performance, "previous_performance": None,
                              "view_trend_pct": 12.0, "test_ids": [test_id]}],
                "production_cluster_count": 1, "content_slot_count": 2,
                "content_slots_free": 1,
                "content_tests": [{"id": "DEMO-CHALLENGER", "name": "C8 challenger cluster",
                                   "kind": "content", "stage": "stage_a",
                                   "cluster": "C8 · Playful Status Challenge", "format": "Skits",
                                   "status": "WAIT", "next_action": "FINISH_DECLARED_SAMPLE",
                                   "assigned": 6, "target": 9}],
                "funnel_tests": [{"id": "DEMO-FUNNEL", "name": "Oopsie profile CTA",
                                  "kind": "funnel", "stage": "funnel_path", "cluster": "",
                                  "format": "", "status": "WAIT",
                                  "next_action": "FINISH_DECLARED_SAMPLE",
                                  "assigned": 42, "target": 100}],
            })
        factory["content_rule"] = PF.content_rule(
            stage,
            reel_target=int((factory.get("weekly") or {}).get("reel_target") or target or 0),
            fresh_ec_target=int((factory.get("plan") or {}).get("fresh_ec_target") or 0),
        )
        stages.append({
            "id": f"demo_{slug}", "label": f"Preview — {stage_display or label}",
            "platform": "instagram", "role": role, "test_id": test_id,
            "test_name": label if test_id else "No active test", "stage": stage,
            "master_stage": stage,
            "stage_label": stage_display or label,
            "cluster": "C5 · Direct Everyday Address", "format": "Talking head",
            "progress": {"assigned": assigned or 0, "target": target or 0},
            "status": status, "next_action": next_action, "final_read_at": None,
            "funnel_bottleneck": None,
            "gate": {
                "status": status, "evidence_result": "DEMO", "next_action": next_action,
                "reason": "Sample data for reviewing the stage presentation.",
                "missing": [], "required": {}, "measurements": {},
            },
            "scoreboard": scoreboard, "funnel": _demo_funnel(len(stages) + 1),
            "mapping": {
                "integrity": {"ok": True, "issues": []}, "oopsie_page_ids": ["demo"],
                "stacked_link_ids": ["demo"], "destination_id": "demo:destination",
                "destination_label": "Sample shared destination",
            },
            "auth": {"login_required": False, "sources": []}, "demo": True,
            "factory": factory, "tests": factory.get("content_tests") or [],
            "funnel_tests": factory.get("funnel_tests") or [],
        })

    add(
        slug="setup", label="Account setup", stage="account_qualification", status="SETUP",
        next_action="CREATE_TEST", test_id=None, stage_display="Setup — no Test ID",
        sample={"reels": 0, "reels_required": 9, "combined_reach": None,
                "combined_reach_required": 3000, "equal_age_complete": None},
        metrics=[_demo_metric("usr", "Organic USR", None, 40.0, "%", "≥ 40%",
                             detail="Qualification uses reach-weighted per-Reel US country evidence.")],
        bottleneck="Declare qualification test", repairs={"qualification_v2_remaining": 1},
    )
    add(
        slug="qualification", label="Qualification gate", stage="account_qualification",
        status="PASS", next_action="RUN_STAGE_A", test_id="DEMO-QUAL",
        stage_display="Account qualification",
        sample={"reels": 9, "reels_required": 9, "combined_reach": 8120,
                "combined_reach_required": 3000, "equal_age_complete": True,
                "sample_complete": True},
        metrics=[_demo_metric("usr", "Organic USR", 43.7, 40.0, "%", "≥ 40%",
                             numerator=3548, denominator=8120)],
        repairs={"qualification_v2_remaining": 1},
    )
    add(
        slug="stage_a", label="Stage A gate", stage="stage_a", status="PASS",
        next_action="RUN_STAGE_B", test_id="DEMO-A", stage_display="Stage A — qualify Cluster × Format",
        sample={"reels": 9, "reels_required": 9, "combined_reach": 6410,
                "combined_reach_required": 3000, "equal_age_complete": True,
                "sample_complete": True, "rv_rows": 9},
        metrics=[
            _demo_metric("attention", "Attention", True, True, target_label=attention_target),
            _demo_metric("qualified_ecs", "Qualified ECs", 2, 2, target_label="≥ 2 ECs"),
            _demo_metric("usr", "USR", 34.8, 30.0, "%", "≥ 30%", numerator=2231, denominator=6410),
            _demo_metric("pvr", "PVR", 3.1, 2.5, "%", "≥ 2.5%", numerator=199, denominator=6410),
        ], repairs={"usr_remaining": 1, "pvr_remaining": 1},
    )
    add(
        slug="stage_b", label="Stage B guardrails", stage="stage_b", status="PASS",
        next_action="PRODUCE_FRESH_ECS", test_id="DEMO-B", stage_display="Stage B — fresh EC supply",
        sample={"reels": 9, "reels_required": 9, "equal_age_complete": True,
                "sample_complete": True, "rv_rows": 9},
        metrics=[
            _demo_metric("attention", "Attention", True, True, target_label=attention_target),
            _demo_metric("qualified_ecs", "Qualified ECs", 2, 2, target_label="≥ 2 ECs"),
            _demo_metric("usr", "USR", 33.1, 30.0, "%", "≥ 30%"),
            _demo_metric("pvr", "PVR", 2.9, 2.5, "%", "≥ 2.5%"),
        ], repairs={"usr_remaining": 1, "pvr_remaining": 1},
    )
    add(
        slug="c1", label="C1 treatment gate", stage="c1", status="BELOW_TARGET",
        next_action="REVERT_C1_VARIANT", test_id="DEMO-C1", stage_display="C1 — treatment test",
        sample={"matched_pairs": 3, "matched_pairs_required": 3, "equal_age_complete": True,
                "sample_complete": True},
        metrics=[
            _demo_metric("primary_uplift", "Matched uplift", 16.0, 20.0, "%", "≥ 20%"),
            _demo_metric("usr", "USR", 33.5, 30.0, "%", "≥ 30%"),
            _demo_metric("pvr", "PVR", 2.8, 2.5, "%", "≥ 2.5%"),
            _demo_metric("guardrails", "Guardrails", True, True, target_label="Attention + validity"),
        ], bottleneck="Matched uplift",
    )
    add(
        slug="c2", label="C2 Format gate", stage="c2", status="PASS",
        next_action="PRODUCE_FRESH_ECS", test_id="DEMO-C2", stage_display="C2 — matched Format test",
        sample={"reels": 9, "reels_required": 9, "equal_age_complete": True,
                "sample_complete": True, "rv_rows": 9},
        metrics=[
            _demo_metric("format_median", "F2 vs F1", 3.3, None, target_label="≥ F1 median 3.0", passed=True),
            _demo_metric("qualified_ecs", "Qualified ECs", 2, 2, target_label="≥ 2 ECs"),
            _demo_metric("usr", "USR", 31.9, 30.0, "%", "≥ 30%"),
            _demo_metric("pvr", "PVR", 2.7, 2.5, "%", "≥ 2.5%"),
            _demo_metric("attention", "Attention", True, True, target_label=attention_target),
        ],
    )
    add(
        slug="usr_repair", label="USR repair gate", stage="usr_repair", status="BELOW_TARGET",
        next_action="PARK_CANDIDATE", test_id="DEMO-USR", stage_display="USR repair — final read",
        sample={"reels": 9, "reels_required": 9, "combined_reach": 4450,
                "combined_reach_required": 3000, "equal_age_complete": True,
                "sample_complete": True, "rv_rows": 9},
        metrics=[
            _demo_metric("attention", "Attention", True, True, target_label=attention_target),
            _demo_metric("qualified_ecs", "Qualified ECs", 1, 2, target_label="≥ 2 ECs"),
            _demo_metric("usr", "USR", 27.2, 30.0, "%", "≥ 30%"),
            _demo_metric("pvr", "PVR", 3.0, 2.5, "%", "≥ 2.5%"),
        ], bottleneck="USR", repairs={"usr_remaining": 0, "pvr_remaining": 1},
    )
    add(
        slug="pvr_repair", label="PVR repair gate", stage="pvr_repair", status="BELOW_TARGET",
        next_action="PARK_CANDIDATE", test_id="DEMO-PVR", stage_display="PVR repair — final read",
        sample={"reels": 9, "reels_required": 9, "combined_reach": 5180,
                "combined_reach_required": 3000, "equal_age_complete": True,
                "sample_complete": True, "rv_rows": 9},
        metrics=[
            _demo_metric("attention", "Attention", True, True, target_label=attention_target),
            _demo_metric("qualified_ecs", "Qualified ECs", 1, 2, target_label="≥ 2 ECs"),
            _demo_metric("usr", "USR", 34.0, 30.0, "%", "≥ 30%"),
            _demo_metric("pvr", "PVR", 1.8, 2.5, "%", "≥ 2.5%"),
        ], bottleneck="PVR", repairs={"usr_remaining": 0, "pvr_remaining": 0},
    )
    add(
        slug="production", label="Production protection", stage="production", status="PROTECTED",
        next_action="PRODUCE_FRESH_ECS", test_id="DEMO-PRODUCTION",
        stage_display="Protected Production", role="Production",
        metrics=[_demo_metric("protected", "Winner lock", True, True, target_label="Protected")],
    )

    return {
        "schema_version": "weekly-control.demo.v1", "today": date.today().isoformat(),
        "demo": True, "macro": {"number": None, "name": "Portfolio Control"},
        "primary": {
            "status": "DEMO ONLY", "headline": "Review every account stage",
            "explanation": "These example accounts contain fake but mathematically coherent data. They never enter real tests, metrics or generation plans.",
            "next_action": "Open each arrow and tell Codex what should change.",
            "action_kind": "demo",
        },
        "summary": {
            "accounts": len(stages), "blocked_accounts": 2,
            "tests_live": len(stages) - 1, "tests_waiting": 0, "tests_setup": 1,
            "decisions_ready": sum(1 for row in stages if row["status"] in {"PASS", "BELOW_TARGET", "PROTECTED"}),
            "content_assigned": sum(row["progress"]["assigned"] for row in stages),
            "content_target": sum(row["progress"]["target"] for row in stages),
            "content_missing": 9,
            "factory_accounts": sum(1 for row in stages if row["factory"]["available"]),
            "production_clusters": sum(row["factory"]["production_cluster_count"] for row in stages),
            "content_tests": len(stages) - 1, "funnel_tests": 1,
        },
        "stage_counts": {
            "setup": 1, "account_qualification": 1, "stage_a": 1, "stage_b": 1,
            "c1": 1, "c2": 1, "usr_repair": 1, "pvr_repair": 1,
            "production": 1, "ec_factory": 2,
        },
        "priority_items": [
            {"priority": 1, "kind": "decision", "account_id": "demo_qualification",
             "account": "Preview — Account qualification", "label": "Decision ready",
             "detail": "Qualification passed", "action": "RUN_STAGE_A",
             "action_kind": "open_test", "test_id": "DEMO-QUAL"},
            {"priority": 2, "kind": "qualification", "account_id": "demo_setup",
             "account": "Preview — Setup — no Test ID", "label": "Create qualification test",
             "detail": "Lock one Cluster x Format and declare the Test design's Reels.",
             "action": "CREATE_TEST", "action_kind": "create_test"},
        ],
        "accounts": stages,
        "destinations": [{"id": "demo:destination", "label": "Sample shared destination",
                          "account_ids": [row["id"] for row in stages], "accounts": len(stages)}],
        "upcoming_reads": [], "business_state": {},
    }
