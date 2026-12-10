"""warmap-week-1122: the War Map week panel, left of Weekday's calendar (Vincent 2026-11-22, mockup docs/mockups/warmap-week-v3.html:
"Yeah thats good now implement").

What it shows (GET /api/warmap-week/v1, the signed-in Vincent or Elle):
  Money       business-wide (Vincent only): month NET so far, end of week and end of month two ways (if the week goals hit / on
              the data's weekly range), the 6-month steps. Never double counted (core/projection.money).
  Models      one card per launched model: this week's goal rows (her own week goals in goals_plan.json if any, else the
              business week plan from the OKR + KPI board), each with now, target, pace (so far / days gone x 7) and the
              projected end of week from her own records (core/projection). Drafts: one quiet line. Plus her funnel what-if
              rates (the page recomputes them live when the Reels / Stories sliders move; nothing is written).
  Heists      war_map.json weeks[monday].top3 (core/week_targets.py) with progress, pace and an accepted flag.
  Later       the person's Later list (core/day_shape.board).
  Next week   a COS draft for next week (war_map.json weeks[next monday] top3 not yet accepted), else "no COS draft yet".
Writes (POST, Vincent only; Elle reads and works her own tasks in Weekday's panel):
  accept_goals / edit_goal / add_goal  through the goals banner's own guarded tools (goal_create, goal_set_target, goal_sign)
  accept_heist / add_heist / accept_next  through core/week_targets (its lock + store).
Files only, nothing slow: the board cache (state/goals_board_cache.json) is the week plan of record.
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("WARMAP_WEEK_STATE_DIR") or ROOT / "state")
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
OWNER = "Vincent"
import projection as P  # noqa: E402

# board metric -> (label, kind, multiplier to a week count, funnel output that projects it)
ROWS = (("reels_per_day", "Reels posted", "flow", 7, "reels"), ("views", "Views", "flow", 1, "views"),
        ("profile_visits", "Profile visits", "flow", 1, "profile_visits"), ("link_clicks", "Link taps", "flow", 1, "taps"),
        ("subs", "New fans", "flow", 1, "fans"), ("first_buyers", "First buyers", "flow", 1, "first_buyers"),
        ("accounts_created", "Accounts created", "flow", 1, None), ("accounts_qualified", "Qualified", "level", 1, None),
        ("accounts_producing", "In Production", "level", 1, None), ("clusters_tested", "Clusters tested", "flow", 1, None),
        ("tests_decided", "Tests decided", "flow", 1, None))
ROW = {r[0]: r for r in ROWS}
MONEY_KEYS = ("fans_per_view", "first_ppv", "repeat", "whale", "usd_per_fan", "weekly_net")
STORIES_PER_DAY = 3          # Vincent's Story plan (3 Stories a day per account), the slider's starting point


def _json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_clock(now: datetime) -> dict:
    """This ICT week: key (Monday), days gone (fraction), days left, days of the month after this week."""
    t = now.astimezone(ICT)
    mon = _monday(t.date())
    start = datetime.combine(mon, datetime.min.time(), tzinfo=ICT)
    gone = max(0.0, min(7.0, (t - start).total_seconds() / 86400))
    nxt = mon + timedelta(days=7)
    me = (date(t.year + (t.month == 12), t.month % 12 + 1, 1) - timedelta(days=1))
    after = max(0, (me - nxt).days + 1) if nxt.month == t.month and nxt.year == t.year else 0
    return {"key": mon.isoformat(), "next": nxt.isoformat(), "gone": round(gone, 3), "left": round(7 - gone, 3),
            "month": t.strftime("%Y-%m"), "month_after_week": after,
            "label": f"{mon.strftime('%b')} {mon.day}–{(mon + timedelta(days=6)).day}" if (mon + timedelta(days=6)).month == mon.month
            else f"{mon.strftime('%b')} {mon.day}–{(mon + timedelta(days=6)).strftime('%b')} {(mon + timedelta(days=6)).day}"}


# ------------------------------------------------------------------ pure pieces
def board_cells(board: dict, week: str) -> dict:
    """metric -> this week's board cell (target, actual, by_model, goal, draft)."""
    out = {}
    for g in board.get("groups") or []:
        for r in g.get("rows") or []:
            c = next((c for c in r.get("cells") or [] if c.get("week") == week), None)
            if c:
                out[r.get("metric")] = c
    return out


