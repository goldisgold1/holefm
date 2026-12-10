"""hud_focus (Vincent Nov 27, plan docs/superpowers/plans/2026-11-27-ceo-never-miss.md): what each person must see first so tasks stop
slipping. ONE owner for "what's due": blockers (with how many days), their 3 (the COS / Rosie picks), the week status.

  build(person, day)  -> {"blocking": [...], "mine": [3], "week": {...}}
  steps(person, day)  -> the same as planner steps (ids fblk-/fmit-/fweek-), put first in the HUD planner feed (game_events._planner).
                         Self's pinned server passes planner steps through, so no Self release is needed.
  tick(person, sid, done, day)  a HUD tick on one of these (game_reply.plan_done routes fblk-/fmit-/fweek- here)
  chase(day)          day-1 chase: one card per open blocker per person per day (COS for Vincent, Rosie for Elle). Off until rule
                      R-FOCUS-CHASE is live (Monday window).
  daily(day)          Friday: the weekly review on Vincent's day at 17:00. Saturday/Sunday: no plan for next week -> one COS card.

Blockers come from two places only: (a) a COS/Rosie pick whose reason is a breach ("Removes the breach": the machine cannot be
trusted or judged), days = consecutive days that breach has been picked; (b) a tag in state/blocking_tags.json (owner, since, what
waits, optional clear_env = an .env KEY whose presence clears it; only key names are read, never values). Nothing else is a blocker.
Elle (COO) sees her own picks and breaches; Vincent's tags never reach her feed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = ROOT / "state"
STORE = Path(os.environ.get("HUD_FOCUS_STATE") or STATE / "hud_focus.json")
TAGS = STATE / "blocking_tags.json"
ENV = ROOT / ".env"
MITS_HOOK = WEEKS_HOOK = TAGS_HOOK = ENV_HOOK = SEND_HOOK = CHASE_ON_HOOK = ADD_ITEM_HOOK = HABITS_HOOK = MOVE_HOOK = None   # tests
TICK_TASK_HOOK = None   # clearedx-1128 tests
PEOPLE = ("Vincent", "Elle")
BREACH = "Removes the breach"
RULE = "R-FOCUS-CHASE"
REVIEW_TITLE = "Weekly review: plan next week + Accept"
REVIEW_AT = "17:00"   # Vincent's default (Nov 27); change here or move it on the War Map
SUBJECT_TITLES = {"reads": "Phone readings"}
SUBJECT_TEXT = {"reads": re.compile(r"\breads? back\b|\bPixel\b", re.I)}   # older picks carry no subjects: match their words
_ID = re.compile(r"f(blk|mit|week|nudge)-[\w.:-]{1,60}")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, data) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _mits() -> dict:
    if MITS_HOOK:
        return MITS_HOOK()
    return (_read(STATE / "daily_mits.json", {}) or {}).get("days") or {}


def _weeks() -> dict:
    if WEEKS_HOOK:
        return WEEKS_HOOK()
    return (_read(STATE / "war_map.json", {}) or {}).get("weeks") or {}


def _tags() -> dict:
    if TAGS_HOOK:
        return TAGS_HOOK()
    return _read(TAGS, {}) or {}


def _env_keys() -> set:
    if ENV_HOOK:
        return ENV_HOOK()
    try:   # key NAMES only; values are never read into memory beyond the split
        return {ln.split("=", 1)[0].strip() for ln in ENV.read_text(encoding="utf-8").splitlines() if "=" in ln and not ln.lstrip().startswith("#")}
    except OSError:
        return set()


def _store() -> dict:
    return _read(STORE, {}) or {}


def _day_pick(days: dict, d: str, person: str) -> dict:
    return ((days.get(d) or {}).get(person) or {})


def _subjects(rec: dict) -> dict:
    """slot text -> subjects, from the picker's own proposal list (the slot has no subjects of its own)."""
    out = {}
    for p in ((rec.get("auto") or {}).get("proposed") or []):
        out[str(p.get("text") or "")] = list(p.get("subjects") or [])
    return out


