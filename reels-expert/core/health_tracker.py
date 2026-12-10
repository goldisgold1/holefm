"""Health Tracker on the Daily Planner (#day -> "Health Tracker" button; PC Claude 2026-11-08, tag health-1108).

Owner words, Vincent 2026-11-08 ~12:10 ICT: "I want you to move me and elles workout and deficits tracker ( health tracker) and sleep
and shit to the daily planner but hide it behind a Health Tracker button so we could track that on our own"; "No[w] health data live
inside self os hud and self os rn"; 14:30 ICT: "bring all the data and the auto calculations as well it suppose to be the same thing
... we not suppose to caclulate deficit outrselves ... bring over all the of the input boxes".

A PORT of Self OS's own trackers (Self 1.6.90 source /root/self-build: src/renderer/src/pages/FitnessPage.tsx + SleepPage.tsx, the
Focus HUD's fitness/sleep editor, server getFitnessSummary / fitnessProfile / saveSleepLog / applyMealEstimate), over the SAME
stored records, so a value typed in Self, the Self HUD, ChatGPT or here shows everywhere with the same computed numbers:
  inputs   the 8 Quick Fitness Log boxes (metric:log, id fitness_<date>_<metricId> like Self's Fitness page): body_weight_kg,
           body_fat_percent, shoulder_width_cm, waist_circumference_cm, fitness_steps, calories_intake, calories_burned,
           protein_grams; Workout done (workout_done); the AI Calories Tracker (integration:estimate-meal: text / food photo, Self's
           own model + key, "Estimate only" or "Estimate + add" -> db_meals + calories / protein); Meal Logs (db_meals); Sleep
           (sleep:save / sleep:remove: wake date, bedtime, wake time, time awake, sleep score, REM, deep, awakenings, notes); the
           Fitness profile (db_fitness via workspace:save-record: height, age, sex, NEAT step multiplier, base NEAT, thermic food
           ratio, target deficit, AI food model).
  computed exactly as Self's getFitnessSummary (fitness_summary below; JS Math.round kept): BMR (Mifflin-St Jeor: 10*kg + 6.25*cm
           - 5*age + 5 / -161), NEAT = steps * multiplier + base, deficit = BMR + NEAT + burned + calories * thermic ratio - calories
           (only when weight, steps, calories and burned are all logged that day; else "missing ..."), V-taper = shoulder / waist;
           sleep = (wake - bed) - awake, 7-day averages as Self's getSleepOverview. Nobody types a deficit.
  planner  core/day_sop.py (state/day_sop_ticks.json): the Workout step tick (won day + streak), the Sleep step tick (lights out),
           the day review workout / deficit / weight that the check-in, the COS's SOP_TICK lines, War Map v2 and state/my_day.json
           read. A save here keeps them in step: workout -> step + review.workout, weight -> review.weight, and review.deficit =
           Self's computed deficit >= the profile's target deficit (whenever Self can compute it). Workout "what / minutes"
           (Self has no field) live in days[d][person]["health"]; day_sop_ticks.json is not synced to the bots.
Who: only the signed-in person writes their own log (Self as that person, the headers HoleAI gives their browser); the other person
is read-only. Days: today or yesterday (ICT). UNPINNED. Never logs or prints keys or session tokens.
CLI: python -m core.health_tracker show --person Vincent [--days 30] | proof --person Vincent [--n 3]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import day_sop as DS  # noqa: E402
import self_link as SL  # noqa: E402

ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
SESS_FILE = Path("/root/.health_self_sessions.json")   # Self sessions for this module (0600, never printed)
CLIENT_ID = "holefm-health"
SOURCE = "hole.fm"
# Self's Quick Fitness Log, in its order (FitnessPage.tsx / the Focus HUD's FITNESS_TRACKER_METRIC_IDS)
FIT = (("body_weight_kg", "Weight", "kg"), ("body_fat_percent", "Body fat", "%"), ("shoulder_width_cm", "Shoulder width", "cm"),
       ("waist_circumference_cm", "Waist", "cm"), ("fitness_steps", "Steps", ""), ("calories_intake", "Calories eaten", "kcal"),
       ("calories_burned", "Calories burned", "kcal"), ("protein_grams", "Protein", "g"))
FIT_IDS = tuple(m for m, _, _ in FIT)
PROFILE_DEFAULT = {"id": "fitness_profile_default", "title": "Default fitness profile", "status": "Active", "heightCm": 170, "age": 21,
                   "sex": "male", "neatStepMultiplier": 0.05, "baseNeat": 200, "thermicFoodRatio": 0.1, "targetDeficit": 700,
                   "notificationsEnabled": True, "calorieReminderTime": "20:30", "workoutReminderTime": "18:00", "aiModel": "gpt-5-mini"}
PROFILE_NUM = {"heightCm": (50, 260), "age": (5, 120), "neatStepMultiplier": (0, 1), "baseNeat": (0, 2000), "thermicFoodRatio": (0, 0.5),
               "targetDeficit": (0, 3000)}
WORKOUT_RX = re.compile(r"work ?out|jkd|boxing|\bgym\b|training", re.I)
HABIT_RX = re.compile(r"meal|groc|wind ?down|sleep ?early|early ?sleep|lights|calories? track|fiber|last meal|water|walk|stretch", re.I)
SRC_WORD = {"hud": "Self HUD", "manual": "Self", "chatgpt": "ChatGPT", "fitness_ai": "Self food AI", "fitness_page": "Self Fitness page",
            "sleep_tracker": "Self sleep log", "hole.fm": "Health Tracker", "fitness_formula": "Self", "time_tracking": "Self", "focus_hud": "Self"}
ALLOWED_RPC = ("metric:log", "sleep:save", "sleep:remove", "workspace:save-record", "integration:estimate-meal")
ROLE_REVENUE = {"coo": True, "manager": True, "chatter": False, "personal": False}   # HoleAI server/accounts.ts ROLES[*].revenue
_CACHE: dict = {}
_HU: dict = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    return DS._today(DS._now())


def _hm_ict(iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ICT).strftime("%H:%M")
    except ValueError:
        return None


def jround(x: float) -> float:
    """JavaScript Math.round (halves go up, also for negatives)."""
    return math.floor(x + 0.5)


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ------------------------------------------------------------------------------------------------ Self's formulas (ported)
def fitness_summary(profile: dict, num, day: str) -> dict:
    """Self's getFitnessSummary(date), line for line. num(metricId) = Self's numericObservation(metricId, date)."""
    p = {**PROFILE_DEFAULT, **(profile or {})}
    height = float(p.get("heightCm") if p.get("heightCm") is not None else 170)
    age = float(p.get("age") if p.get("age") is not None else 21)
    sex = "female" if str(p.get("sex") or "male") == "female" else "male"
    mult = float(p.get("neatStepMultiplier") if p.get("neatStepMultiplier") is not None else 0.05)
    base = float(p.get("baseNeat") if p.get("baseNeat") is not None else 200)
    ratio = float(p.get("thermicFoodRatio") if p.get("thermicFoodRatio") is not None else 0.1)
    w, bf, sh, wa = num("body_weight_kg"), num("body_fat_percent"), num("shoulder_width_cm"), num("waist_circumference_cm")
    vt = None if sh is None or wa is None or wa <= 0 else sh / wa
    steps, cal, burned, protein = num("fitness_steps"), num("calories_intake"), num("calories_burned"), num("protein_grams")
    bmr = None if w is None else 10 * w + 6.25 * height - 5 * age + (5 if sex == "male" else -161)
    neat = None if steps is None else steps * mult + base
    deficit = None if bmr is None or neat is None or cal is None or burned is None else bmr + neat + burned + cal * ratio - cal
    missing = [k for k, v in (("weightKg", w), ("steps", steps), ("calories", cal), ("burned", burned)) if v is None]
    r1 = lambda v: None if v is None else jround(v * 10) / 10  # noqa: E731
    return {"date": day, "heightCm": height, "age": age, "sex": sex, "weightKg": w, "bodyFatPercent": bf, "shoulderWidthCm": sh,
            "waistCm": wa, "shoulderWidthToWaistRatio": None if vt is None else jround(vt * 1000) / 1000, "steps": steps,
            "calories": cal, "burned": burned, "protein": protein, "bmr": r1(bmr), "neat": r1(neat), "deficit": r1(deficit),
            "formula": f"BMR ({sex}): 10*kg + 6.25*cm - 5*age {'+ 5' if sex == 'male' else '- 161'}; deficit = BMR + NEAT + Burned + Calories*{ratio:g} - Calories",
            "missingInputs": missing, "neatRule": f"steps * {mult:g} + {base:g}", "targetDeficit": _num(p.get("targetDeficit"))}


def sleep_minutes(bed_iso: str, wake_iso: str, awake_min: float) -> int | None:
    b = datetime.fromisoformat(bed_iso.replace("Z", "+00:00"))
    w = datetime.fromisoformat(wake_iso.replace("Z", "+00:00"))
    tib = jround((w - b).total_seconds() / 60)
    return tib - jround(awake_min or 0) if tib > 0 else None


# ------------------------------------------------------------------------------------------------ Self read (read-only SQLite)
def _self_read(person: str) -> dict:
    """The person's Self health data, cached on Self's db / -wal mtimes (any Self write shows at once)."""
    try:
        stamp = SL.stamp(person)
    except Exception:  # noqa: BLE001
        stamp = (0, 0)
    key = ("self", person)
    c = _CACHE.get(key)
    if c and c["stamp"] == stamp and time.time() - c["t"] < 300:
        return c["data"]
    out = {"ok": False, "error": None, "defs": {}, "obs": {}, "sleep": {}, "floors": [], "goals": [], "profile": dict(PROFILE_DEFAULT),
           "profile_saved": False, "meals": []}
    try:
        con = SL.connect(person)
    except Exception as exc:  # noqa: BLE001 - the tracker still shows the planner side
        out["error"] = f"Self is not readable for {person} ({type(exc).__name__})"
        _CACHE[key] = {"stamp": stamp, "t": time.time(), "data": out}
        return out
    try:
        for mid, dj in con.execute("select id, data_json from metric_definitions"):
            try:
                d = json.loads(dj)
            except ValueError:
                continue
            out["defs"][mid] = {"name": str(d.get("name") or "").strip(), "type": d.get("valueType"), "unit": d.get("unit")}
        obs: dict = {}
        for (dj,) in con.execute("select data_json from metric_observations"):
            try:
                o = json.loads(dj)
            except ValueError:
                continue
            k = (o.get("metricId"), str(o.get("date") or "")[:10])
            t = str(o.get("updatedAt") or o.get("createdAt") or "")
            if k not in obs or t > obs[k]["_t"]:   # Self's observationFor(): the latest write of that metric that day
                obs[k] = {"id": o.get("id"), "n": o.get("numericValue"), "b": o.get("booleanValue"), "src": o.get("source"), "_t": t}
        out["obs"] = obs
        cur = con.execute("select * from sleep_logs")
        cols = [x[0] for x in cur.description]
        for row in cur:
            r = dict(zip(cols, row))
            out["sleep"][str(r["date"])] = {"id": r["id"], "date": str(r["date"]), "bedtime": r["bedtime"], "wakeTime": r["wake_time"],
                                             "timeInBedMinutes": r["time_in_bed_minutes"], "sleepMinutes": r["sleep_minutes"],
                                             "awakeMinutes": r["awake_minutes"], "sleepScore": r["sleep_score"], "remMinutes": r["rem_minutes"],
                                             "deepMinutes": r["deep_minutes"], "awakenings": r["awakenings"], "notes": r["notes"] or ""}
        recs = SL.records(con, ("db_fitness", "db_meals"))
        prof = next((r for r in recs.get("db_fitness") or [] if r.get("status") != "Paused"), None)   # Self's fitnessProfile()
        if prof:
            out["profile"] = {**PROFILE_DEFAULT, **{k: prof.get(k) for k in PROFILE_DEFAULT if prof.get(k) is not None}, "id": prof.get("id")}
            out["profile_saved"] = True
        out["meals"] = sorted(({"id": r.get("id"), "title": str(r.get("title") or ""), "date": str(r.get("date") or "")[:10],
                                "calories": _num(r.get("calories")), "proteinGrams": _num(r.get("proteinGrams")), "carbsGrams": _num(r.get("carbsGrams")),
                                "fatGrams": _num(r.get("fatGrams")), "status": r.get("status"), "source": r.get("source"),
                                "confidence": _num(r.get("confidence")), "description": str(r.get("description") or "")[:600]}
                               for r in recs.get("db_meals") or []), key=lambda m: (m["date"], m["id"] or ""), reverse=True)
        for (dj,) in con.execute("select data_json from floor_definitions"):
            try:
                f = json.loads(dj)
            except ValueError:
                continue
            if f.get("active") is not False and not f.get("archived"):
                out["floors"].append({k: f.get(k) for k in ("name", "metricId", "metricIds", "cadence", "desiredFloor", "trackFrom", "trackUntil")})
        for (dj,) in con.execute("select data_json from goals"):
            try:
                g = json.loads(dj)
            except ValueError:
                continue
            t = str(g.get("title") or "")
            if not g.get("archived") and str(g.get("status") or "") in ("Active", "In progress", "active") and re.search(
                    r"\bkg\b|body ?fat|deficit|kcal|weight|lose|sleep|health|%", t, re.I):
                out["goals"].append({"title": t.strip(), "deadline": str(g.get("deadline") or "")[:10] or None})
        out["ok"] = True
    except sqlite3.Error as exc:
        out["error"] = f"Self read failed ({type(exc).__name__})"
    finally:
        con.close()
    _CACHE[key] = {"stamp": stamp, "t": time.time(), "data": out}
    return out


def _numfn(S: dict, d: str):
    return lambda mid: _num((S["obs"].get((mid, d)) or {}).get("n"))


def _habits(S: dict, today: date) -> list[dict]:
    """Health habits the person tracks in Self (meal prep, groceries, wind down, sleep early ...): a live floor or a reading in the
    last 60 days, one per name. Workout metrics belong to the Workout card."""
    t, lo = today.isoformat(), (today - timedelta(days=60)).isoformat()
    floored = set()
    for f in S["floors"]:
        if f.get("trackUntil") and str(f["trackUntil"])[:10] < t:
            continue
        floored |= set(f.get("metricIds") or []) | ({f["metricId"]} if f.get("metricId") else set())
    last: dict = {}
    for (mid, d) in S["obs"]:
        if d >= lo:
            last[mid] = max(last.get(mid, ""), d)
    picked: dict = {}
    for mid, df in S["defs"].items():
        nm = df["name"]
        if not nm or not HABIT_RX.search(nm) or WORKOUT_RX.search(nm) or df["type"] not in ("boolean", "number"):
            continue
        if mid not in floored and mid not in last:
            continue
        k = " ".join(sorted(re.sub(r"(.)\1+", r"\1", w) for w in re.findall(r"[a-z]+", nm.lower())))   # "wwind down" = "wind down"
        score = (mid in floored, last.get(mid, ""))
        if k not in picked or score > picked[k][0]:
            picked[k] = (score, {"id": mid, "name": nm, "type": df["type"]})
    return sorted((v[1] for v in picked.values()), key=lambda h: h["name"].lower())[:8]


# ------------------------------------------------------------------------------------------------ planner side (day_sop)
def _planner(person: str) -> dict:
    cfg = DS.steps()
    allsteps = cfg[person]["am"] + cfg[person]["pm"]
    return {"ticks": DS._load(DS.TICKS, {}) or {}, "checkins": DS._load(DS.CHECKINS, {}) or {},
            "wk_ids": [s["id"] for s in allsteps if s.get("kind") == "workout"],
            "sleep_ids": [s["id"] for s in allsteps if s.get("kind") == "sleep"],
            "steps": {s["id"]: s for s in allsteps}}


def _who_word(by: str | None) -> str:
    return {"chief": "the COS (chat)", "rosie": "Rosie (chat)", "check-in": "the check-in", "health-tracker": "Health Tracker"}.get(
        str(by or ""), "the planner")


def _sleep_out(sl: dict | None) -> dict | None:
    if not sl:
        return None
    return {**sl, "bed": _hm_ict(sl["bedtime"]), "wake": _hm_ict(sl["wakeTime"])}


def _day(person: str, d: str, S: dict, P: dict, habits: list[dict]) -> dict:
    rec = ((P["ticks"].get("days") or {}).get(d) or {}).get(person) or {}
    rv = rec.get("review") or {}
    hx = rec.get("health") or {}
    obs = S["obs"]
    num = _numfn(S, d)
    fs = fitness_summary(S["profile"], num, d)
    src = {m: SRC_WORD.get(str((obs.get((m, d)) or {}).get("src") or ""), "Self") for m in FIT_IDS if (m, d) in obs}
    # workout: Self's workout_done, any workout-like Self metric (JKD, "work out done"), the planner's Workout step / review
    wk_src, wk_no = [], False
    for i in P["wk_ids"]:
        t = rec.get(i)
        if isinstance(t, dict):
            if t.get("done"):
                wk_src.append("Daily Planner" if not t.get("by") else _who_word(t.get("by")))
            else:
                wk_no = True
    if rv.get("workout") is True and not wk_src:
        wk_src.append(_who_word(rv.get("by") or "check-in"))
    if rv.get("workout") is False:
        wk_no = True
    sw = obs.get(("workout_done", d))
    self_wk = sw.get("b") if sw else None
    if self_wk is True:
        wk_src.append(SRC_WORD.get(str(sw.get("src")), "Self"))
    elif self_wk is False:
        wk_no = True
    extra = sorted({(S["defs"].get(m) or {}).get("name") or "" for (m, dd), o in obs.items() if dd == d and m != "workout_done"
                    and WORKOUT_RX.search((S["defs"].get(m) or {}).get("name") or "")
                    and (o.get("b") is True or (_num(o.get("n")) or 0) > 0)} - {""})
    if extra:
        wk_src.append("Self: " + ", ".join(extra))
    tgt = fs["targetDeficit"]
    deficit = {"kcal": fs["deficit"], "in_deficit": None if fs["deficit"] is None else fs["deficit"] > 0,
               "target": tgt, "met": None if fs["deficit"] is None or tgt is None else fs["deficit"] >= tgt,
               "missing": fs["missingInputs"], "stored": _num((obs.get(("calorie_deficit", d)) or {}).get("n")),
               "chat": rv.get("deficit") if isinstance(rv.get("deficit"), bool) and rv.get("by") in ("chief", "rosie") else None}
    w = fs["weightKg"]
    wsrc = src.get("body_weight_kg")
    if w is None and rv.get("weight") is not None:   # a weight the COS logged from chat before it reached Self
        w, wsrc = float(rv["weight"]), _who_word(rv.get("by") or "check-in")
    sl = _sleep_out(S["sleep"].get(d))
    sh = _num((obs.get(("sleep_hours", d)) or {}).get("n"))
    lo = [bool((rec.get(i) or {}).get("done")) for i in P["sleep_ids"] if isinstance(rec.get(i), dict)]
    hv = {}
    for h in habits:
        o = obs.get((h["id"], d))
        if o:
            hv[h["id"]] = bool(o.get("b")) if h["type"] == "boolean" else _num(o.get("n"))
    meals = [m for m in S["meals"] if m["date"] == d]
    return {"date": d, "fitness": fs, "src": src, "weight_any": w, "weight_src": wsrc,
            "workout": {"done": True if wk_src else (False if wk_no else None), "self": self_wk, "src": sorted(set(wk_src)),
                        "what": hx.get("workout_what") or (", ".join(extra) if extra else None), "minutes": hx.get("workout_min"),
                        "step_done": any(bool((rec.get(i) or {}).get("done")) for i in P["wk_ids"]) if P["wk_ids"] else None},
            "deficit": deficit,
            "sleep": {"log": sl, "minutes": sl["sleepMinutes"] if sl else (jround(sh * 60) if sh is not None else None),
                      "src": "Self sleep log" if sl else (SRC_WORD.get(str((obs.get(("sleep_hours", d)) or {}).get("src")), "Self") if sh is not None else None),
                      "lights_out": (any(lo) if lo else None) if P["sleep_ids"] else None},
            "habits": hv, "meals": meals,
            "checkin": bool(((P["checkins"].get(d) or {}).get(person) or {}).get("checked_in_at")),
            "logged": any(x is not None for x in (fs["weightKg"], fs["calories"], fs["steps"], fs["burned"], self_wk, sl, sh)) or bool(wk_src) or bool(hv)}


# ------------------------------------------------------------------------------------------------ read model
def view(person: str | None, viewer: str | None, days: int = 30) -> dict:
    person = person if person in PEOPLE else (viewer if viewer in PEOPLE else "Vincent")
    days = max(7, min(int(days or 30), 90))
    today = _today()
    S = _self_read(person)
    P = _planner(person)
    t = today.isoformat()
    habits = _habits(S, today)
    rows = [_day(person, (today - timedelta(days=i)).isoformat(), S, P, habits) for i in range(days)]

    def run(pred, start):
        n = 0
        for r in rows[start:]:
            if not pred(r):
                break
            n += 1
        return n
    wk_streak = run(lambda r: r["workout"]["done"] is True, 0 if rows[0]["workout"]["done"] else 1)
    df_streak = run(lambda r: r["deficit"]["met"] is True, 0 if rows[0]["deficit"]["met"] else 1)

    def win(n):
        rr = rows[:n]
        sl = [r["sleep"]["minutes"] for r in rr if r["sleep"]["minutes"] is not None]
        mets = [r["deficit"]["met"] for r in rr if r["deficit"]["met"] is not None]
        ws = [r["weight_any"] for r in rr if r["weight_any"]]
        return {"workouts": sum(1 for r in rr if r["workout"]["done"]), "deficit_met": sum(1 for m in mets if m), "deficit_days": len(mets),
                "deficit_sum": jround(sum(r["deficit"]["kcal"] for r in rr if r["deficit"]["kcal"] is not None)),
                "sleep_avg": jround(sum(sl) / len(sl)) if sl else None, "sleep_days": len(sl),
                "weight_last": ws[0] if ws else None, "weight_first": ws[-1] if ws else None,
                "weight_change": round(ws[0] - ws[-1], 1) if len(ws) > 1 else None, "logged_days": sum(1 for r in rr if r["logged"])}
    monday = today - timedelta(days=today.weekday())
    week = [r for r in rows if r["date"] >= monday.isoformat()]
    last_w = next(((r["date"], r["weight_any"]) for r in rows if r["weight_any"]), (None, None))
    if last_w[1] is None:
        ws = sorted((d, o["n"]) for (m, d), o in S["obs"].items() if m == "body_weight_kg" and (_num(o.get("n")) or 0) > 0)
        last_w = ws[-1] if ws else (None, None)
    # Self's getSleepOverview(date): the 14 logs up to that wake date, 7-day averages from the logs in the last 7 days
    logs = sorted(S["sleep"].values(), key=lambda s: s["date"], reverse=True)

    def sleep_over(d):
        rec = [s for s in logs if s["date"] <= d][:14]
        wk = [s for s in rec if s["date"] >= (date.fromisoformat(d) - timedelta(days=6)).isoformat()]
        avg = lambda k: (jround(sum(s[k] for s in wk if s[k] is not None) / len([s for s in wk if s[k] is not None])) if [s for s in wk if s[k] is not None] else None)  # noqa: E731
        return {"date": d, "recent": [_sleep_out(s) for s in rec], "averages7d": {k: avg(k) for k in ("sleepMinutes", "sleepScore", "remMinutes", "deepMinutes")}}
    step = lambda kind: next((s for s in P["steps"].values() if s.get("kind") == kind), None)  # noqa: E731
    try:
        tm = DS._times(person, today)
    except Exception:  # noqa: BLE001
        tm = {}
    wk_s, sl_s = step("workout"), step("sleep")
    can = viewer == person and viewer in PEOPLE
    prof = S["profile"]
    return {
        "person": person, "viewer": viewer, "can_edit": can, "today": t, "tz": "Asia/Bangkok",
        "editable_days": [t, (today - timedelta(days=1)).isoformat()] if can else [],
        "self": {"ok": S["ok"], "error": S["error"]},
        "profile": {k: prof.get(k) for k in PROFILE_DEFAULT}, "profile_saved": S["profile_saved"],
        "fit_fields": [{"id": m, "label": lab, "unit": u} for m, lab, u in FIT],
        "targets": {"deficit": _num(prof.get("targetDeficit")), "sleep_minutes": 420},
        "plan": {"workout_step": bool(wk_s), "sleep_step": bool(sl_s),
                 "workout_at": (tm.get("workout") or (wk_s or {}).get("at")) if wk_s else None,
                 "lights_out_at": (tm.get("sleep") or (sl_s or {}).get("at")) if sl_s else None},
        "goals": S["goals"][:4], "habits": habits, "days": rows,
        "sleep_overview": {d: sleep_over(d) for d in ([t, (today - timedelta(days=1)).isoformat()])},
        "meals_recent": S["meals"][:6],
        "summary": {"workout_streak": wk_streak, "deficit_streak": df_streak, "d7": win(7), "d30": win(min(30, days)),
                    "week": {"from": monday.isoformat(), "workouts_self": sum(1 for r in week if r["workout"]["self"] is True),
                             "workouts": sum(1 for r in week if r["workout"]["done"]),
                             "deficit_sum": jround(sum(r["deficit"]["kcal"] for r in week if r["deficit"]["kcal"] is not None))},
                    "last_weight": {"date": last_w[0], "kg": last_w[1]}},
    }


def cached(person: str | None, viewer: str | None, days: int = 30) -> dict:
    try:
        st = (os.stat(DS.TICKS).st_mtime_ns if DS.TICKS.exists() else 0, os.stat(DS.CHECKINS).st_mtime_ns if DS.CHECKINS.exists() else 0)
    except OSError:
        st = (0, 0)
    p = person if person in PEOPLE else (viewer if viewer in PEOPLE else "Vincent")
    try:
        ss = SL.stamp(p)
    except Exception:  # noqa: BLE001
        ss = (0, 0)
    key = ("view", p, viewer, days, _today().isoformat())
    c = _CACHE.get(key)
    if c and c["st"] == (st, ss) and time.time() - c["t"] < 60:
        return c["data"]
    v = view(p, viewer, days)
    _CACHE[key] = {"st": (st, ss), "t": time.time(), "data": v}
    return v


# ------------------------------------------------------------------------------------------------ Self write (as the person)
class SelfError(RuntimeError):
    """Self did not take the change (plain reason, no secrets)."""


def _holeai_user(person: str) -> dict:
    c = _HU.get(person)
    if c and time.time() - c["t"] < 300:
        return c["u"]
    hu = SL.holeai_user(person)
    if not hu or not hu.startswith("main."):
        raise PermissionError(f"{person} has no HoleAI login on the main workspace")
    ddir = None
    for line in os.popen("systemctl show holeai -p Environment --value").read().split():
        if line.startswith("CHATBOT_DATA_DIR="):
            ddir = line.split("=", 1)[1]
    con = sqlite3.connect(f"file:{Path(ddir or '/opt/holeai/data') / 'workspace.sqlite'}?mode=ro", uri=True, timeout=5)
    try:
        row = con.execute("select data from records where kind='user' and id=?", (hu.split(".", 1)[1],)).fetchone()
    finally:
        con.close()
    if not row:
        raise SelfError("HoleAI user not found")
    u = json.loads(row[0])
    out = {"hu": hu, **{k: u.get(k) for k in ("name", "username", "role", "title", "modes", "disabled")}}
    _HU[person] = {"t": time.time(), "u": out}
    return out


def _identity(person: str) -> dict:
    """Exactly the headers HoleAI's /__holeai/check gives this person's browser for Self (server/self-sso.ts), so Self sees the same
    person, role and organization as when they open Self themselves."""
    from urllib.parse import quote
    u = _holeai_user(person)
    owner = u.get("role") == "owner"
    if u.get("disabled") or not (owner or "self" in (u.get("modes") or [])):
        raise PermissionError(f"{person} has no Self access")
    money = owner or not u.get("title") or ROLE_REVENUE.get(str(u.get("title")), False)
    return {"X-Holeai-User": u["hu"], "X-Holeai-Name": quote(u.get("name") or u.get("username") or "", safe=""),
            "X-Holeai-Username": u.get("username") or "", "X-Holeai-Role": u.get("role") or "member", "X-Holeai-Title": u.get("title") or "",
            "X-Holeai-Money": "1" if money else "0", "X-Holeai-Modes": SL.OWNER_MODES if owner else ",".join(u.get("modes") or []),
            "X-Holeai-Workspace": "main", "X-Holeai-Workspace-Name": quote("hole.fm", safe=""),
            "X-Holeai-Self-Key": SL._env()["TRANSCENDENCE_SSO_KEY"]}


def _sessions() -> dict:
    try:
        return json.loads(SESS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _keep(person: str, rec: dict | None) -> None:
    s = _sessions()
    if rec:
        s[person] = rec
    else:
        s.pop(person, None)
    fd = os.open(str(SESS_FILE) + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(s, fh)
    os.replace(str(SESS_FILE) + ".tmp", SESS_FILE)


def _session(person: str, fresh: bool = False) -> dict:
    if not fresh:
        s = _sessions().get(person)
        if s and s.get("token") and s.get("csrf"):
            return s
    from http.cookies import SimpleCookie
    code, hdrs, raw = SL._http("GET", "/api/auth/status", {**_identity(person), "Accept": "application/json"})
    if code != 200:
        raise SelfError(f"Self sign-in answered {code}")
    tok = None
    for line in hdrs.get_all("Set-Cookie") or []:
        c = SimpleCookie()
        c.load(line)
        if "tos_session" in c and c["tos_session"].value:
            tok = c["tos_session"].value
    st = json.loads(raw or b"{}")
    if not tok or not st.get("csrf") or not st.get("authenticated"):
        raise SelfError("Self did not open a session")
    rec = {"token": tok, "csrf": st["csrf"], "at": int(time.time())}
    _keep(person, rec)
    return rec


def _rpc(person: str, channel: str, *args, timeout: float = 30):
    """One Self action as the person (only the health actions)."""
    if channel not in ALLOWED_RPC:
        raise PermissionError(f"{channel} is not a health action")
    body = json.dumps({"args": list(args), "uploads": []}).encode()
    for attempt in (0, 1):
        s = _session(person, fresh=attempt == 1)
        h = {**_identity(person), "Cookie": f"tos_session={s['token']}", "X-CSRF-Token": s["csrf"],
             "Content-Type": "application/json", "X-Client-Id": CLIENT_ID}
        code, _, raw = SL._http("POST", f"/api/rpc/{channel}", h, body, timeout)
        if code in (401, 403) and attempt == 0:
            continue
        out = SL._decode(raw.decode("utf-8", "replace")) if raw else None
        if code == 200 and isinstance(out, dict) and out.get("ok"):
            return out.get("result")
        msg = (out or {}).get("error") if isinstance(out, dict) else None
        raise SelfError(f"Self said: {msg or f'HTTP {code}'}")
    raise SelfError("Self refused the session")


# ------------------------------------------------------------------------------------------------ save (one action at a time, like Self's autosaving boxes)
def _f(v, what: str, lo: float | None = None, hi: float | None = None, gt: float | None = None) -> float:
    try:
        x = float(str(v).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{what} must be a number") from None
    if not math.isfinite(x) or (lo is not None and x < lo) or (hi is not None and x > hi) or (gt is not None and x <= gt):
        rng = f"between {lo:g} and {hi:g}" if lo is not None and hi is not None else f"more than {gt:g}" if gt is not None else "valid"
        raise ValueError(f"{what} must be {rng}")
    return x


def _opt(v, what, lo=None, hi=None):
    return None if v is None or str(v).strip() == "" else _f(v, what, lo, hi)


def _sleep_iso(day: str, bed: str, wake: str) -> tuple[str, str]:
    """Self dates a night by its wake day: wake = that day at HH:MM ICT; a bedtime at or after the wake time = the evening before."""
    d = date.fromisoformat(day)
    for v in (bed, wake):
        if not re.fullmatch(r"\d{1,2}:\d{2}", str(v or "")) or int(v.split(":")[0]) > 23 or int(v.split(":")[1]) > 59:
            raise ValueError("write the bedtime and wake time like 21:30")
    wh, wm = map(int, wake.split(":"))
    bh, bm = map(int, bed.split(":"))
    w = datetime(d.year, d.month, d.day, wh, wm, tzinfo=ICT)
    b = datetime(d.year, d.month, d.day, bh, bm, tzinfo=ICT)
    if b >= w:
        b -= timedelta(days=1)
    z = lambda x: x.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")  # noqa: E731
    return z(b), z(w)


def _planner_write(person: str, day: str, chg: dict | None = None, wk: bool | None = None, lights: bool | None = None,
                   hx: dict | None = None) -> list[str]:
    """The planner's day record, the way day_sop.save_review / core/sop_tick.py write it."""
    if not (chg or wk is not None or lights is not None or hx):
        return []
    P = _planner(person)
    cfg = DS.steps()
    ids = DS._ids(cfg, person)
    now = DS._iso(DS._now())
    with DS._FileLock():
        t = DS._load(DS.TICKS, {})
        r = t.setdefault("days", {}).setdefault(day, {}).setdefault(person, {})
        if chg:
            old = {k: v for k, v in (r.get("review") or {}).items() if k not in ("at", "by")}
            r["review"] = {**DS.check_review({**old, **chg}), "at": now, "by": "health-tracker"}
        if wk is not None:
            for i in P["wk_ids"]:
                r[i] = {"done": bool(wk), "at": now, "by": "health-tracker"}
        if lights is not None:
            for i in P["sleep_ids"]:
                r[i] = {"done": bool(lights), "at": now, "by": "health-tracker"}
        if hx:
            r["health"] = {**(r.get("health") or {}), **hx, "at": now}
        r["_wk"], r["_am"], r["_pm"] = ids["workout"], ids["am"], ids["pm"]
        if day < _today().isoformat():   # a late change for yesterday: let its win be counted again (as core/sop_tick.py does)
            (t.get("wins") or {}).get(person, {}).pop(day, None)
        t["days"] = dict(sorted(t["days"].items())[-400:])
        DS._save(DS.TICKS, t)
    try:   # the COS's read file (state/my_day.json) now instead of at the next 5-minute run; same fields as before
        import sop_tick as ST
        ST.build()
    except Exception:  # noqa: BLE001
        pass
    return list(chg or {}) + (["workout step"] if wk is not None and P["wk_ids"] else []) + (["lights out"] if lights is not None and P["sleep_ids"] else []) + (["workout notes"] if hx else [])


