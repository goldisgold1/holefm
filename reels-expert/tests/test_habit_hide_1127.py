"""Vincent Nov 27: "alot of stuff from the self are outdated since we dont use it anymore" -> "ok do it": the unused Self items are
hidden from the War Map habit picker (nothing deleted, Self untouched); a habit that is on is never hidden. Usage: python tests/test_habit_hide_1127.py"""
import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import week_clock as WC  # noqa: E402

fails = []
mine = [{"id": "h1", "self": "water", "title": "Get Water", "start": "07:00"}]
cands = [{"id": "water", "title": "Get Water", "src": "morning"}, {"id": "score", "title": "Sleep Score", "src": "metric"},
         {"id": "groc", "title": "Groceries", "src": "metric"}]
rows = WC.panel_rows(mine, cands, date(2026, 11, 27), hidden={"score", "water"})
ids = [r["self"] for r in rows]
ok1 = ids == ["water", "groc"]
print(("OK   " if ok1 else "FAIL ") + "H1 hidden items leave the picker; an ON habit stays even if listed hidden", "" if ok1 else ids)
if not ok1:
    fails.append("H1")
rows = WC.panel_rows(mine, cands, date(2026, 11, 27))
ok2 = [r["self"] for r in rows] == ["water", "score", "groc"]
print(("OK   " if ok2 else "FAIL ") + "H2 nothing hidden = the full list as before", "" if ok2 else rows)
if not ok2:
    fails.append("H2")
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
