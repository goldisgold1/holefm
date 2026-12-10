"""OKR + KPI board next to the Goals banner (Vincent 2026-11-05, COS Secretary 2 brief "OKR and KPI board next to the Goals banner").

The banner says "are we on track right now"; the board says "where are we on the weekly plan". It reads the same goals data
as the banner (state/goals_plan.json through core/goals_banner.py, the code behind the goals MCP), so there is one place to
change a number: a target changed here is a goal write, and the banner shows it; a goal changed on the banner shows here.

  cards    one per month (Nov, Dec, Jan; Feb to Apr greyed): that month's goals with target, actual and a dot, and a month score
           (hit / partial / missed) from the 25th and for months that ended
  grid     rows OUTPUT / FUNNEL / PIPELINE / MONEY x 13 weeks (Mon to Sun, Nov 2 to Jan 31) with a calendar-month total after each
           month. A week's target is, in this order: a one-week override, the week's own goal (the plan loaded from
           plan-nov-jan-weeks-okrs.md), an every-week goal, or the month goal spread by day (the Goals page rule: month x 7 / days
           in the month for counts, the month number for levels and per-day rates). No data = "not measured", never a guess.
  notes    one line per week (COS in the Monday plan, or Vincent), kept in goals_plan.json week_notes with who and when
  side     the next 3 decisions waiting on Vincent and the blockers (the banner's CEO list)

Actuals all come from hole.fm (goals.py period actuals, the tests record, the calendar-month Stacked NET). A past week shows
what was measured at the end of that week: state/goals_week_history.json keeps the last reading of the running week (hourly,
reels-goals-board.timer), the same way goals_month_history.json keeps a month. It is hole.fm's own record of a reading, not a
second copy the board edits; nothing here types an actual in.
"""
from __future__ import annotations

import calendar
import json
import threading
import time
from datetime import date, datetime, timedelta

import goals_banner as GB

BOARD_FROM = date(2026, 11, 2)
BOARD_WEEKS = 13
BOARD_MONTHS = ("2026-11", "2026-12", "2027-01")
CARD_MONTHS = ("2026-11", "2026-12", "2027-01", "2027-02", "2027-03", "2027-04")
WEEK_HIST = GB.STATE / "goals_week_history.json"
BOARD_SNAP = GB.STATE / "goals_board_cache.json"
GROUPS = (("OUTPUT", ("reels_per_day", "views")),
          ("FUNNEL", ("profile_visits", "link_clicks", "subs", "first_buyers")),
          ("PIPELINE", ("accounts_created", "accounts_qualified", "accounts_producing", "clusters_tested", "tests_decided")),
          ("MONEY", ("net", "margin", "cost")))
MONEY_BARS = {"margin": {"label": "Margin", "unit": "%", "bar": 50.0, "higher": True},
              "cost": {"label": "Cost per $1 NET", "unit": "$", "bar": 0.50, "higher": False}}
FINAL_GAP = timedelta(hours=2)  # a week's last hourly reading within 2 h of Sunday midnight is its final number


# ---------------------------------------------------------------- weeks and goals
def weeks() -> list[date]:
    return [BOARD_FROM + timedelta(days=7 * i) for i in range(BOARD_WEEKS)]


def _wb(d0: date) -> tuple[datetime, datetime]:
    G = GB._G()
    s = datetime.combine(d0, datetime.min.time(), G.TZ)
    return s, s + timedelta(days=7)


def _wlabel(d0: date) -> str:
    e = d0 + timedelta(days=6)
    return f"{d0.strftime('%b %-d')}–{e.strftime('%-d') if e.month == d0.month else e.strftime('%b %-d')}"


def _plain(g: dict) -> bool:
    return bool(g.get("metric")) and not g.get("account") and not g.get("cluster")


def month_goal(plan: dict, metric: str, mk: str) -> dict | None:
    """The month's goal for a metric: a named-month goal (OKR first, signed before plan), else an every-month goal."""
    act = [g for g in GB._active(plan) if _plain(g) and g.get("metric") == metric and (g.get("period") or {}).get("kind") == "month"]
    named = [g for g in act if not g["period"].get("every") and g["period"].get("month") == mk]
    named.sort(key=lambda g: (0 if g.get("okr") else 1, 1 if g.get("draft") else 0, str((g.get("created") or {}).get("at"))))
    if named:
        return named[0]
    every = [g for g in act if g["period"].get("every")]
    return every[0] if every else None