def _sync_review(person: str, day: str, extra: dict | None = None) -> list[str]:
    """After a Self write: the planner review follows Self's numbers (weight, and the deficit Self computes vs the target)."""
    _CACHE.clear()
    S = _self_read(person)
    fs = fitness_summary(S["profile"], _numfn(S, day), day)
    chg = dict(extra or {})
    if fs["deficit"] is not None and fs["targetDeficit"] is not None:
        chg["deficit"] = fs["deficit"] >= fs["targetDeficit"]
    if fs["weightKg"] is not None and 30 <= fs["weightKg"] <= 300:
        chg["weight"] = fs["weightKg"]
    rec = ((DS._load(DS.TICKS, {}).get("days") or {}).get(day) or {}).get(person) or {}
    old = rec.get("review") or {}
    chg = {k: v for k, v in chg.items() if old.get(k) != (round(v, 1) if k == "weight" else v)}
    return _planner_write(person, day, chg=chg) if chg else []


def save(viewer: str | None, body: dict) -> dict:
    """One change to the signed-in person's own log. op = metric | workout | workout_notes | sleep | sleep_remove | lights_out | habit |
    profile | meal. Returns what was saved and the fresh view (meal: also Self's estimate)."""
    if viewer not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    if not isinstance(body, dict):
        raise ValueError("send an object")
    person = body.get("person") or viewer
    if person != viewer:
        raise PermissionError(f"only {person} can change {person}'s health log")
    today = _today()
    day = str(body.get("date") or today.isoformat())
    if day not in (today.isoformat(), (today - timedelta(days=1)).isoformat()):
        raise ValueError("you can log today or yesterday (ICT)")
    op = str(body.get("op") or "")
    S = _self_read(person)
    saved, extra = [], {}
    if op == "metric":
        mid = str(body.get("metric") or "")
        if mid not in FIT_IDS:
            raise ValueError("not one of the fitness boxes")
        label = next(lab for m, lab, _ in FIT if m == mid)
        if mid == "body_fat_percent":
            v = _f(body.get("value"), label, 0, 100)
        elif mid in ("shoulder_width_cm", "waist_circumference_cm"):
            v = _f(body.get("value"), label, gt=0)   # Self: "must be greater than 0 cm"
        else:
            v = _f(body.get("value"), label)
        _rpc(person, "metric:log", {"id": f"fitness_{day}_{mid}", "metricId": mid, "date": day, "numericValue": v,
                                    "booleanValue": None, "textValue": None, "source": SOURCE})
        saved.append(label)
        saved += _sync_review(person, day)
    elif op == "workout":
        done = body.get("done")
        if not isinstance(done, bool):
            raise ValueError("workout done must be yes or no")
        prev = S["obs"].get(("workout_done", day)) or {}
        _rpc(person, "metric:log", {"id": prev.get("id") or f"fitness_{day}_workout_done", "metricId": "workout_done", "date": day,
                                    "numericValue": None, "booleanValue": done, "textValue": None, "source": SOURCE})
        saved.append("workout in Self")
        saved += _planner_write(person, day, chg={"workout": done}, wk=done)
    elif op == "workout_notes":
        hx = {}
        if "what" in body:
            hx["workout_what"] = " ".join(str(body.get("what") or "").split())[:80]
        if "minutes" in body:
            hx["workout_min"] = None if str(body.get("minutes") or "").strip() == "" else int(_f(body.get("minutes"), "Minutes", 0, 600))
        saved += _planner_write(person, day, hx=hx)
    elif op == "sleep":
        bed_iso, wake_iso = _sleep_iso(day, str(body.get("bed") or ""), str(body.get("wake") or ""))
        awake = _opt(body.get("awakeHours"), "Time awake", 0, 24)
        rem, deep = _opt(body.get("remHours"), "REM", 0, 24), _opt(body.get("deepHours"), "Deep sleep", 0, 24)
        score, wakes = _opt(body.get("sleepScore"), "Sleep score", 0, 100), _opt(body.get("awakenings"), "Awakenings", 0, 200)
        cur = S["sleep"].get(day) or {}
        _rpc(person, "sleep:save", {"id": cur.get("id"), "date": day, "bedtime": bed_iso, "wakeTime": wake_iso,
                                    "awakeMinutes": None if awake is None else awake * 60, "sleepScore": score,
                                    "remMinutes": None if rem is None else rem * 60, "deepMinutes": None if deep is None else deep * 60,
                                    "awakenings": wakes, "notes": str(body.get("notes") or "")[:2000]})
        saved.append("sleep")
    elif op == "sleep_remove":
        sid = str(body.get("id") or "")
        log = next((s for s in S["sleep"].values() if s["id"] == sid), None)
        if not log:
            raise ValueError("no such sleep log")
        _rpc(person, "sleep:remove", sid)
        saved.append(f"sleep log {log['date']} deleted")
    elif op == "lights_out":
        if not isinstance(body.get("done"), bool):
            raise ValueError("lights out must be yes or no")
        saved += _planner_write(person, day, lights=body["done"])
    elif op == "habit":
        hid = str(body.get("id") or "")
        df = S["defs"].get(hid)
        if not df or hid not in {h["id"] for h in _habits(S, today)}:
            raise ValueError("not one of your health habits")
        v = body.get("value")
        b = bool(v) if df["type"] == "boolean" else None
        n = None if df["type"] == "boolean" else _f(v, df["name"], 0, 100000)
        prev = S["obs"].get((hid, day)) or {}
        _rpc(person, "metric:log", {"id": prev.get("id") or f"fitness_{day}_{hid}", "metricId": hid, "date": day, "numericValue": n,
                                    "booleanValue": b, "textValue": None, "source": SOURCE})
        saved.append(df["name"])
    elif op == "profile":
        patch = body.get("patch") if isinstance(body.get("patch"), dict) else {}
        clean = {}
        for k, v in patch.items():
            if k in PROFILE_NUM:
                lo, hi = PROFILE_NUM[k]
                clean[k] = _f(v, k, lo, hi)
            elif k == "sex":
                if v not in ("male", "female"):
                    raise ValueError("sex is male or female")
                clean[k] = v
            elif k == "aiModel":
                clean[k] = " ".join(str(v or "").split())[:60] or "gpt-5-mini"
        if not clean:
            raise ValueError("nothing to change")
        prof = S["profile"]
        rec = {**({k: prof.get(k) for k in PROFILE_DEFAULT} if not S["profile_saved"] else {}), "id": prof.get("id") or "fitness_profile_default", **clean}
        _rpc(person, "workspace:save-record", "db_fitness", rec)
        saved += [k for k in clean]
        saved += _sync_review(person, day)   # a new height / age / ratio changes the deficit Self computes
    elif op == "meal":
        text = str(body.get("text") or "")[:4000]
        img = body.get("imageDataUrl")
        if img is not None and not (isinstance(img, str) and img.startswith("data:image/") and len(img) < 8_000_000):
            raise ValueError("the photo must be an image under about 6 MB")
        if not text.strip() and not img:
            raise ValueError("write what you ate or add a photo")
        apply = bool(body.get("apply"))
        res = _rpc(person, "integration:estimate-meal", {"date": day, "text": text, **({"imageDataUrl": img} if img else {}), "apply": apply}, timeout=120)
        extra["estimate"] = res
        saved.append("meal estimate" + (" added" if apply else ""))
        if apply:
            saved += _sync_review(person, day)
    else:
        raise ValueError("unknown change")
    _CACHE.clear()
    return {"ok": True, "op": op, "saved": saved, **extra, "view": view(person, viewer)}


