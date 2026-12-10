"""Failure log (PC Claude 2026-11-06; Vincent approved build b14: "every failure is logged with its cause; each week the top
cause gets one fix or rule").

Every 2 hours it collects new failures into state/failure_log.json (deduplicated by source key):
  - bridge Reel jobs that ended failed / blocked (the job's own reason),
  - hole.fm health alerts (services down, jobs that keep failing, backups, spend),
  - autopost errors and Reels it leaves waiting,
  - System Tracker root causes (one entry per cause per day).
Mondays from 09:00 ICT it puts ONE card on the Chief of Staff's board: last week's top cause, how often, examples, and the ask:
pick one fix or one rule this week (the Coder builds it). Reads only, except that card and its own file.
Run: python -m core.failure_log [--dry]
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
LOG = STATE / "failure_log.json"
ICT = ZoneInfo("Asia/Bangkok")
BRIDGE_DB = "/var/lib/dot-bridge/queue.sqlite"
HEALTH = Path("/var/lib/holefm-health/status.json")
WORDS = 'Vincent approved build b14 (PC Claude chat, 2026-11-06): "every failure is logged with its cause; each week the top cause gets one fix or rule"'


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, data) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def bucket(text: str) -> str:
    """A short, stable cause name: ids, numbers, links and paths removed, first clause kept."""
    t = re.sub(r"https?://\S+|/[\w./-]+|\b[0-9a-f]{8,}\b|\bjob-[\w-]+|\bEC[\w-]+|\bcamp_\d+|\d+(\.\d+)?", " ", str(text or ""))
    t = re.sub(r"[#*`_]+", " ", t)
    t = re.split(r"[.;:\n(]", re.sub(r"\s+", " ", t).strip(), maxsplit=1)[0].strip()
    return (t[:90] or "unknown").lower()


def collect(now: datetime) -> list[dict]:
    out = []
    try:   # 1. bridge jobs that ended failed / blocked in the last 2 days
        c = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True)
        since = (now - timedelta(days=2)).timestamp()
        for jid, state, upd, res in c.execute("select job_id, state, updated_at, result from jobs where state in ('failed','blocked') and updated_at >= ?", (since,)):
            try:
                r = json.loads(res or "{}")
            except ValueError:
                r = {"reason": str(res)[:200]}
            reason = str(r.get("reason") or "")
            detail = r.get("details") if isinstance(r.get("details"), (list, str)) else ""
            if reason == "deliverables_missing":
                cause = "job ended with no final file"
            elif reason in ("claude_blocked", "GrokFailed", "agent_unavailable") and detail:
                cause = "job blocked: " + bucket(detail if isinstance(detail, str) else " ".join(map(str, detail)))
            else:
                cause = "job " + bucket(reason)
            out.append({"key": f"job:{jid}:{state}", "source": "Reel job", "cause": cause,
                        "detail": f"{jid} {state}: {reason} {str(detail)[:200]}", "at": _iso(datetime.fromtimestamp(float(upd), timezone.utc))})
    except Exception as exc:  # noqa: BLE001
        out.append({"key": f"collector:bridge:{now.date()}", "source": "failure log", "cause": "bridge queue unreadable", "detail": str(exc)[:200], "at": _iso(now)})
    day = now.astimezone(ICT).date().isoformat()
    for a in (_load(HEALTH, {}) or {}).get("alerts") or []:   # 2. health alerts (one per alert per day)
        out.append({"key": f"health:{a.get('id')}:{day}", "source": "health check", "cause": bucket(a.get("title")), "detail": str(a.get("detail"))[:200], "at": _iso(now)})
    ap = _load(STATE / "autopost.json", {}) or {}   # 3. autopost
    for e in (ap.get("last") or {}).get("errors") or []:
        out.append({"key": f"autopost:{e.get('rv_id')}:{day}", "source": "autopost", "cause": bucket(e.get("error")), "detail": f"{e.get('rv_id')}: {e.get('error')}"[:200], "at": _iso(now)})
    tr = _load(STATE / "system_tracker.json", {}) or {}   # 4. tracker root causes
    causes = tr.get("causes") or {}
    for cz in (causes.get("top") or []) + (causes.get("more") or []):
        out.append({"key": f"tracker:{cz.get('check')}:{day}", "source": "System Tracker", "cause": str(cz.get("title") or cz.get("check"))[:90].lower(),
                    "detail": str(cz.get("face") or "")[:200], "at": _iso(now)})
    return out


REASON_WORDS = "Vincent 2026-11-09: \"close the loop\"; rejected Reels and notes reviewed once a week to improve the system"
CARD_MAX = 7000        # task_update refuses over 8000
MIN_SAMPLE = 30        # GUESS from the PDFs' 30-viewed examples: a step with fewer inputs is too small to judge
# launch1202 (#14, PC Claude under Vincent's Dec 2 delegation): a step's sample is the one on record, R-KPI-GUIDE: no pass or fail on a
# try before 3,000 views (the reach -> profile visits step); a near miss holds until 300 profile visits (the profile visits -> link taps
# step). Steps no rule sizes keep MIN_SAMPLE (GUESS).
STEP_SAMPLE = {"reach": 3000, "profile_visits": 300}
VERDICT_VIEWS = 250000  # core/polaris.py: per-1M reads need this many views
FUNNEL = (("Profile visits", "reach", "profile_visits", 2.5, "Strategist"),
          ("Link taps", "profile_visits", "link_taps", 30, "COS read, no tests while Growth is stopped"),
          ("Bridge clicks", "bridge_visits", "bridge_clicks", 90, "COS read, no tests while Growth is stopped"),
          ("Reached Stacked", "bridge_clicks", "stacked_visitors", 90, "COS read, no tests while Growth is stopped"),
          ("Subscribers", "stacked_visitors", "subscribers", 12, "COS read, no tests while Growth is stopped"))


def rejections(since: datetime) -> dict:
    """What people sent back this week, and frames the final check stopped. Reads only; a missing file is an empty week."""
    rows, by, notes = [], Counter(), []
    try:
        lines = (STATE / "review_log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if (r.get("at") or "") < _iso(since) or not re.search(r"fix|reject|sendback", str(r.get("action"))):
            continue
        rows.append(r)
        for w in r.get("reasons") or ["no reason ticked"]:
            by[w] += 1
        if str(r.get("note") or "").strip():
            notes.append(f"{r.get('person')}, {r.get('action')}: {str(r.get('note')).strip()[:120]}")
    fr = (_load(STATE / "usr_frame.json", {}) or {}).get("log") or []
    frames = [str(e.get("why"))[:160] for e in fr if (e.get("at") or "") >= _iso(since) and e.get("event") == "flagged" and e.get("flag") == "usr_frame_final_failed"]
    return {"n": len(rows), "by": by, "notes": notes, "frames": frames}


def funnel_read() -> dict:
    """The funnel by step: Polaris first, then the tightest step with enough sample. Refuses to name a step on too little data."""
    c = _load(STATE / "funnel_period_cache.json", {}) or {}
    keys = sorted(k for k in c if k.startswith("funnel-period.v2|30|"))
    if not keys:
        return {"ok": False, "text": "FUNNEL: no funnel numbers available, so no read this week."}
    p = c[keys[-1]][1] or {}
    v = (p.get("total") or {}).get("values") or {}
    rows, tight = [], None
    for name, a, b, target, owner in FUNNEL:
        x, y = v.get(a) or 0, v.get(b) or 0
        rate = round(100 * y / x, 2) if x else None
        rows.append(f"{name} {y:g} of {x:g} = {rate if rate is not None else '-'}% (target {target}%)")
        if x >= STEP_SAMPLE.get(a, MIN_SAMPLE) and rate is not None and rate < target and (tight is None or rate / target < tight[0]):
            tight = (rate / target, name, owner)
    views = v.get("views") or 0
    head = f"FUNNEL, Production, last 30 days, {v.get('posts') or 0:g} Reels: {views:g} of the {VERDICT_VIEWS:,} views a verdict needs. " + "; ".join(rows) + ". "
    if views >= VERDICT_VIEWS and (v.get("subscribers") or 0) / views * 1e6 >= 400:
        return {"ok": True, "tight": None, "text": head + "Subscribers per 1M is on target: change nothing."}
    if not tight:
        return {"ok": True, "tight": None, "text": head + "Every step under target is short of its sample (3,000 views, 300 profile visits: R-KPI-GUIDE; "
                f"{MIN_SAMPLE} for the later steps): too small to judge, change nothing."}
    note = "" if views >= VERDICT_VIEWS else " Early read, not a verdict: watch it, don't change anything for it yet."
    return {"ok": True, "tight": tight[1], "text": head + f"Tightest step with enough sample: {tight[1]}. Owner: {tight[2]}.{note}"}


def other_loops(now: datetime) -> str:
    """The loops that have their own owner: the card only shows whether they ran and what's stuck. A read that fails says so and costs nothing."""
    out = []
    try:
        import source_yield as SY
        y = SY.build()
        rows = [c for c in y.get("creators") or [] if (c.get("reels") or 0) >= 3 and (c.get("ecs") or 0) >= 2]   # source sample: never on one Reel
        best = sorted(rows, key=lambda c: -(c.get("usr_pct") or 0))[:2]
        out.append(f"SOURCES: {y.get('mapped_by_reel_url', 0)} Reels mapped by link, {y.get('unmapped_reels', 0)} can't be traced to a source. "
                   + ("Best US share: " + ", ".join(f"{c.get('creator')} {c.get('usr_pct')}% on {c.get('reels')} Reels" for c in best) + ". " if best else "Too few to compare. "))
    except Exception:  # noqa: BLE001
        out.append("SOURCES: could not read source results. ")
    u = _load(STATE / "usr_lessons.json", {}) or {}
    run = (u.get("runs") or [{}])[-1]
    age = None
    try:
        age = (now - datetime.fromisoformat(str(run.get("at")).replace("Z", "+00:00"))).days
    except ValueError:
        pass
    out.append(f"CUES: the Analyst's weekly read ran {age} days ago, {run.get('measured_reels')} Reels measured, {run.get('changes')} changes. " if age is not None and age <= 8 else "CUES: the Analyst's weekly cue read has not run in over 8 days. ")
    reads = (_load(STATE / "market_desire.json", {}) or {}).get("reads") or {}
    reads = list(reads.values()) if isinstance(reads, dict) else reads
    stamps = [str(r.get("saved_at") or r.get("read_at") or r.get("at") or r.get("updated_at") or "") for r in reads if isinstance(r, dict)]
    last = max(stamps) if any(stamps) else ""
    try:   # market-align-1112: say who owns the reads now
        import market_desire as _MD
        _who = "The Market bot owns competitor reads (cards + weekly memo)." if _MD.market_owns() else "The Analyst reads up to 5 due competitors in Monday Routine C until the Market bot goes live."
    except Exception:  # noqa: BLE001
        _who = "The Analyst reads up to 5 due competitors in Monday Routine C."
    out.append(f"MARKET: {len(reads)} competitor reads, newest {last[:10] or 'unknown'}. {_who} ")
    w = _load(STATE / "wake_items.json", {}) or {}
    rows = w.get("items") if isinstance(w, dict) else w
    rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
    wait = [r for r in rows if isinstance(r, dict) and r.get("state") == "ready"]
    if wait:
        by = Counter(r.get("bot") for r in wait)
        oldest = min(str(r.get("ready_since") or r.get("created_at") or "9") for r in wait)
        out.append(f"WAKES: {len(wait)} items waiting, " + ", ".join(f"{b} {k}" for b, k in by.most_common(4)) + f", oldest since {oldest[:16]}. Limits are Vincent's: if the same work keeps waiting, bring him the number. ")
    return "".join(out)


