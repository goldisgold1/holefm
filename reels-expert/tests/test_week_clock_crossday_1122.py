"""crossday-1122 (Vincent Nov 22: "the drag the events to other time isnt existent i told u to make it be like google calendar",
then "start making these now u have my approval").
Like Google Calendar: any of the person's blocks goes to any day and time. A daily step or a repeat moved to another day moves for
that one occurrence: gone from its own day, shown on the new day (same card, so ticks follow), and "back to plan" brings it home.
The day planner (apply_blocks) and the calendar (patch_events) read the same record and stay idempotent. Past days are allowed
(Weekday's own grid lets you drop there)."""
import json
import sys
import tempfile
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import week_clock as WC  # noqa: E402

fails = 0
def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else got); fails += 0 if c else 1

SUN, MON, TUE = "2026-11-22", "2026-11-23", "2026-11-24"
P = lambda **k: {**WC._empty(), **k}
t = lambda e: (e["start"][:10], e["start"][11:16], e["end"][11:16])

# --- the record: one per moved occurrence, kept against its own day
ps = P()
check("a step moved to another day is kept against its own day", WC.away_set(ps, SUN, "b:study", MON, "11:00", "11:10", {"id": "study", "start": "10:00", "end": "10:10", "base": ["x"]}) is False
      and ps["away"][SUN]["b:study"]["to"] == MON and ps["away"][SUN]["b:study"]["block"] == {"id": "study", "start": "10:00", "end": "10:10"}, ps)
check("the day it went to lists it as arriving", [(o, k) for o, k, _ in WC.arrivals(ps, MON)] == [(SUN, "b:study")] and WC.arrivals(ps, SUN) == [])
WC.away_set(ps, SUN, "b:study", TUE, "08:00", "08:10")
check("moved on again: the record follows and keeps the block", ps["away"][SUN]["b:study"]["to"] == TUE and ps["away"][SUN]["b:study"]["block"]["id"] == "study"
      and WC.arrivals(ps, MON) == [])
check("dropped back on its own day: the record goes", WC.away_set(ps, SUN, "b:study", SUN, "10:30", "10:40") is True and not ps["away"].get(SUN))

# --- the day planner: the block leaves its own day and arrives on the new one, once
STUDY = {"id": "study", "start": "10:00", "end": "10:10", "title": "Read the how-to card", "card": "c-1"}
st = {"people": {"Vincent": P(away={SUN: {"b:study": {"to": MON, "start": "11:00", "end": "11:10", "block": dict(STUDY)}}})}}
sun = [dict(STUDY), {"id": "decide", "start": "09:00", "end": "09:15"}]
ch = WC.apply_blocks("Vincent", date(2026, 11, 22), sun, None, st)
check("the moved step is gone from its own day", [b["id"] for b in sun] == ["decide"] and ch == ["study"], (sun, ch))
check("running it again changes nothing", WC.apply_blocks("Vincent", date(2026, 11, 22), sun, None, st) == [] and [b["id"] for b in sun] == ["decide"])
mon = [{"id": "decide", "start": "09:00", "end": "09:15"}]
ch = WC.apply_blocks("Vincent", date(2026, 11, 23), mon, None, st)
arr = next((b for b in mon if b.get("moved_from")), None)
check("it arrives on the new day at the dropped time, same card (ticks follow)", arr and arr["id"] == "study" and (arr["start"], arr["end"]) == ("11:00", "11:10")
      and arr["card"] == "c-1" and arr["moved_from"] == SUN and arr["moved_key"] == "b:study" and ch == ["study"], mon)
check("arriving twice adds it once", WC.apply_blocks("Vincent", date(2026, 11, 23), mon, None, st) == [] and sum(1 for b in mon if b["id"].startswith("study")) == 1)
mon2 = [{"id": "study", "start": "10:00", "end": "10:10"}]
WC.apply_blocks("Vincent", date(2026, 11, 23), mon2, None, st)
check("a day that has its own copy of the step gets both (the moved one under its own id)", sorted(b["id"] for b in mon2) == ["study", "study~11-22"]
      and next(b for b in mon2 if b["id"] == "study")["start"] == "10:00", mon2)
