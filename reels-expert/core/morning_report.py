"""Morning Report for Vincent (CEO) and Elle (COO), shown at the top of HoleBot Decisions (PC Claude 2026-11-07).

Vincent's words, 2026-11-07: "add a Morning Reports card, on how the business going our progress toward the goals, what
bottlekneck we solves ... consist of charts ... how much % we progress to hit our weekly kpis inside the Decision sections, and
any of the bottelkneck and the card are related to it otherwise its non releveant", "design the morning reports card both for
the CEO and COO", "ok build the daily reports".

One shape for both people (about a 1-minute read):
  verdict -> goal progress (month / week) -> weekly KPIs (bullet: value, target marker, "expected by today" pace marker)
  -> bottlenecks (system-map stages S1-S11 that are behind, with their live number and the decisions tied to them)
  -> solved since yesterday (diff against the 06:30 ICT snapshot) -> today's 3 moves (links).
Relevance rule: a KPI or decision is shown on top only when its stage is behind; everything on pace folds into one line.
Stale or missing inputs are grey "not measured" (R-TRACKER), never green.

READ-ONLY over other modules' state (week_scorecard, volume_regulator, capacity_check, stacked_month, goals_plan,
account_pool, setup_watch, account_checks, sensors_watch, insights_reader, reel_posts, review_queue, money_views, inbox,
bottleneck). Its own files: state/morning_report_snapshots.json (one row per ICT day, 21 days kept).
UNPINNED. CLI: python -m core.morning_report [show Vincent|Elle] | snapshot [--dry]
Timer: reels-morning-report.timer 06:25 ICT (just before the day planner) runs `snapshot`.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ICT = ZoneInfo("Asia/Bangkok")
SNAP = STATE / "morning_report_snapshots.json"
WORDS = 'Vincent 2026-11-07: "add a Morning Reports card ... design the morning reports card both for the CEO and COO ... ok build the daily reports"'
PEOPLE = {"Vincent": "ceo", "Elle": "coo"}
DASH = "https://dashboard.holeacquisition.com/"
BOT = "https://bot.holeacquisition.com/"
ORDER = ["S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S1"]   # upstream first: the root cause wins
RANK = {"red": 0, "yellow": 1, "grey": 2, "green": 3}
_MEMO: dict = {}
_LOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ helpers
def _load(name, default=None):
    p = name if isinstance(name, Path) else STATE / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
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


def _age_h(v, now) -> float | None:
    d = _ts(v)
    return (now - d).total_seconds() / 3600 if d else None


def _money(v) -> str:
    return "-" if v is None else (f"${v:,.0f}" if abs(v) >= 100 else f"${v:,.2f}")


def _week(now: datetime) -> dict:
    loc = now.astimezone(ICT)
    mon = (loc - timedelta(days=loc.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    y, w, _ = mon.isocalendar()
    sun = mon + timedelta(days=6)
    return {"start": mon, "end": mon + timedelta(days=7), "iso": f"{y}-W{w:02d}",
            "label": f"{mon:%b} {mon.day}-{sun.day}" if mon.month == sun.month else f"{mon:%b} {mon.day} - {sun:%b} {sun.day}",
            "frac": min(1.0, max(0.0, (loc - mon).total_seconds() / (7 * 86400)))}


def _month(now: datetime) -> dict:
    loc = now.astimezone(ICT)
    m0 = loc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    m1 = (m0 + timedelta(days=32)).replace(day=1)
    days = (m1 - m0).days
    return {"key": f"{loc:%Y-%m}", "label": f"{loc:%B}", "days": days, "frac": min(1.0, (loc - m0).total_seconds() / (days * 86400)),
            "start": m0, "end": m1}


def _status_pace(value, expected, target, higher=True) -> tuple[str, str]:
    """Cumulative KPI: compared with where it should be by now (linear pace); the week's end compares with the target."""
    if value is None:
        return "grey", "Not measured"
    bar = expected if expected else target
    if not bar:
        return ("green", "On pace") if value else ("grey", "No target")
    r = value / bar
    if r >= 1:
        return "green", "On pace"
    return ("yellow", "A bit behind") if r >= 0.7 else ("red", "Behind")


def _status_rate(value, target, yellow_from) -> tuple[str, str]:
    if value is None:
        return "grey", "Not measured"
    if value >= target:
        return "green", "On target"
    return ("yellow", "Close") if value >= yellow_from else ("red", "Behind")


def _kpi(key, label, stage, value, target, *, value_label, target_label, unit="", expected=None, status=None, note="",
         spark=None, link=None, scale_max=None, owner=None) -> dict:
    st, word = status or ("grey", "Not measured")
    try:   # org-1203: the owner comes from state/business_map.json (the one owner list)
        import business_map as _BMO
        owner = _BMO.owner_label("kpis", key, owner or "") or owner
    except Exception:  # noqa: BLE001
        pass
    mx = scale_max or max(x for x in (target or 0, value or 0, expected or 0, 1) if x is not None)
    pct = round(100 * value / target) if (value is not None and target) else None
    return {"key": key, "label": label, "stage": stage, "value": value, "value_label": value_label, "target": target,
            "target_label": target_label, "unit": unit, "expected": round(expected, 2) if expected is not None else None,
            "pct": pct, "status": st, "word": word, "note": note, "max": mx,
            "spark": spark if spark and sum(1 for p in spark if p.get("v") is not None) >= 4 else None,
            "link": link, "owner": owner}


# ------------------------------------------------------------------------------------------------ inputs (read-only)
def _scorecard(now) -> tuple[dict, float | None]:
    d = _load("week_scorecard.json", {}) or {}
    age = _age_h(d.get("at"), now)
    return {x.get("key"): x for x in d.get("scorecard") or []}, age


def _from_scorecard(sc, age, key, stage, label=None, link=None, owner=None, pace=False, wk=None) -> dict | None:
    x = sc.get(key)
    if not x:
        return None
    b = x.get("band") or {}
    stale = age is None or age > 2
    st = ("grey", "Not measured") if stale else (x.get("status") or "grey", x.get("word") or "")
    goal = b.get("goal")
    expected = None
    if pace and goal and wk:
        expected = goal * wk["frac"]
        if not stale and x.get("value") is not None:
            st = _status_pace(x.get("value"), expected, goal)
    note = x.get("detail") or ""
    if stale:
        note = f"Week scorecard is {age:.0f} h old" if age is not None else "Week scorecard not built"
    unit = b.get("unit") or ""
    vl = x.get("value_label") or str(x.get("value"))
    m = re.match(r"^(\d[\d.]* of \d+)\s+(.+)$", vl) or re.match(r"^(\d[\d.]*)\s+(this week)$", vl)
    if m and not stale:   # "0 of 1 decided within 24 h" -> big "0 of 1", the words go to the note
        vl, note = m.group(1), m.group(2) + (" · " + note if note else "")
    return _kpi(key, label or x.get("label"), stage, None if stale else x.get("value"), goal,
                value_label="Not measured" if stale else vl,
                target_label=str(x.get("target") or (f"{goal}{unit}" if goal is not None else "")), unit=unit,
                expected=expected, status=st, note=note, link=link, scale_max=b.get("max"), owner=owner or x.get("owner"))


def _net_daily(now, days=7) -> list[dict]:
    rd = _load("revenue_daily.json", {}) or {}
    rows = {d.get("date"): d.get("usd") for d in rd.get("days") or [] if isinstance(d, dict)}
    out = []
    for i in range(days, 0, -1):
        day = (now.astimezone(ICT) - timedelta(days=i)).date().isoformat()
        out.append({"d": day[5:], "v": rows.get(day)})
    return out