def week_goals(plan: dict, metric: str, ws: str) -> tuple[list, list, list]:
    act = [g for g in GB._active(plan) if _plain(g) and g.get("metric") == metric and (g.get("period") or {}).get("kind") == "week"]
    named = [g for g in act if not g["period"].get("every") and g["period"].get("week") == ws]
    return ([g for g in named if g.get("board") == "override"], [g for g in named if g.get("board") != "override"],
            [g for g in act if g["period"].get("every")])


def _kind(ctx, metric: str) -> str:
    m = ctx.cat.get(metric) or {}
    return "level" if m.get("level") else "rate" if m.get("kind") == "per_day" else "flow"


def derive(plan: dict, metric: str, kind: str, ws: date) -> tuple[float | None, list]:
    """A week's target from the month goal(s), day by day (a week across two months takes from both)."""
    days = [ws + timedelta(days=i) for i in range(7)]
    if kind == "level":
        g = month_goal(plan, metric, days[-1].strftime("%Y-%m"))
        return (float(g["target"]), [g]) if g and g.get("target") is not None else (None, [])
    tot, used = 0.0, []
    for d0 in days:
        g = month_goal(plan, metric, d0.strftime("%Y-%m"))
        if not g or g.get("target") is None:
            return None, []
        tot += float(g["target"]) / (7 if kind == "rate" else calendar.monthrange(d0.year, d0.month)[1])
        if g not in used:
            used.append(g)
    return round(tot, 2), used


def _status(actual, target, expected, why=None, higher=True) -> str:
    if actual is None:
        return "measuring" if why == "measuring" else "grey"
    if target is None:
        return "none"
    if higher:
        return GB._band(actual, expected)
    return "green" if actual <= target else "yellow" if actual <= target * 1.2 else "red"


# ---------------------------------------------------------------- cells
def week_cell(ctx, plan: dict, metric: str, kind: str, ws: date, prev_target, hist: dict) -> dict:
    s, e = _wb(ws)
    now = ctx.now
    state = "future" if now < s else "past" if now >= e else "now"
    if metric in MONEY_BARS:
        return {"week": ws.isoformat(), "state": state, "target": None, "actual": None,
                "status": "future" if state == "future" else "grey", "why": "measured by calendar month only (costs are monthly)"}
    over, named, every = week_goals(plan, metric, ws.isoformat())
    derived, used = derive(plan, metric, kind, ws)
    tg = over[0] if over else named[0] if named else every[0] if every else None
    if tg is not None:
        target = tg.get("target")
        tfrom = "override" if over else "week plan" if tg.get("board") == "plan" else "every week" if tg in every else "week goal"
    else:
        target = derived
        tfrom = "from the month goal" if derived is not None else None
    out = {"week": ws.isoformat(), "state": state, "target": target, "target_from": tfrom, "goal": tg["id"] if tg else None,
           "month_derived": derived, "month_goal": used[0]["id"] if used else None,
           "draft": bool(tg.get("draft")) if tg else any(g.get("draft") for g in used), "override": bool(over)}
    if over:
        out["was"] = named[0].get("target") if named else derived
    if tg is not None and tg.get("note"):
        out["note"] = tg["note"]
    if state == "future":
        return {**out, "actual": None, "expected": None, "status": "future"}
    actual, why, asof = None, None, None
    snap = hist.get(ws.isoformat()) or {}
    if state == "past" and metric in (snap.get("v") or {}) and (snap.get("final") or kind == "level"):
        actual, asof = snap["v"][metric], snap.get("as_of")
    elif state == "past" and kind == "level":
        why = "not measured that week (levels are read only while the week runs)"
    else:
        actual, why = ctx.value(metric, s, e)
    if target is None:
        expected = None
    elif state == "past":
        expected = float(target)
    elif kind == "flow":
        expected = float(target) * GB._frac(s, e, now)
    elif kind == "level" and prev_target is not None:
        expected = float(prev_target) + (float(target) - float(prev_target)) * GB._frac(s, e, now)
    else:
        expected = float(target)
    out.update(actual=actual, expected=None if expected is None else round(expected, 2),
               status=_status(actual, target, expected, why))
    if why and why != "measuring":
        out["why"] = why
    if asof:
        out["as_of"] = asof
    if state == "now":   # goal-models-1111 part 2: this week, once per model (her own week target rides on her line)
        bm = GB._split(ctx, metric, s, e, {"kind": "week", "week": ws.isoformat()})
        if bm:
            out["by_model"] = bm
    return out


