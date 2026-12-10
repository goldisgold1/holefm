"""Week dashboard (Vincent 2026-11-06: "Build it", after "how will we run the stuff ... or we have a weekly dashboard").

One page for the weekly CEO + COO loop: EOS Integrator (Elle runs the meeting), Amazon WBR (steer by controllable INPUT metrics,
each with one owner and a target), Toyota kaizen (one fix a week through the Monday rule window), service levels on every handoff.
This module only READS the state the other modules write (volume_regulator, supply_need, account_pool, setup_watch, sensors_watch,
wake_items, question_defaults, reel_posts, episode_cards, reel_observations, campaigns, system_tracker, rules_of_record, ...);
it adds its own small files for the meeting: week_issues.json (decisions + owners), week_reviews.json (review done),
week_scorecard_history.json (one row per ICT week, for the 4-week trends).

CLI: python -m core.week_scorecard [build|show]   (reels-week.timer runs build every 15 min)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
OUT = STATE / "week_scorecard.json"
HIST = STATE / "week_scorecard_history.json"
ISSUES = STATE / "week_issues.json"
REVIEWS = STATE / "week_reviews.json"
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "Build it" (the Week dashboard)'
WHO = {"ceo": "Vincent", "coo": "Elle"}
US_FIT_BAR = 70
JOBS_CAP_DAY = 50
_MEMO = {"at": 0.0, "data": None}


# ------------------------------------------------------------------------------------------------ helpers
def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def week_bounds(now: datetime | None = None, offset: int = 0) -> dict:
    now = now or datetime.now(timezone.utc)
    loc = now.astimezone(ICT)
    mon = (loc - timedelta(days=loc.weekday())).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=7 * offset)
    sun = mon + timedelta(days=6)
    y, w, _ = mon.isocalendar()
    return {"start": mon, "end": mon + timedelta(days=7), "iso": f"{y}-W{w:02d}",
            "label": f"{mon:%b} {mon.day} - {sun:%b} {sun.day}" if mon.month != sun.month else f"{mon:%b} {mon.day}-{sun.day}"}


def _in(d: datetime | None, wk: dict) -> bool:
    return bool(d) and wk["start"] <= d < wk["end"]


def _st(value, green, yellow, higher=True) -> tuple[str, str]:
    """status + word from a number; higher=True means bigger is better."""
    if value is None:
        return "grey", "Not measured"
    ok = value >= green if higher else value <= green
    near = value >= yellow if higher else value <= yellow
    return ("green", "On target") if ok else (("yellow", "Close") if near else ("red", "Behind"))


# bullet-chart bands, one source for the status and the chart: goal (target marker), green from, yellow from, unit, scale max
BANDS = {"handles": (10, 10, 7, "", 12), "new_creators": (5, 5, 3, "", 10), "supply": (2, 2, 1, "wk", 4), "accounts": (2, 2, 1, "", 3),
         "reels": (100, 90, 60, "%", 100), "pass_rate": (70, 70, 55, "%", 100), "posts": (100, 100, 90, "%", 100),
         "approvals": (100, 90, 70, "%", 100), "tests": (100, 100, 80, "%", 100), "questions": (100, 100, 80, "%", 100)}


def _owner(key: str, default: str = "") -> str:
    """org-1203: a scorecard row's owner comes from state/business_map.json (the one owner list)."""
    try:
        try:
            from core import business_map as _BMO
        except ImportError:
            import business_map as _BMO
        return _BMO.owner_label("scores", key, default) or default
    except Exception:  # noqa: BLE001
        return default


def _sb(key, value, goal=None):
    g = BANDS[key]
    green = goal if goal is not None else g[1]
    return _st(value, green, min(g[2], green))


def _pct(a, b):
    return round(100.0 * a / b) if b else None


# ------------------------------------------------------------------------------------------------ input metrics
def _handles(wk, now):
    sn = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    prod = {k: v for k, v in sn.items() if v.get("kind") == "production"}
    if not prod:
        return {"value": None, "why": "no Production cluster"}
    per = {k: int(v.get("assigned_handles") or 0) for k, v in prod.items()}
    low = min(per.values())
    return {"value": low, "value_label": f"{low} (lowest)", "detail": " · ".join(f"{k} {n}" for k, n in sorted(per.items())),
            "status": _sb("handles", low), "per": per}


def _new_creators(wk, now):
    rw = (_load("research_workspace.json", {}) or {}).get("creators") or {}
    rows = list(rw.values()) if isinstance(rw, dict) else rw
    added = [r for r in rows if isinstance(r, dict) and _in(_ts(r.get("added_at")), wk)]
    stage_a = [r for r in added if "stage_a_new_creator" in str(r.get("notes") or "")]
    log = _load("source_adds.json", {}) or {}
    adds = log.get("adds") if isinstance(log, dict) else log
    for a in adds or []:
        if isinstance(a, dict) and str(a.get("target") or "").lower() in ("stage_a", "stage a") and _in(_ts(a.get("at")), wk):
            h = str(a.get("handle") or "")
            if h and not any(str(r.get("handle")) == h for r in stage_a):
                stage_a.append({"handle": h})
    n = len(stage_a)
    return {"value": n, "value_label": f"{n} this week", "detail": f"{len(added)} creators added in all (clusters + Stage A)",
            "status": _sb("new_creators", n)}


