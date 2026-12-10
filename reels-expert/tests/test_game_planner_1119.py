"""Vincent Nov 19 "did we forget about daily workflow" -> "Yes, both": the Daily Planner (morning run, today's blocks, evening
check-in) rides the game feed so the HUD shows it in order, and a HUD tick ("plan:<id>", option done) is the same tick as the
planner's (day_planner.tick; "sop:<step>" for the morning / evening run)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402
import game_reply as GR  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

SOP = {"am": {"at": "09:00", "steps": [{"id": "am-wake", "text": "Wake up", "how": "Out of bed.", "link": "", "minutes": 15, "at": "04:00", "done": True},
                                       {"id": "am-inbox", "text": "Decisions", "how": "Answer each box.", "link": "https://bot/decisions/", "minutes": 15, "done": False}]},
       "pm": {"at": "18:30", "steps": [{"id": "pm-checkin", "text": "Check-in", "how": "Tick what you did.", "link": "", "minutes": 10, "done": False}]}}
BLOCKS = [{"id": "source", "start": "07:50", "end": "08:30", "title": "Source: add creators who post Stage A NC9 1/14", "minutes": 20,
           "done_means": "creators added", "link": "https://x/#sourcing", "card": "wp_1"},
          {"id": "decide", "start": "09:00", "end": "09:15", "title": "Decide: 7 waiting", "minutes": 15, "done_means": "nothing waiting", "link": "https://bot/decisions/"}]
pl = GE.build_planner("2026-11-19", SOP, BLOCKS, ticks={"decide": True}, card_states={"wp_1": "planned"})
check("three parts in day order", [x["part"] for x in pl["steps"]] == ["am", "am", "day", "day", "pm"])
check("sop ids are prefixed for the tick", pl["steps"][0]["id"] == "sop:am-wake" and pl["steps"][-1]["id"] == "sop:pm-checkin")
check("block keeps its id and time", pl["steps"][2]["id"] == "source" and pl["steps"][2]["time"] == "07:50-08:30")
check("done from sop / checkin ticks / card state", [x["done"] for x in pl["steps"]] == [True, False, False, True, False])
check("next = first not done", pl["next"] == "sop:am-inbox")
check("counts", (pl["done"], pl["of"]) == (2, 5))
check("empty day -> no steps, planned False", GE.build_planner("2026-11-19", {}, [], {}, {}) == {"date": "2026-11-19", "planned": False, "steps": [], "next": None, "done": 0, "of": 0})

calls = []
ok, code = GR.plan_done({"id": "plan:sop:am-inbox", "option": "done", "mutationId": "mut-plan-0001"}, "Vincent", tick_fn=lambda p, b, d: calls.append((p, b, d)) or {"ok": True})
check("HUD tick goes to day_planner.tick", code == 200 and calls == [("Vincent", "sop:am-inbox", True)] and ok["routed"] == "planner")
ok, code = GR.plan_done({"id": "plan:decide", "option": "undo", "mutationId": "mut-plan-0002"}, "Vincent", tick_fn=lambda p, b, d: calls.append((p, b, d)) or {"ok": True})
check("undo un-ticks", code == 200 and calls[-1] == ("Vincent", "decide", False))
def boom(p, b, d):
    raise ValueError("no such block today")
ok, code = GR.plan_done({"id": "plan:gone", "option": "done", "mutationId": "mut-plan-0003"}, "Vincent", tick_fn=boom)
check("unknown block -> 404 with the reason", code == 404 and "no such block" in ok["error"])
check("is_plan", GR.is_plan("plan:sop:am-wake") and not GR.is_plan("step:abc123") and not GR.is_plan("text:x"))
sys.exit(1 if fails else 0)