# ------------------------------------------------------------------------------------------------ proof (read-only)
def proof(person: str, n: int = 3) -> list[dict]:
    """Recent days with all four deficit inputs: Self's stored inputs, Self's stored deficit (fitness_formula), and this module's
    computed deficit with Self's formula + the person's Self profile."""
    S = _self_read(person)
    days = sorted({d for (m, d) in S["obs"] if m == "calorie_deficit"}, reverse=True)
    out = []
    for d in days:
        num = _numfn(S, d)
        fs = fitness_summary(S["profile"], num, d)
        st = (S["obs"].get(("calorie_deficit", d)) or {})
        out.append({"date": d, "inputs": {m: num(m) for m in ("body_weight_kg", "fitness_steps", "calories_intake", "calories_burned")},
                    "self_stored_deficit": _num(st.get("n")), "self_stored_bmr": num("fitness_bmr"), "self_stored_neat": num("fitness_neat"),
                    "tracker_bmr": fs["bmr"], "tracker_neat": fs["neat"], "tracker_deficit": fs["deficit"],
                    "identical": fs["deficit"] == _num(st.get("n")) and fs["bmr"] == num("fitness_bmr") and fs["neat"] == num("fitness_neat")})
        if len(out) >= n:
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "proof"])
    ap.add_argument("--person", default="Vincent")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--n", type=int, default=3)
    a = ap.parse_args()
    r = view(a.person, None, a.days) if a.cmd == "show" else proof(a.person, a.n)
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
