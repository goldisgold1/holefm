"""v226 (task_v226 items 9 + 13; Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops").
Weekly productivity loop, read back end to end, and the Engine dashboard "self" / "company" rows.

Chain (one row per link, each with its trigger, evidence and status):
  monthly OKR (goals.json okrs[month])  ->  weekly targets (goals.weekly_push, Monday 07:00 New York, read_sync)
  ->  Friday plan (Chief of Staff, Friday 15:00 New York)  ->  task board (this week's Weekly-work cards)
  ->  Monday report (Chief of Staff, Monday 09:00 New York)  ->  monthly review (Chief of Staff, 25th-27th).
The three Chief of Staff rituals had no server trigger and no record (skill text only), so `cards` opens one Weekly-work card
per ritual for the Chief of Staff at its time; the card done = the ritual ran. Nothing here edits OKRs, rules or targets.
Self row: Vincent's Self workspace, read only (node /opt/hole-mcp/skills-tools/self_stats_ro.mjs, query_only).
week(): one record per week (latest numbers win) in state/weekly_loop.json, so the Engine shows one iteration a week even
when dot's Monday digest misses a read.
CLI: python core/weekly_loop.py chain | self | week | cards | tick [--dry]   (reels-weekly-loop.timer, 15 min: tick = cards + week)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("WL_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("WL_STATE_DIR") or ROOT / "state")
STORE = STATE / "weekly_loop.json"
NY, ICT = ZoneInfo("America/New_York"), ZoneInfo("Asia/Bangkok")
SELF_READER = "/opt/hole-mcp/skills-tools/self_stats_ro.mjs"
OWNER = 'Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops" (task_v226)'
OPEN = ("planned", "in_progress", "blocked", "waiting")
RITUALS = {
    "friday_plan": {"label": "Friday plan", "owner": "chief", "when": "Friday 15:00 New York",
                    "title": "Friday planning: write next week's plan (week of {key})",
                    "details": ("Chief of Staff ritual (skill grok-chief-of-staff, Friday planning). Read marketing_test_next_steps,"
                                " marketing_portfolio, bridge_live_summary, marketing_autopilot and marketing_desire_pos. Write next"
                                " week's plan on the board: each Test's next move and owner bot, the Reel jobs it needs (inside the day"
                                " limits), posting days, Elle's checklist items, the Strategist's Parent check line, and the decisions"
                                " due from Vincent. Weekly targets come from the monthly OKR (marketing_goals); never type them."
                                " Close this card done with the plan summary as done_evidence: that is the record of the Friday plan.")},
    "monday_report": {"label": "Monday report", "owner": "chief", "when": "Monday 09:00 New York",
                      "title": "Monday report: last week vs targets (week of {key})",
                      "details": ("Chief of Staff ritual (skill grok-chief-of-staff, Weekly report). Read holefm_weekly_overview,"
                                  " bridge_weekly_report, marketing_portfolio, marketing_goals (weekly targets vs actuals) and the"
                                  " Analyst's money summary. One page: proof ladder per account, money this week, what's blocked, this"
                                  " week's 3 priorities. Close this card done with the report as done_evidence: that is the record of"
                                  " the Monday report.")},
    "monthly_review": {"label": "Monthly review", "owner": "chief", "when": "25th-27th of the month, New York",
                       "title": "Monthly review {key}: NET vs $20K, rules, lessons, next month's OKR",
                       "details": ("Chief of Staff ritual (skill grok-chief-of-staff, Monthly review), between the 25th and the 27th."
                                   " With the Analyst's month numbers: NET against the $20K goal, the proof ladder per account, what each"
                                   " rule did (marketing_autopilot actions), the lessons, the parent checks (KEEP / REPAIR / REVIEW), and"
                                   " at most 3 proposals to Vincent (marketing_autopilot_raise). Check next month's OKR exists"
                                   " (marketing_okr_month_create is Vincent's call). Close this card done with the review as"
                                   " done_evidence: that is the record of the monthly review.")},
}


def _now(now=None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _at(d: date, hour: int) -> datetime:
    return datetime(d.year, d.month, d.day, hour, 0, tzinfo=NY)


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(data: dict) -> None:
    tmp = STORE.with_name(".weekly_loop.json.tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    ref = STATE / "market_desire.json"
    try:
        st = os.stat(ref if ref.exists() else STATE)
        os.chmod(tmp, 0o664)
        if os.geteuid() == 0:
            os.chown(tmp, st.st_uid, st.st_gid)
    except OSError:
        pass
    tmp.replace(STORE)


def _board() -> list:
    import work_planning as WP
    return WP.view(include_all=True).get("all_tasks") or []


def _ritual_keys(now=None) -> dict:
    """{ritual: (key, due_at_utc)} for the ritual instance that counts now."""
    n = _now(now).astimezone(NY)
    mon = _monday(n.date())
    out = {"friday_plan": (f"friday_plan:{mon.isoformat()}", _at(mon - timedelta(days=3), 15)),   # last Friday planned this week
           "monday_report": (f"monday_report:{mon.isoformat()}", _at(mon, 9))}
    if _at(mon + timedelta(days=4), 15) <= n:                     # from Friday 15:00 the plan for NEXT week is due
        out["friday_plan"] = (f"friday_plan:{(mon + timedelta(days=7)).isoformat()}", _at(mon + timedelta(days=4), 15))
    month = n.strftime("%Y-%m") if n.day >= 25 else (n.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    y, m = map(int, month.split("-"))
    out["monthly_review"] = (f"monthly_review:{month}", _at(date(y, m, 25), 0))
    return {k: (key, due.astimezone(timezone.utc)) for k, (key, due) in out.items()}


def chain(now=None, board=None) -> dict:
    """The six links with trigger, evidence and status: ok / waiting (not due yet) / due (card open) / missing."""
    n = _now(now)
    ny = n.astimezone(NY)
    mon = _monday(n.astimezone(ICT).date())
    st = _load(STORE, {})
    cards = st.get("cards") or {}
    board = _board() if board is None else board
    by_id = {t.get("id"): t for t in board}
    links = []
    okrs = _load(ROOT / "state" / "goals.json", {}).get("okrs") or {}
    month = ny.strftime("%Y-%m")
    nxt = (ny.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    cur_ok, nxt_ok, need_next = bool((okrs.get(month) or {}).get("objectives")), bool((okrs.get(nxt) or {}).get("objectives")), ny.day >= 25
    links.append({"id": "monthly_okr", "label": "Monthly OKR", "trigger": "Vincent / Chief of Staff (marketing_okr_month_create)",
                  "status": "ok" if cur_ok and (nxt_ok or not need_next) else ("due" if cur_ok else "missing"),
                  "evidence": f"{month}: {len((okrs.get(month) or {}).get('objectives') or [])} objective(s); {nxt}: "
                              f"{len((okrs.get(nxt) or {}).get('objectives') or [])}" + (" (needed from the 25th)" if need_next and not nxt_ok else "")})
    wk = _monday(ny.date()).isoformat()
    pushed = _load(ROOT / "state" / "goals_cache.json", {}).get("pushed_week")
    links.append({"id": "weekly_targets", "label": "Weekly targets", "trigger": "goals.weekly_push, Monday 07:00 New York (reels-read-sync)",
                  "status": "ok" if pushed == wk else ("waiting" if ny.weekday() == 0 and ny.hour < 8 else "missing"),
                  "evidence": f"pushed week {pushed or 'never'} (this week {wk}); targets = monthly KR x 7 / days in month"})

    def ritual(rid):
        key, due = _ritual_keys(n)[rid]
        c = cards.get(key) or {}
        t = by_id.get(c.get("task_id")) if c else None
        if t and t.get("status") == "done":
            s, ev = "ok", f"card {t['id']} done {str(t.get('updated_at'))[:16]}"
        elif t and t.get("status") == "cancelled":
            s, ev = "missing", f"card {t['id']} cancelled"
        elif t:
            s, ev = "due", f"card {t['id']} {t.get('status')} (owner {t.get('owner')})"
        elif n < due:
            s, ev = "waiting", "not due yet"
        else:
            s, ev = "missing", "no record (the weekly-loop timer opens its card at its time)"
        r = RITUALS[rid]
        return {"id": rid, "label": r["label"], "trigger": f"{r['when']} -> Weekly-work card for the Chief of Staff", "status": s,
                "evidence": ev, "key": key, "due_at": due.isoformat(timespec="minutes")}
    links.append(ritual("friday_plan"))
    end = mon + timedelta(days=6)
    this_week = [t for t in board if t.get("scheduled_date") and mon.isoformat() <= str(t["scheduled_date"])[:10] <= end.isoformat()]
    done = sum(1 for t in this_week if t.get("status") == "done")
    links.append({"id": "task_board", "label": "Task board", "trigger": "Weekly work (marketing_weekly_tasks)",
                  "status": "ok" if this_week else "missing",
                  "evidence": f"week {mon.isoformat()}: {len(this_week)} cards, {done} done, "
                              f"{sum(1 for t in this_week if t.get('status') in OPEN)} open"})
    links.append(ritual("monday_report"))
    links.append(ritual("monthly_review"))
    okn = sum(1 for x in links if x["status"] in ("ok", "waiting"))
    return {"week_of": mon.isoformat(), "links": links, "ok": okn, "total": len(links),
            "status": "ok" if okn == len(links) else ("needs fix" if any(x["status"] == "missing" for x in links) else "needs decision"),
            "checked_at": n.isoformat(timespec="seconds")}


def self_stats(timeout: int = 30) -> dict | None:
    """Vincent's Self loop numbers for the last week (read only, query_only sqlite)."""
    rel = os.path.realpath("/opt/hole-mcp/current")
    try:
        r = subprocess.run(["node", SELF_READER, rel], capture_output=True, text=True, timeout=timeout)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def rows(now=None, sl=None, ch=None) -> dict:
    """Engine dashboard rows (same fields as dot's digest rows) + the chain on the company row."""
    sl = self_stats() if sl is None else sl
    ch = chain(now) if ch is None else ch
    out = {}
    if sl:
        r, iv = sl.get("resistance") or {}, sl.get("identity_votes") or {}
        out["self"] = {"metric_label": "resistance overcome %", "metric": round(100 * r.get("overcome", 0) / r["total"]) if r.get("total") else None,
                       "sample": r.get("total"), "status": "learning" if r.get("total") or iv.get("logged") else "needs data",
                       "note": (f"identity votes {iv.get('completion_rate')}% ({iv.get('logged')} logged); "
                                f"personal tasks done {sl.get('personal_tasks_done')}; peak resistance hour {r.get('peak_hour')}")}
    else:
        out["self"] = {"metric_label": "resistance overcome %", "metric": None, "status": "needs data", "note": "Self workspace not readable"}
    c = (sl or {}).get("company_tasks") or {}
    bad = [f"{x['label']}: {x['status']}" for x in ch["links"] if x["status"] not in ("ok", "waiting")]
    out["company"] = {"metric_label": "Company tasks on time %", "metric": c.get("on_time_rate"), "sample": c.get("done"),
                      "pending_decisions": (c.get("late_open") or 0) + len(bad),
                      "status": "needs fix" if any(x["status"] == "missing" for x in ch["links"]) else
                                ("needs decision" if bad or c.get("late_open") else ("learning" if c.get("done") else "needs data")),
                      "note": f"weekly loop {ch['ok']}/{ch['total']} links" + (f" ({'; '.join(bad)})" if bad else " ok")
                              + f"; {c.get('late_open') or 0} late open Company tasks",
                      "chain": [{k: x.get(k) for k in ("id", "label", "status", "evidence", "trigger")} for x in ch["links"]]}
    return out