def model_goals(plan: dict, mid: str, week: str) -> dict:
    """metric -> her own active week goal for this week (named week first, else every week)."""
    out: dict = {}
    for g in plan.get("goals") or []:
        p = g.get("period") or {}
        if g.get("state", "active") != "active" or g.get("model") != mid or p.get("kind") != "week" or not g.get("metric"):
            continue
        if p.get("week") == week:
            out[g["metric"]] = g
        elif p.get("every") and g["metric"] not in out:
            out[g["metric"]] = g
    return out


def _proj_row(metric: str, now_v, f: dict | None, plan_count) -> dict | None:
    key = ROW[metric][4]
    if key is None or now_v is None:
        return None
    if key == "reels":
        if plan_count is None:
            return None
        v = float(now_v) + max(0.0, float(plan_count) - float(now_v))
        return {"lo": v, "mid": v, "hi": v, "tag": "plan", "text": "if the Reels plan is posted"}
    o = (f or {}).get(key) or {}
    if o.get("mid") is None:
        return {"lo": None, "mid": None, "hi": None, "tag": "no data", "text": P.NO_DATA}
    return {"lo": now_v + o["lo"], "mid": now_v + o["mid"], "hi": now_v + o["hi"], "tag": o.get("tag"), **({"via": o["via"]} if o.get("via") else {})}


def model_card(m: dict, cells: dict, goals: dict, rates: dict | None, clock: dict, reels_now, person: str) -> dict:
    """One launched model's week goals: rows of now / target / pace / projected end of week."""
    mid, name = m["id"], m.get("name") or m["id"]
    rows, plan_count = [], None
    for metric, label, kind, mult, _ in ROWS:
        c = cells.get(metric) or {}
        g = goals.get(metric)
        tgt = (g.get("target") if g else c.get("target"))
        if tgt is None:
            continue
        bm = next((b for b in c.get("by_model") or [] if b.get("id") == mid), {})
        now_v = reels_now if metric == "reels_per_day" else bm.get("actual")
        target = round(float(tgt) * mult, 2)
        if metric == "reels_per_day":
            plan_count = target
        rows.append({"metric": metric, "label": label, "kind": kind, "now": now_v, "target": target, "metric_target": float(tgt),
                     "pace": P.pace(now_v, clock["gone"]) if kind == "flow" else None,
                     "goal_id": g.get("id") if g else None, "source": "her week goal" if g else "business week plan",
                     "draft": bool(g.get("draft")) if g else True, "signed_by": (g or {}).get("signed_by"),
                     "signed_at": (g or {}).get("signed_at")})
    remaining = max(0.0, (plan_count or 0) - float(reels_now or 0))
    f = P.funnel(rates, remaining, STORIES_PER_DAY * clock["left"] / 7, days=7) if rates else None
    for r in rows:
        r["proj"] = _proj_row(r["metric"], r["now"], f, plan_count)
    signed = bool(rows) and all(not r["draft"] and r["goal_id"] for r in rows)
    return {"id": mid, "name": name, "launched": True, "rows": rows, "signed": signed,
            "signed_by": rows[0]["signed_by"] if signed else None, "signed_at": rows[0]["signed_at"] if signed else None,
            "status": "signed" if signed else "draft", "reels_plan": plan_count, "reels_now": reels_now,
            "rates": rates, "funnel_week": P.funnel(rates, plan_count or 0, STORIES_PER_DAY) if rates else None,
            "can_edit": person == OWNER}


def strip_money(card: dict) -> dict:
    """Elle: no fan or money numbers (Chat is Vincent's)."""
    c = dict(card)
    if c.get("rates"):
        c["rates"] = {k: v for k, v in c["rates"].items() if k not in MONEY_KEYS}
    if c.get("funnel_week"):
        c["funnel_week"] = {k: v for k, v in c["funnel_week"].items() if k in ("reels", "views", "reach", "profile_visits")}
    c["rows"] = [r for r in c["rows"] if r["metric"] not in ("subs", "first_buyers")]
    return c


