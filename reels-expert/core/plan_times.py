"""[PC Claude 2026-11-07] Vincent: "Nah we need cos and rosie to plan it" (after asking who planned the day planner's fixed times).

The COS sets Vincent's day times and Rosie (or the COS) sets Elle's, from their real calendars, instead of PC Claude's built-in
defaults. A bot puts ONE line at the start of the note of any wake ack (ops_update wake_ack):

  PLAN_TIMES <Vincent|Elle> <YYYY-MM-DD|default> windows=HH:MM-HH:MM[,HH:MM-HH:MM...] [checkin=HH:MM] [meetings=HH:MM]

  windows   the person's work blocks that day (1-4, each between 04:00 and 23:59, no overlap)
  checkin   the evening check-in time
  meetings  (Vincent's line only) the start of the shared weekly / monthly meeting slot
  sell      (Vincent's line only, optional, sell-1113 R-SELL-SHIFTS) his chat + sales shifts, HH:MM-HH:MM[,..] (1-3, outside his windows)
  sources   (Vincent's line only, optional) the start of his URGENT sourcing block, planned every day while source Reels are
            short (R-SOURCE-URGENT, srcurgent-1108); without it the planner puts it in the first free gap of his windows

hole.fm checks who may set whom (COS: Vincent only; Rosie: Elle only, Vincent 2026-11-07 "No rosie need to run elles time and cos run mine") and the times, and saves them in state/day_windows.json.
The 06:30 ICT day planner uses that day's line, else the person's "default" line, else the built-in defaults. A line for today
that arrives after today's plan was built re-times today's plan (the same cards). No model call. Run every 5 min:
  python -m core.plan_times apply | show | set --person Vincent --day default --windows 09:00-10:00 [--checkin 18:30] [--by ...]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
FILE = STATE / "day_windows.json"
LOCK = STATE / ".day_windows.lock"
WAKE = STATE / "wake_items.json"
ICT = ZoneInfo("Asia/Bangkok")
WHO = {"Vincent": {"chief"}, "Elle": {"rosie"}}   # Vincent 2026-11-07 ~23:58 ICT "No rosie need to run elles time and cos run mine"
RX = re.compile(r"PLAN_TIMES\s+(vincent|elle)\s+(\d{4}-\d{2}-\d{2}|default)\b([^\n]*)", re.I)
KV = re.compile(r"\b(windows|checkin|meetings|sources|sell)\s*=\s*([0-9:,\-\s]+?)(?=\s+[a-z]+\s*=|$|[;|.])", re.I)
WORDS = 'Vincent 2026-11-07 (PC Claude chat): "Nah we need cos and rosie to plan it"'


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hm(s: str) -> int:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"bad time {s!r} (use HH:MM)")
    return int(m.group(1)) * 60 + int(m.group(2))


def _fmt(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


def check(person: str, day: str, windows: list, checkin: str | None, meetings: str | None, sources: str | None = None,
          sell: str | None = None) -> dict:
    """Validated, normalised entry or ValueError with a plain reason."""
    if person not in WHO:
        raise ValueError("person must be Vincent or Elle")
    if day != "default":
        datetime.strptime(day, "%Y-%m-%d")
    if not 1 <= len(windows) <= 4:
        raise ValueError("give 1 to 4 windows")
    spans = []
    for a, z in windows:
        s, e = _hm(a), _hm(z)
        if not (4 * 60 <= s < e <= 23 * 60 + 59):
            raise ValueError(f"window {a}-{z} must start at 04:00 or later and end after it starts")
        spans.append((s, e))
    spans.sort()
    for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
        if s2 < e1:
            raise ValueError("windows overlap")
    out = {"windows": [[_fmt(s), _fmt(e)] for s, e in spans]}
    for k, v in (("checkin", checkin), ("meetings", meetings), ("sources", sources)):
        if v:
            n = _hm(v)
            if not 4 * 60 <= n <= 23 * 60 + 59:
                raise ValueError(f"{k} must be between 04:00 and 23:59")
            out[k] = _fmt(n)
    if meetings and person != "Vincent":
        raise ValueError("meetings= is set on Vincent's line only (the slot is shared)")
    if sources and person != "Vincent":
        raise ValueError("sources= is set on Vincent's line only (his URGENT sourcing block)")
    if sell:   # sell-1113 (R-SELL-SHIFTS): Vincent's chat + sales shifts, 1-3 spans, never inside a work window
        if person != "Vincent":
            raise ValueError("sell= is set on Vincent's line only (he sells; chat stays his)")
        ss = [w.strip().split("-") for w in str(sell).split(",") if w.strip()]
        if not 1 <= len(ss) <= 3 or any(len(w) != 2 for w in ss):
            raise ValueError("sell must look like 20:00-21:30 (1 to 3 shifts)")
        sp = sorted((_hm(a), _hm(z)) for a, z in ss)
        for a, z in sp:
            if not (4 * 60 <= a < z <= 23 * 60 + 59):
                raise ValueError("a sell shift must start at 04:00 or later and end after it starts")
            if any(a < e and s0 < z for s0, e in spans):
                raise ValueError("a sell shift overlaps a work window")
        if any(b[0] < a[1] for a, b in zip(sp, sp[1:])):
            raise ValueError("sell shifts overlap")
        out["sell"] = [[_fmt(a), _fmt(z)] for a, z in sp]
    return out


def parse(note: str) -> list[dict]:
    """Every PLAN_TIMES line in a note: [{person, day, windows, checkin, meetings}] or {error}."""
    out = []
    for m in RX.finditer(str(note or "")):
        person, day, rest = m.group(1).capitalize(), m.group(2).lower(), m.group(3)
        kv = {k.lower(): v.strip() for k, v in KV.findall(rest)}
        try:
            wins = [w.strip().split("-") for w in (kv.get("windows") or "").split(",") if w.strip()]
            if any(len(w) != 2 for w in wins):
                raise ValueError("windows must look like 09:00-10:00,14:00-14:30")
            ent = check(person, day, wins, kv.get("checkin"), kv.get("meetings"), kv.get("sources"), kv.get("sell"))
            out.append({"person": person, "day": day, **ent})
        except ValueError as exc:
            out.append({"person": person, "day": day, "error": str(exc)})
    return out


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".day_windows.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, FILE)


def times(person: str, day) -> dict | None:
    """The entry the planner uses for this person and day: the day's own line, else the default line, else None."""
    p = ((load().get("people") or {}).get(person) or {})
    key = day.isoformat() if hasattr(day, "isoformat") else str(day)
    return p.get(key) or p.get("default")


