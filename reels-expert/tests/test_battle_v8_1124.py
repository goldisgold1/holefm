"""battle-v8 (Vincent Nov 24 "build it", mockup battlefield_v8): every test is a step bar; the calls on top use the real test-decide write.
 B1 main posting running 3 of 9: Make 9 ✓, Post 9 ✓, ▲ Maturing 3 of 9, Read, Verdict
 B2 repair test past its end with 1 of 6 posted: Sources ✓, ▲ Make · 4 in work · 1 stuck, Post 1 of 6 late (red), Read, Verdict
 B3 a test with a verdict: every step done, the last says the verdict
 B4 calls: a test past its end and short -> only Stop (fail needs a reason); ready -> Pass / Change it / Stop; running -> no call
 B5 the numbers on a call come from the record's own words (reach 3,509 vs target 3,000)
 B6 a draft model with no accounts gets a lane with its build steps (done, next, still to do)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


s = TV.test_steps("production", {"state": "running", "n": 3, "of": 9}, None, [], "Not yet")
check("B1 names", [x["name"] for x in s] == ["Make 9", "Post 9", "Maturing 3 of 9", "Read", "Verdict"], s)
check("B1 states", [x["state"] for x in s] == ["done", "done", "now", "todo", "todo"], s)
mk = {"Source": 0, "First frame": 0, "Render": 1, "Captions + QA": 1, "Review": 2, "Scheduled": 0, "Posted": 0}
reels = [{"step": "Review", "state": "blocked"}, {"step": "Review", "state": "completed"}, {"step": "Render", "state": "running"}]
s = TV.test_steps("usr_repair", {"state": "short", "n": 1, "of": 6, "day": 15, "wait": 3}, mk, reels, "Not yet")
check("B2 names", [x["name"] for x in s] == ["Sources", "Make · 4 in work · 1 stuck", "Post 1 of 6", "Read", "Verdict"], s)
check("B2 states", [x["state"] for x in s] == ["done", "now", "late", "todo", "todo"], s)
s = TV.test_steps("stage_a", {"state": "ready", "n": 6, "of": 6}, {}, [], "Passed")
check("B3 all done, verdict last", all(x["state"] == "done" for x in s) and s[-1]["name"] == "✓ Passed", s)

row = lambda st, why="": {"handle": "@a", "state": "stage_a", "test": {"id": "camp_1", "cluster": "C1", "stage": "usr_repair", "why": why}, "ready": st}  # noqa: E731
c = TV.test_calls([{"name": "Scarlett", "rows": [row({"state": "short", "n": 1, "of": 6, "day": 15, "wait": 3}, "1 of 6 Reels posted; so far on target: reach 3,509 (target 3,000).")]}])
check("B4 short -> only Stop", len(c) == 1 and [o["outcome"] for o in c[0]["answers"]] == ["fail"] and c[0]["answers"][0]["needs_reason"], c)
check("B4 says it ran past its end", "12 days past its end" in c[0]["question"], c[0]["question"])
check("B5 numbers from the record", c[0]["numbers"] == [{"label": "Reach", "have": "3,509", "target": "3,000", "ok": True}], c[0]["numbers"])
c = TV.test_calls([{"name": "Scarlett", "rows": [row({"state": "ready", "n": 6, "of": 6})]}])
check("B4 ready -> Pass / Change it / Stop", [o["outcome"] for o in c[0]["answers"]] == ["pass", "iterate", "fail"], c)
check("B4 running -> no call", TV.test_calls([{"name": "S", "rows": [row({"state": "running", "n": 3, "of": 9})]}]) == [])
lanes = TV.draft_lanes([{"id": "M2", "name": "Vivian", "status": "draft", "next": "Open the studio: Face & body",
                         "steps": [{"key": "craft", "state": "active", "value": "1 of 6"}]}], [{"model": "M1", "lanes": [{"handle": "@x"}]}])
check("B6 draft lane", len(lanes) == 1 and lanes[0]["name"] == "Vivian" and lanes[0]["build"]["done"] == 1 and lanes[0]["build"]["of"] == 6
      and lanes[0]["build"]["next"] == "Face & body", lanes)
bf = TV.battlefield([{"model": "M1", "name": "Scarlett", "lanes": [{"handle": "@b", "state": "production", "test": {"id": "camp_2", "cluster": "C2", "stage": "stage_a", "verdict": "Not yet"}}]}],
                   lambda tid: {"start": "2026-10-16", "count": {}, "reels": []}, [], lambda tid: {"state": "running", "n": 3, "of": 9})
check("B7 an account in main posting shows main-posting steps", [x["name"] for x in bf["models"][0]["rows"][0]["steps"]][2] == "Maturing 3 of 9", bf["models"][0]["rows"][0]["steps"])
vt = TV.vincent_v4({"money": [], "tests": [], "pos": [], "rules": []}, {"models": [], "calls": [{"test_id": "camp_1"}]}, {"rows": [], "off": 0}, [], {})
tst = next(x for x in vt if x["key"] == "tests")
check("B8 a call makes the section need you", tst["red"] is True and tst["pr"] == "1 need you", tst)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
