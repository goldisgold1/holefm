"""Week Board (weekboard-1114, Vincent 2026-11-14: "lets add the dashboard, and add a tasks list for the weeks? this is foldable of course,
so we can track our current days toward that weekly, this is an extensions of war maps"; "With owner like me / elle / or any bots, if i
assigns to a bots will it pick it up?").

ONE store: the War Map week record (state/war_map.json weeks[<monday>], core/war_map.py) that the MIT picker already reads (top3).
  top3[i]  = a weekly target: {text, owner, done, okr (the monthly OKR it moves), kpi (key), target, manual}
  tasks[]  = {id, obj (target index), text, owner (Vincent | Elle | a bot), day (YYYY-MM-DD in the week), done, done_at, done_by,
              created_by, at, wakes (n), woke_at}
Rules: a target names the monthly OKR it moves (Goals page OKRs, state/goals.json); a task sits under one target; at most 3 targets
and 40 tasks a week. Writes: the signed-in Vincent or Elle only.
Bot lane: on its day a bot-owned task wakes that bot once (core/sensors_watch.oneoff, the normal wake caps + kill switch apply);
the bot replies "WEEKTASK_DONE <id>" in its wake ack and the task ticks itself. Not done by the end of its day = late (red, Push = one
more wake, at most 3 wakes a task). Person tasks due today (or late) feed the MIT picker after the tightest-step move (daily_mits).
KPIs (live, cached 2 min): reels_posted (this week's Reel posts), new_clusters (clusters found this week, not archived/merged),
model_setup:<Mn> (setup steps done), manual (typed). CLI: python3 core/week_targets.py show | run [--dry]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import re
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import war_map as WM  # noqa: E402  (the store + lock + monday())

STATE = WM.STATE
PEOPLE = ("Vincent", "Elle")
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "chief", "carousel_maker", "image_producer", "growth",
        "coder", "market")
MAX_TARGETS, MAX_TASKS, MAX_WAKES, WAKES_PER_RUN = 5, 40, 3, 10
EXTRA_OKRS = ["YouTube Business Launch", "Company / Personal Rock", "Operations & Scale"]
DONE_RE = re.compile(r"WEEKTASK_DONE\s+([a-z0-9]{6,12})", re.I)
KPIS = {"reels_posted": "Reels posted", "new_clusters": "Verticals with volume", "manual": "Manual"}
_KC: dict = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _txt(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _notes(v) -> str:
    """tasked-1114: free notes on a task (line breaks kept), 2,000 characters at most."""
    s = "\n".join(" ".join(x.split()) for x in str(v or "").replace("\r", "").split("\n")).strip()
    return re.sub(r"\n{3,}", "\n\n", s)[:2000]


def _hm(v) -> str | None:
    v = str(v or "").strip()
    if not v:
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError("time must look like 09:30")
    return v


def models_list() -> list[dict]:
    try:
        import models as M
        ms = M.load().get("models") or {}
        return [{"id": k, "name": v.get("name") or k, "status": v.get("status")} for k, v in sorted(ms.items()) if isinstance(v, dict)
                and v.get("status") != "archived"]
    except Exception:  # noqa: BLE001
        return [{"id": "M1", "name": "Scarlett"}]


def _model(v) -> str:
    v = str(v or "").strip()
    if v and v not in {m["id"] for m in models_list()}:
        raise ValueError("unknown model")
    return v


def _ts(v) -> float:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


# ------------------------------------------------------------------------------------------------ KPIs (read-only, cached)
def kpi_label(key: str) -> str:
    if key.startswith("model_setup:"):
        return f"{key.split(':', 1)[1]} setup steps"
    return KPIS.get(key, key)


def _kpi_raw(key: str, mon: date, model: str = "") -> float | None:
    t0 = datetime.combine(mon, datetime.min.time(), tzinfo=WM.ICT).timestamp()
    t1 = t0 + 7 * 86400
    if key == "reels_posted":
        import reel_post as RP
        acc = {}
        if model:   # tasked-1114: only this model's accounts (models.json accounts map; no entry = the default model M1)
            import models as M
            md = M.load()
            acc = {k: (v or {}).get("model") for k, v in (md.get("accounts") or {}).items()}
            dflt = md.get("default") or "M1"
        seen = set()
        for p in RP._read().get("posts") or []:
            if (isinstance(p, dict) and p.get("status") in ("scheduled", "sent", "uploading", "published") and p.get("kind") != "bonus"
                    and str(p.get("content_type") or "reel") == "reel" and t0 <= _ts(p.get("at")) < t1
                    and (not model or (acc.get(p.get("profile_id") or p.get("account")) or dflt) == model)):
                seen.add((p.get("ec_id"), p.get("rv_id")))
        return float(len(seen))
    if key == "new_clusters":
        c = WM._load(STATE / "source_clusters.json", {}) or {}
        gone = set(c.get("archived") or {}) | set(c.get("merged") or {})
        return float(sum(1 for k, v in (c.get("discovered") or {}).items()
                         if k not in gone and isinstance(v, dict) and t0 <= _ts(v.get("created_at")) < t1))
    if key.startswith("model_setup:"):
        import models as M
        d = M.load()
        su = M.setup(key.split(":", 1)[1], d)
        return float(sum(1 for s in su.get("steps") or [] if s.get("ok")))
    return None


def kpi_now(key: str, mon: date, manual=None, model: str = "") -> float | None:
    if not key or key == "manual":
        return manual
    ck = (key, mon.isoformat(), model)
    hit = _KC.get(ck)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    try:
        v = _kpi_raw(key, mon, model)
    except Exception:  # noqa: BLE001  an unreadable source = no number, never a made-up one
        v = None
    _KC[ck] = (time.time(), v)
    return v


def okr_titles(mon: date) -> list[str]:
    g = WM._load(STATE / "goals.json", {}) or {}
    months = sorted({mon.strftime("%Y-%m"), (mon + timedelta(days=6)).strftime("%Y-%m")})
    out = []
    for m in months:
        for o in (((g.get("okrs") or {}).get(m) or {}).get("objectives") or []):
            t = _txt(o.get("title"), 160)
            if t and t not in out:
                out.append(t)
    for _ex in EXTRA_OKRS:
        if _ex not in out:
            out.append(_ex)
    return out


# ------------------------------------------------------------------------------------------------ read
def week_key(today: date | None = None, d: dict | None = None) -> str:
    """This week; on Sat/Sun the next week once it has targets and this one has none (plan the week ahead)."""
    today = today or WM._today()
    cur = WM.monday(today)
    weeks = (d or WM.load()).get("weeks") or {}
    nxt = (cur + timedelta(days=7)).isoformat()
    if today.weekday() >= 5 and not (weeks.get(cur.isoformat()) or {}).get("top3") and (weeks.get(nxt) or {}).get("top3"):
        return nxt
    return cur.isoformat()


def _order(t: dict) -> tuple:
    """Dated tasks by day and time; tasks with no date last."""
    return (0 if t.get("day") else 1, t.get("day") or "", t.get("time") or "99:99")


def task_state(t: dict, today: date) -> str:
    if t.get("done"):
        return "done"
    day = str(t.get("day") or "")
    if not day:
        return "unscheduled"   # tasked-1114: no date yet (tap the task to give it one)
    if day < today.isoformat():
        return "late"
    return "today" if day == today.isoformat() else "later"


def goal_target(kpi: str, model: str, week: str, plan: dict | None = None):
    """planflow-1122 (7) one weekly-goal source: a Reels heist's number IS the week goal (goals banner reels_per_day x 7; her own
    goal first, then the business one; a goal for that named week before an every-week one). None = no goal: the typed number stays."""
    if kpi != "reels_posted":
        return None
    if plan is None:
        try:
            import goals_banner as GB
            plan = GB.load_plan()
        except Exception:  # noqa: BLE001
            return None
    best = None
    for g in (plan or {}).get("goals") or []:
        p = g.get("period") or {}
        if (g.get("state", "active") != "active" or g.get("metric") != "reels_per_day" or p.get("kind") != "week"
                or not (p.get("week") == week or p.get("every"))):
            continue
        who = g.get("model") or None
        if who not in (model or None, None):
            continue
        rank = (0 if who and who == model else 1, 0 if p.get("week") == week else 1)
        if isinstance(g.get("target"), (int, float)) and not isinstance(g.get("target"), bool) and (best is None or rank < best[0]):
            best = (rank, g["target"])
    return round(float(best[1]) * 7) if best else None


def view(person: str | None = None, today: date | None = None) -> dict:
    today = today or WM._today()
    d = WM.load()
    key = week_key(today, d)
    mon = date.fromisoformat(key)
    rec = (d.get("weeks") or {}).get(key) or {}
    tops, tasks = rec.get("top3") or [], [t for t in rec.get("tasks") or [] if isinstance(t, dict)]
    targets = []
    names = {m["id"]: m["name"] for m in models_list()}
    for i, x in enumerate(tops):
        mine = [t for t in tasks if t.get("obj") == i]
        nxt = next((t for t in sorted(mine, key=_order) if not t.get("done") and (t.get("day") or "9") >= today.isoformat()), None)
        k = x.get("kpi") or "manual"
        mdl = x.get("model") or (k.split(":", 1)[1] if k.startswith("model_setup:") else "")
        targets.append({"i": i, "text": x.get("text"), "owner": x.get("owner"), "done": bool(x.get("done")), "okr": x.get("okr"), "kpi": k, "kpi_label": kpi_label(k),
                        "model": mdl, "model_name": names.get(mdl, ""),
                        "now": kpi_now(k, mon, x.get("manual"), mdl if k == "reels_posted" else ""), "target": x.get("target"),
                        "tasks_done": sum(1 for t in mine if t.get("done")), "tasks_total": len(mine),
                        "next": ({"text": nxt.get("text"), "owner": nxt.get("owner"), "day": nxt.get("day")} if nxt else None),
                        "late": sum(1 for t in mine if task_state(t, today) == "late")})
    try:   # planflow-1122 (7): the week goal is the one source of a Reels heist's number
        import goals_banner as GB
        gplan = GB.load_plan()
    except Exception:  # noqa: BLE001
        gplan = None
    for x in targets:
        gt = goal_target(x["kpi"], x["model"], key, gplan) if gplan else None
        if gt is not None:
            x["typed_target"], x["target"], x["target_from"] = x["target"], gt, "week goal"
    days = []
    for n in range(7):
        dd = (mon + timedelta(days=n)).isoformat()
        on = [t for t in tasks if t.get("day") == dd]
        days.append({"date": dd, "dow": (mon + timedelta(days=n)).strftime("%a"), "done": sum(1 for t in on if t.get("done")),
                     "total": len(on), "now": dd == today.isoformat()})
    srt = sorted(tasks, key=lambda t: (t.get("obj") or 0, _order(t)))
    rows = [{**{k: t.get(k) for k in ("id", "obj", "text", "owner", "day", "done", "done_by", "wakes")},
             "time": t.get("time"), "notes": t.get("notes") or "", "card": bool(t.get("card")),
             "model": (targets[t["obj"]]["model"] if 0 <= (t.get("obj") or 0) < len(targets) else ""),
             "bot": t.get("owner") in BOTS, "state": task_state(t, today)} for t in srt]
    plan = _plan(key)   # link-1114
    for x in targets:
        x["plan_hint"] = _plan_hint(x, plan)
    for r, t in zip(rows, srt):
        r["on_day"] = bool((t.get("day_items") or {}).get(today.isoformat()))
        r["done_via"] = t.get("done_via")
    pol = None
    try:
        import birdseye as B
        p = ((B.get() or {}).get("polaris")) or None
        if p:
            pol = {k: p.get(k) for k in ("label", "actual", "target", "expected", "status")}
    except Exception:  # noqa: BLE001
        pol = None
    return {"week": key, "label": f"{mon:%b %-d} – {(mon + timedelta(days=6)):%b %-d}", "today": today.isoformat(),
            "day_n": max(0, min(7, (today - mon).days + 1)), "polaris": pol, "targets": targets, "days": days, "tasks": rows,
            "okrs": okr_titles(mon), "owners": list(PEOPLE) + list(BOTS), "plan": plan,   # link-1114
            "kpis": sorted(KPIS) + [f"model_setup:{m['id']}" for m in models_list() if m["id"] != "M1"],
            "models": models_list(), "unscheduled": sum(1 for t in tasks if not t.get("day") and not t.get("done")),   # tasked-1114
            "max_targets": MAX_TARGETS, "can_edit": person in PEOPLE, "person": person if person in PEOPLE else None}


# ------------------------------------------------------------------------------------------------ write
def _mutate(key: str, fn) -> dict:
    with open(WM.LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = WM.load()
        rec = d.setdefault("weeks", {}).setdefault(key, {"top3": [], "fix": ""})
        rec.setdefault("tasks", [])
        out = fn(rec)
        d["weeks"] = dict(sorted(d["weeks"].items())[-60:])
        WM._save(WM.FILE, d)
    WM._MEMO["data"] = None
    return out


def _owner(v) -> str:
    v = str(v or "").strip()
    for o in PEOPLE + BOTS:
        if v.lower() == o.lower():
            return o
    raise ValueError("owner must be Vincent, Elle or a bot (" + ", ".join(BOTS) + ")")


def _clean_target(x: dict, okrs: list[str]) -> dict:
    t = _txt(x.get("text"), 120)
    if not t:
        raise ValueError("give each target a name")
    okr = _txt(x.get("okr"), 160)
    if okr not in okrs:
        raise ValueError(f"target '{t}': pick the monthly OKR it moves (one of: {' | '.join(okrs) or 'none set on the Goals page'})")
    k = str(x.get("kpi") or "manual")
    if k not in KPIS and not re.fullmatch(r"model_setup:M\d+", k):
        raise ValueError("unknown KPI")
    tg = x.get("target")
    try:
        tg = float(tg) if tg not in (None, "") else None
    except (TypeError, ValueError):
        raise ValueError("target must be a number")
    man = x.get("manual")
    try:
        man = float(man) if man not in (None, "") else None
    except (TypeError, ValueError):
        man = None
    acc = x.get("accepted") if isinstance(x.get("accepted"), dict) else None   # warmap-week-1122: Vincent's Accept survives an edit
    return {"text": t, "owner": _txt(x.get("owner"), 40) or None, "done": bool(x.get("done")), "okr": okr, "kpi": k, "target": tg, "manual": man,
            "model": _model(x.get("model")),   # tasked-1114: "" = every model
            **({"accepted": {"by": str(acc.get("by") or "")[:40], "at": str(acc.get("at") or "")[:30]}} if acc else {})}


def _day(v, days: set) -> str:
    v = str(v or "").strip()
    if v and v not in days:
        raise ValueError("pick a day in this week, or no date")
    return v


def _drop_day_items(t: dict, why: str) -> list:
    """The task changed (day, time, owner, name, notes): its Daily Planner items go off and an open planner card is cancelled;
    day_lane adds the right one again on its next run. Returns the item ids (switched off after the store write)."""
    ids = [v.get("id") for v in (t.get("day_items") or {}).values() if isinstance(v, dict)]
    t["day_items"] = {}
    return [(i, t.get("owner"), why) for i in ids]


def _apply_drops(drops: list, today: date) -> None:
    if not drops:
        return
    try:
        DP = _dp()
        plans = DP._load(DP.PLANS, {}) or {}
        for iid, owner, why in drops:
            _item_off(DP, iid)
            b = _day_block(DP, owner, today.isoformat(), iid, plans) if owner in PEOPLE else None
            if b and b.get("card") and DP._card_states([b["card"]]).get(b["card"]) not in ("done", "cancelled"):
                DP._wp_status(b["card"], "cancelled", f"Week task changed on the Week Board ({why}).")
    except Exception:  # noqa: BLE001  the edit is saved either way; the next run cleans up
        pass


def save(person: str | None, body: dict, today: date | None = None) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle to change the Week Board")
    today = today or WM._today()
    op = str(body.get("op") or "")
    key = str(body.get("week") or "") or week_key(today)
    try:
        mon = date.fromisoformat(key)
    except ValueError:
        raise ValueError("bad week")
    if mon.weekday() != 0 or abs((mon - WM.monday(today)).days) > 7:
        raise ValueError("only this week or next week")
    days = {(mon + timedelta(days=n)).isoformat() for n in range(7)}

    if op == "targets":
        okrs = okr_titles(mon)
        items = [_clean_target(x, okrs) for x in (body.get("targets") or [])[:MAX_TARGETS] if isinstance(x, dict)]

        def f(rec):
            rec["top3"] = items
            rec["by"], rec["at"] = person, _iso()
            n = len(items)
            rec["tasks"] = [t for t in rec["tasks"] if (t.get("obj") or 0) < n]
            return {"ok": True, "week": key, "targets": len(items)}
        return _mutate(key, f)

    if op == "tick_target":
        idx = int(body.get("i") if body.get("i") is not None else -1)
        def f(rec):
            tops = rec.get("top3") or []
            if not 0 <= idx < len(tops):
                raise ValueError("target not found")
            tops[idx]["done"] = bool(body.get("done", True))
            tops[idx]["done_at"], tops[idx]["done_by"] = (_iso(), person) if tops[idx]["done"] else (None, None)
            return {"ok": True, "i": idx, "done": tops[idx]["done"]}
        return _mutate(key, f)

    if op == "add_target":
        okrs = okr_titles(mon)
        raw = dict(body)
        if not _txt(raw.get("okr"), 160):
            raw["okr"] = "Company / Personal Rock"
        if not _txt(raw.get("owner"), 40):
            raw["owner"] = person
        item = _clean_target(raw, okrs)
        def f(rec):
            tops = rec.setdefault("top3", [])
            if len(tops) >= MAX_TARGETS:
                raise ValueError(f"at most {MAX_TARGETS} Big Rocks a week: finish or remove one first")
            tops.append(item)
            rec["by"], rec["at"] = person, _iso()
            return {"ok": True, "i": len(tops) - 1, "targets": len(tops)}
        return _mutate(key, f)

    if op == "remove_target":
        idx = int(body.get("i") if body.get("i") is not None else -1)
        def f(rec):
            tops = rec.get("top3") or []
            if not 0 <= idx < len(tops):
                raise ValueError("target not found")
            tops.pop(idx)
            kept = []
            for t in rec.get("tasks") or []:
                o = t.get("obj")
                if o == idx:
                    continue
                if isinstance(o, int) and o > idx:
                    t["obj"] = o - 1
                kept.append(t)
            rec["tasks"] = kept
            rec["by"], rec["at"] = person, _iso()
            return {"ok": True, "targets": len(tops)}
        return _mutate(key, f)

    if op == "add":
        text = _txt(body.get("text"), 160)
        if not text:
            raise ValueError("give the task a title")
        day = _day(body.get("day"), days)   # tasked-1114: no date is allowed (set it later by tapping the task)
        tm = _hm(body.get("time"))
        notes = _notes(body.get("notes"))
        owner = _owner(body.get("owner") or person)
        obj = int(body.get("obj") if body.get("obj") is not None else -1)

        def f(rec):
            if not 0 <= obj < len(rec.get("top3") or []):
                raise ValueError("a task sits under one of this week's targets")
            if len(rec["tasks"]) >= MAX_TASKS:
                raise ValueError(f"{MAX_TASKS} tasks a week at most: finish or remove some first")
            t = {"id": uuid.uuid4().hex[:8], "obj": obj, "text": text, "owner": owner, "day": day, "time": tm, "notes": notes, "done": False,
                 "created_by": person, "at": _iso(), "wakes": 0}
            rec["tasks"].append(t)
            return {"ok": True, "id": t["id"]}
        return _mutate(key, f)

    tid = str(body.get("id") or "")

    def find(rec):
        t = next((t for t in rec["tasks"] if t.get("id") == tid), None)
        if not t:
            raise ValueError("task not found (refresh)")
        return t

    if op == "tick":
        def f(rec):
            t = find(rec)
            t["done"] = bool(body.get("done", True))
            t["done_at"], t["done_by"] = (_iso(), person) if t["done"] else (None, None)
            t["done_via"] = None
            t["reopened"] = None if t["done"] else today.isoformat()   # reopened here: today's ticked planner item no longer ticks it
            return {"ok": True}
        r = _mutate(key, f)
        if body.get("done", True):   # link-1114: today's Daily Planner item follows
            import threading
            threading.Thread(target=lambda: day_lane(today, only=tid, log=lambda *a: None), daemon=True).start()
        return r
    if op == "edit":   # tasked-1114: name, notes, date (or none), time, owner, target: any of them
        new = {}
        if body.get("text") is not None:
            new["text"] = _txt(body.get("text"), 160)
            if not new["text"]:
                raise ValueError("a task needs a name")
        if body.get("day") is not None:
            new["day"] = _day(body.get("day"), days)
        if body.get("time") is not None:
            new["time"] = _hm(body.get("time"))
        if body.get("notes") is not None:
            new["notes"] = _notes(body.get("notes"))
        if body.get("owner") is not None:
            new["owner"] = _owner(body["owner"])
        if body.get("obj") is not None:
            new["obj"] = int(body["obj"])

        def f(rec):
            t = find(rec)
            if "obj" in new and not 0 <= new["obj"] < len(rec.get("top3") or []):
                raise ValueError("pick one of this week's targets")
            changed = [k for k, v in new.items() if (t.get(k) or ("" if k != "obj" else 0)) != (v or ("" if k != "obj" else 0))]
            old_owner = t.get("owner")
            drops = _drop_day_items(t, ", ".join(changed)) if set(changed) & {"day", "time", "owner", "text", "notes"} else []
            for k in changed:
                t[k] = new[k]
            if old_owner in BOTS and set(changed) & {"day", "time", "owner", "notes", "text"} and not t.get("done"):
                t["woke_at"] = None   # the bot (or the new owner bot) is woken again on the task's day with what changed
                if "owner" in changed:
                    t["wakes"] = 0
            elif t.get("owner") in BOTS and "owner" in changed:
                t["woke_at"], t["wakes"] = None, 0
            return {"ok": True, "changed": changed, "drops": drops}
        r = _mutate(key, f)
        _apply_drops(r.pop("drops", []), today)
        return r
    if op == "remove":
        def f(rec):
            t = find(rec)
            rec["tasks"] = [x for x in rec["tasks"] if x.get("id") != tid]
            return {"ok": True, "items": [v.get("id") for v in (t.get("day_items") or {}).values()]}
        r = _mutate(key, f)
        for iid in r.pop("items", []):   # link-1114: a removed task leaves the Daily Planner too
            try:
                _item_off(_dp(), iid)
            except Exception:  # noqa: BLE001
                pass
        return r
    if op == "push":   # a late or today's bot task: one more wake now (at most MAX_WAKES)
        def f(rec):
            t = find(rec)
            if t.get("owner") not in BOTS or t.get("done"):
                raise ValueError("only an open bot task can be pushed")
            if int(t.get("wakes") or 0) >= MAX_WAKES:
                raise ValueError(f"woken {MAX_WAKES} times already: ask the COS or do it another way")
            t["woke_at"] = None   # the next run (or this one) wakes it again
            return {"ok": True}
        r = _mutate(key, f)
        run(today=today, only=tid)
        return r
    raise ValueError("unknown change")


# ------------------------------------------------------------------------------------------------ bot lane + person tasks for MITs
def _note(t: dict, target: str) -> str:
    """The wake note (the wake store keeps 200 characters). With notes: as much of them as fits, the full text is on the bot's card."""
    head = f"WEEKTASK {t['id']}: {_txt(t['text'], 90)}"
    tail = f" When done reply WEEKTASK_DONE {t['id']}"
    if t.get("notes"):
        room = 200 - len(head) - len(tail) - len(" Notes (all on your card): ")
        n = _txt(t["notes"], 400)
        mid = " Notes (all on your card): " + (n if len(n) <= room else n[:max(0, room - 1)] + "…") if room > 20 else " Notes: on your card."
    else:
        mid = f" (week target: {_txt(target, 200 - len(head) - len(tail) - 18)})."
    return (head + mid + tail)[:200]