st["people"]["Vincent"]["away"][SUN]["b:study"].update(start="12:00", end="12:20")
WC.apply_blocks("Vincent", date(2026, 11, 23), mon, None, st)
check("moved again on the new day: the new time", next(b for b in mon if b.get("moved_from"))["start"] == "12:00")
st["people"]["Vincent"]["away"] = {}
ch = WC.apply_blocks("Vincent", date(2026, 11, 23), mon, None, st)
check("back to plan: it leaves the new day", [b["id"] for b in mon] == ["decide"] and ch == ["study"], mon)

# --- the calendar: a repeat (work window, check-in, sleep, habit) moves for that one day
ev = lambda i, k, d, s, e: {"id": i, "lane": "p:Vincent", "kind": k, "title": k, "allDay": False, "start": f"{d}T{s}:00+07:00", "end": f"{d}T{e}:00+07:00"}
EV = [ev(f"work:Vincent:{MON}:0", "work", MON, "09:00", "11:30"), ev(f"work:Vincent:{TUE}:0", "work", TUE, "09:00", "11:30"),
      ev(f"checkin:Vincent:{MON}", "checkin", MON, "18:30", "18:40")]
st = {"people": {"Vincent": P(away={MON: {"work:0": {"to": TUE, "start": "13:00", "end": "15:30"}},
                                    SUN: {"b:study": {"to": TUE, "start": "07:00", "end": "07:10", "block": dict(STUDY)}}})}}
out = WC.patch_events([dict(e) for e in EV], date(2026, 11, 23), date(2026, 11, 24), {}, st, plans={})
by = {e["id"]: e for e in out}
check("a repeat moved to another day shows there, at the dropped time (same id, so it can be moved again)",
      t(by[f"work:Vincent:{MON}:0"]) == (TUE, "13:00", "15:30"), by.get(f"work:Vincent:{MON}:0"))
check("that day's own repeat stays where it was", t(by[f"work:Vincent:{TUE}:0"]) == (TUE, "09:00", "11:30") and t(by[f"checkin:Vincent:{MON}"]) == (MON, "18:30", "18:40"))
pe = by.get(f"plan:{SUN}:Vincent:study")
check("a planner step moved to a day with no plan yet shows there from the record", pe and t(pe) == (TUE, "07:00", "07:10") and pe["title"] == STUDY["title"]
      and pe["lane"] == "p:Vincent" and pe["clock"] == {"key": "b:study", "date": SUN}, pe)
out = WC.patch_events([dict(e) for e in EV], date(2026, 11, 23), date(2026, 11, 24), {}, st, plans={TUE: {"Vincent": [{"id": "x"}]}})
check("once that day has a stored plan, the planner's own copy is the one shown (no double)", f"plan:{SUN}:Vincent:study" not in {e["id"] for e in out})
out = WC.patch_events([dict(e) for e in EV], date(2026, 11, 23), date(2026, 11, 23), {}, st, plans={})
check("moved out of the asked days = not shown in them", f"work:Vincent:{MON}:0" not in {e["id"] for e in out} and f"plan:{SUN}:Vincent:study" not in {e["id"] for e in out})
out = WC.patch_events([dict(EV[1])], date(2026, 11, 24), date(2026, 11, 24), {}, st, plans={})
rp = {e["id"]: e for e in out}.get(f"work:Vincent:{MON}:0")
check("asked for the new day only, a moved repeat still shows there (built from the record)", rp and t(rp) == (TUE, "13:00", "15:30") and rp["title"] == "Work"
      and rp["clock"] == {"key": "work:0", "date": MON}, out)

# --- what a moved block is: always its own day and key, wherever it shows now
PL = {MON: {"Vincent": [{"id": "study", "start": "11:00", "end": "11:10", "moved_from": SUN, "moved_key": "b:study"}]}, SUN: {"Vincent": []}}
psv = P(away={SUN: {"b:study": {"to": MON, "start": "11:00", "end": "11:10", "block": dict(STUDY)}}})
check("the arrived copy is the step of its own day", WC.event_target("Vincent", f"plan:{MON}:Vincent:study", PL, psv) == ("plan", SUN, "b:study"))
check("the copy shown from the record is the same step", WC.event_target("Vincent", f"plan:{SUN}:Vincent:study", PL, psv) == ("plan", SUN, "b:study"))

