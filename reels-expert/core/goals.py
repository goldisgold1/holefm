"""Weekly KPIs and monthly OKRs (owner 2026-10-14: "a widget on Today showing the KPIs we need to hit this week, from the
KPIs / OKRs I set — accounts qualified, clusters tested, ECs made, original vs remix, stories, carousels, whales…").

Two kinds of targets feed one weekly view:
- Account OS: each active account's posting cadence. Defaults from 20K - NEW "02: Run Posting and Testing" (Healthy ≈3
  Normal + 1–2 Trial Reels a day; Repair 2 Normal + 5 Trial; a carousel lane 3 a week) and the owner (Stories 3 a day).
  Set per account; on by default once an account is qualified (the qualification batch follows the Test design setting).
  Trial Reels are optional (owner 2026-10-18: an option for selected ECs, never a quota), so their default target is 0.
- Monthly OKRs: objectives with key results, each tied to one metric below and a monthly target.
Weekly targets are calculated, never typed: cadence × 7 days, and each key result's monthly target × 7 / days in month.
Actuals count themselves (Zernio, the tests record, EC cards, the funnel, HoleAI's chatting stats). Stories, carousels and
Trial Reels posted outside Zernio are logged ("log one" on Today, or Codex: python -m core.goals log ...).
Weeks run Monday–Sunday, New York time (the tests' clock). Behind-pace rows become Today tasks; Monday gets one push.

    python -m core.goals week [--fresh] [--week YYYY-MM-DD]
    python -m core.goals log --account @handle --kind stories|carousels|trial_reels|normal_reels [--n 1] [--post ID]
    python -m core.goals os --account @handle [normal_reels=3 trial_reels=2 stories=3 carousels=3] [--on|--off]
    python -m core.goals okrs --month YYYY-MM [--file okrs.json]   (prints the month's OKRs; --file replaces them)
"""
from __future__ import annotations

import argparse
import calendar
import copy
import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

STATE = ROOT / "state" / "goals.json"
CACHE = ROOT / "state" / "goals_cache.json"
# owner 2026-10-22: one team clock for "today", Overdue and the goals week (the team works on Bangkok / Vietnam time)
TZ = ZoneInfo("Asia/Bangkok")

GROUPS = {"output": "Output", "pipeline": "Pipeline", "growth": "Growth", "money": "Money"}
# id: (label, group, kind, source). kind: "flow" = counted inside the period; "level" = where it stands now.
METRICS = {
    "normal_reels": ("Normal Reels posted", "output", "flow", "Zernio (Reels not logged as Trial)"),
    "trial_reels": ("Trial Reels posted", "output", "flow", "Logged: Zernio can't tell Trial from Normal"),
    "stories": ("Stories posted", "output", "flow", "Zernio when posted through it, plus logged"),
    "carousels": ("Carousels posted", "output", "flow", "Zernio when posted through it, plus logged"),
    "ecs_made": ("ECs made", "pipeline", "flow", "EC cards (Reels page)"),
    "ecs_original": ("Original ECs", "pipeline", "flow", "EC cards not adapted from a market source"),
    "ecs_remix": ("Remix ECs", "pipeline", "flow", "EC cards adapted from a market source"),
    "clusters_tested": ("Verticals tested", "pipeline", "flow", "Stage A tests started (distinct verticals)"),
    "tests_decided": ("Tests decided", "pipeline", "flow", "Your calls and Failed marks on tests"),
    "accounts_created": ("Accounts created", "growth", "flow", "Accounts page"),
    "accounts_qualified": ("Accounts qualified", "growth", "level", "Tests record (now)"),
    "accounts_roles": ("Accounts with role + Stage A set up", "growth", "level", "Tests record (now)"),
    "accounts_producing": ("Accounts in Production", "growth", "level", "Tests record (now)"),
    "views": ("Views", "growth", "flow", "Zernio (Reels published in the period)"),
    "profile_visits": ("Profile visits", "growth", "flow", "Funnel"),
    "link_clicks": ("Link clicks", "growth", "flow", "Funnel (bio / bridge)"),
    "subs": ("New subscribers", "money", "flow", "HoleAI chatting stats"),
    "first_buyers": ("First buyers", "money", "flow", "HoleAI chatting stats"),
    "whales": ("New whales", "money", "flow", "HoleAI (fans crossing the whale spend)"),
    "net": ("NET", "money", "flow", "HoleAI chatting stats"),
}
# The roadmap Macro each metric serves (owner 2026-10-14: tie the Macro roadmap to the OKRs / KPIs). An objective can name
# its own Macro; otherwise its key results sit on their metric's Macro.
METRIC_MACRO = {"accounts_created": "3", "accounts_qualified": "3", "accounts_roles": "3.5", "clusters_tested": "4",
                "tests_decided": "4", "accounts_producing": "5", "ecs_made": "5", "ecs_original": "5", "ecs_remix": "5",
                "normal_reels": "5", "trial_reels": "5", "stories": "5", "carousels": "5", "views": "6",
                "profile_visits": "7", "link_clicks": "7", "subs": "8", "first_buyers": "9", "whales": "9", "net": "10"}
