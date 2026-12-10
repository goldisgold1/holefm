"""clock-1121 (Vincent Nov 21: "sync the calendar with the war map so we can schedule task around and drag them, resize them",
"i can dynamically change our wake time ... the daily workflow change with them", "drag recurring stuff around or resize it for a
day, or a whole week", "include workout ... or i can add habits"; mockup warmap-calendar-v1, "Ok make it").
The week clock: a person's own move wins over the planner; a wake time moves the rest of that day; a repeat can be moved for one
day, the week or always; habits are blocks on the clock."""
import sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import week_clock as WC  # noqa: E402

fails = 0
def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else got); fails += 0 if c else 1

D = date(2026, 11, 21)          # a Saturday; its week starts Mon Nov 16
P = lambda **k: {"wake": {}, "moves": {"day": {}, "week": {}, "always": {}}, "habits": [], **k}

# --- which move counts
ps = P(moves={"day": {"2026-11-21": {"b:decide": ["11:00", "11:30"]}}, "week": {"2026-11-16": {"b:decide": ["10:00", "10:15"], "workout": ["17:00", "18:00"]}},
              "always": {"b:decide": ["09:30", "09:45"], "b:study": ["12:00", "12:10"], "workout": ["06:00", "07:00"]}})
check("a move for the day beats the week and always", WC.resolve(ps, D, "b:decide") == ["11:00", "11:30"])
check("a move for the week beats always", WC.resolve(ps, D, "workout") == ["17:00", "18:00"])
check("always is used when nothing closer is set", WC.resolve(ps, D, "b:study") == ["12:00", "12:10"])
check("the week move does not reach next week", WC.resolve(ps, date(2026, 11, 23), "workout") == ["06:00", "07:00"])
check("nothing set = no move", WC.resolve(ps, D, "b:source") is None)

# --- wake time moves the day
pw = P(wake={"2026-11-21": "05:30"})
check("woke 1 h 30 late = +90 min", WC.delta(pw, D, "04:00") == 90)
check("no wake set = no shift", WC.delta(P(), D, "04:00") == 0 and WC.delta(pw, date(2026, 11, 22), "04:00") == 0)
check("a block moves by the wake shift", WC.place(pw, D, "b:decide", "09:00", "09:15", "04:00") == ("10:30", "10:45"))
check("a block you placed yourself stays where you put it", WC.place(P(wake={"2026-11-21": "05:30"}, moves={"day": {"2026-11-21": {"b:decide": ["08:00", "08:20"]}}, "week": {}, "always": {}}),
                                                                     D, "b:decide", "09:00", "09:15", "04:00") == ("08:00", "08:20"))
check("a shift never runs past midnight: the block keeps its length and ends 23:59 at the latest",
      WC.place(P(wake={"2026-11-21": "09:00"}), D, "b:checkin", "20:00", "20:30", "04:00") == ("23:29", "23:59"))
check("waking early pulls the day earlier", WC.place(P(wake={"2026-11-21": "03:30"}), D, "b:decide", "09:00", "09:15", "04:00") == ("08:30", "08:45"))

# --- the planner's blocks: computed from the planner's own time, so doing it twice changes nothing
blocks = [{"id": "decide", "start": "09:00", "end": "09:15", "title": "Answer your Decisions inbox"},
          {"id": "x-aa11", "start": "09:15", "end": "09:30", "title": "Add 5 new handles", "note": "weektask:ac45 (late, carried)"},
          {"id": "checkin", "start": "18:30", "end": "18:35", "title": "Evening check-in"}]
st = {"people": {"Vincent": P(wake={"2026-11-21": "05:30"}, moves={"day": {}, "week": {"2026-11-16": {"wt:ac45": ["15:00", "15:45"]}}, "always": {}})}}
ch = WC.apply_blocks("Vincent", D, blocks, "04:00", st)
check("planner blocks follow the wake shift", (blocks[0]["start"], blocks[0]["end"]) == ("10:30", "10:45") and blocks[0]["base"] == ["09:00", "09:15"])
check("a week task is known by its task, not by today's item id", (blocks[1]["start"], blocks[1]["end"]) == ("15:00", "15:45"), blocks[1])
check("changed blocks are named", set(ch) == {"decide", "x-aa11", "checkin"}, ch)
again = WC.apply_blocks("Vincent", D, blocks, "04:00", st)
check("applying twice moves nothing twice", (blocks[0]["start"], blocks[0]["end"]) == ("10:30", "10:45") and again == [])
st["people"]["Vincent"]["wake"] = {}
WC.apply_blocks("Vincent", D, blocks, "04:00", st)
check("clearing the wake time puts the planner's time back", (blocks[0]["start"], blocks[0]["end"]) == ("09:00", "09:15"))
check("the key of a block", WC.block_key(blocks[0]) == "b:decide" and WC.block_key(blocks[1]) == "wt:ac45")

