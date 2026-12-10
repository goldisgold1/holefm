"""The Goals banner, v2 "blank canvas" (Vincent 2026-11-04 change request; brief by COS Secretary 2).

Nothing about the goals is fixed in code. state/goals_plan.json (version 2) holds:
  goals          any number of goals: title, metric, target, period (month / week / custom start-end, or every month / week),
                 optional parent (a month goal can roll up to a bigger one), optional account or cluster, pace style
                 (straight line, follow the child goals, a custom curve, or reach by the end), draft flag, optional OKR link
  metrics        custom metrics on top of hole.fm's 20: a name plus a hole.fm source, a sum, a per-day rate, or numbers people
                 type in (each with who and when)
  metric_source  one source per metric (NET: the Stacked money check or the Goals page's HoleAI chat stats); the other is flagged
  pins           which goals the headline shows, which boxes the chain and pipeline rows show (in order), which goal the tracker follows
  log, requests  every change with who, when, why; used request ids

Every number comes from hole.fm: goals.py (OKRs, Account OS output targets, period actuals, on_pace / behind), the Autopilot money
check (state/autoloop.json), production batches + source supply (fuel), problems.py (CEO list). A goal with no data shows "not measured";
nothing is guessed. OKR-linked goals stay in sync with goals.json both ways: OKR edits on the Goals page flow in here, and banner/COS
edits to an OKR goal are written through the same goals.set_okrs path the Goals page uses (POST /api/goals).

Writes (banner edit-in-place and the goals MCP for COS) all need Vincent's own words, a reason, a unique request_id and the current
revision. Archive only, never delete. These tools never touch rules, caps, Autopilot, mappings or Brand Core.
"""
from __future__ import annotations

import base64
import copy
import fcntl
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))
STATE = ROOT / "state"
PLAN = STATE / "goals_plan.json"
PLAN_V1 = STATE / "goals_plan.v1.json"
LOCK = STATE / ".goals_plan.lock"
HIST = STATE / "goals_month_history.json"
SNAP = STATE / "goals_banner_cache.json"
ICT = ZoneInfo("Asia/Bangkok")  # ICT, UTC+7 (Asia/Saigon is not in this server's tz database)
DASH = os.environ.get("GOALS_DASH_URL", "http://127.0.0.1:8765")
IN_DASH = False  # the dashboard sets this: OKR writes then call goals.set_okrs in-process (the same code POST /api/goals runs)

PERIOD_TTL = 300
WORDS = {"green": "On pace", "yellow": "A little behind", "red": "Behind", "grey": "Not measured", "none": "No target set",
         "future": "Not started", "measuring": "Measuring…"}
# Vincent 2026-11-05 (COS brief): NET counts the calendar month (ICT) from Stacked transactions; the money check's number
# is Stacked analytics period=month = a rolling 30 days, kept and labelled as such.
NET_SOURCES = {"stacked_month": "Stacked, calendar month", "money": "Stacked money check (Autopilot), last 30 days",
               "holefm": "Goals page (HoleAI chat stats, link-attributed NET only)"}
NET_STACKED = ("stacked_month", "money")
NET_DEFAULT = "stacked_month"
# L04 (PC Claude 2026-11-06, Vincent: "let handle 2345"): New subscribers / First buyers can read Stacked itself (members joined /
# first purchases per ICT day, core/stacked_fans.py) instead of HoleAI chat stats (sales within 3 h of a link click only).
FAN_SOURCES = {"stacked": "Stacked (real members joined / first purchases, ICT days)",
               "holefm": "HoleAI chat stats (sales within 3 h of a link click only)"}
FAN_METRICS = ("subs", "first_buyers")
NET_FLAG_USD = 25  # two NET sources that differ by more than this get the small flag
OUTPUT_METRICS = ("normal_reels", "trial_reels", "stories", "carousels")
PACE_STYLES = ("linear", "children", "curve", "end")
FIELDS = ("title", "metric", "target", "period", "parent", "account", "cluster", "pace", "draft", "note", "model")   # goal-models-1111
_MEM: dict = {}
_MEM_LOCK = threading.Lock()


# ---------------------------------------------------------------- helpers
def _now() -> datetime:
    return datetime.now(ICT)


def _ict(dt: datetime | None = None) -> str:
    return (dt or _now()).astimezone(ICT).strftime("%a %b %-d %H:%M ICT")