def month_cell(ctx, plan: dict, metric: str, mk: str, hist: dict) -> dict:
    G = GB._G()
    s, e = G.month_bounds(mk)
    now = ctx.now
    state = "future" if now < s else "past" if now >= e else "now"
    if metric in MONEY_BARS:
        mb = MONEY_BARS[metric]
        if state == "future":
            return {"month": mk, "state": state, "target": None, "actual": None, "status": "future", "bar": mb["bar"], "display": True}
        if state == "now":
            row = next((r for r in GB._money_rows(ctx) if r["id"] == metric), {})
            v = row.get("value")
        else:
            v = ((hist.get("months") or {}).get(mk) or {}).get(metric)
        # Vincent 2026-11-05: R7 keeps the last 30 days; the calendar month is a display number here (no dot, no bar):
        # early in a month a full month of fixed costs against a few days of NET reads far worse than it is.
        r7 = (ctx.money or {}).get("margin_pct" if metric == "margin" else "cost_per_net") if state == "now" else None
        return {"month": mk, "state": state, "target": None, "actual": v, "bar": mb["bar"], "display": True, "r7": r7,
                "status": "grey" if v is None else "none",
                "why": "calendar month, display only; R7 reads the last 30 days" if v is not None else "not measured for that month"}
    g = month_goal(plan, metric, mk)
    if g is not None and not (g.get("period") or {}).get("every"):
        ev = GB.evaluate(g, ctx)
        return {"month": mk, "state": state, "target": ev.get("target"), "actual": ev.get("actual"), "expected": ev.get("expected"),
                "status": ev.get("status"), "goal": g["id"], "draft": ev.get("draft"), "okr": bool(g.get("okr")),
                **({"why": ev["why"]} if ev.get("why") else {}), **({"flag": ev["flag"]} if ev.get("flag") else {}),
                **({"by_model": ev["by_model"]} if ev.get("by_model") and state == "now" else {})}
    if state == "future":
        return {"month": mk, "state": state, "target": g.get("target") if g else None, "actual": None, "status": "future",
                "goal": g["id"] if g else None}
    v, why = ctx.value(metric, s, e)
    target = g.get("target") if g else None
    exp = None if target is None else float(target) if state == "past" else float(target) * GB._frac(s, e, now)
    return {"month": mk, "state": state, "target": target, "actual": v, "expected": exp, "goal": g["id"] if g else None,
            "status": _status(v, target, exp, why), **({"why": why} if why and why != "measuring" else {})}


# ---------------------------------------------------------------- month cards
def _score_month(evs: list) -> tuple[str | None, str]:
    sc = [GB._score(e.get("actual"), e.get("target")) for e in evs if e.get("target")]
    got = [x for x in sc if x]
    if not got:
        return None, "not measured"
    hit = got.count("hit")
    if hit == len(sc):
        s = "hit"
    elif got.count("missed") > len(sc) / 2:
        s = "missed"
    else:
        s = "partial"
    return s, f"{hit} of {len(sc)} key results hit" + (f", {len(sc) - len(got)} not measured" if len(got) < len(sc) else "")


def _card_models(ctx, plan, metric, mk, s, e, state, ev):
    """goal-models-1111: each model's own line under a month key result: her number, and her target when she has a goal for
    that metric in that month. A future month shows her target only."""
    try:
        import goal_models as GM
        rows = ev.get("by_model") if state != "future" else GM.split(ctx, metric, s, e, plan, {"kind": "month", "month": mk})
        if rows and state == "future":
            for r in rows:
                r["actual"], r["why"] = None, (None if r.get("launched") else "not launched")
        return rows
    except Exception:  # noqa: BLE001
        return None


def cards(ctx, plan: dict) -> list:
    G = GB._G()
    order = [m for _, ms in GROUPS for m in ms]
    out = []
    for mk in CARD_MONTHS:
        s, e = G.month_bounds(mk)
        state = "future" if ctx.now < s else "past" if ctx.now >= e else "now"
        metrics = []
        for g in GB._active(plan):
            if _plain(g) and (g.get("period") or {}).get("kind") == "month" and not g["period"].get("every") \
                    and g["period"].get("month") == mk and g["metric"] not in metrics:
                metrics.append(g["metric"])
        metrics.sort(key=lambda m: (order.index(m) if m in order else 99, m))
        krs = []
        for m in metrics:
            g = month_goal(plan, m, mk)
            ev = GB.evaluate(g, ctx)
            krs.append({"goal": g["id"], "metric": m, "label": ev.get("metric_name") or g.get("title"), "unit": ev.get("unit"),
                        "target": ev.get("target"), "actual": ev.get("actual") if state != "future" else None,
                        "status": ev.get("status"), "words": ev.get("words"), "draft": ev.get("draft"), "okr": bool(g.get("okr")),
                        "by_model": _card_models(ctx, plan, m, mk, s, e, state, ev)})   # goal-models-1111
        score = why = None
        if state == "past" or (state == "now" and ctx.now.day >= 25):
            score, why = _score_month(krs)
        signed = [k for k in krs if not k["draft"]]
        label = "OKRs (signed)" if krs and len(signed) == len(krs) else "plan (not signed)" if not signed else "OKRs + plan (not signed)"
        out.append({"month": mk, "label": s.strftime("%b %Y"), "short": s.strftime("%b"), "state": state,
                    "far": mk not in BOARD_MONTHS, "krs": krs, "score": score, "score_why": why, "sign": label})
    return out