def _breaches(days: dict, d: str, person: str) -> dict:
    rec = _day_pick(days, d, person)
    subj = _subjects(rec)
    out = {}
    for n, s in sorted((rec.get("slots") or {}).items()):
        if str(s.get("why") or "").startswith(BREACH):
            txt = str(s.get("text") or "")
            for sj in subj.get(txt, []) or [k for k, rx in SUBJECT_TEXT.items() if rx.search(txt)] or [f"slot{n}"]:
                out.setdefault(sj, s)
    return out


def _run_days(days: dict, subject: str, today: date) -> int:
    n, d = 0, today
    while n < 400:
        ds = d.isoformat()
        if not any(subject in _breaches(days, ds, p) for p in PEOPLE):
            break
        n += 1
        d -= timedelta(days=1)
    return n


def _title(subject: str, text: str) -> str:
    if subject in SUBJECT_TITLES:
        return SUBJECT_TITLES[subject]
    t = re.split(r"[:(]", text or "", maxsplit=1)[0].strip()
    return t[:48] or subject


def _cleared(person: str) -> dict:
    return ((_store().get("cleared") or {}).get(person) or {})


def _cleared_on(person: str, key: str):
    """clearedx-1128: the day a blocker was ticked clear (the tick's own day; older ticks: their time as an ICT day)."""
    st = _store()
    return ((st.get("cleared_day") or {}).get(person) or {}).get(key) or _ict_ds(((st.get("cleared") or {}).get(person) or {}).get(key))



def _ict_ds(v):
    """clearedx-1128: an ISO time (Z or offset) as the ICT day, YYYY-MM-DD."""
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    try:
        d = _dt.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d.astimezone(_tz(_td(hours=7))) if d.tzinfo else d).date().isoformat()
    except (TypeError, ValueError):
        return None


def _tick_week_task(week, tid, why):
    """clearedx-1128: the server ticks a Week Board task it has verified (any week; same lock + store as the Week Board)."""
    if TICK_TASK_HOOK:
        TICK_TASK_HOOK(week, tid, why)
        return True
    import week_targets as WT

    def f(rec):
        t = next((t for t in rec.get("tasks") or [] if t.get("id") == tid), None)
        if not t or t.get("done"):
            return False
        t["done"], t["done_at"], t["done_by"], t["done_via"] = True, _now_z(), "server", why[:120]
        return True
    return bool(WT._mutate(week, f))


def sweep_cleared(today=None):
    """clearedx-1128 (Vincent Nov 28: "why does task disappeared instead of being cross off"): a tag whose .env key is now present
    is recorded as cleared today (the HUD keeps it crossed out today), and the Week Board task it came from is ticked once."""
    today = today or _today()
    keys = _env_keys()
    s = _store()
    envc = s.setdefault("env_cleared", {})
    ticked = s.setdefault("task_ticked", {})
    out = {"new": [], "ticked": []}
    for k, t in (_tags() or {}).items():
        if not (t.get("clear_env") and t["clear_env"] in keys):
            continue
        if k not in envc:
            envc[k] = today.isoformat()
            out["new"].append(k)
        task = t.get("task") or {}
        if task.get("id") and task.get("week") and k not in ticked:
            if _tick_week_task(str(task["week"]), str(task["id"]), "verified by the server: " + t["clear_env"] + " is set"):
                out["ticked"].append(task["id"])
            ticked[k] = _now_z()
    _write(STORE, s)
    return out

def _own(person: str, rows: list, text_fn) -> list:
    """ap1129 OWNER1: the rows whose step this person owns now (core/autopilot_scope.keep). Any failure keeps every row."""
    try:
        import autopilot_scope as _AS
        return _AS.keep(person, rows, text_fn=text_fn)
    except Exception:  # noqa: BLE001
        return list(rows or [])


def _step(text):
    try:
        import autopilot_scope as _AS
        return _AS.step_of(text)
    except Exception:  # noqa: BLE001
        return None


