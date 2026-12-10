"""back_plan (loop-1110 Phase 3): the goal worked back to "today this stage needs X", and the gap handed out as tasks.

Vincent 2026-11-10: "if we set okrs i want the team of bots and hole.fm deterministic about reaching the goals, like it do
everything it can without me". The audit that day: the system named its bottleneck but only wrote advice in a report. This
closes the return arrow of the loop.

It adds NO second home for a number: every figure is read from core/week_scorecard (the week's rows) and core/morning_report
(the month and the views need). For each stage, upstream first, it writes: have / need / gap / today's number / owner.
Then, for a stage that is behind and whose work a bot can do, ONE one-off a day to that bot with the number and the date
("backplan-<stage>-<ICT date>"). A stage only a person can move (creators: Vincent, by his own rule of 2026-11-10; approvals:
Elle) gets no bot task for the person's part; for creators the Strategist is asked once a week to prepare the shortlist so
Vincent adds them in one go. A number that cannot be read makes the stage "unknown", never "fine". Spends nothing.
Output: state/back_plan.json (also the Morning Report's "moves"). Off: {"on": false} in that file. Run: python -m core.back_plan [--dry]"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("BP_STORE") or ROOT / "state" / "back_plan.json")
ICT = timezone(timedelta(hours=7))
SUPPLY_WEEKS = 2.0        # R-SUPPLY: under 2 weeks of sources is behind
SOURCES_PER_WEEK = 14     # R-SUPPLY: a Production cluster needs 14 a week
CREATORS_TARGET = 10      # week scorecard: 10 working creators per Production cluster
ADD = None                # test hook


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _days_left(week_end_iso: str, now: datetime) -> int:
    try:
        end = datetime.fromisoformat(str(week_end_iso).replace("Z", "+00:00"))
        return max(1, math.ceil((end - now).total_seconds() / 86400))
    except (TypeError, ValueError):
        return 1


def _lowest(detail: str) -> tuple[str, float] | None:
    """'C1 4.8 · C2 1.9 · C5 1.1' -> ('C5', 1.1)"""
    pairs = re.findall(r"\b([A-Z]{1,3}\d{1,3})\s+(\d+(?:\.\d+)?)", str(detail or ""))
    return min(((k, float(v)) for k, v in pairs), key=lambda x: x[1]) if pairs else None


LINK_DB = "file:" + str(ROOT / "linkpage" / "state" / "analytics.sqlite") + "?mode=ro"


def link_week(now: datetime, uri: str | None = None) -> dict | None:
    """loop-1110 Phase 4. Profile visits and the Instagram US share are not measured today (the Pixel is on Elle's hold, Instagram
    gives no country split under 100 engagements). What IS measured after a view is the bridge link page: visits, taps to the
    paid page, and the visitor's country, per day. Last 7 days, all accounts. None when the file cannot be read."""
    import sqlite3
    try:
        db = sqlite3.connect(uri or LINK_DB, uri=True, timeout=5)
        try:
            since = (now.astimezone(ICT).date() - timedelta(days=7)).isoformat()
            v, c = db.execute("select coalesce(sum(visits),0), coalesce(sum(clicks),0) from daily_counts where day >= ?", (since,)).fetchone()
            us = db.execute("select coalesce(sum(visits),0) from daily_counts where day >= ? and upper(country) = 'US'", (since,)).fetchone()[0]
        finally:
            db.close()
        return {"visits": int(v), "clicks": int(c), "us_visits": int(us), "days": 7}
    except Exception:  # noqa: BLE001
        return None