def _net(now) -> dict:
    sm = _load("stacked_month.json", {}) or {}
    mo = _month(now)
    wk = _week(now)
    age = _age_h(sm.get("read_at"), now)
    stale = age is None or age > 3
    month = ((sm.get("months") or {}).get(mo["key"]) or {}).get("net")
    key = f"{wk['start'].astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}|{wk['end'].astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    # money2-1202 C-MN07: NET comes from ONE store (stacked_month: R-NET, Stacked, ICT). A week it has not read is "not read" (None),
    # never week_scorecard's number (a second home: revenue_daily's UTC days). The target is the goal's (goals_plan net-YYYY-MM).
    week = ((sm.get("ranges") or {}).get(key) or {}).get("net")
    target = None
    for g in (_load("goals_plan.json", {}) or {}).get("goals") or []:
        if g.get("id") == f"net-{mo['key']}":
            target = float(g.get("target") or 0) or None
    return {"month": None if stale else month, "week": None if stale else week, "target_month": target,
            "target_week": round(target * 7 / mo["days"], 2) if target else None, "read_ict": sm.get("read_ict"), "stale": stale,
            "age_h": age, "mo": mo, "wk": wk}


def _path(now) -> dict:
    sm = (_load("stacked_month.json", {}) or {}).get("months") or {}
    pts = []
    for g in (_load("goals_plan.json", {}) or {}).get("goals") or []:
        gid = str(g.get("id") or "")
        if gid.startswith("net-20") and (g.get("period") or {}).get("kind") == "month":
            mk = gid[4:]
            d = datetime.strptime(mk + "-01", "%Y-%m-%d")
            pts.append({"month": mk, "label": d.strftime("%b"), "target": float(g.get("target") or 0), "actual": (sm.get(mk) or {}).get("net")})
    pts.sort(key=lambda p: p["month"])
    cur = now.astimezone(ICT).strftime("%Y-%m")
    for p in pts:
        if p["month"] > cur:
            p["actual"] = None
        p["partial"] = p["month"] == cur
    return {"months": pts, "total_target": sum(p["target"] for p in pts), "total_actual": round(sum(p["actual"] or 0 for p in pts), 2),
            "rule": "R-GOAL: $200K NET Nov 2026 - Apr 2027 (signed)"}


def _production(now, wk) -> dict:
    v = _load("volume_regulator.json", {}) or {}
    age = _age_h(v.get("at"), now)
    stale = age is None or age > 3 or v.get("week") != wk["iso"]
    plan = v.get("production_plan")
    done = v.get("production_done")
    exp = plan * wk["frac"] if plan else None
    st = ("grey", "Not measured") if stale else _status_pace(done, exp, plan)
    rows = v.get("rows") or []
    causes = []
    for r in rows:
        for c in r.get("causes") or []:
            if c.get("text"):
                causes.append(f"{r.get('cluster') or r.get('test')}: {c.get('text')}")
    return _kpi("prod_posted", "Production Reels posted", "S5", None if stale else done, plan,
                value_label="Not measured" if stale else f"{done} of {plan}", target_label=f"{plan} this week" if plan else "",
                expected=exp, status=st, note=(causes[0][:160] if causes else v.get("rule", "")[:120]),
                link=DASH + "#week", owner="COS, Producer")


def _views(now) -> tuple[dict, dict]:
    c = _load("capacity_check.json", {}) or {}
    age = _age_h(c.get("at"), now)
    stale = age is None or age > 36
    med = c.get("median_views_per_reel")
    cur = now.astimezone(ICT).strftime("%Y-%m")
    m = next((x for x in c.get("months") or [] if x.get("month") == cur), {}) or {}
    need = m.get("views_per_reel_at_cap")
    st = ("grey", "Not measured") if stale else _status_rate(med, need, (need or 0) * 0.5) if need else ("grey", "No target")
    k = _kpi("views_per_reel", "Views per Reel (median, 30 days)", "S10", None if stale else med, need,
             value_label="Not measured" if stale or med is None else f"{med:,.0f}",
             target_label=f"{need:,.0f} needed ($200K path, {cur[5:]}/{cur[:4]})" if need else "", status=st,
             note=(f"{c.get('reels_30d')} Reels read in 30 days; need = this month's Instagram-traced NET at the "
                   f"{c.get('accounts_supported') or c.get('seats_used_for_math')} account(s) the clusters can fill, {c.get('pace_per_account_day')} Reels a day each") if not stale else "Capacity check is old", link=DASH + "#week", owner="Strategist")
    return k, c


def _us_share(now) -> dict:
    d = (_load("insights_reader.json", {}) or {}).get("accounts") or {}
    live = [p for p, a in ((_load("account_checks.json", {}) or {}).get("accounts") or {}).items() if a.get("zernio_connected")]
    best, why = None, "Instagram needs 100+ engagements a week to give a country split"
    for pid, a in d.items():
        if live and pid not in live:
            continue
        if (_age_h(a.get("at"), now) or 99) > 48:
            continue
        v = a.get("us_pct_est")
        if v is not None and (best is None or v > best[0]):
            best = (v, pid, a.get("engaged_total"))
        elif v is None and a.get("why"):
            why = a.get("why")
    handles = {p: (r.get("handle") or p) for p, r in ((_load("account_checks.json", {}) or {}).get("accounts") or {}).items()}
    if best:
        st = _status_rate(best[0], 30, 20)
        return _kpi("us_share", "US share of the audience", "S10", round(best[0]), 30, value_label=f"{best[0]:.0f}%",
                    target_label="30%+", unit="%", status=st, scale_max=100,
                    note=f"{handles.get(best[1], best[1])}, 7-day engaged audience ({best[2]:.0f} people; small sample)" if best[2] else "",
                    owner="Strategist")
    return _kpi("us_share", "US share of the audience", "S10", None, 30, value_label="Not measured", target_label="30%+",
                unit="%", note=why, scale_max=100, owner="Strategist")


def _profile_visits(now) -> dict:
    z = _load("zernio_reel_reads.json", {}) or {}
    views = visits = 0
    n = nz = 0
    for rows in z.values():
        for r in (rows or {}).values():
            pub = _ts((r or {}).get("published_at"))
            lat = (r or {}).get("latest") or {}
            if not pub or now - pub > timedelta(days=7) or lat.get("views") is None:
                continue
            n += 1
            views += int(lat.get("views") or 0)
            pv = lat.get("profileViews")
            if pv:
                nz += 1
                visits += int(pv)
    if not n or not nz:   # pvreads-1112: Zernio gives 0 for every Reel -> the phone (Pixel / manual) reads on the Test rows
        pr = phone_pv(_load("campaigns.json", {}) or {}, now)
        if pr.get("pct") is not None:
            return _kpi("profile_visits", "Profile visits per reach", "S10", pr["pct"], 2.5, value_label=f"{pr['pct']}%", target_label="2.5%+",
                        unit="%", status=_status_rate(pr["pct"], 2.5, 1.5), scale_max=5, owner="Strategist",
                        note=f"phone reads (Pixel / manual) on {pr['n']} Reel(s), last 14 days: {pr['pv']:,} visits / {pr['reach']:,} reach")
        if pr.get("last"):
            return _kpi("profile_visits", "Profile visits per reach", "S10", None, 2.5, value_label="Not read in 14 days", target_label="2.5%+",
                        unit="%", scale_max=5, owner="Strategist",
                        note=f"last phone read {pr['last']}: {pr['last_pct']}% on {pr['last_n']} Reel(s); the Pixel reads new Reels as it runs")
        return _kpi("profile_visits", "Profile visits per view", "S10", None, 2.5, value_label="Not measured", target_label="2.5%+",
                    unit="%", scale_max=5, note=(f"Zernio shows 0 profile visits on all {n} Reels of the last 7 days; the Pixel's "
                                                 "reads are the real number") if n else "No Reels posted in the last 7 days",
                    owner="Strategist")
    p = round(100 * visits / views, 2) if views else None
    return _kpi("profile_visits", "Profile visits per view", "S10", p, 2.5, value_label=f"{p}%" if p is not None else "-",
                target_label="2.5%+", unit="%", status=_status_rate(p, 2.5, 1.5), scale_max=5,
                note=f"{visits:,} visits / {views:,} views, {n} Reels in 7 days (Zernio)", owner="Strategist")


