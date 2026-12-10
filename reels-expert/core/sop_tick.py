"""COS / Rosie log Vincent's and Elle's day from chat, and the read file the COS uses (PC Claude 2026-11-07).

Owner words, Vincent 2026-11-07: he lives in the HoleBot app with the COS, which runs his day in chat (a numbered list, he replies
"done 1 2 4", the 18:30 check-in, the Monday streak); "Lets work on our productivtiy systems". COS reply, 2026-11-07 13:52 ICT:
"where I read the workout, check-in and streak ticks. A synced state/my_day.json (per-day booleans + streak) is enough".

WRITE (no model call): one line per person in a wake-ack note, read every 5 min (reels-sop-ticks.timer, like PLAN_TIMES):
  SOP_TICK <Vincent|Elle> <YYYY-MM-DD|today|yesterday> [done=1,2,4|am-wake,...] [undone=3] [checkin=yes] [stuck=<text>]
           [tomorrow=<text>] [workout=yes|no] [deficit=yes|no] [weight=82.4] [improve=<text>] [distractions=<text>]
  - numbers are the "n" of the steps in state/my_day.json (the Morning list, then the Evening list, as the COS shows them);
  - the day is today or yesterday (ICT) only; a line can be sent again (ticks are set, not toggled);
  - text values run to the next key= or the end of the line;
  - who: the COS logs Vincent's day; Rosie or the COS logs Elle's. Only from the person's own reply, never a guess.
  The ticks land in the same store as the dashboard's My day (core/day_sop.py: state/day_sop_ticks.json + state/day_checkins.json),
  so one day has one state whichever way it was ticked.
READ: state/my_day.json, rebuilt on every run and synced to HoleBot Shared/holefm-sync/state/: per person today's numbered steps
  with done flags, the win parts, streak and best, yesterday's misses, the review, and the last 14 days (won / missed).
CLI: python -m core.sop_tick apply | show | parse "<line>" | log "<line>" --bot chief
"""
from __future__ import annotations

import argparse
import fcntl
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import day_sop as DS  # noqa: E402

STATE = ROOT / "state"
WAKE = STATE / "wake_items.json"
LOG = STATE / "sop_tick_log.json"
LOCK = STATE / ".sop_tick.lock"
OUT = STATE / "my_day.json"
WHO = {"Vincent": {"chief"}, "Elle": {"rosie", "chief"}}
KEYS = ("done", "undone", "checkin", "stuck", "tomorrow", "workout", "deficit", "weight", "improve", "distractions")
RX = re.compile(r"SOP_TICK\s+(vincent|elle)\s+(\d{4}-\d{2}-\d{2}|today|yesterday)\b([^\n]*)", re.I)
KV = re.compile(r"\b(" + "|".join(KEYS) + r")\s*=\s*(.*?)(?=\s+(?:" + "|".join(KEYS) + r")\s*=|$)", re.I)
FORMAT = ("SOP_TICK <Vincent|Elle> <YYYY-MM-DD|today|yesterday> [done=1,2,4] [undone=3] [checkin=yes] [stuck=...] [tomorrow=...] "
          "[workout=yes|no] [deficit=yes|no] [weight=82.4] [improve=...] [distractions=...]")
YES = ("1", "true", "yes", "y", "done")
NO = ("0", "false", "no", "n")


def _today():
    return DS._today(DS._now())


def _numbered(cfg: dict, person: str) -> list[dict]:
    out = []
    for part in ("am", "pm"):
        for s in cfg[person][part]:
            out.append({"n": len(out) + 1, "part": part, **{k: s.get(k) for k in ("id", "text", "kind", "at")}})
    return out


def _day(tok: str) -> str:
    t = _today()
    d = {"today": t, "yesterday": t - timedelta(days=1)}.get(tok.lower())
    if d is None:
        d = datetime.strptime(tok, "%Y-%m-%d").date()
    if d not in (t, t - timedelta(days=1)):
        raise ValueError(f"day {d} is not today or yesterday (ICT)")
    return d.isoformat()


def _yn(v: str, key: str):
    v = v.strip().lower()
    if v in YES:
        return True
    if v in NO:
        return False
    raise ValueError(f"{key}= must be yes or no")