def helped(d: dict, week: str, cnt: Counter) -> str:
    """Did last week's pick work? Compares the cause it was picked for, this week."""
    prev = sorted(k for k in (d.get("cards") or {}) if k < week)
    if not prev:
        return ""
    c = d["cards"][prev[-1]]
    now_n = cnt.get(c.get("top"), 0)
    verdict = "down: keep the fix" if now_n < (c.get("n") or 0) else "not down: change the fix or go back to what was there before"
    st = None
    try:
        import lessons_weekly as LW
        st = LW.card_state(c.get("card"))
    except Exception:  # noqa: BLE001
        pass
    if st and st not in ("done", "cancelled"):
        return f"LAST WEEK: top cause '{str(c.get('top'))[:70]}' was {c.get('n')} and is {now_n} now, but that card was never closed, so nobody picked a fix and this says nothing about one. "
    return f"LAST WEEK: top cause '{str(c.get('top'))[:70]}' was {c.get('n')} and is {now_n} now, {verdict}. "


def weekly_card(d: dict, now: datetime, dry: bool) -> dict | None:
    loc = now.astimezone(ICT)
    if loc.weekday() != 0 or loc.hour < 5:   # before the COS Monday 08:30 ICT routine; the timer runs every 2 h
        return None
    week = (loc.date() - timedelta(days=7)).isoformat()
    if (d.get("cards") or {}).get(week):
        return None
    since = now - timedelta(days=7)
    rows = [e for e in d.get("events") or [] if (e.get("at") or "") >= _iso(since)]
    rej = rejections(since)
    if not rows and not rej["n"] and not rej["frames"]:
        return None
    cnt = Counter(e["cause"] for e in rows)
    top, n = cnt.most_common(1)[0] if rows else ("none logged", 0)
    fr = funnel_read()
    ex = [e["detail"] for e in rows if e["cause"] == top][:3]
    title = f"Monday loop, week of {week}: {n}x '{top[:50]}', {rej['n']} rejections. One owner, one fix"
    rej_text = (f"REJECTIONS: {rej['n']} sent back, by reason: " + ", ".join(f"{w} {k}" for w, k in rej["by"].most_common(6)) + ". Notes: " + " | ".join(rej["notes"][:14]) + ". "
                if rej["n"] else "REJECTIONS: none this week. ")
    if rej["frames"]:
        rej_text += f"FRAME FAILS: {len(rej['frames'])}, e.g. {rej['frames'][0]} "
    head = helped(d, week, cnt) + (f"FAILURES: {len(rows)} logged, {len(cnt)} causes. Top: '{top}' ({n} times). Next: " + "; ".join(f"{c} ({k})" for c, k in cnt.most_common(4)[1:]) + ". Examples: " + " | ".join(ex) + ". " if rows else "FAILURES: none logged. ")
    ask = ("ASK: sort the rejections: a mistake (fake face, captions, wrong woman) gets a fix or a check; a brand call goes into Brand Core once; a guess about what sells becomes a test, never a rule from one person's note. "
           "Then pick ONE owner and ONE fix for the week, and close this card with both. Next Monday's card shows whether it helped. Don't change a test that is still running. "
           f"{REASON_WORDS}. {WORDS}.")
    room = CARD_MAX - len(ask) - len(fr["text"]) - 2
    others = other_loops(now)
    room -= len(others) + 1
    details = (head + rej_text)[:max(room, 500)] + " " + fr["text"] + " " + others + " " + ask
    if dry:
        return {"title": title, "details": details, "dry": True}
    import auto_verdict as AV
    r = AV._card("custom", "chief", title, details, "", f"failurelog-{week}", True, links_ok=False)
    d.setdefault("cards", {})[week] = {"card": (r or {}).get("id"), "top": top, "n": n, "rejections": rej["n"], "frame_fails": len(rej["frames"]), "funnel_tight": fr.get("tight"), "at": _iso(now)}
    return r


def run(dry: bool = False) -> dict:
    now = _now()
    d = _load(LOG, {"events": [], "cards": {}})
    seen = {e["key"] for e in d.get("events") or []}
    new = [e for e in collect(now) if e["key"] not in seen]
    d["events"] = [e for e in (d.get("events") or []) + new if (e.get("at") or "") >= _iso(now - timedelta(days=60))]
    card = weekly_card(d, now, dry)
    d["updated_at"] = _iso(now)
    if not dry:
        _save(LOG, d)
    week = [e for e in d["events"] if (e.get("at") or "") >= _iso(now - timedelta(days=7))]
    return {"new": len(new), "week_total": len(week), "top_7d": Counter(e["cause"] for e in week).most_common(5), "card": card, "dry": dry}


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