# --- calendar events (sleep, workout, meals, windows): the same rules, so the Calendar shows what the clock shows
ev = lambda i, k, s, e, **x: {"id": i, "lane": "p:Vincent", "kind": k, "title": k, "allDay": False, "start": f"2026-11-21T{s}:00+07:00", "end": f"2026-11-21T{e}:00+07:00", **x}
evs = [ev("sleep:Vincent:2026-11-21:am", "sleep", "00:00", "04:00"), ev("workout:Vincent:2026-11-21", "workout", "04:30", "05:30"),
       ev("sleep:Vincent:2026-11-21:pm", "sleep", "20:00", "23:59"), ev("plan:2026-11-21:Vincent:decide", "block", "10:30", "10:45"),
       {"id": "mit:2026-11-21:1", "lane": "p:Vincent", "kind": "mit", "title": "MIT: x", "allDay": True, "date": "2026-11-21"},
       {**ev("workout:Elle:2026-11-21", "workout", "07:00", "08:00"), "lane": "p:Elle"}]
st2 = {"people": {"Vincent": P(wake={"2026-11-21": "05:30"}, habits=[{"id": "h1", "title": "Read", "start": "19:00", "minutes": 30, "days": [5]},
                                                                      {"id": "h2", "title": "Stretch", "start": "06:00", "minutes": 10, "days": [0, 1]},
                                                                      {"id": "h3", "title": "Old", "start": "06:00", "minutes": 10, "days": [5], "off": True}])}}
out = WC.patch_events(evs, date(2026, 11, 21), date(2026, 11, 21), {"Vincent": "04:00", "Elle": "07:00"}, st2)
by = {e["id"]: e for e in out}
t = lambda e: (e["start"][11:16], e["end"][11:16])
check("sleep ends when you really woke up", t(by["sleep:Vincent:2026-11-21:am"]) == ("00:00", "05:30"))
check("workout moves with the wake time", t(by["workout:Vincent:2026-11-21"]) == ("06:00", "07:00"))
check("lights out does not move with the wake time", t(by["sleep:Vincent:2026-11-21:pm"]) == ("20:00", "23:59"))
check("planner blocks are not shifted a second time here", t(by["plan:2026-11-21:Vincent:decide"]) == ("10:30", "10:45"))
check("all-day items and the other person are left alone", by["mit:2026-11-21:1"].get("allDay") and t(by["workout:Elle:2026-11-21"]) == ("07:00", "08:00"))
hb = by.get("habit:Vincent:2026-11-21:h1")
check("a habit shows on its weekdays as a block (shifted like the rest)", hb and hb["kind"] == "habit" and hb["title"] == "Read" and t(hb) == ("20:30", "21:00"), hb)
check("a habit stays off the days it is not set for, and a switched-off habit never shows",
      "habit:Vincent:2026-11-21:h2" not in by and "habit:Vincent:2026-11-21:h3" not in by)
st2["people"]["Vincent"]["moves"]["always"]["workout"] = ["17:00", "17:45"]
out = WC.patch_events(evs, date(2026, 11, 21), date(2026, 11, 21), {"Vincent": "04:00"}, st2)
check("a moved and resized repeat shows at the new time and length", t({e["id"]: e for e in out}["workout:Vincent:2026-11-21"]) == ("17:00", "17:45"))
st3 = {"people": {"Vincent": P(moves={"day": {}, "week": {"2026-11-16": {"workout": ["17:00", "18:00"]}}, "always": {}})}}
o3 = {e["id"]: e for e in WC.patch_events([], date(2026, 11, 21), date(2026, 11, 23), {}, st3)}
check("a workout with no planned time shows once you put it on the clock, for the days the move covers",
      t(o3["workout:Vincent:2026-11-21"]) == ("17:00", "18:00") and "workout:Vincent:2026-11-23" not in o3, list(o3))
check("the key of an event", WC.event_key("workout:Vincent:2026-11-21") == "workout" and WC.event_key("meal:Vincent:2026-11-21:1") == "meal:1"
      and WC.event_key("work:Vincent:2026-11-21:0") == "work:0" and WC.event_key("sleep:Vincent:2026-11-21:pm") == "sleep"
      and WC.event_key("habit:Vincent:2026-11-21:h1") == "habit:h1" and WC.event_key("sleep:Vincent:2026-11-21:am") is None)

