"""start-model-1122: "Start a model" (Vincent 2026-11-22: "we need an intuitive start a model button in the huds so when we want to we
just click start a model and that start a whole new heist dedicated to making that model and launching it"; then, before approval:
"When i start a model can i assign the task to a date? Not automatically, add that step in between so i can assign task").

Starting a model is Vincent's decision (R-DECISION-TYPE: model): Vincent only, Elle never sees the button (api_get can_start).
The dialog has two steps: (1) name + notes, (2) "Assign the steps": the template's steps (state/model_launch_template.json), each with
owner, a date (suggested, his to change, or none), an optional start time and minutes (>= 30). suggest() fills the dates ("spread
from <date>"); preview() gives the per-row cap warnings. NOTHING is written until he presses "Start model" = start(rows):
  check   name new; every template step once; owners, minutes, dates (today .. next Sunday: the Week Board holds this week and next),
          times; every touched week's Week Board has room (3 targets, 40 tasks a week: core/week_targets)
  1. the model, through the existing create path (core/models_page.api_post /api/models/v1/model): a draft ("launching" = a draft
     with an open launch heist; core/models refuses the launching status until her setup is green)
  2. the heist: ONE Week Board target per week his dates touch ("Launch <name>", or "Launch <name> · wk1" / "· wk2" when they span
     two weeks; a Week Board task must sit inside its target's week and no week holds another week's tasks), appended under the
     Week Board's own lock, never rewriting what is there. Undated steps sit under the first part with no day = Later (core/day_shape:
     "no day set yet"), never auto-spread.
  3. his dates: a person's step with a date AND a time is PINNED through core/week_clock.pin_task (key wt:<task>, the same pin a
     War Map / Weekday drag writes): day_shape plans pins first, never moves them, and check_plan counts a person's pins over the
     cap as a flag, not a break. A date without a time is held to that day (task day = due = that date): the planner picks the time
     inside that day (day_shape pins need a start and an end; a time-less pin would read as "moved"). A bot step keeps its day
     (the bot is woken on it).
Cap warnings (preview + start result): a person's dated step that takes their day over the day_shape cap (Vincent 2, Elle 4 extras)
gets a warning on its row; it is allowed (his pick wins).
Idempotent: state/model_starts.json starts[request_id]; the same id = the first result; a start that broke halfway resumes (each
week part is found again by its start_req + part marker). Undo within 10 min (Vincent): its targets + tasks come off the Week Board
(later targets' tasks keep their own target), their pins and Daily Planner copies go, the model goes to "retired".
Store dir override: MODEL_START_STATE_DIR. UNPINNED (new Nov 22).
CLI: python3 core/model_start.py plan [--date YYYY-MM-DD]   (dry: the suggested dates; writes nothing)"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("MODEL_START_STATE_DIR") or ROOT / "state")
STORE = STATE / "model_starts.json"
LOCKF = STATE / ".model_starts.lock"
TEMPLATE = ROOT / "state" / "model_launch_template.json"
ICT = timezone(timedelta(hours=7))
RULE = "R-DECISION-TYPE: model"
WHO = "Vincent"
PEOPLE = ("Vincent", "Elle")
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "chief", "carousel_maker", "image_producer", "growth",
        "coder", "market")   # the Week Board's bots (core/week_targets.BOTS)
OWNERS = PEOPLE + BOTS
REQ_RE = re.compile(r"^[A-Za-z0-9_.:-]{6,120}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,39}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
UNDO_MIN = 10
MAX_TARGETS, MAX_TASKS, MIN_MIN, MAX_MIN = 3, 40, 30, 480
OKR_PREF = re.compile(r"qualified accounts", re.I)
DAY_CAPS = {"Vincent": 2, "Elle": 4}   # core/day_shape DEFAULTS extras (the real caps are read from day_shape.caps())


# ------------------------------------------------------------------------------------------------ template (pure)
def load_template() -> dict:
    return json.loads(TEMPLATE.read_text(encoding="utf-8"))


def check_template(t: dict) -> list:
    """The steps, checked: owner, >= 30 min, a link, after-keys that exist earlier. A bad template never starts anything."""
    steps = t.get("steps") if isinstance(t, dict) else None
    if not isinstance(steps, list) or not steps:
        raise ValueError("template has no steps")
    seen, out = set(), []
    for s in steps:
        k = str(s.get("key") or "")
        if not k or k in seen:
            raise ValueError(f"step key {k!r} missing or twice")
        if s.get("owner") not in OWNERS:
            raise ValueError(f"step {k}: owner must be Vincent, Elle or a Week Board bot")
        if int(s.get("minutes") or 0) < MIN_MIN:
            raise ValueError(f"step {k}: at least {MIN_MIN} minutes")
        if not str(s.get("link") or "").startswith("/assets/hole/"):
            raise ValueError(f"step {k}: needs a link to where it is done")
        if "{name}" not in str(s.get("title") or ""):
            raise ValueError(f"step {k}: the title names her ({{name}})")
        for a in s.get("after") or []:
            if a not in seen:
                raise ValueError(f"step {k}: after {a!r} is not an earlier step")
        seen.add(k)
        out.append({"key": k, "title": str(s["title"]), "owner": s["owner"], "minutes": int(s["minutes"]), "day_min": int(s.get("day_min") or 0),
                    "after": list(s.get("after") or []), "link": str(s["link"]), "info": str(s.get("info") or "")})
    return out


def _group(owner: str) -> str:
    return owner if owner in PEOPLE else "bot"


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def window(today: date) -> tuple:
    """The dates a step may get: today .. next Sunday (core/week_targets takes this week or next week only)."""
    return today, _monday(today) + timedelta(days=13)


def spread(steps: list, first: date, caps: dict, last: date | None = None) -> list:
    """Suggested days only (he changes them): each step on the first day >= first + day_min and >= its after-steps' days where its
    owner has room under the template's launch cap. With `last`, a step with no room by then still gets `last`."""
    used, day_of, out = {}, {}, []
    for s in steps:
        d = first + timedelta(days=s["day_min"])
        for a in s["after"]:
            d = max(d, day_of[a])
        g = _group(s["owner"])
        cap = int(caps.get(g) or 1)
        while used.get((d, g), 0) >= cap and not (last and d >= last):
            d += timedelta(days=1)
        if last and d > last:
            d = last
        used[(d, g)] = used.get((d, g), 0) + 1
        day_of[s["key"]] = d
        out.append({**s, "day": d.isoformat()})
    return out


