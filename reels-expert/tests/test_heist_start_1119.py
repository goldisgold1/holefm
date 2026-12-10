"""Vincent Nov 19 "Yes, build it": a heist can be started. The feed carries each heist's setups (the Week Board tasks under it);
Self's HUD ticks one of HIS setups done through the reply route with id "step:<task id>" (option "done") -> week_targets tick."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402
import game_reply as GR  # noqa: E402

W = "2026-11-16"
T = [{"week": W, "idx": 0, "text": "Start Stage A on NC8 or NC9", "owner": "Vincent + Strategist"}]
TASKS = [{"id": "aaa11111", "obj": 0, "text": "Add 5 new handles on Sourcing", "owner": "Vincent", "day": "2026-11-16", "done": False},
         {"id": "bbb22222", "obj": 0, "text": "Close the overdue C3 test", "owner": "strategist", "day": "2026-11-16", "done": True},
         {"id": "ccc33333", "obj": 0, "text": "Approve Stage A on NC8 or NC9", "owner": "Vincent", "day": "2026-11-17", "done": False}]
fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

h = GE.build_heists(T, TASKS, W)[0]
check("steps listed in Week Board order", [s["id"] for s in h["steps"]] == ["aaa11111", "bbb22222", "ccc33333"])
check("step carries text owner done", h["steps"][0] == {"id": "aaa11111", "text": "Add 5 new handles on Sourcing", "owner": "Vincent", "done": False, "day": "2026-11-16"})
check("counts unchanged", (h["setups"], h["done"]) == (3, 1))

calls = []
fake_wt = lambda person, body: calls.append((person, body)) or {"ok": True}
week = {"tasks": TASKS}
out, code = GR.step_done({"id": "step:aaa11111", "option": "done", "mutationId": "mut-step-0001"}, "Vincent", tick_fn=fake_wt, tasks_fn=lambda: TASKS)
check("his own setup ticks through week_targets", code == 200 and out["routed"] == "week board" and calls == [("Vincent", {"op": "tick", "id": "aaa11111", "done": True})])
out, code = GR.step_done({"id": "step:bbb22222", "option": "done", "mutationId": "mut-step-0002"}, "Vincent", tick_fn=fake_wt, tasks_fn=lambda: TASKS)
check("a bot's setup is refused", code == 403 and len(calls) == 1)
out, code = GR.step_done({"id": "step:zzz99999", "option": "done", "mutationId": "mut-step-0003"}, "Vincent", tick_fn=fake_wt, tasks_fn=lambda: TASKS)
check("unknown setup 404", code == 404)
out, code = GR.step_done({"id": "step:aaa11111", "option": "maybe", "mutationId": "mut-step-0004"}, "Vincent", tick_fn=fake_wt, tasks_fn=lambda: TASKS)
check("only option done", code == 400)
check("is_step id", GR.is_step("step:aaa11111") and not GR.is_step("text:chat-chief"))
sys.exit(1 if fails else 0)