# --- what may be saved
def bad(fn, *a):
    try:
        fn(*a)
        return False
    except ValueError:
        return True
check("a move needs a real time span", bad(WC.check_move, "b:decide", "10:00", "10:00", "day") and bad(WC.check_move, "b:decide", "25:00", "26:00", "day")
      and bad(WC.check_move, "b:decide", "11:00", "10:00", "day"))
check("a move needs a known scope", bad(WC.check_move, "b:decide", "10:00", "10:30", "month") and WC.check_move("b:decide", "10:00", "10:30", "week") == ("10:00", "10:30"))
check("times snap to 5 minutes", WC.check_move("workout", "10:02", "10:33", "day") == ("10:00", "10:35"))
check("a wake time must be a time between 00:00 and 12:00", bad(WC.check_wake, "13:00") and bad(WC.check_wake, "x") and WC.check_wake("05:32") == "05:30")
check("a habit needs a title, a time and at least one day", bad(WC.check_habit, {"title": "", "start": "06:00", "minutes": 10, "days": [1]})
      and bad(WC.check_habit, {"title": "Read", "start": "06:00", "minutes": 10, "days": []})
      and WC.check_habit({"title": " Read ", "start": "06:02", "minutes": 30, "days": [6, 0, 0]}) == {"title": "Read", "start": "06:00", "minutes": 30, "days": [0, 6]})

# --- the kinds the page colours by
check("a week task or one-off item is a project block", WC.kind_of({"id": "x-aa11", "note": "weektask:ac45"}) == "proj")
check("a shared weekly block is a meeting", WC.kind_of({"id": "w-pulse"}) == "meet" and WC.kind_of({"id": "m-review"}) == "meet")
check("the daily blocks are repeats", WC.kind_of({"id": "decide"}) == "rep" and WC.kind_of({"id": "checkin"}) == "rep")
# --- habits come from Self's metrics DB (Vincent Nov 21: "The habit suppose to come from the metrics db")
M = lambda **k: {"id": "m1", "name": "Sleep Early", "valueType": "boolean", "unit": "Sleep", "active": True, **k}
check("a yes/no metric is a habit", WC.is_habit_metric(M()))
check("a metric counted by hand is a habit", WC.is_habit_metric(M(valueType="number", unit="count", name="JKD & Boxing")))
check("a measured number is not a habit", not WC.is_habit_metric(M(valueType="number", unit="kg", name="Weight")))
check("a switched-off or archived metric is not a habit", not WC.is_habit_metric(M(active=False)) and not WC.is_habit_metric(M(archived=True)))
check("hole.fm feeds, accounting and the workout step are left out", not WC.is_habit_metric(M(id="holefm-week-stories")) and not WC.is_habit_metric(M(id="accounting_x"))
      and not WC.is_habit_metric(M(id="workout_done")))
check("a tick needs a day that has come", bad(WC.habit_done, "Vincent", "nope", "2999-01-01", True))
# --- cal-1121: Weekday drives the clock (Vincent Nov 21: "use my calendar source code", heists colour coded, drag tasks to a day)
HS = [{"id": "heist:2026-11-16:2", "title": "Start Stage A", "steps": [{"id": "ac45", "text": "Add 5 new handles", "owner": "Vincent", "done": False, "day": "2026-11-16"},
                                                                        {"id": "bb01", "text": "Approve Stage A", "owner": "Vincent", "done": False, "day": "2026-11-22"},
                                                                        {"id": "bb02", "text": "Old done task", "owner": "Vincent", "done": True, "day": "2026-11-22"},
                                                                        {"id": "bb03", "text": "Bot task", "owner": "analyst", "done": False, "day": "2026-11-22"}]},
      {"id": "heist:2026-11-16:3", "title": "Launch Vivian", "steps": [{"id": "cc01", "text": "Vivian photos", "owner": "Vincent", "done": False, "day": "2026-11-17"}]}]
PL = {"2026-11-21": {"Vincent": [{"id": "decide", "start": "09:00", "end": "09:15"}, {"id": "x-aa11", "start": "09:15", "end": "09:30", "note": "weektask:ac45 (late, carried)"}]}}
EV = [ev("plan:2026-11-21:Vincent:decide", "block", "09:00", "09:15"), ev("plan:2026-11-21:Vincent:x-aa11", "block", "09:15", "09:30"),
      ev("sleep:Vincent:2026-11-21:am", "sleep", "00:00", "04:00"), ev("workout:Vincent:2026-11-21", "workout", "04:30", "05:30"),
      {"id": "mit:2026-11-21:1", "lane": "p:Vincent", "kind": "mit", "title": "MIT", "allDay": True, "date": "2026-11-21"},
      {"id": "bot:x", "lane": "bot:analyst", "kind": "routine", "title": "r", "allDay": False, "start": "2026-11-21T09:00:00+07:00", "end": "2026-11-21T09:10:00+07:00"}]