def _card_body(t: dict, target: str) -> str:
    when = (t.get("day") or "") + (" " + t["time"] + " ICT" if t.get("time") else "")
    return (f"Week Board task for this week (week target: {target}).\nDue: {when or 'no date'}.\n\nNotes from {t.get('created_by') or 'Vincent'}:\n"
            f"{t.get('notes') or ''}\n\nWhen it is done, reply in your wake ack: WEEKTASK_DONE {t['id']}")[:7500]


def _due(t: dict, today: date, now_hm: str) -> bool:
    """tasked-1114: a dated task is due on its day (from its time, if it has one) or late; a task with no date is never due."""
    d = t.get("day") or ""
    if not d:
        return False
    if d < today.isoformat():
        return True
    return d == today.isoformat() and (not t.get("time") or t["time"] <= now_hm)


def acks_done(wake_items: dict | None = None) -> dict:
    """{task id: bot} for every WEEKTASK_DONE line in a bot's wake-ack note."""
    w = wake_items if wake_items is not None else (WM._load(STATE / "wake_items.json", {}) or {})
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    out = {}
    for it in items:
        if not isinstance(it, dict) or not str(it.get("key") or "").startswith("oneoff:weektask-"):
            continue
        for a in [it.get("last_ack") or {}] + list(it.get("acks") or []):
            for m in DONE_RE.finditer(str((a or {}).get("note") or "")):
                out[m.group(1).lower()] = str(it.get("bot") or "")
    return out