def _read(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _atomic(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _band(actual, pace) -> str:
    """Green at/above pace, yellow within 20% behind, red more than 20% behind, grey when not measured."""
    if actual is None:
        return "grey"
    if not pace or actual >= pace:
        return "green"
    return "yellow" if actual >= pace * 0.8 else "red"


def _from_holefm(status: str | None, actual, expected) -> str:
    """hole.fm's own status wins (on_pace / behind / done); the percent band only splits behind into yellow / red."""
    if status in ("done", "on_pace"):
        return "green"
    if status == "behind":
        return "yellow" if (actual is not None and expected and actual >= expected * 0.8) else "red"
    if status == "unknown":
        return "grey"
    return None


def _G():
    import goals as G
    return G


def _mlabel(key: str) -> str:
    return datetime.strptime(key, "%Y-%m").strftime("%b %Y")


def _mshort(key: str) -> str:
    return datetime.strptime(key, "%Y-%m").strftime("%b")


def _d(s) -> date:
    return date.fromisoformat(str(s)[:10])


def _fmt_d(d0: date) -> str:
    return d0.strftime("%b %-d, %Y")


# ---------------------------------------------------------------- the plan (v2) + migration from v1
def _default_metrics() -> list:
    return [
        {"id": "reels_posted", "name": "Reels posted (normal + trial)", "kind": "sum", "of": ["normal_reels", "trial_reels"],
         "unit": None, "created": {"by": "migration", "at": "2026-11-04"}},
        {"id": "reels_per_day", "name": "Reels per day", "kind": "per_day", "of": "reels_posted", "unit": None,
         "created": {"by": "migration", "at": "2026-11-04"}},
        {"id": "clusters_proven", "name": "Clusters proven", "kind": "source", "source": "clusters_proven", "level": True,
         "unit": None, "created": {"by": "migration", "at": "2026-11-04"}},
    ]


def _migrate(v1: dict) -> dict:
    """v1 (fixed master / stretch / steps) -> v2 goal list. Nothing is lost: each fixed number becomes a normal goal."""
    now = _now()
    made = {"by": "migration from fixed slots", "at": _ict(now)}
    master = (v1.get("master") or {}).get("target", 20000)
    stretch = v1.get("stretch") or {"target": 200000, "from": "2026-11", "to": "2027-04"}
    steps = v1.get("steps") or []
    goals = [
        {"id": "net-month", "title": "NET every month", "metric": "net", "target": float(master),
         "period": {"kind": "month", "every": True}, "pace": {"style": "linear"}, "draft": False, "state": "active", "created": made},
    ]
    s0, s1 = stretch.get("from", "2026-11"), stretch.get("to", "2027-04")
    y, m = (int(x) for x in s1.split("-"))
    end_excl = date(y + (m == 12), m % 12 + 1, 1)
    goals.append({"id": "net-6m", "title": f"NET {_mshort(s0)}–{_mshort(s1)} total", "metric": "net", "target": float(stretch["target"]),
                  "period": {"kind": "custom", "start": f"{s0}-01", "end": (end_excl - timedelta(days=1)).isoformat()},
                  "pace": {"style": "children"}, "draft": True, "state": "active", "created": made})
    sub = (("production_accounts", "accounts_producing", "Accounts in Production"), ("reels_per_day", "reels_per_day", "Reels per day"),
           ("views", "views", "Views"))
    for s in steps:
        mk = s["month"]
        gid = f"net-{mk}"
        goals.append({"id": gid, "title": f"NET {_mlabel(mk)}", "metric": "net", "target": float(s["target"]),
                      "period": {"kind": "month", "month": mk}, "parent": "net-6m", "pace": {"style": "linear"}, "draft": True,
                      "state": "active", "created": made})
        for f, metric, label in sub:
            if s.get(f) is not None:
                goals.append({"id": f"{metric}-{mk}", "title": f"{label} {_mshort(mk)}", "metric": metric, "target": float(s[f]),
                              "period": {"kind": "month", "month": mk}, "parent": gid, "pace": {"style": "linear"}, "draft": True,
                              "state": "active", "created": made})
    cur = now.strftime("%Y-%m")
    head = [g for g in (f"net-{cur}", "net-6m", "net-month") if any(x["id"] == g for x in goals)]
    return {
        "version": 2, "status_note": v1.get("status_note") or "Plan numbers (draft, not yet signed OKRs)",
        "goals": goals, "metrics": _default_metrics(), "metric_source": {"net": NET_DEFAULT},
        "pins": {"headline": head,
                 "chain": [{"id": f"c-{m}", "metric": m} for m in
                           ("reels_posted", "views", "profile_visits", "link_clicks", "subs", "first_buyers", "net")],
                 "pipeline": [{"id": f"p-{m}", "metric": m} for m in
                              ("accounts_created", "accounts_qualified", "accounts_roles", "accounts_producing", "clusters_tested",
                               "tests_decided", "clusters_proven")],
                 "tracker": "net-6m"},
        "archived_v1": v1.get("archived") or [], "requests": v1.get("requests") or [], "log": v1.get("log") or [],
    }


def load_plan() -> dict:
    try:
        d = json.loads(PLAN.read_text(encoding="utf-8"))
    except FileNotFoundError:
        d = {}
    if d.get("version") != 2:
        if d and not PLAN_V1.exists():
            _atomic(PLAN_V1, d)  # keep the v1 file as it was
        d = _migrate(d or {})
        _atomic(PLAN, d)
    if d and not d.get("net_calendar_v1"):  # COS brief 2026-11-05: calendar-month Stacked NET becomes the default, once
        old = (d.get("metric_source") or {}).get("net", "money")
        d.setdefault("metric_source", {})["net"] = NET_DEFAULT
        d["net_calendar_v1"] = _ict()
        d.setdefault("log", []).append({"at": _ict(), "at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                                        "by": "Claude (COS brief)", "tool": "metric_set_source", "from": old, "to": NET_DEFAULT,
                                        "reason": "NET must count the calendar month, not the last 30 days (brief Nov 5)",
                                        "owner_instruction": "Vincent via COS Secretary 2 brief, Nov 5 2026"})
        try:
            _atomic(PLAN, d)
        except OSError:
            pass
    for k, v in (("goals", []), ("metrics", []), ("metric_source", {"net": NET_DEFAULT}), ("log", []), ("requests", []),
                 ("pins", {"headline": [], "chain": [], "pipeline": [], "tracker": None})):
        d.setdefault(k, copy.deepcopy(v))
    return d


def _write_plan(d: dict) -> None:
    _atomic(PLAN, d)


# ---------------------------------------------------------------- metrics
def metric_catalog(plan: dict) -> dict:
    G = _G()
    out = {}
    for mid, t in G.METRICS.items():
        src = t[3]
        if mid == "net":
            sel = plan.get("metric_source", {}).get("net", NET_DEFAULT)
            src = NET_SOURCES.get(sel, src)
        elif mid in FAN_METRICS and plan.get("metric_source", {}).get(mid) == "stacked":
            src = FAN_SOURCES["stacked"]
        out[mid] = {"id": mid, "name": t[0], "kind": "holefm", "level": t[2] == "level", "unit": "$" if mid == "net" else None,
                    "source_label": src, "builtin": True}
    for m in plan.get("metrics") or []:
        if m.get("state") == "archived":
            continue
        k = m["kind"]
        if k == "sum":
            lab = "sum of " + " + ".join(out.get(x, {}).get("name", x) for x in m.get("of") or [])
        elif k == "per_day":
            lab = "per day of " + str(out.get(m.get("of"), {}).get("name", m.get("of")))
        elif k == "manual":
            lab = "typed in (who and when kept)"
        elif m.get("source") == "clusters_proven":
            lab = "distinct C# clusters among non-archived Production tests"
        else:
            lab = str(m.get("source") or k)
        out[m["id"]] = {"id": m["id"], "name": m["name"], "kind": m["kind"], "level": bool(m.get("level")), "unit": m.get("unit"),
                        "source_label": lab, "builtin": False, "agg": m.get("agg")}
    return out


def _period_tot(s: datetime, e: datetime, stale_ok: bool = False) -> dict | None:
    """hole.fm's own period actuals (goals._period_actuals, the code the Goals page uses). None while not yet measured."""
    key = ("period", s.isoformat(), e.isoformat())
    with _MEM_LOCK:
        hit = _MEM.get(key)
    if hit and (stale_ok or time.time() - hit[0] < PERIOD_TTL):
        return hit[1]
    if stale_ok:
        _measure_bg(s, e)
        return hit[1] if hit else None
    return _measure(s, e)


def _measure(s: datetime, e: datetime) -> dict:
    G = _G()
    now = datetime.now(G.TZ)
    if s > now:
        out = {"total": {}, "by_account": {}}
    else:
        try:
            st = G._load()
            accounts = G._accounts(_progress())
            r = G._period_actuals(accounts, s, e, now, st["log"], G._cache_load())
            out = {"total": r.get("total") or {}, "by_account": r.get("by_account") or {}}
        except Exception:  # noqa: BLE001  a provider read failing shows "not measured", never a guess
            out = {"total": {}, "by_account": {}}
    with _MEM_LOCK:
        _MEM[("period", s.isoformat(), e.isoformat())] = (time.time(), out)
    return out


def _measure_bg(s: datetime, e: datetime) -> None:
    k = ("measuring", s.isoformat(), e.isoformat())
    with _MEM_LOCK:
        if _MEM.get(k):
            return
        _MEM[k] = True

    def run():
        try:
            _measure(s, e)
        finally:
            with _MEM_LOCK:
                _MEM.pop(k, None)
    threading.Thread(target=run, daemon=True).start()


def _memo(key: str, fn, stale_ok: bool = False, ttl: float = PERIOD_TTL):
    """Slow hole.fm reads (the tests record takes ~7 s): kept 5 minutes; a rebuild after a goal change reuses the last value."""
    with _MEM_LOCK:
        hit = _MEM.get(("memo", key))
    if hit and (stale_ok or time.time() - hit[0] < ttl):
        return hit[1]
    v = fn()
    with _MEM_LOCK:
        _MEM[("memo", key)] = (time.time(), v)
    return v


def _progress(stale_ok: bool = False) -> list:
    return _memo("progress", lambda: _G()._progress(), stale_ok)


def _clusters_proven() -> int | None:
    camps = (_read("campaigns.json", {}) or {}).get("campaigns") or []
    seen = set()
    for c in camps:
        if not isinstance(c, dict) or c.get("archived"):
            continue
        if "production" not in f"{c.get('ofm_stage')} {c.get('stage')}".lower():
            continue
        import vertical_id as _VID
        sc = c.get("strategy_cluster")
        raw = (sc.get("id") or sc.get("label")) if isinstance(sc, dict) else sc
        cid = _VID.norm_id(raw)
        if cid:
            seen.add(cid)
    return len(seen) if camps else None


HIST_ALIAS = {"production_accounts": "accounts_producing"}


def _hist() -> dict:
    h = _read(HIST.name, {}) or {}
    for mk, row in h.items():
        for old, new in HIST_ALIAS.items():
            if old in row and new not in row:
                row[new] = row[old]
    return h


def _hist_save(mkey: str, row: dict) -> None:
    """Last measured value per month and metric, so a past month keeps its number (the money check only holds this month)."""
    row = {k: v for k, v in row.items() if v is not None}
    if not row:
        return
    h = _read(HIST.name, {}) or {}
    cur = h.get(mkey) or {}
    cur.update(row)
    cur["as_of"] = _ict()
    h[mkey] = cur
    try:
        _atomic(HIST, h)
    except OSError:
        pass


class Ctx:
    """One build's view of hole.fm: money check, goals.py view, history; values are computed once per (metric, period)."""

    def __init__(self, plan: dict, stale_ok: bool = False):
        self.plan, self.stale_ok, self.now = plan, stale_ok, _now()
        self.cat = metric_catalog(plan)
        self.money = (_read("autoloop.json", {}) or {}).get("money") or {}
        try:
            import stacked_month as SM
            self.sm = SM.current()
        except Exception:  # noqa: BLE001
            self.sm = {}
        self.hist = _hist()
        G = _G()
        self.view = G.view()  # goals.py keeps its own 5-minute cache
        self.krs = {k["id"]: k for k in self.view.get("key_results") or []}
        self.out = {o["metric"]: o for o in self.view.get("output") or []}
        self.cur_month = self.view["month"]["key"]
        self.measuring = False
        self._v: dict = {}
        self.cur_row: dict = {}

    def value(self, mid: str, s: datetime, e: datetime, account: str | None = None):
        k = (mid, s.isoformat(), e.isoformat(), account)
        if k not in self._v:
            self._v[k] = self._value(mid, s, e, account)
        return self._v[k]

    def _value(self, mid, s, e, account):
        """(value, note). value None = not measured."""
        now = self.now
        if s > now:
            return None, "not started"
        m = self.cat.get(mid)
        if not m:
            return None, f"unknown metric {mid}"
        if account and str(account).startswith("model:") and m["kind"] not in ("sum", "per_day", "manual"):
            import goal_models as GM   # goal-models-1111: a model's number = her accounts only
            return GM.value(self, mid, s, e, str(account)[6:])
        whole_months = s.day == 1 and s.hour == 0 and e.day == 1 and e.hour == 0
        cur_m = now.strftime("%Y-%m")
        if mid in FAN_METRICS and self.plan.get("metric_source", {}).get(mid) == "stacked":   # L04
            import stacked_fans as SF
            return SF.between(mid, s, e, account)
        if mid == "net" and self.plan.get("metric_source", {}).get("net", NET_DEFAULT) == "stacked_month" and not account:
            import stacked_month as SM
            v, note = SM.net_between(s, e, now)
            if v is not None and s <= now < e and whole_months and e - s < timedelta(days=32):
                self.cur_row["net"] = v
            return v, note
        if mid == "net" and self.plan.get("metric_source", {}).get("net", NET_DEFAULT) == "money" and not account:
            if not whole_months:
                return None, "the Stacked money check measures whole months only"
            total, ok, mk = 0.0, True, s.strftime("%Y-%m")
            while mk < e.strftime("%Y-%m") and mk <= cur_m:
                if mk == cur_m:
                    v = self.money.get("net") if self.money.get("month") == cur_m else None
                    if v is not None:
                        self.cur_row["net"] = v
                else:
                    v = (self.hist.get(mk) or {}).get("net")
                if v is None:
                    ok = False
                    break
                total += float(v)
                y, mm = (int(x) for x in mk.split("-"))
                mk = f"{y + (mm == 12)}-{mm % 12 + 1:02d}"
            return (round(total, 2), None) if ok else (None, "no Stacked number for a month in this period")
        if m["kind"] == "sum":
            got = [self.value(x, s, e, account) for x in self._custom(mid).get("of") or []]   # sum-why-1111
            parts = [p[0] for p in got if p[0] is not None]
            why = (got[0][1] if got and str(account or "").startswith("model:") else None) or "parts not measured"
            return (sum(parts), None) if parts else (None, why)
        if m["kind"] == "per_day":
            base = self.value(self._custom(mid).get("of"), s, e, account)[0]
            if base is None:
                return None, "not measured"
            days = max(1.0, (min(now, e) - s).total_seconds() / 86400)
            return round(base / days, 1), None
        if m["kind"] == "manual":
            c = self._custom(mid)
            rows = [r for r in c.get("entries") or [] if s.date() <= _d(r["date"]) < e.date()
                    and (not account or r.get("account") == account)]
            if not rows:
                return None, "nothing typed in for this period"
            if (c.get("agg") or "latest") == "sum":
                return sum(float(r["value"]) for r in rows), None
            r = max(rows, key=lambda r: (r["date"], r.get("at_utc", "")))
            return float(r["value"]), f"typed in by {r.get('by')} ({r.get('at')})"
        level = m.get("level")
        if level and not (s <= now < e):
            if whole_months and e - s < timedelta(days=32):
                v = (self.hist.get(s.strftime("%Y-%m")) or {}).get(mid)
                return (v, "last measured value") if v is not None else (None, "not measured for that month")
            return None, "a level is only measured now"
        if level and m["kind"] == "holefm" and not account:
            return self._levels().get(mid), None
        if m["kind"] == "source":
            src = self._custom(mid).get("source")
            if src == "clusters_proven":
                v = _clusters_proven() if (s <= now < e) else None
                return v, None if v is not None else "not measured"
            return None, f"unknown source {src}"
        # hole.fm metric (goals.py)
        if mid in OUTPUT_METRICS and not account and self._is_this_week(s, e) and mid in self.out:
            return self.out[mid].get("actual"), None
        r = _period_tot(s, e, self.stale_ok)
        if r is None:
            self.measuring = True
            return None, "measuring"
        if account:
            v = (r.get("by_account") or {}).get(account, {}).get(mid)
        else:
            v = (r.get("total") or {}).get(mid)
        return v, None

    def _levels(self) -> dict:
        """Where the account levels stand now: the same count goals.view() makes (macro >= 3 / 4 / 5 on the tests record)."""
        if not hasattr(self, "_lv"):
            try:
                prog = _progress(self.stale_ok)
                self._lv = {"accounts_qualified": sum(1 for r in prog if (r.get("macro") or 0) >= 3),
                            "accounts_roles": sum(1 for r in prog if (r.get("macro") or 0) >= 4),
                            "accounts_producing": sum(1 for r in prog if (r.get("macro") or 0) >= 5)}
            except Exception:  # noqa: BLE001
                self._lv = {}
        return self._lv

    # goal-models-1111: what core/goal_models needs to measure one model (her accounts only)
    def progress(self):
        try:
            return _progress(self.stale_ok)
        except Exception:  # noqa: BLE001
            return None

    def period(self, s, e):
        r = _period_tot(s, e, self.stale_ok)
        if r is None:
            self.measuring = True
        return r

    def model_net(self, model_id):
        try:
            import model_kpis as MK
            m = next((x for x in (MK.cached() or {}).get("models") or [] if x.get("id") == model_id), None)
            return (((m or {}).get("kpis") or {}).get("net_model") or {}).get("value")
        except Exception:  # noqa: BLE001
            return None

    def _custom(self, mid: str) -> dict:
        return next((m for m in self.plan.get("metrics") or [] if m["id"] == mid), {})

    def _is_this_week(self, s, e) -> bool:
        ws, we = _G().week_bounds()
        return s == ws and e == we


# ---------------------------------------------------------------- goals: periods, pace, status
def bounds(g: dict, now: datetime | None = None) -> tuple[datetime, datetime]:
    G = _G()
    now = now or _now()
    p = g.get("period") or {}
    kind = p.get("kind") or "month"
    if kind == "month":
        return G.month_bounds(p.get("month") if not p.get("every") and p.get("month") else now.strftime("%Y-%m"))
    if kind == "week":
        return G.week_bounds(_d(p["week"]) if not p.get("every") and p.get("week") else now.date())
    s = datetime.combine(_d(p["start"]), datetime.min.time(), G.TZ)
    e = datetime.combine(_d(p["end"]) + timedelta(days=1), datetime.min.time(), G.TZ)
    return s, e


def period_label(g: dict, now: datetime | None = None) -> str:
    p = g.get("period") or {}
    s, e = bounds(g, now)
    kind = p.get("kind") or "month"
    if kind == "month":
        return f"every month · now {s.strftime('%b %Y')}" if p.get("every") else s.strftime("%b %Y")
    if kind == "week":
        lab = f"{s.strftime('%b %-d')}–{(e - timedelta(days=1)).strftime('%b %-d')}"
        return f"every week · now {lab}" if p.get("every") else f"week of {lab}"
    return f"{_fmt_d(s.date())} – {_fmt_d((e - timedelta(days=1)).date())}"


def _frac(s, e, now) -> float:
    return max(0.0, min(1.0, (now - s).total_seconds() / max(1.0, (e - s).total_seconds())))


def _active(plan: dict) -> list:
    return [g for g in plan.get("goals") or [] if g.get("state", "active") == "active"]


def _children(plan: dict, gid: str) -> list:
    kids = [g for g in _active(plan) if g.get("parent") == gid]
    return sorted(kids, key=lambda g: bounds(g)[0])


def evaluate(g: dict, ctx: Ctx, depth: int = 0) -> dict:
    """One goal measured against its own target and period."""
    now = ctx.now
    s, e = bounds(g, now)
    state = "future" if now < s else "past" if now >= e else "now"
    target = g.get("target")
    metric = g.get("metric")
    cat = ctx.cat.get(metric or "", {})
    base = {"id": g["id"], "title": g.get("title"), "metric": metric, "metric_name": cat.get("name"), "unit": cat.get("unit"),
            "target": target, "period": g.get("period"), "period_label": period_label(g, now), "state": state,
            "start": s.date().isoformat(), "end": (e - timedelta(days=1)).date().isoformat(),
            "parent": g.get("parent"), "account": g.get("account"), "cluster": g.get("cluster"),
            **({"model": g["model"], "model_name": _model_name(g["model"])} if g.get("model") else {}),
            "pace": (g.get("pace") or {}).get("style", "linear"), "draft": bool(g.get("draft")), "okr": g.get("okr"),
            "source": cat.get("source_label"), "note": g.get("note")}
    if not metric:  # a group (e.g. an OKR objective): no number of its own
        return {**base, "actual": None, "expected": None, "status": "none", "words": "Group", "group": True}
    if g.get("cluster") and cat.get("kind") != "manual":
        return {**base, "actual": None, "expected": None, "status": "grey", "words": WORDS["grey"],
                "why": "cluster goals are measured only with a typed-in metric"}
    actual, why = ctx.value(metric, s, e, g.get("account"))
    okr = g.get("okr") or {}
    kr = ctx.krs.get(okr.get("kr")) if okr.get("kr") and okr.get("month") == ctx.cur_month else None
    net_money = metric == "net" and ctx.plan.get("metric_source", {}).get("net", NET_DEFAULT) in NET_STACKED
    if kr and not net_money:
        actual, why = kr.get("month_actual"), None  # the Goals page's own number, so the two never disagree
    if state == "future":
        return {**base, "actual": None, "expected": None, "status": "future", "words": WORDS["future"]}
    # pace: where this goal should be today, by its own target and period
    style = base["pace"]
    expected = None
    if target is not None:
        if state == "past":
            expected = float(target)
        elif style == "children" and depth < 3:
            kids = [k for k in _children(ctx.plan, g["id"]) if k.get("metric") == metric]
            expected = sum((evaluate(k, ctx, depth + 1).get("expected") or 0) for k in kids) if kids else float(target) * _frac(s, e, now)
        elif style == "curve" and (g.get("pace") or {}).get("curve"):
            pts = sorted(((_d(p["date"]), float(p["value"])) for p in g["pace"]["curve"]), key=lambda x: x[0])
            t0 = now.date()
            prev = (s.date(), 0.0)
            expected = pts[-1][1]
            for d1, v1 in pts:
                if t0 <= d1:
                    span = max(1, (d1 - prev[0]).days)
                    expected = prev[1] + (v1 - prev[1]) * max(0, (t0 - prev[0]).days) / span
                    break
                prev = (d1, v1)
        elif style == "end":
            expected = 0.0
        else:
            expected = float(target) * _frac(s, e, now)
        expected = round(expected, 2)
    if target is None:
        status = "grey" if actual is None else "none"
    elif actual is None:
        status = "measuring" if why == "measuring" else "grey"
    else:
        hf = _from_holefm(kr.get("status"), actual, expected) if (kr and not net_money) else None
        status = hf or _band(actual, expected)
    out = {**base, "actual": actual, "expected": expected, "status": status, "words": WORDS[status],
           "pct": round(actual / target * 100, 1) if (actual is not None and target) else None}
    if why and why != "measuring":
        out["why"] = why
    if not g.get("account") and not g.get("cluster"):
        bm = _split(ctx, metric, s, e, g.get("period"))
        if bm:
            out["by_model"] = bm
    if metric == "net":
        sel = ctx.plan.get("metric_source", {}).get("net", NET_DEFAULT)
        other = "holefm" if net_money else "stacked_month"
        if other == "holefm":
            alt = kr.get("month_actual") if kr else None
        else:
            import stacked_month as SM
            alt = SM.net_between(s, e, ctx.now)[0] if not g.get("account") else None
        if alt is not None and actual is not None and abs(float(alt) - float(actual)) > NET_FLAG_USD:
            out["flag"] = f"{NET_SOURCES[other]} says ${float(alt):,.0f}"
        if sel == "stacked_month" and not g.get("account"):
            out["source"] = f"{NET_SOURCES[sel]} · {ctx.sm.get('tz')} · read {ctx.sm.get('read_ict') or 'not yet'}"
    return out


def _model_name(mid):
    try:
        import goal_models as GM
        return GM.name_of(mid) or mid
    except Exception:  # noqa: BLE001
        return mid


def _split(ctx, metric, s, e, period=None):
    """goal-models-1111: a business number, once per model (None with one model). Never fails the box it sits in."""
    try:
        import goal_models as GM
        return GM.split(ctx, metric, s, e, ctx.plan, period)
    except Exception:  # noqa: BLE001
        return None


def _covers_now(g: dict, now: datetime) -> bool:
    s, e = bounds(g, now)
    return s <= now < e


def _rollover(plan: dict, gid: str, now: datetime) -> dict | None:
    """A pinned goal whose period ended hands over to its sibling (same parent and metric) that covers today."""
    g = next((x for x in _active(plan) if x["id"] == gid), None)
    if not g:
        return None
    if _covers_now(g, now) or not g.get("parent"):
        return g
    sib = [x for x in _active(plan) if x.get("parent") == g.get("parent") and x.get("metric") == g.get("metric")
           and _covers_now(x, now)]
    return sib[0] if sib else g


def _rank(g: dict) -> tuple:
    kind = (g.get("period") or {}).get("kind")
    return ({"week": 0, "month": 1}.get(kind, 2), 0 if g.get("okr") else 1, 1 if g.get("draft") else 0,
            0 if not (g.get("period") or {}).get("every") else 1)


def _rank_month(g: dict) -> tuple:
    kind = (g.get("period") or {}).get("kind")
    return ({"month": 0, "week": 1}.get(kind, 2),) + _rank(g)[1:]


def resolve_slot(slot: dict, ctx: Ctx, row: str) -> dict:
    """A chain / pipeline box: the goal picked for it, or the best goal for its metric that covers today."""
    plan, now = ctx.plan, ctx.now
    metric = slot.get("metric")
    g = _rollover(plan, slot["goal"], now) if slot.get("goal") else None
    if g is None and metric:
        cands = [x for x in _active(plan) if x.get("metric") == metric and not x.get("account") and not x.get("cluster")
                 and _covers_now(x, now)]
        g = sorted(cands, key=_rank if row == "chain" else _rank_month)[0] if cands else None
    if g is not None:
        ev = evaluate(g, ctx)
        return {**ev, "slot": slot["id"], "slot_metric": metric or g.get("metric"), "label": ev.get("metric_name") or g.get("title"),
                "explicit": bool(slot.get("goal"))}
    # Account OS output targets (set on the Accounts page, not here): this week's target per output metric
    if metric in OUTPUT_METRICS or metric == "reels_posted":
        parts = [ctx.out[m] for m in (["normal_reels", "trial_reels"] if metric == "reels_posted" else [metric]) if m in ctx.out]
        if parts and any(p.get("target") for p in parts):
            t = sum(p.get("target") or 0 for p in parts)
            a = sum(p.get("actual") or 0 for p in parts)
            ex = sum(p.get("expected") or 0 for p in parts)
            sts = [p.get("status") for p in parts]
            hs = "behind" if "behind" in sts else "on_pace" if any(x in ("on_pace", "done") for x in sts) else "unknown"
            stt = _from_holefm(hs, a, ex) or _band(a, ex)
            ws, we = _G().week_bounds()
            return {"slot": slot["id"], "slot_metric": metric, "id": None, "label": ctx.cat.get(metric, {}).get("name", metric),
                    "title": "Account OS cadence", "target": t, "actual": a, "expected": round(ex, 2), "status": stt,
                    "words": WORDS[stt], "period_label": f"week of {ws.strftime('%b %-d')}", "state": "now",
                    "source": "Account OS (set per account on the Accounts page)", "system": True,
                    "by_model": _split(ctx, metric, ws, we)}
    # no goal: show the number for the period anyway, and offer "set a goal"
    G = _G()
    s, e = G.week_bounds() if row == "chain" else G.month_bounds(now.strftime("%Y-%m"))
    v, why = ctx.value(metric, s, e) if metric in ctx.cat else (None, "unknown metric")
    stt = "measuring" if why == "measuring" else ("none" if v is not None else "grey")
    return {"slot": slot["id"], "slot_metric": metric, "id": None, "label": ctx.cat.get(metric, {}).get("name", metric),
            "target": None, "actual": v, "expected": None, "status": stt, "words": "Set a goal" if stt == "none" else WORDS[stt],
            "period_label": ("this week" if row == "chain" else "this month"), "state": "now", "unit": ctx.cat.get(metric, {}).get("unit"),
            "source": ctx.cat.get(metric, {}).get("source_label"), "no_goal": True,
            "by_model": _split(ctx, metric, s, e) if metric in ctx.cat else None}


# ---------------------------------------------------------------- OKR sync (goals.json <-> goals)
def _okrs() -> dict:
    return _G()._load().get("okrs") or {}


def sync_from_okrs(plan: dict) -> bool:
    """Goals page edits flow in: every OKR objective is a group goal, every key result a goal under it. Returns True if changed."""
    G = _G()
    okrs = _okrs()
    changed = False
    have = {g["id"]: g for g in plan["goals"]}
    live_ids = set()
    for mk, mo in okrs.items():
        for o in (mo or {}).get("objectives") or []:
            oid = f"okr-o-{o['id']}"
            live_ids.add(oid)
            if oid not in have:
                g = {"id": oid, "title": o["title"], "metric": None, "target": None, "period": {"kind": "month", "month": mk},
                     "pace": {"style": "linear"}, "draft": False, "state": "active", "okr": {"month": mk, "objective": o["id"]},
                     "created": {"by": "Goals page", "at": _ict()}}
                plan["goals"].append(g)
                have[oid] = g
                changed = True
            elif have[oid].get("title") != o["title"]:
                have[oid]["title"] = o["title"]
                changed = True
            for kr in o.get("krs") or []:
                gid = f"okr-{kr['id']}"
                live_ids.add(gid)
                g = have.get(gid)
                if g is None:
                    lab = G.METRICS.get(kr["metric"], (kr["metric"],))[0]
                    g = {"id": gid, "title": f"{lab} {_mshort(mk)}", "metric": kr["metric"], "target": float(kr["target"]),
                         "period": {"kind": "month", "month": mk}, "parent": oid, "account": kr.get("account"),
                         "pace": {"style": "linear"}, "draft": False, "state": "active",
                         "okr": {"month": mk, "objective": o["id"], "kr": kr["id"]}, "created": {"by": "Goals page", "at": _ict()}}
                    plan["goals"].append(g)
                    have[gid] = g
                    changed = True
                elif g.get("state") == "active" and (float(g.get("target") or 0) != float(kr["target"]) or g.get("metric") != kr["metric"]
                                                     or (g.get("account") or None) != (kr.get("account") or None)):
                    plan["log"].append({"at": _ict(), "by": "Goals page", "tool": "okr_sync", "goal": gid,
                                        "from": g.get("target"), "to": float(kr["target"])})
                    g.update(target=float(kr["target"]), metric=kr["metric"], account=kr.get("account"))
                    changed = True
    for g in plan["goals"]:
        if g.get("okr") and g.get("state") == "active" and g["id"] not in live_ids:
            g.update(state="archived", archived={"at": _ict(), "by": "Goals page", "why": "removed from the month's OKRs"})
            changed = True
    return changed


def _save_okrs(month: str, objectives: list) -> dict:
    """The one OKR write path: goals.set_okrs, through POST /api/goals from outside the dashboard (so its caches refresh)."""
    if IN_DASH:
        try:
            return _G().set_okrs(month, objectives)
        except ValueError as e:
            raise GuardError(f"hole.fm refused the OKR write: {e}") from None
    body = json.dumps({"action": "okrs", "month": month, "objectives": objectives}).encode()
    req = urllib.request.Request(f"{DASH}/api/goals", data=body, method="POST", headers={"Content-Type": "application/json"})
    auth = _dash_auth()
    if auth:
        req.add_header("Authorization", auth)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise GuardError(f"hole.fm refused the OKR write: {e.read().decode()[:300]}") from None
    if not out.get("ok"):
        raise GuardError(f"hole.fm refused the OKR write: {out.get('error')}")
    return out["result"]


def _dash_auth() -> str | None:
    user, pw = os.environ.get("DASH_USER"), os.environ.get("DASH_PASSWORD")
    if not (user and pw):
        try:
            import subprocess
            env = subprocess.run(["systemctl", "show", "reels-dash", "-p", "Environment", "--value"], capture_output=True,
                                 text=True, timeout=10).stdout
            kv = dict(p.split("=", 1) for p in env.split() if "=" in p)
            user, pw = kv.get("DASH_USER"), kv.get("DASH_PASSWORD")
        except Exception:  # noqa: BLE001
            return None
    return "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode() if user and pw else None


# ---------------------------------------------------------------- money row, fuel, CEO list (unchanged reads)
def _money_rows(ctx: Ctx) -> list:
    """COS brief 2026-11-05: NET this month = calendar month from Stacked transactions (ICT); the money check's rolling
    30 days stays, labelled. Margin and cost per $1 NET show both; R7 still reads the 30-day numbers (Vincent decides)."""
    money, sm = ctx.money, ctx.sm or {}
    net30 = money.get("net") if money.get("month") == ctx.cur_month else None
    cal = sm.get("net") if sm.get("month") == ctx.cur_month else None
    direct = money.get("direct_cost")
    m_cal = round(100 * (cal - direct) / cal, 1) if (cal and direct is not None) else None
    c_cal = round(direct / cal, 3) if (cal and direct is not None) else None
    read = f"read {sm.get('read_ict')}" if sm.get("read_ict") else "not read yet"

    def cost_status(v):
        return "grey" if v is None else "green" if v <= 0.5 else "yellow" if v <= 0.6 else "red"

    def pct(v):
        return "—" if v is None else f"{v}%"

    def cents(v):
        return "—" if v is None else f"{round(v * 100)}¢"
    return [
        {"id": "net", "label": "NET this month", "value": cal, "unit": "$", "status": "none", "src": NET_SOURCES["stacked_month"],
         "note": f"{NET_SOURCES['stacked_month']} · {sm.get('tz') or 'ICT'} · {read}"},
        {"id": "net30", "label": "NET last 30 days", "value": net30, "unit": "$", "status": "none", "src": NET_SOURCES["money"],
         "note": "Stacked analytics (money check), rolling 30 days"},
        {"id": "margin", "label": "Margin", "value": m_cal, "unit": "%", "bar": 50, "status": _band(m_cal, 50),
         "note": f"calendar month · last 30 days {pct(money.get('margin_pct'))} (R7 reads that one)"},
        {"id": "cost", "label": "Cost per $1 NET", "value": c_cal, "unit": "$", "bar": 0.50, "status": cost_status(c_cal),
         "note": f"calendar month · last 30 days {cents(money.get('cost_per_net'))} (R7 reads that one)"},
        {"id": "fixed", "label": "Fixed costs this month", "value": money.get("fixed_total"), "unit": "$", "status": "none"},
    ]


def _fuel() -> dict:
    try:
        import production_batches as PB
        supply = (_read("source_supply.json", {}) or {}).get("clusters") or {}
        fresh = PB.fresh_count("C5", supply)
        b = PB.build()
        mon = (_now() - timedelta(days=_now().weekday())).date()
        need = 0
        for bt in b.get("batches") or []:
            start = PB._ts(bt.get("window_start"))
            if start and mon <= start.astimezone(ICT).date() < mon + timedelta(days=7):
                for c in bt.get("clusters") or []:
                    if str(c.get("cluster_id")).upper() == "C5":
                        need += int(c.get("target") or 0)
        need = need or None
        return {"fresh": fresh, "need": need, "status": _band(fresh, need) if need else "grey",
                "text": f"{fresh} fresh C5 source Reels left" + (f", {need} needed this week" if need else ""),
                "source": "never-used C5 sources (source supply) vs this week's planned C5 Reels (production batches)"}
    except Exception as exc:  # noqa: BLE001
        return {"fresh": None, "need": None, "status": "grey", "text": "Not measured", "error": str(exc)[:160]}


def _decisions() -> dict:
    try:
        import problems as P
        items = ((P.summary("ceo").get("lists") or {}).get("ceo") or {}).get("open") or []
    except Exception:  # noqa: BLE001
        return {"decisions": [], "blockers": [], "error": "problems list unavailable"}

    def row(p):
        return {"id": p.get("id"), "title": p.get("title"), "due": p.get("due"), "severity": p.get("severity"),
                "recommendation": p.get("recommendation"), "age_h": p.get("age_h")}
    dec = [row(p) for p in items if p.get("kind") == "decision"]
    blk = [row(p) for p in items if p.get("kind") != "decision"]
    order = {"critical": 0, "high": 1, "normal": 2, "low": 3}
    dec.sort(key=lambda r: (order.get(r["severity"] or "normal", 2), r.get("due") or "9"))
    return {"decisions": dec[:3], "decisions_total": len(dec), "blockers": blk[:3], "blockers_total": len(blk)}


# ---------------------------------------------------------------- tracker (follows one pinned goal and its children)
def _score(actual, target):
    if actual is None or not target:
        return None
    r = actual / target
    return "hit" if r >= 1 else "partial" if r >= 0.8 else "missed"


def _tracker(ctx: Ctx, chain: list, first_red) -> dict | None:
    plan, now = ctx.plan, ctx.now
    tid = (plan.get("pins") or {}).get("tracker")
    g = next((x for x in _active(plan) if x["id"] == tid), None) if tid else None
    if not g:
        return None
    top = evaluate(g, ctx)
    kids = [k for k in _children(plan, g["id"]) if k.get("metric") == g.get("metric")]
    cards, line, cum, act_cum, seen_act = [], [], 0.0, 0.0, False
    for k in kids:
        ev = evaluate(k, ctx)
        cum += float(k.get("target") or 0)
        if ev["actual"] is not None and ev["state"] != "future":
            act_cum += float(ev["actual"])
            seen_act = True
        sub = []
        for gk in _children(plan, k["id"]):
            sev = evaluate(gk, ctx)
            sub.append({"id": gk["id"], "label": sev.get("metric_name") or gk.get("title"), "metric": gk.get("metric"),
                        "plan": gk.get("target"), "actual": sev["actual"] if sev["state"] != "future" else None})
        s, _ = bounds(k, now)
        lab = s.strftime("%b")
        cards.append({"id": k["id"], "month": s.strftime("%Y-%m"), "label": lab, "state": ev["state"], "target": k.get("target"),
                      "actual": ev["actual"], "status": ev["status"], "words": ev["words"], "draft": ev["draft"], "plan": sub})
        line.append({"label": lab, "plan": cum, "actual": act_cum if (ev["state"] != "future" and seen_act and ev["actual"] is not None) else None})
    tracker = {"goal": g["id"], "title": g.get("title"), "period_label": top["period_label"], "total": top["actual"],
               "pct": top.get("pct"), "stretch": g.get("target"), "plan_today": top.get("expected"),
               "gap": round(top["actual"] - top["expected"], 2) if (top["actual"] is not None and top.get("expected") is not None) else None,
               "status": top["status"], "words": top["words"], "line": line, "cards": cards, "unit": top.get("unit"),
               "label": "plan (not signed)" if top["draft"] else "signed", "draft": top["draft"], "source": top.get("source"),
               "flag": top.get("flag"), "why": top.get("why")}
    # month-end check: the 25th to the 1st (on the 1st it scores the month that just ended)
    cm = now.strftime("%Y-%m") if now.day >= 25 else (now - timedelta(days=1)).strftime("%Y-%m") if now.day == 1 else None
    c = next((c for c in cards if c["month"] == cm), None) if cm else None
    if c:
        sc = _score(c["actual"], c["target"])
        red = next((x for x in chain if x.get("slot") == first_red), None)
        why = ("not measured" if sc is None else
               f"{c['actual']:,.0f} of {c['target']:,.0f} ({round(c['actual'] / c['target'] * 100)}%)")
        tracker["month_end"] = {"month": cm, "label": c["label"], "score": sc, "why": why,
                                "advice": "Fix the weak step, don't add volume." if sc == "missed" else None,
                                "first_red": {"id": red["slot"], "label": red["label"]} if red and sc == "missed" else None}
    return tracker


# ---------------------------------------------------------------- build + cache
def _stamp() -> tuple:
    gj = STATE / "goals.json"
    try:  # the hourly calendar-month Stacked read (not the file's mtime: live range reads also write it)
        sm = json.loads((STATE / "stacked_month.json").read_text(encoding="utf-8")).get("read_at")
    except (OSError, ValueError):
        sm = None
    return (PLAN.stat().st_mtime if PLAN.exists() else 0, gj.stat().st_mtime if gj.exists() else 0, sm)


def _with_models(accounts):
    """goal-models-1111: the goal form's picker also offers each model ("Model: <name> (all her accounts)")."""
    try:
        import goal_models as GM
        return GM.options() + list(accounts or [])
    except Exception:  # noqa: BLE001
        return accounts


def build(stale_ok: bool = False) -> dict:
    plan = load_plan()
    if sync_from_okrs(plan):
        with _plan_lock(block=False) as got:
            if got:
                fresh = load_plan()
                if sync_from_okrs(fresh):
                    _write_plan(fresh)
                plan = fresh
    stamp = _stamp()
    ctx = Ctx(plan, stale_ok)
    pins = plan.get("pins") or {}
    head = []
    for gid in pins.get("headline") or []:
        g = _rollover(plan, gid, ctx.now)
        if g:
            head.append({**evaluate(g, ctx), "pin": gid})
    chain = [resolve_slot(s, ctx, "chain") for s in pins.get("chain") or []]
    first_red = next((c["slot"] for c in chain if c["status"] == "red"), None)
    pipe = [resolve_slot(s, ctx, "pipeline") for s in pins.get("pipeline") or []]
    tracker = _tracker(ctx, chain, first_red)
    # this month's measured numbers, kept so a past month keeps its value
    cm = ctx.cur_month
    G = _G()
    ms, me = G.month_bounds(cm)
    row = dict(ctx.cur_row)
    for mid in {g.get("metric") for g in _active(plan) if g.get("metric")} | {"accounts_producing", "views", "reels_per_day"}:
        if mid in ctx.cat and ctx.cat[mid]["kind"] != "manual":
            v, _ = ctx.value(mid, ms, me)
            if v is not None:
                row[mid] = v
    if not stale_ok:
        _hist_save(cm, row)
    goals = []
    for g in plan["goals"]:
        if g.get("state", "active") != "active":
            continue
        try:
            goals.append(evaluate(g, ctx))
        except Exception as exc:  # noqa: BLE001
            goals.append({"id": g["id"], "title": g.get("title"), "status": "grey", "words": "Not measured", "why": str(exc)[:120]})
    try:
        accounts = _memo("accounts", lambda: [{"id": a["id"], "label": a.get("label") or a.get("handle") or a["id"]}
                                              for a in G._accounts(_progress())], stale_ok)
    except Exception:  # noqa: BLE001
        accounts = []
    data = {
        "as_of": _ict(ctx.now), "month": ctx.view["month"], "week": ctx.view["week"], "revision": revision(plan),
        "headline": head, "money": _money_rows(ctx), "chain": chain, "first_red": first_red, "pipeline": pipe,
        "fuel": _fuel(), "decisions": _decisions(), "tracker": tracker, "goals": goals,
        "archived_count": sum(1 for g in plan["goals"] if g.get("state") == "archived"),
        "metrics": sorted(ctx.cat.values(), key=lambda m: (not m["builtin"], m["name"])),
        "metric_source": plan.get("metric_source"), "net_sources": NET_SOURCES, "accounts": _with_models(accounts),
        "pins": pins, "log": [{k: e.get(k) for k in ("at", "by", "tool", "goal", "reason", "from", "to", "field")}
                              for e in (plan.get("log") or [])[-12:]][::-1],
        "plan_status": plan.get("status_note"), "measuring": ctx.measuring,
    }
    with _MEM_LOCK:
        _MEM["banner"] = (time.time(), data, stamp, stale_ok)
    if not stale_ok:
        try:
            _atomic(SNAP, {"t": time.time(), "stamp": list(stamp), "data": data})
        except OSError:
            pass
    return data


def cached(fresh: bool = False) -> dict:
    """For the dashboard: the last banner at once; a change to the goals rebuilds now from cached hole.fm numbers, and a full
    re-measure runs in the background every 60 s (a cold measure reads Zernio and takes ~20 s)."""
    stamp = _stamp()
    with _MEM_LOCK:
        hit = _MEM.get("banner")
    if hit is None:
        try:
            snap = json.loads(SNAP.read_text(encoding="utf-8"))
            if (snap.get("data") or {}).get("goals") is not None:
                hit = (snap["t"], snap["data"], tuple(snap["stamp"]), False)
        except Exception:  # noqa: BLE001
            hit = None
    if hit is None:
        return build()
    if tuple(hit[2]) != stamp:
        data = build(stale_ok=True)
        _refresh_bg()
        return data
    if fresh or time.time() - hit[0] > 60 or hit[3]:
        _refresh_bg()
    return hit[1]


def _refresh_bg() -> None:
    with _MEM_LOCK:
        if _MEM.get("building"):
            return
        _MEM["building"] = True

    def run():
        try:
            build()
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _MEM_LOCK:
                _MEM.pop("building", None)
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- read + guarded writes (banner and COS)
def revision(plan: dict | None = None) -> str:
    plan = plan if plan is not None else load_plan()
    body = json.dumps({"okrs": _okrs(), "plan": {k: plan.get(k) for k in ("goals", "metrics", "metric_source", "pins", "week_notes")}},
                      sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def goals_read(args: dict | None = None) -> dict:
    d = cached()
    plan = load_plan()
    return {"revision": revision(plan), "now": _ict(), "current_month": d.get("month", {}).get("key"),
            "goals": d.get("goals"), "pins": plan.get("pins"), "metrics": d.get("metrics"),
            "metric_source": plan.get("metric_source"), "headline": d.get("headline"), "chain": d.get("chain"),
            "first_red": d.get("first_red"), "archived": [{"id": g["id"], "title": g.get("title"), **(g.get("archived") or {})}
                                                          for g in plan["goals"] if g.get("state") == "archived"][-20:],
            "log": d.get("log"),
            "rules": "Every write needs owner_instruction (Vincent's exact words), reason, a new request_id and this revision. "
                     "Goals, pins and metrics only: never rules, caps, Autopilot, mappings or Brand Core. Archive only, never delete."}


class GuardError(ValueError):
    pass


class _plan_lock:
    def __init__(self, block: bool = True):
        self.block = block

    def __enter__(self):
        LOCK.touch(exist_ok=True)
        self.fh = open(LOCK)
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | (0 if self.block else fcntl.LOCK_NB))
            self.got = True
        except BlockingIOError:
            self.got = False
        return self.got

    def __exit__(self, *a):
        if self.got:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def _guard(plan: dict, args: dict) -> None:
    if len(str(args.get("owner_instruction") or "").strip()) < 3:
        raise GuardError("Rejected: owner_instruction is empty. Paste Vincent's own words that ask for this change.")
    if len(str(args.get("reason") or "").strip()) < 3:
        raise GuardError("Rejected: give a reason.")
    rid = str(args.get("request_id") or "").strip()
    if not rid:
        raise GuardError("Rejected: request_id is required (a new unique id per change).")
    if rid in {r.get("id") for r in plan.get("requests", [])}:
        raise GuardError(f"Rejected: request_id {rid} was already used.")
    if str(args.get("revision") or "") != revision(plan):
        raise GuardError("Rejected: stale revision. Read the goals again and use the new revision.")


def _record(plan: dict, args: dict, tool: str, change: dict) -> dict:
    entry = {"at": _ict(), "at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z", "by": str(args.get("by") or "COS")[:80],
             "tool": tool, "request_id": str(args["request_id"]), "reason": str(args["reason"]).strip()[:500],
             "owner_instruction": str(args["owner_instruction"]).strip()[:2000], **change}
    plan.setdefault("log", []).append(entry)
    plan["log"] = plan["log"][-1000:]
    plan.setdefault("requests", []).append({"id": entry["request_id"], "at": entry["at_utc"]})
    plan["requests"] = plan["requests"][-2000:]
    return entry


def _write(tool: str):
    """Lock, load, sync from the Goals page, guard, run, record, save, and hand back the new revision."""
    def deco(fn):
        def run(args: dict) -> dict:
            args = dict(args or {})
            with _plan_lock():
                plan = load_plan()
                if sync_from_okrs(plan):
                    _write_plan(plan)
                _guard(plan, args)
                change = fn(plan, args)
                entry = _record(plan, args, tool, change)
                _write_plan(plan)
                rev = revision(plan)
            with _MEM_LOCK:
                _MEM.pop("banner", None)
            return {"ok": True, "change": entry, "revision": rev}
        run.__name__ = fn.__name__
        return run
    return deco


def _num(t, name="target"):
    if t is None or t == "":
        return None
    try:
        t = float(t)
    except (TypeError, ValueError):
        raise GuardError(f"{name} must be a number") from None
    if t < 0:
        raise GuardError(f"{name} must be 0 or more")
    return t


def _period(args: dict, old: dict | None = None) -> dict:
    p = args.get("period")
    if isinstance(p, str):
        p = {"kind": p}
    p = dict(p or old or {"kind": "month"})
    for k in ("month", "week", "start", "end", "every"):
        if k in args and args[k] not in (None, ""):
            p[k] = args[k]
    kind = p.get("kind") or "month"
    if kind in ("every_month", "every_week"):
        kind, p["every"] = kind.split("_")[1], True
    if kind not in ("month", "week", "custom"):
        raise GuardError("period kind must be month, week or custom")
    p["kind"] = kind
    p["every"] = bool(p.get("every")) and kind != "custom"
    if kind == "month" and not p["every"]:
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", str(p.get("month") or "")):
            raise GuardError("a month goal needs month YYYY-MM (or every month)")
    if kind == "week" and not p["every"]:
        try:
            d0 = _d(p.get("week"))
        except Exception:  # noqa: BLE001
            raise GuardError("a week goal needs week YYYY-MM-DD (any day in it), or every week") from None
        p["week"] = (d0 - timedelta(days=d0.weekday())).isoformat()
    if kind == "custom":
        try:
            s, e = _d(p.get("start")), _d(p.get("end"))
        except Exception:  # noqa: BLE001
            raise GuardError("a custom period needs start and end dates (YYYY-MM-DD)") from None
        if e < s:
            raise GuardError("end must be on or after start")
        p["start"], p["end"] = s.isoformat(), e.isoformat()
    return {k: v for k, v in p.items() if k in ("kind", "month", "week", "start", "end", "every") and v not in (None, "", False)} | (
        {"every": True} if p["every"] else {})


def _pace(args: dict, old: dict | None = None) -> dict:
    p = args.get("pace")
    if isinstance(p, str):
        p = {"style": p}
    p = dict(p or old or {"style": "linear"})
    if p.get("style") not in PACE_STYLES:
        raise GuardError(f"pace must be one of: {', '.join(PACE_STYLES)} (linear = straight line)")
    if p["style"] == "curve":
        pts = p.get("curve") or []
        try:
            p["curve"] = [{"date": _d(x["date"]).isoformat(), "value": float(x["value"])} for x in pts]
        except Exception:  # noqa: BLE001
            raise GuardError("a curve is a list of {date: YYYY-MM-DD, value: running total}") from None
        if not p["curve"]:
            raise GuardError("a curve needs at least one point")
    return {"style": p["style"], **({"curve": p["curve"]} if p["style"] == "curve" else {})}


def _goal(plan: dict, gid: str, active: bool = True) -> dict:
    g = next((x for x in plan["goals"] if x["id"] == str(gid or "").strip()), None)
    if not g or (active and g.get("state", "active") != "active"):
        raise GuardError(f"No {'active ' if active else ''}goal {gid}. Read the goals for the ids.")
    return g


def _check_metric(plan: dict, metric) -> str | None:
    if metric in (None, ""):
        return None
    if metric not in metric_catalog(plan):
        raise GuardError(f"Unknown metric {metric}. Use one from the metrics list, or create one with metric_create.")
    return metric


def _okr_month_objs(mk: str) -> list:
    return copy.deepcopy((_okrs().get(mk) or {}).get("objectives") or [])


@_write("goal_create")
def goal_create(plan: dict, args: dict) -> dict:
    title = str(args.get("title") or "").strip()[:200]
    if not title:
        raise GuardError("title is required")
    metric = _check_metric(plan, args.get("metric"))
    target = _num(args.get("target"))
    if metric and target is None:
        raise GuardError("a goal with a metric needs a target")
    period = _period(args)
    parent = args.get("parent") or None
    if parent:
        _goal(plan, parent)
    account = args.get("account") or None
    model = None
    if args.get("model") or str(account or "").startswith("model:"):   # goal-models-1111
        import goal_models as GM
        if args.get("model") and account and not str(account).startswith("model:"):
            raise GuardError("a goal is for one account OR one model, not both")
        if args.get("add_to_okrs"):
            raise GuardError("OKRs on the Goals page are for the whole business; a model's goal lives on the banner and the board")
        try:
            model = GM.check(args.get("model") or account)
        except ValueError as exc:
            raise GuardError(str(exc))
        account = GM.PREFIX + model
    g = {"id": "g-" + uuid.uuid4().hex[:8], "title": title, "metric": metric, "target": target, "period": period,
         "parent": parent, "account": account, "cluster": (args.get("cluster") or None), "pace": _pace(args),
         "draft": bool(args.get("draft")), "note": (str(args.get("note") or "").strip()[:300] or None), "state": "active",
         "created": {"by": str(args.get("by") or "COS")[:80], "at": _ict()}}
    if model:
        g["model"] = model
    board = args.get("board") or None
    if board:  # the OKR + KPI board (brief Nov 5): a week's own target
        if board not in ("override", "plan"):
            raise GuardError("board must be override (this week only) or plan")
        if period["kind"] != "week" or period.get("every") or not metric:
            raise GuardError("a board week target needs a metric and one named week")
        if (g["account"] and not model) or g["cluster"]:
            raise GuardError("board week targets are for all accounts, or for one model")
        if any(x.get("metric") == metric and (x.get("period") or {}).get("kind") == "week" and x["period"].get("week") == period["week"]
               and x.get("board") == board and (x.get("account") or None) == account and not x.get("cluster") for x in _active(plan)):
            raise GuardError(f"that week already has a {board} target for {metric}: change it with goal_set_target")
        g["board"] = board
        if not parent:
            import goals_board as GK
            mg = GK.month_goal(plan, metric, period["week"][:7])
            if mg is not None and not (mg.get("period") or {}).get("every"):
                g["parent"] = mg["id"]
    if args.get("add_to_okrs"):
        G = _G()
        if metric not in G.METRICS or period["kind"] != "month" or period.get("every"):
            raise GuardError("Only a hole.fm metric in one named month can be added to the OKRs.")
        mk = period["month"]
        objs = _okr_month_objs(mk)
        pg = next((x for x in plan["goals"] if x["id"] == parent), None) if parent else None
        otitle = (pg or {}).get("title") if pg and (pg.get("okr") or {}).get("objective") else str(args.get("objective") or "Goals set on the banner")
        o = next((x for x in objs if x["title"].strip().lower() == otitle.strip().lower()), None)
        if o is None:
            o = {"title": otitle, "krs": []}
            objs.append(o)
        o["krs"].append({"metric": metric, "target": target, "account": account})
        saved = _save_okrs(mk, objs)
        so = next(x for x in saved["objectives"] if x["title"].strip().lower() == otitle.strip().lower())
        kr = so["krs"][-1]
        g["id"] = f"okr-{kr['id']}"
        g["okr"] = {"month": mk, "objective": so["id"], "kr": kr["id"]}
        if not parent:
            g["parent"] = f"okr-o-{so['id']}"
        sync_from_okrs(plan)  # brings in the objective group (and this goal's twin, replaced below)
        plan["goals"] = [x for x in plan["goals"] if x["id"] != g["id"]]
    plan["goals"].append(g)
    pin = args.get("pin")
    if pin:
        _pin(plan, {"where": pin, "goal_id": g["id"], "metric": metric})
    return {"goal": g["id"], "created": {k: g.get(k) for k in ("title", "metric", "target", "period", "parent", "okr") + (("model",) if model else ())}}


@_write("goal_set_target")
def goal_set_target(plan: dict, args: dict) -> dict:
    """Change any field of any goal (target, title, metric, period, parent, account, cluster, pace, draft, note)."""
    g = _goal(plan, args.get("goal_id"))
    fields = {k: args[k] for k in FIELDS if k in args}
    for k in ("month", "week", "start", "end", "every"):
        if k in args and "period" not in fields:
            fields["period"] = None
    if not fields:
        raise GuardError("Say what to change: target, title, metric, period, parent, account, cluster, pace, draft or note.")
    before = {k: copy.deepcopy(g.get(k)) for k in fields}
    if "target" in fields:
        g["target"] = _num(fields["target"])
    if "title" in fields:
        t = str(fields["title"] or "").strip()[:200]
        if not t:
            raise GuardError("title can't be empty")
        g["title"] = t
    if "metric" in fields:
        g["metric"] = _check_metric(plan, fields["metric"])
    if "period" in fields:
        g["period"] = _period(args, g.get("period"))
    if "parent" in fields:
        p = fields["parent"] or None
        if p:
            _goal(plan, p)
            q, seen = p, set()
            while q:  # no loops
                if q == g["id"] or q in seen:
                    raise GuardError("a goal can't roll up into itself")
                seen.add(q)
                q = next((x.get("parent") for x in plan["goals"] if x["id"] == q), None)
        g["parent"] = p
    if "account" in fields or "model" in fields:   # goal-models-1111: one account OR one model
        acc = (fields.get("account") if "account" in fields else g.get("account")) or None
        mod = fields.get("model") or None
        if "model" in fields and not mod and str(acc or "").startswith("model:"):
            acc = None
        if mod or str(acc or "").startswith("model:"):
            import goal_models as GM
            if mod and "account" in fields and acc and not str(acc).startswith("model:"):
                raise GuardError("a goal is for one account OR one model, not both")
            if (g.get("okr") or {}).get("kr"):
                raise GuardError("An OKR goal is for the whole business; make a separate goal for the model.")
            try:
                mid_ = GM.check(mod or acc)
            except ValueError as exc:
                raise GuardError(str(exc))
            g["model"], g["account"] = mid_, GM.PREFIX + mid_
        else:
            g["account"] = acc
            g.pop("model", None)
    if "cluster" in fields:
        g["cluster"] = fields["cluster"] or None
    if "pace" in fields:
        g["pace"] = _pace(args, g.get("pace"))
    if "draft" in fields:
        g["draft"] = bool(fields["draft"])
    if "note" in fields:
        g["note"] = str(fields["note"] or "").strip()[:300] or None
    okr = g.get("okr") or {}
    if okr.get("kr"):
        if "period" in fields and g["period"] != before["period"]:
            raise GuardError("An OKR goal stays in its month: archive it and add it to the other month instead.")
        if any(k in fields for k in ("target", "metric", "account")):
            G = _G()
            if g["metric"] not in G.METRICS:
                raise GuardError("An OKR goal needs a hole.fm metric.")
            objs = _okr_month_objs(okr["month"])
            hit = False
            for o in objs:
                for kr in o.get("krs") or []:
                    if kr["id"] == okr["kr"]:
                        kr.update(target=g["target"], metric=g["metric"], account=g.get("account"))
                        hit = True
            if not hit:
                raise GuardError("This goal's key result is no longer in the month's OKRs.")
            _save_okrs(okr["month"], objs)
    elif okr.get("objective") and "title" in fields:
        objs = _okr_month_objs(okr["month"])
        for o in objs:
            if o["id"] == okr["objective"]:
                o["title"] = g["title"]
        _save_okrs(okr["month"], objs)
    after = {k: g.get(k) for k in fields}
    return {"goal": g["id"], "from": before if len(before) > 1 else next(iter(before.values())),
            "to": after if len(after) > 1 else next(iter(after.values())), "field": ",".join(fields)}


@_write("goal_archive")
def goal_archive(plan: dict, args: dict) -> dict:
    g = _goal(plan, args.get("goal_id"))
    ids = [g["id"]]
    if args.get("with_children"):
        q = [g["id"]]
        while q:
            cur = q.pop()
            for x in _active(plan):
                if x.get("parent") == cur and x["id"] not in ids:
                    ids.append(x["id"])
                    q.append(x["id"])
    okr = g.get("okr") or {}
    if okr.get("month"):
        objs = _okr_month_objs(okr["month"])
        if okr.get("kr"):
            for o in objs:
                o["krs"] = [kr for kr in o.get("krs") or [] if kr["id"] != okr["kr"]]
        else:
            objs = [o for o in objs if o["id"] != okr.get("objective")]
            ids += [x["id"] for x in _active(plan) if x.get("parent") == g["id"] and x["id"] not in ids]
        _save_okrs(okr["month"], objs)
    who = {"at": _ict(), "by": str(args.get("by") or "COS")[:80], "why": str(args["reason"]).strip()[:500]}
    for x in plan["goals"]:
        if x["id"] in ids:
            x["state"] = "archived"
            x["archived"] = who
    pins = plan["pins"]
    pins["headline"] = [p for p in pins.get("headline") or [] if p not in ids]
    for row in ("chain", "pipeline"):
        for s in pins.get(row) or []:
            if s.get("goal") in ids:
                s.pop("goal", None)
    if pins.get("tracker") in ids:
        pins["tracker"] = None
    return {"goal": g["id"], "archived": ids}


def _pin(plan: dict, args: dict) -> dict:
    where = str(args.get("where") or "").strip()
    pins = plan["pins"]
    gid = args.get("goal_id") or None
    if gid:
        _goal(plan, gid)
    pos = args.get("position")
    if where == "headline":
        if not gid:
            raise GuardError("pin to the headline needs goal_id")
        lst = [p for p in pins.get("headline") or [] if p != gid]
        lst.insert(int(pos) if pos is not None else len(lst), gid)
        if len(lst) > 4:
            raise GuardError("the headline holds at most 4 goals: unpin one first")
        pins["headline"] = lst
    elif where in ("chain", "pipeline"):
        metric = args.get("metric") or (next(x for x in plan["goals"] if x["id"] == gid).get("metric") if gid else None)
        _check_metric(plan, metric)
        lst = pins.get(where) or []
        slot = next((s for s in lst if s["id"] == args.get("slot")), None) if args.get("slot") else None
        if slot is None:
            slot = next((s for s in lst if s.get("metric") == metric), None) if metric else None
        if slot is None:
            slot = {"id": f"{where[0]}-{uuid.uuid4().hex[:6]}", "metric": metric}
            lst.insert(int(pos) if pos is not None else len(lst), slot)
        else:
            if pos is not None:
                lst.remove(slot)
                lst.insert(int(pos), slot)
        if metric:
            slot["metric"] = metric
        if gid:
            slot["goal"] = gid
        elif "goal" in slot and args.get("auto"):
            slot.pop("goal")
        if len(lst) > 10:
            raise GuardError(f"the {where} holds at most 10 boxes")
        pins[where] = lst
    elif where == "tracker":
        if not gid:
            raise GuardError("the tracker follows one goal: pass goal_id")
        pins["tracker"] = gid
    else:
        raise GuardError("where must be headline, chain, pipeline or tracker")
    return {"where": where, "goal": gid, "metric": args.get("metric")}


@_write("goal_pin")
def goal_pin(plan: dict, args: dict) -> dict:
    return _pin(plan, args)


@_write("goal_unpin")
def goal_unpin(plan: dict, args: dict) -> dict:
    where = str(args.get("where") or "").strip()
    pins = plan["pins"]
    gid, slot = args.get("goal_id"), args.get("slot")
    if where == "headline":
        if gid not in (pins.get("headline") or []):
            raise GuardError("that goal isn't on the headline")
        pins["headline"] = [p for p in pins["headline"] if p != gid]
    elif where in ("chain", "pipeline"):
        lst = pins.get(where) or []
        hit = [s for s in lst if s["id"] == slot or (gid and s.get("goal") == gid) or (args.get("metric") and s.get("metric") == args.get("metric"))]
        if not hit:
            raise GuardError(f"no such box on the {where}")
        pins[where] = [s for s in lst if s not in hit]
    elif where == "tracker":
        pins["tracker"] = None
    else:
        raise GuardError("where must be headline, chain, pipeline or tracker")
    return {"where": where, "goal": gid, "slot": slot}


@_write("metric_create")
def metric_create(plan: dict, args: dict) -> dict:
    name = str(args.get("name") or "").strip()[:80]
    if not name:
        raise GuardError("a metric needs a name")
    kind = str(args.get("kind") or "manual")
    cat = metric_catalog(plan)
    if any(m["name"].lower() == name.lower() for m in cat.values()):
        raise GuardError(f"a metric called {name} already exists")
    mid = "m-" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30]
    while mid in cat:
        mid += "_2"
    m = {"id": mid, "name": name, "kind": kind, "unit": args.get("unit") or None,
         "created": {"by": str(args.get("by") or "COS")[:80], "at": _ict()}}
    if kind == "manual":
        m["agg"] = args.get("agg") if args.get("agg") in ("sum", "latest") else "latest"
        m["entries"] = []
    elif kind == "sum":
        of = args.get("of") or []
        if not isinstance(of, list) or len(of) < 2 or any(x not in cat for x in of):
            raise GuardError("a sum needs 'of': two or more existing metric ids")
        m["of"] = of
    elif kind == "per_day":
        if args.get("of") not in cat:
            raise GuardError("a per-day metric needs 'of': one existing metric id")
        m["of"] = args["of"]
    elif kind == "source":
        if args.get("source") not in _G().METRICS and args.get("source") != "clusters_proven":
            raise GuardError("source must be a hole.fm metric id")
        if args["source"] in _G().METRICS:
            m.update(kind="sum", of=[args["source"]])
        else:
            m["source"] = args["source"]
    else:
        raise GuardError("kind must be manual, source, sum or per_day")
    plan.setdefault("metrics", []).append(m)
    return {"metric": mid, "name": name, "kind": m["kind"]}


@_write("metric_record")
def metric_record(plan: dict, args: dict) -> dict:
    """Type in a number for a typed-in metric (kept with who and when)."""
    m = next((x for x in plan.get("metrics") or [] if x["id"] == args.get("metric")), None)
    if not m or m.get("kind") != "manual":
        raise GuardError("only a typed-in metric takes numbers (create one with metric_create kind manual)")
    v = _num(args.get("value"), "value")
    if v is None:
        raise GuardError("value is required")
    d0 = _d(args.get("date") or _now().date().isoformat())
    row = {"value": v, "date": d0.isoformat(), "account": args.get("account") or None, "by": str(args.get("by") or "COS")[:80],
           "at": _ict(), "at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z"}
    m.setdefault("entries", []).append(row)
    return {"metric": m["id"], "to": v, "date": row["date"]}


@_write("metric_set_source")
def metric_set_source(plan: dict, args: dict) -> dict:
    if args.get("metric") in FAN_METRICS:   # L04 2026-11-06
        if args.get("source") not in FAN_SOURCES:
            raise GuardError(f"{args['metric']} sources: {', '.join(FAN_SOURCES)}")
        old = plan.setdefault("metric_source", {}).get(args["metric"], "holefm")
        plan["metric_source"][args["metric"]] = args["source"]
        return {"metric": args["metric"], "from": old, "to": args["source"]}
    if args.get("metric") != "net" or args.get("source") not in NET_SOURCES:
        raise GuardError(f"NET sources: {', '.join(NET_SOURCES)}")
    old = plan.setdefault("metric_source", {}).get("net", NET_DEFAULT)
    plan["metric_source"]["net"] = args["source"]
    return {"metric": "net", "from": old, "to": args["source"]}


@_write("week_note_set")
def week_note_set(plan: dict, args: dict) -> dict:
    """One line under a week on the board: why it missed or what changed (text), and optionally the plan's line for it (plan)."""
    try:
        d0 = _d(args.get("week"))
    except Exception:  # noqa: BLE001
        raise GuardError("week must be a date in the week, YYYY-MM-DD") from None
    ws = (d0 - timedelta(days=d0.weekday())).isoformat()
    notes = plan.setdefault("week_notes", {})
    cur = dict(notes.get(ws) or {})
    if "text" not in args and "plan" not in args:
        raise GuardError("give text (the week's note) or plan (the plan's line for the week)")
    before = {k: cur.get(k) for k in ("text", "plan") if k in args}
    if "text" in args:
        cur["text"] = str(args.get("text") or "").strip()[:300] or None
        cur["by"], cur["at"] = str(args.get("by") or "COS")[:80], _ict()
    if "plan" in args:
        cur["plan"] = str(args.get("plan") or "").strip()[:400] or None
    notes[ws] = cur
    after = {k: cur.get(k) for k in before}
    return {"week": ws, "goal": f"week of {ws}", "field": ",".join(before),
            "from": before if len(before) > 1 else next(iter(before.values())),
            "to": after if len(after) > 1 else next(iter(after.values()))}


@_write("goal_sign")
def goal_sign(plan: dict, args: dict) -> dict:
    """warmap-week-1122: Vincent accepts goals (War Map week panel Accept): draft off, signed_by + signed_at on each."""
    ids = args.get("goal_ids") or ([args.get("goal_id")] if args.get("goal_id") else [])
    who = str(args.get("signed_by") or "").strip()
    if who != "Vincent":
        raise GuardError("Only Vincent signs goals.")
    if not ids or not isinstance(ids, list):
        raise GuardError("goal_ids: the goals to sign")
    at = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    done = []
    for gid in ids[:40]:
        g = _goal(plan, gid)
        g["draft"], g["signed_by"], g["signed_at"] = False, who, at
        done.append(g["id"])
    return {"goal": ",".join(done), "signed": done, "by": who, "at": at}


TOOLS = {"goal_create": goal_create, "goal_set_target": goal_set_target, "goal_archive": goal_archive, "goal_pin": goal_pin,
         "goal_unpin": goal_unpin, "metric_create": metric_create, "metric_record": metric_record,
         "metric_set_source": metric_set_source, "week_note_set": week_note_set,
         "goal_sign": goal_sign}   # warmap-week-1122
# v1 tool names keep working for COS
goal_add = goal_create