def _supply(wk, now):
    sn = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    rows = {k: v for k, v in sn.items() if v.get("kind") in ("production", "in_test")}
    if not rows:
        return {"value": None, "why": "no Production or in-test cluster"}
    per = {k: float(v.get("weeks_left") or 0) for k, v in rows.items()}
    low = min(per.values())
    return {"value": round(low, 1), "value_label": f"{low:.1f} wk (lowest)",
            "detail": " · ".join(f"{k} {w:.1f}" for k, w in sorted(per.items())), "status": _sb("supply", low)}


def _accounts(wk, now):
    ap = _load("account_pool.json", {}) or {}
    live = [a for a in ap.get("accounts") or [] if a.get("role") == "in use" and a.get("tests")]
    ready, target = int(ap.get("ready") or 0), int(ap.get("target") or 2)
    return {"value": ready, "value_label": f"{len(live)} live · {ready}/{target} spares",
            "detail": f"{len(ap.get('accounts') or [])} accounts in the pool", "status": _sb("accounts", ready, goal=target), "goal": target}


def _reels(wk, now):
    vr = _load("volume_regulator.json", {}) or {}
    rows = vr.get("rows") or []
    exp = sum(int(r.get("expected_by_now") or 0) for r in rows)
    got = sum(int(r.get("posted_or_scheduled") or 0) for r in rows)
    plan = sum(int(r.get("plan") or 0) for r in rows)
    p = _pct(got, exp)
    causes = [c.get("text") for r in rows for c in (r.get("causes") or []) if c.get("text")]
    return {"value": p, "value_label": f"{got} of {plan} ({p if p is not None else '-'}% of due)",
            "detail": "; ".join(causes[:3]) or "no shortfall", "status": _sb("reels", p), "plan": plan, "done": got}


def _pass_rate(wk, now):
    cards = (_load("episode_cards.json", {}) or {}).get("cards") or []
    passed = failed = 0
    for c in cards:
        for v in c.get("variants") or []:
            if _in(_ts(v.get("completed_at")), wk):
                if v.get("qa_status") == "passed":
                    passed += 1
                elif v.get("qa_status") in ("failed", "rejected"):
                    failed += 1
    obs = (_load("reel_observations.json", {}) or {}).get("records") or {}
    us_ok = us_n = 0
    for r in (obs.values() if isinstance(obs, dict) else obs):
        u = (r or {}).get("prepub_us_fit") if isinstance(r, dict) else None
        if isinstance(u, dict) and isinstance(u.get("score"), (int, float)):
            at = _ts(u.get("at") or r.get("saved_at") or r.get("created_at") or r.get("updated_at"))
            if _in(at, wk):
                us_n += 1
                us_ok += u["score"] >= US_FIT_BAR
    n = passed + failed + us_n
    if not n:
        return {"value": None, "why": "nothing finished or scored this week yet"}
    p = _pct(passed + us_ok, n)
    return {"value": p, "value_label": f"{p}%", "detail": f"QA {passed}/{passed + failed} passed · US fit {us_ok}/{us_n} at {US_FIT_BAR}+",
            "status": _sb("pass_rate", p)}


def _posts(wk, now):
    posts = (_load("reel_posts.json", {}) or {}).get("posts") or []
    due = ok = 0
    for p in posts:
        slot = _ts(p.get("scheduled_for"))
        if not slot or not _in(slot, wk) or slot > now - timedelta(minutes=60) or p.get("status") == "cancelled":
            continue
        due += 1
        pub = _ts(p.get("published_at"))
        if p.get("status") == "published" and (pub is None or pub <= slot + timedelta(minutes=60)):
            ok += 1
    if not due:
        return {"value": None, "why": "no post slot has passed yet this week"}
    p = _pct(ok, due)
    return {"value": p, "value_label": f"{ok} of {due} on time", "detail": "within 60 min of the slot", "status": _sb("posts", p)}


def _wake_rows(bots=None, events=None):
    wi = (_load("wake_items.json", {}) or {}).get("items") or {}
    rows = list(wi.values()) if isinstance(wi, dict) else wi
    return [r for r in rows if isinstance(r, dict) and (bots is None or r.get("bot") in bots) and (events is None or r.get("event") in events)]