def rows(sc: dict, mr: dict, now: datetime, link: dict | None = None) -> list[dict]:
    """The chain, upstream first. sc = week_scorecard result, mr = morning_report result. Pure: no reads, no writes."""
    card = {x.get("key"): x for x in (sc or {}).get("scorecard") or []}
    kpi = {x.get("key"): x for x in (mr or {}).get("all_kpis") or []}
    days = _days_left(((sc or {}).get("week") or {}).get("end"), now)
    out = []

    def row(stage, label, have, need, today, owner, bot, text, unit=""):
        known = have is not None and need is not None
        gap = (need - have) if known else None
        status = "unknown" if have is None else ("measured, no target yet" if need is None else ("behind" if gap > 0 else "on pace"))
        out.append({"stage": stage, "label": label, "have": have, "need": need, "gap": gap, "today": today, "unit": unit, "owner": owner, "bot": bot,
                    "status": status, "text": text})

    h = card.get("handles") or {}
    low = _lowest(h.get("detail"))
    have = h.get("value")
    cl = low[0] if low else "the thinnest cluster"
    row("creators", f"Working creators in {cl}", have, CREATORS_TARGET if have is not None else None, None, "Vincent", "strategist",
        f"{cl} has {have} of {CREATORS_TARGET} working creators. Only Vincent adds creators, so you cannot put them on the Sourcing page yourself. Send Vincent ONE card this week titled 'Add these creators for {cl}' that lists {max(0, CREATORS_TARGET - (have or 0))} handles, each with its Instagram link and one line on why it fits, so he adds them in one go.")
    s = card.get("supply") or {}
    low = _lowest(s.get("detail"))
    wk = s.get("value")
    cl = low[0] if low else "the thinnest cluster"
    miss = math.ceil((SUPPLY_WEEKS - wk) * SOURCES_PER_WEEK) if isinstance(wk, (int, float)) and wk < SUPPLY_WEEKS else 0
    row("sources", f"Weeks of sources in {cl}", wk, SUPPLY_WEEKS if wk is not None else None, miss or None, "Strategist", "strategist",
        f"{cl} has {wk} weeks of sources, {SUPPLY_WEEKS:g} needed. Today: get {miss} more usable sources for {cl} to the Analyst.", "weeks")
    r = card.get("reels") or {}
    m = re.search(r"(\d+)\s+of\s+(\d+)", str(r.get("value_label") or ""))
    made, due = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    per_day = math.ceil((due - made) / days) if m and due > made else 0
    row("reels_made", "Reels made this week", made, due, per_day or None, "Producer", "producer",
        f"Reels made: {made} of {due} due this week, {days} day(s) left. Today's number: finish {per_day} Reel(s) (start with the ones the to-do says can start).")
    p = kpi.get("prod_posted") or {}
    row("reels_posted", "Production Reels posted this week", p.get("value"), p.get("target"), None, "server (poster)", None,
        "Posting follows the Reels made and approved; no separate task.")
    a = card.get("approvals") or {}
    m = re.search(r"(\d+)\s+of\s+(\d+)", str(a.get("value_label") or ""))
    row("approvals", "Approvals inside 24 h", int(m.group(1)) if m else None, int(m.group(2)) if m else None, None, "Elle", None,
        "Elle's step: Rosie nudges her; unanswered remakes skip by default after 24 h.")
    v = kpi.get("views_per_reel") or {}
    row("views", "Views per Reel (median, 30 days)", v.get("value"), v.get("target"), None, "Strategist", None,
        "Odds, not work: moved by better sources and Tests (the tracker already pushes the Strategist when it is red).")
    lk = link or {}
    vis, clk, usv = lk.get("visits"), lk.get("clicks"), lk.get("us_visits")
    row("link_visits", "Bridge link visits, 7 days", vis, None, None, "measured", None,
        (f"{vis} visits to the bridge link in 7 days, {usv} from the US ({round(100 * usv / vis)}%)." if vis else
         "No visit to the bridge link in 7 days." if vis == 0 else "The link page numbers cannot be read."))
    row("link_taps", "Taps from the bridge link to the paid page, 7 days", clk, None, None, "measured", None,
        (f"{clk} taps from {vis} visits ({round(100 * clk / vis)}%)." if vis else "No taps in 7 days." if clk == 0 else "The link page numbers cannot be read."))
    g = ((mr or {}).get("goal") or {}).get("month") or {}
    row("net", "NET this month", g.get("actual"), g.get("expected"), None, "outcome", None, f"Month target {g.get('target')}; expected by today {g.get('expected')}.", "$")
    return out