# --- event_move / event_reset on a throwaway store
tmp = Path(tempfile.mkdtemp())
WC.STATE, WC.FILE, WC.LOCKF = tmp, tmp / "week_clock.json", tmp / ".lock"
WC._MEMO.update(m=None, d=None)
SYNC = []
WC.sync_plan = lambda person, day, restore=None: SYNC.append((day.isoformat(), [b["id"] for b in restore or []])) or []
PLANS = {"days": {SUN: {"Vincent": [dict(STUDY), {"id": "x-1", "start": "07:30", "end": "07:45", "note": "weektask:aa"}]}}}
class FakeCB:
    @staticmethod
    def _json_file(p, d):
        return json.loads(json.dumps(PLANS))
WC._cb = lambda: FakeCB
WC._today = lambda: date(2026, 11, 22)
utc = lambda d, hm: f"{d}T{int(hm[:2]) - 7:02d}:{hm[3:]}:00.000Z" if int(hm[:2]) >= 7 else None
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"plan:{SUN}:Vincent:study", "start": utc(MON, "11:00"), "end": utc(MON, "11:10")}, "Vincent")
rec = WC.load()["people"]["Vincent"].get("away", {}).get(SUN, {}).get("b:study")
check("a daily step dragged to tomorrow is saved, not refused", code == 200 and rec and rec["to"] == MON and (rec["start"], rec["end"]) == ("11:00", "11:10")
      and rec["block"]["id"] == "study", (res, code, rec))
check("both days' plans follow", {d for d, _ in SYNC} >= {SUN, MON}, SYNC)
SYNC.clear()
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"work:Vincent:{MON}:0", "start": utc(TUE, "13:00"), "end": utc(TUE, "15:30"), "every": True}, "Vincent")
pv = WC.load()["people"]["Vincent"]
check("a repeat dragged to another day moves for that day only, even with every day picked", code == 200 and pv["away"][MON]["work:0"]["to"] == TUE
      and "work:0" not in pv["moves"]["always"], (res, pv))
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"checkin:Vincent:{MON}", "start": utc("2026-11-20", "19:00"), "end": utc("2026-11-20", "19:10")}, "Vincent")
check("a move into the past is allowed, like Google Calendar", code == 200 and WC.load()["people"]["Vincent"]["away"][MON]["checkin"]["to"] == "2026-11-20", res)
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"work:Vincent:{MON}:0", "start": utc(MON, "10:00"), "end": utc(MON, "12:30")}, "Vincent")
pv = WC.load()["people"]["Vincent"]
check("dropped back on its own day: home, at the dropped time", code == 200 and "work:0" not in (pv["away"].get(MON) or {}) and pv["moves"]["day"][MON]["work:0"] == ["10:00", "12:30"], pv)
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"work:Vincent:{MON}:0", "start": utc(MON, "10:30"), "end": utc(MON, "12:30"), "every": True}, "Vincent")
pv = WC.load()["people"]["Vincent"]
check("same day + every day still moves the repeat for every day", code == 200 and pv["moves"]["always"].get("work:0") == ["10:30", "12:30"], pv["moves"])
SYNC.clear()
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_reset", "id": f"plan:{SUN}:Vincent:study"}, "Vincent")
pv = WC.load()["people"]["Vincent"]
check("back to plan: the moved step goes home", code == 200 and "b:study" not in (pv["away"].get(SUN) or {}), pv)
check("its own day gets the block back and the new day lets it go", (SUN, ["study"]) in SYNC and any(d == MON for d, _ in SYNC), SYNC)
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_reset", "id": f"checkin:Vincent:{MON}"}, "Vincent")
check("back to plan works for a moved repeat", code == 200 and "checkin" not in (WC.load()["people"]["Vincent"]["away"].get(MON) or {}))
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": f"plan:{SUN}:Elle:study", "start": utc(MON, "11:00"), "end": utc(MON, "11:10")}, "Vincent")
check("another person's block is still refused", code == 403, (res, code))
sys.exit(1 if fails else 0)