def build(person: str, today: date | None = None) -> dict:
    today = today or _today()
    ds = today.isoformat()
    days = _mits()
    blocking = []
    cleared = _cleared(person)
    if person == "Vincent":   # tags are Vincent's (the COO feed never carries them)
        keys = _env_keys()
        envc = (_store().get("env_cleared") or {})
        for k, t in (_tags() or {}).items():
            if t.get("owner", "Vincent") != "Vincent":
                continue
            env_on = bool(t.get("clear_env") and t["clear_env"] in keys)
            done_day = (envc.get(k) or ds) if env_on else (_cleared_on(person, k) if k in cleared else None)
            if done_day and done_day != ds:   # clearedx-1128: cleared on an earlier day -> gone
                continue
            try:
                since = date.fromisoformat(str(t.get("since"))[:10])
            except ValueError:
                since = today
            blocking.append({"key": k, "title": str(t.get("title") or k)[:48], "days": max(1, (today - since).days),
                             "owner": "You", "minutes": int(t.get("minutes") or 0), "waits": str(t.get("blocks") or "")[:80],
                             "done": bool(done_day)})   # clearedx-1128: cleared today = crossed out, not removed
    mine_b = _breaches(days, ds, person)
    seen = set()
    for who in ((person, "Elle") if person == "Vincent" else (person,)):
        for sj, s in _breaches(days, ds, who).items():
            if sj in seen or (sj in cleared and _cleared_on(person, sj) != ds):
                continue
            if who == person and sj not in mine_b:
                continue
            seen.add(sj)
            owner = "You" if person != "Vincent" else ("Elle" if sj in _breaches(days, ds, "Elle") else "You")
            age = re.search(r"(\d+) days? old", str(s.get("why") or ""))   # the pick's own measured age ("newest read 15 days old")
            blocking.append({"key": sj, "title": _title(sj, s.get("text")), "days": max(_run_days(days, sj, today), int(age.group(1)) if age else 0), "owner": owner,
                             "minutes": 0, "waits": "no test can be judged" if sj == "reads" else "", "done": sj in cleared})
    seen_keys = {b["key"] for b in blocking}
    titles = ((_store().get("cleared_title") or {}).get(person) or {})
    for k, at in cleared.items():   # clearedx-1128: a ticked breach that is no longer picked still shows crossed out today
        if k not in seen_keys and k not in (_tags() or {}) and _cleared_on(person, k) == ds and titles.get(k):
            blocking.append({"key": k, "title": titles[k][:48], "days": 0, "owner": "You", "minutes": 0, "waits": "", "done": True})
    blocking = _own(person, blocking, lambda b: str(b.get("title") or ""))   # ap1129 OWNER1
    blocking.sort(key=lambda b: (bool(b.get("done")), -b["days"], b["key"]))
    blocking = [b for b in blocking if not b.get("done")][:3] + [b for b in blocking if b.get("done")][:3]
    rec = _day_pick(days, ds, person)
    slots = [s for _, s in sorted((rec.get("slots") or {}).items(), key=lambda kv: kv[0])][:3]
    mine = [{"slot": i + 1, "text": str(s.get("text") or "")[:160], "why": str(s.get("why") or "")[:200]} for i, s in enumerate(slots)]
    # ap1129 OWNER1: a pick whose step is not this person's is left out (the stored MIT is not changed), and a pick on the same
    # step as a shown blocker is the same job: one line (the blocker; its Nudge button rides on it)
    _bs = {_step(b.get("title")) for b in blocking if not b.get("done")} - {None}
    mine = [m for m in _own(person, mine, lambda m: m["text"]) if _step(m["text"]) not in _bs]
    wk = week(today)
    _nx = lambda: max([m["slot"] for m in mine] or [0]) + 1   # noqa: E731  slot ids stay the picks' own numbers
    if len(mine) < 3:
        if not wk["planned"]:
            if _own(person, [{"t": "No week plan this week"}], lambda x: x["t"]):
                mine.append({"slot": _nx(), "empty": "No week plan"})
        else:
            t = next((t for t in _own(person, wk.get("open") or [], lambda x: str(x.get("text") or "")) if t.get("owner") == person), None)
            if t:
                mine.append({"slot": _nx(), "text": str(t.get("text") or "")[:160], "why": "this week's task"})
    return {"blocking": blocking, "mine": mine[:3], "week": {k: v for k, v in wk.items() if k != "open"}}


def week(today: date) -> dict:
    mon = (today - timedelta(days=today.weekday())).isoformat()
    w = (_weeks() or {}).get(mon) or {}
    tasks = [t for t in w.get("tasks") or [] if isinstance(t, dict)]
    planned = bool(w.get("top3")) or bool(tasks)
    return {"monday": mon, "planned": planned, "accepted": bool(w.get("accepted")),
            "open": [t for t in tasks if not t.get("done")]}