ST = {"people": {"Vincent": P(moves={"day": {"2026-11-22": {"wt:bb01": ["14:00", "15:00"]}}, "week": {}, "always": {}})}}
tg = {e["id"]: e for e in WC.tag_events(EV, date(2026, 11, 21), date(2026, 11, 23), HS, PL, ST, date(2026, 11, 21))}
check("a planner block says how it moves", tg["plan:2026-11-21:Vincent:decide"]["clock"] == {"key": "b:decide", "date": "2026-11-21"})
check("a heist task on the plan carries its heist", tg["plan:2026-11-21:Vincent:x-aa11"].get("heist") == "heist:2026-11-16:2"
      and tg["plan:2026-11-21:Vincent:x-aa11"]["clock"]["key"] == "wt:ac45")
check("the morning sleep block is the wake time", tg["sleep:Vincent:2026-11-21:am"]["clock"]["key"] == "wake")
check("a personal repeat can be moved", tg["workout:Vincent:2026-11-21"]["clock"]["key"] == "workout")
check("MITs and bot rows are left alone", "clock" not in tg["mit:2026-11-21:1"] and "clock" not in tg["bot:x"])
check("a task already on today's plan is not shown twice", "heisttask:Vincent:2026-11-21:ac45" not in tg)
h1 = tg.get("heisttask:Vincent:2026-11-22:bb01")
check("a task the person gave a time shows at that time, in the heist's colour", h1 and not h1["allDay"] and h1["start"][11:16] == "14:00" and h1["end"][11:16] == "15:00"
      and h1["color"] == WC.heist_color("heist:2026-11-16:2") and h1["heist"] == "heist:2026-11-16:2", h1)
h2 = tg.get("heisttask:Vincent:2026-11-21:cc01")
check("an open late task with no time sits in today's all-day row, ready to drag", h2 and h2["allDay"] and h2["date"] == "2026-11-21" and h2["heist"] == "heist:2026-11-16:3", h2)
check("done tasks and bot tasks are not the person's to drag", not any("bb02" in k or "bb03" in k for k in tg))
check("two heists get two colours, the same each time", WC.heist_color("heist:2026-11-16:2") != WC.heist_color("heist:2026-11-16:3")
      and WC.heist_color("heist:2026-11-16:2") == WC.heist_color("heist:2026-11-23:2"))
check("Weekday's UTC time is read as ICT", WC.ict("2026-11-21T02:15:00.000Z").strftime("%Y-%m-%d %H:%M") == "2026-11-21 09:15")
check("what an event is on the clock", WC.event_target("Vincent", "plan:2026-11-21:Vincent:x-aa11", PL) == ("task", "2026-11-21", "wt:ac45")
      and WC.event_target("Vincent", "plan:2026-11-21:Vincent:decide", PL) == ("plan", "2026-11-21", "b:decide")
      and WC.event_target("Vincent", "heisttask:Vincent:2026-11-22:bb01", PL) == ("task", "2026-11-22", "wt:bb01")
      and WC.event_target("Vincent", "sleep:Vincent:2026-11-21:am", PL) == ("wake", "2026-11-21", "wake")
      and WC.event_target("Vincent", "meal:Vincent:2026-11-21:1", PL) == ("repeat", "2026-11-21", "meal:1"))
def refused(fn, *a):
    try:
        fn(*a)
        return False
    except (PermissionError, ValueError):
        return True
check("another person's block is refused", refused(WC.event_target, "Elle", "plan:2026-11-21:Vincent:decide", PL)
      and refused(WC.event_target, "Elle", "workout:Vincent:2026-11-21", PL) and refused(WC.event_target, "Vincent", "mit:2026-11-21:1", PL))