def _sla(rows, wk, now, hours):
    """items that became ready this week: on time = closed within `hours`; still open past it = late."""
    due = ok = 0
    for r in rows:
        start = _ts(r.get("ready_since") or r.get("created_at"))
        if not _in(start, wk):
            continue
        done = _ts(r.get("done_at") or r.get("acked_at"))
        limit = start + timedelta(hours=hours)
        if done is None and now < limit:
            continue
        if r.get("state") in ("cancelled", "gone") and done is None:
            continue
        due += 1
        ok += bool(done and done <= limit)
    return due, ok


def _approvals(wk, now):
    wp = _load("work_planning.json", {}) or {}
    ts = wp.get("tasks") or {}
    rows = list(ts.values()) if isinstance(ts, dict) else ts
    due = ok = 0
    for t in rows:
        if t.get("owner") != "coo":
            continue
        start = _ts(t.get("created_at"))
        if not start or start.year < 2020:
            continue
        done = _ts(t.get("done_at")) if t.get("status") == "done" else None
        if not (_in(start, wk) or _in(done, wk)):
            continue
        if done is None and now < start + timedelta(hours=24):
            continue
        if t.get("status") == "cancelled":
            continue
        due += 1
        ok += bool(done and done - start <= timedelta(hours=24))
    if not due:
        return {"value": None, "why": "no card for Elle came due this week"}
    p = _pct(ok, due)
    return {"value": p, "value_label": f"{ok} of {due} within 24 h", "detail": "Elle's cards, created to done", "status": _sb("approvals", p)}


def _tests(wk, now):
    rows = _wake_rows(events={"read_due", "test_decide_due", "funnel_read_due"})
    due, ok = _sla(rows, wk, now, 24)
    if not due:
        return {"value": None, "why": "no read came due this week"}
    p = _pct(ok, due)
    return {"value": p, "value_label": f"{ok} of {due} decided within 24 h", "detail": "Analyst reads and test verdicts", "status": _sb("tests", p)}


def _cos_reach(wk, now):
    """org-1203 (Vincent Dec 3, approved: COS is the ops manager, scored on how many items reach Vincent and Elle): cards created for
    them per ICT day, 7 days (core/owner_numbers.reach). No band yet: Vincent has not set a target, so the row is counted, not judged."""
    try:
        import owner_numbers as _ON
    except ImportError:
        from core import owner_numbers as _ON
    r = _ON.reach(now)
    pd = r.get("per_day") or {}
    if not pd:
        return {"value": None, "why": "no cards read"}
    t = r.get("today") or {}
    v = round(float(pd.get("Vincent") or 0) + float(pd.get("Elle") or 0), 1)
    return {"value": v, "value_label": f"{v} a day (Vincent {pd.get('Vincent')}, Elle {pd.get('Elle')})",
            "detail": f"today: Vincent {t.get('Vincent', 0)}, Elle {t.get('Elle', 0)} · {r.get('window_days')} days · no target set yet",
            "status": ("grey", "Counted, no target")}


DEF_RE = re.compile(r"default\s*:\s*(.+?)\s*(?:·|-|,)?\s*by\s*(\d{4}-\d\d-\d\d)", re.I | re.S)


def _questions(wk, now):
    qd = (_load("question_defaults.json", {}) or {}).get("cards") or {}
    wp = _load("work_planning.json", {}) or {}
    ts = wp.get("tasks") or {}
    rows = list(ts.values()) if isinstance(ts, dict) else ts
    today = now.astimezone(ICT).date().isoformat()
    total = late = 0
    for t in rows:
        if t.get("owner") not in ("ceo", "you") or t.get("status") in ("done", "cancelled"):
            continue
        m = DEF_RE.search(str(t.get("details") or ""))
        if not m:
            continue
        total += 1
        if m.group(2) < today and not (qd.get(t.get("id")) or {}).get("apply_card"):
            late += 1
    pb = _load("problems.json", {}) or {}
    prob = pb.get("problems") if isinstance(pb, dict) else pb
    prob = list(prob.values()) if isinstance(prob, dict) else (prob or [])
    for p in prob:
        if not isinstance(p, dict) or p.get("status") not in ("open", "waiting", "new", None) or p.get("owner") not in ("ceo", "vincent", "Vincent"):
            continue
        try:   # loop-1110 Phase 2.2: the same default reader the applier uses (free-form default + the problem's due date)
            import question_defaults as _QD
            _d = _QD.default_of(p)
        except Exception:  # noqa: BLE001
            _m = DEF_RE.search(json.dumps(p, ensure_ascii=False))
            _d = (_m.group(1), _m.group(2)) if _m else None
        total += 1
        if _d and _d[1] < today and not (qd.get(p.get("id")) or {}).get("apply_card"):
            late += 1
        elif not _d:
            late += 1
    if not total:
        return {"value": None, "why": "no open question for Vincent"}
    p = _pct(total - late, total)
    return {"value": p, "value_label": f"{total - late} of {total} on time", "detail": "answered, or default applied, by its date",
            "status": _sb("questions", p)}


