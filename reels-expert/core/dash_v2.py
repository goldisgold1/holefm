"""Live tab v2: "Are my agents OK, and what needs me?" (owner 2026-10-26, autopilot_dashboard_v2_prompt.md).

OBSERVE-ONLY, like v1 (core/dash_live.py, whose sources and write blocker this reuses). Two halves:
- tick(): run by reels-dash-history.timer every 60 s (core/dash_history_tick.py). Builds the heavy sources once (tests and gates,
  task cards, tracking, systemd and the journal) into state/dash_cache.json and appends one compact line to
  state/dash_history.jsonl (kept 7 days). These two files are the only things v2 writes.
- summary() / agents() / timeline() / systems() / stream(): the GET side. Reads that cache plus the fast live sources (Autopilot
  status, spend caps, the bridge DB read-only, the PC ingest, the health checker file), each inside DL.guarded(). No subprocess
  runs on a request.

Status words per agent come from the brief's schedules (autopilot_dashboard_brief.md section 2.6 to 2.16): Working, Idle as
expected, Late, Stuck, Down, Unknown. The bots have no heartbeat yet (state/bot_heartbeats.jsonl does not exist), so their
signal is inferred from their grok-<bot>-... writes on hole.fm and tagged "inferred". Times are ISO UTC; the page shows ICT."""
from __future__ import annotations

import builtins
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import dash_live as DL

STATE = DL.STATE
CACHE = STATE / "dash_cache.json"
HISTORY = DL.HISTORY
HEARTBEATS = STATE / "bot_heartbeats.jsonl"
EVENTS = STATE / "dash_events.jsonl"          # v185: optional extra events (connector heartbeat tool writes heartbeat lines)
BOARD = STATE / "work_planning.json"
INBOX = STATE / "autopilot_inbox.json"
POSTS = STATE / "reel_posts.json"
# v185 (owner 2026-10-26 "know in real time what u r doing"): the stream watches these files every second and pushes at once
WATCH = (BOARD, INBOX, POSTS, HEARTBEATS, EVENTS, STATE / "autoloop.json",
         STATE / "problems.json", STATE / "ops_summary.json")   # v230: the Inbox + timelines update within ~1 s
RUN_MIN = {"chief": 30, "strategist": 30, "producer": 20, "publisher": 15, "analyst": 20, "growth": 30}  # normal routine length
_RID = re.compile(r"grok-(chief|strategist|producer|publisher|analyst|growth)-")
# v185 routine check-ins (no new connector tool needed): each routine run moves the bot's own daily card
# "Routine check-in: <routine> (<date>)" with marketing_task_work: in_progress at start (request id grok-<bot>-hb-start-<routine>-...),
# planned/done at finish (grok-<bot>-hb-finish-...), blocked on failure (grok-<bot>-hb-fail-...). The reason is the one-line note.
_HB = re.compile(r"grok-(chief|strategist|producer|publisher|analyst|growth)-hb-(start|finish|fail)-([A-Za-z0-9_]+?)(?:-\d{6,}|$|[-.:])")
ROUTINE_PREFIX = "Routine check-in:"
HEAVY_S = 300   # v3: tests and reads are rebuilt every 5 min; tasks, systemd and posts every tick (2 min)
UTC = timezone.utc
NY = ZoneInfo("America/New_York")
KEEP_DAYS = 7
BOT_LABEL = {"chief": "Chief of Staff", "strategist": "Strategist", "producer": "Producer", "publisher": "Publisher",
             "analyst": "Analyst", "growth": "Growth"}
AGENTS = [("chief", "Chief of Staff"), ("strategist", "Strategist"), ("producer", "Producer"), ("publisher", "Publisher"),
          ("analyst", "Analyst"), ("growth", "Growth"), ("planner", "Autopilot planner"), ("worker", "Claude worker"),
          ("reader", "Phone reader")]
# Expected runs (brief 2.6-2.16). "every": minutes between runs; "daily": NY wall-clock times. The routine named is the one
# that always leaves a write on hole.fm, so a missing write means a missed run (inferred).
SCHED = {
    "chief": {"daily": [(8, 0)], "what": "Daily brief (08:00 New York)"},
    "strategist": {"daily": [(18, 0)], "what": "Brand guard and decisions (18:00 New York)"},
    "producer": {"every": 30, "what": "Reels routine (every 30 min)"},
    "publisher": {"every": 30, "what": "Posting routine (every 30 min)"},
    "analyst": {"every": 60, "what": "Reads routine (hourly)"},
    "growth": {"daily": [(12, 0)], "what": "Funnel ideas (12:00 New York)"},
}
STATUS = ("working", "idle", "late", "stuck", "down", "unknown", "paused")
# v230 (Vincent 2026-10-29 07:07 ICT "Wtf is this clutter bs"): the hard-coded New York table above is no longer used for status.
# Real routine schedules live on the Grok side; the Chief of Staff records each one in ICT (ops_update action=routine) in
# state/routine_schedules.json. A bot with no recorded schedule shows "schedule unknown" and is never Late.
ROUTINES = STATE / "routine_schedules.json"
GRACE_MIN = 60
FINISHED = ("passed", "failed", "discarded")
INTERVAL_S = {"cache": 120, "tests": 300, "autopilot": 60, "caps": 60, "bridge": 5, "reader": 300, "health": 300}


def _now() -> datetime:
    return datetime.now(UTC)


_iso, _ts = DL._iso, DL._ts


def iso(v) -> str | None:
    """Every timestamp leaves the server as ISO UTC (epoch floats too: v1 sent health times as seconds)."""
    return _iso(_ts(v))


def _age_s(v) -> float | None:
    d = _ts(v)
    return round((_now() - d).total_seconds()) if d else None


def _cut(s, n: int) -> str:
    """Shorten on a word boundary with an ellipsis (v3: no "REPEA" / "Test 1" cuts)."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= n:
        return s
    c = s[:n - 1]
    sp = c.rfind(" ")
    if sp > n * 0.6:
        c = c[:sp]
    return c.rstrip(" ,;:-(/") + "…"


def _test_no(tid) -> str:
    m = re.match(r"camp_0*(\d+)$", str(tid or ""))
    return f"Test {m.group(1)}" if m else str(tid or "")


# ---------------------------------------------------------------- schedules
def _last_next_daily(times, now):
    local = now.astimezone(NY)
    cands = []
    for d in (-1, 0, 1):
        day = (local + timedelta(days=d)).date()
        for h, m in times:
            cands.append(datetime(day.year, day.month, day.day, h, m, tzinfo=NY).astimezone(UTC))
    cands.sort()
    last = max([c for c in cands if c <= now], default=None)
    nxt = min([c for c in cands if c > now], default=None)
    return last, nxt


def _routines(bot: str) -> list:
    d = DL._read_json(ROUTINES, {"routines": []}) or {}
    return [r for r in d.get("routines") or [] if r.get("bot") == bot]


def _slot_ict(times, now):
    """Last and next slot (UTC) of ICT wall-clock times."""
    local = now.astimezone(_ICT_Z)
    cands = sorted(datetime(day.year, day.month, day.day, int(t[:2]), int(t[3:5]), tzinfo=_ICT_Z).astimezone(UTC)
                   for d in (-1, 0, 1) for day in [(local + timedelta(days=d)).date()] for t in times)
    return max([c for c in cands if c <= now], default=None), min([c for c in cands if c > now], default=None)


def bot_status(bot: str, last_at, now: datetime, *, waits_for_pass=False, inferred=True) -> dict:
    """v230: Working / Idle / Late / Paused / schedule unknown, from the newest write and the REAL routine schedule in ICT.
    A bot with a fresh write is never Late; an unknown or paused schedule is never Late."""
    last = _ts(last_at)
    fresh = last is not None and (now - last).total_seconds() <= 900
    rs = _routines(bot)
    live = [r for r in rs if not r.get("paused")]
    if rs and not live:
        return {"status": "paused", "why": "paused (quota)", "next_due": {"what": "paused (quota)", "at": None}}
    if not live:
        st = "working" if fresh else ("idle" if last else "unknown")
        return {"status": st, "why": None if last else "no write from this bot yet",
                "next_due": {"what": "schedule unknown", "at": None}}
    late, nxt_all = [], []
    for r in live:
        if r.get("times_ict"):
            slot, nxt = _slot_ict(r["times_ict"], now)
            grace = timedelta(minutes=GRACE_MIN)
        elif r.get("every_min"):
            iv = int(r["every_min"]) * 60
            slot = now - timedelta(seconds=now.timestamp() % iv)
            nxt = slot + timedelta(seconds=iv)
            slot -= timedelta(seconds=iv)   # the run before the current one
            grace = timedelta(seconds=iv)
        else:
            continue
        if nxt:
            nxt_all.append((nxt, r))
        if slot and now > slot + grace and (last is None or last < slot - timedelta(minutes=30)) and not fresh:
            late.append((slot, r))
    nxt = min(nxt_all, key=lambda x: x[0]) if nxt_all else None
    nd = {"what": f"{nxt[1]['routine']} ({nxt[0].astimezone(_ICT_Z).strftime('%H:%M')} ICT)" if nxt else "schedule unknown",
          "at": _iso(nxt[0]) if nxt else None}
    if waits_for_pass:
        return {"status": "working" if fresh else "idle", "why": "waits for a Stage A pass (funnel ideas start after one)", "next_due": nd}
    if late:
        slot, r = max(late, key=lambda x: x[0])
        gap = _dur((now - slot).total_seconds())
        return {"status": "late", "why": f"late {gap}: no write since the {slot.astimezone(_ICT_Z).strftime('%H:%M')} ICT {r['routine']}",
                "short": f"late {gap}", "next_due": nd}
    return {"status": "working" if fresh else "idle", "why": None, "next_due": nd}


def _bot_status_v185(bot: str, last_at, now: datetime, *, waits_for_pass=False, inferred=True) -> dict:
    """(pre-v230, kept for rollback reading) Working / Idle as expected / Late / Unknown from the last write and the brief's schedule."""
    s = SCHED[bot]
    last = _ts(last_at)
    if "every" in s:
        iv = s["every"] * 60
        nxt = now + timedelta(seconds=iv - (now.timestamp() % iv))
        late_after = 2 * iv
        if last is None:
            st = "unknown"
        elif (now - last).total_seconds() <= 900:
            st = "working"
        elif (now - last).total_seconds() > late_after:
            st = "late"
        else:
            st = "idle"
        why = None if st != "late" else f"no write for {_dur((now - last).total_seconds())}; it should run every {s['every']} min"
    else:
        slot, nxt = _last_next_daily(s["daily"], now)
        if waits_for_pass:
            st = "working" if last and (now - last).total_seconds() <= 900 else "idle"
            why = "waits for a Stage A pass (funnel ideas start after one)"
        elif last is None:
            st, why = "unknown", "no write from this bot yet"
        elif (now - last).total_seconds() <= 900:
            st, why = "working", None
        elif slot and last < slot - timedelta(minutes=30) and now > slot + timedelta(hours=2):
            st, why = "late", f"no write since the {slot.astimezone(NY).strftime('%H:%M')} New York run was due"
        else:
            st, why = "idle", None
    if st == "unknown" and not waits_for_pass:
        why = "no write from this bot yet (no heartbeat file either)"
    if st == "late" and inferred:
        # v3 (owner 2026-10-26): a routine run that finds nothing to do writes nothing, so a quiet bot is "can't tell", not Late.
        gap = _dur((now - last).total_seconds()) if last else "a while"
        st, why = "unknown", f"No hole.fm writes for {gap}: can't tell if it ran (no heartbeat yet)"
    return {"status": st, "why": why, "next_due": {"what": s["what"], "at": _iso(nxt)}}