def _store(d: dict, rec: dict, by: str, src: str, now: datetime) -> None:
    ent = {k: rec[k] for k in ("windows", "checkin", "meetings", "sources", "sell") if rec.get(k)}
    ent.update(set_by=by, set_at=_iso(now), source=src)
    d.setdefault("people", {}).setdefault(rec["person"], {})[rec["day"]] = ent
    # keep the default + the last 21 dated lines per person
    p = d["people"][rec["person"]]
    dated = sorted(k for k in p if k != "default")
    for k in dated[:-21]:
        p.pop(k, None)


def _log(d: dict, line: dict) -> None:
    d["log"] = (d.get("log") or [])[-199:] + [line]


def apply_from_acks(now: datetime | None = None, replan: bool = True) -> dict:
    """Read new PLAN_TIMES lines from the bots' wake acks (wake_items.json last_ack notes) and save the valid ones."""
    now = now or _now()
    try:
        w = json.loads(WAKE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": "wake_items.json unreadable"}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    applied, refused, today_changed = [], [], False
    today = now.astimezone(ICT).date().isoformat()
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        seen = set(d.get("seen") or [])
        for it in items:
            la = it.get("last_ack") if isinstance(it, dict) else None
            if not la or "PLAN_TIMES" not in str(la.get("note") or "").upper():
                continue
            key = f"{it.get('id')}|{la.get('at')}"
            if key in seen:
                continue
            seen.add(key)
            bot = str(it.get("bot") or "")
            for rec in parse(la.get("note") or ""):
                base = {"at": _iso(now), "bot": bot, "person": rec["person"], "day": rec["day"], "item": it.get("id")}
                if rec.get("error"):
                    refused.append({**base, "why": rec["error"]})
                    _log(d, {**base, "result": "refused", "why": rec["error"]})
                    continue
                if bot not in WHO[rec["person"]]:
                    why = f"{bot} may not set {rec['person']}'s times (the COS sets Vincent's; Rosie alone sets Elle's)"
                    refused.append({**base, "why": why})
                    _log(d, {**base, "result": "refused", "why": why})
                    continue
                _store(d, rec, bot, f"wake ack {it.get('id')}", now)
                applied.append({**base, "windows": rec["windows"], "checkin": rec.get("checkin"), "meetings": rec.get("meetings")})
                _log(d, {**base, "result": "saved", "windows": rec["windows"], "checkin": rec.get("checkin")})
                if rec["day"] in (today, "default"):
                    today_changed = True
        d["seen"] = sorted(seen)[-500:]
        d["v"] = 1
        d["words"] = WORDS
        d["updated_at"] = _iso(now)
        _save(d)
    out = {"applied": applied, "refused": refused}
    if replan and today_changed:
        out["today"] = _replan_today(now)
    return out


# Evening prompt (Vincent 2026-11-07 ~23:58 ICT "No rosie need to run elles time and cos run mine"; he asked first "Does rosie
# does this for ellle"). Each person has ONE planner bot. When tomorrow has no dated line yet, that bot gets ONE one-off wake per
# evening (core/sensors_watch.oneoff -> wake_events.det_oneoff; wake caps unchanged): Rosie at 20:00 ICT for Elle, the COS at
# 21:30 ICT for Vincent (after its own 20:30 calendar-plan routine). No COS fallback for Elle. The line arriving marks the one-off
# done, so its wake item closes and is never repeated. A missed evening: the 06:30 plan uses the default line, else the built-in
# times, and Elle's Morning Report says "Elle's times not set by Rosie" (core/morning_report.py _times_note).
PROMPT = {"Elle": ("rosie", "20:00", "Set Elle's day times for {d} from her Self calendar: PLAN_TIMES Elle {d} windows=HH:MM-HH:MM[,..] checkin=HH:MM. Hours unknown: ask Elle once in Vietnamese, send a default line."),
          "Vincent": ("chief", "21:30", "Set Vincent's day times for {d} from his Self calendar: PLAN_TIMES Vincent {d} windows=HH:MM-HH:MM[,..] checkin=HH:MM meetings=HH:MM sell=HH:MM-HH:MM[,..] (his chat + sales shifts at US evening hours, R-SELL-SHIFTS).")}
ONEOFF = STATE / "wake_oneoff.json"


def _oneoff_done(key: str, why: str) -> bool:
    """Mark a plan-times one-off wake done (same lock as sensors_watch.oneoff): the wake item closes and never repeats."""
    with open(STATE / ".wake_oneoff.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            d = json.loads(ONEOFF.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        hit = False
        for t in d.get("tasks") or []:
            if isinstance(t, dict) and t.get("key") == key and not t.get("done"):
                t.update(done=True, done_at=_iso(_now()), done_why=why)
                hit = True
        if hit:
            fd, tmp = tempfile.mkstemp(prefix=".wake_oneoff.json.", dir=str(STATE))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(d, fh, indent=1, ensure_ascii=False)
            os.chmod(tmp, 0o644)
            os.replace(tmp, ONEOFF)
        return hit


def prompt_missing(now: datetime | None = None, day: str | None = None, person: str | None = None, force: bool = False,
                   dry: bool = False) -> dict:
    """The evening prompt above. day defaults to tomorrow (ICT); force = send now, before the evening time (one-time catch-up)."""
    out = {}
    try:
        now = now or _now()
        loc = now.astimezone(ICT)
        today = loc.date().isoformat()
        day = day or (loc.date() + timedelta(days=1)).isoformat()
        people = load().get("people") or {}
        for who, (bot, at, text) in PROMPT.items():
            if person and who != person:
                continue
            mine = people.get(who) or {}
            closed = [dd for dd in sorted({today, day}) if mine.get(dd) and not dry
                      and _oneoff_done(f"plan-times-{who.lower()}-{dd}", f"{dd} line saved by {mine[dd].get('set_by')}")]
            if mine.get(day):
                out[who] = f"line for {day} set by {mine[day].get('set_by')}" + (f"; wake closed ({', '.join(closed)})" if closed else "")
                continue
            if not force and loc.strftime("%H:%M") < at:
                out[who] = f"no line for {day} yet; prompt at {at} ICT"
                continue
            import sensors_watch as SW
            sent = SW.oneoff(f"plan-times-{who.lower()}-{day}", bot, f"plan_times {who} {day}", "", text.format(d=day), dry)
            out[who] = f"{bot} woken for {day}" if sent else ("dry run" if dry else f"{bot} already woken for {day}")
    except Exception as exc:  # noqa: BLE001  (never breaks apply)
        out["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return out


def _replan_today(now: datetime) -> str:
    """Today's plan already built: re-time it with the new times (same block ids, so the same cards)."""
    try:
        import day_planner as DP
        have = ((DP._load(DP.PLANS, {}) or {}).get("days") or {}).get(now.astimezone(ICT).date().isoformat())
        if not have:
            return "not planned yet: the 06:30 plan will use the new times"
        DP.plan(now.astimezone(ICT).date(), force=True)
        return "today's plan re-timed"
    except Exception as exc:  # noqa: BLE001
        return f"re-time failed: {type(exc).__name__}: {str(exc)[:120]}"


def set_manual(person: str, day: str, windows: str, checkin: str | None, meetings: str | None, by: str) -> dict:
    wins = [w.strip().split("-") for w in windows.split(",") if w.strip()]
    rec = {"person": person, "day": day, **check(person, day, wins, checkin, meetings)}
    now = _now()
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        _store(d, rec, by, "manual", now)
        _log(d, {"at": _iso(now), "bot": by, "person": person, "day": day, "result": "saved", "windows": rec["windows"]})
        _save(d)
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["apply", "show", "set", "prompt"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--person")
    ap.add_argument("--day", default="default")
    ap.add_argument("--windows")
    ap.add_argument("--checkin")
    ap.add_argument("--meetings")
    ap.add_argument("--by", default="manual")
    ap.add_argument("--no-replan", action="store_true")
    a = ap.parse_args()
    if a.cmd == "apply":
        print(json.dumps(apply_from_acks(replan=not a.no_replan), ensure_ascii=False))
        print(json.dumps({"prompt": prompt_missing()}, ensure_ascii=False))
        try:   # daily-mits-1108 (R-DAILY-MITS): the COS / Rosie MITS lines ride this 5-min timer (core/daily_mits.py)
            import daily_mits as DM
            print(json.dumps({"mits": DM.apply_from_acks()}, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"mits_error": f"{type(exc).__name__}: {str(exc)[:200]}"}))
        try:   # planflow-1122 (4): the COS's Friday WEEK_DRAFT lines ride this timer too (core/week_draft.py)
            import week_draft as WD
            print(json.dumps({"week_draft": WD.apply_from_acks()}, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"week_draft_error": f"{type(exc).__name__}: {str(exc)[:200]}"}))
        try:   # focus-1127 (Vincent Nov 27 "how do CEO not miss task"): Friday review slot, Saturday no-week-plan card, day-1 blocker chase
            import hud_focus as HF
            print(json.dumps({"focus": {"daily": HF.daily(), "chase": HF.chase()}}, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"focus_error": f"{type(exc).__name__}: {str(exc)[:200]}"}))
    elif a.cmd == "prompt":
        print(json.dumps(prompt_missing(day=None if a.day == "default" else a.day, person=a.person, force=a.force), ensure_ascii=False))
    elif a.cmd == "show":
        print(json.dumps({k: v for k, v in load().items() if k != "seen"}, indent=1, ensure_ascii=False))
    else:
        print(json.dumps(set_manual(a.person, a.day, a.windows, a.checkin, a.meetings, a.by), ensure_ascii=False))


if __name__ == "__main__":
    main()