def steps(person: str, today: date | None = None) -> list:
    today = today or _today()
    b = build(person, today)
    done = ((_store().get("done") or {}).get(today.isoformat()) or {}).get(person) or {}
    out = []
    for x in b["blocking"]:
        who = "You" if x["owner"] == "You" else x["owner"]
        how = " · ".join(v for v in (f"Blocking {x['days']} days", who + (f" · {x['minutes']} min" if x["minutes"] else ""), x["waits"]) if v)
        out.append({"id": f"fblk-{x['key']}", "part": "am", "title": x["title"], "how": how[:240], "time": f"{x['days']}d", "minutes": x["minutes"],
                    "link": "", "done": bool(x.get("done"))})   # clearedx-1128
    if person == "Vincent":   # nudge-1127: a Nudge for each blocker someone else owns (hidden row; the HUD draws it as a button)
        for x in b["blocking"]:
            if x["owner"] != "You" and not x.get("done"):
                sid = f"fnudge-{x['key']}"
                out.append({"id": sid, "part": "am", "title": f"Nudge {x['owner']}: {x['title']}", "how": "", "time": "", "minutes": 0,
                            "link": "", "done": sid in done})
    for m in b["mine"]:
        if m.get("empty"):
            continue
        sid = f"fmit-{m['slot']}"
        short = re.split(r":\s| \(", m["text"], maxsplit=1)[0].strip()[:70] or m["text"][:70]   # the box shows the action; the full line rides in how
        out.append({"id": sid, "part": "am", "title": short, "how": (m["text"] + " · " + m["why"])[:240], "time": "", "minutes": 0, "link": "", "done": sid in done})
    if not b["week"]["planned"] and _own(person, [{"t": "No week plan this week"}], lambda x: x["t"]):   # ap1129 OWNER1
        out.append({"id": "fweek-none", "part": "am", "title": "No week plan this week", "how": "Plan the week on the Week Board, then Accept",
                    "time": "", "minutes": 0, "link": "#week", "done": False})
    return out


def is_focus(sid: str) -> bool:
    return bool(_ID.fullmatch(str(sid or "")))


def tick(person: str, sid: str, done: bool, today: date | None = None) -> None:
    today = today or _today()
    if not is_focus(sid) or sid not in {s["id"] for s in steps(person, today)} | set((((_store().get("done") or {}).get(today.isoformat()) or {}).get(person) or {})):
        raise ValueError(f"{sid} is not on {person}'s HUD today")
    s = _store()
    ds = today.isoformat()
    if sid.startswith("fnudge-") and done:   # nudge-1127: one Rosie message to Elle a day
        k = sid[7:]
        x = next((x for x in build(person, today)["blocking"] if x["key"] == k), None)
        d0 = s.setdefault("done", {}).setdefault(ds, {}).setdefault(person, {})
        if x and sid not in d0:
            _send(x["owner"] if x["owner"] != "You" else person, f"nudge-{k}-{ds}", f"Nudge from Vincent: {x['title']}"[:80],
                  f"Vincent nudged you: {x['title']} has been blocking for {x['days']} days ({x['waits'] or 'the machine waits on it'}). Please get it done today.")
            d0[sid] = _now_z()
        _write(STORE, s)
        return
    if sid.startswith("fblk-"):
        c = s.setdefault("cleared", {}).setdefault(person, {})
        if done:
            x = next((x for x in build(person, today)["blocking"] if x["key"] == sid[5:]), None)   # clearedx-1128: keep its title
            c[sid[5:]] = _now_z()
            s.setdefault("cleared_day", {}).setdefault(person, {})[sid[5:]] = today.isoformat()   # clearedx-1128: the day it was ticked for
            if x:
                s.setdefault("cleared_title", {}).setdefault(person, {})[sid[5:]] = x["title"]
        else:
            c.pop(sid[5:], None)
    else:
        d = s.setdefault("done", {}).setdefault(ds, {}).setdefault(person, {})
        if done:
            d[sid] = _now_z()
        else:
            d.pop(sid, None)
    s["done"] = {k: v for k, v in (s.get("done") or {}).items() if k >= (today - timedelta(days=14)).isoformat()}
    _write(STORE, s)


