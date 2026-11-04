"""The business, as other hole.fm apps see it (owner 2026-10-15: Self Transcendence shows "what the business did" on its War map,
Goals and setup pages, with an optional "add as goal / metric / task / project" button). Read-only and derived from the same
records as the Today and Goals pages (core/operating_state.py, core/goals.py, core/team.py); nothing here is stored.

GET /api/business-view returns stable ids so another app can link to an item and keep it up to date:
- macro: where the business is in the 20K playbook and its exit rule; one_thing: the bottleneck.
- kpis: this week's posting cadence ("week:<metric>") and this month's key results ("kr:<id>"), each with target, actual
  (to date) and status. Actuals are period-to-date numbers, never invented: missing stays null.
- objectives: this month's OKR objectives with their key-result ids.
- tasks: Today tasks for people (never Codex / AI work), with owner, the member's HoleAI login when set, and can_close
  (only stored tasks close by hand; the rest clear themselves when their data is fixed)."""
from __future__ import annotations

import time
from datetime import datetime, timezone

def _plan_calendar_policy(task):
    """Only the server-stamped latest planning/status audit controls this policy."""
    # Same existing owner/agency boundary as native owner_workflow. No flag,
    # output-shape or Calendar behavior change is introduced for an agency.
    try:
        from . import owner_workflow as OW
    except ImportError:
        import owner_workflow as OW
    if not OW.enabled():
        return None
    history = task.get("history") or []
    def mcp(row):
        return (row.get("origin") == "holefm_private_mcp" and row.get("calendar_policy") == "war_map_only"
            and bool(row.get("actor_owner_id")))
    relevant = [row for row in history if row.get("action") == "create" or row.get("calendar_opt_in") is True
        or any(key in (row.get("changes") or {}) for key in ("scheduled_date", "status", "owner"))]
    latest = relevant[-1] if relevant else None
    source_history = []
    test_id = (task.get("links") or {}).get("test_id")
    if test_id:
        try:
            from . import state as S
        except ImportError:
            import state as S
        campaign = S.get_campaign(test_id) or {}
        source_history = [row for row in campaign.get("management_history") or []
            if any(key in (row.get("changes") or {}) for key in ("planned_start", "workflow_status", "archived"))]
    def timestamp(row):
        from datetime import datetime
        try: return datetime.fromisoformat(str(row.get("at") or "").replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError): return 0
    source_latest = source_history[-1] if source_history else None
    source_wins = source_latest is not None and (latest is None or timestamp(source_latest) >= timestamp(latest))
    selected = source_latest if source_wins else latest
    # 2026-10-18 owner-requested explicit Calendar opt-in/out, stamped only by the private MCP worker
    # (marketing_task_calendar_policy). The newest audited choice wins, exactly like the rows above.
    if (selected and selected.get("calendar_opt_in") is True and selected.get("origin") == "holefm_private_mcp"
            and selected.get("calendar_policy") in ("native_calendar", "war_map_only")):
        return selected["calendar_policy"]
    if selected and mcp(selected):
        if source_wins:
            if selected.get("origin_scope") == "test_management" and selected.get("actor_role") == "owner" and selected.get("by") == "owner":
                return "war_map_only"
        elif selected.get("actor_owner_id") == task.get("owner"):
            return "war_map_only"
    return "native_calendar" if any(mcp(row) for row in [*relevant, *source_history]) else None


_CACHE: dict = {}


def _period(start: str | None, end: str | None) -> dict:
    return {"start": start, "end": end}


def _test_widget(row: dict) -> dict:
    """Public read-only widget values, including all test statuses for the viewer's filter."""
    out = {key: row.get(key) for key in (
        "id", "handle", "stage", "evidence_domain", "phase", "phase_reason", "gate_status", "gate_reason", "gate_missing",
        "day", "combined_reach", "reach_target", "usr", "usr_target", "pvr", "pvr_target",
        "planned_start", "first_published_at", "read_v1_at", "decide_at", "published", "total", "next_action_label",
        "phase_source", "phase_workflow_status")}
    checks = row.get("validation") or {}
    out["validation"] = {key: checks.get(key) for key in ("tracking_valid", "account_healthy", "fixed_conditions_valid")}
    read = row.get("read") or {}
    out["assigned"] = read.get("rows")
    needs = read.get("row_needs")
    out["read72"] = sum(item.get("state") in ("due", "complete") for item in needs) if isinstance(needs, list) else None
    return out