def money_card(board: dict, cells: dict, clock: dict, weekly: dict, months: list) -> dict:
    net = cells.get("net") or {}
    card = next((c for c in board.get("cards") or [] if c.get("month") == clock["month"]), {})
    kr = next((k for k in card.get("krs") or [] if k.get("metric") == "net"), {})
    month_so_far, month_target = kr.get("actual"), kr.get("target")
    rest = []
    nxt = date.fromisoformat(clock["next"])
    y, mo = int(clock["month"][:4]), int(clock["month"][5:7])
    dim = ((date(y + (mo == 12), mo % 12 + 1, 1)) - date(y, mo, 1)).days
    for g in board.get("groups") or []:
        for r in g.get("rows") or []:
            if r.get("metric") != "net":
                continue
            for c in r.get("cells") or []:
                w = date.fromisoformat(c["week"])
                if w < nxt or c.get("target") is None:
                    continue
                days_in = sum(1 for i in range(7) if (w + timedelta(days=i)).strftime("%Y-%m") == clock["month"])
                if days_in == 7:
                    rest.append(round(float(c["target"]), 2))
                elif days_in and month_target:   # a week that runs into next month: only this month's days, at this month's daily goal
                    rest.append(round(float(month_target) / dim * days_in, 2))
    if month_so_far is None:
        return {"month_so_far": None, "text": "no NET read this month yet"}
    m = P.money(float(month_so_far), float(net.get("actual") or 0), net.get("target"), rest, clock["left"], clock["month_after_week"], weekly)
    return {"month": clock["month"], "month_so_far": float(month_so_far), "month_target": month_target, "week_so_far": net.get("actual"),
            "week_goal": net.get("target"), "week_pace": P.pace(net.get("actual"), clock["gone"]), "rest_goals": rest, **m,
            "steps": months}


def heists(top3_raw: list, view_targets: list, clock: dict, mode_for=None) -> list:
    out = []
    try:   # heistauto-1129: a target whose stage the autopilot runs for its model is not his heist (game_events.drop_autopilot_heists)
        import game_events as G
        keep = {id(x["t"]) for x in G.drop_autopilot_heists([{"title": t.get("text"), "model": t.get("model"), "t": t}
                                                             for t in view_targets or []], mode_for)}
    except Exception:  # noqa: BLE001  no filter read = every target shows (a heist is never lost)
        keep = {id(t) for t in view_targets or []}
    for t in view_targets or []:
        if id(t) not in keep:
            continue
        i = t.get("i")
        raw = top3_raw[i] if isinstance(i, int) and i < len(top3_raw) else {}
        flow = t.get("kpi") == "reels_posted"
        out.append({"i": i, "text": t.get("text"), "owner": t.get("owner"), "model": t.get("model_name"), "kpi": t.get("kpi_label"),
                    "now": t.get("now"), "target": t.get("target"), "pace": P.pace(t.get("now"), clock["gone"]) if flow else None,
                    "proj": t.get("target") if flow else None, "tasks_done": t.get("tasks_done"), "tasks_total": t.get("tasks_total"),
                    "late": t.get("late"), "accepted": (raw or {}).get("accepted")})
    return out


def next_week(rec: dict | None, note: dict | None) -> dict:
    top = [t for t in (rec or {}).get("top3") or [] if isinstance(t, dict)]
    by = (rec or {}).get("by") if top else None
    dr = (rec or {}).get("draft") or {}
    if dr.get("top3"):   # planflow-1122 (4): the COS's Friday draft (core/week_draft.py), not in the week until accepted
        top = top + [t for t in dr["top3"] if isinstance(t, dict)]
        by = dr.get("by")
    draft = bool(top) and not all(t.get("accepted") for t in top)
    return {"draft": draft, "by": by, "items": [{"text": t.get("text"), "target": t.get("target"),
            "accepted": t.get("accepted")} for t in top], "text": None if top else "no COS draft yet",
            "plan_note": (note or {}).get("plan"), "plan_note_by": (note or {}).get("by")}


# ------------------------------------------------------------------ live view
def _clusters(flight: dict, name: str) -> list:
    p = next((x for x in (flight or {}).get("positioning") or [] if x.get("model") == name), None)
    return [c for c in (p or {}).get("clusters") or [] if isinstance(c, dict)]


def _fan_rows(mid: str) -> list:
    try:
        import chat_loop_view as CLV
        cm = CLV.creator_models()
        for s in CLV.summaries():
            if (cm.get(str(s.get("creatorId"))) or {}).get("model") == mid:
                return list(s.get("fanRows") or [])
    except Exception:  # noqa: BLE001  no chat summary = no fan rates (no data yet)
        pass
    return []


def _weekly_net(board: dict, week: str) -> list:
    for g in board.get("groups") or []:
        for r in g.get("rows") or []:
            if r.get("metric") == "net":
                return [float(c["actual"]) for c in r.get("cells") or []
                        if c.get("state") == "past" and c.get("week") < week and isinstance(c.get("actual"), (int, float))]
    return []


def _reels_now(mid: str, key: str):
    try:
        import week_targets as WT
        return WT._kpi_raw("reels_posted", date.fromisoformat(key), mid)
    except Exception:  # noqa: BLE001
        return None


