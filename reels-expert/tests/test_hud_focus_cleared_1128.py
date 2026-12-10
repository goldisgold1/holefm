"""clearedx-1128 (Vincent Nov 28: "why does task disappeared instead of being cross off on my hud (the apify one)"): a blocker that is
cleared (the server sees its .env key, or Vincent ticks it) stays on today's HUD as done (crossed out) and leaves the next day; the
Week Board task it came from is ticked done once, by the server, when the key is verified. Usage: python3 tests/test_hud_focus_cleared_1128.py"""
import os, sys, tempfile
from datetime import date
from pathlib import Path
TMP = Path(tempfile.mkdtemp(prefix="hfc-"))
os.environ["HUD_FOCUS_STATE"] = str(TMP / "hud_focus.json")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import hud_focus as HF  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
T, T1 = date(2026, 11, 28), date(2026, 11, 29)
KEYS = set()
TICKS = []
HF.MITS_HOOK = lambda: {}
HF.WEEKS_HOOK = lambda: {"2026-11-23": {"top3": [], "tasks": []}}
HF.TAGS_HOOK = lambda: {"apify": {"title": "Apify token", "owner": "Vincent", "minutes": 15, "since": "2026-11-16", "blocks": "supply refill",
                                  "clear_env": "APIFY_TOKEN", "task": {"week": "2026-11-16", "id": "549c207a"}},
                        "other": {"title": "Other thing", "owner": "Vincent", "since": "2026-11-20"}}
HF.ENV_HOOK = lambda: set(KEYS)
HF.TICK_TASK_HOOK = lambda week, tid, why: TICKS.append((week, tid))
def blk(today, key):
    return next((s for s in HF.steps("Vincent", today) if s["id"] == "fblk-" + key), None)
check("X0 an open blocker shows, not done", (blk(T, "apify") or {}).get("done") is False, blk(T, "apify"))
KEYS.add("APIFY_TOKEN")
check("X1 the key appears: the blocker stays today, crossed out (done)", (blk(T, "apify") or {}).get("done") is True, blk(T, "apify"))
HF.sweep_cleared(T)
check("X2 the sweep ticks its Week Board task once", TICKS == [("2026-11-16", "549c207a")], TICKS)
HF.sweep_cleared(T)
check("X3 a second sweep ticks nothing more", TICKS == [("2026-11-16", "549c207a")], TICKS)
check("X4 still crossed out today after the sweep", (blk(T, "apify") or {}).get("done") is True, blk(T, "apify"))
check("X5 the next day it is gone", blk(T1, "apify") is None, blk(T1, "apify"))
HF.tick("Vincent", "fblk-other", True, T)
check("X6 a blocker Vincent ticks today stays crossed out today", (blk(T, "other") or {}).get("done") is True, blk(T, "other"))
check("X7 ...and is gone the next day", blk(T1, "other") is None, blk(T1, "other"))
order = [s["id"] for s in HF.steps("Vincent", T) if s["id"].startswith("fblk-")]
check("X8 done blockers sit after the open ones", order == sorted(order, key=lambda i: (blk(T, i[5:]) or {}).get("done", False)), order)
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