def _production(ph: dict | None) -> dict | None:
    """Production health for other apps (owner 2026-10-16: "add this to the Transcendence OS Conquer HUD"): one compact row per
    account × Cluster × Format from core/production_health.py, the latest window's numbers (or the informational ones, flagged),
    never the Reel rows. Missing values stay null; unscored KPIs say so."""
    if not ph:
        return None
    if ph.get("error"):
        return {"error": ph["error"], "groups": []}
    rows = []
    for g in ph.get("groups") or []:
        w = (g.get("windows") or [None])[-1]
        k = (w or {}).get("kpis") or {}
        info = g.get("informational") or {}
        att = k.get("attention") or {}
        rows.append({
            "key": g["key"], "profile_id": g["profile_id"], "handle": g["handle"], "cluster": g["cluster"], "format": g["format"],
            "status": g["status"], "status_label": g["status_label"], "why": g.get("why"), "next_action": g.get("next_action"),
            "counts": g["counts"], "queue": g["queue"], "totals": g.get("totals"), "lift": g.get("lift"), "daily": g.get("daily") or [], "evidence_at": (g.get("evidence") or {}).get("provider_last_observed_at"),
            "basis": f"Window {w['index']}" if w else ("All mature Reels, no verdict" if g["counts"]["mature"] else "No mature Reels"),
            "usr": (k.get("usr") or {}).get("value") if w else info.get("usr"),
            "usr_unscored": bool(w) and (k.get("usr") or {}).get("verdict") == "unscored",
            "pvr": (k.get("pvr") or {}).get("value") if w else info.get("pvr"),
            "pvr_unscored": bool(w) and (k.get("pvr") or {}).get("verdict") == "unscored",
            "usr_target": g["targets"]["usr"], "pvr_target": g["targets"]["pvr"],
            "views_ratio": att.get("views_ratio") if w else info.get("views_ratio"),
            "reach_ratio": att.get("reach_ratio") if w else info.get("reach_ratio"),
            "baseline": {key: (g.get("baseline") or {}).get(key) for key in ("configured", "version", "observation_age_hours", "problems")},
            "review_task_id": (g.get("review") or {}).get("task_id"), "production_test_ids": g.get("production_test_ids") or []})
    pol = ph.get("policy") or {}
    act = (pol.get("active") or {}) if pol.get("configured") else {}
    att = act.get("attention") or {}
    return {"policy": act.get("version"), "window_reels": act.get("window_reels"),
            "attention_target": att.get("min_ratio") if att.get("rule") == "window_median_ratio" else None,
            "attention_kpi": att.get("kpi") if att.get("rule") == "window_median_ratio" else None,
            "policy_reason": None if pol.get("configured") else pol.get("reason"),
            "evidence_at": (ph.get("evidence") or {}).get("provider_last_observed_at"), "summary": ph.get("summary") or {}, "groups": rows,
            "accounts": [{k: a.get(k) for k in ("profile_id", "handle", "groups", "worst", "production_clusters", "slots_used", "slot_limit")}
                         for a in ph.get("accounts") or []]}


def _funnel() -> dict:
    """The funnel widgets' standard periods for other apps (Conquer HUD): cached only, never a provider call here."""
    try:
        import funnel_period as FP
    except Exception:
        return {}
    out = {}
    for key in FP.PERIODS:
        r = FP.cached(key)
        if not r:
            continue
        slim = lambda block: {"steps": [{k: s.get(k) for k in ("key", "label", "value", "rate", "rate_from", "partial", "source", "coverage", "applicable")} for s in block["steps"]],
                              "checks": block.get("checks") or [], "applicable": block.get("applicable"), "coverage": block.get("coverage"),
                              "net": block.get("net"), "reach": block.get("reach"), "posts": block.get("posts"),
                              "profile_visits_coverage": block.get("profile_visits_coverage")}
        out[key] = {"schema_version": r["schema_version"], "period": r["period"], "generated_at": r["generated_at"],
                    "summary": r.get("summary"), "notes": r.get("notes"), "total": slim(r["total"]), "errors": r.get("errors") or {},
                    "accounts": [{"profile_id": a["profile_id"], "handle": a["handle"], "gaps": a["gaps"],
                                  "stage": a.get("stage"), "production": a.get("production"), "current_step": a.get("current_step"),
                                  # Greyed pre-Production activity (owner 2026-10-16): context only, never counted or scored.
                                  "preview": ({**slim(a["preview"]), "label": a["preview"].get("label"), "from": a["preview"].get("from"), "to": a["preview"].get("to")}
                                              if a.get("preview") else None), **slim(a)} for a in r["accounts"]]}
    return out