def view(person: str | None, now: datetime | None = None) -> tuple:
    if person not in PEOPLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 403
    now = now or _now()
    clock = week_clock(now)
    board = (_json(STATE / "goals_board_cache.json", {}) or {}).get("data") or {}
    cells = board_cells(board, clock["key"])
    plan = _json(STATE / "goals_plan.json", {}) or {}
    reg = _json(STATE / "models.json", {}) or {}
    cfg = P.settings()
    flight = {}
    try:
        import tests_flight as TF
        flight, _ = TF.api_get("Vincent")
    except Exception:  # noqa: BLE001  no Pixel reads = PVR no data yet
        flight = {}
    weekly_list = _weekly_net(board, clock["key"])
    models, weekly = [], None
    for m in sorted((reg.get("models") or {}).values(), key=lambda x: str(x.get("id"))):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        if m.get("status") not in ("live", "launched", "production"):
            models.append({"id": m["id"], "name": m.get("name") or m["id"], "launched": False, "status": m.get("status") or "draft",
                           "text": "no week goals yet"})
            continue
        rec = P.records(m["id"], m.get("name") or m["id"], now, _fan_rows(m["id"]) if person == OWNER else [],
                        _clusters(flight, m.get("name") or m["id"]), weekly_list)
        rates = P.rates_from(rec, cfg)
        weekly = weekly or rates.get("weekly_net")
        card = model_card(m, cells, model_goals(plan, m["id"], clock["key"]), rates, clock, _reels_now(m["id"], clock["key"]), person)
        models.append(card if person == OWNER else strip_money(card))
    if weekly is None:
        cap = _json(STATE / "capacity_check.json", {}) or {}
        pr = (float(cap["net_30d"]) / 30 * 7) if isinstance(cap.get("net_30d"), (int, float)) else None
        weekly = P.step("weekly_net", "NET per week", P.spread(weekly_list), cfg["min_weeks"], pr, "the 30-day NET on record / 30 x 7")
    cap = _json(STATE / "capacity_check.json", {}) or {}
    steps = [{"month": x.get("month"), "target": x.get("target")} for x in cap.get("months") or [] if isinstance(x, dict)][:6]
    out = {"ok": True, "person": person, "can_edit": person == OWNER, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "week": clock, "board_as_of": board.get("as_of"), "settings": cfg, "stories_per_day": STORIES_PER_DAY, "models": models}
    if person == OWNER:
        out["money"] = money_card(board, cells, clock, weekly, steps)
    try:
        import war_map as WM
        import week_targets as WT
        wk = ((WM.load().get("weeks") or {}).get(clock["key"]) or {})
        v = WT.view(person)
        out["heists"] = heists(wk.get("top3") or [], v.get("targets") or [], clock)
        out["okrs"], out["kpis"] = v.get("okrs") or [], [{"key": k, "label": lbl} for k, lbl in WT.KPIS.items()]
        out["next_week"] = next_week((WM.load().get("weeks") or {}).get(clock["next"]), (plan.get("week_notes") or {}).get(clock["next"]))
    except Exception as exc:  # noqa: BLE001  one bad part never hides the panel
        out["heists"], out["heists_error"] = [], str(exc)[:200]
        out["next_week"] = next_week(None, None)
    try:
        import day_shape as DS
        b = DS.board(person)
        out["later"] = [{"key": x.get("key"), "title": x.get("title"), "why": x.get("why")} for x in b.get("later") or []]
    except Exception as exc:  # noqa: BLE001
        out["later"], out["later_error"] = [], str(exc)[:200]
    return out, 200


# ------------------------------------------------------------------ writes (Vincent only)
def _gb():
    import goals_banner as GB
    GB.IN_DASH = True
    return GB


def _tool(name: str, args: dict) -> dict:
    """One guarded goals write with a fresh revision and request id (the goals banner's own path)."""
    GB = _gb()
    a = {"revision": GB.revision(GB.load_plan()), "request_id": "warmap-week-" + uuid.uuid4().hex[:12], "by": "Vincent (War Map week)",
         **args}
    return GB.TOOLS[name](a)


def _wt_mutate(key: str, fn):
    import week_targets as WT
    return WT._mutate(key, fn)


def _wt_save(person: str, body: dict):
    import week_targets as WT
    return WT.save(person, body)


def _ict_label(week: str) -> str:
    d = date.fromisoformat(week)
    e = d + timedelta(days=6)
    return f"{d.strftime('%b')} {d.day}–{e.day}" if e.month == d.month else f"{d.strftime('%b')} {d.day}–{e.strftime('%b')} {e.day}"


