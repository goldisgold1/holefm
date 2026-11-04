"""Per-mode goals the owner sets (owner 2026-10-20: "yes build edit goals").

Each portfolio mode (ramp_up / steady / scale) can carry its own KPIs in goals.json `modes.<mode>.kpis`:
[{id, metric, target, period: "week" | "month"}]. Metrics are the Goals page's own (goals.METRICS); actuals come from the
same calculation the Goals page uses (goals._period_actuals), read only and cached 5 minutes. A mode without KPIs keeps
its default tiles. Standing: they do not reset each month (the monthly OKR stays separate)."""
from __future__ import annotations

import time
import uuid
from datetime import datetime

MODES = ("ramp_up", "steady", "scale")
# The goals each mode may carry (owner 2026-10-20): ramp-up builds the pool, steady fills Production, scale grows NET.
ALLOWED = {"ramp_up": ["accounts_qualified", "accounts_created", "accounts_roles", "clusters_tested", "tests_decided", "ecs_made"],
           "steady": ["accounts_producing", "normal_reels", "trial_reels", "ecs_made", "ecs_original", "ecs_remix", "views"],
           "scale": ["net", "subs", "first_buyers", "whales", "views", "profile_visits", "link_clicks", "accounts_producing"]}
MAX_KPIS = 8
_MEM: dict = {}


def metrics() -> list[dict]:
    """The metrics a mode's goals can use, each with the modes that allow it."""
    import goals as G
    return [{"id": k, "label": v[0], "group": v[1], "kind": v[2], "modes": [m for m in MODES if k in ALLOWED[m]]}
            for k, v in G.METRICS.items() if any(k in ALLOWED[m] for m in MODES)]


def get(mode: str | None = None) -> dict:
    import goals as G
    m = (G._load().get("modes") or {})
    out = {k: list((m.get(k) or {}).get("kpis") or []) for k in MODES}
    return out[mode] if mode else out


# Owner 2026-10-20 ("merge it into 1"): each mode's default tiles are its goal TEMPLATE. The saved goal list of a mode
# (goals.json modes.<mode>.goals) is ordered rows: {"t": template key, "target": override or null} or an own KPI
# {id, metric, target, period}. Core template goals show where the mode stands and are always kept. A template goal with
# a metric may get its own target; without a saved list a mode shows its full template plus any older own KPIs.
# key, label, core, (metric, period) when its target can be set
TEMPLATE = {
    "ramp_up": [("pool", "Pool: accounts qualified", True, None), ("qualifying", "Qualifying now", True, None),
                ("qual_reels", "Qualification Reels posted", False, ("normal_reels", "week")),
                ("ecs_made", "ECs made", False, ("ecs_made", "week")),
                ("tests_decided", "Tests decided", False, ("tests_decided", "week")),
                ("accounts_created", "Accounts created", False, ("accounts_created", "month")),
                ("clusters_tested", "Clusters tested", False, ("clusters_tested", "month"))],
    "steady": [("prod_clusters", "Production clusters live", True, None), ("stable", "Accounts stable 1 week", True, None),
               ("normal_reels", "Normal Reels posted", False, ("normal_reels", "week")),
               ("trial_reels", "Trial Reels posted", False, ("trial_reels", "week")),
               ("fresh_ecs", "Fresh ECs", False, ("ecs_made", "week")),
               ("views", "Views", False, ("views", "week")),
               ("health", "Health windows within target", False, None)],
    "scale": [("net", "NET this month", True, None), ("net_per_1m", "NET per 1M views", True, None),
              ("prod_accounts", "Production accounts", True, None),
              ("views_month", "Views", False, ("views", "month")),
              ("reels_month", "Normal Reels posted", False, ("normal_reels", "month")),
              ("funnel", "Funnel steps passing", False, None)]}