# Suggested key results per Macro, from its exit KPI in 20K - NEW (the owner edits the numbers).
SUGGEST = {
    "1": [("accounts_created", 1, "tracking and the first account set up")],
    "2": [("ecs_made", 6, "the first qualification package: 3 ECs × 2 RVs (Test design)")],
    "3": [("accounts_qualified", 3, "exit: 3 qualified accounts (owner rule)"), ("accounts_created", 2, "spares in case one fails")],
    "3.5": [("accounts_roles", 3, "each qualified account gets its role and a Stage A test")],
    "4": [("clusters_tested", 3, "one Stage A vertical per Tester account"), ("ecs_made", 6, "3 ECs × 2 RVs per Stage A (Test design)"),
          ("tests_decided", 3, "read and decide each Stage A")],
    "5": [("accounts_producing", 1, "a Stage A PASS starts Production"), ("ecs_made", 36, "fresh Stage B ECs"),
          ("ecs_original", 24, "new stories"), ("ecs_remix", 12, "coherent remixes"), ("normal_reels", 90, "3 Normal Reels a day")],
    "6": [("views", 250000, "Gate 7 needs ≥250K source-line views")],
    "7": [("link_clicks", 500, "Gate 7: ≥500 attributable Platform visits"), ("profile_visits", 2000, "Gate 6 sample: 200 per version")],
    "8": [("subs", 100, "≥400 subscribers per 1M views")],
    "9": [("first_buyers", 20, "≥48 first buyers per 1M views"), ("whales", 5, "fans over the whale spend")],
    "10": [("net", 5000, "30-day economics")], "11": [("net", 10000, "capacity toward $20K")],
    "12": [("net", 20000, "$20K Platform NET in a calendar month")],
}

OS_UNIT = {"normal_reels": "day", "trial_reels": "day", "stories": "day", "carousels": "week"}
OS_DEFAULTS = {"healthy": {"normal_reels": 3, "trial_reels": 0, "stories": 3, "carousels": 3},
               "repair": {"normal_reels": 2, "trial_reels": 0, "stories": 3, "carousels": 3}}
REMIX_ORIGINS = {"adapted", "remix", "source_copy", "copied", "direct_copy"}
CAROUSEL_SCOPES = {"shared", "account_specific"}
_MEM: dict = {}


# ---------------- stored settings ----------------
def _load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("account_os", {})
    d.setdefault("okrs", {})
    d.setdefault("log", [])
    return d


def _save(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE)
    _MEM.clear()


def _cache_load() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cache_save(c: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, CACHE)


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


# ---------------- periods ----------------
def week_bounds(day: date | None = None) -> tuple[datetime, datetime]:
    d = day or datetime.now(TZ).date()
    start = datetime.combine(d - timedelta(days=d.weekday()), datetime.min.time(), TZ)
    return start, start + timedelta(days=7)


def month_bounds(key: str) -> tuple[datetime, datetime]:
    y, m = (int(x) for x in key.split("-"))
    start = datetime(y, m, 1, tzinfo=TZ)
    return start, datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ)


def _month_of_week(ws: datetime) -> str:
    thu = ws + timedelta(days=3)  # the week belongs to the month holding its Thursday (ISO)
    return f"{thu.year}-{thu.month:02d}"


def _frac(start: datetime, end: datetime, now: datetime) -> float:
    return max(0.0, min(1.0, (now - start).total_seconds() / max(1.0, (end - start).total_seconds())))


