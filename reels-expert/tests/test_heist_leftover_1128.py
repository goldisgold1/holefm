"""heistleft-1128 (Vincent Nov 28: "the tasks are stuck in all days again" -> "Auto-schedule them"): a leftover from last week whose heist
is still active (source "heist") gets real time slots like this week's tasks (cap 2 a day for Vincent, the rest spread); one with no
day counts from today. A plain leftover (no active heist) still waits in Later. Pure plan_week tests. Usage: python3 tests/test_heist_leftover_1128.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["DAY_SHAPE_STATE_DIR"] = tempfile.mkdtemp(prefix="heistleft_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
sys.argv = [sys.argv[0]]
import importlib.util
spec = importlib.util.spec_from_file_location("pf", str(Path(__file__).resolve().parent / "test_plan_flow_1122.py"))
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={str(got)[:400]}"))
    if not ok: fails.append(n)
# reuse the helpers of the plan-flow test without running its checks
src = Path(spec.origin).read_text()
helpers = src.split("# ---- ")[0]
ns = {"__file__": spec.origin}
exec(compile(helpers, spec.origin, "exec"), ns)
run, where, wk, ds = ns["run"], ns["where"], ns["wk"], ns["ds"]
p, br, fl = ns["run"]("Vincent", [wk(1, -4, week_of="2026-11-09", source="heist")])
check("H1 a leftover of an active heist is scheduled with a time (not Later)", where(p, "wt:w1") not in ([], ["later"]), where(p, "wt:w1"))
p, br, fl = run("Vincent", [wk(2, None, week_of="2026-11-09", source="heist")])
check("H2 an active-heist leftover with no day set is scheduled from today", where(p, "wt:w2") not in ([], ["later"]), where(p, "wt:w2"))
p, br, fl = run("Vincent", [wk(3, -4, week_of="2026-11-09")])
check("H3 a plain leftover (no active heist) still waits in Later", where(p, "wt:w3") == ["later"], where(p, "wt:w3"))
p, br, fl = run("Vincent", [wk(i, -4, week_of="2026-11-09", source="heist") for i in range(10, 15)])
days = [where(p, f"wt:w{i}") for i in range(10, 15)]
first = ds(0)
check("H4 five active-heist leftovers respect the cap: at most 2 on today, the rest on later days", sum(1 for d in days if d == [first]) <= 2
      and all(d not in ([], ["later"]) for d in days), days)
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