def week(now=None, save=True, sl=None, ch=None) -> dict:
    """Record this week's self / company rows (latest numbers win); returns {rows, chain, history}."""
    n = _now(now)
    ch = chain(n) if ch is None else ch
    rw = rows(n, sl=sl, ch=ch)
    st = _load(STORE, {})
    weeks = st.setdefault("weeks", {})
    weeks[ch["week_of"]] = {"at": n.isoformat(timespec="seconds"),
                            **{k: {kk: vv for kk, vv in v.items() if kk != "chain"} for k, v in rw.items()}}
    st["latest"] = {"at": n.isoformat(timespec="seconds"), "week_of": ch["week_of"], "rows": rw}
    for k in sorted(weeks)[:-26]:
        weeks.pop(k)
    if save:
        _save(st)
    hist = {a: [{"week_of": k, "metric": (weeks[k].get(a) or {}).get("metric"), "status": (weeks[k].get(a) or {}).get("status")}
                for k in sorted(weeks)] for a in ("self", "company")}
    return {"rows": rw, "chain": ch, "history": hist}


def latest() -> dict:
    """Cheap read for /api/loop-status: the last recorded rows (with the chain) and the per-week history, from the store only."""
    st = _load(STORE, {})
    weeks = st.get("weeks") or {}
    hist = {a: [{"week_of": k, "metric": (weeks[k].get(a) or {}).get("metric"), "status": (weeks[k].get(a) or {}).get("status")}
                for k in sorted(weeks)] for a in ("self", "company")}
    lt = st.get("latest") or {}
    return {"at": lt.get("at"), "week_of": lt.get("week_of"), "rows": lt.get("rows") or {}, "history": hist}