def parse(note: str) -> list[dict]:
    """Every SOP_TICK line in a note -> [{person, day, done[ids], undone[ids], checkin, stuck, tomorrow, review{}}] or {error}."""
    cfg = DS.steps()
    out = []
    for m in RX.finditer(note or ""):
        person = m.group(1).capitalize()
        rec = {"person": person, "line": m.group(0)[:300]}
        try:
            rec["day"] = _day(m.group(2))
            kv = {k.lower(): v.strip().rstrip(".;|").strip() for k, v in KV.findall(m.group(3))}
            if not kv:
                raise ValueError("nothing to log: add done=, checkin=, workout=, ...")
            steps = _numbered(cfg, person)
            by_n = {str(s["n"]): s for s in steps}
            by_id = {s["id"]: s for s in steps}
            for key in ("done", "undone"):
                ids = []
                for tok in re.split(r"[,\s]+", kv.get(key, "")):
                    if not tok:
                        continue
                    s = by_n.get(tok) or by_id.get(tok)
                    if not s:
                        raise ValueError(f"{key}={tok}: no such step (numbers 1-{len(steps)} or step ids)")
                    ids.append(s)
                rec[key] = ids
            rec["checkin"] = _yn(kv["checkin"], "checkin") if "checkin" in kv else None
            if any(s.get("kind") == "checkin" for s in rec["done"]):
                rec["checkin"] = True
            rec["done"] = [s["id"] for s in rec["done"] if s.get("kind") != "checkin"]
            rec["undone"] = [s["id"] for s in rec["undone"] if s.get("kind") != "checkin"]
            rec["stuck"] = kv.get("stuck", "")[:500]
            rec["tomorrow"] = kv.get("tomorrow", "")[:500]
            review = {k: kv[k] for k in ("workout", "deficit", "weight", "improve", "distractions") if k in kv}
            for k in ("workout", "deficit"):
                if k in review:
                    review[k] = _yn(review[k], k)
            if review:
                DS.check_review(review)   # weight range, lengths
            rec["review"] = review
        except ValueError as exc:
            rec["error"] = str(exc)
        out.append(rec)
    return out


def _write(rec: dict, bot: str) -> dict:
    """Store one parsed line (same files and shapes as core/day_sop.py)."""
    person, day = rec["person"], rec["day"]
    cfg = DS.steps()
    ids = DS._ids(cfg, person)
    now = DS._iso(DS._now())
    with DS._FileLock():
        t = DS._load(DS.TICKS, {})
        r = t.setdefault("days", {}).setdefault(day, {}).setdefault(person, {})
        for i in rec["done"]:
            r[i] = {"done": True, "at": now, "by": bot}
        for i in rec["undone"]:
            r[i] = {"done": False, "at": now, "by": bot}
        if rec["review"]:
            old = {k: v for k, v in (r.get("review") or {}).items() if k != "at"}
            new = DS.check_review({**old, **rec["review"]})
            r["review"] = {**new, "at": now, "by": bot}
            if rec["review"].get("workout") is not None:
                for i in ids["workout"]:
                    r[i] = {"done": bool(rec["review"]["workout"]), "at": now, "by": bot}
        r["_wk"], r["_am"], r["_pm"] = ids["workout"], ids["am"], ids["pm"]
        if day < _today().isoformat():   # a late tick for yesterday: let the win be counted again
            (t.get("wins") or {}).get(person, {}).pop(day, None)
        t["days"] = dict(sorted(t["days"].items())[-400:])
        DS._save(DS.TICKS, t)
        if rec["checkin"] or rec["stuck"] or rec["tomorrow"]:
            ck = DS._load(DS.CHECKINS, {}) or {}
            c = ck.setdefault(day, {}).setdefault(person, {})
            if rec["checkin"]:
                c["checked_in_at"] = c.get("checked_in_at") or now
                c["by"] = c.get("by") or bot
            if rec["stuck"]:
                c["blocked"] = rec["stuck"]
            if rec["tomorrow"]:
                c["tomorrow"] = rec["tomorrow"]
            ck = dict(sorted(ck.items())[-60:])
            DS._save(DS.CHECKINS, ck)
    return {"person": person, "day": day, "done": rec["done"], "undone": rec["undone"], "checkin": rec["checkin"],
            "review": sorted(rec["review"])}


def _log(d: dict, line: dict) -> None:
    d["log"] = (d.get("log") or [])[-299:] + [line]