def tasks(rws: list[dict], store: dict, now: datetime) -> list[dict]:
    """One one-off per behind stage per ICT day for the bot that can do the work (creators: once per ISO week)."""
    day = now.astimezone(ICT).date()
    week = "%d-W%02d" % day.isocalendar()[:2]
    sent = store.get("sent") or {}
    out = []
    for r in rws:
        if r["status"] != "behind" or not r.get("bot"):
            continue
        if r["stage"] != "creators" and not r.get("today"):
            continue
        stamp = week if r["stage"] == "creators" else day.isoformat()
        if sent.get(r["stage"]) == stamp:
            continue
        out.append({"key": f"backplan-{r['stage']}-{stamp}", "bot": r["bot"], "ref": r["stage"], "account": "Back-plan (the goal worked back to today)",
                    "note": ("BACK-PLAN " + r["text"])[:200], "added_at": _iso(now), "by": "back_plan (loop-1110 Phase 3)", "done": False, "_stage": r["stage"], "_stamp": stamp})
    return out


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    try:
        store = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        store = {}
    if store.get("on") is False:
        return {"on": False}
    import morning_report as MR
    import week_scorecard as WS
    sc = WS.cached() if hasattr(WS, "cached") else WS.build()
    mr = MR.cached("Vincent")
    rws = rows(sc, mr, now, link_week(now))
    try:   # models-1111: with 2+ models, each model's own work (setup, first Tests, sources per cluster) joins the chain
        import model_board as MB
        _mb = MB.build(now, back=store)
        rws = rws + (MB.rows(_mb) if _mb.get("many") else [])
    except Exception:  # noqa: BLE001
        _mb = None
    todo = tasks(rws, store, now)
    behind = [r for r in rws if r["status"] == "behind"]
    out = {"v": 1, "at": _iso(now), "on": True, "rows": rws,
           "moves": [{"text": r["text"], "kind": "Back-plan", "stage": r["stage"], "owner": r["owner"]} for r in behind if r["stage"] not in ("net", "views", "reels_posted")][:3],
           "sent": dict(store.get("sent") or {}), "tasks": [t["key"] for t in todo]}
    if _mb is not None:
        out["models_board_at"] = _mb.get("at")
        out["moves"] += [{"text": r["text"], "kind": "Back-plan", "stage": r["stage"], "owner": r["owner"], "model": r.get("model")} for r in rws if r.get("model")][:6]
    try:   # loop-1110 Phase 4: the steps after a view, per account (core/account_funnel); unreadable = said so, never 0
        import account_funnel as AF
        out["accounts"] = AF.build(now)
    except Exception as exc:  # noqa: BLE001
        out["accounts"] = {"ok": False, "error": str(exc)[:160], "accounts": []}
    try:   # models-1111 Phase 3: per model, the offer in force and the one layer to work on (core/offer_read)
        import offer_read as OR
        net = next((r for r in rws if r["stage"] == "net"), {})
        out["offers"] = OR.build(now, funnel=out["accounts"] if out["accounts"].get("ok") else None,
                                 net_on_pace=(net.get("status") == "on pace") if net.get("status") in ("on pace", "behind") else None)
    except Exception as exc:  # noqa: BLE001
        out["offers"] = {"ok": False, "error": str(exc)[:160], "models": []}
    try:   # lanes-1111: every report number per model, stored here so no page computes it inside a request
        import model_kpis as MK
        out["model_kpis"] = MK.build(now, files={"back_plan.json": out}, board=_mb)
    except Exception as exc:  # noqa: BLE001
        out["model_kpis"] = {"ok": False, "error": str(exc)[:160], "at": None}
    if dry:
        return out
    for t in todo:
        out["sent"][t.pop("_stage")] = t.pop("_stamp")
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(out), encoding="utf-8")   # the record first: a crash costs one task, never a flood
    os.replace(tmp, STORE)
    add = ADD
    if todo and add is None:
        import review_queue as RQ
        add = RQ._oneoff_add
    for t in todo:
        try:
            add(t)
        except Exception:  # noqa: BLE001
            pass
    try:   # goal-loop-1111: ONE order on the Tightest step, judged on the record, with a ladder (core/goal_loop.py)
        import goal_loop as GL
        out["goal_loop"] = GL.run((mr or {}).get("birdseye"), (mr or {}).get("at"), out.get("sent") or {}, now)
    except Exception as exc:  # noqa: BLE001  the back-plan tick never fails because of the loop
        out["goal_loop"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:   # loop-1110 Phase 5: changes whose read date has come are judged against their baseline (core/change_log)
        import change_log as CL
        out["judged"] = [c.get("key") for c in CL.judge(now)]
    except Exception:  # noqa: BLE001
        pass
    return out


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
    r = run(dry="--dry" in sys.argv)
    print(json.dumps({"at": r.get("at"), "tasks": r.get("tasks"), "rows": [{k: x[k] for k in ("stage", "have", "need", "today", "status", "owner")} for x in r.get("rows", [])]}, indent=1))