def _ig_buyers(now) -> dict:
    sw = _load("sensors_watch.json", {}) or {}
    age = _age_h(sw.get("at"), now)
    f = sw.get("funnel") or {}
    v = f.get("instagram_buyers")
    stale = age is None or age > 6 or v is None
    st = ("grey", "Not measured") if stale else (("green", "Started") if v >= 1 else ("red", "None yet"))
    part = f.get("partial") or []
    return _kpi("ig_buyers", "Instagram buyers", "S10", None if stale else v, 1, value_label="Not measured" if stale else str(v),
                target_label="1+ (first traced buyer)", status=st, scale_max=3,
                note=(f"{len(part)} partly traced fan(s), under the 50% rule" if part else "a paying fan credited mostly to an Instagram link"),
                link=DASH + "#money/fans", owner="Growth (stopped)")


def _spend(now) -> dict | None:
    try:
        import money_views as MV
        s = MV.spend()
        p = s.get("profit") or {}
        return {"net": (p.get("net") or {}).get("net"), "spend": p.get("spend"), "profit": p.get("profit"),
                "floor": True, "untracked": (s.get("coverage") or {}).get("untracked") or []}
    except Exception:  # noqa: BLE001  money view down -> the card says not measured
        return None


def _bets() -> list[dict]:
    """One line per open War Map bet: war_map_v2.active_bets() (name, week x of N, on track / at risk / kill check), else its
    state/war_map_bets.json copy; nothing open -> nothing shown."""
    try:
        import war_map_v2 as WM2
        rows = WM2.active_bets()
    except Exception:  # noqa: BLE001
        rows = ((_load("war_map_bets.json", {}) or {}).get("bets")) or []
    out = []
    for b in rows or []:
        if not isinstance(b, dict) or not b.get("name"):
            continue
        bits = [f"week {b.get('week')} of {b.get('of')}" if b.get("week") else "", str(b.get("status_word") or ""),
                f"kill check {b.get('kill_check')}" if b.get("kill_check") else ""]
        st = str(b.get("status") or "")
        out.append({"title": str(b["name"])[:120], "line": " · ".join(x for x in bits if x), "status": st,
                    "color": "red" if "kill" in st or "risk" in st else ("green" if "track" in st else "grey")})
    return out[:6]


# ---------------------------------------------------------------------------------------------- COO inputs
def _spares(now) -> dict:
    p = _load("account_pool.json", {}) or {}
    age = _age_h(p.get("at"), now)
    stale = age is None or age > 6
    t, r = p.get("target"), p.get("ready")
    st = ("grey", "Not measured") if stale else _status_rate(r, t or 2, 1)
    return _kpi("spares", "Spare accounts ready", "S3", None if stale else r, t, value_label="Not measured" if stale else f"{r} of {t}",
                target_label=f"{t} ready", status=st, scale_max=max(3, (t or 2) + 1),
                note="ready = checklist complete, no Test, not planned" if not stale else "Account pool not read",
                link=DASH + "#day", owner="Elle + Rosie")


def _setup(now) -> tuple[dict, list[dict]]:
    s = _load("setup_watch.json", {}) or {}
    age = _age_h(s.get("at"), now)
    rows = []
    done = total = 0
    exp = 0.0
    for a in s.get("accounts") or []:
        d, t, day = int(a.get("done") or 0), int(a.get("total") or 0), int(a.get("day") or 0)
        done += d
        total += t
        exp += t * min(1.0, day / 7)
        pid = str(a.get("profile_id") or "")
        short = ("IG" + pid[3:]) if pid.startswith("ig_") and pid[3:].isdigit() else str(a.get("handle") or a.get("label") or pid)
        nxt = (a.get("left") or [{}])[0]
        rows.append({"id": a.get("profile_id"), "name": short, "handle": a.get("handle"), "done": d, "total": t, "day": day,
                     "over": bool(a.get("over_limit")), "next": nxt.get("label"), "how": nxt.get("how")})
    stale = age is None or age > 6
    if not rows:
        return _kpi("setup", "New accounts set up", "S3", None, None, value_label="No accounts in setup", target_label="",
                    status=("green", "Nothing in setup")), rows
    st = ("grey", "Not measured") if stale else _status_pace(done, exp, total)
    return _kpi("setup", f"New accounts set up ({len(rows)} in setup)", "S3", None if stale else done, total,
                value_label="Not measured" if stale else f"{done} of {total}", target_label=f"{total} setup steps (7-day limit each)",
                expected=exp, status=st, note=s.get("rule", ""), link=DASH + "#day", owner="Elle + Rosie"), rows


def _health(now, setup_rows) -> dict:
    ac = _load("account_checks.json", {}) or {}
    sw = (_load("sensors_watch.json", {}) or {}).get("pixel") or {}
    in_setup = {r["id"] for r in setup_rows}
    tone = {"ok": ("green", "OK"), "server_only": ("yellow", "Phone read old"), "warn": ("yellow", "Warning"),
            "stale": ("grey", "Not checked 72 h"), "never": ("grey", "Never checked"), "bad": ("red", "Restricted")}
    accts = []
    for pid, a in (ac.get("accounts") or {}).items():
        col, word = tone.get(a.get("state"), ("grey", str(a.get("state") or "unknown")))
        accts.append({"id": pid, "handle": a.get("handle") or pid, "color": col, "word": word, "check_h": a.get("check_h"),
                      "detail": (a.get("server") or {}).get("detail") or "", "setup": pid in in_setup,
                      "phone_h": (a.get("phone") or {}).get("hours")})
    accts.sort(key=lambda x: (x["setup"], RANK.get(x["color"], 9), str(x["handle"])))
    gap = sw.get("gap_h")
    return {"accounts": accts, "pixel": {"newest": sw.get("newest_read"), "gap_h": gap, "silent": bool(sw.get("silent")),
            "word": ("Silent" if sw.get("silent") else (f"last read {gap:.0f} h ago" if gap is not None and gap >= 1 else "reading now")),
            "color": "red" if sw.get("silent") else ("green" if gap is not None and gap < 26 else "grey")},
            "checked_at": ac.get("at")}


def _posts(now, wk) -> tuple[dict, dict, list[dict]]:
    rp = (_load("reel_posts.json", {}) or {}).get("posts") or []
    rq = (_load("review_queue.json", {}) or {}).get("items") or {}
    wk0, wk1 = wk["start"], wk["end"]
    live = {}
    for r in rp:
        t = _ts(r.get("scheduled_for"))
        if r.get("rv_id") and t and wk0 <= t < wk1 and r.get("status") in ("published", "scheduled"):
            live[r["rv_id"]] = t
    rev = 0
    for rv, t in live.items():
        it = rq.get(rv) or {}
        if it.get("state") in ("approved", "sent_back", "sent_back_dry", "redo_ready") and (_ts(it.get("at")) or t) <= t:
            rev += 1
    n = len(live)
    p = round(100 * rev / n) if n else None
    reviewed = _kpi("reviewed", "Reels reviewed before posting", "S6", p, 100, value_label=f"{rev} of {n}" if n else "No posts yet",
                    target_label="100% (Review queue)", unit="%", status=_status_rate(p, 90, 60) if n else ("grey", "No posts yet"),
                    scale_max=100, note="posted this week, approved or sent back before the slot (queue live since Nov 7)",
                    link=BOT + "review/", owner="Elle")
    later = {}
    for r in rp:
        t = _ts(r.get("at"))
        if r.get("rv_id") and r.get("status") in ("published", "scheduled") and t:
            later[r["rv_id"]] = max(later.get(r["rv_id"], t), t)
    held_rows = []
    for r in rp:
        c = _ts(r.get("cancelled_at"))
        if r.get("status") != "cancelled" or not r.get("held_rule") or not c or now - c > timedelta(days=7):
            continue
        if later.get(r.get("rv_id")) and later[r["rv_id"]] > c:
            continue
        rule = str(r.get("held_rule") or "")
        why = str(r.get("cancel_reason") or rule).split(";")[0]
        for pre in (f"{rule} hold: ", f"{rule}: "):
            while rule and why.startswith(pre):
                why = why[len(pre):]
        why = why.split(" (")[0].strip()   # "no Analyst pre-publish read of this finished Reel", "transcript match 0.676 is under the 0.9 FLAG bar"
        held_rows.append({"rv": r.get("rv_id"), "rule": rule, "why": why[:140]})
    seen = set()
    held_rows = [h for h in held_rows if not (h["rv"] in seen or seen.add(h["rv"]))]
    h = len(held_rows)
    held = _kpi("held", "Reels held (post gate / media tool)", "S6", h, 0, value_label=f"{h} held" if h else "None held",
                target_label="0 held", status=("green", "None held") if not h else (("yellow", "Some held") if h <= 2 else ("red", "Many held")),
                scale_max=max(4, h), note=(held_rows[0]["rule"] + ": " + held_rows[0]["why"]) if held_rows else "",
                link=BOT + "review/", owner="Producer")
    return reviewed, held, held_rows


