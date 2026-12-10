"""The autopilot heist filter (game_events.drop_autopilot_heists) also holds on the War Map week panel (warmap_week.heists) and in the
day planner's auto-scheduling (day_shape.week_tasks): a step on autopilot never shows as his heist or lands on his days.
Read side only, stubs only (no live store is read or written). Usage: python tests/test_heist_autopilot_more_1129.py"""
import copy, os, sys, types
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import game_events as G  # noqa: E402
import warmap_week as WW  # noqa: E402
import day_shape as DS  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
auto = lambda m, s: "auto" if s == "stage_a" else "manual"
manual = lambda m, s: "manual"
def boom(m, s):
    raise RuntimeError("scope unreadable")

# ---- War Map week panel: targets as week_targets.view() gives them (text, model code, model_name)
vt = [{"i": 0, "text": "Start Stage A on a new cluster (NC8 or NC9)", "owner": "Vincent + Strategist", "model": "M1", "model_name": "Scarlett", "kpi": "manual"},
      {"i": 1, "text": "Launch Vivian", "owner": "Vincent + Elle", "model": "M2", "model_name": "Vivian", "kpi": "model_setup:M2"},
      {"i": 2, "text": "Call the accountant", "owner": "Vincent", "model": "M1", "model_name": "Scarlett", "kpi": "manual"}]
clock = {"gone": 0.5}
before = copy.deepcopy(vt)
def ww(mode):
    try:
        return [h["text"] for h in WW.heists([], vt, clock, mode_for=mode)]
    except TypeError as e:
        return f"TypeError: {e}"
got = ww(auto)
check("W1 stage_a on auto for M1 -> the Stage A target is not on the War Map heists; the others stay", got == ["Launch Vivian", "Call the accountant"], got)
got = ww(manual)
check("W2 stage_a manual -> all three show", isinstance(got, list) and len(got) == 3, got)
got = ww(boom)
check("W3 the scope cannot be read -> nothing hidden", isinstance(got, list) and len(got) == 3, got)
check("W4 the targets passed in are not changed", vt == before)

# ---- day planner auto-scheduling: the person's open Week Board tasks
targets = [{"week": "2026-11-23", "idx": 0, "text": "Start Stage A on a new cluster (NC8 or NC9)", "owner": "Vincent + Strategist", "kpi": "manual", "model": "M1"},
           {"week": "2026-11-23", "idx": 1, "text": "Launch Vivian", "owner": "Vincent + Elle", "kpi": "model_setup:M2", "model": "M2"}]
weeks = {"2026-11-23": {"tasks": [
    {"id": "aaaaaa01", "text": "Approve Stage A on the new cluster", "obj": 0, "owner": "Vincent"},
    {"id": "aaaaaa02", "text": "Vivian: position, who she is for", "obj": 1, "owner": "Vincent"},
    {"id": "aaaaaa03", "text": "Call the accountant", "owner": "Vincent"},
    {"id": "aaaaaa04", "text": "Sourcing: replace 18 flagged + add 5 handles", "obj": 0, "owner": "Vincent"}]}}
fake_wt = types.ModuleType("week_targets"); fake_wt.WM = types.SimpleNamespace(load=lambda: {"weeks": weeks})
sys.modules["week_targets"] = fake_wt
G._src_weeks = lambda: targets
G._src_heists = lambda: (_ for _ in ()).throw(AssertionError("week_tasks must not need the live heist read"))
def tasks_with(mode):
    sys.modules["autopilot_scope"] = types.SimpleNamespace(mode_for=mode)
    return {t["src"]["id"]: t["source"] for t in DS.week_tasks("Vincent", date(2026, 11, 29))}
got = tasks_with(auto)
check("D1 stage_a on auto -> its setup never reaches his days; Launch Vivian's setup is still a heist task; a plain task stays",
      "aaaaaa01" not in got and got.get("aaaaaa02") == "heist" and "aaaaaa03" in got, got)
check("D4 a setup of that heist whose own stage is manual (sourcing) stays his, as a plain task", got.get("aaaaaa04") not in (None, "heist"), got)
got = tasks_with(manual)
check("D2 stage_a manual -> the Stage A setup is planned as a heist task", got.get("aaaaaa01") == "heist" and got.get("aaaaaa02") == "heist", got)
got = tasks_with(boom)
check("D3 the scope cannot be read -> nothing hidden", got.get("aaaaaa01") == "heist", got)
print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