def _dur(sec: float) -> str:
    sec = abs(sec)
    return f"{sec / 60:.0f} min" if sec < 5400 else (f"{sec / 3600:.0f} h" if sec < 172800 else f"{sec / 86400:.0f} days")


# ---------------------------------------------------------------- tick (heavy, every 60 s, not on a request)
_TZ = {"UTC": 0, "GMT": 0, "CET": 1, "CEST": 2}


def _systemd_time(v: str | None) -> str | None:
    """systemctl show prints 'Mon 2026-10-26 05:35:39 CET' for timer times (v1 parsed it as microseconds and got none)."""
    m = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ([A-Z]+)", str(v or ""))
    if not m:
        return None
    d = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=_TZ.get(m.group(2), 0))))
    return _iso(d)


def _show(unit, props):
    try:
        out = subprocess.run(["systemctl", "show", unit, *[f"-p{p}" for p in props]], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return {}
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def tick_systemd() -> dict:
    timers = []
    for unit, what, sched, rule in DL.TIMERS:
        s = _show(unit + ".service", ["Result", "ExecMainStatus", "ActiveState", "LoadState", "ExecMainExitTimestamp"])
        t = _show(unit + ".timer", ["LastTriggerUSec", "NextElapseUSecRealtime", "ActiveState"])
        if s.get("LoadState") != "loaded":
            continue
        ok = s.get("Result") in (None, "", "success")
        timers.append({"unit": unit, "what": what, "schedule": sched, "ok": ok, "result": s.get("Result"),
                       "level": "ok" if ok else ("bad" if rule == "result" else "warn"),
                       "last": _systemd_time(t.get("LastTriggerUSec")) or _systemd_time(s.get("ExecMainExitTimestamp")),
                       "next": _systemd_time(t.get("NextElapseUSecRealtime")), "timer_active": t.get("ActiveState")})
    services = []
    for unit in DL.SERVICES:
        s = _show(unit + ".service", ["ActiveState", "SubState", "LoadState"])
        if s.get("LoadState") == "loaded":
            services.append({"unit": unit, "active": s.get("ActiveState"), "ok": s.get("ActiveState") == "active"})
    tb, last_tb, tb_at = 0, None, None
    try:
        j = subprocess.run(["journalctl", "-u", "reels-autoloop", "--since", "-24h", "-o", "short-iso", "--no-pager"],
                           capture_output=True, text=True, timeout=15).stdout
        lines = j.splitlines()
        idx = [i for i, ln in enumerate(lines) if "Traceback (most recent call last)" in ln]
        tb = len(idx)
        if idx:
            last_tb = DL.redact("\n".join(ln.split(": ", 1)[-1] for ln in lines[idx[-1]:idx[-1] + 12]))[:700]
            tb_at = iso(lines[idx[-1]].split(" ", 1)[0])
    except Exception:
        pass
    return {"timers": timers, "services": services, "tracebacks_24h": tb, "last_traceback": last_tb, "last_traceback_at": tb_at}


def _last_published(camp) -> datetime | None:
    rows = ((camp or {}).get("qualification_read") or {}).get("rows") or []
    ds = [_ts(r.get("published_at")) for r in rows if r.get("status") != "removed"]
    ds = [d for d in ds if d]
    return max(ds) if ds else None


_EC_TITLES: dict = {}


def _ec_titles() -> dict:
    """EC id -> its short working title (state/episode_cards.json workspace.title, without the [bracketed notes])."""
    import re as _re
    if _EC_TITLES:
        return _EC_TITLES
    d = DL._read_json(STATE / "episode_cards.json", {}) or {}
    cards = d.get("cards") or {}
    for c in (cards.values() if isinstance(cards, dict) else cards):
        if not isinstance(c, dict) or not c.get("id"):
            continue
        t = str(((c.get("workspace") or {}).get("title")) or c.get("title") or "")
        t = _re.sub(r"\s*\[[^\]]*\]", "", t).strip(" -")
        _EC_TITLES[c["id"]] = t or None
    return _EC_TITLES


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def test_ecs(camp) -> list:
    """The Test's ad angles (ECs) in posting order, each with its versions (RVs): reach, organic US, profile visits, views,
    the Reel link, and the angle's own reach-weighted US share."""
    rows = ((camp or {}).get("qualification_read") or {}).get("rows") or []
    titles = _ec_titles()
    out, by = [], {}
    for r in rows:
        if r.get("status") == "removed":
            continue
        ec = r.get("ec_id") or "—"
        if ec not in by:
            m = re.search(r"EC0*(\d+)$", ec)
            by[ec] = {"id": ec, "short": f"EC{m.group(1)}" if m else None, "title": titles.get(ec), "rvs": []}
            out.append(by[ec])
        rv = str(r.get("rv_id") or "")
        m = re.search(r"RV0*(\d+)$", rv)
        by[ec]["rvs"].append({"rv": f"RV{m.group(1)}" if m else (f"R{r.get('n')}" if r.get("n") else None), "n": r.get("n"), "reach": _num(r.get("reach")),
                              "us": _num(r.get("us_pct")), "pv": _num(r.get("profile_visits")), "views": _num(r.get("views")),
                              "url": r.get("reel_url"), "posted": bool(r.get("published_at") or r.get("reel_url"))})
    for i, e in enumerate(out, 1):
        if e["id"] == "—":   # Reels with no EC recorded (e.g. posted straight in Zernio): say so, never guess
            e.update(short=None, title=None, unmatched=True)
        else:
            e["short"] = e["short"] or f"EC{i}"
        sc = [x for x in e["rvs"] if x["reach"] and x["us"] is not None]
        den = sum(x["reach"] for x in sc)
        e["usr"] = round(sum(x["reach"] * x["us"] for x in sc) / den, 1) if den else None
        e["reach"] = sum(x["reach"] for x in e["rvs"] if x["reach"]) or None
    return out


PH_WORD = {"within": "On target", "below": "Below target", "waiting": "Maturing", "unscored": "Missing data",
           "not_configured": "Setting up"}


def tick_production(tests) -> dict:
    """Stage B / Production per account x cluster (core/production_health.build, the source Conquer uses), slimmed for the
    Live tab: status, views per Reel against the account's frozen baseline, US share and profile visits against target,
    Reels posted / maturing / queued, the next step, and the Stage A angles (ECs) that qualified for it."""
    import production_health as PH
    r, err = DL.guarded("production health", PH.build)
    if not r:
        return {"error": err, "groups": [], "accounts": []}
    by_test = {t["id"]: t for t in tests}
    groups = []
    for g in r.get("groups") or []:
        w = (g.get("windows") or [])[-1:] or [None]
        k = ((w[0] or {}).get("kpis") or {}) if w[0] else {}
        info = g.get("informational") or {}
        usr = (k.get("usr") or {}).get("value") if k else info.get("usr")
        pvr = (k.get("pvr") or {}).get("value") if k else info.get("pvr")
        src = next((by_test.get(t) for t in g.get("source_test_ids") or [] if by_test.get(t)), None) or {}
        tgt = (g.get("targets") or {}).get("usr") or 30
        feeding = [{"short": e.get("short"), "title": e.get("title"), "usr": e.get("usr")}
                   for e in src.get("ecs") or [] if e.get("usr") is not None and e["usr"] >= tgt]
        lift, c, q, tot = g.get("lift") or {}, g.get("counts") or {}, g.get("queue") or {}, g.get("totals") or {}
        word, why = PH_WORD.get(g.get("status"), g.get("status_label")), _cut(g.get("why"), 170)
        if not g.get("protected") and not tot.get("published"):   # Stage A passed, Production not opened yet
            word = "Not started"
            why = "Stage A passed, but the Production record isn't created yet, so no Stage B Reel counts. Engineering creates it with your OK."
        groups.append({
            "key": g.get("key"), "profile_id": g.get("profile_id"), "handle": g.get("handle"), "cluster": g.get("cluster"),
            "cluster_id": (src.get("cluster") or {}).get("id"), "format": g.get("format"), "status": g.get("status"),
            "status_word": word, "protected": bool(g.get("protected")),
            "why": why, "next": _cut(g.get("next_action"), 140),
            "source_tests": [_test_no(t) for t in g.get("source_test_ids") or []],
            "views_base": lift.get("baseline_avg_views"), "views_now": lift.get("production_avg_views"),
            "extra_views": lift.get("extra_views"), "uplift_pct": lift.get("uplift_pct"), "lift_reels": lift.get("reels"),
            "usr": usr, "pvr": pvr, "usr_target": tgt, "pvr_target": (g.get("targets") or {}).get("pvr") or 2.5,
            "posted": tot.get("published") or 0, "mature": c.get("mature") or 0, "maturing": c.get("waiting") or 0,
            "awaiting_reads": c.get("awaiting_readings") or 0, "scheduled": q.get("scheduled") or 0,
            "produced": q.get("produced_unpublished") or 0, "feeding_ecs": feeding,
        })
    accounts = [{"handle": a.get("handle"), "profile_id": a.get("profile_id"), "groups": a.get("groups") or [],
                 "slots_used": a.get("slots_used"), "slot_limit": a.get("slot_limit") or 3} for a in r.get("accounts") or []]
    return {"groups": groups, "accounts": accounts, "summary": r.get("summary") or {}, "error": None}


def tick_tests() -> list:
    """Every live and recent Test with its gate and read summary (v1 skipped decision_due Tests, so Test 11 showed nothing).
    The decide time is recomputed: last published Reel + read_age_for (48 h; Production 72 h)."""
    import funnels as F
    import reel_schedule as RS
    import state as S
    import test_timeline as TT
    tl, err = DL.guarded("test timeline", TT.view)
    out = []
    for it in (tl or {}).get("items") or []:
        tid = str(it.get("id") or "")
        if not tid.startswith("camp_"):
            continue
        row = {"id": tid, "no": _test_no(tid), "stage": it.get("stage"), "status": it.get("status"), "account": it.get("account"),
               "profile_id": it.get("profile_id"), "published": it.get("published"), "total": it.get("total"),
               "reason": DL.redact(str(it.get("reason") or ""))[:300], "next_label": it.get("next")}

        def one(t=tid):
            camp = S.get_campaign(t)
            if not camp:
                return None
            gate = RS.qualification_test_decision(camp) if camp.get("ofm_stage") == "account_qualification" else F.evaluate_campaign(camp)
            lab = lambda v: (v or {}).get("label") if isinstance(v, dict) else v
            return {"summary": RS.read_summary(camp) or {}, "gate": gate or {}, "read_h": RS.read_age_for(camp),
                    "last_pub": _last_published(camp), "stage": camp.get("ofm_stage"), "ecs": test_ecs(camp),
                    "cluster": {"id": (camp.get("strategy_cluster") or {}).get("id") if isinstance(camp.get("strategy_cluster"), dict) else None,
                                "label": lab(camp.get("strategy_cluster"))},
                    "format": lab(camp.get("format"))}
        if row["status"] not in FINISHED or (_age_s(it.get("decide_at")) or 0) < 14 * 86400:
            r, e = DL.guarded(f"read {tid}", one)
            if r:
                sm, g = r["summary"], r["gate"]
                req = g.get("required") or {}
                row.update({"ecs": r["ecs"], "cluster": r["cluster"], "format": r["format"]})
                row.update({"read_h": r["read_h"], "stage": r["stage"] or row["stage"],
                            "usr": sm.get("usr"), "usr_target": sm.get("usr_target") or req.get("usr"),
                            "reach": sm.get("combined_reach"), "reach_floor": sm.get("reach_floor") or req.get("combined_reach"),
                            "pvr": sm.get("pvr"), "pvr_target": req.get("pvr"),
                            "gate": g.get("gate_status"), "next": g.get("next_action"), "first_failed": g.get("first_failed_kpi")})
                if r["stage"] == "account_qualification":   # v180: a Qualification Reel counts only with 100+ views; no reach floor
                    row.update({"min_views": sm.get("min_views"), "low_views": sm.get("low_views") or [],
                                "counting_reels": sm.get("counting_reels"), "sample_size": sm.get("sample_size"), "reach_floor": None})
                if r["last_pub"] and (row.get("published") or 0) >= (row.get("total") or 0) > 0:
                    row["decide_at"] = _iso(r["last_pub"] + timedelta(hours=r["read_h"]))
                if row.get("reach") is not None and row.get("reach_floor") and row["reach"] < row["reach_floor"] \
                        and (row.get("published") or 0) >= (row.get("total") or 1):
                    row["waiting_reach"] = True
            if e:
                row["error"] = e
        out.append(_fix_test(row))
    return out


def tick_bot_activity(tview, posts) -> dict:
    """Last writes per bot, from their grok-<bot>-... request ids (cards, questions, posts, bridge jobs)."""
    acts = {b: [] for b in BOT_LABEL}
    rid_re = re.compile(r"grok-(chief|strategist|producer|publisher|analyst|growth)-")

    def add(rid, at, kind, text, test=None):
        m = rid_re.search(str(rid or ""))
        b = m.group(1) if m else ("chief" if str(rid or "").startswith(("cos-", "wk-plan-", "chief-")) else None)   # v230: COS writes
        if b and at:
            acts[b].append({"at": iso(at), "kind": kind, "text": _cut(DL.redact(str(text)), 180), "test": test})
    for t in (tview or {}).get("all_tasks") or []:
        title = _cut(t.get("title"), 110)
        for h in t.get("history") or []:
            a = h.get("action")
            to = ((h.get("changes") or {}).get("status") or {}).get("to")
            if a == "create":
                txt = f"Created the card “{title}”"
            elif a == "status" and to:
                txt = f"Moved “{title}” to {to}"
            else:
                txt = f"Updated the card “{title}”"
            add(h.get("request_id"), h.get("at"), "card", txt)
    for it in (DL._read_json(STATE / "autopilot_inbox.json", {"items": []}) or {}).get("items") or []:
        add(str(it.get("request_id") or "").split(":", 1)[-1], it.get("at") or it.get("raised_at"), "question",
            f"Asked you: “{_cut(it.get('question'), 120)}”", it.get("test_id"))
    for p in posts:
        st = p.get("status")
        verb = "Posted" if st == "published" else ("Scheduled" if st in ("scheduled", "queued", "uploading") else f"Post {st}:")
        add(p.get("request_id"), p.get("at") or p.get("sent_at"), "post", f"{verb} a Reel for {_test_no(p.get('test_id')) or 'an account'}", p.get("test_id"))
    try:
        db = sqlite3.connect(f"file:{DL.QUEUE}?mode=ro", uri=True, timeout=5)
        cols = {r[1] for r in db.execute("pragma table_info(jobs)")}
        if "idem_key" in cols:
            for jid, key, at in db.execute("select job_id, idem_key, created_at from jobs where created_at>?", (time.time() - 7 * 86400,)):
                add(key, at, "job", f"Sent a Reel job ({jid})")
        db.close()
    except sqlite3.Error:
        pass
    for b in acts:
        acts[b].sort(key=lambda a: a["at"] or "", reverse=True)
        acts[b] = acts[b][:12]
    return acts


def tick_heartbeats() -> dict:
    """v185: one line per check-in (marketing_bot_heartbeat): phase start {started_at} or finish {finished_at, ok}.
    Per bot: the newest check-in, and running = its newest start has no later finish."""
    if not HEARTBEATS.exists():
        return {}
    last, starts, ends = {}, {}, {}
    for h in DL._tail_jsonl(HEARTBEATS, 2000):
        b = str(h.get("bot") or "")
        if b not in BOT_LABEL:
            continue
        fin, sta = h.get("finished_at"), h.get("started_at")
        if fin:
            if str(fin) >= str((ends.get(b) or {}).get("at") or ""):
                ends[b] = {"at": iso(fin), "routine": h.get("routine"), "ok": h.get("ok"), "note": h.get("note")}
        elif sta:
            if str(sta) >= str((starts.get(b) or {}).get("at") or ""):
                starts[b] = {"at": iso(sta), "routine": h.get("routine"), "note": h.get("note")}
    for b in set(starts) | set(ends):
        st_, en = starts.get(b), ends.get(b)
        running = bool(st_ and (not en or str(en["at"]) < str(st_["at"])))
        cur = st_ if running else en
        last[b] = {"at": cur["at"], "routine": cur.get("routine"), "ok": None if running else en.get("ok"), "running": running,
                   "started_at": (st_ or {}).get("at"), "finished_at": (en or {}).get("at"), "note": _cut(DL.redact(str(cur.get("note") or "")), 140) or None}
    return last


def tick_errors(st, raw, sysd, posts, br_fail) -> list:
    """Deduped, last 72 h, grouped by source with a count. Errors from a unit that is healthy now are dropped."""
    now = _now()
    healthy = {t["unit"] for t in sysd["timers"] if t["ok"]}
    rows = []
    for a in st.get("actions") or []:
        if a.get("error"):
            rows.append(("Autopilot planner", a.get("at"), f"{_test_no(a.get('test_id'))} {a.get('code')}: {a['error']}"))
    for at, reason, details in br_fail:
        rows.append(("Claude worker", at, f"{reason}: {details}"))
    for p in posts:
        if p.get("status") == "failed":
            rows.append(("Posting", p.get("sent_at") or p.get("at"), str(p.get("error") or "failed")))
    if "reels-auto-tests" not in healthy:
        for e in (DL._read_json(STATE / "auto_tests.json", {}) or {}).get("errors") or []:
            rows.append(("Auto test cards", e.get("at"), f"{e.get('account')}: {e.get('error')}"))
    if raw.get("insights_error"):
        rows.append(("Insights reader", raw.get("last_run"), raw["insights_error"]))
    for m in (DL._read_json(STATE / "autopilot_outbox.json", {"messages": []}) or {}).get("messages") or []:
        if m.get("error") and not m.get("sent_at"):
            rows.append(("Slack outbox", m.get("queued_at"), f"{m.get('error')} (tries {m.get('tries')})"))
    for t in sysd["timers"]:
        if not t["ok"]:
            rows.append(("Timer " + t["unit"], t.get("last"), f"last run ended: {t.get('result')}"))
    if sysd.get("last_traceback"):
        rows.append(("Autopilot planner", sysd.get("last_traceback_at"), "crash: " + sysd["last_traceback"].splitlines()[-1][:200]))
    groups: dict = {}
    for src, at, msg in rows:
        d = _ts(at)
        if d and (now - d).total_seconds() > 72 * 3600:
            continue
        msg = DL.redact(str(msg))[:240]
        g = groups.setdefault(src, {"source": src, "count": 0, "items": {}})
        g["count"] += 1
        k = msg[:120]
        if k not in g["items"] or str(iso(at) or "") > str(g["items"][k]["at"] or ""):
            g["items"][k] = {"at": iso(at), "message": msg, "n": g["items"].get(k, {}).get("n", 0) + 1}
        else:
            g["items"][k]["n"] += 1
    out = []
    for g in groups.values():
        items = sorted(g["items"].values(), key=lambda i: i["at"] or "", reverse=True)[:8]
        out.append({"source": g["source"], "count": g["count"], "items": items, "last": items[0]["at"] if items else None})
    return sorted(out, key=lambda g: g["last"] or "", reverse=True)


def _handles(tracking) -> dict:
    import funnels as F
    out = {}
    v, _ = DL.guarded("profiles", F.profiles)
    for p in v or []:
        lab = str(p.get("label") or p.get("handle") or "")
        m = re.search(r"@[\w.]+", lab)
        out[p["id"]] = m.group(0) if m else lab.split("—")[-1].split(" - ")[-1].strip() or p["id"]
    for a in (((tracking or {}).get("gate2") or {}).get("daily") or {}).get("accounts") or []:
        h = str(a.get("handle") or "")
        if a.get("profile_id") and a["profile_id"] not in out and h:
            out[a["profile_id"]] = ("@" + h) if re.fullmatch(r"[\w.]+", h) else h
    return out


def tick() -> dict:
    """v3: builds only what the Live tab uses (no DL._all(): it rebuilt the v1 panels, goals and tasks twice, ~6 s CPU).
    Tests and reads are reused from the last cache for up to HEAVY_S (5 min)."""
    t0, c0 = time.time(), time.process_time()
    prev = DL._read_json(CACHE, {}) or {}
    heavy_age = _age_s(prev.get("heavy_at"))
    redo = heavy_age is None or heavy_age >= HEAVY_S - 30 or "tests" not in prev
    st, st_err, raw = DL.src_autopilot()
    sysd = tick_systemd()
    tview, terr = DL.src_tasks()
    tracking, trerr = DL.src_tracking()
    research, _ = DL.src_research()
    posts = DL.src_posts()
    if redo:
        tests = tick_tests()
        dlt = DL.src_tests()
        reads_due = (DL.panel_reads(dlt, st) or {}).get("due") or []
        heavy_at = _iso(_now())
    else:
        tests, reads_due, heavy_at = prev.get("tests") or [], prev.get("reads_due") or [], prev.get("heavy_at")
    pp = DL.panel_posts(posts, st, tracking) or {}
    accts = DL.panel_accounts(tracking, trerr) or {}
    acts = tick_bot_activity(tview, posts)
    br_fail = []
    try:
        db = sqlite3.connect(f"file:{DL.QUEUE}?mode=ro", uri=True, timeout=5)
        for at, res in db.execute("select updated_at, result from jobs where state in ('failed','blocked') and updated_at>?", (time.time() - 72 * 3600,)):
            try:
                r = json.loads(res or "null") or {}
            except ValueError:
                r = {"reason": str(res)[:80]}
            br_fail.append((at, r.get("reason"), DL.redact(str(r.get("details") or ""))[:200]))
        db.close()
    except sqlite3.Error:
        pass
    tasks = (tview or {}).get("all_tasks") or []
    slim = lambda t: {"id": t.get("id"), "owner": t.get("owner"), "status": t.get("status"), "title": DL.redact(str(t.get("title") or ""))[:160],
                      "updated_at": iso(t.get("updated_at")), "created_at": iso(t.get("created_at")), "scheduled_date": t.get("scheduled_date"),
                      "overdue": bool(t.get("is_overdue"))}
    open_tasks = [slim(t) for t in tasks if t.get("status") not in ("done", "cancelled")]
    cache = {
        "built_at": _iso(_now()), "build_s": None, "cpu_s": None, "heavy_at": heavy_at, "heavy_rebuilt": redo,
        "tests": tests, "tasks": open_tasks, "bot_activity": acts, "heartbeats": tick_heartbeats(),
        "systemd": sysd, "errors": tick_errors(st, raw, sysd, posts, br_fail),
        "accounts": accts.get("accounts") or [], "handles": _handles(tracking),
        "research": {k: (research or {}).get(k) for k in ("totals", "updated_at")} if research else None,
        "reads_due": reads_due, "posts_late": pp.get("late") or [],
        "posts_failed": pp.get("failed") or [], "zernio_gaps": pp.get("zernio_gaps") or [],
        "production": tick_production(tests),
        "source_errors": [e for e in (st_err, terr, trerr, *[t.get("error") for t in tests]) if e],
    }
    try:   # v230: state/ops_summary.json (Production timeline, test rows, Inbox, auto-handled counts) for the page and MCP
        import ops_view as OV
        OV.build()
    except Exception as exc:  # noqa: BLE001
        cache["source_errors"].append(f"ops summary: {str(exc)[:160]}")
    cache["build_s"] = round(time.time() - t0, 1)
    cache["cpu_s"] = round(time.process_time() - c0, 1)
    tmp = CACHE.with_suffix(".tmp")
    with builtins.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, default=str)
    os.replace(tmp, CACHE)
    _CACHE_MEM.clear()
    s = summary()
    line = {"at": _iso(_now()), "v": 2, "agents": {a["key"]: a["status"] for a in s["agents"]}, "need": (s.get("inbox") or {}).get("needs", {}).get("ceo", len(s["queue"])),
            "planner_last_run": (st or {}).get("last_run")}
    with builtins.open(HISTORY, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")
    _rotate()
    for p in (EVENTS, HEARTBEATS):
        _rotate_inplace(p)
    return {"build_s": cache["build_s"], "cpu_s": cache["cpu_s"], "heavy": redo, "answer": s["answer"]["text"]}


def _rotate_inplace(p: Path):
    """v185: keep 7 days in a jsonl another service appends to; rewritten in place (same inode, so its ACL stays)."""
    try:
        if p.stat().st_size < 64 * 1024:
            return
        with builtins.open(p, "r+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            lines = fh.read().splitlines()
            cut = _iso(_now() - timedelta(days=KEEP_DAYS))
            keep = []
            for ln in lines:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if str(d.get("at") or d.get("finished_at") or d.get("started_at") or "") >= cut:
                    keep.append(ln)
            if len(keep) == len(lines):
                return
            fh.seek(0)
            fh.write("\n".join(keep) + ("\n" if keep else ""))
            fh.truncate()
    except OSError:
        return


def _rotate():
    """Keep 7 days of history: rewritten at most once an hour."""
    try:
        first = HISTORY.open(encoding="utf-8").readline()
        at = _ts(json.loads(first).get("at")) if first.strip() else None
    except (OSError, ValueError):
        return
    if not at or (_now() - at).total_seconds() < (KEEP_DAYS * 24 + 1) * 3600:
        return
    cut = _iso(_now() - timedelta(days=KEEP_DAYS))
    keep = []
    for ln in HISTORY.read_text(encoding="utf-8").splitlines():
        try:
            if str(json.loads(ln).get("at") or "") >= cut:
                keep.append(ln)
        except ValueError:
            pass
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    os.replace(tmp, HISTORY)


# ---------------------------------------------------------------- GET side (cheap)
_CACHE_MEM: dict = {}
_MEM_LOCK = threading.Lock()


def _cache() -> dict:
    try:
        m = CACHE.stat().st_mtime
    except OSError:
        return {}
    with _MEM_LOCK:
        if _CACHE_MEM.get("m") == m:
            return _CACHE_MEM["v"]
    v = DL._read_json(CACHE, {}) or {}
    with _MEM_LOCK:
        _CACHE_MEM.update(m=m, v=v)
    return v


def _live():
    import autoloop as AL
    import spend_caps as SC
    st, st_err = DL.guarded("autopilot status", AL.status)
    caps, caps_err = DL.guarded("spend caps", SC.status)
    br = DL.src_bridge()
    return st or {}, st_err, caps or {}, caps_err, br, DL._read_json(DL.INGEST, None), DL._read_json(DL.HEALTH, None)


def _agent(key, label, status, last, last_text, nxt, signal, why=None, recent=None, open_items=None, link=None, src="cache", extra=None):
    return {"key": key, "label": label, "status": status if status in STATUS else "unknown", "why": why,
            "last": {"at": iso(last), "text": last_text} if last or last_text else None, "next": nxt, "signal": signal,
            "recent": recent or [], "open": open_items or [], "link": link, "source": src, **(extra or {})}


_WK = {"t": 0.0, "v": {}}


def _wake_silence(now: datetime) -> dict:
    """[PC Claude 2026-11-07 re-audit] {bot: why} for bots hole.fm keeps waking that answer nothing: wake-up(s) sent 2 h+
    ago after the bot's last ack, and no ack for 4 h. The top-bar chip said "Bots 7/8 on time" while every bot had been
    signed out of hole.fm for 8 h (an idle bot and a signed-out bot looked the same). Cached 60 s."""
    if time.time() - _WK["t"] < 60:
        return _WK["v"]
    out = {}
    try:
        d = json.loads((STATE / "wake_items.json").read_text(encoding="utf-8"))
        items = d.get("items", d) if isinstance(d, dict) else d
        items = list(items.values()) if isinstance(items, dict) else (items or [])
        last_ack, pend = {}, {}
        for i in items:
            b = i.get("bot") if isinstance(i, dict) else None
            if not b:
                continue
            for t in (i.get("acked_at"), (i.get("last_ack") or {}).get("at")):
                ts = _ts(t) if t else None
                if ts and (b not in last_ack or ts > last_ack[b]):
                    last_ack[b] = ts
            w = _ts(i.get("woken_at")) if i.get("woken_at") else None
            if i.get("state") == "woken" and w:
                pend.setdefault(b, []).append(w)
        for b, ws in pend.items():
            la = last_ack.get(b)
            late = [w for w in ws if (la is None or w > la) and (now - w).total_seconds() >= 7200]
            if late and (la is None or (now - la).total_seconds() >= 4 * 3600):
                since = la.astimezone(ZoneInfo("Asia/Bangkok")).strftime("%a %H:%M ICT") if la else "never"
                out[b] = (f"answers nothing: {len(late)} wake-up{'s' if len(late) != 1 else ''} unanswered "
                          f"(oldest {_dur((now - min(late)).total_seconds())}), last ack {since}; signed out of hole.fm?")
    except Exception:  # noqa: BLE001
        return _WK["v"]
    _WK.update(t=time.time(), v=out)
    return out


def _wake_last_acks() -> dict:
    """[PC Claude 2026-11-07] {bot: newest own wake-ack time (ISO)} from wake_items.json, so a bot that answered a wake-up is
    not "Can't tell" in Your team (the Agents now strip already counted it). Cached with _wake_silence's 60 s file read."""
    out = {}
    try:
        d = json.loads((STATE / "wake_items.json").read_text(encoding="utf-8"))
        items = d.get("items", d) if isinstance(d, dict) else d
        items = list(items.values()) if isinstance(items, dict) else (items or [])
        for i in items:
            b = i.get("bot") if isinstance(i, dict) else None
            la = (i.get("last_ack") or {}).get("at") if b else None
            if la and str(la) > str(out.get(b) or ""):
                out[b] = la
    except Exception:  # noqa: BLE001
        return {}
    return out


def build_agents(C, st, caps, br, ingest, now) -> list:
    out = []
    hb = C.get("heartbeats") or {}
    acts = C.get("bot_activity") or {}
    tasks = C.get("tasks") or []
    stage_a_pass = any(t.get("stage") == "stage_a" and (t.get("status") == "passed" or t.get("gate") == "PASS") for t in C.get("tests") or [])
    _WA = _wake_last_acks()   # [PC Claude 2026-11-07] wake answers count as activity
    for b, label in BOT_LABEL.items():
        a = acts.get(b) or []
        h = hb.get(b)
        last_at = max([x for x in ((h or {}).get("at"), a[0]["at"] if a else None, _WA.get(b)) if x] or [None], key=lambda x: str(x or ""))   # v230
        s = bot_status(b, last_at, now, waits_for_pass=(b == "growth" and not stage_a_pass), inferred=not h)
        if h and h.get("running"):
            run_s = (now - (_ts(h.get("started_at")) or now)).total_seconds()
            if run_s > 2 * RUN_MIN.get(b, 30) * 60:
                s["status"], s["why"] = "stuck", f"started {h.get('routine')} {_dur(run_s)} ago and never checked out"
            else:
                s["status"], s["why"] = "working", None
        elif h and h.get("ok") is False:
            s["status"], s["why"] = "stuck", f"its last run ({h.get('routine')}) reported a failure" + (f": {h['note']}" if h.get("note") else "")
        elif h and s["status"] == "working":
            s["status"], s["why"] = "idle", None   # checked out: not working any more (the heartbeat beats the guess)
        sil = _wake_silence(now).get(b)   # [PC Claude 2026-11-07] signed out / silent bots show as down, not idle
        if sil and s["status"] in ("idle", "late", "unknown") and not (h and h.get("running")):
            s["status"], s["why"], s["short"] = "down", sil, "answers nothing"
        mine = [t for t in tasks if t.get("owner") == b or (b == "chief" and t.get("owner") in ("ai", "codex"))]
        txt = (a[0]["text"] if a else None)
        if h and (not a or str(h.get("at") or "") >= str(a[0].get("at") or "")):
            txt = (f"Started {h.get('routine')}" if h.get("running") else f"Finished {h.get('routine')}" + (" (failed)" if h.get("ok") is False else "")) \
                + (f": {h['note']}" if h.get("note") else "")
        last_at = max([x for x in ((h or {}).get("at"), a[0]["at"] if a else None, _WA.get(b)) if x] or [None], key=lambda x: str(x or ""))
        out.append(_agent(b, label, s["status"], last_at, txt,
                          s["next_due"], "heartbeat" if h else "inferred from hole.fm writes", s["why"],
                          a[:5], None, "#weekly", extra={"open_n": len(mine), "plan": (C.get("plans") or {}).get(b),
                                                         **({"short": s["short"]} if s.get("short") else {})}))
    # hourly planner
    sysd = C.get("systemd") or {}
    unit = next((t for t in sysd.get("timers") or [] if t["unit"] == "reels-autoloop"), {})
    last = st.get("last_run")
    age = _age_s(last)
    am = st.get("autopilot_mode") or {}
    signed = bool(((st.get("policy") or {}).get("signed") or {}).get("at"))
    why = None
    if age is None:
        status, why = "unknown", "no run recorded"
    elif unit and not unit.get("ok"):
        status, why = "down", f"last run ended: {unit.get('result')}"
    elif sysd.get("tracebacks_24h"):
        status, why = "down", f"crashed {sysd['tracebacks_24h']} time(s) in 24 h"
    elif age > 150 * 60:
        status, why = "down", f"no run for {_dur(age)} (2 runs missed)"
    elif age > 75 * 60:
        status, why = "late", f"last run {_dur(age)} ago; it runs hourly"
    elif age <= 900:
        status = "working"
    else:
        status = "idle"
    acts_p = st.get("actions") or []
    last_act = acts_p[0] if acts_p else None
    txt = "Ran the hourly check"
    if last_act and _ts(last_act.get("at")) and age is not None and abs((_ts(last_act["at"]) - _ts(last)).total_seconds()) < 600:
        txt = f"{last_act.get('code')} on {_test_no(last_act.get('test_id'))}"
    nxt_at = unit.get("next") or _iso((_ts(last) or now) + timedelta(hours=1))
    out.append(_agent("planner", "Autopilot planner", status, last, txt, {"what": "Hourly check (:35)", "at": nxt_at},
                      "reels-autoloop runs", why,
                      [{"at": iso(x.get("at")), "text": f"{x.get('code')} on {_test_no(x.get('test_id'))}" + (f" failed: {x.get('error')}" if x.get("error") else ""),
                        "kind": "action", "fail": bool(x.get("error"))} for x in acts_p[:5]],
                      [{"title": f"{len([e for e in st.get('exceptions') or [] if e.get('status') == 'open'])} open question(s) for you", "status": ""}],
                      "#autopilot", src="autopilot",
                      extra={"mode": {"rules": "live" if st.get("mode") == "live" else "preview", "autopilot_on": bool(am.get("on")),
                                      "signed": signed}}))
    # Claude worker (bridge)
    jobs = br.get("jobs") or []
    running = [j for j in jobs if j.get("state") in ("claimed", "running")]
    vps = next((p for p in br.get("pcs") or [] if p.get("pc") == "vps-worker"), None)
    svc = next((s for s in sysd.get("services") or [] if s["unit"] == "dot-reels-worker"), None)
    why = None
    if br.get("error"):
        status, why = "unknown", br["error"]
    elif (svc and not svc["ok"]) or (vps and not vps.get("online")):
        status, why = "down", "the server worker is offline" if vps and not vps.get("online") else "dot-reels-worker is not running"
    elif running:
        quiet = max(((now - (_ts((j.get("last_event") or {}).get("at")) or now)).total_seconds() for j in running), default=0)
        status = "stuck" if quiet >= 7200 else "working"
        why = f"no progress for {_dur(quiet)}" if quiet >= 7200 else (f"quiet for {_dur(quiet)}" if quiet > 1800 else None)
    else:
        status = "idle"
    lastj = max(jobs, key=lambda j: j.get("updated_at") or "", default=None)
    out.append(_agent("worker", "Claude worker", status, (lastj or {}).get("updated_at"),
                      (f"Job {lastj['job_id']}: {lastj.get('state')}" if lastj else "No Reel jobs today"),
                      {"what": f"Running {len(running)} job(s)" if running else "Next: when the Producer sends a job", "at": None},
                      "bridge jobs", why,
                      [{"at": j.get("updated_at"), "text": f"Job {j['job_id']}: {j.get('state')}" + (f" ({(j.get('result') or {}).get('reason')})" if (j.get('result') or {}).get('reason') else ""),
                        "kind": "job", "fail": j.get("state") in ("failed", "blocked")} for j in jobs[:5]],
                      [{"title": f"Job {j['job_id']} · {j.get('stage') or j.get('state')}", "status": j.get("state")} for j in running[:5]],
                      "#claudejobs", src="bridge", extra={"pcs": [{"pc": p["pc"], "label": p.get("label"), "online": p.get("online"), "last_seen": p.get("last_seen")} for p in br.get("pcs") or []]}))
    # phone reader (PC push)
    pc = next((p for p in br.get("pcs") or [] if p.get("pc") == "owner-pc"), None)
    why = None
    if not ingest:
        status, why, last, txt = "unknown", "no data from the PC yet (the uploader has not posted)", None, None
        recent = []
    else:
        hb_age = _age_s(ingest.get("received_at")) or 0
        runs = ingest.get("runs") or []
        r0 = runs[0] if runs else {}
        last = r0.get("at") or ingest.get("received_at")
        c = r0.get("counts") or {}
        txt = (f"Read {c.get('read', 0)} of {r0.get('reels', 0)} Reels on {', '.join('@' + a for a in r0.get('accounts') or [])}"
               + (f" (stopped: {r0.get('stop_reason')})" if r0.get("stop_reason") else "")) if r0 else "No live run yet"
        if pc and not pc.get("online"):
            status, why = "down", "Vincent's PC is offline"
        elif hb_age > 1800:
            status, why = "down", f"the PC uploader has been quiet for {_dur(hb_age)}"
        elif hb_age > 600:
            status, why = "late", f"the PC uploader is {_dur(hb_age)} late (every 5 min)"
        elif _age_s(r0.get("at")) is not None and _age_s(r0.get("at")) <= 900:
            status = "working"
        else:
            status = "idle"
        recent = [{"at": r.get("at"), "text": f"Read {(r.get('counts') or {}).get('read', 0)} of {r.get('reels')}" + (f", stopped: {r.get('stop_reason')}" if r.get("stop_reason") else ""),
                   "kind": "run", "fail": bool(r.get("stop_reason"))} for r in runs[:5]]
    if _routines("reader") and all(r.get("paused") for r in _routines("reader")) and status in ("late", "down", "unknown"):
        status, why = "paused", "paused (quota)"   # v230: paused on purpose for quota is not Late
    reads_due = len(C.get("reads_due") or [])
    out.append(_agent("reader", "Phone reader", status, last, txt,
                      {"what": f"{reads_due} read(s) due · 1 session per account a day" if reads_due else "1 session per account a day", "at": None},
                      "PC heartbeat (every 5 min)", why, recent,
                      [{"title": f"@{u.get('account')}: VPN {u.get('vpn') or '?'} · exit {u.get('exit_country') or '?'} · {u.get('sessions_today', 0)} session(s) today", "status": ""}
                       for u in (ingest or {}).get("users") or []], "#live", src="reader"))
    return out


_STOP = re.compile(r"^(needs vincent|decide|pixel screenshots)\s*:\s*", re.I)
_WORDS = re.compile(r"[a-z0-9_]{4,}")


def _words(s):
    return set(_WORDS.findall(_STOP.sub("", str(s).lower()))) - {"needs", "vincent", "test", "tests", "reels", "with"}


_TID = re.compile(r"\b(?:camp_0*|test\s+)(\d+)\b", re.I)
_DECIDE = re.compile(r"\b(retest|re-test|scale|kill|retire|replace)\b", re.I)


def _similar(a, b):
    A, B = _words(a), _words(b)
    if bool(A and B) and len(A & B) / len(A | B) >= 0.45:
        return True
    # v3: one decision on one Test asked twice (a bot question and its board card) shows once
    ta, tb = set(_TID.findall(str(a))), set(_TID.findall(str(b)))
    return bool(ta) and ta == tb and bool(_DECIDE.search(str(a))) and bool(_DECIDE.search(str(b)))


def build_queue(C, st, caps, br, ingest, health, now) -> list:
    H = C.get("handles") or {}
    acc = lambda pid: H.get(pid) or (pid if pid and not str(pid).startswith(("ig_zernio_", "instagram_", "facebook_", "bonus_", "fb_")) else "the account")
    q = []

    def add(key, ask, why, since, link, urgency, who="Vincent", match=None, code=None):
        q.append({"key": key, "ask": _cut(DL.redact(ask), 220), "why": _cut(DL.redact(str(why or "")), 260), "since": iso(since),
                  "link": link, "urgency": urgency, "who": who, "_match": match or ask, "code": code})
    ex = st.get("exceptions") or []
    for e in ex:
        if e.get("status") != "open":
            continue
        tno, code = _test_no(e.get("test_id")), e.get("code") or ""
        h = acc(e.get("account"))
        if code == "PVR_REPAIR":
            ask = f"Approve the profile-visit repair for {tno} ({h})?"
        elif code == "USR_REPAIR":
            ask = f"Approve the US-share repair for {tno} ({h})?"
        elif code == "BOT_QUESTION":
            ask = f"Question from {e.get('raised_by') or 'a bot'}: {e.get('question')}"
        else:
            ask = str(e.get("question") or code)
        ask = re.sub(r"\s+", " ", ask)
        add(f"q{e.get('n')}", _cut(ask, 170), e.get("why") or e.get("recommendation"),
            e.get("since"), "#autopilot", 3 if e.get("test_id") not in (None, "", "-") else 2, match=e.get("question"), code=code)
    known_q = {str(e.get("id") or "") for e in ex}
    for it in ((DL._read_json(INBOX, {"items": []}) or {}).get("items") or [])[-30:]:   # v185: shown at once, numbered within 5 min
        if "bot:" + str(it.get("request_id")) not in known_q and it.get("question"):
            add("inbox:" + str(it.get("request_id"))[-40:], _cut(re.sub(r"\s+", " ", f"Question from {it.get('bot') or 'a bot'}: {it.get('question')}"), 170),
                it.get("evidence") or it.get("recommendation"), it.get("at"), "#autopilot", 3 if it.get("test_id") else 2,
                match=it.get("question"), code="BOT_QUESTION")
    relayed = [e for e in ex if e.get("status") in ("answered", "done") and not e.get("done_at")
               and "dashboard" not in str(e.get("answered_by") or "")
               and re.search(r"\bvia\b|\brelay|on behalf|in chat with", str(e.get("answer") or "") + " " + str(e.get("answered_by") or ""), re.I)]
    if relayed:
        ns = ", ".join(f"Q{e.get('n')}" for e in relayed)
        add("relayed", f"Confirm {ns} yourself: the answer came through a bot",
            "Only your own answer counts as an approval; a bot passing it on does not.", min(e.get("answered_at") or "" for e in relayed),
            "#autopilot", 2)
    cards = [t for t in C.get("tasks") or [] if t.get("owner") in ("ceo", "you") and not str(t.get("title") or "").upper().startswith("NO ACTION")]
    groups: dict = {}
    for t in cards:
        m = re.match(r"([^:]{3,40}):", t["title"])
        groups.setdefault((m.group(1).strip().lower() if m else t["id"]), []).append(t)
    for k, ts in groups.items():
        if len(ts) > 1 and not k.startswith("needs vincent") and not k.startswith("wp_"):
            t0 = ts[0]
            add("card:" + k, f"{t0['title'].split(':', 1)[0]}: {len(ts)} cards waiting on you",
                _cut("; ".join(re.sub(r"^[^:]+:\s*", "", t["title"]) for t in ts), 260), min(t.get("created_at") or t.get("updated_at") or "" for t in ts),
                "#weekly", 1, match="; ".join(t["title"] for t in ts))
        else:
            for t in ts:
                add("card:" + t["id"], re.sub(r"^Needs Vincent:\s*", "", t["title"]), f"Card on the board{', due ' + t['scheduled_date'] if t.get('scheduled_date') else ''}",
                    t.get("created_at") or t.get("updated_at"), "#weekly", 1, match=t["title"])
    for a in C.get("accounts") or []:
        v = str(a.get("value") or "")
        if v in ("restricted", "action_blocked", "disabled", "suspended", "checkpoint", "locked", "login") or \
                any(f in ("restricted", "action_blocked", "disabled", "suspended", "checkpoint") for f in a.get("flags") or []):
            add("acct:" + str(a.get("profile_id")), f"{acc(a.get('profile_id'))} shows “{v}”: Elle checks it (only she has the logins)",
                "Nothing on the account changes until you or Elle say so.", a.get("at"), "#accounts", 4, who="Elle")
    for a in (ingest or {}).get("alerts_today") or []:
        add("alert:" + str(a.get("account")), f"@{a.get('handle')}: the phone saw “{a.get('phrase')}”: Elle checks it",
            "The reader never taps a checkpoint; it goes to Elle.", a.get("at"), "#accounts", 4, who="Elle")
    for u in (ingest or {}).get("users") or []:
        if u.get("vpn") == "off" or (u.get("exit_country") and u.get("exit_country") != "US"):
            add("vpn:" + str(u.get("account")), f"Turn the VPN back on for @{u.get('account')}'s phone user",
                f"VPN {u.get('vpn')}, exit country {u.get('exit_country')}: the reader will not open Instagram.", (ingest or {}).get("received_at"), "#live", 3)
    elle = next((p for p in br.get("pcs") or [] if p.get("pc") == "elle-pc"), None)
    if elle and not elle.get("online") and (_age_s(elle.get("last_seen")) or 0) > 86400:
        add("elle-pc", "Turn on Elle's laptop", f"Offline for {_dur(_age_s(elle.get('last_seen')) or 0)}: jobs sent to it can't run.", elle.get("last_seen"), "#bridge", 1, who="Elle")
    if caps and (caps.get("blocked") or (caps.get("new_jobs") and caps.get("new_jobs") != "allowed")):
        add("caps", "A spend cap is reached: new Reel jobs are paused", "; ".join(map(str, caps.get("blocked") or [])) or str(caps.get("new_jobs")),
            caps.get("snapshot_at"), "#autopilot", 4, code="spend_cap")
    for a in st.get("alerts") or []:
        if a.get("level") == "critical" and a.get("id") not in ("scale_margin",):
            add("al:" + str(a.get("id")), str(a.get("title")), a.get("detail"), None, "#autopilot", 4, who=a.get("owner") or "Vincent", code=a.get("id"))
    for a in (health or {}).get("alerts") or []:
        if isinstance(a, dict) and a.get("id") == "backup:pc":
            add("backup:pc", f"Sign in on your PC so the backups copy ({a.get('title')})", a.get("detail"), a.get("since"), "#live", 1, code="backup:pc")
    for j in br.get("jobs") or []:
        if (j.get("result") or {}).get("reason") == "agent_unavailable" and (_age_s(j.get("updated_at")) or 9e9) < 86400:
            add("signin:" + str(j.get("target_pc")), f"Sign Claude in on {j.get('target_pc')}", "A job stopped: Claude is not signed in there.",
                j.get("updated_at"), "#claudejobs", 3, code="agent_unavailable")
    # one ask from two sources (a question and its board card) shows once
    out = []
    for item in sorted(q, key=lambda i: (-i["urgency"], i["since"] or "9")):
        dup = next((o for o in out if _similar(item["_match"], o["_match"])), None)
        if dup:
            if re.fullmatch(r"q\d+", item["key"]):   # a second question of the same kind stays visible as "also Q3"
                dup.setdefault("also", []).append("Q" + item["key"][1:])
            elif item["key"].startswith("card:"):
                dup["on_board"] = True
            continue
        out.append(item)
    for o in out:
        o.pop("_match", None)
    return out


SYSTEM_CODES = {"spend_cap", "agent_unavailable", "backup:pc"}


def _decisions_shown(role: str) -> dict | None:
    """count-1110 (Vincent 2026-11-10: "the decision said i have 5 decisions but when i open it theres nothing"): the Live page
    counted every open problem, the Decisions page shows only what waits on the person. Now both use core/inbox: waiting =
    the big decisions it shows. A question sent back to its bot for a clearer text, and a small item the COS handles, do not
    count as needing the person. None when the inbox cannot be read (then the old count stands, never 0 by mistake)."""
    try:
        import inbox as IB
        p = (IB.get(role, wait_s=6) or {}).get("payload") or {}
        if "items" not in p:
            return None
        c = IB.collect(role)
        why = {r["key"]: "sent back to " + str(r.get("raiser") or "the bot") + " for a clearer question" for r in c.get("rewrite") or []}
        return {"waiting": {i.get("key") for i in p["items"] if i.get("level") == "high"}, "why": why}
    except Exception:  # noqa: BLE001
        return None


def inbox(queue: list) -> dict:
    """v230: the CEO / COO Inbox = open problems (core/problems.py) + the system edge items from build_queue (spend cap,
    critical alerts, VPN, sign-in, backups) that are not problems. Bot questions and owner cards are problems now (the
    hourly auto-triage turns each true owner decision into one), so they are not listed twice."""
    import problems as PB
    s = PB.summary("all")
    out = {"ceo": [], "coo": [], "parked": 0}
    for o in ("ceo", "coo"):
        l = (s.get("lists") or {}).get(o) or {}
        out[o] = [dict(p, kind_word=p.get("kind"), source="problem") for p in l.get("open") or []]
        out["parked"] += len(l.get("parked") or [])
        out[o + "_parked"] = [{"id": p["id"], "title": p["title"], "age_h": p.get("age_h")} for p in l.get("parked") or []]
        shown = _decisions_shown(o)   # count-1110: one count with the Decisions page
        if shown is not None:
            out[o + "_not_waiting"] = [{"id": p["id"], "title": p["title"], "why": shown["why"].get(p["id"], "small: the COS handles it")}
                                       for p in out[o] if p["id"] not in shown["waiting"]]
            out[o] = [p for p in out[o] if p["id"] in shown["waiting"]]
    for q in queue:
        sysitem = q.get("code") in SYSTEM_CODES or str(q.get("key") or "").startswith(("al:", "vpn:", "signin:", "elle-pc", "caps"))
        if not sysitem:
            continue
        o = "coo" if q.get("who") == "Elle" else "ceo"
        out[o].append({"id": q["key"], "title": q["ask"], "owner": o, "who": "Elle (COO)" if o == "coo" else "Vincent (CEO)",
                       "kind": "blocker", "raised_by": "System", "status": "open", "asks_for": [], "recommendation": q.get("why"),
                       "created_at": q.get("since"), "age_h": round((_age_s(q.get("since")) or 0) / 3600, 1), "source": "system",
                       "link": q.get("link"), "lines": [], "links": {}})
    out["needs"] = {"ceo": len(out["ceo"]), "coo": len(out["coo"])}
    return out


def health_line(agents) -> dict:
    """v230: ONE plain line. A bot shows only when it is late or blocked (stuck / down), with its reason in a few words."""
    bad = [a for a in agents if a["status"] in ("late", "stuck", "down")]
    if not bad:
        return {"text": "All bots OK", "level": "ok", "bots": []}
    word = lambda a: a.get("short") or {"late": "late", "stuck": "blocked", "down": "down"}[a["status"]]
    return {"text": f"{len(bad)} bot{'s' if len(bad) != 1 else ''} need{'s' if len(bad) == 1 else ''} a look: "
                    + ", ".join(f"{a['label']} {word(a)}" for a in bad),
            "level": "bad" if any(a["status"] in ("stuck", "down") for a in bad) else "warn",
            "bots": [{"key": a["key"], "label": a["label"], "status": a["status"], "why": a.get("why")} for a in bad]}


def answer_line(queue, agents) -> dict:
    n = len(queue)
    bad = {s: [a["label"] for a in agents if a["status"] == s] for s in ("down", "stuck", "late", "unknown")}
    parts = []
    if n:
        parts.append(f"{n} thing{'s' if n != 1 else ''} need{'' if n != 1 else 's'} you")
    for s, word in (("down", "down"), ("stuck", "stuck"), ("late", "late")):
        if bad[s]:
            parts.append(f"{len(bad[s])} agent{'s' if len(bad[s]) != 1 else ''} {word}")
    if not parts:
        return {"text": "All agents OK. Nothing needs you.", "level": "ok", "counts": {"need": 0, **{k: len(v) for k, v in bad.items()}}}
    crit = bool(bad["down"] or bad["stuck"] or any(i["urgency"] >= 4 for i in queue))
    return {"text": " · ".join(parts), "level": "bad" if crit else "warn", "counts": {"need": n, **{k: len(v) for k, v in bad.items()}}}


def _money_line(st, caps) -> dict:
    m = st.get("money") or {}
    c = caps.get("caps") or {}
    return {"day": {"value": caps.get("today_usd"), "cap": c.get("daily_usd")}, "month": {"value": caps.get("month_usd"), "cap": c.get("monthly_usd")},
            "jobs": {"value": caps.get("jobs_today"), "cap": c.get("jobs_per_day")}, "new_jobs": caps.get("new_jobs"),
            "net_30d": m.get("net"), "margin_pct": m.get("margin_pct"), "margin_target": 50,
            "cost_per_net": m.get("cost_per_net"), "scaling_blocked": (m.get("scale") or {}).get("blocked") or []}


_LIVE_MEM: dict = {}


def _mtime(p) -> float:
    try:
        return os.stat(p).st_mtime
    except OSError:
        return 0.0


def watch_key() -> tuple:
    return tuple(_mtime(p) for p in WATCH)


def _raw_board() -> list:
    m = _mtime(BOARD)
    if _LIVE_MEM.get("board_m") != m:
        _LIVE_MEM.update(board_m=m, board=(DL._read_json(BOARD, {}) or {}).get("tasks") or [])
    return _LIVE_MEM["board"]


_ICT_Z = ZoneInfo("Asia/Bangkok")


def _ict_day(v) -> str | None:
    d = _ts(v)
    return d.astimezone(_ICT_Z).date().isoformat() if d else None


def board_heartbeats() -> dict:
    """v185: check-ins read from the routine cards' history (same shape as tick_heartbeats)."""
    lines = []
    for t in _raw_board():
        for h in (t.get("history") or [])[-80:]:
            m = _HB.search(str(h.get("request_id") or ""))
            if m and h.get("at"):
                b, ph, rt = m.group(1), m.group(2), m.group(3).replace("_", " ")
                note = re.sub(r"^(start|finish|failed?)\s*:\s*", "", str(h.get("reason") or ""), flags=re.I)
                lines.append({"bot": b, "routine": rt, "note": note, **({"started_at": h["at"]} if ph == "start" else
                              {"finished_at": h["at"], "ok": ph == "finish"})})
    return _hb_fold(lines)


def _hb_fold(lines) -> dict:
    last, starts, ends = {}, {}, {}
    for h in lines:
        b = str(h.get("bot") or "")
        if b not in BOT_LABEL:
            continue
        fin, sta = h.get("finished_at"), h.get("started_at")
        if fin and str(iso(fin)) >= str((ends.get(b) or {}).get("at") or ""):
            ends[b] = {"at": iso(fin), "routine": h.get("routine"), "ok": h.get("ok"), "note": h.get("note")}
        elif sta and not fin and str(iso(sta)) >= str((starts.get(b) or {}).get("at") or ""):
            starts[b] = {"at": iso(sta), "routine": h.get("routine"), "note": h.get("note")}
    for b in set(starts) | set(ends):
        st_, en = starts.get(b), ends.get(b)
        running = bool(st_ and (not en or str(en["at"]) < str(st_["at"])))
        cur = st_ if running else en
        last[b] = {"at": cur["at"], "routine": cur.get("routine"), "ok": None if running else en.get("ok"), "running": running,
                   "started_at": (st_ or {}).get("at"), "finished_at": (en or {}).get("at"),
                   "note": _cut(DL.redact(str(cur.get("note") or "")), 140) or None}
    return last


def all_heartbeats() -> dict:
    """Newest check-in per bot from the routine cards and (if ever written) the heartbeat file."""
    a, b = tick_heartbeats(), board_heartbeats()
    return {k: max([x for x in (a.get(k), b.get(k)) if x], key=lambda x: str(x.get("at") or "")) for k in set(a) | set(b)}


def live_activity(now) -> dict:
    """v185: what each bot (and the planner) just did, read straight from the files the write tools change (cards and their
    history, raised questions, posts, check-ins, extra events), so Conquer shows a write within seconds instead of 2-5 min.
    Recomputed only when one of those files changes."""
    key = watch_key()
    if _LIVE_MEM.get("act_key") == key and (time.time() - _LIVE_MEM.get("act_t", 0)) < 30:
        return _LIVE_MEM["act"]
    cut = _iso(now - timedelta(days=2))
    acts = {b: [] for b in list(BOT_LABEL) + ["planner"]}

    def who(rid):
        m = _RID.search(str(rid or ""))
        if not m and str(rid or "").startswith(("cos-", "wk-plan-", "chief-")):   # v230: the Chief of Staff's own writes
            return "chief"
        return m.group(1) if m else ("planner" if str(rid or "").startswith("autoloop") else None)

    def add(b, at, kind, text, test=None, fail=False):
        if b in acts and at and str(iso(at) or "") >= cut:
            acts[b].append({"at": iso(at), "kind": kind, "text": _cut(DL.redact(str(text)), 160), "test": test, **({"fail": True} if fail else {})})
    for t in _raw_board():
        title = _cut(t.get("title"), 100)
        nchk = len(t.get("done_checks") or [])
        for h in (t.get("history") or [])[-12:]:
            b = who(h.get("request_id"))
            if not b:
                continue
            ch = h.get("changes") or {}
            to = (ch.get("status") or {}).get("to")
            hb = _HB.search(str(h.get("request_id") or ""))
            if str(t.get("title") or "").startswith(ROUTINE_PREFIX) and not hb:
                continue   # creating the daily routine card is not news
            if hb:
                note = re.sub(r"^(start|finish|failed?)\s*:\s*", "", str(h.get("reason") or ""), flags=re.I)
                rt = hb.group(3).replace("_", " ")
                word = {"start": "Started", "finish": "Finished", "fail": "Failed"}[hb.group(2)]
                add(b, h.get("at"), "heartbeat", f"{word} {rt}" + (f": {note}" if note else ""), (t.get("links") or {}).get("test_id"),
                    hb.group(2) == "fail")
                continue
            if h.get("action") == "create":
                txt = f"Planned “{title}”" + (f" for {ch['scheduled_date']['to']}" if (ch.get("scheduled_date") or {}).get("to") else "")
            elif to == "in_progress":
                txt = f"Started “{title}”"
            elif to == "done":
                txt = f"Done: “{title}”"
            elif to:
                txt = f"Moved “{title}” to {LABEL_ST.get(to, to)}"
            elif "done_checks" in ch:
                d = sum(1 for c in (ch["done_checks"].get("to") or []) if c.get("done"))
                txt = f"Ticked {d}/{len(ch['done_checks'].get('to') or []) or nchk} checks on “{title}”"
            else:
                txt = f"Updated “{title}”"
            add(b, h.get("at"), "card", txt, (t.get("links") or {}).get("test_id"))
    for it in (DL._read_json(INBOX, {"items": []}) or {}).get("items") or []:
        add(who(str(it.get("request_id") or "").split(":", 1)[-1]) or str(it.get("bot") or "").lower(), it.get("at"), "question",
            f"Asked you: “{_cut(it.get('question'), 110)}”", it.get("test_id"))
    for p in (DL._read_json(POSTS, {"posts": []}) or {}).get("posts") or []:
        st = p.get("status")
        verb = "Posted" if st == "published" else ("Scheduled" if st in ("scheduled", "queued", "uploading") else f"Post {st}:")
        add(who(p.get("request_id")), p.get("at") or p.get("sent_at"), "post", f"{verb} a Reel for {_test_no(p.get('test_id')) or 'an account'}",
            p.get("test_id"), st == "failed")
    for h in DL._tail_jsonl(HEARTBEATS, 400):
        b = str(h.get("bot") or "")
        if h.get("finished_at"):
            add(b, h["finished_at"], "heartbeat", f"Finished {h.get('routine')}" + (" (failed)" if h.get("ok") is False else "")
                + (f": {h['note']}" if h.get("note") else ""), h.get("test_id"), h.get("ok") is False)
        elif h.get("started_at"):
            add(b, h["started_at"], "heartbeat", f"Started {h.get('routine')}" + (f": {h['note']}" if h.get("note") else ""), h.get("test_id"))
    for e in DL._tail_jsonl(EVENTS, 400):
        if e.get("kind") != "heartbeat":
            add(str(e.get("bot") or ""), e.get("at"), str(e.get("kind") or "event"), e.get("title") or e.get("kind"), e.get("test_id"), e.get("ok") is False)
    try:
        db = sqlite3.connect(f"file:{DL.QUEUE}?mode=ro", uri=True, timeout=2)
        cols = {r[1] for r in db.execute("pragma table_info(jobs)")}
        if "idem_key" in cols:
            for jid, k, at in db.execute("select job_id, idem_key, created_at from jobs where created_at>?", (time.time() - 2 * 86400,)):
                add(who(k), at, "job", f"Sent a Reel job ({jid})")
        db.close()
    except sqlite3.Error:
        pass
    for b in acts:
        acts[b].sort(key=lambda a: a["at"] or "", reverse=True)
        acts[b] = acts[b][:8]
    _LIVE_MEM.update(act_key=key, act=acts, act_t=time.time())
    return acts


LABEL_ST = {"planned": "Planned", "in_progress": "In progress", "waiting": "Waiting", "blocked": "Blocked", "done": "Done", "cancelled": "Cancelled"}


def plans(now) -> dict:
    """v185 Today's plan per bot (ICT day), straight from the board: doing now, next up (≤2), planned today, done today."""
    today = now.astimezone(_ICT_Z).date().isoformat()
    out = {}
    for b in BOT_LABEL:
        mine = [t for t in _raw_board() if t.get("owner") == b or (b == "chief" and t.get("owner") in ("ai", "codex"))]
        doing = sorted([t for t in mine if t.get("status") == "in_progress"], key=lambda t: str(t.get("updated_at") or ""), reverse=True)
        work = [t for t in mine if not str(t.get("title") or "").startswith(ROUTINE_PREFIX)]
        nxt = sorted([t for t in work if t.get("status") in ("planned", "waiting", "blocked")
                      and (not t.get("scheduled_date") or str(t["scheduled_date"]) <= today)],
                     key=lambda t: (str(t.get("scheduled_date") or "9999"), str(t.get("created_at") or "")))
        done = [t for t in work if t.get("status") == "done" and _ict_day(t.get("done_at")) == today]
        planned = [t for t in work if t.get("scheduled_date") == today and t.get("status") != "cancelled"]
        slim = lambda t: {"id": t.get("id"), "title": _cut(DL.redact(str(t.get("title") or "")), 90), "status": t.get("status"),
                          "checks": (f"{sum(1 for c in t.get('done_checks') or [] if c.get('done'))}/{len(t.get('done_checks') or [])}"
                                     if t.get("done_checks") else None), "date": t.get("scheduled_date")}
        out[b] = {"now": slim(doing[0]) if doing else None, "next": [slim(t) for t in nxt[:2]], "next_n": len(nxt),
                  "planned_today": len(planned), "done_today": len(done)}
    return out


def _live_tasks(cached: list) -> list:
    """The cached open-task list (2 min old) corrected by the raw board, so Needs-you cards appear at once."""
    raw = {t.get("id"): t for t in _raw_board()}
    out = []
    for t in cached:
        r = raw.get(t.get("id"))
        if r and r.get("status") in ("done", "cancelled"):
            continue
        out.append({**t, **({"status": r.get("status"), "title": DL.redact(str(r.get("title") or ""))[:160], "owner": r.get("owner")} if r else {})})
    known = {t.get("id") for t in out} | {t.get("id") for t in cached}
    for i, r in raw.items():
        if i not in known and r.get("status") not in ("done", "cancelled"):
            out.append({"id": i, "owner": r.get("owner"), "status": r.get("status"), "title": DL.redact(str(r.get("title") or ""))[:160],
                        "updated_at": iso(r.get("updated_at")), "created_at": iso(r.get("created_at")), "scheduled_date": r.get("scheduled_date"),
                        "overdue": False})
    return out


def _fix_test(t: dict) -> dict:
    """v185: a Production record's gate PASS means "Production is active", not "passed": it is not a finished Test.
    v231: a Test with a recorded decision shows its follow-on (core/auto_verdict.py), never "Decision due"."""
    if t.get("stage") == "production" and t.get("status") == "passed":
        return {**t, "status": "running"}
    try:
        import auto_verdict as AV
        fo = AV.follow_on_text(t.get("id"))
    except Exception:
        fo = None
    if fo:
        t = {**t, "follow_on": fo["text"], "decision": fo.get("decision")}
        if t.get("status") in ("decision_due", "reading", "posting", None):
            t["status"] = ("discarded" if fo.get("decision") == "NO_RESULT"   # fix1201: no result = finished, never passed or failed
                           else "failed" if fo.get("decision") in ("REPLACE", "FAIL", "PARK", "V2") else "passed")
        t.pop("decide_at", None)
    return t


_SWR = {}
_SWR_LOCKS = {}
SWR_MAX_STALE = 180.0   # [PC Claude 2026-11-07, swr-bg-v1] oldest answer served while a fresh one is built


def swr(key: str, ttl: float, build):
    """[PC Claude 2026-11-07, dashboard speed] One shared answer per key for ttl seconds. Expired: the last answer is served at
    once while one caller rebuilds; nobody waits behind a second build. The first build of a cold process is waited for."""
    # [PC Claude 2026-11-07, swr-bg-v1] an expired answer younger than SWR_MAX_STALE is returned at once and ONE background
    # thread rebuilds it (before, the caller that found it expired waited the whole rebuild: Control 7-11 s, summary 7-13 s).
    # No answer yet, or one older than SWR_MAX_STALE: wait for a fresh build (shared with a build already running).
    lock = _SWR_LOCKS.setdefault(key, threading.Lock())
    c = _SWR.get(key)
    if c is not None and time.time() - c[0] < ttl:
        return c[1]
    if c is not None and time.time() - c[0] < SWR_MAX_STALE:
        if lock.acquire(blocking=False):
            def _bg():
                try:
                    _SWR[key] = (time.time(), build())
                except Exception as exc:  # noqa: BLE001  (the stale answer stays; the next caller tries again)
                    print(f"swr {key} rebuild failed: {type(exc).__name__}: {str(exc)[:160]}", file=__import__("sys").stderr)
                finally:
                    lock.release()
            threading.Thread(target=_bg, daemon=True, name=f"swr-{key}").start()
        return c[1]
    with lock:
        c = _SWR.get(key)
        if c is None or time.time() - c[0] >= ttl:
            c = (time.time(), build())
            _SWR[key] = c
        return c[1]


def summary() -> dict:
    """[PC Claude 2026-11-07] Shared for 20 s (the Live page, the Conquer top bar and every open tab poll it)."""
    return swr("summary", 20, _summary_uncached)


def _summary_uncached() -> dict:
    t0 = time.time()
    now = _now()
    C = dict(_cache())
    try:
        live = live_activity(now)
        C["bot_activity"] = {b: v for b, v in live.items() if b in BOT_LABEL}
        C["heartbeats"] = all_heartbeats()
        C["tasks"] = _live_tasks(C.get("tasks") or [])
        C["plans"] = plans(now)
    except Exception as exc:   # never lose the page over the live overlay: fall back to the 2-min cache
        C.setdefault("source_errors", []).append(f"live overlay: {str(exc)[:120]}")
    st, st_err, caps, caps_err, br, ingest, health = _live()
    agents = build_agents(C, st, caps, br, ingest, now)
    queue = build_queue(C, st, caps, br, ingest, health, now)
    tests = [{k: t.get(k) for k in ("id", "no", "stage", "status", "account", "published", "total", "usr", "usr_target", "reach", "reach_floor",
                                    "pvr", "pvr_target", "gate", "next", "decide_at", "waiting_reach", "read_h", "first_failed", "error",
                                    "min_views", "low_views", "counting_reels", "sample_size", "cluster", "format", "follow_on", "decision")}
             | ({"ecs": t.get("ecs")} if t.get("status") not in FINISHED else {})
             for t in map(_fix_test, C.get("tests") or [])
             if t.get("stage") != "production"]   # v185: Production lives on the Stage B card, not the Tests board
    am = st.get("autopilot_mode") or {}
    srcs = {
        "cache": {"age_s": _age_s(C.get("built_at")), "every_s": INTERVAL_S["cache"]},
        "tests": {"age_s": _age_s(C.get("heavy_at") or C.get("built_at")), "every_s": INTERVAL_S["tests"]},
        "autopilot": {"age_s": 0 if st else None, "every_s": INTERVAL_S["autopilot"], "error": st_err},
        "caps": {"age_s": _age_s(caps.get("snapshot_at")), "every_s": INTERVAL_S["caps"], "error": caps_err},
        "bridge": {"age_s": 0 if not br.get("error") else None, "every_s": INTERVAL_S["bridge"], "error": br.get("error")},
        "reader": {"age_s": _age_s((ingest or {}).get("received_at")), "every_s": INTERVAL_S["reader"]},
        "health": {"age_s": _age_s((health or {}).get("checked_at")), "every_s": INTERVAL_S["health"]},
    }
    try:   # v230 Inbox (CEO / COO) + health line + ops (Production timeline, test rows, auto-handled counts)
        ib = inbox(queue)
    except Exception as exc:  # noqa: BLE001
        ib = {"ceo": [], "coo": [], "parked": 0, "needs": {"ceo": 0, "coo": 0}, "error": str(exc)[:160]}
    ops = DL._read_json(STATE / "ops_summary.json", {}) or {}
    health = health_line(agents)
    ans = answer_line(queue, agents)
    ans.update(text=(f"{ib['needs']['ceo']} decision{'s' if ib['needs']['ceo'] != 1 else ''} need{'s' if ib['needs']['ceo'] == 1 else ''} you · "
                     if ib["needs"]["ceo"] else "Nothing needs you · ") + health["text"],
               level="bad" if health["level"] == "bad" else ("warn" if ib["needs"]["ceo"] or health["level"] == "warn" else "ok"))
    ans.setdefault("counts", {})["need"] = ib["needs"]["ceo"]
    out = {"as_of": _iso(now), "answer": ans, "queue": queue, "agents": agents, "tests": tests,
           "inbox": ib, "health": health, "ops": {"production": ops.get("production") or {"rows": [], "next": None},
                                                  "tests": ops.get("tests") or [], "auto": ops.get("auto_handled") or {},
                                                  "built_at": ops.get("built_at"), "policy": ops.get("policy")},
           "production": C.get("production") or {"groups": [], "accounts": []},
           "spend": _money_line(st, caps), "handles": C.get("handles") or {},
           "mode": {"rules": "live" if st.get("mode") == "live" else "preview", "autopilot_on": bool(am.get("on"))},
           "sources": srcs, "source_errors": (C.get("source_errors") or []) + [e for e in (st_err, caps_err) if e]}
    out["build_ms"] = round((time.time() - t0) * 1000)
    return DL.redact(out)


def agents_view() -> dict:
    s = summary()
    return {"as_of": s["as_of"], "agents": s["agents"], "sources": s["sources"]}


def timeline(hours: float = 24) -> dict:
    """Per agent over the last N hours: status bands from the history file and dots for runs and actions."""
    now = _now()
    since = now - timedelta(hours=max(1.0, min(float(hours or 24), 168)))
    cut = _iso(since)
    bands = {k: [] for k, _ in AGENTS}
    for ln in DL._tail_jsonl(HISTORY, int(hours * 60) + 120):
        if ln.get("v") != 2 or str(ln.get("at") or "") < cut:
            continue
        for k, s in (ln.get("agents") or {}).items():
            b = bands.setdefault(k, [])
            if b and b[-1]["status"] == s:
                b[-1]["to"] = ln["at"]
            else:
                b.append({"from": ln["at"], "to": ln["at"], "status": s})
    C = _cache()
    dots = {k: [] for k, _ in AGENTS}
    for b, acts in (C.get("bot_activity") or {}).items():
        dots[b] = [{"at": a["at"], "text": a["text"], "fail": False} for a in acts if str(a.get("at") or "") >= cut]
    st, _ = DL.guarded("autopilot status", __import__("autoloop").status)
    for a in (st or {}).get("actions") or []:
        if str(a.get("at") or "") >= cut:
            dots["planner"].append({"at": iso(a.get("at")), "text": f"{a.get('code')} on {_test_no(a.get('test_id'))}", "fail": bool(a.get("error"))})
    runs = sorted({ln.get("planner_last_run") for ln in DL._tail_jsonl(HISTORY, int(hours * 60) + 120) if ln.get("v") == 2 and ln.get("planner_last_run")})
    for r in runs:
        if str(r) >= cut:
            dots["planner"].append({"at": iso(r), "text": "Hourly check", "fail": False, "run": True})
    try:
        db = sqlite3.connect(f"file:{DL.QUEUE}?mode=ro", uri=True, timeout=5)
        for jid, ts, kind in db.execute("select job_id, ts, kind from events where ts>? and kind in ('claimed','completed','failed','blocked','cancelled') order by id",
                                        (since.timestamp(),)):
            dots["worker"].append({"at": iso(ts), "text": f"Job {jid}: {kind}", "fail": kind in ("failed", "blocked")})
        db.close()
    except sqlite3.Error:
        pass
    for r in (DL._read_json(DL.INGEST, {}) or {}).get("runs") or []:
        if str(iso(r.get("at")) or "") >= cut:
            dots["reader"].append({"at": iso(r.get("at")), "text": f"Read {(r.get('counts') or {}).get('read', 0)} of {r.get('reels')}", "fail": bool(r.get("stop_reason"))})
    have_history = any(bands.values())
    return DL.redact({"as_of": _iso(now), "from": cut, "to": _iso(now), "hours": hours,
                      "lanes": [{"key": k, "label": l, "bands": bands.get(k) or [], "dots": sorted(dots.get(k) or [], key=lambda d: d["at"] or "")}
                                for k, l in AGENTS],
                      "note": None if have_history else "History starts with the first v2 tick; status bands fill in from then."})


_ICT = ZoneInfo("Asia/Ho_Chi_Minh")
_SRV = ZoneInfo("Europe/Berlin")
_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _sched_ict(text):
    """v3: 'daily 04:30 CET' / 'Mon 09:05 CET' -> ICT (the server clock is CET/CEST)."""
    def one(m):
        day, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
        base = _now().astimezone(_SRV).date()
        if day:
            base = base + timedelta(days=(_DAYS.index(day) - base.weekday()) % 7)
        d = datetime(base.year, base.month, base.day, hh, mm, tzinfo=_SRV).astimezone(_ICT)
        return (f"{_DAYS[d.weekday()]} " if day else "") + d.strftime("%H:%M") + " ICT"
    return re.sub(r"\b(?:(Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?(\d{1,2}):(\d\d) (?:CET|CEST)\b", one, str(text or ""))


def systems() -> dict:
    C = _cache()
    sysd = C.get("systemd") or {}
    sysd = {**sysd, "timers": [{**t, "schedule": _sched_ict(t.get("schedule"))} for t in sysd.get("timers") or []]}
    br = DL.src_bridge()
    return DL.redact({"as_of": _iso(_now()), "age_s": _age_s(C.get("built_at")), "timers": sysd.get("timers") or [],
                      "services": sysd.get("services") or [], "tracebacks_24h": sysd.get("tracebacks_24h"),
                      "pcs": [{"pc": p["pc"], "label": p.get("label"), "online": p.get("online"), "last_seen": p.get("last_seen")} for p in br.get("pcs") or []],
                      "errors": C.get("errors") or [], "research": C.get("research"),
                      "build_s": C.get("build_s"), "cpu_s": C.get("cpu_s")})


# ---------------------------------------------------------------- stream (Server-Sent Events)
STREAM_SLOTS = threading.BoundedSemaphore(5)
STREAM_MAX_S = 600


def _digest(s: dict) -> str:
    core = {k: s.get(k) for k in ("answer", "queue", "agents", "tests", "spend", "mode", "inbox", "health", "ops")}   # agents carry plan + recent
    for a in core.get("agents") or []:
        a["recent"] = [(r.get("at"), r.get("text")) for r in a.get("recent") or []][:3]   # v185: a new action is a change
    return hashlib.sha1(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def stream(write, max_s: float = STREAM_MAX_S, check_s: float = 5, ping_s: float = 15) -> str:
    """Push a 'summary' event whenever the summary changes (checked every 5 s), a comment every 15 s, and close after 10 min
    so the browser reconnects. write(bytes) raises when the client goes away. At most 5 streams at once."""
    if not STREAM_SLOTS.acquire(blocking=False):
        try:
            write(b"event: busy\ndata: {}\n\n")   # the page falls back to polling every 5 s
        except OSError:
            pass
        return "busy"
    try:
        write(b"retry: 5000\n\n")
        end, last_hash, last_ping = time.time() + max_s, None, time.time()
        last_key, last_check = None, 0.0
        while time.time() < end:
            key = watch_key()   # v185: a bot write changes one of these files: push within ~1 s
            if key != last_key or time.time() - last_check >= check_s:
                last_key, last_check = key, time.time()
                s = summary()
                h = _digest(json.loads(json.dumps(s, default=str)))
                if h != last_hash:
                    write(b"event: summary\ndata: " + json.dumps(s, default=str, ensure_ascii=False).encode("utf-8") + b"\n\n")
                    last_hash = h
            if time.time() - last_ping >= ping_s:
                write(b": ping\n\n")
                last_ping = time.time()
            time.sleep(1)
        write(b"event: bye\ndata: {}\n\n")
        return "closed"
    except (BrokenPipeError, ConnectionResetError, OSError):
        return "gone"
    finally:
        STREAM_SLOTS.release()


def http_get(name: str, q: dict) -> tuple[dict, int]:
    name = name.strip("/")
    one = lambda k: (q.get(k) or [None])[0]
    if name == "summary":
        return summary(), 200
    if name == "agents":
        return agents_view(), 200
    if name == "timeline":
        try:
            h = float(one("hours") or 24)
        except ValueError:
            h = 24
        return timeline(h), 200
    if name == "systems":
        return systems(), 200
    return {"error": "unknown view"}, 404