def _sent_back(now) -> dict:
    y0 = (now.astimezone(ICT) - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    y1 = y0 + timedelta(days=1)
    rows = []
    try:
        with open(STATE / "review_log.jsonl", encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                t = _ts(r.get("at"))
                if r.get("action") == "sendback" and t and y0 <= t < y1 and not r.get("test"):
                    rows.append(r)
    except OSError:
        pass
    reasons: dict = {}
    for r in rows:
        for x in r.get("reasons") or ([r.get("note")] if r.get("note") else []):
            if x:
                reasons[str(x)[:60]] = reasons.get(str(x)[:60], 0) + 1
    return {"count": len(rows), "day": f"{y0:%a %b} {y0.day}", "reasons": [{"reason": k, "n": v} for k, v in
                                                                         sorted(reasons.items(), key=lambda kv: -kv[1])][:5]}


# ------------------------------------------------------------------------------------------------ build
def _decisions(person: str) -> dict:
    try:
        import inbox as IB
        import bottleneck as BN
        r = IB.get(PEOPLE[person], wait_s=6)
        p = r.get("payload") or {}
        out = []
        for i in p.get("items") or []:
            if i.get("level") != "high":
                continue
            b = BN.for_item(i) or {}
            out.append({"key": i.get("key"), "title": i.get("title"), "section": b.get("section"), "bot": i.get("bot"),
                        "severity": i.get("severity")})
        return {"items": out, "answered_today": len(p.get("answered_today") or []), "ok": bool(p)}
    except Exception:  # noqa: BLE001
        return {"items": [], "answered_today": 0, "ok": False}


def _all_kpis(now) -> dict:
    """Every KPI either card shows, built once (stage status is judged across both cards)."""
    wk = _week(now)
    sc, age = _scorecard(now)
    net = _net(now)
    k: dict = {}
    k["prod_posted"] = _production(now, wk)
    k["views_per_reel"], cap = _views(now)
    k["us_share"] = _us_share(now)
    k["profile_visits"] = _profile_visits(now)
    k["ig_buyers"] = _ig_buyers(now)
    tw = net["target_week"]
    exp_w = tw * wk["frac"] if tw else None
    k["net_week"] = _kpi("net_week", "NET this week", "S10", net["week"], tw,
                         value_label="Not measured" if net["week"] is None else _money(net["week"]),
                         target_label=f"{_money(tw)} (month goal / 30 x 7)" if tw else "", unit="$", expected=exp_w,
                         status=("grey", "Not measured") if net["week"] is None else _status_pace(net["week"], exp_w, tw),
                         note=f"Stacked, ICT week {wk['label']} · read {net['read_ict'] or '-'}", spark=_net_daily(now),
                         link=DASH + "#money/spend", owner="COS")
    for key, stage, lbl, link, pace in (("handles", "S2", "Working creators per Production cluster (lowest)", DASH + "#sourcing", False),
                                        ("supply", "S2", "Weeks of sources left (lowest cluster)", DASH + "#sourcing", False),
                                        ("tests", "S8", "Stage A tests decided on time", DASH + "#week", False),
                                        ("new_creators", "S2", "New creators added this week", DASH + "#sourcing", True),
                                        ("posts", "S6", "Posts on time", DASH + "#week", False),
                                        ("approvals", "S11", "Approvals answered within 24 h", BOT + "decisions/", False)):
        x = _from_scorecard(sc, age, key, stage, label=lbl, link=link, pace=pace, wk=wk)
        if x:
            k[key] = x
    for key, unit_word in (("handles", ""), ("supply", " wk")):
        x = k.get(key)
        lo = _lowest((x or {}).get("note")) if x and x["value"] is not None else None
        if lo:
            x["value_label"] = f"{lo[0]}: {lo[1]}{unit_word}"
    if k.get("ig_buyers"):
        k["ig_buyers"]["pct"] = None
    tm, am = net["target_month"], net["month"]
    exp_m = tm * net["mo"]["frac"] if tm else None
    # the month goal drives stage S1 (Productivity: OKR -> week -> plan; its live number is NET of the goal), not shown as a tile
    k["net_month"] = _kpi("net_month", f"NET {net['mo']['label']}", "S1", am, tm,
                          value_label=_money(am) if am is not None else "Not measured", target_label=_money(tm) if tm else "",
                          unit="$", expected=exp_m, status=("grey", "Not measured") if am is None else _status_pace(am, exp_m, tm),
                          owner="COS")
    k["spares"] = _spares(now)
    k["setup"], setup_rows = _setup(now)
    k["reviewed"], k["held"], held_rows = _posts(now, wk)
    return {"k": k, "net": net, "wk": wk, "cap": cap, "setup_rows": setup_rows, "held_rows": held_rows}


CEO_KPIS = ["prod_posted", "views_per_reel", "us_share", "profile_visits", "ig_buyers", "net_week", "handles", "supply", "tests"]
COO_KPIS = ["spares", "setup", "posts", "approvals", "reviewed", "held", "new_creators"]


def _stage_status(k: dict) -> dict:
    st: dict = {}
    for x in k.values():
        s = x["stage"]
        cur = st.get(s)
        if x["status"] in ("red", "yellow") and (cur is None or RANK[x["status"]] < RANK[cur]):
            st[s] = x["status"]
    return st


DAY_ADD = 5   # creators to add in one sitting (the Daily Planner's Source block asks for ~5 handles a day)


def _creators_move(now: datetime) -> dict | None:
    """R-SUPPLY (core/supply_need.py): a Production or in-test cluster under 2 weeks of sources, or with 0 working (unflagged)
    handles, makes "Add N <cluster> creators" the first move, with the real numbers. Nothing when supply is fine or not measured."""
    d = _load("supply_need.json", {}) or {}
    age = _age_h(d.get("at"), now)
    if age is None or age > 6:
        return None
    low = []
    for k, r in (d.get("clusters") or {}).items():
        if not isinstance(r, dict) or r.get("kind") not in ("production", "in_test"):
            continue
        weeks, working = r.get("weeks_left"), int(r.get("assigned_handles") or 0)
        if (weeks is not None and weeks < 2) or working == 0:
            low.append((weeks if weeks is not None else 99, working, k, r))
    if not low:
        return None
    low.sort(key=lambda x: (x[0], x[1], x[2]))
    weeks, working, k, r = low[0]
    need = int(r.get("handles_needed") or 0)
    n = min(DAY_ADD, need) if need else DAY_ADD
    wk = f"{weeks:g} weeks of sources" if weeks != 99 else "sources not counted"
    text = (f"Add {n} {k} creators: {k} has {working} working creator{'s' if working != 1 else ''} ({wk}"
            + (f"; about {need} needed for 4 weeks" if need else "") + ")")
    also = [f"{x[2]} {x[0]:g} weeks" if x[0] < 2 else f"{x[2]} 0 working creators" for x in low[1:3]]
    if also:
        text += " · also short: " + ", ".join(also)
    return {"text": text, "href": DASH + "#sourcing", "kind": "Sourcing", "stage": "S2", "rule": "R-SUPPLY", "cluster": k}


def _lowest(detail: str) -> tuple[str, str] | None:
    """'C1 3.7 · C2 1.5 · C5 0.1' -> ('C5', '0.1')"""
    best = None
    for part in str(detail or "").split("·"):
        bits = part.split()
        if len(bits) == 2:
            try:
                v = float(bits[1])
            except ValueError:
                continue
            if best is None or v < best[0]:
                best = (v, bits[0], bits[1])
    return (best[1], best[2]) if best else None


def _short(x: dict) -> str:
    """A few plain words for the verdict line."""
    lo = _lowest(x.get("note"))
    if x["key"] == "handles" and lo:
        return f"{lo[0]} has {lo[1]} working creators"
    if x["key"] == "supply" and lo:
        return f"{lo[0]} has {lo[1]} weeks of sources"
    if x["key"] == "new_creators" and x["value"] is not None:
        return f"{x['value']} new creators this week, target {x['target']}"
    if x["key"] == "spares":
        return f"{x['value_label']} spare accounts ready"
    return f"{x['label'].split(' (')[0]}: {x['value_label']}"


def _move_for(stage, role, k, dec, setup_rows, health) -> dict | None:
    if dec:
        d = dec[0]
        return {"text": f"Answer: {d['title']}", "href": f"#q-{d['key']}", "kind": "Decisions", "stage": stage}
    if role == "ceo":
        if stage == "S2":
            lo = _lowest((k.get("handles") or {}).get("note")) or _lowest((k.get("supply") or {}).get("note"))
            return {"text": f"Add working creators for {lo[0]}" if lo else "Add working creators for the thin cluster",
                    "href": DASH + "#sourcing", "kind": "Sourcing", "stage": stage}
        if stage == "S5":
            return {"text": "Check why Production Reels are short (Week page: Reels made vs plan)", "href": DASH + "#week", "kind": "Week", "stage": stage}
        if stage == "S10":
            return {"text": "Check NET, spend and buyers", "href": DASH + "#money/spend", "kind": "Money", "stage": stage}
        if stage == "S8":
            return {"text": "Push the Stage A verdict that is late", "href": DASH + "#week", "kind": "Week", "stage": stage}
        if stage == "S3":
            return {"text": "Ask Elle when the next spare account is ready", "href": DASH + "#day", "kind": "Daily Planner", "stage": stage}
    else:
        if stage == "S3":
            nxt = sorted(setup_rows, key=lambda r: (-r["day"], r["done"]))
            if nxt:
                r = nxt[0]
                return {"text": f"{r['name']}: {r['next'] or 'next setup step'} ({r['done']} of {r['total']}, day {r['day']} of 7)",
                        "href": DASH + "#day", "kind": "Daily Planner", "stage": stage}
            return {"text": "Set up the next spare account with Rosie", "href": DASH + "#day", "kind": "Daily Planner", "stage": stage}
        if stage == "S6":
            return {"text": "Review the Reels waiting before they post", "href": BOT + "review/", "kind": "Review", "stage": stage}
        if stage == "S2":
            return {"text": "Add new creators (target 5 this week)", "href": DASH + "#sourcing", "kind": "Sourcing", "stage": stage}
        if stage == "S11":
            return {"text": "Clear the approvals older than 24 h", "href": DASH + "#day", "kind": "Daily Planner", "stage": stage}
        if stage == "S5":
            return {"text": "Check the Reels sent back and held", "href": BOT + "review/", "kind": "Review", "stage": stage}
    return None


SERVER_HEALTH = Path("/var/lib/holefm-health/status.json")
SERVER_ALERT_IDS = ("backup:", "disk:", "drive:", "jobclean:")


def _stuck_alert(now: datetime) -> dict | None:
    """stuckwatch-1110 (Vincent 2026-11-10: "we keep find new problem everyday ... make them antifragile"): the lines of
    core/stuck_watch (asks to bots that are not moving, Reel jobs dying, finished Reels not posted, parts that disagree) and its
    one verdict. None when nothing is over its line. A watch that has not run for 3 h is itself the line."""
    try:
        d = json.loads((STATE / "stuck_watch.json").read_text(encoding="utf-8"))
        age_h = (now - datetime.fromisoformat(str(d.get("at")).replace("Z", "+00:00"))).total_seconds() / 3600
    except Exception:  # noqa: BLE001
        return {"verdict": "The stuck-work watch cannot be read", "items": [{"title": "The stuck-work watch cannot be read", "detail": "stuck work is not being watched"}]}
    if d.get("on") is False:
        return None
    if age_h > 3:
        return {"verdict": f"The stuck-work watch has not run for {round(age_h)} h", "items": [{"title": f"The stuck-work watch has not run for {round(age_h)} h", "detail": "stuck work is not being watched"}]}
    items = [{"title": str(x.get("title") or "")[:140], "detail": str(x.get("detail") or "")[:240]} for x in d.get("lines") or []]
    return {"verdict": str((d.get("doctor") or {}).get("text") or "")[:160], "items": items[:7], "read_h": round(age_h, 1)} if items else None


def _server_alert(now: datetime) -> dict | None:
    """backupwatch-1110 (Vincent 2026-11-10: "send me an error in reports if its failing and server disk space as well when its
    not relevant it dont show in daily report dont us to be in the dark"). The health checker's own alerts on backups, Google
    Drive, job folder cleaning and disk space (holefm-health, every 5 min). None when all are fine, so the report stays quiet.
    A checker that has not written for 30 min is itself the alert (silence must not read as healthy)."""
    try:
        d = json.loads(SERVER_HEALTH.read_text(encoding="utf-8"))
        age_min = (now.timestamp() - float(d.get("checked_at") or 0)) / 60
    except Exception:  # noqa: BLE001
        return {"items": [{"title": "The server health check cannot be read", "detail": "backups and disk space are not being watched", "level": "critical"}],
                "link": BOT + "backup/"}
    if age_min > 30:
        return {"items": [{"title": f"The server health check has not run for {round(age_min)} min", "detail": "backups and disk space are not being watched",
                           "level": "critical"}], "link": BOT + "backup/"}
    items = [{"title": str(a.get("title") or "")[:120], "detail": str(a.get("detail") or "")[:220], "level": a.get("level") or "warning"}
             for a in d.get("alerts") or [] if str(a.get("id") or "").startswith(SERVER_ALERT_IDS)]
    return {"items": items[:6], "link": BOT + "backup/"} if items else None


def _times_note(person: str, now: datetime) -> str | None:
    """Vincent 2026-11-07 ~23:58 ICT "No rosie need to run elles time and cos run mine": Rosie alone sets Elle's day times each
    evening (core/plan_times.py). Today's plan without Rosie's dated line for today is flagged on Elle's report."""
    if person != "Elle":
        return None
    try:
        import plan_times as PT
        mine = (PT.load().get("people") or {}).get("Elle") or {}
    except Exception:  # noqa: BLE001
        return None
    row = mine.get(now.astimezone(ICT).date().isoformat())
    if row and row.get("set_by") == "rosie":
        return None
    return ("Elle's times not set by Rosie for today: the plan uses "
            + ("her default line." if mine.get("default") else "the built-in times (no default line yet)."))


def build(person: str, now: datetime | None = None, base: dict | None = None, with_money: bool = True) -> dict:
    import bottleneck as BN
    now = now or datetime.now(timezone.utc)
    role = PEOPLE[person]
    base = base or _all_kpis(now)
    k, net, wk = base["k"], base["net"], base["wk"]
    titles, numbers = BN.titles(), BN.numbers()
    stage_st = _stage_status(k)
    mine = [k[x] for x in (CEO_KPIS if role == "ceo" else COO_KPIS) if x in k]
    dec = _decisions(person)

    # bottlenecks: behind stages tied to this person's KPIs or decisions, upstream first
    tied: dict = {}
    for d in dec["items"]:
        if d.get("section"):
            tied.setdefault(d["section"], []).append(d)
    stages = []
    for s in ORDER:
        if s not in stage_st:
            continue
        ks = [x for x in mine if x["stage"] == s and x["status"] in ("red", "yellow")]
        ds = tied.get(s, [])
        if not ks and not ds:
            continue
        others = [x for x in k.values() if x["stage"] == s and x["status"] in ("red", "yellow") and x not in ks]
        stages.append({"section": s, "title": titles.get(s) or BN.FALLBACK.get(s, s), "number": numbers.get(s) or "",
                       "status": stage_st[s], "kpis": [x["key"] for x in ks],
                       "why": "; ".join(_short(x) for x in (ks or others)[:2]),
                       "decisions": [{"key": d["key"], "title": d["title"], "bot": d.get("bot")} for d in ds]})
    stages.sort(key=lambda s: (RANK[s["status"]], ORDER.index(s["section"])))
    shown = [x for x in mine if x["stage"] in stage_st and x["status"] in ("red", "yellow")]
    folded = [x for x in mine if x not in shown]
    on_track = [x for x in folded if x["status"] == "green"]
    grey = [x for x in folded if x["status"] == "grey"]
    other_dec = [d for d in dec["items"] if d.get("section") not in stage_st]

    # goal progress
    mo = net["mo"]
    if role == "ceo":
        tm, am = net["target_month"], net["month"]
        exp_m = tm * mo["frac"] if tm else None
        goal = {"month": {"label": f"NET {mo['label']}", "actual": am, "target": tm, "expected": round(exp_m, 2) if exp_m else None,
                          "unit": "$", "status": k["net_month"]["status"],
                          "text": (f"{_money(am)} of {_money(tm)} · should be {_money(exp_m)} by today" if am is not None and tm else "Not measured"),
                          "note": "Stacked, calendar month ICT (R-NET)"},
                "week": {"label": f"NET week {wk['label']}", "actual": net["week"], "target": net["target_week"],
                         "expected": k["net_week"]["expected"], "unit": "$", "status": k["net_week"]["status"],
                         "text": (f"{_money(net['week'])} of {_money(net['target_week'])} · should be {_money(k['net_week']['expected'])} by today"
                                  if net["week"] is not None and net["target_week"] else "Not measured")}}
    else:
        pp = k["prod_posted"]
        su = k["setup"]
        goal = {"week": {"label": f"Production Reels posted · {wk['label']}", "actual": pp["value"], "target": pp["target"],
                         "expected": pp["expected"], "unit": "", "status": pp["status"],
                         "text": (f"{pp['value_label']} · should be {pp['expected']:.0f} by today" if pp["value"] is not None and pp["expected"] is not None else pp["value_label"])},
                "month": {"label": "New accounts set up", "actual": su["value"], "target": su["target"], "expected": su["expected"], "unit": "",
                          "status": su["status"],
                          "text": (f"{su['value_label']} · should be {su['expected']:.0f} by now (7-day limit)" if su["value"] is not None and su["expected"] is not None else su["value_label"])}}

    # verdict
    top = stages[0] if stages else None
    if role == "ceo":
        head = goal["month"]
        lead = ("Behind on NET" if head["status"] in ("red", "yellow") else "On pace for NET") if head["actual"] is not None else "NET not measured"
        if k["prod_posted"]["status"] in ("red", "yellow") and head["status"] != "green":
            lead = f"Behind on NET and Reels ({k['prod_posted']['value_label']})"
    else:
        head = goal["week"]
        lead = (f"Behind on posting ({k['prod_posted']['value_label']} Production Reels)" if head["status"] in ("red", "yellow")
                else "Ops on pace")
    try:   # srcurgent-1108 (R-SOURCE-URGENT): the sourcing bottleneck line on top of both reports while source Reels are short
        import source_urgent as SU
        src_alert = SU.status(person, now)
    except Exception as exc:  # noqa: BLE001  the rest of the report still shows
        src_alert = {"short": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    if top:
        name = top["title"].split("·", 1)[-1].strip()
        if src_alert.get("short") and top["section"] == "S2":
            name = "source Reels"   # srcurgent-1108: say it plainly (S2's map title reads "Market intel → model")
        short = [_short(k[x]) for x in top["kpis"] if x in k][:2] or ([top["why"]] if top["why"] else [])
        if len(short) == 2 and short[0].split(" has ")[0] == short[1].split(" has ")[0] and " has " in short[1]:
            short = [short[0] + " and " + short[1].split(" has ", 1)[1]]   # "C5 has 0 working creators and 0.1 weeks of sources"
        verdict = f"{lead}: the #1 bottleneck is {name}" + (f" ({', '.join(short)})" if short else "")
        tone = "bad" if top["status"] == "red" else "warn"
    else:
        verdict = f"{lead}: nothing on your side is behind" if head.get("status") != "grey" else f"{lead}"
        tone = "ok" if head.get("status") == "green" else "warn"

    # today's 3 moves (Vincent 2026-11-07 "Yes add that": a thin Production / in-test cluster puts "Add N creators" FIRST, both cards)
    cm = _creators_move(now)
    moves = [cm] if cm else []
    used = {cm["href"]} if cm else set()
    for s in stages:
        m = _move_for(s["section"], role, k, s["decisions"], base["setup_rows"], None)
        if m and m["href"] not in used:
            moves.append(m)
            used.add(m["href"])
        if len(moves) == 3:
            break
    if len(moves) < 3:
        for d in other_dec:
            if len(moves) == 3:
                break
            href = f"#q-{d['key']}"
            if href not in used:
                moves.append({"text": f"Answer: {d['title']}", "href": href, "kind": "Decisions", "stage": d.get("section")})
                used.add(href)
    if len(moves) < 3:
        moves.append({"text": "Work through today's steps below", "href": DASH + "#day/morning", "kind": "Daily Planner", "stage": None})

    try:   # loop-1110 Phase 3: the CEO report moves ARE the back-plan tasks (core/back_plan), so report and tasks never disagree
        _bp = json.loads((STATE / "back_plan.json").read_text(encoding="utf-8"))
        _age = (now - datetime.fromisoformat(str(_bp.get("at")).replace("Z", "+00:00"))).total_seconds() / 3600
        if role == "ceo" and _age < 3 and _bp.get("moves"):
            moves = [{"text": str(m.get("text"))[:220], "href": DASH + "#week", "kind": "Back-plan", "stage": m.get("stage")} for m in _bp["moves"]]
    except Exception:  # noqa: BLE001
        pass
    out = {"v": 1, "person": person, "role": role, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "built_ict": now.astimezone(ICT).strftime("%a %b %-d %H:%M ICT"), "date": now.astimezone(ICT).date().isoformat(),
           "week": {"iso": wk["iso"], "label": wk["label"], "pct_elapsed": round(100 * wk["frac"])},
           "verdict": {"text": verdict, "tone": tone}, "goal": goal,
           "kpis": shown, "on_track": {"count": len(on_track), "labels": [x["label"] for x in on_track]},
           "not_measured": [{"label": x["label"], "why": x["note"]} for x in grey],
           "all_kpis": mine, "bottlenecks": stages,
           "other_decisions": len(other_dec), "decisions_ok": dec["ok"], "answered_today": dec["answered_today"],
           "moves": moves[:3], "rule": "A KPI or decision shows here only when its stage is behind; on-pace items fold into one line."}
    try:   # pos-up-1111: positioning so far, one line per launched model, above the fold (the full widget is on Conquer)
        import positioning_view as PV
        _pv = PV.build((_bp if isinstance(_bp, dict) else {}).get("offers")) if "_bp" in dir() else None
        if _pv is None:
            _pv = PV.build((json.loads((STATE / "back_plan.json").read_text(encoding="utf-8")) or {}).get("offers"))
        out["positioning"] = [{"name": m["name"], "word": m["word"], "tone": m["tone"], "text": m["text"],
                               "step": next((x["n"] for x in m["steps"] if x["state"] == "now"), None), "steps": len(m["steps"]),
                               "step_label": next((x["label"] for x in m["steps"] if x["state"] == "now"), None),
                               "ladder": [{"n": x["n"], "label": x["label"], "state": x["state"]} for x in m["steps"]],   # pos-ladder-1111
                               "clusters": [{"id": c["id"], "result": c["result"], "tone": c["tone"]} for c in m.get("clusters") or []]}
                              for m in (_pv or {}).get("models") or [] if m.get("launched")]
    except Exception:  # noqa: BLE001  the line never takes the report down
        out["positioning"] = []
    try:   # battle-1112: the Battle brief (what changed on the field, each line a deep link into the Battle map)
        import battle_brief as _BB
        out["battle"] = _BB.for_report(person)
    except Exception:  # noqa: BLE001  the brief never takes the report down
        out["battle"] = None
    out["source_alert"] = src_alert   # srcurgent-1108: hf-mreport.js draws it above the fold (Elle: read-only)
    out["server_alert"] = _server_alert(now) if role == "ceo" else None   # backupwatch-1110: only when something is failing
    out["stuck_alert"] = _stuck_alert(now) if role == "ceo" else None     # stuckwatch-1110: only while work is not moving
    if role == "ceo":
        out["path"] = _path(now)
        out["money"] = _spend(now) if with_money else None
        out["bets"] = _bets()
    else:
        out["accounts"] = _health(now, base["setup_rows"])
        out["setup"] = base["setup_rows"]
        out["sent_back"] = _sent_back(now)
        out["times_note"] = _times_note(person, now)
        out["held"] = base["held_rows"]
    out["timeline"] = _timeline(person, stage_st)
    out["flow"] = _flow(stage_st, out["timeline"], dec["items"], titles, numbers, {s["section"] for s in stages})
    out["solved"] = solved(out, now)
    out["spark_note"] = "Trend lines appear once a number has 4+ daily reads."
    _sparks(out, now)
    try:   # models-1111 part 11: one row per model next to the total, only with 2+ models (one model = the report is unchanged)
        import model_board as _MB
        _bm = _MB.summary(money=(role == "ceo" and with_money))
        if _bm:
            out["by_model"] = _bm
    except Exception:  # noqa: BLE001  the report never blanks because of this block
        pass
    try:   # lanes-1111 (Vincent 2026-11-11): the compare table + one lane per launched model. Read from the hourly back-plan.
        import model_kpis as _MK
        _blk = _MK.report_block(_MK.cached(), _load("back_plan.json", {}) or {}, money=(role == "ceo" and with_money))
        if _blk:
            out["models"] = _blk
            _shown = [x["key"] for x in out.get("kpis") or []]
            out["models"]["blended"] = [x for x in _shown if _blk["split"] and _MK.SCOPE.get(x) == "model"]   # the page draws these in the lanes only
    except Exception:  # noqa: BLE001  the report never blanks because of this block
        pass
    try:   # birdseye-1111 (Vincent 2026-11-11): the one picture on top, the goal + the machine + the tightest step (core/birdseye.py).
        import birdseye as _BE   # Same picture for both people (all KPIs, not only this person's); the climb only where the path is shown.
        out["birdseye"] = _BE.from_report(out, _BE.funnel_cached(), k=base["k"], mk=_BE.model_kpis_cached(), funnels=_BE.funnels_cached(), buyers=_BE.buyers_cached())   # birdseye-models-1111, buyers-split-1111 / ceo-cards-1111
    except Exception:  # noqa: BLE001  the report never blanks because of this block
        pass
    return out


def _timeline(person: str, stage_st: dict) -> dict | None:
    """Vincent 2026-11-07: "i can see the bot works and task on the calendar as part of the report". Today's lanes from the one
    bot-day feed (core/bot_day.py = the Calendar read model + bridge jobs + posts); this person's lane first, then the other
    person, then the bots. A failed or stuck item on a behind stage carries bn=True (the red mark)."""
    try:
        import bot_day as BD
        d = BD.cached(None, person)
    except Exception as exc:  # noqa: BLE001  the rest of the report still shows
        return {"error": f"The bot day could not be read ({type(exc).__name__})."}
    other = "Elle" if person == "Vincent" else "Vincent"
    order = {"p:" + person: 0, "p:" + other: 1}
    lanes = sorted(d.get("lanes") or [], key=lambda l: (order.get(l["id"], 2), (d.get("lanes") or []).index(l)))
    items = []
    for i in d.get("items") or []:
        items.append({**{k: i.get(k) for k in ("id", "lane", "kind_label", "title", "start", "end", "status", "word", "stage", "link")},
                      "detail": (i.get("detail") or "")[:160], "bn": i.get("status") == "failed" and i.get("stage") in stage_st})
    tot = {s: sum((l.get("counts") or {}).get(s, 0) for l in lanes if l["group"] == "bots") for s in ("done", "running", "failed", "retried", "upcoming")}
    return {"date": d.get("date"), "now": d.get("now"), "now_ict": d.get("now_ict"), "window": d.get("window"), "lanes": lanes,
            "items": items, "calendar_link": d.get("calendar_link"), "bots_total": tot, "status_words": d.get("status_words"),
            "first": person, "summary": d.get("summary")}


FLOW_SHORT = {"S1": "Plan + goals", "S2": "Sources", "S3": "Accounts", "S4": "Vertical pick", "S5": "Reel factory", "S6": "Publish",
              "S7": "Analyst reads", "S8": "Stage A", "S9": "Production read", "S10": "Money", "S11": "People + bots"}


def _flow(stage_st: dict, tl: dict | None, decisions: list, titles: dict, numbers: dict, listed: set) -> list[dict]:
    """Vincent 2026-11-07: "I like to see whats going on like an birdeyes view". The 11 system-map stages in order, each one word:
    waiting on you (a decision of this person's is tied to it) > stuck (a KPI behind, or bot work still failed today) > working
    (bot work done or running today) > quiet. Stuck / waiting stages link to their decision or their bottleneck row."""
    items = [i for i in ((tl or {}).get("items") or []) if str(i.get("lane", "")).startswith("bot:")]
    out = []
    for n in range(1, 12):
        s = f"S{n}"
        mine = [i for i in items if i.get("stage") == s]
        run = sum(1 for i in mine if i["status"] == "running")
        done = sum(1 for i in mine if i["status"] == "done")
        bad = sum(1 for i in mine if i["status"] == "failed")
        decs = [d for d in decisions if d.get("section") == s]
        behind = s in stage_st
        if decs:
            st, word = "you", "Waiting on you"
        elif behind or bad:
            st, word = "stuck", "Stuck"
        elif run or done:
            st, word = "working", "Working"
        else:
            st, word = "quiet", "Quiet today"
        bits = []
        if run:
            bits.append(f"{run} running")
        if done:
            bits.append(f"{done} done")
        if bad:
            bits.append(f"{bad} failed")
        link = f"#q-{decs[0]['key']}" if decs else (f"#mr-bn-{s}" if s in listed else "")
        out.append({"section": s, "title": (titles.get(s) or s).split("·", 1)[-1].strip(), "short": FLOW_SHORT.get(s, s), "status": st, "word": word,
                    "counts": {"running": run, "done": done, "failed": bad},
                    "behind": stage_st.get(s), "today": ", ".join(bits) or "no bot work today", "number": numbers.get(s) or "",
                    "decision": decs[0]["title"] if decs else None, "link": link})
    return out


# ------------------------------------------------------------------------------------------------ snapshots + diff
def _snap_row(rep: dict) -> dict:
    return {"kpis": {x["key"]: {"v": x["value"], "s": x["status"], "l": x["label"], "vl": x["value_label"]} for x in rep["all_kpis"]},
            "stages": {s["section"]: {"s": s["status"], "t": s["title"], "n": s["number"]} for s in rep["bottlenecks"]},
            "decisions": [d["key"] for s in rep["bottlenecks"] for d in s["decisions"]],
            "goal": {k2: v2.get("actual") for k2, v2 in (rep.get("goal") or {}).items()}}


def _baseline(person: str, now: datetime) -> tuple[str | None, dict | None]:
    d = (_load(SNAP, {}) or {}).get("days") or {}
    today = now.astimezone(ICT).date().isoformat()
    past = sorted(x for x in d if x < today and person in (d[x] or {}))
    return (past[-1], d[past[-1]][person]) if past else (None, None)


def autopilot_items(person: str, now: datetime) -> list:
    """ap1128 Task 3.3: the Board's "Autopilot today" rows over the last 24 h (decided, spent, left for him), once a day in the
    solved list. Vincent only (the spend is money). Read-only; a failed read adds nothing."""
    if person != "Vincent":
        return []
    try:
        import today_view as _TV
        since = (now - timedelta(hours=24)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ap = _TV.autopilot_today(now=now, since=since)
    except Exception:  # noqa: BLE001  the report never blanks because of this block
        return []
    return [{"text": "Autopilot: " + r["title"] + (f" · {r['sub']}" if r.get("sub") else ""),
             "to": "green" if r.get("mark") == "ok" else "yellow", "autopilot": True} for r in ap.get("rows") or []]


def solved(rep: dict, now: datetime) -> dict:
    day, base = _baseline(rep["person"], now)
    ap = autopilot_items(rep["person"], now)   # ap1128 3.3
    if not base:
        return {"since": None, "items": ap, "slipped": [],
                "note": "The first daily snapshot is taken at 06:25 ICT; from tomorrow this shows what got solved since."}
    items, slipped = [], []
    cur = {x["key"]: x for x in rep["all_kpis"]}
    for key, was in (base.get("kpis") or {}).items():
        x = cur.get(key)
        if not x:
            continue
        a, b = RANK.get(was.get("s"), 2), RANK.get(x["status"], 2)
        if was.get("s") in ("red", "yellow") and x["status"] in ("green", "yellow") and b > a:
            items.append({"text": f"{x['label']}: {was.get('vl')} -> {x['value_label']}", "to": x["status"]})
        elif was.get("s") in ("green", "yellow") and x["status"] in ("red", "yellow") and b < a:
            slipped.append({"text": f"{x['label']}: {was.get('vl')} -> {x['value_label']}", "to": x["status"]})
    now_st = {s["section"] for s in rep["bottlenecks"]}
    for s, was in (base.get("stages") or {}).items():
        if s not in now_st:
            items.append({"text": f"{was.get('t') or s} is no longer behind", "to": "green"})
    still = {d["key"] for s in rep["bottlenecks"] for d in s["decisions"]}
    gone = [k2 for k2 in base.get("decisions") or [] if k2 not in still]
    if gone:
        items.append({"text": f"{len(gone)} decision{'s' if len(gone) != 1 else ''} on a bottleneck answered or closed", "to": "green"})
    return {"since": day, "items": items[:6] + ap, "slipped": slipped[:4], "note": ""}


def _sparks(rep: dict, now: datetime) -> None:
    """7-day trend per KPI from the daily snapshots (only shown with 4+ real reads); NET uses the Stacked daily ledger."""
    d = (_load(SNAP, {}) or {}).get("days") or {}
    days = sorted(d)[-6:]
    for x in rep["all_kpis"]:
        if x.get("spark"):
            continue
        pts = [{"d": day[5:], "v": ((d[day].get(rep["person"]) or {}).get("kpis") or {}).get(x["key"], {}).get("v")} for day in days]
        pts.append({"d": "now", "v": x["value"]})
        if sum(1 for p in pts if p["v"] is not None) >= 4:
            x["spark"] = pts


def snapshot(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    base = _all_kpis(now)
    day = now.astimezone(ICT).date().isoformat()
    row = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    for p in PEOPLE:
        row[p] = _snap_row(build(p, now, base=base, with_money=False))
    if not dry:
        s = _load(SNAP, {"days": {}}) or {"days": {}}
        s.setdefault("days", {})[day] = row
        for old in sorted(s["days"])[:-21]:
            s["days"].pop(old, None)
        s["rule"] = "One row per ICT day at 06:25; the Morning Report diffs today against the newest earlier day."
        _save(SNAP, s)
    return {"day": day, "dry": dry, "people": {p: {"kpis": len(row[p]["kpis"]), "stages": list(row[p]["stages"])} for p in PEOPLE}}


_BUILDING: dict = {}   # singleflight-1115: one build lock per person


def cached(person: str, ttl: int = 60) -> dict:
    """The route's entry: one build per person per minute (the money view and inbox have their own caches).
    singleflight-1115: callers that arrive while a build runs wait for it instead of starting their own (the Push list and the
    War Room ask at the same time from several screens; parallel ~15 s builds made each one take minutes)."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(person)
        if hit and now - hit[0] < ttl:
            return hit[1]
        bl = _BUILDING.setdefault(person, threading.Lock())
    with bl:
        with _LOCK:
            hit = _MEMO.get(person)
            if hit and time.time() - hit[0] < ttl:
                return hit[1]
        rep = build(person)
        with _LOCK:
            _MEMO[person] = (time.time(), rep)
    return rep


def _owner_numbers(dry: bool) -> None:
    """org-1203: the daily number report per owner bot (core/owner_numbers.py), right after the day's snapshot. Never stops the report."""
    try:
        import owner_numbers as _ON
        _ON.write(dry=dry)
    except Exception as exc:  # noqa: BLE001
        print("owner numbers failed:", type(exc).__name__, str(exc)[:160])


def main(argv=None) -> int:
    a = list(argv if argv is not None else sys.argv[1:])
    cmd = a[0] if a else "show"
    if cmd == "snapshot":
        print(json.dumps(snapshot(dry="--dry" in a), indent=1))
        _owner_numbers("--dry" in a)
        return 0
    person = a[1] if len(a) > 1 and a[1] in PEOPLE else "Vincent"
    print(json.dumps(build(person, with_money="--no-money" not in a), indent=1, ensure_ascii=False, default=str))
    return 0



def phone_pv(camps: dict, now: datetime, days: int = 14) -> dict:
    """pvreads-1112. Pure. Profile visits per reach from the Test Reel rows read on the phone (profile visits > 0 and reach > 0;
    a 0 is Zernio's placeholder). -> {pct, n, pv, reach} for the last `days`, plus the last read day ever (last, last_pct, last_n)."""
    cs = camps.get("campaigns") if isinstance(camps, dict) else camps
    cs = cs if isinstance(cs, list) else list((cs or {}).values())
    rows = []
    for c in cs or []:
        for r in ((c.get("qualification_read") or {}).get("rows") or []) if isinstance(c, dict) else []:
            try:
                pv, rc = float(r.get("profile_visits") or 0), float(r.get("reach") or 0)
            except (TypeError, ValueError):
                continue
            t = _ts(r.get("published_at"))
            if pv > 0 and rc > 0 and t:
                rows.append((t, pv, rc))
    out = {"pct": None}
    if not rows:
        return out
    rows.sort()
    recent = [r for r in rows if now - r[0] <= timedelta(days=days)]
    if recent:
        pv, rc = sum(r[1] for r in recent), sum(r[2] for r in recent)
        out.update(pct=round(100 * pv / rc, 2), n=len(recent), pv=int(pv), reach=int(rc))
    last_day = rows[-1][0].date()
    last = [r for r in rows if (rows[-1][0] - r[0]).days <= 7]
    out.update(last=last_day.isoformat(), last_n=len(last), last_pct=round(100 * sum(r[1] for r in last) / sum(r[2] for r in last), 2))
    return out


if __name__ == "__main__":
    sys.exit(main())
