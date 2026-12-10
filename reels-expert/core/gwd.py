"""gwd-1127 GWD = Get Work Done (Vincent Nov 27: "rename it to GWD (get work done) it push the task hierarchy and push it our current
time schedule with a 2 hours deepwork fill then 1 hours break then 2 hours deepwork then 1 hour break until its done").

run(person): today's OPEN blocks (ticked ones and meetings / check-in stay where they are) in hierarchy order: his 3 (by number), the
daily workflow, then the rest (priority, then planned time). From now (rounded up to 5 min) they are packed into 2 h of deep work,
1 h break, 2 h deep work, 1 h break ... around meetings and habits, never past bedtime. What does not fit keeps its old time and
moves on by itself (the carry rules). The new times are written to today's plan; the day's wake shift is switched off for today
(the times are already "from now"), so nothing moves twice.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ICT = timezone(timedelta(hours=7))
DEEP, BREAK = 120, 60
FIXED_IDS = ("w-review", "w-pulse", "w-accounts", "m-review", "checkin")
PEOPLE = ("Vincent", "Elle")


def _hm(s) -> int | None:
    try:
        h, m = str(s).split(":")[:2]
        return int(h) * 60 + int(m)
    except (ValueError, TypeError):
        return None


def _fmt(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


def fixed(b: dict) -> bool:
    return b.get("id") in FIXED_IDS or b.get("shape") in ("meet", "sell")   # gwd-1127d: only people (meetings) and the check-in are fixed


def ritual(b: dict) -> bool:   # gwd-1127d: the weekly review yields to his 3 but stays today, right after them
    return str(b.get("note") or "").startswith("focus:review")


def ordered(blocks: list, done: set) -> list:
    """The open, movable blocks in hierarchy order: his 3 (by number), the workflow, then the rest by priority then planned time."""
    mov = [b for b in blocks if b.get("id") not in done and not b.get("done") and not fixed(b)]

    def rank(b):
        if b.get("shape") == "top3" or b.get("top"):
            return (0, int(b.get("top") or 9), 0, _hm(b.get("start")) or 0)
        if b.get("shape") == "flow" or b.get("id") == "flow":
            return (1, 0, 0, _hm(b.get("start")) or 0)
        return (2, 0, float(b.get("prio") if b.get("prio") is not None else 5), _hm(b.get("start")) or 0)
    return sorted(mov, key=rank)


def _norm(t) -> str:
    import re
    t = re.sub(r"\s*\((carried|late)[^)]*\)\s*$", "", str(t or "").strip(), flags=re.I)
    return re.sub(r"\s+", " ", t).lower()[:60]


def mit_blocks(mits: list, blocks: list) -> list:
    """gwd-1127b: his 3 (the COS / Rosie picks, slot order) that have no block today get a 60-min Top 3 block, so GWD puts them first
    and the calendar's all-day MIT copy goes away (calendar_board._mit_has_slot matches the same words)."""
    have = {_norm(b.get("title")) for b in blocks}
    out = []
    for i, t in enumerate(mits or []):
        if t and _norm(t) not in have:
            out.append({"id": f"gwd-mit-{i + 1}", "title": str(t)[:160], "minutes": 60, "shape": "top3", "top": i + 1, "prio": 0.5,
                        "source": "COS", "done_means": "the MIT is done (tick it here)", "link": "warmap/mits", "subject": f"top:gwd{i + 1}"})
    return out


def protected(title) -> bool:   # gwd-1127e (Vincent: works out 6 times a week): training and sleep block like a meeting
    import re
    return bool(re.search(r"(?<![a-z])(work ?out|training|gym|sleep)", str(title or ""), re.I))


def after(items: list, busy: list, start_min: int, bed_min: int) -> dict:
    """gwd-1127d: what his 3 pushed aside (the review, then habits) goes, in order, into the next free time today; nothing past bedtime."""
    busy = sorted(busy)
    out, cur = {}, start_min
    for it in items:
        m = max(5, int(it.get("minutes") or 15))
        s = cur
        moved = True
        while moved:
            moved = False
            for bs, be in busy + sorted(out.values()):
                if s < be and bs < s + m:
                    s, moved = be, True
        if s + m <= bed_min:
            out[it["id"]] = (s, s + m)
            cur = s + m
    return out


def split(order: list) -> tuple[list, list]:
    """gwd-1127c: his 3 (Top 3 blocks) are placed now; everything else open goes to tomorrow."""
    mits = [b for b in order if b.get("shape") == "top3" or b.get("top")]
    return mits, [b for b in order if b not in mits and not ritual(b)]