METRICS = [
    ("handles", "Handles active per Production cluster", "Vincent", "human", "10 per cluster", _handles,
     "Add handles on the Sourcing page (Creators -> Add) until each Production cluster has 10."),
    ("new_creators", "New Stage A creators added", "Vincent", "human", "5-10 a week", _new_creators,
     "Tuesday block: add 5-10 OnlyFans / Fanvue / adult / influencer creators as 'New creator (Stage A)'."),
    ("supply", "Weeks of source supply per cluster", "Strategist", "bot", "2+ weeks", _supply,
     "Strategist refills the lowest cluster first (handle card to Vincent when handles are short)."),
    ("accounts", "Accounts live / spares ready", "Elle + Rosie", "human", "plan / 2 spares", _accounts,
     "Elle and Rosie finish the next account's setup items; the first two finished become the spares."),
    ("reels", "Reels made vs plan", "Producer", "bot", "100% of due", _reels,
     "The volume check sends each cause to its owner; anything still short after Thursday goes to this list."),
    ("pass_rate", "QA + US-fit pass rate", "Producer / Analyst", "bot", "70%+", _pass_rate,
     "Strategist reviews the refusal reasons and picks cleaner sources for the next batch."),
    ("posts", "Posts on time", "Autopost / Publisher", "bot", "100%", _posts,
     "Publisher fixes late or failed posts within the day."),
    ("approvals", "Approvals turnaround", "Elle", "human", "under 24 h", _approvals,
     "Elle clears her approvals in the daily Approvals block."),
    ("tests", "Tests decided on time", "Strategist", "bot", "100%", _tests,
     "Analyst reads every due test within 24 h; NO RESULT closes it at +12 h."),
    ("questions", "Questions answered or defaulted on time", "COS", "bot", "100%", _questions,
     "COS applies the default on its date and notes it on the card."),
    ("cos_reach", "Items reaching Vincent + Elle a day (COS score)", "COS", "bot", "fewer is better", _cos_reach,
     "COS hands each item to its owner bot; only a decision goes on to Vincent, only her own work to Elle."),
]


# ------------------------------------------------------------------------------------------------ outputs + service levels
def outputs(wk, now) -> list:
    out = []
    z = _load("zernio_reel_reads.json", {}) or {}
    views = 0
    n = 0
    for rows in z.values():
        for r in (rows or {}).values():
            if not isinstance(r, dict) or not _in(_ts(r.get("published_at")), wk):
                continue
            v = (r.get("latest") or {}).get("views")
            if v is None:
                vals = [x.get("views") for x in (r.get("reads") or {}).values() if isinstance(x, dict) and x.get("views") is not None]
                v = max(vals) if vals else None
            if v is not None:
                views += int(v)
                n += 1
    out.append({"key": "views", "label": "Views (Reels posted this week)", "value": views, "value_label": f"{views:,}",
                "detail": f"{n} Reels read so far"})
    sw = _load("sensors_watch.json", {}) or {}
    pix = sw.get("pixel") or {}
    out.append({"key": "profile_visits", "label": "Profile visits", "value": None,
                "value_label": "Not measured" if pix.get("silent") else "see Pixel reads",
                "detail": f"Pixel silent {round(pix.get('gap_h') or 0)} h" if pix.get("silent") else "from the Pixel's reads"})
    fun = sw.get("funnel") or {}
    out.append({"key": "ig_buyers", "label": "Instagram buyers", "value": fun.get("instagram_buyers"),
                "value_label": str(fun.get("instagram_buyers") if fun.get("instagram_buyers") is not None else "-"),
                "detail": "paying fans credited mostly to an Instagram bridge-card link"})
    rd = _load("revenue_daily.json", {}) or {}
    wk_net = sum(float(d.get("usd") or 0) for d in rd.get("days") or []
                 if wk["start"].date() <= datetime.fromisoformat(d["date"]).date() < wk["end"].date())
    gb = ((_load("goals_banner_cache.json", {}) or {}).get("data") or {})
    head = next((h for h in gb.get("headline") or [] if str(h.get("id", "")).startswith("net-20")), None)
    month = f"${(head or {}).get('actual') or 0:,.2f} of ${(head or {}).get('target') or 0:,.0f}" if head else "-"
    out.append({"key": "net", "label": "NET", "value": round(wk_net, 2), "value_label": f"${wk_net:,.2f} this week",
                "detail": f"Month: {month} (signed path) · Stacked, ICT days through {rd.get('through') or '-'}"})
    return out