def _send(person: str, key: str, title: str, text: str) -> None:
    if SEND_HOOK:
        return SEND_HOOK(person, key, title, text)
    if person == "Vincent":
        import auto_verdict as AV
        AV._card("custom", "chief", title[:200], text, "", f"focus-{key}"[:120], True, links_ok=False, notice=True)
    else:
        import sensors_watch as SW
        SW.oneoff(f"focus-{key}"[:120], "rosie", title[:80], person, text, False)


def _chase_on() -> bool:
    if CHASE_ON_HOOK:
        return bool(CHASE_ON_HOOK())
    try:
        import rules_of_record as RR
        return any(r.get("id") == RULE for r in ((RR.load() or {}).get("rules") or []))   # live only once promoted (Monday window)
    except Exception:  # noqa: BLE001
        return False


def chase(today: date | None = None) -> list:
    """Day-1 chase: one card per open blocker per person per day. Off until R-FOCUS-CHASE is live."""
    today = today or _today()
    if not _chase_on():
        return []
    s = _store()
    sent = s.setdefault("chased", {})
    out = []
    for person in PEOPLE:
        for b in [x for x in build(person, today)["blocking"] if not x.get("done")]:   # clearedx-1128: never chase a crossed-out one
            if b["owner"] != "You" and person == "Vincent":
                continue   # Elle's blocker is chased on HER side by Rosie; Vincent sees it on his HUD with Nudge
            k = f"{today.isoformat()}:{person}:{b['key']}"
            if k in sent:
                continue
            text = (f"{b['title']} has been blocking for {b['days']} day{'s' if b['days'] != 1 else ''}"
                    + (f" ({b['waits']})" if b["waits"] else "") + ". Do it today, give it to someone, or drop it.")
            _send(person, f"blk-{person}-{b['key']}-{today.isoformat()}", f"{person}: blocking {b['days']} d · {b['title']}", text)
            sent[k] = _now_z()
            out.append((person, b["key"]))
    s["chased"] = {k: v for k, v in sent.items() if k[:10] >= (today - timedelta(days=14)).isoformat()}
    _write(STORE, s)
    return out


def _add_item(person: str, d: date, title: str, at: str) -> None:
    if ADD_ITEM_HOOK:
        return ADD_ITEM_HOOK(person, d, title, at)
    import day_planner as DP
    DP.add_item(person, d, title, minutes=30, rank=1.0, done_means="next week's plan is accepted on the Week Board", link="#week",
                at=at, note="focus:review", by="Weekly review")