def accept_goals(person: str, mid: str, rows: list, week: str, name: str) -> dict:
    """Accept = her week goals signed: a row with her own goal is signed; a row from the business plan becomes her own goal
    (same target), then signed."""
    ids = []
    words = f"Vincent pressed Accept on {name}'s week goals, War Map week panel, week of {_ict_label(week)}"
    for r in rows:
        if r.get("goal_id"):
            ids.append(r["goal_id"])
            continue
        res = _tool("goal_create", {"title": f"{r['label']} · {name} · week of {_ict_label(week)}", "metric": r["metric"],
                                    "target": r["metric_target"], "period": {"kind": "week", "week": week}, "model": mid,
                                    "board": "plan", "draft": False, "owner_instruction": words,
                                    "reason": "her week goal from the business week plan, accepted"})
        ids.append(res["change"]["goal"])
    if not ids:
        raise ValueError("no week goals to accept")
    _tool("goal_sign", {"goal_ids": ids, "signed_by": person, "owner_instruction": words, "reason": "week goals accepted"})
    return {"ok": True, "signed": ids}


def post(person: str | None, body: dict, now: datetime | None = None) -> tuple:
    if person not in PEOPLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 403
    if person != OWNER:
        return {"ok": False, "error": "week goals and heists are Vincent's to accept or change; your tasks are on the calendar"}, 403
    body = body if isinstance(body, dict) else {}
    op = str(body.get("op") or "")
    clock = week_clock(now or _now())
    try:
        if op in ("accept_goals", "edit_goal", "add_goal"):
            data, _ = view(person, now)
            m = next((x for x in data["models"] if x.get("id") == str(body.get("model") or "") and x.get("launched")), None)
            if not m:
                return {"ok": False, "error": "unknown or not launched model"}, 400
            if op == "accept_goals":
                return accept_goals(person, m["id"], m["rows"], clock["key"], m["name"]), 200
            metric = str(body.get("metric") or "")
            if metric not in ROW:
                return {"ok": False, "error": "pick one of the week metrics"}, 400
            tgt = P_num(body.get("target"))
            mt = tgt / ROW[metric][3]
            row = next((r for r in m["rows"] if r["metric"] == metric), None)
            words = str(body.get("words") or f"Vincent set {m['name']}'s {ROW[metric][1]} to {tgt:g} on the War Map week panel")[:500]
            if row and row.get("goal_id"):
                res = _tool("goal_set_target", {"goal_id": row["goal_id"], "target": mt, "draft": True, "owner_instruction": words,
                                                "reason": "week goal changed on the War Map"})
                return {"ok": True, "goal": row["goal_id"], "change": res.get("change")}, 200
            res = _tool("goal_create", {"title": f"{ROW[metric][1]} · {m['name']} · week of {_ict_label(clock['key'])}", "metric": metric,
                                        "target": mt, "period": {"kind": "week", "week": clock["key"]}, "model": m["id"], "board": "plan",
                                        "draft": True, "owner_instruction": words, "reason": "week goal set on the War Map"})
            return {"ok": True, "goal": res["change"]["goal"]}, 200
        if op == "accept_heist":
            i = int(body.get("i"))
            at = (now or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")

            def f(rec):
                top = rec.get("top3") or []
                if not 0 <= i < len(top):
                    raise ValueError("no such heist this week")
                top[i]["accepted"] = {"by": person, "at": at}
                return {"ok": True, "i": i, "accepted": top[i]["accepted"]}
            return _wt_mutate(clock["key"], f), 200
        if op == "accept_next":
            at = (now or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")

            def g(rec):
                top = rec.get("top3") or []
                if rec.get("draft"):   # planflow-1122 (4): the COS's draft moves into the week
                    import week_draft as WD
                    return WD.accept_draft(rec, person, at)
                if not top:
                    raise ValueError("no COS draft for next week yet")
                for t in top:
                    t["accepted"] = {"by": person, "at": at}
                return {"ok": True, "accepted": len(top)}
            return _wt_mutate(clock["next"], g), 200
        if op == "add_heist":
            import war_map as WM
            cur = [dict(t) for t in ((WM.load().get("weeks") or {}).get(clock["key"]) or {}).get("top3") or []]
            new = {"text": body.get("text"), "okr": body.get("okr"), "kpi": body.get("kpi") or "manual", "target": body.get("target"),
                   "owner": body.get("owner") or "Vincent", "model": body.get("model") or "", "accepted": {"by": person, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}
            return _wt_save(person, {"op": "targets", "week": clock["key"], "targets": cur + [new]}), 200
    except (ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "error": str(exc)[:300]}, 400
    return {"ok": False, "error": "unknown op"}, 400


def P_num(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError("target must be a number") from None
    if x < 0:
        raise ValueError("target must be 0 or more")
    return x


if __name__ == "__main__":
    print(json.dumps(view("Vincent")[0], indent=1, default=str)[:8000])
