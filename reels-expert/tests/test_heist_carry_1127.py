"""Heists span weeks on the HUD (Vincent Nov 27). Usage: python tests/test_heist_carry_1127.py"""
import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import game_events as G  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
targets = [{"week": "2026-11-16", "idx": 0, "text": "Clear the C2 backlog", "owner": "Elle"},
           {"week": "2026-11-16", "idx": 1, "text": "Launch Vivian", "owner": "Vincent", "hit": True},
           {"week": "2026-11-23", "idx": 0, "text": "Start Stage A on NC8", "owner": "Vincent"}]
weeks = {"2026-11-16": {"tasks": [{"id": "a", "text": "x", "obj": 0, "done": True}, {"id": "b", "text": "y", "obj": 0, "done": False},
                                  {"id": "c", "text": "z", "obj": 1, "done": True}]},
         "2026-11-23": {"tasks": [{"id": "d", "text": "w", "obj": 0, "done": False}]}}
hs = G.heists_with_carry(targets, weeks, date(2026, 11, 27))
ids = [h["id"] for h in hs]
check("C1 this week's heist + last week's UNFINISHED one; a finished (hit) one is not carried", ids == ["heist:2026-11-23:1", "heist:2026-11-16:1"], ids)
c = hs[1]
check("C2 the carried heist says how many weeks it has run (2) and keeps its own tasks + progress", c.get("carried") == 2 and c["done"] == 1 and c["setups"] == 2, c)
check("C3 every heist has a colour (the same one the calendar uses)", all(h.get("color") for h in hs), [h.get("color") for h in hs])
weeks["2026-11-16"]["tasks"][1]["done"] = True
hs = G.heists_with_carry(targets, weeks, date(2026, 11, 27))
check("C4 a heist whose tasks are all done is not carried", [h["id"] for h in hs] == ["heist:2026-11-23:1"], [h["id"] for h in hs])
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