check("the page gets a clear refusal for another person's block, not a crash",
      WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": "workout:Elle:2026-11-21", "start": "2026-11-21T04:00:00Z", "end": "2026-11-21T05:00:00Z"}, "Vincent")[1] == 403)
# --- panel-1121 (Vincent Nov 21: "Not every metrics is a habit", "Some metric are outdated so how do we manage this")
check("a habit not logged for 30 days is old", WC.habit_old("2026-10-10", date(2026, 11, 21)) and WC.habit_old("2026-10-22", date(2026, 11, 21)))
check("a habit logged this month is not old, and one never logged is new, not old", not WC.habit_old("2026-11-01", date(2026, 11, 21))
      and not WC.habit_old(None, date(2026, 11, 21)) and not WC.habit_old("", date(2026, 11, 21)))
rows = WC.panel_rows([{"id": "h1", "title": "Read", "self": "m1", "src": "metric", "start": "19:00"}, {"id": "h9", "title": "Gone", "off": True, "self": "m9"}],
                     [{"id": "m1", "title": "Read", "src": "metric", "last": "2026-11-20"}, {"id": "m2", "title": "Sleep Early", "src": "metric", "last": "2026-10-06"},
                      {"id": "m3", "title": "Last meal by 17:30", "src": "metric", "last": None}, {"id": "m9", "title": "Gone", "src": "metric", "last": None}],
                     date(2026, 11, 21))
check("nothing is a habit until it is switched on: only the ones on the clock are on",
      [(r["title"], r["on"]) for r in rows] == [("Read", True), ("Last meal by 17:30", False), ("Gone", False), ("Sleep Early", False)], rows)
check("old ones sit last and say when they were last logged", rows[-1]["old"] and rows[-1]["last"] == "2026-10-06" and not rows[1]["old"])
check("a habit that is on keeps its clock id, so it can be switched off", rows[0]["id"] == "h1" and rows[0]["self"] == "m1" and rows[1]["self"] == "m3")
# --- own-1121 (Vincent Nov 21: "wheres the drag onto the time sort of liek google calendar and we can create events")
def refuses(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False
check("a new event is kept in ICT: 02:00 UTC is 09:00", WC.own_check("Call Elle", "2026-11-21T02:00:00Z", "2026-11-21T02:45:00Z", False)
      == {"title": "Call Elle", "date": "2026-11-21", "start": "09:00", "end": "09:45"})
check("a new event needs a name, a time and an end after its start", refuses(WC.own_check, " ", "2026-11-21T02:00:00Z", "2026-11-21T03:00:00Z", False)
      and refuses(WC.own_check, "x", "2026-11-21T02:00:00Z", "2026-11-21T03:00:00Z", True) and refuses(WC.own_check, "x", "2026-11-21T03:00:00Z", "2026-11-21T03:00:00Z", False))
check("an event that runs past midnight ends 23:59", WC.own_check("Late", "2026-11-21T16:00:00Z", "2026-11-21T18:00:00Z", False)["end"] == "23:59")
evs = WC.own_events("Vincent", {"own": [{"id": "o1", "date": "2026-11-21", "start": "09:00", "end": "09:45", "title": "Call Elle"},
                                         {"id": "o2", "date": "2026-12-25", "start": "09:00", "end": "09:45", "title": "Far"}]}, date(2026, 11, 16), date(2026, 11, 22))
check("an own event shows on its day, is the person's to move, and only inside the asked range",
      len(evs) == 1 and evs[0]["id"] == "own:Vincent:2026-11-21:o1" and evs[0]["lane"] == "p:Vincent" and evs[0]["clock"] == {"key": "own:o1", "date": "2026-11-21"}
      and evs[0]["start"] == "2026-11-21T09:00:00+07:00" and evs[0]["allDay"] is False, evs)
check("an own event is an own block on the clock", WC.event_target("Vincent", "own:Vincent:2026-11-21:o1", {}) == ("own", "2026-11-21", "o1"))
try:
    WC.event_target("Elle", "own:Vincent:2026-11-21:o1", {}); other = False
except PermissionError:
    other = True
check("nobody moves another person's own event", other)
# --- wake-link-1121 (Vincent Nov 21: the wake time logged on the Today card also shifts the day; "Yes, link them")
check("a wake time from the sleep log fills a day with no wake on the clock", WC.merge_wake({}, {"2026-11-21": "05:30"}) == {"2026-11-21": "05:30"})
check("a wake time set on the clock wins over the sleep log", WC.merge_wake({"2026-11-21": "06:15"}, {"2026-11-21": "05:30", "2026-11-20": "04:10"})
      == {"2026-11-21": "06:15", "2026-11-20": "04:10"})
check("a wake time the clock would refuse is left out", WC.merge_wake({}, {"2026-11-21": "25:99", "2026-11-20": ""}) == {})
linked = {"wake": WC.merge_wake({}, {"2026-11-21": "05:30"}), "moves": {"day": {}, "week": {}, "always": {}}, "habits": []}
check("the logged wake time moves the day's blocks like a wake set on the clock", WC.place(linked, D, "b:decide", "09:00", "09:15", "04:00") == ("10:30", "10:45"))
check("only a signed-in Vincent or Elle gets a clock", WC.api("GET", "/api/weekclock/v1", {}, None, None)[1] == 403)
sys.exit(1 if fails else 0)