def service_levels(wk, now, m: dict) -> dict:
    rows = []

    def row(label, owner, target, due, ok, why=""):
        p = _pct(ok, due)
        rows.append({"label": label, "owner": owner, "target": target, "due": due, "ok": ok, "pct": p,
                     "status": _st(p, 100 if target.startswith("100") else 90, 70)[0] if due else "grey", "why": why if not due else ""})
    a = m.get("approvals") or {}
    row("Approvals under 24 h", "Elle", "90%+", *(_ratio(a.get("value_label")) or (0, 0)), a.get("why", ""))
    sw = (_load("setup_watch.json", {}) or {}).get("accounts") or []
    row("New account set up within 7 days", "Elle + Rosie", "100%", len(sw), sum(1 for x in sw if not x.get("over_limit")),
        "no account in setup")
    due, ok = _sla(_wake_rows(events={"coder_fix"}), wk, now, 2)
    row("Failed job / service fixed within 2 h", "Coder", "90%+", due, ok, "nothing broke this week")
    sn = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    act = [v for v in sn.values() if v.get("kind") in ("production", "in_test")]
    row("Supply refilled before it drops under 2 weeks", "Strategist", "100%", len(act), sum(1 for v in act if not v.get("low")),
        "no Production or in-test cluster")
    q = m.get("questions") or {}
    row("Questions answered or defaulted by their date", "COS", "100%", *(_ratio(q.get("value_label")) or (0, 0)), q.get("why", ""))
    p = m.get("posts") or {}
    row("Posts within their slot", "Autopost / Publisher", "100%", *(_ratio(p.get("value_label")) or (0, 0)), p.get("why", ""))
    bots = []
    for b in ("chief", "strategist", "analyst", "producer", "publisher", "story_maker", "image_producer", "carousel_maker", "growth", "rosie", "coder"):
        due, ok = _sla(_wake_rows(bots={b}), wk, now, 24)
        if due:
            bots.append({"bot": b.replace("_", " ").title().replace("Chief", "Chief of Staff"), "due": due, "ok": ok, "pct": _pct(ok, due),
                         "status": _st(_pct(ok, due), 90, 70)[0]})
    return {"rows": rows, "bots": bots}


def _ratio(label):
    m = re.match(r"(\d+) of (\d+)", str(label or ""))
    return (int(m.group(2)), int(m.group(1))) if m else None


# ------------------------------------------------------------------------------------------------ issues, capacity, rules
def _issue_state() -> dict:
    return _load("week_issues.json", {"weeks": {}}) or {"weeks": {}}


def issues(wk, m: dict) -> list:
    state = (_issue_state().get("weeks") or {}).get(wk["iso"]) or {}
    out = []
    for key, label, owner, _k, target, _f, default in METRICS:
        x = m.get(key) or {}
        if x.get("status") == "red":
            out.append({"id": "sc:" + key, "kind": "scorecard", "title": f"{label}: {x.get('value_label')} (target {target})",
                        "owner": x.get("owner") or owner, "default": default, "detail": x.get("detail") or ""})
    tr = (_load("system_tracker.json", {}) or {}).get("causes") or {}
    for c in (tr.get("top") or [])[:8]:
        out.append({"id": "tr:" + str(c.get("check")), "kind": "tracker", "title": str(c.get("title") or c.get("label")),
                    "owner": str(c.get("owner") or "COS"), "default": str(c.get("clears") or ""), "detail": str(c.get("face") or ""),
                    "explains": c.get("explains")})
    for it in out:
        s = state.get(it["id"]) or {}
        it.update({k: s.get(k) for k in ("decision", "decided_by", "decided_at", "assigned", "assigned_by", "assigned_at", "fix", "routed") if s.get(k)})
    return out


def capacity(now) -> dict:
    nxt = week_bounds(now, 1)
    sn = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    src = [{"cluster": k, "kind": v.get("kind"), "need": int(v.get("need_week") or 0), "fresh": int(v.get("fresh") or 0),
            "short": max(0, int(v.get("need_week") or 0) - int(v.get("fresh") or 0)), "handles": int(v.get("assigned_handles") or 0)}
           for k, v in sorted(sn.items()) if v.get("kind") in ("production", "in_test")]
    ap = _load("account_pool.json", {}) or {}
    sw = (_load("setup_watch.json", {}) or {}).get("accounts") or []
    live = [a for a in ap.get("accounts") or [] if a.get("role") == "in use" and a.get("tests")]
    vr = _load("volume_regulator.json", {}) or {}
    reels_next = sum(int(r.get("plan") or 0) for r in vr.get("rows") or [])
    return {"week": nxt["iso"], "label": nxt["label"], "sources": src,
            "accounts": {"live": len(live), "in_setup": len([x for x in sw if (x.get("done") or 0) < (x.get("total") or 1)]),
                         "spares_ready": int(ap.get("ready") or 0), "spares_target": int(ap.get("target") or 2)},
            "jobs": {"needed": reels_next, "cap": JOBS_CAP_DAY * 7,
                     "note": "about one bridge job per Reel; the 50-a-day cap is 350 a week"}}


def pending_rules() -> list:
    rr = _load("rules_of_record.json", {}) or {}
    return [{"rule": p.get("rule"), "text": p.get("text"), "apply_at": p.get("apply_at"), "by": p.get("by"), "reason": p.get("reason")}
            for p in rr.get("pending") or []]


