"""model-plan-1117: the $200K path is carried by several models, each ramping after she reaches Production.

Vincent 2026-11-17: "i dont think 1 product will reach 200k i think multiplke product will", "we test 2-3 models at a time",
"we only give up on a model when the persona is shit", "Yeah lets add that".

Parts and owners
- goals_plan.json (COS plans, Vincent signs) owns the business path: net-YYYY-MM and accounts_producing-YYYY-MM.
- models.json owns each model's stage: live = Production, launching = testing, draft, retired = dropped.
- state/model_plan.json owns Vincent's guesses (only he changes them): what a stable model makes a month, weeks from the
  start of a test to Production, how many test models pass, how many test at once, the ramp after graduation, the test kit,
  and the month each Production model started producing. Every one is labelled GUESS until real models measure it.
What it answers: per month, what the Production models can make vs the path (the gap), how many more models must be producing,
how many tests that takes and how many to start now, what is still short with the test slots we have, and each model's
own money and accounts (accounts = her money / the path's money per account that month, never shrinking).
Read only, except save_settings (Vincent). Run: python3 -m core.model_plan
"""
from __future__ import annotations

import json
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODEL_PLAN_STATE_DIR") or ROOT / "state")
SETTINGS = STATE / "model_plan.json"
GOALS = ROOT / "state" / "goals_plan.json"
ICT = timezone(timedelta(hours=7))
WORDS = 'Vincent 2026-11-17: "i think multiplke product will", "we test 2-3 models at a time", "Yeah lets add that"'
DEFAULTS = {"stable_net_month": 20000, "weeks_to_production": 6, "pass_rate": 0.5, "tests_at_once": 3,
            "ramp": [0.1, 0.35, 0.7, 1.0], "test_kit": {"accounts": 2}, "production_since": {"M1": "2026-11"}}
LABELS = {"stable_net_month": "GUESS", "weeks_to_production": "GUESS", "pass_rate": "GUESS", "tests_at_once": "TARGET",
          "ramp": "GUESS", "test_kit": "TARGET", "production_since": "MEASURED"}
STAGE = {"live": "production", "launching": "testing", "draft": "draft", "retired": "dropped"}


def settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    out = {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}
    out["production_since"] = {**DEFAULTS["production_since"], **(s.get("production_since") or {})}
    return out


def save_settings(who: str, **fields) -> dict:
    if who != "Vincent":
        raise PermissionError("only Vincent changes the model plan guesses")
    bad = set(fields) - set(DEFAULTS)
    if bad:
        raise ValueError("unknown fields: " + ", ".join(sorted(bad)))
    for k in ("stable_net_month", "weeks_to_production", "tests_at_once"):
        if k in fields and (not isinstance(fields[k], (int, float)) or fields[k] <= 0 or fields[k] > 1_000_000):
            raise ValueError(f"{k} must be a positive number")
    if "pass_rate" in fields and not (isinstance(fields["pass_rate"], (int, float)) and 0 < fields["pass_rate"] <= 1):
        raise ValueError("pass_rate is between 0 and 1")
    try:
        cur = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    cur.update(fields)
    cur.setdefault("log", []).append({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "by": who, "set": fields})
    cur["log"] = cur["log"][-100:]
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=1), encoding="utf-8")
    os.replace(tmp, SETTINGS)
    return settings()


def _path(goals: list) -> list[dict]:
    """The business path months: net and accounts_producing (the path's own goals, not OKR copies or model/account goals)."""
    rows: dict = {}
    for g in goals or []:
        p = g.get("period") or {}
        if p.get("kind") != "month" or g.get("model") or g.get("account"):
            continue
        gid, mo = str(g.get("id") or ""), str(p.get("month") or "")
        for metric, key in (("net", "net"), ("accounts_producing", "accounts")):
            if g.get("metric") == metric and gid == f"{metric}-{mo}":
                try:
                    rows.setdefault(mo, {"month": mo})[key] = float(g["target"])
                except (TypeError, ValueError, KeyError):
                    pass
    return [rows[m] for m in sorted(rows) if "net" in rows[m]]