def log_line(line: str, bot: str) -> list[dict]:
    """Manual / test path: the same checks as a wake ack."""
    res = []
    for rec in parse(line):
        if rec.get("error"):
            res.append({"result": "refused", "why": rec["error"]})
        elif bot not in WHO[rec["person"]]:
            res.append({"result": "refused", "why": f"{bot} may not log {rec['person']}'s day"})
        else:
            res.append({"result": "saved", **_write(rec, bot)})
    build()
    return res


def apply() -> dict:
    """Read new SOP_TICK lines from the bots' wake acks (wake_items.json last_ack notes) and store the valid ones."""
    try:
        w = json.loads(WAKE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": "wake_items.json unreadable"}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    saved, refused = [], []
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = DS._load(LOG, {}) or {}
        seen = set(d.get("seen") or [])
        for it in items:
            la = it.get("last_ack") if isinstance(it, dict) else None
            if not la or "SOP_TICK" not in str(la.get("note") or "").upper():
                continue
            key = f"{it.get('id')}|{la.get('at')}"
            if key in seen:
                continue
            seen.add(key)
            bot = str(it.get("bot") or "")
            for rec in parse(la.get("note") or ""):
                base = {"at": DS._iso(DS._now()), "bot": bot, "person": rec["person"], "item": it.get("id"), "line": rec["line"]}
                if rec.get("error"):
                    why = rec["error"]
                elif bot not in WHO[rec["person"]]:
                    why = f"{bot} may not log {rec['person']}'s day (the COS logs Vincent's; Rosie or the COS logs Elle's)"
                else:
                    why = None
                if why:
                    refused.append({**base, "why": why})
                    _log(d, {**base, "result": "refused", "why": why})
                    continue
                r = _write(rec, bot)
                saved.append({**base, **r})
                _log(d, {**base, "result": "saved", **r})
        d["seen"] = sorted(seen)[-800:]
        d["format"] = FORMAT
        d["updated_at"] = DS._iso(DS._now())
        DS._save(LOG, d)
    build()
    return {"saved": saved, "refused": refused}


def build() -> dict:
    """state/my_day.json: what the COS and Rosie read (synced to HoleBot Shared)."""
    v = DS.view()
    cfg = DS.steps()
    ticks = DS._load(DS.TICKS, {})
    checkins = DS._load(DS.CHECKINS, {}) or {}
    today = date_today = v["date"]
    out = {"date": today, "updated_at": DS._iso(DS._now()), "win": v["win"], "format": FORMAT,
           "how": ("Numbers = the step numbers below. Log only what the person told you. A day is won when every win part is ok. "
                   "Read this file instead of asking; it refreshes every 5 minutes."),
           "people": {}}
    log = (DS._load(LOG, {}) or {}).get("log") or []
    for p, r in v["people"].items():
        steps, n = [], 0
        for part in ("am", "pm"):
            for s in r[part]["steps"]:
                n += 1
                steps.append({"n": n, "part": part, "id": s["id"], "text": s["text"], "at": s.get("at"), "done": bool(s["done"])})
        ck = (checkins.get(date_today) or {}).get(p) or {}
        wins = (ticks.get("wins") or {}).get(p) or {}
        start = cfg.get("started") or today
        days = {}
        for k in sorted(wins)[-14:]:
            if k >= start:
                days[k] = "won" if wins[k] else "missed"
        days[today] = "won" if r["win"]["won"] else "open"
        out["people"][p] = {"steps": steps, "done": sum(1 for s in steps if s["done"]), "of": len(steps),
                            "win": r["win"], "streak": r["streak"], "best": r["best"],
                            "checkin": {"done": bool(ck.get("checked_in_at")), "at": ck.get("checked_in_at"),
                                        "stuck": ck.get("blocked") or "", "tomorrow": ck.get("tomorrow") or ""},
                            "review": r.get("review") or {}, "missed_yesterday": [m["text"] for m in r.get("missed") or []],
                            "last_14_days": days,
                            "last_logged": next((x for x in reversed(log) if x.get("person") == p), None)}
    DS._save(OUT, out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["apply", "show", "parse", "log"])
    ap.add_argument("line", nargs="?")
    ap.add_argument("--bot", default="chief")
    a = ap.parse_args()
    if a.cmd == "apply":
        r = apply()
    elif a.cmd == "show":
        r = build()
    elif a.cmd == "parse":
        r = parse(a.line or "")
    else:
        r = log_line(a.line or "", a.bot)
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