# ---------------------------------------------------------------- history of week readings
def _hist() -> dict:
    try:
        return json.loads(WEEK_HIST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _hist_save(ctx, rows: list) -> None:
    """The running week's readings (overwritten each hour while it runs; the last one before Sunday midnight is final)."""
    now = ctx.now
    h = _hist()
    for ws in weeks():
        s, e = _wb(ws)
        if not (s <= now < e):
            continue
        v = {}
        for r in rows:
            c = next((c for c in r["cells"] if c["week"] == ws.isoformat()), None)
            if c and c.get("actual") is not None and r["metric"] not in MONEY_BARS:
                v[r["metric"]] = c["actual"]
        if v:
            cur = h.get(ws.isoformat()) or {}
            cur["v"] = {**(cur.get("v") or {}), **v}
            cur.update(as_of=GB._ict(now), at_utc=datetime.utcnow().isoformat(timespec="seconds") + "Z", final=now >= e - FINAL_GAP)
            h[ws.isoformat()] = cur
    mk = now.strftime("%Y-%m")
    mrow = {r["id"]: r.get("value") for r in GB._money_rows(ctx) if r["id"] in MONEY_BARS and r.get("value") is not None}
    if mrow:
        h.setdefault("months", {})[mk] = {**mrow, "as_of": GB._ict(now)}
    try:
        GB._atomic(WEEK_HIST, h)
    except OSError:
        pass


# ---------------------------------------------------------------- build + cache
_MEM: dict = {}
_LOCK = threading.Lock()


def build(stale_ok: bool = False) -> dict:
    plan = GB.load_plan()
    stamp = GB._stamp()
    ctx = GB.Ctx(plan, stale_ok)
    hist = _hist()
    wk = weeks()
    notes = plan.get("week_notes") or {}
    sel = plan.get("metric_source", {}).get("net", GB.NET_DEFAULT)
    groups, flat = [], []
    as_of = GB._ict(ctx.now)
    for name, metrics in GROUPS:
        rows = []
        for m in metrics:
            if m in MONEY_BARS:
                mb = MONEY_BARS[m]
                row = {"metric": m, "label": mb["label"], "unit": mb["unit"], "kind": "money",
                       "source": "calendar month, display only (NET from Stacked, costs from the money check). R7 reads the last 30 days "
                                 + (f"(bar {mb['bar']:g}% or more)" if m == "margin" else f"(bar {round(mb['bar'] * 100)}¢ or less)"),
                       "read": (ctx.sm or {}).get("read_ict") or as_of}
            else:
                cat = ctx.cat.get(m) or {}
                row = {"metric": m, "label": cat.get("name") or m, "unit": cat.get("unit"), "kind": _kind(ctx, m),
                       "source": cat.get("source_label"), "read": as_of}
                if m == "net":
                    row["source"] = f"{GB.NET_SOURCES.get(sel, sel)} · ICT (UTC+7)"
                    row["read"] = (ctx.sm or {}).get("read_ict") or as_of
            cells, prev = [], None
            for ws in wk:
                try:
                    c = week_cell(ctx, plan, m, row["kind"], ws, prev, hist)
                except Exception as exc:  # noqa: BLE001  one bad cell never hides the board
                    c = {"week": ws.isoformat(), "state": "now", "actual": None, "target": None, "status": "grey", "why": str(exc)[:120]}
                prev = c.get("target")
                cells.append(c)
            row["cells"] = cells
            mon = {}
            for mk in BOARD_MONTHS:
                try:
                    mon[mk] = month_cell(ctx, plan, m, mk, hist)
                except Exception as exc:  # noqa: BLE001
                    mon[mk] = {"month": mk, "status": "grey", "actual": None, "target": None, "why": str(exc)[:120]}
            row["months"] = mon
            rows.append(row)
            flat.append(row)
        groups.append({"name": name, "rows": rows})
    wrows = []
    for ws in wk:
        s, e = _wb(ws)
        n = notes.get(ws.isoformat()) or {}
        wrows.append({"start": ws.isoformat(), "end": (ws + timedelta(days=6)).isoformat(), "label": _wlabel(ws),
                      "month": ws.strftime("%Y-%m"), "state": "future" if ctx.now < s else "past" if ctx.now >= e else "now",
                      "draft": (ws + timedelta(days=6)) >= date(2026, 11, 30),
                      "note": {k: n.get(k) for k in ("text", "by", "at")} if n.get("text") else None, "plan_note": n.get("plan")})
    data = {"as_of": as_of, "revision": GB.revision(plan), "tz": "ICT (UTC+7)", "weeks": wrows,
            "months": [{"key": mk, "label": datetime.strptime(mk, "%Y-%m").strftime("%b"),
                        "last_week": max(i for i, w in enumerate(wk) if w.strftime("%Y-%m") == mk)} for mk in BOARD_MONTHS],
            "groups": groups, "cards": cards(ctx, plan), "decisions": GB._decisions(),
            "current_week": next((w["start"] for w in wrows if w["state"] == "now"), None), "measuring": ctx.measuring,
            "rules": "A week's target: a one-week override, else the week's plan goal, else the month goal spread by day "
                     "(month x 7 / days in month for counts; the month number for levels and per-day rates). Past weeks show the "
                     "reading at the end of that week. Grey = not measured, never guessed. Every change needs Vincent's words "
                     "and is logged."}
    with _LOCK:
        _MEM["board"] = (time.time(), data, stamp, stale_ok)
    if not stale_ok:
        _hist_save(ctx, flat)
        try:
            GB._atomic(BOARD_SNAP, {"t": time.time(), "stamp": list(stamp), "data": data})
        except OSError:
            pass
    return data


def cached(fresh: bool = False) -> dict:
    stamp = GB._stamp()
    with _LOCK:
        hit = _MEM.get("board")
    try:  # the hourly timer builds in its own process: a newer file wins
        mt = BOARD_SNAP.stat().st_mtime
        if hit is None or mt > hit[0] + 1:
            snap = json.loads(BOARD_SNAP.read_text(encoding="utf-8"))
            if (snap.get("data") or {}).get("groups") and (hit is None or snap["t"] > hit[0]):
                hit = (snap["t"], snap["data"], tuple(snap["stamp"]), False)
                with _LOCK:
                    _MEM["board"] = hit
    except (OSError, ValueError, KeyError):
        pass
    if hit is None:
        data = build(stale_ok=True)
        _refresh_bg()
        return data
    if tuple(hit[2]) != stamp:
        data = build(stale_ok=True)
        _refresh_bg()
        return data
    if fresh or time.time() - hit[0] > 60 or hit[3]:
        _refresh_bg()
    return hit[1]


def _refresh_bg() -> None:
    with _LOCK:
        if _MEM.get("building"):
            return
        _MEM["building"] = True

    def run():
        try:
            build()
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _LOCK:
                _MEM.pop("building", None)
    threading.Thread(target=run, daemon=True).start()


def board_read(args: dict | None = None) -> dict:
    """For COS (goals MCP): the whole board, compact, plus the revision to write with."""
    d = cached()
    rows = []
    for g in d["groups"]:
        for r in g["rows"]:
            rows.append({"group": g["name"], "metric": r["metric"], "label": r["label"], "source": r["source"], "read": r["read"],
                         "weeks": [{k: c.get(k) for k in ("week", "state", "target", "target_from", "goal", "override", "was",
                                                          "actual", "expected", "status", "draft", "why", "as_of") if c.get(k) is not None}
                                   for c in r["cells"]],
                         "months": {mk: {k: c.get(k) for k in ("target", "actual", "status", "goal", "draft", "why") if c.get(k) is not None}
                                    for mk, c in r["months"].items()}})
    return {"revision": GB.revision(), "as_of": d["as_of"], "current_week": d["current_week"], "weeks": d["weeks"], "rows": rows,
            "cards": d["cards"], "decisions": d["decisions"], "rules": d["rules"],
            "how_to_change": "One week only: goal_create with period {kind: week, week: YYYY-MM-DD}, board: override (the month goal "
                             "stays). A week that already has a goal (the 'goal' id): goal_set_target on it. The month: goal_set_target "
                             "on the month cell's goal. Week note: week_note_set. All need Vincent's exact words, reason, a new "
                             "request_id and this revision."}


if __name__ == "__main__":
    t = time.time()
    d = build()
    print(json.dumps({"as_of": d["as_of"], "current_week": d["current_week"], "seconds": round(time.time() - t, 1),
                      "measuring": d["measuring"]}))
