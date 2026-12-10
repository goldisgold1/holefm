"""calfeed-1128 (Vincent Nov 28: "GWD aint working", "why is COO calendar glitch out and cant be interactible"): the calendar never waits
more than ~2 s on the plan feed (a starved operating-state build held every calendar request 90 s+). Slow feed -> the saved Test read
dates are used; healthy feed -> the feed is used; one slow fetch at a time. Usage: python3 tests/test_cal_feed_timeout_1128.py"""
import os, sys, time, types, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import calendar_board as CB  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
ROW = {"source": "test", "test_id": "camp_x", "decide_at": "2026-11-29T10:00:00+07:00", "status": "running"}
calls = {"n": 0}
def slow_feed():
    calls["n"] += 1; time.sleep(6); return {"built_at": "x", "items": [ROW]}
def fast_feed():
    return {"built_at": "x", "items": [ROW]}
sys.modules["plan_feed"] = types.SimpleNamespace(feed=slow_feed)
t = time.time(); r = CB._feed_reads(); dt = time.time() - t
check("F1 a slow plan feed never holds the calendar more than ~2.5 s", dt < 2.5, round(dt, 2))
check("F2 a slow feed gives None (the calendar then uses its saved read dates)", r is None, r)
t = time.time(); CB._feed_reads(); CB._feed_reads()
check("F3 while one slow fetch runs, more calls do not start more fetches", calls["n"] == 1, calls["n"])
sys.modules["plan_feed"] = types.SimpleNamespace(feed=fast_feed)
time.sleep(6.2)   # the slow one finishes in the background
r = CB._feed_reads()
check("F4 a healthy feed is used as before", bool(r) and r["rows"] and r["rows"][0]["test_id"] == "camp_x", r)
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