def pack(tasks: list, busy: list, now_min: int, bed_min: int, deep: int = DEEP, brk: int = BREAK) -> tuple[dict, list]:
    """tasks [{id, minutes}] in order -> ({id: (start, end)}, [ids left]). Deep-work windows of `deep` minutes, `brk` minutes apart,
    from now (rounded up to 5) until bedtime; fixed `busy` spans are worked around; a task over `deep` takes one full window."""
    busy = sorted((s, e) for s, e in busy if e > s)
    t = now_min + (-now_min % 5)
    placed, queue = {}, list(tasks)
    while queue and t < bed_min:
        win_end = min(t + deep, bed_min)
        cur = t
        while queue:
            m = max(5, min(int(queue[0].get("minutes") or 30), deep))
            s = cur
            moved = True
            while moved:
                moved = False
                for bs, be in busy:
                    if s < be and bs < s + m:
                        s, moved = be, True
            if s + m > win_end and queue[0].get("shrink"):   # gwd-1127c: a pick takes what is left (>= its shrink minutes)
                s2 = cur
                for bs, be in busy:
                    if s2 < be and bs < s2 + queue[0]["shrink"]:
                        s2 = be
                nxt = min([bs for bs, be in busy if bs >= s2] + [win_end])
                if nxt - s2 >= queue[0]["shrink"]:
                    s, m = s2, min(m, nxt - s2)
            if s + m <= win_end:
                placed[queue[0]["id"]] = (s, s + m)
                cur = s + m
                queue.pop(0)
            else:
                break
        t = win_end + brk
    return placed, [x["id"] for x in queue]


def _today_inputs(person: str, day: date):
    import day_planner as DP
    import calendar_board as CB
    import week_clock as WC
    plans = DP._load(DP.PLANS, {}) or {}
    blocks = ((plans.get("days") or {}).get(day.isoformat()) or {}).get(person) or []
    ticks = (((DP._load(DP.CHECKINS, {}) or {}).get(day.isoformat()) or {}).get(person) or {}).get("blocks") or {}
    done = {k for k, v in ticks.items() if v is True}
    sl = CB._personal_at(CB._sop_steps(person), CB._plan_times(person, day), "sleep")[0]
    bed = _hm(sl) if sl and (_hm(sl) or 0) >= 12 * 60 else 22 * 60
    busy = [(_hm(b.get("start")), _hm(b.get("end"))) for b in blocks if fixed(b) and _hm(b.get("start")) is not None and _hm(b.get("end")) is not None]
    ps = (WC._live().get("people") or {}).get(person) or {}
    habits = []   # gwd-1127d: habits come last: they never block his 3; the ones in the way move after them
    for h in ps.get("habits") or []:
        if not h.get("off") and day.weekday() in (h.get("days") or []) and _hm(h.get("start")) is not None:
            mv = WC.resolve(ps, day, "habit:" + str(h["id"]))
            s = _hm(mv[0]) if mv else _hm(h["start"])
            if protected(h.get("title")):   # workout / sleep: his 3 go around them
                busy.append((s, s + int(h.get("minutes") or 15)))
                continue
            habits.append({"id": "habit:" + str(h["id"]), "minutes": int(h.get("minutes") or 15), "start": s})
    for b in blocks:   # a done block keeps its time: nothing is put on top of it
        if (b.get("id") in done or b.get("done")) and _hm(b.get("start")) is not None and _hm(b.get("end")) is not None:
            busy.append((_hm(b.get("start")), _hm(b.get("end"))))
    return blocks, done, busy, bed, habits