def _production_polaris(funnels: dict) -> dict | None:
    """Self's downstream results obey the same Production/cohort boundary."""
    data = funnels.get("30")
    if not data:
        return None
    accounts = [a for a in data["accounts"] if a.get("applicable")]
    rows = []
    for key, label, macro, target in (("subs_per_1m", "Subscribers per 1M views", "8", 400),
                                      ("buyers_per_1m", "First PPV buyers per 1M views", "9", 48),
                                      ("net_per_1m", "Mature NET per 1M views", "10", None)):
        check = next((c for c in accounts[0]["checks"] if c["key"] == key), {}) if len(accounts) == 1 else {}
        verified = bool(check.get("source_test_id"))
        status = "NOT_APPLICABLE" if not accounts else "BY_ACCOUNT" if len(accounts) > 1 else str(check.get("status") or "unscored").upper() if verified else "UNSCORED"
        reason = ("No account has entered Production." if not accounts else
                  "Each account and declared version keeps its own verdict. Open Production funnel to inspect them." if len(accounts) > 1 else
                  check.get("reason") or "Needs an attributable Production cohort.")
        rows.append({"key": "first_buyers_per_1m" if key == "buyers_per_1m" else key, "label": label, "macro": macro, "target": target,
                     "value": check.get("value") if verified else None, "status": status,
                     "basis": reason, "maturity": reason, "unit": "$" if key == "net_per_1m" else None})
    return {"window": "Production · latest declared samples", "computed_at": data["generated_at"], "rows": rows}


