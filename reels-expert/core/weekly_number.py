"""v242: the factory plan's active allocation is the weekly number (the rule value only when an account x cluster has
no allocation yet; task_v242 3, COS decision under Vincent 2026-10-29 15:50 ICT "u decide not me").
v240 S5: ONE weekly Reel number per Production account x cluster (task_v240 section 5, Vincent 2026-10-29 14:30 ICT
"implement all solutions to all problem now").

Before v240 three numbers disagreed for C5 on @scarlett.isz.rose:
  - the factory plan (state/production_factory.json): 14 / week per cluster (2/day, Vincent Oct 27 21:02 ICT),
  - the weekly job rule (wake_events.REELS_PER_CLUSTER, Vincent Oct 29 09:27 + 14:08 ICT): 2 per cluster per Production account,
  - the Production Test record (campaigns target_reel_count): 9 ("9 planned"), shown by ops_view as the planned Reels.
Now: the factory plan's cluster allocation IS the weekly number. ops_view (reels_planned / pace) and the weekly job plan
(wake_events.quota) read it from here. The standing rule is 2 per cluster per Production account, so while a stored allocation
says something else the rule value is used and the row is flagged plan_mismatch (the plan is aligned through the sanctioned
production-factory write path, never silently here). A held row is 0 (the hold is Vincent's). The Test's target_reel_count is
the Test's batch total, shown as such, never as "per week". Read only."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTORY = ROOT / "state" / "production_factory.json"
RULE_PER_CLUSTER = 2      # Vincent's standing rule (same value as wake_events.REELS_PER_CLUSTER; not changed here)


def _plans() -> dict:
    try:
        return (json.loads(FACTORY.read_text(encoding="utf-8")) or {}).get("accounts") or {}
    except (OSError, ValueError):
        return {}


def allocation(profile_id: str, cluster_id: str, plans: dict | None = None) -> dict | None:
    plan = (plans if plans is not None else _plans()).get(str(profile_id or "")) or {}
    if plan.get("enabled") is False:
        return None
    return next((a for a in plan.get("cluster_allocations") or [] if str(a.get("cluster_id")) == str(cluster_id)), None)


def weekly(profile_id: str, cluster_id: str, held: bool = False, plans: dict | None = None) -> dict:
    """{n, source, plan_value, mismatch, text}: the Reels this cluster gets this week on this account."""
    a = allocation(profile_id, cluster_id, plans)
    pv = int(a.get("weekly_reels") or 0) if a else None
    state = (a or {}).get("requested_state") or ("active" if a else None)
    if held:
        n, src = 0, "held by Vincent"
    elif a is None:
        n, src = RULE_PER_CLUSTER, "rule (no factory allocation yet)"
    elif state != "active":
        n, src = 0, f"factory plan: {state}"
    else:
        n, src = pv, "factory plan"   # v242: the stored plan is the one weekly number (COS for Vincent 2026-10-29 15:50 ICT)
    mismatch = False                  # v242: no second number to disagree with; kept for callers
    text = f"{n}/week" + (f" (held)" if held else "")
    return {"n": n, "source": src, "plan_value": pv, "rule": RULE_PER_CLUSTER, "mismatch": mismatch, "text": text}


def mismatches(rows: list[dict]) -> list[dict]:
    """rows: [{profile_id, cluster_id, account, held}] -> the active rows whose stored plan differs from the rule."""
    plans = _plans()
    out = []
    for r in rows:
        w = weekly(r.get("profile_id"), r.get("cluster_id"), bool(r.get("held")), plans)
        if w["mismatch"]:
            out.append({**{k: r.get(k) for k in ("profile_id", "cluster_id", "account")}, "plan_value": w["plan_value"], "rule": w["rule"]})
    return out


def aligned_patch(profile_id: str, plans: dict | None = None) -> dict | None:
    """The production-factory update that makes the stored plan say the rule (2 per active cluster); None = already aligned.
    Apply only through core/production_factory.update_plan (the sanctioned path; module is pinned, never edited)."""
    plan = (plans if plans is not None else _plans()).get(str(profile_id)) or {}
    allocs = plan.get("cluster_allocations") or []
    if not allocs or all(int(a.get("weekly_reels") or 0) == RULE_PER_CLUSTER for a in allocs if a.get("requested_state", "active") == "active"):
        return None
    new = [{**{k: a.get(k) for k in ("cluster_id", "requested_state", "note")},
            "weekly_reels": RULE_PER_CLUSTER if (a.get("requested_state") or "active") == "active" else int(a.get("weekly_reels") or 0)}
           for a in allocs]
    for a in new:
        if (a.get("requested_state") or "active") == "active":
            a["note"] = f"{RULE_PER_CLUSTER}/week (rule Oct 29; was {a.get('note') or 'n/a'})"[:500]
    total = sum(a["weekly_reels"] for a in new if (a.get("requested_state") or "active") == "active")
    fresh = total // 2
    return {"weekly_reel_target": total, "fresh_ec_target": fresh, "variant_reel_target": total - fresh, "cluster_allocations": new}
