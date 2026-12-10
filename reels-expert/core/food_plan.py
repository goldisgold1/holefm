"""food-1123: the Food calendar (Vincent Nov 23: "we need a food calendar ... plan in advance what we eat by the week so we dont have
decision fatigue, its autoplan by a bot or automatic when i insert the amount of cooked food i have and mealprepped").

Each person keeps a stock of what they cooked (name, portions, kcal + protein per portion). The week plans itself from that stock:
oldest food first, three meals a day (breakfast 08:00, lunch 12:30, last meal 17:30: Vincent's month input "last meal 17:30"), a
pinned swap wins, and a slot with nothing left says "nothing prepped" so you know when to cook. "Ate it" logs the portion in Self
through the Health Tracker's own meal path (Self's estimate-meal, apply) and takes one portion off the stock. Kcal/protein per
portion come from Self's own AI estimate when the food is added (estimate only, nothing logged). Store: state/food_plan.json."""
from __future__ import annotations

import fcntl
import json
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "food_plan.json"
LOCKF = ROOT / "state" / ".food_plan.lock"
PEOPLE = ("Vincent", "Elle")
ICT = timezone(timedelta(hours=7))
SLOTS = (("breakfast", "Breakfast", "08:00"), ("lunch", "Lunch", "12:30"), ("last", "Last meal", "17:30"))


def _today() -> date:
    return datetime.now(ICT).date()


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {p: {"stock": (d.get(p) or {}).get("stock") or [], "eaten": (d.get(p) or {}).get("eaten") or {},
                "pins": (d.get(p) or {}).get("pins") or {}, "targets": (d.get(p) or {}).get("targets") or {}} for p in PEOPLE}


@contextmanager
def _edit():
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCKF, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        yield d
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(FILE)


def plan(mine: dict, monday: date, today: date) -> list:
    """7 days x 3 slots. Past slots show what was eaten; today and later are filled from the stock left, oldest first, a pin wins,
    never more portions than the stock holds. Each day carries its kcal / protein total."""
    left = {s["id"]: int(s.get("portions") or 0) for s in mine["stock"]}
    by_id = {s["id"]: s for s in mine["stock"]}
    held = {}   # a pinned meal keeps its portion: pins from today on are set aside before the rest is filled
    for d0, ps in (mine["pins"] or {}).items():
        if d0 >= today.isoformat() and d0 < (monday + timedelta(days=7)).isoformat():
            for k0, it in (ps or {}).items():
                if it in left and left[it] - held.get(it, 0) > 0 and not (mine["eaten"].get(d0) or {}).get(k0):
                    held[it] = held.get(it, 0) + 1
    pinned_ok = {(d0, k0) for d0, ps in (mine["pins"] or {}).items() for k0, it in (ps or {}).items() if it in held}
    free = {k: v - held.get(k, 0) for k, v in left.items()}
    order = sorted(mine["stock"], key=lambda s: (s.get("cooked_at") or "", s.get("name") or ""))
    days, last = [], None
    for i in range(7):
        d = (monday + timedelta(days=i)).isoformat()
        row = {"date": d, "slots": [], "kcal": 0, "protein": 0}
        for key, label, at in SLOTS:
            ate = (mine["eaten"].get(d) or {}).get(key)
            cell = {"slot": key, "label": label, "at": at}
            if ate:
                cell.update(state="eaten", name=ate.get("name"), kcal=ate.get("kcal"), protein=ate.get("protein"), item=ate.get("item"))
            elif d < today.isoformat():
                cell.update(state="past")
            else:
                pin = (mine["pins"].get(d) or {}).get(key)
                pick = pin if pin and (d, key) in pinned_ok else None
                if not pick:
                    avail = [s["id"] for s in order if free.get(s["id"], 0) > 0]
                    pick = next((x for x in avail if x != last), avail[0] if avail else None)
                    if pick:
                        free[pick] -= 1
                if pick:
                    s = by_id[pick]
                    cell.update(state="planned", item=pick, name=s.get("name"), kcal=s.get("kcal"), protein=s.get("protein"), pinned=bool(pin and pick == pin))
                    last = pick
                else:
                    cell.update(state="empty")
            if cell.get("kcal") is not None and cell.get("state") in ("eaten", "planned"):
                row["kcal"] += float(cell.get("kcal") or 0)
                row["protein"] += float(cell.get("protein") or 0)
            row["slots"].append(cell)
        days.append(row)
    return days


def cover(days: list, today: date) -> dict:
    """How long the stock lasts: the first day from today with an empty slot (cook by then)."""
    for r in days:
        if r["date"] >= today.isoformat() and any(c["state"] == "empty" for c in r["slots"]):
            short = sum(1 for x in days if x["date"] >= r["date"] for c in x["slots"] if c["state"] == "empty")
            return {"cook_by": r["date"], "short": short}
    return {"cook_by": None, "short": 0}


def view(person: str, viewer: str, week: date | None = None, today: date | None = None) -> dict:
    today = today or _today()
    w = week or today
    monday = w - timedelta(days=w.weekday())
    mine = load()[person]
    days = plan(mine, monday, today)
    return {"ok": True, "person": person, "viewer": viewer, "can_edit": person == viewer, "monday": monday.isoformat(), "today": today.isoformat(),
            "stock": sorted(mine["stock"], key=lambda s: s.get("cooked_at") or ""), "days": days, "cover": cover(days, today),
            "targets": mine["targets"], "slots": [{"slot": k, "label": l, "at": a} for k, l, a in SLOTS]}