def build() -> dict:
    import operating_state as OS
    import goals as G
    import team as TM
    try:
        state = OS.build(include_work_plan=False)  # the work plan is not needed here
    except TypeError:
        state = OS.build()
    g = G.cached_view() or G.view(max_age=300)
    tm = TM.view()
    logins = {m["id"]: (m.get("login") or "") for m in tm.get("members") or []}
    # Each owner's role title (CEO, COO…): Self matches it to the person's HoleAI role when no login is set; "you" is the owner.
    titles = {"you": "CEO", **{m["id"]: (m.get("title") or "") for m in tm.get("members") or []}}
    macro = state.get("macro") or {}
    b = state.get("bottleneck") or {}
    week, month = g.get("week") or {}, g.get("month") or {}
    mkey = month.get("key") or ""
    m_start = f"{mkey}-01" if mkey else None
    m_end = f"{mkey}-{int(month.get('days') or 0):02d}" if mkey and month.get("days") else None

    kpis = []
    for r in g.get("output") or []:
        if not r.get("target"):
            continue
        kpis.append({"id": f"week:{r['metric']}", "label": r["label"], "group": "Output", "period": "week",
                     **_period(week.get("start"), week.get("end")), "target": r["target"], "actual": r.get("actual"),
                     "expected": r.get("expected"), "status": r.get("status"), "unit": "",
                     "accounts": [{"handle": a["handle"], "target": a["target"], "actual": a.get("actual"), "status": a.get("status")}
                                  for a in r.get("accounts") or [] if a.get("enabled")]})
    for k in g.get("key_results") or []:
        flow = k.get("kind") == "flow"
        kpis.append({"id": f"kr:{k['id']}", "label": k["label"] + (f" · {k['account_handle']}" if k.get("account_handle") else ""),
                     "group": str(k.get("group") or "").title() or "Key result", "period": "month", **_period(m_start, m_end),
                     "kind": k.get("kind"), "target": k.get("month_target"), "actual": k.get("month_actual"),
                     "week_target": k.get("week_target") if flow else None, "week_actual": k.get("week_actual") if flow else None,
                     "status": k.get("status"), "unit": k.get("unit") or "", "objective_id": k.get("objective_id"),
                     "macro": k.get("macro")})

    objectives = [{"id": o.get("id"), "title": o.get("title"), "macro": o.get("macro"), **_period(m_start, m_end),
                   "kpi_ids": [f"kr:{kr.get('id')}" for kr in o.get("krs") or [] if kr.get("id")]}
                  for o in g.get("objectives") or [] if o.get("id")]

    tasks = []
    for t in state.get("tasks") or []:
        owner = str(t.get("owner") or "")
        if owner in ("codex", "ai"):
            continue  # Codex's and the AI's work, not a person's
        tasks.append({"id": t["id"], "title": t.get("title") or t["id"], "detail": t.get("detail") or "",
                      "kind": t.get("kind"), "owner": owner, "owner_label": t.get("owner_label") or "",
                      "login": logins.get(owner, ""), "owner_title": titles.get(owner, ""), "can_close": bool(t.get("stored"))})

    # All workdays are needed by Self's month view and for completion/date syncing.
    plan = {"revision": None, "week_start": None, "tasks": []}
    try:
        import work_planning as WP
        wp = WP.view(include_all=True)
        plan["revision"], plan["week_start"] = wp.get("revision"), wp.get("week_start")
        seen = set()
        for t in wp.get("all_tasks", list(wp.get("tasks") or []) + list(wp.get("unscheduled") or [])):
            owner = str(t.get("owner") or "")
            if t.get("id") in seen or owner in ("codex", "ai"):
                continue
            seen.add(t.get("id"))
            plan["tasks"].append({"id": t["id"], "title": t.get("title") or t["id"], "details": t.get("details") or "",
                                  "scheduled_date": t.get("scheduled_date"), "status": t.get("status"), "kind": t.get("kind"),
                                  "owner": owner, "owner_label": t.get("owner_label") or "", "login": logins.get(owner, ""),
                                  "owner_title": titles.get(owner, ""), "source_eligible": t.get("source_eligible", True),
                                  **({"calendar_policy": mcp_calendar_policy} if (mcp_calendar_policy := _plan_calendar_policy(t)) else {}),
                                  "done_checks": t.get("done_checks") or [], "done_evidence": t.get("done_evidence") or ""})
    except Exception:
        pass  # a planner problem never hides the rest of the business view

    funnels = _funnel()
    polaris = _production_polaris(funnels)
    # Real revenue per finished day (core/business_revenue.py): Self posts it into the shared Business book when the owner turns that on.
    try:
        import business_revenue as BR
        revenue = BR.cached()
    except Exception:
        revenue = None
    # Team hours worked this week, sent from Self Transcendence (core/team_hours.py).
    try:
        import team_hours as TH
        hours = TH.view()
    except Exception:
        hours = {"week_start": None, "people": [], "total": 0}

    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "macro": {"n": macro.get("n"), "name": macro.get("name"), "status": macro.get("status"), "exit": macro.get("exit"),
                      "phase": macro.get("phase_name")},
            "one_thing": {"title": b.get("title"), "why": b.get("why"), "steps": b.get("steps") or [], "gate": b.get("gate")},
            "week": {"label": week.get("label"), **_period(week.get("start"), week.get("end")), "day": week.get("day")},
            "month": {"key": mkey, "label": month.get("label"), **_period(m_start, m_end)},
            "kpis": kpis, "objectives": objectives, "tasks": tasks, "plan": plan, "polaris": polaris, "revenue": revenue, "hours": hours, "team": bool(tm.get("members")),
            "conquer": {"accounts": [{key: row.get(key) for key in ("id", "handle", "column", "test_id")} for row in state.get("account_progress") or []],
                        "tests": [_test_widget(row) for row in state.get("tests") or []],
                        "production": _production(state.get("production_health")), "funnel": funnels}}


def view(max_age: float = 60) -> dict:
    hit = _CACHE.get("v")
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    out = build()
    _CACHE["v"] = (time.time(), out)
    return out
