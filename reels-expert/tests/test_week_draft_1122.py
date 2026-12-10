"""planflow-1122 (4): the COS drafts next week on Friday (WEEK_DRAFT / WEEK_TASK lines in its wake ack); Vincent accepts on Monday
(War Map Week panel, Accept next week). A draft lives in weeks[<monday>].draft: nothing plans, wakes or counts it until accepted."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import week_draft as WD  # noqa: E402
import warmap_week as WW  # noqa: E402

fails = 0


def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else str(got)[:600])
    fails += 0 if c else 1


THIS, NEXT = "2026-11-16", "2026-11-23"
OKRS = ["Post 6 Reels a day on M1", "Launch Vivian"]
NOTE = """Friday plan done.
WEEK_DRAFT 2026-11-23 | Post 42 Reels | okr=Post 6 Reels a day on M1 | kpi=reels_posted | target=42 | owner=Elle | model=M1
WEEK_DRAFT 2026-11-23 | Vivian accounts | okr=Launch Vivian | kpi=manual | target=2 | owner=Elle | model=M2
WEEK_TASK 2026-11-23 | 2 | Warm up 2 Vivian accounts | owner=Elle | day=2026-11-24 | minutes=60
WEEK_TASK 2026-11-23 | 1 | Check Review twice a day | owner=Elle | day=2026-11-23
"""

p = WD.parse(NOTE)
check("parse: 2 heists + 2 tasks for the week", len(p[NEXT]["heists"]) == 2 and len(p[NEXT]["tasks"]) == 2 and not p[NEXT]["errors"], p)
check("parse: a task names its heist (1-based in, 0-based out)", p[NEXT]["tasks"][0]["obj"] == 1 and p[NEXT]["tasks"][0]["minutes"] == 60, p[NEXT]["tasks"])
bad = WD.parse("WEEK_DRAFT 2026-11-23 | X | okr=Nope | kpi=magic | target=1\nWEEK_TASK 2026-11-23 | 4 | Y | owner=Elle | day=2026-11-24")
check("parse: a bad KPI / OKR / heist number is an error, not a write", bad[NEXT]["errors"] and not bad[NEXT]["heists"] and not bad[NEXT]["tasks"], bad)

rec = {"top3": [], "tasks": []}
r = WD.apply_draft(rec, NEXT, WD.parse(NOTE)[NEXT], "chief", OKRS, THIS, "2026-11-20T08:00:00Z")
check("apply: the COS's draft is stored in .draft", r["ok"] and len(rec["draft"]["top3"]) == 2 and len(rec["draft"]["tasks"]) == 2, (r, rec))
check("apply: the live week is untouched (nothing planned / woken)", rec["top3"] == [] and rec["tasks"] == [], rec)
check("apply: tasks carry an id and the COS as author", all(t.get("id") and "chief" in t["created_by"] for t in rec["draft"]["tasks"]), rec["draft"]["tasks"])
r = WD.apply_draft({"top3": [], "tasks": []}, NEXT, WD.parse(NOTE)[NEXT], "rosie", OKRS, THIS, "x")
check("apply: only the COS drafts the week", not r["ok"], r)
r = WD.apply_draft({"top3": [], "tasks": []}, THIS, WD.parse(NOTE.replace(NEXT, THIS))[THIS], "chief", OKRS, THIS, "x")
check("apply: never this week (only a coming week)", not r["ok"], r)
r = WD.apply_draft({"top3": [], "tasks": []}, NEXT, WD.parse(NOTE.replace("okr=Launch Vivian", "okr=Something else"))[NEXT], "chief", OKRS, THIS, "x")
check("apply: an OKR that is not on the Goals page is refused", not r["ok"] and "OKR" in r["why"], r)
acc = {"top3": [{"text": "Mine", "okr": OKRS[0], "kpi": "manual", "accepted": {"by": "Vincent", "at": "x"}}], "tasks": []}
r = WD.apply_draft(acc, NEXT, WD.parse(NOTE)[NEXT], "chief", OKRS, THIS, "x")
check("apply: a week Vincent already accepted is never overwritten", not r["ok"] and "draft" not in acc, (r, acc))
again = WD.parse("WEEK_DRAFT 2026-11-23 | Only one | okr=Launch Vivian | kpi=manual | target=1 | owner=Vincent")[NEXT]
WD.apply_draft(rec, NEXT, again, "chief", OKRS, THIS, "y")
check("apply: a new draft replaces the old draft", [h["text"] for h in rec["draft"]["top3"]] == ["Only one"] and rec["draft"]["tasks"] == [], rec["draft"])

nw = WW.next_week(rec, None)
check("War Map: next week shows the COS draft", nw["draft"] is True and nw["by"] == "chief" and nw["items"][0]["text"] == "Only one", nw)
check("War Map: no draft -> 'no COS draft yet'", WW.next_week({"top3": [], "tasks": []}, None)["text"] == "no COS draft yet")

rec = {"top3": [], "tasks": []}
WD.apply_draft(rec, NEXT, WD.parse(NOTE)[NEXT], "chief", OKRS, THIS, "x")
r = WD.accept_draft(rec, "Vincent", "2026-11-23T01:00:00Z")
check("accept: heists move in, accepted by Vincent", r["ok"] and len(rec["top3"]) == 2 and all(h["accepted"]["by"] == "Vincent" for h in rec["top3"]), rec)
check("accept: tasks move in under their heist", [t["obj"] for t in rec["tasks"]] == [1, 0] and "draft" not in rec, rec)
rec = {"top3": [{"text": "Own", "okr": OKRS[0], "kpi": "manual"}], "tasks": [{"id": "a1", "obj": 0, "text": "own task"}]}
rec["draft"] = {"by": "chief", "top3": [{"text": "D1", "okr": OKRS[1], "kpi": "manual"}, {"text": "D2", "okr": OKRS[1], "kpi": "manual"},
                                       {"text": "D3", "okr": OKRS[1], "kpi": "manual"}], "tasks": [{"id": "b1", "obj": 2, "text": "t for D3"}]}
WD.accept_draft(rec, "Vincent", "x")
check("accept: max 3 heists; a task of a heist that did not fit is dropped", [h["text"] for h in rec["top3"]] == ["Own", "D1", "D2"]
      and [t["id"] for t in rec["tasks"]] == ["a1"], rec)

print("FAILS:", fails)
sys.exit(1 if fails else 0)