def sync_cards(now=None, dry: bool = False) -> list:
    """Open each ritual card when its time comes (once per week / month; late by up to 3 days, the review up to 6). The Chief of Staff closes it."""
    import work_planning as WP
    n = _now(now)
    st = _load(STORE, {})
    cards = st.setdefault("cards", {})
    acts = []
    for rid, (key, due) in _ritual_keys(n).items():
        if key in cards or n < due or n - due > timedelta(days=6 if rid == "monthly_review" else 3):   # review: till month end
            continue
        r = RITUALS[rid]
        patch = {"kind": "custom", "owner": r["owner"], "scheduled_date": n.astimezone(ICT).date().isoformat(), "links": {},
                 "title": r["title"].format(key=key.split(":", 1)[1])[:200],
                 "details": (r["details"] + f"\nOpened by the weekly-loop timer (v226; {OWNER}). Read back: Engine dashboard ->"
                             " company row, or python core/weekly_loop.py chain.")[:7900]}
        rq = "v226-ritual-" + re.sub(r"[^A-Za-z0-9_.:-]", "-", key)
        acts.append(("create", key, patch["title"]))
        if dry:
            continue
        for attempt in range(3):
            try:
                res = WP.apply("create", patch=patch, expected_revision=WP.view(include_all=True)["revision"], request_id=rq,
                               reason="v226: weekly productivity loop ritual card")
                cards[key] = {"task_id": res["task"]["id"], "at": n.isoformat(timespec="seconds")}
                break
            except WP.WorkPlanningError as exc:
                code = getattr(exc, "code", "")
                if code == "revision_conflict" and attempt < 2:
                    continue
                if code == "request_conflict":
                    cards[key] = {"task_id": WP._source_id("manual:" + rq), "at": n.isoformat(timespec="seconds")}
                else:
                    acts.append(("error", key, str(exc)[:200]))
                break
    if not dry:
        _save(st)
    return acts


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["chain", "self", "week", "cards", "tick"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd in ("cards", "tick"):
        for x in sync_cards(dry=a.dry):
            print(*x)
    if a.cmd == "tick":
        w = week(save=not a.dry)
        print("week", w["chain"]["week_of"], w["rows"]["company"]["note"])
    elif a.cmd == "chain":
        print(json.dumps(chain(), indent=1, ensure_ascii=False))
    elif a.cmd == "self":
        print(json.dumps(self_stats(), indent=1))
    elif a.cmd == "week":
        print(json.dumps(week(save=not a.dry), indent=1, ensure_ascii=False, default=str)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