def run(dry: bool = False, today: date | None = None, only: str | None = None, wake=None, wake_items: dict | None = None, log=print,
        card_fn=None) -> dict:
    """Tick bot tasks a bot reported done; wake each open bot task due today or late that is not woken yet (capped)."""
    today = today or WM._today()
    if wake is None:
        import sensors_watch as SW
        wake = SW.oneoff
    if card_fn is None:
        try:
            import sensors_watch as SW
            card_fn = lambda owner, title, body, key: SW.card(owner, title, body, key, False)   # noqa: E731
        except Exception:  # noqa: BLE001
            card_fn = None
    done = acks_done(wake_items)
    key = WM.monday(today).isoformat()   # tasked-1114: the running week (week_key shows next week on a weekend; nothing is due there)
    out = {"week": key, "ticked": [], "woke": [], "skipped": 0, "cards": []}
    now_hm = datetime.now(WM.ICT).strftime("%H:%M") if today == WM._today() else "24:00"
    cards = []

    def f(rec):
        tops = rec.get("top3") or []
        n = 0
        for t in rec["tasks"]:
            if t.get("owner") not in BOTS:
                continue
            if not t.get("done") and done.get(str(t.get("id")).lower()) == t["owner"]:
                t.update(done=True, done_at=_iso(), done_by=t["owner"])
                out["ticked"].append(t["id"])
                continue
            if (t.get("done") or t.get("woke_at") or not _due(t, today, now_hm) or (only and t["id"] != only)
                    or int(t.get("wakes") or 0) >= MAX_WAKES):
                continue
            if n >= WAKES_PER_RUN:
                out["skipped"] += 1
                continue
            tgt = (tops[t["obj"]] if 0 <= (t.get("obj") or 0) < len(tops) else {}).get("text") or ""
            k = f"weektask-{t['id']}-{int(t.get('wakes') or 0) + 1}"
            if not dry:
                added = wake(k, t["owner"], "week task", "", _note(t, tgt), False)
                if added:   # False = that wake key exists already (woken before): never a second count
                    t["wakes"] = int(t.get("wakes") or 0) + 1
                    if t.get("notes"):   # tasked-1114: the full notes go on a card in the bot's name (made after the store write)
                        cards.append((t["id"], t["owner"], _txt("Week task: " + t["text"], 150), _card_body(t, tgt), k))
                t["woke_at"] = _iso()
            out["woke"].append({"id": t["id"], "bot": t["owner"], "key": k})
            n += 1
        return out
    if dry:
        rec = json.loads(json.dumps(((WM.load().get("weeks") or {}).get(key)) or {"top3": [], "tasks": []}))
        rec.setdefault("tasks", [])
        f(rec)
        return out
    _mutate(key, f)
    made = {}
    for tid, bot, title, body, k in cards:
        try:
            cid = card_fn(bot, title, body, k) if card_fn else None
        except Exception as exc:  # noqa: BLE001  the wake already went out; its note says the notes are on the card
            out.setdefault("card_errors", []).append(f"{tid}: {type(exc).__name__}")
            cid = None
        if cid:
            made[tid] = cid
            out["cards"].append({"id": tid, "card": cid})
    if made:
        def g(rec):
            for t in rec.get("tasks") or []:
                if t.get("id") in made:
                    t["card"] = made[t["id"]]
            return True
        _mutate(key, g)
    if wake_items is None:   # link-1114: the person lane (live runs only; the bot-lane tests pass their own wake_items)
        try:
            out["day"] = day_lane(today, only=only, log=log)
        except Exception as exc:  # noqa: BLE001  the bot lane never waits on the planner
            out["day_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return out


def person_tasks(person: str, day: str) -> list[dict]:
    """Open tasks of this person due on `day` or earlier in that week (late first), for the MIT picker."""
    try:
        dd = date.fromisoformat(day)
        d = WM.load()
        key = week_key(dd, d)
        rec = (d.get("weeks") or {}).get(key) or {}
    except Exception:  # noqa: BLE001
        return []
    tops = rec.get("top3") or []
    rows = [t for t in rec.get("tasks") or [] if isinstance(t, dict) and t.get("owner") == person and not t.get("done")
            and (t.get("day") or "9") <= day]
    rows.sort(key=lambda t: t.get("day") or "")
    out = [{"text": t["text"], "target": (tops[t["obj"]] if 0 <= (t.get("obj") or 0) < len(tops) else {}).get("text") or "",
            "late": (t.get("day") or "") < day, "id": t["id"]} for t in rows]
    all_tasks = [t for t in rec.get("tasks") or [] if isinstance(t, dict)]
    for i, top in enumerate(tops):
        if top.get("done"):
            continue
        has_sub = any(t.get("obj") == i for t in all_tasks)
        if has_sub:
            continue
        own = str(top.get("owner") or "")
        parts = [p.strip().lower() for p in own.replace("/", "+").replace(",", "+").split("+") if p.strip()]
        if person.lower() in parts or own.strip().lower() == person.lower():
            out.append({"text": str(top.get("text") or ""), "target": "", "late": False, "id": f"rock:{i}"})
    return out


# ------------------------------------------------------------------------------------------------ link-1114: Daily Planner + OKR plan
_PLAN_MEMO = {"mt": None, "data": None}


def _plan(key: str) -> dict:
    """The OKR/KPI board's numbers for this week (goals_board snapshot, written hourly by its own timer; read only, no rebuild here)
    plus the COS plan note for the week."""
    try:
        import goals_board as GBd
        mt = GBd.BOARD_SNAP.stat().st_mtime
        if _PLAN_MEMO["mt"] != mt:
            _PLAN_MEMO["data"] = (json.loads(GBd.BOARD_SNAP.read_text(encoding="utf-8")).get("data")) or {}
            _PLAN_MEMO["mt"] = mt
        c = _PLAN_MEMO["data"] or {}
    except Exception:  # noqa: BLE001  no snapshot = no plan row, never a made-up one
        return {"rows": [], "note": ""}
    wk = next((w for w in c.get("weeks") or [] if w.get("start") == key), {}) or {}
    rows = []
    for g in c.get("groups") or []:
        for r in g.get("rows") or []:
            cell = next((x for x in r.get("cells") or [] if x.get("week") == key), None)
            if cell and cell.get("target") is not None:
                rows.append({"metric": r.get("metric"), "label": r.get("label"), "target": cell.get("target"), "actual": cell.get("actual"),
                             "status": cell.get("status"), "from": cell.get("target_from")})
    return {"rows": rows[:8], "note": _txt(wk.get("plan_note"), 400)}


def _plan_hint(t: dict, plan: dict) -> dict | None:
    if t.get("kpi") != "reels_posted":
        return None
    r = next((x for x in plan.get("rows") or [] if x.get("metric") == "reels_per_day"), None)
    if not r:
        return None
    wk = round(float(r["target"]) * 7)
    tg = t.get("target")
    return {"text": f"OKR plan: {r['target']:g} Reels a day = {wk} this week", "differs": tg is not None and abs(float(tg) - wk) >= 1, "plan": wk}


def _dp():
    import day_planner as DP
    return DP


def _day_title(t: dict) -> str:
    return _txt(str(t.get("text") or ""), 160)   # plain-1121: the task's own words; "Week task:" was a label, not an action


def _day_block(DP, person: str, day: str, iid: str, plans: dict | None = None) -> dict | None:
    plans = plans if plans is not None else (DP._load(DP.PLANS, {}) or {})
    for b in ((plans.get("days") or {}).get(day) or {}).get(person) or []:
        if b.get("item") == iid or iid in (b.get("items") or []):
            return b
    return None


def _day_done(DP, person: str, day: str, b: dict, checkins: dict) -> bool:
    if ((((checkins.get(day) or {}).get(person) or {}).get("blocks") or {}).get(b.get("id"))):
        return True
    return bool(b.get("card")) and DP._card_states([b["card"]]).get(b["card"]) == "done"


def _item_off(DP, iid: str) -> None:
    with DP._PlanLock():
        d = DP._load(DP.ITEMS, {}) or {}
        hit = False
        for r in d.get("items") or []:
            if r.get("id") == iid and not r.get("off"):
                r["off"], hit = True, True
        if hit:
            DP._save(DP.ITEMS, d)


def day_lane(today: date, only: str | None = None, dry: bool = False, log=print) -> dict:
    """Person tasks <-> Daily Planner. An open task due today or late gets a day item for today (carried each day while open);
    a tick of that item (Daily Planner, Self) ticks the task; a task ticked on the board ticks today's item card."""
    DP = _dp()
    key = WM.monday(today).isoformat()
    ds = today.isoformat()
    out = {"added": [], "ticked": [], "closed_cards": [], "off": []}
    plans = DP._load(DP.PLANS, {}) or {}
    checkins = DP._load(DP.CHECKINS, {}) or {}
    adds, offs, cards = [], [], []

    def f(rec):
        for t in rec.get("tasks") or []:
            if t.get("owner") not in PEOPLE or (only and t.get("id") != only):
                continue
            items = t.setdefault("day_items", {})
            iid = items.get(ds)
            if iid and iid.get("title") != _day_title(t):   # renamed: drop the old item, a new one is added below
                offs.append(iid["id"])
                items.pop(ds, None)
                iid = None
            b = _day_block(DP, t["owner"], ds, iid["id"], plans) if iid else None
            if not t.get("done"):
                if b and t.get("reopened") != ds and _day_done(DP, t["owner"], ds, b, checkins):
                    t.update(done=True, done_at=_iso(), done_by=t["owner"], done_via="Daily Planner")
                    out["ticked"].append(t["id"])
                    continue
                if not iid and (t.get("day") or "9") <= ds:
                    adds.append(t)
            elif b and b.get("card") and not _day_done(DP, t["owner"], ds, b, checkins) and t.get("done_via") != "Daily Planner":
                cards.append((b["card"], t))
        return out

    if dry:
        rec = json.loads(json.dumps(((WM.load().get("weeks") or {}).get(key)) or {"tasks": []}))
        f(rec)
        out["added"] = [t["id"] for t in adds]
        return out
    _mutate(key, f)
    for iid in offs:
        _item_off(DP, iid)
        out["off"].append(iid)
    made = {}
    for t in adds:
        late = (t.get("day") or "") < ds
        nl = [x[:160] for x in (t.get("notes") or "").split("\n") if x.strip()][:6]   # tasked-1114: notes ride along; time = its slot
        it = DP.add_item(t["owner"], today, _day_title(t), minutes=15, rank=1.5,
                         done_means="it is ticked here or on the Week Board", link="myday",
                         at=(t.get("time") if not late else None), extra=(["Notes: " + nl[0]] + nl[1:]) if nl else None,
                         note=f"weektask:{t['id']}" + (" (late, carried)" if late else ""), by="Week Board")
        made[t["id"]] = {"id": it["id"], "title": it["title"]}
        out["added"].append(t["id"])
    if made:
        def g(rec):
            for t in rec.get("tasks") or []:
                if t.get("id") in made:
                    t.setdefault("day_items", {})[ds] = made[t["id"]]
            return True
        _mutate(key, g)
    for card, t in cards:
        DP._wp_status(card, "done", f"Ticked done by {t.get('done_by') or t.get('owner')} on the Week Board.")
        out["closed_cards"].append(t["id"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "run"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--person")
    a = ap.parse_args()
    print(json.dumps(view(a.person) if a.cmd == "show" else run(dry=a.dry), indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