def run(person: str, now: datetime | None = None) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    import day_planner as DP
    import week_clock as WC
    now = now or datetime.now(timezone.utc)
    loc = now.astimezone(ICT)
    day = loc.date()
    blocks, done, busy, bed, habits = _today_inputs(person, day)
    try:
        import daily_mits as DM
        led = ((DM.load().get("days") or {}).get(day.isoformat()) or {}).get(person) or {}
        sl = led.get("slots") or {}
        mits = [str((sl[k] or {}).get("text") or "") for k in sorted(sl, key=lambda x: int(x) if str(x).isdigit() else 9)]
    except Exception:  # noqa: BLE001
        mits = []
    extra = mit_blocks(mits, blocks)
    order = ordered(extra + blocks, done)
    if not order:
        return {"ok": True, "moved": 0, "left": 0, "line": "Nothing open today: everything is done or fixed."}
    mits, rest = split(order)   # gwd-1127c: his 3 now, the rest to tomorrow
    placed, left = pack([{"id": b["id"], "minutes": b.get("minutes") or 60, "shrink": 30} for b in mits], busy, loc.hour * 60 + loc.minute, bed)
    pushed = {b["id"] for b in rest if b.get("id") in {x.get("id") for x in blocks}}
    taken = busy + list(placed.values())
    end3 = loc.hour * 60 + loc.minute + (-(loc.hour * 60 + loc.minute) % 5)   # gwd-1127f: the earliest free gap from now (not only after the 3)
    clash = lambda s, m: any(s < e and ps_ < s + m for ps_, e in placed.values())
    rituals = [b for b in order if ritual(b) and _hm(b.get("start")) is not None and clash(_hm(b["start"]), int(b.get("minutes") or 30))]
    moved_h = [h for h in habits if clash(h["start"], h["minutes"])]
    moving = {b["id"] for b in rituals}
    for b in blocks:   # gwd-1127g: anything else still timed today stays taken (habits never land on it); what moves frees its slot
        if b.get("id") not in placed and b.get("id") not in pushed and b.get("id") not in moving                 and _hm(b.get("start")) is not None and _hm(b.get("end")) is not None:
            taken.append((_hm(b["start"]), _hm(b["end"])))
    later = after([{"id": b["id"], "minutes": b.get("minutes") or 30} for b in rituals] + moved_h,
                  [x for x in taken] + [(h["start"], h["start"] + h["minutes"]) for h in habits if h not in moved_h], end3, bed)
    with DP._LOCK:
        plans = DP._load(DP.PLANS, {}) or {}
        cur = plans.setdefault("days", {}).setdefault(day.isoformat(), {}).setdefault(person, [])
        have_ids = {b.get("id") for b in cur}
        for x in extra:   # the new MIT blocks join today's plan (only the ones GWD could place)
            if x["id"] in placed and x["id"] not in have_ids:
                cur.append(dict(x))
        for b in cur:
            if b.get("id") in placed:
                s, e = placed[b["id"]]
                b["start"], b["end"], b["at"] = _fmt(s), _fmt(e), _fmt(s)
                b["gwd"] = loc.strftime("%H:%M")
            elif b.get("id") in later:   # the review: right after his 3
                s, e = later[b["id"]]
                b["start"], b["end"], b["at"] = _fmt(s), _fmt(e), _fmt(s)
                b["gwd"] = loc.strftime("%H:%M")
            elif b.get("id") in pushed:   # off today's timeline; not done, so the evening carry takes it to tomorrow
                b["gwd_from"] = [b.get("start"), b.get("end")]
                b["start"] = b["end"] = b["at"] = None
                b["pushed"] = "tomorrow"
                b["gwd"] = loc.strftime("%H:%M")
        DP._save(DP.PLANS, plans)

    def off_shift(ps):   # the new times are already from now: today's wake shift must not move them again
        ps.setdefault("gwd", {})[day.isoformat()] = loc.strftime("%H:%M")
        day_moves = (ps.setdefault("moves", {}).setdefault("day", {}).get(day.isoformat()) or {})
        for b in cur:   # an earlier own move of a block GWD re-timed would win on the calendar: GWD is the newer choice
            if b.get("id") in placed or b.get("id") in pushed:
                day_moves.pop(WC.block_key(b), None)
    WC._mutate(person, off_shift)
    skipped = [h["id"] for h in moved_h if h["id"] not in later]
    for h in moved_h:   # habits in the way of his 3: today only, after them; no room = skipped today (habits come last)
        if h["id"] in later:
            s, e = later[h["id"]]
            try:
                WC.move(person, day.isoformat(), h["id"], _fmt(s), _fmt(e), "day")
            except Exception:  # noqa: BLE001
                pass
    if skipped:
        def skip(ps):
            cur_s = ps.setdefault("skip", {}).setdefault(day.isoformat(), [])
            for k in skipped:
                if k not in cur_s:
                    cur_s.append(k)
        WC._mutate(person, skip)
    try:
        import game_events as GE
        GE._PLAN_CACHE.pop(person, None)
    except Exception:  # noqa: BLE001
        pass
    first = min(placed.values())[0] if placed else None
    line = (f"Your 3 first: {len(placed)} placed from {_fmt(first)}" if placed else "No room for your 3 before bedtime: they come back tomorrow")
    if moved_h:
        line += f"; {sum(1 for h in moved_h if h['id'] in later)} habit(s) moved after them"
        if skipped:
            line += f", {len(skipped)} skipped today (no room)"
    line += f"; {len(pushed)} other task{'s' if len(pushed) != 1 else ''} moved to tomorrow." if pushed else "."
    return {"ok": True, "moved": len(placed), "left": len(left), "pushed": len(pushed), "line": line}