def auto_tile(mode: str, key: str, target, note: str) -> dict:
    """A template KPI tile with its automatic target (owner 2026-10-20: "set the KPIs for me")."""
    import goals as G
    _k, label, _c, mt = next(t for t in TEMPLATE[mode] if t[0] == key)
    t = _kpi_tile({"metric": mt[0], "target": float(target) if target is not None else None, "period": mt[1], "id": key},
                  _safe_actuals(), G) if target is not None else {"label": label, "actual": None, "target": None, "pct": None}
    t.pop("custom", None)
    t["label"] = label
    per = {"week": "this week", "month": "this month", "now": "now"}[mt[1]]
    t["note"] = f"{per} · auto: {note}" if note else per
    t["auto"] = True
    if target is None:  # no target yet: still show the actual
        a = _safe_actuals()
        t["actual"] = (a["week"] if mt[1] == "week" else a["month"]).get(mt[0])
    return t


MAX_GOALS = 14


def template(mode: str | None = None) -> dict | list:
    out = {m: [{"key": k, "label": l, "core": c, "target_editable": bool(t), "metric": t[0] if t else None,
                "period": t[1] if t else None} for k, l, c, t in TEMPLATE[m]] for m in MODES}
    return out[mode] if mode else out


def _clean_kpi(mode: str, k) -> dict:
    import goals as G
    if not isinstance(k, dict):
        raise ValueError("each KPI is an object")
    m = k.get("metric")
    if m not in G.METRICS:
        raise ValueError(f"unknown metric {m}")
    if m not in ALLOWED[mode]:
        raise ValueError(f"{G.METRICS[m][0]} is not a {mode.replace('_', '-')} goal; allowed: "
                         + ", ".join(G.METRICS[x][0] for x in ALLOWED[mode]))
    try:
        target = float(k.get("target"))
    except (TypeError, ValueError):
        raise ValueError(f"{G.METRICS[m][0]}: target must be a number") from None
    if target < 0 or target > 1e9:
        raise ValueError(f"{G.METRICS[m][0]}: target out of range")
    period = "now" if G.METRICS[m][2] == "level" else (k.get("period") or "week")
    if period not in ("week", "month", "now"):
        raise ValueError("period is week or month")
    return {"id": str(k.get("id") or uuid.uuid4().hex[:8])[:12], "metric": m, "target": target, "period": period}


def layout(mode: str) -> list[dict]:
    """The mode's goal list as saved, or its full template plus any older own KPIs."""
    import goals as G
    md = ((G._load().get("modes") or {}).get(mode) or {})
    rows = md.get("goals")
    if not isinstance(rows, list):
        rows = [{"t": k, "target": None} for k, _l, _c, _t in TEMPLATE[mode]] + list(md.get("kpis") or [])
    keys = [k for k, _l, _c, _t in TEMPLATE[mode]]
    have = {r.get("t") for r in rows if isinstance(r, dict) and r.get("t")}
    core = [{"t": k, "target": None} for k, _l, c, _t in TEMPLATE[mode] if c and k not in have]
    return core + [r for r in rows if isinstance(r, dict) and (r.get("metric") or r.get("t") in keys)]


