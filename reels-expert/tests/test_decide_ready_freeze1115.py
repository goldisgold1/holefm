"""R-CHANGE-GATE / doctor.md step 4 (freeze-1115): a test result counts only when its sample and wait are met, so the server refuses
Pass and Iterate on a test that is not ready (the page alone checked before). Fail stays possible once the window is over (a test
that can never fill its sample), never while it is still collecting. Unknown readiness does not block.
Run: python3 tests/test_decide_ready_freeze1115.py [path to war_decide.py]"""
import importlib.util, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "war_decide.py"
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("wd_under_test", SRC)
WD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(WD)
NOW = datetime(2026, 11, 16, 3, 0, tzinfo=timezone.utc)
CAMP = {"id": "a1", "profile_id": "ig_x", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}}
bad = 0


def go(outcome, state, reason=""):
    calls = []
    w = {k: (lambda *a, k=k: calls.append(k)) for k in ("qual_decision", "fail_test", "start_production")}
    log = Path(tempfile.mkdtemp()) / "d.json"
    ready = (lambda camp: None) if state is None else (lambda camp: {"state": state, "n": 1, "of": 6, "day": 6, "wait": 3})
    try:
        WD.decide("Vincent", "a1", outcome, "moderate" if outcome == "iterate" else "", reason, None, get_campaign=lambda t: CAMP,
                  writers=w, path=log, now=NOW, ready_fn=ready)
        return "ok", calls
    except TypeError as e:
        return f"TypeError {e}", calls
    except ValueError as e:
        return f"refused {e}", calls


def case(name, got, ok):
    global bad
    good = ok(got)
    bad += not good
    print("PASS" if good else "FAIL", name, got)


case("Pass on a test that is still short is refused, nothing written", go("pass", "short"),
     lambda g: g[0].startswith("refused") and "1 of 6" in g[0] and g[1] == [])
case("Iterate while still running is refused", go("iterate", "running"), lambda g: g[0].startswith("refused"))
case("Pass on a ready test goes through", go("pass", "ready"), lambda g: g[0] == "ok" and g[1] == ["start_production"])
case("Fail with a reason once the window is over (short) goes through", go("fail", "short", "only 1 of 6 posted; account restricted"),
     lambda g: g[0] == "ok" and g[1] == ["fail_test"])
case("Fail while still collecting is refused", go("fail", "running", "looks bad"), lambda g: g[0].startswith("refused"))
case("Unknown readiness does not block", go("pass", None), lambda g: g[0] == "ok")
sys.exit(1 if bad else 0)