def _estimate(person: str, text: str, apply: bool, day: str | None = None) -> dict:
    import health_tracker as HT
    out = HT.save(person, {"op": "meal", "text": text, "apply": apply, **({"date": day} if day else {})})
    return out.get("estimate") or {}


def _num(v):
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return None


def act(viewer: str | None, body: dict, estimate=None, today: date | None = None) -> tuple[dict, int]:
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    body = body if isinstance(body, dict) else {}
    do = str(body.get("do") or "")
    today = today or _today()
    estimate = estimate or _estimate
    if do == "add":
        name = " ".join(str(body.get("name") or "").split())[:80]
        try:
            portions = int(body.get("portions") or 0)
        except (TypeError, ValueError):
            portions = 0
        if not name or not 1 <= portions <= 60:
            return {"error": "Write what you cooked and how many portions (1-60)."}, 400
        kcal, protein = _num(body.get("kcal")), _num(body.get("protein"))
        src = "you"
        if kcal is None or protein is None:
            try:
                est = estimate(viewer, f"One portion of {name} (meal prep, {portions} portions cooked).", False)
            except Exception as exc:  # noqa: BLE001
                return {"error": f"Self could not estimate it ({type(exc).__name__}). Type the kcal and protein per portion."}, 502
            kcal = kcal if kcal is not None else _num(est.get("calories"))
            protein = protein if protein is not None else _num(est.get("proteinGrams") or est.get("protein"))
            src = "Self estimate"
        if kcal is None or protein is None:
            return {"error": "No kcal / protein: type them per portion."}, 400
        item = {"id": "f" + uuid.uuid4().hex[:10], "name": name, "portions": portions, "kcal": kcal, "protein": protein,
                "cooked_at": today.isoformat(), "source": src}
        with _edit() as d:
            d[viewer]["stock"].append(item)
        return {"ok": True, "item": item}, 200
    if do == "ate":
        day, slot, item_id = str(body.get("date") or ""), str(body.get("slot") or ""), str(body.get("item") or "")
        if day not in (today.isoformat(), (today - timedelta(days=1)).isoformat()):
            return {"error": "You can log today or yesterday."}, 400
        if slot not in [k for k, _, _ in SLOTS]:
            return {"error": "Pick the meal."}, 400
        mine = load()[viewer]
        s = next((x for x in mine["stock"] if x["id"] == item_id), None)
        if not s or int(s.get("portions") or 0) < 1:
            return {"error": "No portion of that left in your stock."}, 409
        if (mine["eaten"].get(day) or {}).get(slot):
            return {"error": "That meal is already logged."}, 409
        try:
            estimate(viewer, f"1 portion of {s['name']}: {s['kcal']:g} kcal, {s['protein']:g} g protein (meal prep, food calendar).", True, day)
        except Exception as exc:  # noqa: BLE001
            return {"error": f"Self did not log it ({type(exc).__name__}). Nothing changed; try again."}, 502
        with _edit() as d:
            m = d[viewer]
            for x in m["stock"]:
                if x["id"] == item_id:
                    x["portions"] = int(x.get("portions") or 0) - 1
            m["stock"] = [x for x in m["stock"] if int(x.get("portions") or 0) > 0]
            m["eaten"].setdefault(day, {})[slot] = {"item": item_id, "name": s["name"], "kcal": s["kcal"], "protein": s["protein"],
                                                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        return {"ok": True}, 200
    if do == "pin":
        day, slot, item_id = str(body.get("date") or ""), str(body.get("slot") or ""), str(body.get("item") or "")
        if slot not in [k for k, _, _ in SLOTS] or day < today.isoformat():
            return {"error": "Pick a meal from today on."}, 400
        with _edit() as d:
            if item_id:
                d[viewer]["pins"].setdefault(day, {})[slot] = item_id
            else:
                (d[viewer]["pins"].get(day) or {}).pop(slot, None)
        return {"ok": True}, 200
    if do == "portions":
        item_id = str(body.get("item") or "")
        try:
            n = int(body.get("portions"))
        except (TypeError, ValueError):
            return {"error": "portions is a number"}, 400
        with _edit() as d:
            m = d[viewer]
            for x in m["stock"]:
                if x["id"] == item_id:
                    x["portions"] = max(0, min(60, n))
            m["stock"] = [x for x in m["stock"] if int(x.get("portions") or 0) > 0]
        return {"ok": True}, 200
    if do == "targets":
        k, p = _num(body.get("kcal")), _num(body.get("protein"))
        with _edit() as d:
            d[viewer]["targets"] = {"kcal": k, "protein": p}
        return {"ok": True}, 200
    return {"error": "do is add, ate, pin, portions or targets"}, 400


def api_get(viewer: str | None, q: dict) -> tuple[dict, int]:
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    person = (q.get("person") or [viewer])[0]
    if person not in PEOPLE:
        person = viewer
    w = (q.get("week") or [""])[0]
    try:
        wk = date.fromisoformat(w) if w else None
    except ValueError:
        return {"error": "week is a date"}, 400
    return view(person, viewer, wk), 200