# ------------------------------------------------------------------------------------------------ build + history
def build(now: datetime | None = None, write_history: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    wk = week_bounds(now)
    m = {}
    for key, label, owner, kind, target, fn, default in METRICS:
        try:
            r = fn(wk, now) or {}
        except Exception as exc:   # one broken source never blanks the page
            r = {"value": None, "why": f"could not read ({type(exc).__name__})"}
        st, word = r.get("status") or ("grey", "Not measured")
        m[key] = {"key": key, "label": label, "owner": _owner(key, owner), "owner_kind": kind, "target": target, "value": r.get("value"),
                  "value_label": r.get("value_label") or "Not measured", "detail": r.get("detail") or r.get("why") or "",
                  "status": st, "word": word, "why": r.get("why", ""), "default": default}
        b = BANDS.get(key)
        if b:
            goal = r.get("goal", b[0])
            m[key]["band"] = {"goal": goal, "green": goal if key == "accounts" else b[1], "yellow": b[2], "unit": b[3],
                              "max": max(b[4], goal + 1 if key == "accounts" else b[4])}
    hist = _load("week_scorecard_history.json", {"weeks": {}}) or {"weeks": {}}
    weeks = hist.setdefault("weeks", {})
    if write_history:
        weeks[wk["iso"]] = {"at": _iso(now), "values": {k: v["value"] for k, v in m.items()}, "status": {k: v["status"] for k, v in m.items()}}
        for old in sorted(weeks)[:-12]:
            weeks.pop(old, None)
        _save(HIST, hist)
    order = sorted(weeks)[-4:]
    for k, v in m.items():
        v["trend"] = [{"week": w, "value": (weeks[w].get("values") or {}).get(k)} for w in order]
    rr = _load("rules_of_record.json", {}) or {}
    data = {"at": _iso(now), "built_ict": now.astimezone(ICT).strftime("%a %b %-d %H:%M ICT"), "week": {"iso": wk["iso"], "label": wk["label"],
            "start": _iso(wk["start"]), "end": _iso(wk["end"])},
            "scorecard": [m[k[0]] for k in METRICS], "outputs": outputs(wk, now), "service": service_levels(wk, now, m),
            "issues": issues(wk, m), "capacity": capacity(now), "pending_rules": pending_rules(),
            "rules_version": rr.get("version"), "reviews": ((_load("week_reviews.json", {"weeks": {}}) or {}).get("weeks") or {}).get(wk["iso"]) or {},
            "summary": {s: sum(1 for x in m.values() if x["status"] == s) for s in ("green", "yellow", "red", "grey")}}
    data["mode_hint"] = {0: "monday", 3: "thursday", 4: "friday"}.get(now.astimezone(ICT).weekday(), "monday")
    try:   # runsheets-1112: this month's monthly review (week_reviews.json "months"), the 1st opens on the Monthly tab
        _ym = now.astimezone(ICT).strftime("%Y-%m")
        _mr = ((_load("week_reviews.json", {}) or {}).get("months") or {}).get(_ym)
        if _mr:
            data["reviews"] = dict(data.get("reviews") or {}, monthly=_mr)
        data["month_label"] = now.astimezone(ICT).strftime("%B %Y")
        if now.astimezone(ICT).day == 1:
            data["mode_hint"] = "monthly"
    except Exception:  # noqa: BLE001
        pass
    try:   # models-1111 part 11: one row per model next to the total, only with 2+ models (one model = the page is unchanged)
        import model_board as _MB
        _bm = _MB.summary()
        if _bm:
            data["by_model"] = _bm
    except Exception:  # noqa: BLE001  one broken source never blanks the page
        pass
    return data


BACKFILL_KEYS = ("new_creators", "pass_rate", "posts", "approvals", "tests")   # event-dated inputs; the rest are snapshots


def backfill(weeks_back: int = 3) -> dict:
    """Seed the 4-week trends from dated events for past weeks that have no row yet (snapshot inputs stay empty there)."""
    real = datetime.now(timezone.utc)
    hist = _load("week_scorecard_history.json", {"weeks": {}}) or {"weeks": {}}
    weeks = hist.setdefault("weeks", {})
    added = []
    for off in range(-weeks_back, 0):
        wk = week_bounds(real, off)
        if wk["iso"] in weeks:
            continue
        vals = {}
        for key, _l, _o, _k, _t, fn, _d in METRICS:
            if key in BACKFILL_KEYS:
                try:
                    vals[key] = (fn(wk, min(real, wk["end"])) or {}).get("value")
                except Exception:
                    vals[key] = None
        weeks[wk["iso"]] = {"at": _iso(real), "backfilled": True, "values": vals}
        added.append(wk["iso"])
    if added:
        _save(HIST, hist)
    return {"added": added, "weeks": {w: weeks[w].get("values") for w in sorted(weeks)[-4:]}}


def view(who: str | None) -> dict:
    if not _MEMO["data"] or time.time() - _MEMO["at"] > 60:
        _MEMO["data"], _MEMO["at"] = build(), time.time()
    return {**_MEMO["data"], "who": who, "who_name": WHO.get(who or "", None)}


def _need(who):
    if who not in WHO:
        raise PermissionError("sign in as Vincent or Elle to change the Week dashboard")


def _touch(fn):
    def run(*a, **k):
        out = fn(*a, **k)
        _MEMO["data"] = None
        return out
    return run


@_touch
def resolve(who, issue_id: str, decision: str, dry: bool = False, owner: str = "") -> dict:   # ownerdrop-1112: + owner
    _need(who)
    decision = str(decision or "").strip()
    if len(decision) < 2:
        raise ValueError("write the decision (a few words)")
    wk = week_bounds()
    st = _issue_state()
    row = st.setdefault("weeks", {}).setdefault(wk["iso"], {}).setdefault(str(issue_id), {})
    rec = {"decision": decision[:1000], "decided_by": WHO[who], "decided_at": _iso(datetime.now(timezone.utc))}
    if str(owner or "").strip():   # ownerdrop-1112: the owner picked in the same form (one save, one send)
        rec.update({"assigned": str(owner).strip()[:60], "assigned_by": WHO[who], "assigned_at": rec["decided_at"]})
    if not dry:
        row.update(rec)
        _save(ISSUES, st)
        _route_bg(str(issue_id))   # route-1112: the decision goes to its owner
    return {"ok": True, "dry": dry, **rec}


@_touch
def assign(who, issue_id: str, owner: str, dry: bool = False) -> dict:
    _need(who)
    owner = str(owner or "").strip()[:60]
    if not owner:
        raise ValueError("pick an owner")
    wk = week_bounds()
    st = _issue_state()
    rec = {"assigned": owner, "assigned_by": WHO[who], "assigned_at": _iso(datetime.now(timezone.utc))}
    if not dry:
        st.setdefault("weeks", {}).setdefault(wk["iso"], {}).setdefault(str(issue_id), {}).update(rec)
        _save(ISSUES, st)
        _route_bg(str(issue_id))   # route-1112: the owner gets it on their list
    return {"ok": True, "dry": dry, **rec}


@_touch
def review_done(who, kind: str, note: str = "", dry: bool = False) -> dict:
    _need(who)
    if kind not in ("monday", "thursday", "friday", "monthly"):   # runsheets-1112: + monthly (stored per ICT month)
        raise ValueError("kind: monday, thursday, friday or monthly")
    wk = week_bounds()
    st = _load("week_reviews.json", {"weeks": {}}) or {"weeks": {}}
    if kind == "monthly":
        if len(str(note or "").strip()) < 10:
            raise ValueError("write the month's decisions first (10 characters or more)")
        ym = datetime.now(timezone.utc).astimezone(ICT).strftime("%Y-%m")
        rec = {"by": WHO[who], "at": _iso(datetime.now(timezone.utc)), "note": str(note).strip()[:2000]}
        if not dry:
            st.setdefault("months", {})[ym] = rec
            _save(REVIEWS, st)
        return {"ok": True, "dry": dry, "kind": kind, "month": ym, **rec}
    rec = {"by": WHO[who], "at": _iso(datetime.now(timezone.utc)), "note": str(note or "")[:400]}
    if not dry:
        st.setdefault("weeks", {}).setdefault(wk["iso"], {})[kind] = rec
        _save(REVIEWS, st)
    return {"ok": True, "dry": dry, "kind": kind, **rec}


@_touch
def one_fix(who, issue_id: str, rule_id: str, text: str, words: str, reason: str, area: str = "", dry: bool = False) -> dict:
    """Kaizen: the week's one fix goes into the rules table as a PENDING change for the next Monday window (no hotfix)."""
    _need(who)
    if who != "ceo":
        raise PermissionError("the weekly fix needs Vincent's own words: Vincent submits it (Elle can draft it in the meeting)")
    rule_id = str(rule_id or "").strip().upper()
    if not re.fullmatch(r"R-[A-Z0-9-]{2,40}", rule_id):
        raise ValueError("rule id like R-SOURCE or R-NEW-NAME")
    if len(str(text or "").strip()) < 10 or len(str(words or "").strip()) < 3 or len(str(reason or "").strip()) < 3:
        raise ValueError("the rule text, your words and a reason are all needed")
    cmd = [str(ROOT / ".venv" / "bin" / "python"), "-m", "core.rules_of_record", "propose", rule_id, "--text", str(text).strip(),
           "--words", f"Vincent (Week dashboard, {datetime.now(ICT):%Y-%m-%d %H:%M} ICT): \"{str(words).strip()}\"",
           "--reason", f"weekly fix for issue {issue_id}: {str(reason).strip()}", "--by", "Vincent (Week dashboard)"]
    if area:
        cmd += ["--area", str(area)[:40]]
    if dry:
        return {"ok": True, "dry": True, "would_run": " ".join(cmd[:5]) + " ..."}
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise ValueError("the rules table refused it: " + (r.stderr or r.stdout).strip()[-300:])
    out = json.loads(r.stdout or "{}")
    wk = week_bounds()
    st = _issue_state()
    st.setdefault("weeks", {}).setdefault(wk["iso"], {}).setdefault(str(issue_id), {})["fix"] = {"rule": rule_id, "apply_at": out.get("apply_at"),
                                                                                                "by": "Vincent", "at": _iso(datetime.now(timezone.utc))}
    _save(ISSUES, st)
    return {"ok": True, "pending": out}


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "backfill":
        print(json.dumps(backfill(), indent=1, ensure_ascii=False))
        return
    d = build(write_history=(cmd == "build"))
    if cmd == "build":
        _save(OUT, d)
    print(json.dumps({"week": d["week"], "summary": d["summary"],
                      "scorecard": [(x["key"], x["value_label"], x["status"]) for x in d["scorecard"]],
                      "issues": len(d["issues"])}, indent=1, ensure_ascii=False))




# ------------------------------------------------------------------ route-1112: a decision on a red issue reaches its owner
def route_plan(issue: dict, row: dict, week_iso: str) -> dict | None:
    """Pure. -> {to: Vincent|Elle|cos, owner, title, body, done, key} or None when nothing was decided or assigned yet."""
    import hashlib
    dec, asg = str(row.get("decision") or "").strip(), str(row.get("assigned") or "").strip()
    if not dec and not asg:
        return None
    owner = asg or str(issue.get("owner") or "COS")
    default = str(issue.get("default") or "").strip()
    action = default if (not dec or dec.lower().startswith("keep the default")) else dec
    title_i = str(issue.get("title") or issue.get("id") or "an issue")
    if not action:
        action = "decide and fix: " + title_i
    lo = owner.lower()
    to = "Vincent" if "vincent" in lo else "Elle" if ("elle" in lo or "rosie" in lo) else "cos"
    by = row.get("decided_by") or row.get("assigned_by") or "the review"
    key = hashlib.sha1(f"{week_iso}|{issue.get('id')}|{to}|{action}".encode()).hexdigest()[:12]
    return {"to": to, "owner": owner, "key": key, "title": f"From the weekly review: {action}"[:160],
            "body": f"Red issue: {title_i}. Decided: {action}. Owner this week: {owner}. Decided by {by} in the {week_iso} review."
                    + (f" Default if it is not done: {default}." if default and default != action else ""),
            "done": f"done and checked: {action}"[:200]}


def route_issue(issue_id: str, live: bool = True) -> dict | None:
    """Send a saved decision / owner to its receiver once (row['routed'] holds the key). Never raises."""
    try:
        wk = week_bounds()
        st = _issue_state()
        row = ((st.get("weeks") or {}).get(wk["iso"]) or {}).get(str(issue_id)) or {}
        issue = next((i for i in (_load("week_scorecard.json", {}) or {}).get("issues") or [] if i.get("id") == issue_id),
                     {"id": issue_id, "title": issue_id, "owner": "COS"})
        plan = route_plan(issue, row, wk["iso"])
        if not plan or (row.get("routed") or {}).get("key") == plan["key"] or not live:
            return plan
        ref = None
        if plan["to"] in ("Vincent", "Elle"):
            import day_planner as DP
            day = (datetime.now(timezone.utc).astimezone(ICT) + timedelta(days=1)).date()
            r = DP.add_item(plan["to"], day, plan["title"], 20, plan["done"], "week/issues", note=plan["body"], by="Week review")
            ref = (r or {}).get("id") if isinstance(r, dict) else None
        else:
            import auto_verdict as AV
            r = AV._card("custom", "chief", plan["title"], plan["body"] + f" COS: give it to {plan['owner']} and track it to done.",
                         "", "wkrev-" + plan["key"], True, links_ok=False)
            ref = (r or {}).get("id")
        st = _issue_state()   # re-read: the save above may be seconds old
        st.setdefault("weeks", {}).setdefault(wk["iso"], {}).setdefault(str(issue_id), {})["routed"] = {
            "key": plan["key"], "to": plan["to"], "owner": plan["owner"], "ref": ref, "at": _iso(datetime.now(timezone.utc))}
        _save(ISSUES, st)
        return plan
    except Exception:  # noqa: BLE001  the decision stays saved on the Week page either way
        return None


def _route_bg(issue_id: str) -> None:
    import threading
    threading.Thread(target=route_issue, args=(issue_id,), daemon=True).start()


if __name__ == "__main__":
    main()
