"""plain-1121 (Vincent Nov 21: "when i look at task idk what it talking about ... it doesnt make sense", mockup plain-tasks-v1,
"Thats good"): a task title is one plain action. Codes, counts, the clock, minutes and "carried N days" never sit in the title:
the count / detail is the block's note, the finish line is its done_means, and the HUD shows them small under the title."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import day_planner as DP  # noqa: E402
import game_events as GE  # noqa: E402
import week_targets as WT  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

STAGEA = [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}]
PROD = [{"id": "C3", "weeks_left": 1.9}]
b = DP.source_block(proposals=13, stage_a=STAGEA, prod_low=PROD)
check("proposals: a plain action", b["title"] == "Answer 13 new cluster proposals")
check("proposals: what is short is the note, not the title", b["info"] == "Short of sources: Stage A NC9 1/14, NC11 0/14; Production C3 1.9 wk left")
check("one proposal is singular", DP.source_block(proposals=1, stage_a=[], prod_low=[])["title"] == "Answer 1 new cluster proposal")
b2 = DP.source_block(proposals=0, stage_a=STAGEA, prod_low=[])
check("no proposals: add creators, plainly", b2["title"] == "Add creators for the clusters short of sources" and b2["info"].startswith("Short of sources: Stage A NC9"))

blk = {"id": "decide", "title": "Answer your Decisions inbox (carried 9 days)", "minutes": 15, "start": "09:00", "end": "09:15",
       "done_means": "HoleBot Decisions has nothing waiting", "info": "18 waiting (18 questions)", "note": "weektask:abc (late)", "link": "https://bot/decisions/"}
check("a card title is the plain title: no clock, no minutes, no carried", DP._card_title(blk) == "Answer your Decisions inbox")
check("the note rides in the card details", "18 waiting (18 questions)" in DP._details(__import__("datetime").date(2026, 11, 21), blk))

pl = GE.build_planner("2026-11-21", {}, [blk, {"id": "x", "title": "Read the Market bot memo", "minutes": 5, "done_means": "the memo is read", "link": ""}], {}, {})
s = pl["steps"][0]
check("HUD step title is plain", s["title"] == "Answer your Decisions inbox")
check("HUD small line: finish line, note, days late", s["how"] == "Done when HoleBot Decisions has nothing waiting · 18 waiting (18 questions) · 9 days late")
check("a block with no note and not late: only the finish line", pl["steps"][1]["how"] == "Done when the memo is read")
check("one day late is singular", GE.build_planner("d", {}, [{"id": "y", "title": "T (carried 1 day)", "done_means": "", "link": ""}], {}, {})["steps"][0]["how"] == "1 day late")

check("a one-off item's own key (its note) never shows", "weektask" not in s["how"] and "weektask" not in DP._details(__import__("datetime").date(2026, 11, 21), blk))
check("a carried mark in the middle of a merged title goes too", DP._card_title({"title": "A (carried 9 days) + B"}) == "A + B"
      and GE.build_planner("d", {}, [{"id": "z", "title": "A (carried 9 days) + B", "done_means": "", "link": ""}], {}, {})["steps"][0]["title"] == "A + B")
check("a week task has no 'Week task:' label in its title", WT._day_title({"text": "Add 5 new handles on Sourcing"}) == "Add 5 new handles on Sourcing")

src = (ROOT / "core" / "day_planner.py").read_text(encoding="utf-8")
for old in ('"Decide: ', '"Source: ', '"Study: ', '"Ops with Rosie: ', '"Approvals: ', '"Training ground: ', '"Quality check: ', 'f"Handle cleanup (',
            '"Check-in: tick today', '"Backup: Review is', '"Unblock: ', '(system {c.get', '(cluster bank)"', "} min)\"[:200]"):
    check(f"old wording gone: {old}", old not in src)
sys.exit(1 if fails else 0)