def _mdiff(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def _first_month_after(d: date) -> str:
    """A model that graduates on day d produces from the next full month (the 1st itself counts)."""
    if d.day == 1:
        return d.strftime("%Y-%m")
    y, m = (d.year + (d.month == 12), d.month % 12 + 1)
    return f"{y}-{m:02d}"


def _earn(s: dict, since: str | None, month: str) -> float:
    if not since:
        return 0.0
    k = _mdiff(since, month)
    if k < 0:
        return 0.0
    r = s["ramp"]
    return float(s["stable_net_month"]) * (r[k] if k < len(r) else 1.0)


def plan(models=None, goals=None, today: date | None = None) -> dict:
    s = settings()
    today = today or datetime.now(ICT).date()
    if goals is None:
        try:
            goals = (json.loads(GOALS.read_text(encoding="utf-8")) or {}).get("goals") or []
        except (OSError, ValueError):
            goals = []
    if models is None:
        try:
            import models as M
        except ImportError:
            from core import models as M
        models = M.all_models()
    path = _path(goals)
    if not path:
        return {"error": "no business path in goals_plan.json (net-YYYY-MM goals)", "settings": s, "labels": LABELS}
    months = [r["month"] for r in path]
    now_m = today.strftime("%Y-%m")
    per = {}
    for m in models:
        st = STAGE.get(str(m.get("status") or "draft"), "draft")
        since = s["production_since"].get(m["id"]) or (now_m if st == "production" else None)
        net = {mo: (round(_earn(s, since, mo)) if st == "production" else 0) for mo in months}
        per[m["id"]] = {"id": m["id"], "name": m.get("name") or m["id"], "stage": st, "since": since if st == "production" else None,
                        "net": net, "accounts": {}}
    rows = []
    for r in path:
        made = sum(p["net"][r["month"]] for p in per.values())
        rows.append({"month": r["month"], "target": round(r["net"]), "from_models": made, "gap": max(0, round(r["net"] - made)),
                     "per_account": (r["net"] / r["accounts"]) if r.get("accounts") else None})
    # accounts per model: her money / the path's money per account that month, never shrinking; testing = her kit
    for p in per.values():
        last = 0
        for row in rows:
            mo = row["month"]
            if p["stage"] == "production":
                need = math.ceil(p["net"][mo] / row["per_account"]) if row["per_account"] and p["net"][mo] else 0
                last = max(last, need)
                p["accounts"][mo] = last
            elif p["stage"] == "testing":
                p["accounts"][mo] = int(s["test_kit"]["accounts"]) if mo >= now_m else 0
            else:
                p["accounts"][mo] = 0
    # how many more producing models close the worst month, if each graduates as early as possible
    grad = today + timedelta(weeks=float(s["weeks_to_production"]))
    early = _first_month_after(grad)
    need = 0
    for row in rows:
        if row["gap"] <= 0:
            continue
        c = _earn(s, early, row["month"])
        row["models_needed"] = math.ceil(row["gap"] / c) if c else None
        need = max(need, row["models_needed"] or 0)
    running = sum(1 for p in per.values() if p["stage"] == "testing")
    tests_needed = math.ceil(need / float(s["pass_rate"])) if need else 0
    start_now = max(0, min(int(s["tests_at_once"]) - running, max(0, tests_needed - running)))
    # what the test slots we have can be expected to add: rounds of `tests_at_once`, each graduating after weeks_to_production
    rounds, t0 = [], today
    while True:
        g = t0 + timedelta(weeks=float(s["weeks_to_production"]))
        first = _first_month_after(g)
        if first > months[-1]:
            break
        rounds.append({"starts": t0.isoformat(), "produces_from": first, "tests": int(s["tests_at_once"]),
                       "graduates_expected": round(int(s["tests_at_once"]) * float(s["pass_rate"]), 1)})
        t0 = g
    for row in rows:
        exp = sum(r["graduates_expected"] * _earn(s, r["produces_from"], row["month"]) for r in rounds)
        row["expected"] = round(row["from_models"] + exp)
        row["short_after_tests"] = max(0, round(row["target"] - row["expected"]))
    return {"settings": s, "labels": LABELS, "words": WORDS, "today": today.isoformat(), "months": rows, "per_model": per,
            "earliest_production_month": early, "models_needed": need, "tests_needed": tests_needed, "tests_running": running,
            "start_now": start_now, "rounds": rounds,
            "plain": (f"Production models make ${rows[-1]['from_models']:,} of ${rows[-1]['target']:,} in {rows[-1]['month']}. "
                      + (f"{need} more models must be producing (the first could start in {early}); at 1 in "
                         f"{round(1 / float(s['pass_rate']))} passing that is {tests_needed} tests. {running} testing now, start {start_now} now."
                         if need else "The models in Production cover the path."))}


if __name__ == "__main__":
    p = plan()
    print(json.dumps({k: p.get(k) for k in ("plain", "models_needed", "tests_needed", "tests_running", "start_now", "earliest_production_month")}, indent=1))
    for r in p.get("months") or []:
        print(r)