def save_layout(mode: str, rows: list, *, by: str = "") -> dict:
    """Save one mode's whole goal list: template goals kept or removed (core ones always kept), template targets
    changed, own KPIs added. Validates every row."""
    import goals as G
    if mode not in MODES:
        raise ValueError("mode is ramp_up, steady or scale")
    if not isinstance(rows, list) or len(rows) > MAX_GOALS:
        raise ValueError(f"goals is a list of at most {MAX_GOALS}")
    tpl = {k: (l, c, t) for k, l, c, t in TEMPLATE[mode]}
    clean, seen, own = [], set(), 0
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("each goal is an object")
        if r.get("t") is not None:
            key = r["t"]
            if key not in tpl:
                raise ValueError(f"{key} is not a {mode.replace('_', '-')} template goal")
            if key in seen:
                continue
            seen.add(key)
            target = r.get("target")
            if target in ("", None):
                target = None
            else:
                if not tpl[key][2]:
                    raise ValueError(f"{tpl[key][0]}: its target comes from the system and can't be set here")
                try:
                    target = float(target)
                except (TypeError, ValueError):
                    raise ValueError(f"{tpl[key][0]}: target must be a number") from None
                if target < 0 or target > 1e9:
                    raise ValueError(f"{tpl[key][0]}: target out of range")
            clean.append({"t": key, "target": target})
        else:
            own += 1
            if own > MAX_KPIS:
                raise ValueError(f"at most {MAX_KPIS} goals of your own per mode")
            clean.append(_clean_kpi(mode, r))
    core = [{"t": k, "target": None} for k, (_l, c, _t) in tpl.items() if c and k not in seen]
    clean = core + clean
    g = G._load()
    md = g.setdefault("modes", {})
    md.setdefault(mode, {})["goals"] = clean
    md[mode]["kpis"] = [r for r in clean if r.get("metric")]
    md["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    md["updated_by"] = str(by)[:80]
    G._save(g)
    _MEM.clear()
    return {"mode": mode, "goals": clean}


def reset(mode: str, *, by: str = "") -> dict:
    """Back to the mode's full template (own goals dropped)."""
    return save_layout(mode, [{"t": k} for k, _l, _c, _t in TEMPLATE[mode]], by=by)


def save(mode: str, kpis: list, *, by: str = "") -> dict:
    """Replace one mode's OWN KPIs (the connector's call); its template goals stay as they are. Validates every row."""
    import goals as G
    if mode not in MODES:
        raise ValueError("mode is ramp_up, steady or scale")
    if not isinstance(kpis, list) or len(kpis) > MAX_KPIS:
        raise ValueError(f"kpis is a list of at most {MAX_KPIS}")
    tpl_rows = [r for r in layout(mode) if r.get("t")]
    res = save_layout(mode, tpl_rows + [_clean_kpi(mode, k) for k in kpis], by=by)
    return {"mode": mode, "kpis": [r for r in res["goals"] if r.get("metric")], "goals": res["goals"]}


def _legacy_save(mode: str, kpis: list, *, by: str = "") -> dict:
    """The pre-template save (kept for reference; unused)."""
    import goals as G
    if mode not in MODES:
        raise ValueError("mode is ramp_up, steady or scale")
    if not isinstance(kpis, list) or len(kpis) > MAX_KPIS:
        raise ValueError(f"kpis is a list of at most {MAX_KPIS}")
    clean = []
    for k in kpis:
        if not isinstance(k, dict):
            raise ValueError("each KPI is an object")
        m = k.get("metric")
        if m not in G.METRICS:
            raise ValueError(f"unknown metric {m}")
        if m not in ALLOWED[mode]:
            raise ValueError(f"{G.METRICS[m][0]} is not a {mode.replace('_', '-')} goal; allowed: "
                             + ", ".join(G.METRICS[x][0] for x in ALLOWED[mode]))
        try:
            target = float(k.get("target"))
        except (TypeError, ValueError):
            raise ValueError(f"{G.METRICS[m][0]}: target must be a number") from None
        if target < 0 or target > 1e9:
            raise ValueError(f"{G.METRICS[m][0]}: target out of range")
        kind = G.METRICS[m][2]
        period = "now" if kind == "level" else (k.get("period") or "week")
        if period not in ("week", "month", "now"):
            raise ValueError("period is week or month")
        clean.append({"id": str(k.get("id") or uuid.uuid4().hex[:8])[:12], "metric": m, "target": target, "period": period})
    g = G._load()
    md = g.setdefault("modes", {})
    md.setdefault(mode, {})["kpis"] = clean
    md["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    md["updated_by"] = str(by)[:80]
    G._save(g)
    _MEM.clear()
    return {"mode": mode, "kpis": clean}


def _actuals() -> dict:
    hit = _MEM.get("a")
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    import goals as G
    now = datetime.now(G.TZ)
    ws, we = G.week_bounds()
    ms, me = G.month_bounds(G._month_of_week(ws))
    prog = G._progress()
    accounts = G._accounts(prog)
    log, cache = G._load().get("log") or [], G._cache_load()
    wk = G._period_actuals(accounts, ws, we, now, log, cache)
    mo = G._period_actuals(accounts, ms, me, now, log, cache)
    levels = {"accounts_qualified": sum(1 for r in prog if (r.get("macro") or 0) >= 3),
              "accounts_roles": sum(1 for r in prog if (r.get("macro") or 0) >= 4),
              "accounts_producing": sum(1 for r in prog if (r.get("macro") or 0) >= 5)}
    try:   # v231: the one stage source (core/account_stage.py); qualified = all-time
        import account_stage as AST
        _s = AST.build()["summary"]
        levels = {"accounts_qualified": _s["qualified_ever"], "accounts_roles": _s["roles"], "accounts_producing": _s["producing"]}
    except Exception:
        pass
    out = {"week": wk["total"], "month": mo["total"], "levels": levels,
           "wfrac": G._frac(ws, we, now), "mfrac": G._frac(ms, me, now), "dim": (me - ms).days}
    _MEM["a"] = (time.time(), out)
    return out


def _safe_actuals() -> dict:
    try:
        return _actuals()
    except Exception as exc:  # actuals unreachable: still show the targets
        return {"week": {}, "month": {}, "levels": {}, "wfrac": 0, "mfrac": 0, "dim": 30, "error": str(exc)[:120]}


def compose(mode: str, defaults: dict) -> list[dict]:
    """The mode's goal tiles in the owner's order: template goals from `defaults` (key -> derived tile), a template goal
    with its own target computed like an own KPI, then own KPIs."""
    import goals as G
    tpl = {k: (l, c, t) for k, l, c, t in TEMPLATE[mode]}
    rows, own, out = layout(mode), [], []
    a = None
    for r in rows:
        if r.get("t"):
            key = r["t"]
            label, core, mt = tpl[key]
            base = dict(defaults.get(key) or {"label": label, "actual": None, "target": None, "pct": None, "note": ""})
            if r.get("target") is not None and mt:
                a = a or _safe_actuals()
                base = _kpi_tile({"metric": mt[0], "target": r["target"], "period": mt[1], "id": key}, a, G)
                base["label"] = label
                base.pop("custom", None)
                base["overridden"] = True
            base.update({"key": key, "core": core, "template": True, "removable": not core, "target_editable": bool(mt)})
            out.append(base)
        else:
            a = a or _safe_actuals()
            out.append({**_kpi_tile(r, a, G), "key": "own:" + r["id"], "removable": True})
    return out


def _kpi_tile(k: dict, a: dict, G) -> dict:
    m, target, period = k["metric"], k["target"], k["period"]
    label, _group, kind, _src = G.METRICS.get(m, (m, "", "flow", ""))
    actual = a["levels"].get(m) if kind == "level" else (a["week"] if period == "week" else a["month"]).get(m)
    frac, days = (a["wfrac"], 7.0) if period == "week" else (a["mfrac"], float(a["dim"]))
    status = G._status(actual, target, target * frac, frac, days) if target is not None else None
    pct = round(100 * (actual or 0) / target) if target else None
    return {"label": label, "actual": actual, "target": target, "pct": min(100, pct) if pct is not None else None,
            "note": {"week": "this week", "month": "this month", "now": "now"}[period]
                    + {"behind": " · behind pace", "done": " · done", "on_pace": " · on pace"}.get(status, ""),
            "status": status, "custom": True, "id": k.get("id"), "metric": m, "period": period,
            "pace": None if period == "now" else round(100 * frac)}


def tiles(mode: str) -> list[dict] | None:
    """The owner's KPI tiles for a mode, or None when the mode has none (the caller keeps its defaults)."""
    rows = get(mode)
    if not rows:
        return None
    import goals as G
    try:
        a = _actuals()
    except Exception as exc:  # actuals unreachable: still show the targets
        a = {"week": {}, "month": {}, "levels": {}, "wfrac": 0, "mfrac": 0, "dim": 30, "error": str(exc)[:120]}
    out = []
    for k in rows:
        m, target, period = k["metric"], k["target"], k["period"]
        label, _group, kind, _src = G.METRICS.get(m, (m, "", "flow", ""))
        actual = a["levels"].get(m) if kind == "level" else (a["week"] if period == "week" else a["month"]).get(m)
        frac, days = (a["wfrac"], 7.0) if period == "week" else (a["mfrac"], float(a["dim"]))
        status = G._status(actual, target, target * frac, frac, days)
        pct = round(100 * (actual or 0) / target) if target else None
        out.append({"label": label, "actual": actual, "target": target, "pct": min(100, pct) if pct is not None else None,
                    "note": {"week": "this week", "month": "this month", "now": "now"}[period]
                            + {"behind": " · behind pace", "done": " · done", "on_pace": " · on pace"}.get(status, ""),
                    "status": status, "custom": True, "id": k["id"], "metric": m, "period": period,
                    "pace": None if period == "now" else round(100 * frac)})
    return out
