"""cap-1117 break-tests: no account cap; 6 Production + 12 trial Reels per account a day; accounts per model worked back from
her goal path; clusters and sources the gap needs; spend + Reels throttle with starter shares; capacity math from goals.
Temp state + stubs only. Run: python3 tests/test_capacity_1117.py [steer.py] [capacity_check.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
import types

ROOT = Path("/home/admin/reels-expert")
SS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
CS = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "capacity_check.py"
T = Path(tempfile.mkdtemp())
os.environ["STEER_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
def imp(name, p):
    spec = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m
ST = imp("steer", SS)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])

ST._first_id = lambda: "M1"
M2_STATUS = {"s": "draft"}
MODELS = lambda: [{"id": "M1", "name": "Scarlett", "first": True, "status": "live"},
                  {"id": "M2", "name": "Vivian", "first": False, "status": M2_STATUS["s"], "pair": {}}]
ST._models_default = MODELS

# limits are rules, the account cap is gone
t = ST.throttle()
case("no account cap in the throttle", "accounts_cap" not in t, t)
# Nov 29 decision (owner pick through the lead, ap1129 L1): the rule table's newer number wins, R-PACE / R-POST-CAP = 4 a day per account (was 6 Production, R-CAPACITY Nov 17)
case("per-account limits: 4 Production + 12 trials a day, 3 clusters", t["limits"] == {"prod_reels_per_account_day": 4, "trial_reels_per_account_day": 12, "clusters_per_account": 3}, t)
case("no business Reel cap by default", t["reels_per_day"] is None, t)

# starter shares
case("a draft model gets nothing", ST.throttle(model="M2")["spend_cap_month"] == 0 and ST.throttle(model="M2")["draft"], ST.throttle(model="M2"))
M2_STATUS["s"] = "launching"
v2 = ST.throttle(model="M2")
case("a launching model gets the starter share without anyone typing it", v2["starter"] and v2["reels_per_day"] == 6 and v2["spend_cap_month"] == 50, v2)
case("the first model keeps the rest", ST.throttle(model="M1")["spend_cap_month"] == t["spend_cap_month"] - 50, ST.throttle(model="M1"))
ST.set_throttle("Vincent", shares={"M2": {"spend_cap_month": 80, "reels_per_day": 12}})
case("Vincent's share replaces the starter", ST.throttle(model="M2")["spend_cap_month"] == 80 and ST.throttle(model="M2")["share_set"], ST.throttle(model="M2"))
try:
    ST.set_throttle("Vincent", shares={"M2": {"spend_cap_month": 999}}); case("shares above the spend cap are refused", False, "accepted")
except ValueError:
    case("shares above the spend cap are refused", True)
try:
    ST.set_throttle("Vincent", accounts_cap=12); case("an account cap can no longer be set", False, "accepted")
except ValueError:
    case("an account cap can no longer be set", True)

# accounts per model, worked back from her goal path
GOALS = [{"id": "accounts_producing-2026-11", "metric": "accounts_producing", "target": 2, "period": {"kind": "month", "month": "2026-11"}},
         {"id": "accounts_producing-2026-12", "metric": "accounts_producing", "target": 4, "period": {"kind": "month", "month": "2026-12"}},
         {"id": "okr-x", "metric": "accounts_producing", "target": 99, "period": {"kind": "month", "month": "2026-12"}},
         {"id": "g-1", "metric": "accounts_producing", "target": 1, "period": {"kind": "month", "month": "2026-11"}, "model": "M2", "account": "model:M2"},
         {"id": "g-2", "metric": "accounts_producing", "target": 3, "period": {"kind": "month", "month": "2026-12"}, "model": "M2", "account": "model:M2"},
         {"id": "g-3", "metric": "accounts_producing", "target": 50, "period": {"kind": "month", "month": "2026-12"}, "account": "ig_x"}]
PE = types.SimpleNamespace(build=lambda: {"accounts": [
    {"profile_id": "a", "production_clusters": 2, "stage_a_test": None, "qualified": True},
    {"profile_id": "b", "production_clusters": 0, "stage_a_test": "camp_1", "qualified": True},
    {"profile_id": "c", "production_clusters": 0, "stage_a_test": None, "qualified": True}]})
SR = types.SimpleNamespace(view=lambda: {"next": [{"cluster": "NC9", "have": 14, "need": 14}, {"cluster": "NC8", "have": 0, "need": 14}]})
MO = {"a": "M1", "b": "M1", "c": "M1"}.get
p = ST.accounts_plan(models=MODELS, pe=PE, sr=SR, model_of=MO, goals=GOALS, month="2026-11")
r1 = next(r for r in p["models"] if r["model"] == "M1"); r2 = next(r for r in p["models"] if r["model"] == "M2")
case("Scarlett's target is her goal (2 now, 4 next), not a cap and not today's views",
     r1["accounts_target"] == 2 and r1["accounts_target_next"] == 4, r1)
case("the plan's own goal wins over an OKR copy and an account goal", r1["accounts_target_next"] == 4, r1)
case("accounts in work and spares are counted", r1["accounts_in_work"] == 2 and r1["accounts_waiting"] == 1, r1)
# accounts1-1203 (Vincent Dec 3 "ok fix that"): new_accounts_* are core/account_demand's make, never a second count here
case("new accounts to start = the account demand number (None when it is not read)",
     r1["new_accounts_to_start"] == ((r1.get("demand") or {}).get("make")) and r1["new_accounts_needed"] == r1["new_accounts_to_start"], r1)
case("clusters needed = accounts x 3, short = needed - in work (2 prod + 1 Stage A + 1 ready)",
     r1["clusters_needed"] == 12 and r1["clusters_in_work"] == 4 and r1["clusters_short"] == 8 and r1["sources_needed"] == 112, r1)
case("Vivian works back from HER goals", r2["accounts_target"] == 1 and r2["accounts_target_next"] == 3 and r2["clusters_needed"] == 9, r2)
p0 = ST.accounts_plan(models=MODELS, pe=PE, sr=SR, model_of=MO, goals=[], month="2026-11")
case("no goal = says so, never invents a target", all(r["no_goal"] and r["held_by"] == "goal" for r in p0["models"]), p0)
# Nov 29 decision (owner pick through the lead, ap1129 L1): the rule table's newer number wins, R-PACE / R-POST-CAP = 4 a day per account: 2 working accounts x 4 = 8 (was x 6 = 12)
case("Reels a day the working accounts can carry: 4 + 12 each", r1["prod_reels_per_day_max"] == 8 and r1["trial_reels_per_day_max"] == 24, r1)

# capacity math reads the goal path at 4 a day (Nov 29 decision (owner pick through the lead, ap1129 L1): the rule table's newer number wins, R-PACE / R-POST-CAP = 4 a day per account; was 6)
CC = imp("cc_under_test", CS)
case("capacity pace is 4 Production Reels a day per account", CC.PACE_PER_ACCOUNT_DAY == 4 and CC.ACCOUNT_CAP is None, CC.PACE_PER_ACCOUNT_DAY)
GP = [{"id": "views-2026-12", "metric": "views", "target": 2300000, "period": {"kind": "month", "month": "2026-12"}},
      {"id": "reels_per_day-2026-12", "metric": "reels_per_day", "target": 24, "period": {"kind": "month", "month": "2026-12"}}] + GOALS
case("goal accounts per month (business path only)", CC.goal_accounts(GP) == {"2026-11": 2.0, "2026-12": 4.0}, CC.goal_accounts(GP))
c = CC.compute(datetime.now(timezone.utc), plan={"models": [{"accounts_needed": 2, "accounts_in_work": 2, "clusters_in_work": 3}]}, goals=GP)
dec = next((m for m in c["months"] if m["month"] == "2026-12"), None)
if dec:
    case("views per Reel needed comes from the goals (2.3M / (24 x 30))", dec["views_per_reel_at_cap"] == round(2300000 / 720), dec)
    case("each month uses its own goal accounts", dec["accounts_goal"] == 4.0, dec)
else:
    case("capacity months readable", False, c.get("months"))
case("no account cap in the capacity output", c["account_cap"] is None and c["accounts_supported"] == 2, c.get("account_cap"))
sys.exit(1 if bad else 0)