def daily(today: date | None = None) -> dict:
    """Friday: the weekly review on Vincent's day (17:00), once. Saturday/Sunday: next week has no plan -> one COS card a week."""
    today = today or _today()
    out = {}
    try:   # clearedx-1128: record verified clears + tick their Week Board task (idempotent, every run)
        out["cleared"] = sweep_cleared(today)
    except Exception as exc:  # noqa: BLE001
        out["cleared_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    s = _store()
    done = s.setdefault("daily", {})
    if done.get("habits") != today.isoformat():   # habitmiss-1127: once a day
        try:
            out["habits"] = habit_rules(today)
            s = _store(); done = s.setdefault("daily", {})
        except Exception as exc:  # noqa: BLE001
            out["habits_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        done["habits"] = today.isoformat()
    if today.weekday() == 4 and done.get("review") != today.isoformat():
        _add_item("Vincent", today, REVIEW_TITLE, REVIEW_AT)
        done["review"] = today.isoformat()
        out["review"] = True
    if today.weekday() in (5, 6):
        nxt = today + timedelta(days=7 - today.weekday())
        if not week(nxt)["planned"] and done.get("noweek") != nxt.isoformat():
            _send("Vincent", f"noweek-{nxt.isoformat()}", f"No plan for the week of {nxt.isoformat()}",
                  "Next week has no plan yet. Draft the week (top 3 + tasks) for Vincent to Accept before Monday.")
            done["noweek"] = nxt.isoformat()
            out["noweek"] = nxt.isoformat()
    _write(STORE, s)
    return out


def miss_streak(h: dict, logged: set, today: date, look: int = 14, since: date | None = None) -> int:
    """habitmiss-1127: how many of the habit's scheduled days in a row, up to yesterday, have no log in Self (from `since` on)."""
    n, d = 0, today - timedelta(days=1)
    for _ in range(look):
        if since and d < since:
            break
        if d.weekday() in (h.get("days") or []):
            if d.isoformat() in logged:
                break
            n += 1
        d -= timedelta(days=1)
    return n


def slide_today(h: dict, logged: set, today: date) -> bool:
    """habitmiss-1127: a weekly habit (1-2 days a week) missed yesterday shows again today, at the same time."""
    y = today - timedelta(days=1)
    return len(h.get("days") or []) <= 2 and y.weekday() in (h.get("days") or []) and y.isoformat() not in logged


def _habits(person: str):
    if HABITS_HOOK:
        return HABITS_HOOK(person)
    import week_clock as WC
    import self_link as SL
    hab = [h for h in (((WC.load().get("people") or {}).get(person) or {}).get("habits") or []) if not h.get("off") and h.get("src") == "metric"]
    logged = {}
    try:
        con = SL.connect(person)
        try:
            ids = {str(h.get("self")) for h in hab}
            for o in SL.table(con, "metric_observations") or []:
                if isinstance(o, dict) and str(o.get("metricId")) in ids and (o.get("numericValue") or 0) > 0:
                    logged.setdefault(str(o["metricId"]), set()).add(str(o.get("date"))[:10])
        finally:
            con.close()
    except Exception:  # noqa: BLE001  no Self read = no habit rules tonight (never a false alarm)
        return [], {}
    return hab, logged


def _move(person: str, ds: str, key: str, s: str, e: str):
    if MOVE_HOOK:
        return MOVE_HOOK(person, ds, key, s, e)
    import week_clock as WC
    WC.move(person, ds, key, s, e, "day")


def habit_rules(today: date | None = None) -> dict:
    """habitmiss-1127 (nightly): a weekly habit missed yesterday slides to today once; a habit missed 3 days in a row -> ONE line
    to the person's bot (COS for Vincent, Rosie for Elle) per streak."""
    today = today or _today()
    st = _store()
    seen = st.setdefault("habit_rules", {})
    out = {"slid": [], "lines": []}
    for person in PEOPLE:
        hab, logged = _habits(person)
        for h in hab:
            lg = logged.get(str(h.get("self")), set())
            k_slide = f"slide-{person}-{h['id']}-{today.isoformat()}"
            if slide_today(h, lg, today) and k_slide not in seen:
                sm = int(str(h.get("start") or "10:00")[:2]) * 60 + int(str(h.get("start") or "10:00")[3:5])
                e = sm + int(h.get("minutes") or 30)
                try:
                    _move(person, today.isoformat(), "habit:" + str(h["id"]), f"{sm // 60:02d}:{sm % 60:02d}", f"{e // 60:02d}:{e % 60:02d}")
                    seen[k_slide] = _now_z(); out["slid"].append(h["title"])
                except Exception:  # noqa: BLE001
                    pass
            sk = f"{person}:{h['id']}"
            since = st.setdefault("habit_since", {}).setdefault(sk, today.isoformat())   # first night we see it = its start
            n = miss_streak(h, lg, today, since=date.fromisoformat(since))
            if n >= 3:
                first = today - timedelta(days=1)
                k = f"hmiss-{person}-{h['id']}-{n // 7}-{(today - timedelta(days=n)).isoformat()[:7]}"
                if k not in seen:
                    _send(person, k, f"{h['title']} missed {n} days in a row",
                          f"{h['title']} has not been ticked for {n} of its days in a row. Keep it, move it to a better time, or drop it?")
                    seen[k] = _now_z(); out["lines"].append(h["title"])
    st["habit_rules"] = {k: v for k, v in seen.items() if v >= (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")}
    _write(STORE, st)
    return out


def _today() -> date:
    import day_planner as DP
    return DP._ict_day(datetime.now(timezone.utc))


def _now_z() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


if __name__ == "__main__":
    for p in PEOPLE:
        print(p, json.dumps(build(p), ensure_ascii=False)[:1200])