def _in(ts, start: datetime, end: datetime) -> bool:
    if not ts:
        return False
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        try:
            t = datetime.strptime(str(ts)[:24], "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=TZ)
    return start <= t < end


# ---------------- accounts and their cadence ----------------
def _progress() -> list[dict]:
    try:
        import operating_state as O
        _MEM["build"] = O.build()
        return _MEM["build"].get("account_progress") or []
    except Exception:
        return []


def _stories_hold() -> dict | None:
    """v175 (2026-10-25): Vincent's Stories hold (core/stories.py hold(), state/stories_hold.json). While it is on every
    Stories target here is 0, as on the Stories page; the saved per-day settings stay as they are for when he lifts it."""
    try:
        import stories as STO
        return STO.hold()
    except Exception:
        return None


def _accounts(progress: list[dict] | None = None) -> list[dict]:
    """Active accounts with their place (from the operating record) and their cadence settings."""
    import funnels as F
    held = _stories_hold()
    prog = {r["id"]: r for r in (progress if progress is not None else _progress())}
    cfg = _load()["account_os"]
    out = []
    for p in F.profiles():
        if p.get("discarded") or p.get("archived") or p.get("platform", "instagram") != "instagram":
            continue
        row = prog.get(p["id"]) or {}
        column = row.get("column") or "qualifying"
        mode = "repair" if "repair" in str(p.get("mode") or p.get("account_mode") or "").lower() else "healthy"
        own = cfg.get(p["id"]) or {}
        enabled = own.get("enabled") if own.get("enabled") is not None else column in ("qualified", "stage_a", "production")
        values = {k: (_num(own.get(k)) if _num(own.get(k)) is not None else OS_DEFAULTS[mode][k]) for k in OS_UNIT}
        out.append({"id": p["id"], "handle": "@" + (p.get("ig_handle") or p["id"]), "column": column, "mode": mode,
                    "enabled": bool(enabled), "values": values, "custom": {k: own[k] for k in OS_UNIT if k in own},
                    "defaults": OS_DEFAULTS[mode],
                    "weekly": {k: (0 if (held and k == "stories") else (v * 7 if OS_UNIT[k] == "day" else v)) for k, v in values.items()}})
        if held:
            out[-1]["stories_hold"] = True  # v175: Stories target 0 while Vincent's hold is on
        if _shared_carousels_enabled():
            out[-1]["carousel_scope"] = own.get("carousel_scope", "shared")
    return out


def _shared_carousels_enabled() -> bool:
    # This is the owner's operating override, not a change to other agencies.
    try:
        from . import owner_workflow as OW
    except ImportError:
        import owner_workflow as OW
    return OW.enabled()


def carousel_view(value: dict) -> dict:
    """Project shared production separately from observed account placements.

    Also adapts old cached observations without refreshing providers or writing
    state. Published totals and account cadence remain exactly as observed.
    Asset readiness is recorded on Weekly tasks, never inferred from posting.
    """
    if not _shared_carousels_enabled():
        return value
    out = copy.deepcopy(value)
    accounts = out.get("accounts_os") or []
    groups = {}
    for account in accounts:
        scope = account.setdefault("carousel_scope", "shared")
        target = (account.get("weekly") or {}).get("carousels", 0)
        if not account.get("enabled") or target <= 0:
            continue
        key = "shared" if scope == "shared" else "account:" + account["id"]
        group = groups.setdefault(key, {"id": key, "scope": scope, "target": 0, "accounts": [], "handles": []})
        group["target"] = max(group["target"], target)
        group["accounts"].append(account["id"])
        group["handles"].append(account["handle"])
    for row in out.get("output") or []:
        if row.get("metric") == "carousels":
            row["label"] = "Carousel placements posted"
            row["production"] = {"target": sum(g["target"] for g in groups.values()),
                                 "actual": None, "groups": list(groups.values())}
    out["behind"] = [s.replace("Carousels posted", "Carousel placements posted") for s in out.get("behind", [])]
    return out


# ---------------- actuals ----------------
def _kind_of(post: dict) -> str:
    mt = str(post.get("media_type") or "").lower()
    if "story" in mt:
        return "stories"
    if "carousel" in mt or "album" in mt:
        return "carousels"
    if mt == "image":
        return "other"  # a single-image feed post is not a goal output
    return "reels"


def _output_actuals(accounts: list[dict], start: datetime, end: datetime, log: list[dict]) -> tuple[dict, dict, list]:
    """Per account: normal / trial Reels, stories, carousels and views in [start, end). Zernio counts what goes through it;
    logged entries add what doesn't (a logged post id Zernio already has is not counted twice)."""
    import zernio_insights as Z
    per, views, gaps = {}, {}, []
    for a in accounts:
        pid = a["id"]
        mine = [e for e in log if e.get("profile_id") == pid]
        trial_ids = {str(e["post_id"]) for e in mine if e.get("kind") == "trial_reels" and e.get("post_id")}
        counts = {k: 0 for k in OS_UNIT}
        seen = set()
        try:
            posts = _MEM.get(("z", pid)) or Z.output_posts(pid, 45)["posts"]  # owner 2026-10-22: Stories + carousels too
            _MEM[("z", pid)] = posts
        except Exception:
            posts = None
            gaps.append(f"{a['handle']}: Zernio not connected")
        v = 0.0
        for p in posts or []:
            if not _in(p.get("published_at"), start, end):
                continue
            ids = {str(x) for x in (p.get("id"), p.get("late_post_id")) if x}
            seen |= ids
            k = _kind_of(p)
            if k == "reels":
                counts["trial_reels" if ids & trial_ids else "normal_reels"] += 1
                v += _num((p.get("metrics") or {}).get("views")) or 0
            elif k in counts:
                counts[k] += 1
        for e in mine:
            if e.get("kind") not in counts or not _in(e.get("at"), start, end):
                continue
            if e.get("post_id") and str(e["post_id"]) in seen:
                continue  # Zernio already counted it (a trial id only re-labels it above)
            counts[e["kind"]] += int(_num(e.get("n")) or 1)
        per[pid] = counts
        views[pid] = v if posts is not None else None
    return per, views, gaps


def _ec_actuals(start: datetime, end: datetime, cache: dict) -> dict:
    try:
        cards = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except (OSError, ValueError, AttributeError):
        cards = []
    seen = cache.setdefault("ec_seen", {})
    now = datetime.now(TZ).isoformat(timespec="seconds")
    first = not seen
    out = {"ecs_made": 0, "ecs_original": 0, "ecs_remix": 0}
    for c in cards:
        cid = str(c.get("id") or "")
        if not cid:
            continue
        if cid not in seen:  # EC cards carry no creation time: first seen = made (seeded from updated_at on first run)
            seen[cid] = (c.get("created_at") or c.get("updated_at") or now) if first else (c.get("created_at") or now)
        if _in(seen[cid], start, end):
            out["ecs_made"] += 1
            out["ecs_remix" if str(c.get("material_origin") or "").lower() in REMIX_ORIGINS else "ecs_original"] += 1
    return out


def _test_actuals(start: datetime, end: datetime) -> dict:
    import state as S
    import funnels as F
    clusters, decided = set(), 0
    for c in S.get_campaigns():
        if c.get("evidence_domain") not in (None, "reel"):
            continue
        if c.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair") and _in(c.get("created"), start, end):
            sc = c.get("strategy_cluster") or {}
            clusters.add(str(sc.get("label") or sc.get("id") or c.get("id")) if isinstance(sc, dict) else str(sc))
        dec = ((c.get("qualification_read") or {}).get("decision") or {}).get("at")
        failed = (c.get("failed") or {}).get("at")
        decided += int(_in(dec, start, end)) + int(_in(failed, start, end) and not _in(dec, start, end))
    created = sum(1 for p in F.profiles(include_archived=True) if _in(p.get("created"), start, end))
    return {"clusters_tested": len(clusters), "tests_decided": decided, "accounts_created": created}


def _funnel_actuals(accounts: list[dict], start: datetime, end: datetime, now: datetime) -> dict:
    import funnels as F
    days = max(1, int((min(now, end) - start).total_seconds() // 86400) + 1)
    out = {}
    for a in accounts:
        try:
            vals = F._funnel_step_values(F.profile_funnel(a["id"], window_days=days))
        except Exception:
            vals = {}
        out[a["id"]] = {"profile_visits": _num(vals.get("profile_visits")), "link_clicks": _num(vals.get("link_clicks"))}
    return out


def _money_actuals(start: datetime, end: datetime) -> dict | None:
    """R-NET (staged by PC Claude 2026-11-07, leak audit, Vincent "Yes, fix all"): NET from the Stacked ledger, the number the Goals
    banner shows (core/stacked_month.net_between); subscribers and first buyers from Stacked (core/stacked_fans.between, R-RENEWAL);
    whales still from the chat stats when they answer (None otherwise). The old link-attributed chat-stats NET showed $0."""
    out = {"subs": None, "first_buyers": None, "net": None, "whales": None}
    e = min(end, datetime.now(TZ))
    try:
        import stacked_month as SM
        v, _ = SM.net_between(start, e)
        out["net"] = round(float(v), 2) if v is not None else None
    except Exception:  # noqa: BLE001
        pass
    try:
        import stacked_fans as SF
        for k in ("subs", "first_buyers"):
            out[k] = SF.between(k, start, e)[0]
    except Exception:  # noqa: BLE001
        pass
    try:
        import polaris as PL
        chat = PL._chatting(start.astimezone(timezone.utc), e.astimezone(timezone.utc))
        w = chat.get("whales") or {}
        out["whales"] = w.get("new") if isinstance(w, dict) else None
    except Exception:  # noqa: BLE001
        pass
    return None if all(v is None for v in out.values()) else out


def _period_actuals(accounts, start, end, now, log, cache) -> dict:
    """Every metric for one period: business totals and, for account metrics, per account."""
    per, views, gaps = _output_actuals(accounts, start, end, log)
    fun = _funnel_actuals(accounts, start, end, now)
    tot = {k: sum(per[a["id"]][k] for a in accounts) for k in OS_UNIT}
    tot["views"] = sum(v for v in views.values() if v) if any(v is not None for v in views.values()) else None
    for k in ("profile_visits", "link_clicks"):
        vals = [fun[a["id"]][k] for a in accounts if fun[a["id"]][k] is not None]
        tot[k] = sum(vals) if vals else None
    tot.update(_ec_actuals(start, end, cache))
    tot.update(_test_actuals(start, end))
    money = _money_actuals(start, end)
    if money is None:
        gaps.append("chatting stats (HoleAI) not reachable: subscribers, buyers, whales and NET unknown")
    tot.update(money or {"subs": None, "first_buyers": None, "net": None, "whales": None})
    by_acct = {a["id"]: {**per[a["id"]], "views": views[a["id"]], **fun[a["id"]]} for a in accounts}
    return {"total": tot, "by_account": by_acct, "gaps": gaps}


# ---------------- the weekly view ----------------
def _status(actual, target, expected, frac, unit_days: float = 7.0) -> str:
    if target is None or target <= 0:
        return "no_target"
    if actual is None:
        return "unknown"
    if actual >= target:
        return "done"
    if frac * unit_days >= 1 and actual < expected * 0.85 and expected - actual >= 1:
        return "behind"
    return "on_pace"


def view(week: str | None = None, max_age: float = 300) -> dict:
    """This week's (or the given week's) targets and actuals: Account OS output per account, this month's key results."""
    ws, we = week_bounds(date.fromisoformat(week) if week else None)
    key = ws.date().isoformat()
    hit = _MEM.get(("view", key))
    if hit and time.time() - hit[0] < max_age:
        return carousel_view(hit[1])
    cache = _cache_load()
    if max_age > 0 and (cache.get("views") or {}).get(key) and time.time() - cache["views"][key][0] < max_age:
        _MEM[("view", key)] = tuple(cache["views"][key])
        return carousel_view(cache["views"][key][1])
    for k in [k for k in _MEM if isinstance(k, tuple) and k[0] == "z"]:
        _MEM.pop(k, None)  # fresh Zernio reads for each recompute
    now = datetime.now(TZ)
    st = _load()
    prog = _progress()
    accounts = _accounts(prog)
    mkey = _month_of_week(ws)
    ms, me = month_bounds(mkey)
    dim = (me - ms).days
    wfrac, mfrac = _frac(ws, we, now), _frac(ms, me, now)
    log = st["log"]
    wk = _period_actuals(accounts, ws, we, now, log, cache)
    mo = _period_actuals(accounts, ms, me, now, log, cache)
    levels = {"accounts_qualified": sum(1 for r in prog if (r.get("macro") or 0) >= 3),
              "accounts_roles": sum(1 for r in prog if (r.get("macro") or 0) >= 4),
              "accounts_producing": sum(1 for r in prog if (r.get("macro") or 0) >= 5)}

    # Output: Account OS cadence (enabled accounts), totals with each account under it.
    output = []
    on = [a for a in accounts if a["enabled"]]
    for m in OS_UNIT:
        rows = []
        for a in accounts:
            t = a["weekly"][m] if a["enabled"] else 0
            act = wk["by_account"][a["id"]][m]
            rows.append({"id": a["id"], "handle": a["handle"], "enabled": a["enabled"], "target": t, "actual": act,
                         "expected": round(t * wfrac, 1), "status": _status(act, t, t * wfrac, wfrac) if a["enabled"] else "off"})
        tgt = sum(a["weekly"][m] for a in on)
        act = wk["total"][m]
        output.append({"metric": m, "label": METRICS[m][0], "per": OS_UNIT[m], "target": tgt, "actual": act,
                       "expected": round(tgt * wfrac, 1), "status": _status(act, tgt, tgt * wfrac, wfrac), "accounts": rows})
        if m == "stories" and any(a.get("stories_hold") for a in accounts):  # v175
            output[-1]["hold"] = ("Stories on hold (Vincent): every Stories target is 0 until he lifts it; "
                                  "the saved per-day settings are unused until then.")

    # Key results: this month's OKRs; weekly target = monthly × 7 / days in month (flow), or the month target (level).
    objectives = (st["okrs"].get(mkey) or {}).get("objectives") or []
    krs = []
    for o in objectives:
        for kr in o.get("krs") or []:
            m = kr.get("metric")
            if m not in METRICS:
                continue
            label, group, kind, _src = METRICS[m]
            target = _num(kr.get("target"))
            acct = kr.get("account") or None

            def pick(period):
                if kind == "level":
                    return levels.get(m)
                if acct:
                    return (period["by_account"].get(acct) or {}).get(m)
                return period["total"].get(m)
            if kind == "level":
                wt, wa, ma = target, pick(wk), pick(mo)
                status = _status(ma, target, (target or 0) * mfrac, mfrac, dim)
            else:
                wt = round((target or 0) * 7 / dim, 1)
                wa, ma = pick(wk), pick(mo)
                status = _status(wa, wt, wt * wfrac, wfrac)
            krs.append({"objective_id": o.get("id"), "objective": o.get("title"), "id": kr.get("id"), "metric": m,
                        "macro": o.get("macro") or METRIC_MACRO.get(m),
                        "label": label, "group": group, "kind": kind, "account": acct,
                        "account_handle": next((a["handle"] for a in accounts if a["id"] == acct), None),
                        "month_target": target, "month_actual": ma, "week_target": wt, "week_actual": wa,
                        "expected": round((wt or 0) * (mfrac if kind == "level" else wfrac), 1), "status": status,
                        "unit": "$" if m == "net" else None})
    behind = [f"{r['label']} {r['actual']:g} of {r['target']:g}" for r in output if r["status"] == "behind"] + \
             [f"{k['label']}{' (' + k['account_handle'] + ')' if k['account_handle'] else ''} {k['week_actual'] if k['kind'] == 'flow' else k['month_actual']} "
              f"of {k['week_target'] if k['kind'] == 'flow' else k['month_target']}" for k in krs if k["status"] == "behind"]
    out = {"week": {"start": key, "end": (we - timedelta(days=1)).date().isoformat(),
                    "label": f"{ws:%a %b} {ws.day} – {we - timedelta(days=1):%a %b} {(we - timedelta(days=1)).day}",
                    "day": min(7, int((now - ws).total_seconds() // 86400) + 1) if ws <= now < we else (7 if now >= we else 0),
                    "elapsed_pct": round(wfrac * 100), "current": ws <= now < we},
           "month": {"key": mkey, "label": ms.strftime("%B %Y"), "elapsed_pct": round(mfrac * 100), "days": dim},
           "output": output, "key_results": krs, "objectives": objectives, "behind": behind,
           "gaps": sorted(set(wk["gaps"])), "accounts_os": accounts, "okrs": st["okrs"],
           "by_macro": _by_macro(krs), "current_macro": _current_macro(),
           "macros": _macros(), "suggest": {k: [{"metric": m, "target": t, "note": n} for m, t, n in v] for k, v in SUGGEST.items()},
           "metrics": [{"id": k, "label": v[0], "group": v[1], "group_label": GROUPS[v[1]], "kind": v[2], "source": v[3]}
                       for k, v in METRICS.items()],
           "log": sorted(log, key=lambda e: str(e.get("at")), reverse=True)[:40],
           "computed_at": now.isoformat(timespec="seconds")}
    out = carousel_view(out)
    cache.setdefault("views", {})[key] = [time.time(), out]
    cache["views"] = dict(sorted(cache["views"].items())[-6:])
    _cache_save(cache)
    _MEM[("view", key)] = (time.time(), out)
    return out


def _by_macro(krs: list[dict]) -> dict:
    out: dict = {}
    for k in krs:
        b = out.setdefault(str(k.get("macro") or ""), {"krs": 0, "behind": 0, "done": 0, "items": []})
        b["krs"] += 1
        b["behind"] += k["status"] == "behind"
        b["done"] += k["status"] == "done"
        b["items"].append({"label": k["label"], "status": k["status"], "kind": k["kind"],
                           "actual": k["week_actual"] if k["kind"] == "flow" else k["month_actual"],
                           "target": k["week_target"] if k["kind"] == "flow" else k["month_target"]})
    return out


def _macros() -> list[dict]:
    try:
        import operating_state as O
        return [{"n": m["n"], "name": m["name"], "short": m["short"]} for m in O.MACROS]
    except Exception:
        return []


def _current_macro() -> str | None:
    b = _MEM.get("build")
    return ((b or {}).get("macro") or {}).get("n")


def cached_view() -> dict | None:
    """The current week from the shared cache only (no provider calls): for Today's tasks and the Codex brief."""
    key = week_bounds()[0].date().isoformat()
    hit = (_cache_load().get("views") or {}).get(key)
    return carousel_view(hit[1]) if hit else None


# ---------------- writes ----------------
def set_account_os(profile_id: str, values: dict | None = None, enabled: bool | None = None) -> dict:
    import funnels as F
    if not F.profile(profile_id):
        raise ValueError("unknown account")
    d = _load()
    own = d["account_os"].setdefault(profile_id, {})
    for k, v in (values or {}).items():
        if k == "carousel_scope" and _shared_carousels_enabled():
            if v in (None, ""):
                own.pop(k, None)
            elif isinstance(v, str) and v in CAROUSEL_SCOPES:
                own[k] = v
            else:
                raise ValueError("carousel_scope must be shared or account_specific")
            continue
        if k not in OS_UNIT:
            raise ValueError(f"unknown cadence {k}")
        if v in (None, ""):
            own.pop(k, None)
            continue
        n = _num(v)
        if n is None or not 0 <= n <= 50:
            raise ValueError(f"{k} must be a number from 0 to 50")
        own[k] = n
    if enabled is not None:
        own["enabled"] = bool(enabled)
    _save(d)
    _invalidate()
    return own


def set_okrs(month: str, objectives: list) -> dict:
    import funnels as F
    try:
        month_bounds(month)
    except (ValueError, TypeError):
        raise ValueError("month must be YYYY-MM") from None
    if not isinstance(objectives, list) or len(objectives) > 6:
        raise ValueError("at most 6 objectives")
    clean = []
    for i, o in enumerate(objectives, 1):
        title = str((o or {}).get("title") or "").strip()[:200]
        if not title:
            raise ValueError(f"objective {i} needs a title")
        krs = []
        for j, kr in enumerate(o.get("krs") or [], 1):
            m = kr.get("metric")
            if m not in METRICS:
                raise ValueError(f"objective {i}, key result {j}: pick a metric")
            t = _num(kr.get("target"))
            if t is None or t < 0:
                raise ValueError(f"objective {i}, key result {j}: target must be 0 or more")
            acct = kr.get("account") or None
            if acct and not F.profile(acct):
                raise ValueError(f"objective {i}, key result {j}: unknown account")
            krs.append({"id": str(kr.get("id") or uuid.uuid4().hex[:8]), "metric": m, "target": t, "account": acct})
        if len(krs) > 8:
            raise ValueError(f"objective {i}: at most 8 key results")
        macro = str(o.get("macro") or "").strip() or None
        if macro and macro not in SUGGEST:
            raise ValueError(f"objective {i}: unknown Macro {macro}")
        clean.append({"id": str(o.get("id") or uuid.uuid4().hex[:8]), "title": title, "macro": macro, "krs": krs})
    d = _load()
    d["okrs"][month] = {"objectives": clean, "updated": datetime.now(TZ).isoformat(timespec="seconds")}
    _save(d)
    _invalidate()
    return d["okrs"][month]


def log_post(profile_id: str, kind: str, n: int = 1, post_id: str | None = None, at: str | None = None, by: str = "owner") -> dict:
    import funnels as F
    if not F.profile(profile_id):
        raise ValueError("unknown account")
    if kind not in OS_UNIT:
        raise ValueError("kind must be " + ", ".join(OS_UNIT))
    n = _num(n)
    n = 1 if n is None else int(n)
    if not 1 <= n <= 50:
        raise ValueError("count must be 1 to 50")
    e = {"id": uuid.uuid4().hex[:10], "profile_id": profile_id, "kind": kind, "n": n,
         "post_id": str(post_id).strip()[:80] if post_id else None,
         "at": at or datetime.now(TZ).isoformat(timespec="seconds"), "by": str(by)[:40]}
    d = _load()
    d["log"] = (d["log"] + [e])[-2000:]
    _save(d)
    _invalidate()
    return e


def unlog(entry_id: str) -> None:
    d = _load()
    before = len(d["log"])
    d["log"] = [e for e in d["log"] if e.get("id") != entry_id]
    if len(d["log"]) == before:
        raise ValueError("log entry not found")
    _save(d)
    _invalidate()


def _invalidate() -> None:
    _MEM.clear()
    c = _cache_load()
    if c.get("views"):
        c["views"] = {}
        _cache_save(c)


def weekly_push(log=print) -> bool:
    """Monday (New York): one push with the week's targets. Recorded only when it went out."""
    now = datetime.now(TZ)
    key = week_bounds()[0].date().isoformat()
    c = _cache_load()
    if now.weekday() != 0 or now.hour < 7 or c.get("pushed_week") == key:
        return False
    v = view(max_age=0)
    parts = [f"{r['label'].replace(' posted', '')} {r['target']:g}" for r in v["output"] if r["target"]]
    parts += [f"{k['label']} {k['week_target']:g}" for k in v["key_results"] if k["kind"] == "flow" and k["week_target"]]
    if not parts:
        return False
    import notify as N
    if N.push(f"This week's targets ({v['week']['label']})", " · ".join(parts)[:300], tag="goals-week", log=log):
        c = _cache_load()
        c["pushed_week"] = key
        _cache_save(c)
        return True
    return False


# ---------------- CLI (Codex) ----------------
def _profile(ref: str) -> dict:
    import funnels as F
    ref = str(ref or "").strip().lstrip("@").lower()
    hits = [p for p in F.profiles(include_archived=True)
            if ref in (str(p.get("id", "")).lower(), str(p.get("ig_handle") or "").lower())]
    if not hits:
        raise SystemExit(f"no account {ref!r}")
    return sorted(hits, key=lambda p: bool(p.get("archived") or p.get("discarded")))[0]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m core.goals", description="Weekly KPIs and monthly OKRs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("week"); s.add_argument("--week"); s.add_argument("--fresh", action="store_true")
    s = sub.add_parser("log"); s.add_argument("--account", required=True); s.add_argument("--kind", required=True)
    s.add_argument("--n", type=int, default=1); s.add_argument("--post"); s.add_argument("--at")
    s = sub.add_parser("os"); s.add_argument("--account", required=True); s.add_argument("values", nargs="*")
    s.add_argument("--on", action="store_true"); s.add_argument("--off", action="store_true")
    s = sub.add_parser("okrs"); s.add_argument("--month", required=True); s.add_argument("--file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "week":
            v = view(a.week, max_age=0 if a.fresh else 300)
            print(f"Week {v['week']['label']} · day {v['week']['day']} of 7 ({v['week']['elapsed_pct']}%) · {v['month']['label']}")
            for r in v["output"]:
                print(f"  {r['label']}: {r['actual']} / {r['target']:g} ({r['status']})")
            for k in v["key_results"]:
                print(f"  KR {k['label']}{' ' + k['account_handle'] if k['account_handle'] else ''}: week {k['week_actual']} / {k['week_target']} · "
                      f"month {k['month_actual']} / {k['month_target']:g} ({k['status']})")
            for g in v["gaps"]:
                print("  ! " + g)
        elif a.cmd == "log":
            p = _profile(a.account)
            print(json.dumps(log_post(p["id"], a.kind, a.n, a.post, a.at, by="codex")))
        elif a.cmd == "os":
            p = _profile(a.account)
            vals = dict(x.split("=", 1) for x in a.values)
            print(json.dumps(set_account_os(p["id"], vals, True if a.on else False if a.off else None)))
        elif a.cmd == "okrs":
            if a.file:
                print(json.dumps(set_okrs(a.month, json.loads(Path(a.file).read_text(encoding="utf-8"))), indent=1))
            else:
                print(json.dumps(_load()["okrs"].get(a.month) or {"objectives": []}, indent=1))
    except ValueError as exc:
        raise SystemExit(str(exc))


if __name__ == "__main__":
    main()