def suggest(steps: list, today: date, caps: dict, start_from: date | None = None) -> list:
    """The rows step 2 opens with ("spread from <date>"): owner, suggested date, no time, minutes. Clamped to the window."""
    lo, hi = window(today)
    first = min(max(start_from or today + timedelta(days=1), lo), hi)
    return [{"key": p["key"], "title": p["title"], "owner": p["owner"], "day": p["day"], "time": None, "minutes": p["minutes"],
             "link": p["link"]} for p in spread(steps, first, caps, last=hi)]


def _hm(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:])


def _fmt(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def check_rows(rows, steps: list, today: date) -> list:
    """His assignment, checked: every template step exactly once; owner; minutes 30-480; a date in the window or none; an optional
    HH:MM start that needs a date and ends the same day."""
    if not isinstance(rows, list):
        raise ValueError("assign the steps first")
    by = {s["key"]: s for s in steps}
    keys = [str((r or {}).get("key") or "") for r in rows]
    if sorted(keys) != sorted(by) or len(set(keys)) != len(keys):
        raise ValueError("the steps changed: open the dialog again")
    lo, hi = window(today)
    out = []
    for r in rows:
        s = by[str(r["key"])]
        owner = str(r.get("owner") or "")
        owner = next((o for o in OWNERS if o.lower() == owner.lower()), None)
        if not owner:
            raise ValueError(f"'{s['title']}': owner must be Vincent, Elle or a bot")
        try:
            mins = int(r.get("minutes") or 0)
        except (TypeError, ValueError):
            mins = 0
        if not MIN_MIN <= mins <= MAX_MIN:
            raise ValueError(f"'{s['title']}': {MIN_MIN} to {MAX_MIN} minutes")
        day = str(r.get("day") or "").strip() or None
        if day:
            try:
                d = date.fromisoformat(day)
            except ValueError:
                raise ValueError(f"'{s['title']}': bad date") from None
            if not lo <= d <= hi:
                raise ValueError(f"'{s['title']}': pick a date from {lo.isoformat()} to {hi.isoformat()} (the Week Board holds this week and next), or No date")
        tm = str(r.get("time") or "").strip() or None
        if tm:
            if not TIME_RE.match(tm):
                raise ValueError(f"'{s['title']}': start time as HH:MM")
            if not day:
                raise ValueError(f"'{s['title']}': a start time needs a date")
            if _hm(tm) + mins > 24 * 60 - 1:
                raise ValueError(f"'{s['title']}': it must end the same day")
        out.append({"key": s["key"], "title": s["title"], "owner": owner, "day": day, "time": tm, "minutes": mins, "link": s["link"],
                    "info": s["info"]})
    order = {s["key"]: i for i, s in enumerate(steps)}
    return sorted(out, key=lambda r: order[r["key"]])


def warnings(rows: list, caps: dict, load) -> dict:
    """{key: text} for a person's dated step that takes their day over the planner's cap. load(person, day) = tasks already there.
    Allowed: his pick wins (a pinned step over the cap is a flag in day_shape, never a break)."""
    out, count = {}, {}
    for r in rows:
        if r["owner"] not in PEOPLE or not r.get("day"):
            continue
        k = (r["owner"], r["day"])
        if k not in count:
            count[k] = int(load(r["owner"], r["day"]) or 0)
        count[k] += 1
        cap = int(caps.get(r["owner"]) or DAY_CAPS.get(r["owner"], 2))
        if count[k] > cap:
            dl = date.fromisoformat(r["day"]).strftime("%a %d %b").replace(" 0", " ")
            txt = f"{r['owner']} has {count[k]} tasks on {dl} with this one (cap {cap}). Allowed: your pick wins."
            if not r.get("time"):
                txt += " Give it a time to pin it; without one the planner may move it to Later if the day is full."
            out[r["key"]] = txt
    return out


def parts(rows: list, today: date) -> list:
    """One heist part per Monday his dates touch (in order); undated steps go with the first part (no day = Later)."""
    weeks = sorted({_monday(date.fromisoformat(r["day"])).isoformat() for r in rows if r.get("day")}) or [_monday(today).isoformat()]
    out = [{"week": w, "part": i + 1, "rows": [r for r in rows if r.get("day") and _monday(date.fromisoformat(r["day"])).isoformat() == w]}
           for i, w in enumerate(weeks)]
    out[0]["rows"] += [r for r in rows if not r.get("day")]
    return out


# ------------------------------------------------------------------------------------------------ ledger
def _z(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    d.setdefault("v", 1)
    d.setdefault("starts", {})
    d.setdefault("log", [])
    return d


def _save(d: dict) -> None:
    d["log"] = d["log"][-200:]
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=STORE.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextlib.contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCKF, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _reset_for_tests() -> None:
    with contextlib.suppress(OSError):
        STORE.unlink()


# ------------------------------------------------------------------------------------------------ the outside world (real)
def _real_deps() -> dict:
    import models as M
    import week_targets as WT

    def create_model(person, name, notes):
        import models_page as MP
        body = {"name": name}
        if notes:
            body["about"] = notes
        data, code = MP.api_post("/api/models/v1/model", body, person)
        if code != 200 or not data.get("id"):
            raise ValueError(str(data.get("error") or "the model could not be made"))
        return data["id"]

    def retire_model(mid, person, why):
        M.save_model(mid, person, status="retired", note=why[:200])

    def item_off(iid):
        WT._item_off(WT._dp(), iid)

    def pin(person, key, ds, start, end):
        import week_clock as WC
        return WC.pin_task(person, key, ds, start, end)

    def unpin(person, ds, key):
        import week_clock as WC
        return WC.reset(person, ds, key)

    def caps():
        try:
            import day_shape as DS
            return dict(DS.caps()["extras"])
        except Exception:  # noqa: BLE001
            return dict(DAY_CAPS)

    def day_load(person, ds):
        """Open Week Board tasks of the person on that day + their pins there (what the planner must fit that day)."""
        weeks = WT.WM.load().get("weeks") or {}
        wk = (weeks.get(_monday(date.fromisoformat(ds)).isoformat()) or {}).get("tasks") or []
        keys = {"wt:" + str(t.get("id")) for t in wk if isinstance(t, dict) and t.get("owner") == person and not t.get("done") and t.get("day") == ds}
        try:
            import day_shape as DS
            keys |= {k for k, p in DS.pins_of(person, date.fromisoformat(ds)).items() if p.get("day") == ds}
        except Exception:  # noqa: BLE001
            pass
        return len(keys)

    return {"create_model": create_model, "mutate": WT._mutate, "okrs": WT.okr_titles,
            "read_week": lambda week: ((WT.WM.load().get("weeks") or {}).get(week) or {}),
            "models": lambda: {k: v for k, v in (M.load().get("models") or {}).items() if isinstance(v, dict)},
            "setup_count": lambda mid: len(M.setup(mid)["steps"]), "retire_model": retire_model, "item_off": item_off,
            "pin": pin, "unpin": unpin, "caps": caps, "day_load": day_load}


# ------------------------------------------------------------------------------------------------ preview / start / undo
def _clean_name(name) -> str:
    n = " ".join(str(name or "").split())
    if not NAME_RE.match(n):
        raise ValueError("Give her a name (2-40 letters).")
    return n


def _room(rec: dict, n_tasks: int, week: str) -> None:
    if len(rec.get("top3") or []) >= MAX_TARGETS:
        raise ValueError(f"The week of {week} already has {MAX_TARGETS} heists on the Week Board. Finish or remove one, or pick other dates.")
    if len(rec.get("tasks") or []) + n_tasks > MAX_TASKS:
        raise ValueError(f"The week of {week} has no room for {n_tasks} more tasks on the Week Board ({MAX_TASKS} a week at most).")


def preview(person: str | None, rows, today: date | None = None, deps: dict | None = None, template: dict | None = None) -> dict:
    """Step 2's live check: the rows cleaned, the heist parts they make and the cap warnings. Writes nothing."""
    if person != WHO:
        raise PermissionError("Only Vincent starts a model.")
    today = today or datetime.now(ICT).date()
    dp = deps or _real_deps()
    steps = check_template(template or load_template())
    rows = check_rows(rows, steps, today)
    ps = parts(rows, today)
    return {"ok": True, "rows": rows, "warnings": warnings(rows, dp["caps"](), dp["day_load"]),
            "parts": [{"week": p["week"], "part": p["part"], "steps": len(p["rows"])} for p in ps],
            "later": [r["key"] for r in rows if not r.get("day")]}


def _result(rec: dict, replayed: bool) -> dict:
    return {"ok": True, "request_id": rec["request_id"], "model": rec.get("model"), "name": rec.get("name"),
            "heists": [{"heist": p.get("heist"), "title": p.get("title"), "week": p["week"], "task_ids": p.get("ids") or []}
                       for p in rec.get("parts") or []],
            "task_ids": [i for p in rec.get("parts") or [] for i in p.get("ids") or []], "pins": rec.get("pins") or [],
            "later": rec.get("later") or [], "warnings": rec.get("warnings") or {},
            "state": "undone" if rec.get("undone") else "launching", "undone": bool(rec.get("undone")),
            "undo_until": rec.get("undo_until"), "replayed": replayed}


def start(person: str | None, name, notes, request_id: str, rows, today: date | None = None, now: datetime | None = None,
          deps: dict | None = None, template: dict | None = None) -> dict:
    if person != WHO:
        raise PermissionError("Only Vincent starts a model.")
    if not REQ_RE.match(str(request_id or "")):
        raise ValueError("request_id looks wrong")
    now = now or datetime.now(timezone.utc)
    today = today or now.astimezone(ICT).date()
    dp = deps or _real_deps()
    with _locked():
        d = load()
        hit = d["starts"].get(request_id)
        if hit and (hit.get("complete") or hit.get("undone")):
            return _result(hit, True)
        if hit:   # resume a start that broke halfway: the same name, rows and weeks as the first press
            name, notes, rows, today = hit["name"], hit.get("notes") or "", hit["rows"], date.fromisoformat(hit["today"])
        else:
            name = _clean_name(name)
            notes = " ".join(str(notes or "").split())[:400]
            rows = check_rows(rows, check_template(template or load_template()), today)
            taken = {str(m.get("name") or "").strip().lower() for m in dp["models"]().values() if m.get("status") != "retired"}
            if name.lower() in taken:
                raise ValueError(f"There is already a model called {name}.")
        ps = parts(rows, today)
        okr_by = {}
        for p in ps:
            okrs = dp["okrs"](date.fromisoformat(p["week"]))
            okr_by[p["week"]] = next((o for o in okrs if OKR_PREF.search(o)), okrs[0] if okrs else None)
            if not okr_by[p["week"]]:
                raise ValueError(f"No monthly OKR is set on the Goals page for the week of {p['week']}; a heist names the OKR it moves.")
            have = dp["read_week"](p["week"])
            if not any(t.get("start_req") == request_id and t.get("part") == p["part"] for t in have.get("top3") or []):
                _room(have, len(p["rows"]), p["week"])
        if hit:
            rec = hit
        else:   # 1. the model (written down before the board, so a retry resumes with her and never makes a second one)
            mid = dp["create_model"](person, name, notes)
            rec = {"request_id": request_id, "model": mid, "name": name, "notes": notes, "by": person, "at": _z(now),
                   "today": today.isoformat(), "rows": rows, "parts": [], "pins": [], "later": [r["key"] for r in rows if not r.get("day")],
                   "warnings": warnings(rows, dp["caps"](), dp["day_load"])}
            d["starts"][request_id] = rec
            d["log"].append({"at": _z(now), "line": f"{person} started model {mid} {name}"})
            _save(d)
        mid = rec["model"]
        total = float(dp["setup_count"](mid))
        stamp = rec["at"]
        made = {p["week"]: p for p in rec["parts"]}
        for p in ps:   # 2. one heist part per week, under the Week Board's own lock; only appends; found again on a retry
            if p["week"] in made and made[p["week"]].get("ids"):
                continue
            title = f"Launch {name}" if len(ps) == 1 else f"Launch {name} · wk{p['part']}"
            target = {"text": title[:120], "owner": "Vincent + Elle", "done": False, "okr": okr_by[p["week"]], "kpi": f"model_setup:{mid}",
                      "target": total, "manual": None, "model": mid, "start_req": request_id, "part": p["part"]}

            def add(wrec, p=p, target=target):
                wrec.setdefault("tasks", [])
                wrec.setdefault("top3", [])
                for i, t in enumerate(wrec["top3"]):
                    if t.get("start_req") == request_id and t.get("part") == p["part"]:
                        mine = [k for k in wrec["tasks"] if k.get("obj") == i]
                        return {"obj": i, "ids": [k["id"] for k in mine], "by_key": {k.get("step"): k["id"] for k in mine}}
                _room(wrec, len(p["rows"]), p["week"])
                obj = len(wrec["top3"])
                wrec["top3"].append(target)
                ids = {}
                for r in p["rows"]:
                    tid = uuid.uuid4().hex[:8]
                    info = (r["info"] + " " if r["info"] else "") + "Where: " + r["link"]
                    held = r.get("day") and not r.get("time") and r["owner"] in PEOPLE
                    wrec["tasks"].append({"id": tid, "obj": obj, "text": r["title"].replace("{name}", name)[:160], "owner": r["owner"],
                                          "day": r.get("day") or "", "time": r.get("time"), "notes": info[:1000], "minutes": r["minutes"],
                                          "link": r["link"], "step": r["key"], "done": False, "created_by": person, "at": stamp, "wakes": 0,
                                          **({"due": r["day"]} if held else {})})
                    ids[r["key"]] = tid
                return {"obj": obj, "ids": [ids[r["key"]] for r in p["rows"]], "by_key": ids}
            out = dp["mutate"](p["week"], add)
            keys = out.get("by_key") or {}
            rec["parts"] = [x for x in rec["parts"] if x["week"] != p["week"]] + [
                {"week": p["week"], "part": p["part"], "title": target["text"], "heist": f"heist:{p['week']}:{out['obj'] + 1}",
                 "ids": out["ids"], "by_key": keys}]
            _save(d)
        tid_of = {k: v for x in rec["parts"] for k, v in (x.get("by_key") or {}).items()}
        pinned = {(x["person"], x["key"]) for x in rec["pins"]}
        for r in rows:   # 3. his dates + times = pins, exactly like his own War Map moves (the planner never moves them)
            if r["owner"] not in PEOPLE or not r.get("day") or not r.get("time") or r["key"] not in tid_of:
                continue
            key = "wt:" + tid_of[r["key"]]
            if (r["owner"], key) in pinned:
                continue
            end = _fmt(_hm(r["time"]) + r["minutes"])
            dp["pin"](r["owner"], key, r["day"], r["time"], end)
            rec["pins"].append({"person": r["owner"], "key": key, "day": r["day"], "start": r["time"], "end": end})
            _save(d)
        rec.update(complete=True, undo_until=_z(_ts(rec["at"]) + timedelta(minutes=UNDO_MIN)))
        d["log"].append({"at": _z(now), "line": f"heist Launch {name}: {len(rows)} steps in {len(rec['parts'])} week(s), "
                                              f"{len(rec['pins'])} pinned, {len(rec['later'])} in Later"})
        _save(d)
        return _result(rec, False)


def undo(person: str | None, request_id: str, now: datetime | None = None, deps: dict | None = None) -> dict:
    if person != WHO:
        raise PermissionError("Only Vincent undoes a model start.")
    now = now or datetime.now(timezone.utc)
    dp = deps or _real_deps()
    with _locked():
        d = load()
        rec = d["starts"].get(str(request_id or ""))
        if not rec:
            raise ValueError("No model start with that id.")
        if rec.get("undone"):
            return _result(rec, True)
        if now > _ts(rec["at"]) + timedelta(minutes=UNDO_MIN):
            raise ValueError(f"Undo works for {UNDO_MIN} minutes after Start. Change her on the Models card instead.")
        drops, removed = [], 0

        def take(wrec):
            tops = wrec.get("top3") or []
            hits = [i for i, t in enumerate(tops) if t.get("start_req") == request_id]
            n = 0
            for i in sorted(hits, reverse=True):
                mine = [t for t in wrec.get("tasks") or [] if t.get("obj") == i]
                for t in mine:
                    drops.extend(v.get("id") for v in (t.get("day_items") or {}).values() if isinstance(v, dict) and v.get("id"))
                tops = tops[:i] + tops[i + 1:]
                rest = []
                for t in wrec.get("tasks") or []:
                    o = t.get("obj")
                    if o == i:
                        continue
                    if isinstance(o, int) and o > i:
                        t["obj"] = o - 1   # a later heist's tasks stay under their own target
                    rest.append(t)
                wrec["tasks"] = rest
                n += len(mine)
            wrec["top3"] = tops
            return {"removed": n}
        for p in rec.get("parts") or []:
            removed += dp["mutate"](p["week"], take)["removed"]
        for x in rec.get("pins") or []:
            with contextlib.suppress(Exception):
                dp["unpin"](x["person"], x["day"], x["key"])
        for iid in drops:
            with contextlib.suppress(Exception):
                dp["item_off"](iid)
        dp["retire_model"](rec["model"], person, f"Start undone by {person} {_z(now)} (start-model-1122)")
        rec.update(undone=True, undone_at=_z(now), undone_tasks=removed)
        d["log"].append({"at": _z(now), "line": f"{person} undid the start of {rec['model']} {rec['name']}"})
        _save(d)
        return _result(rec, False)


# ------------------------------------------------------------------------------------------------ dashboard dispatch (not routed yet)
def api_get(viewer: str | None, today: date | None = None, start_from: str | None = None) -> tuple:
    """GET /api/model-start/v1[?from=YYYY-MM-DD]: can_start (Vincent only: Elle's page never draws the button), the window and
    step 2's suggested rows ("spread from <date>")."""
    if viewer not in PEOPLE:
        return {"error": "sign in"}, 401
    starts = load()["starts"].values()
    launching = sorted({r["model"] for r in starts if r.get("complete") and not r.get("undone") and r.get("model")})
    if viewer != WHO:
        return {"ok": True, "can_start": False, "launching": launching}, 200
    today = today or datetime.now(ICT).date()
    tpl = load_template()
    try:
        sf = date.fromisoformat(start_from) if start_from else None
    except ValueError:
        return {"ok": False, "error": "bad date"}, 400
    lo, hi = window(today)
    recent = sorted(load()["starts"].values(), key=lambda r: r.get("at") or "", reverse=True)[:5]
    return {"ok": True, "can_start": True, "launching": launching, "rule": RULE, "window": [lo.isoformat(), hi.isoformat()], "undo_min": UNDO_MIN,
            "owners": list(OWNERS), "min_minutes": MIN_MIN, "rows": suggest(check_template(tpl), today, tpl.get("caps") or {}, sf),
            "recent": [_result(r, True) for r in recent]}, 200


def api_post(body: dict, person: str | None, deps: dict | None = None) -> tuple:
    """POST /api/model-start/v1 {op: preview, rows} | {op: start, name, notes, request_id, rows} | {op: undo, request_id}."""
    body = body if isinstance(body, dict) else {}
    op = str(body.get("op") or "")
    try:
        if op == "preview":
            return preview(person, body.get("rows"), deps=deps), 200
        if op == "start":
            return start(person, body.get("name"), body.get("notes"), str(body.get("request_id") or ""), body.get("rows"), deps=deps), 200
        if op == "undo":
            return undo(person, str(body.get("request_id") or ""), deps=deps), 200
        return {"ok": False, "error": "unknown op"}, 400
    except PermissionError as e:
        return {"ok": False, "error": str(e)}, 403
    except ValueError as e:
        return {"ok": False, "error": str(e)[:300]}, 400


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan"])
    ap.add_argument("--date")
    a = ap.parse_args()
    today = date.fromisoformat(a.date) if a.date else datetime.now(ICT).date()
    tpl = load_template()
    for r in suggest(check_template(tpl), today, tpl.get("caps") or {}):
        print(r["day"], f"{r['owner']:8}", f"{r['minutes']:3}m", r["title"].replace("{name}", "<name>"), "->", r["link"])


if __name__ == "__main__":
    main()
