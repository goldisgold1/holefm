"""model-plan-1117 break-tests: the $200K path is carried by several models, each ramping after she reaches Production.
Settings are Vincent's guesses (stable model $20K/mo, 6 weeks to Production, 1 in 2 pass, 3 tests at once). Stubs only.
Run: python3 tests/test_model_plan_1117.py [model_plan.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import date
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "model_plan.py"
T = Path(tempfile.mkdtemp())
os.environ["MODEL_PLAN_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:400])
try:
    spec = importlib.util.spec_from_file_location("mp", SRC); MP = importlib.util.module_from_spec(spec); spec.loader.exec_module(MP)
except Exception as e:  # noqa: BLE001
    case("model_plan module loads", False, repr(e)); sys.exit(1)

GOALS = []
for mo, net, acc in (("2026-11", 2000, 2), ("2026-12", 7000, 4), ("2027-01", 15000, 6), ("2027-02", 30000, 8), ("2027-03", 55000, 9), ("2027-04", 92000, 10)):
    GOALS += [{"id": f"net-{mo}", "metric": "net", "target": net, "period": {"kind": "month", "month": mo}},
              {"id": f"accounts_producing-{mo}", "metric": "accounts_producing", "target": acc, "period": {"kind": "month", "month": mo}}]
MODELS = [{"id": "M1", "name": "Scarlett", "status": "live"}, {"id": "M2", "name": "Vivian", "status": "draft"},
          {"id": "M3", "name": "Third", "status": "launching"}]
p = MP.plan(models=MODELS, goals=GOALS, today=date(2026, 11, 17))
s = p["settings"]
case("settings are Vincent's guesses, labelled", s["stable_net_month"] == 20000 and s["weeks_to_production"] == 6 and s["pass_rate"] == 0.5
     and s["tests_at_once"] == 3 and p["labels"]["stable_net_month"] == "GUESS", s)
m1 = p["per_model"]["M1"]
case("Scarlett is in Production since Nov and ramps to the stable ceiling",
     m1["stage"] == "production" and m1["net"]["2026-11"] == 2000 and m1["net"]["2026-12"] == 7000 and m1["net"]["2027-04"] == 20000, m1)
case("a draft carries no money and no accounts", p["per_model"]["M2"]["stage"] == "draft" and not any(p["per_model"]["M2"]["net"].values())
     and not any(p["per_model"]["M2"]["accounts"].values()), p["per_model"]["M2"])
m3 = p["per_model"]["M3"]
case("a testing model carries no money but gets her test kit of accounts",
     m3["stage"] == "testing" and not any(m3["net"].values()) and m3["accounts"]["2026-11"] == 2, m3)
mo = {r["month"]: r for r in p["months"]}
case("one model cannot carry the path: the gap shows from Feb", mo["2026-12"]["gap"] == 0 and mo["2027-02"]["gap"] == 10000
     and mo["2027-04"]["gap"] == 72000, [(r["month"], r["gap"]) for r in p["months"]])
case("models needed in Production = enough graduates (ramping from their first month) to close the worst month",
     p["models_needed"] == 4, p["models_needed"])
case("tests needed = models needed / pass rate", p["tests_needed"] == 8, p["tests_needed"])
case("tests to start now = free test slots (3 at once - 1 running)", p["start_now"] == 2 and p["tests_running"] == 1, p)
case("the earliest a new model can produce is 6 weeks out", p["earliest_production_month"] == "2027-01", p["earliest_production_month"])
case("expected path with 3 tests at once is shown with what is still short", "expected" in mo["2027-04"] and mo["2027-04"]["short_after_tests"] >= 0,
     mo["2027-04"])
acc = m1["accounts"]
case("Scarlett's accounts follow her own ramp at the path's money per account, never shrinking",
     acc["2026-11"] == 2 and acc["2026-12"] == 4 and all(acc[a] <= acc[b] for a, b in zip(sorted(acc), sorted(acc)[1:])), acc)
(T / "model_plan.json").write_text(json.dumps({"stable_net_month": 40000}))
p2 = MP.plan(models=MODELS, goals=GOALS, today=date(2026, 11, 17))
case("a changed guess changes the plan (fewer models when one makes more)", p2["models_needed"] < p["models_needed"], p2["models_needed"])
(T / "model_plan.json").write_text(json.dumps({"production_since": {"M2": "2027-01"}}))
p3 = MP.plan(models=[dict(MODELS[0]), {"id": "M2", "name": "Vivian", "status": "live"}], goals=GOALS, today=date(2026, 11, 17))
case("a second Production model takes her own ramp from her own month", p3["per_model"]["M2"]["net"]["2027-01"] == 2000
     and p3["per_model"]["M2"]["net"]["2026-12"] == 0, p3["per_model"]["M2"]["net"])
case("no goals: says so, invents nothing", MP.plan(models=MODELS, goals=[], today=date(2026, 11, 17)).get("error"), "no error")
try:
    MP.save_settings("Elle", stable_net_month=1); case("only Vincent changes the guesses", False, "accepted")
except PermissionError:
    case("only Vincent changes the guesses", True)
sys.exit(1 if bad else 0)
