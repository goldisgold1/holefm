"""upbank-1125 Task 0.5: the weekly "add 20 creators" task for Vincent, always shown until 20 are in, one text in every place.
 W1 Monday, new clusters exist, a supply block present -> Vincent's candidates still contain "Add 20 new creators"
 W2 the text shows progress "7 of 20 added this week"
 W3 Wednesday with 7 of 20 -> still shown
 W4 20 of 20 -> gone
 W5 Elle's list has no add-creators task (switch elle_suggests off, the default; on -> she gets "Suggest creators", never "Add")
 W6 the day planner block is on Monday (not Tuesday) and says 20; the day shape weekly task too
 W7 switch off (R-ADD-SOURCES not live): the old tasks run unchanged (Monday ~10 only with no new cluster, Tuesday 5-10 block, Elle ~5)
Counts come from the one creator list, state/sourcing.json (creator_life.week_intake: Vincent's adds, or the COS on his quoted words).
Usage: python tests/test_weekly_creators_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="wc-"))
os.environ["DAILY_MITS_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import daily_mits as DM  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


DM.INPUT = TMP
MON = date(2026, 11, 30)            # a Monday
WED = MON + timedelta(days=2)
DM._tightest = lambda: {}
DM._instruments = lambda: {}
DM._decisions = lambda person: []
DM._no_new_clusters = lambda: False          # new clusters exist (the old condition hid the task)
DM._source_short = lambda: {"rows": [{"cluster": "C2", "fresh": 4, "need_week": 14, "level": "short"}], "headline": "short"}


def adds(n, by="Vincent", at=None):
    """Task 1.2: the count comes from the one creator list (state/sourcing.json rows, creator_life.week_intake)."""
    at = at or datetime(2026, 11, 30, 3, tzinfo=timezone.utc)
    hs = {f"h{i}": {"handle": f"h{i}", "added_by": by, "added_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "new"} for i in range(n)}
    (TMP / "sourcing.json").write_text(json.dumps({"handles": hs, "reels": {}, "sends": {}}))
    (TMP / "source_adds.json").write_text(json.dumps({"adds": []}))


def texts(person, day):
    return [c["text"] for c in DM.candidates(person, day.isoformat())]


def has_add(ts):
    return [t for t in ts if "Add 20 new creators" in t]


(TMP / "upstream.json").write_text(json.dumps({"switches": {"weekly_creators": True}}))   # on: R-ADD-SOURCES not live yet
import upstream_switches as US  # noqa: E402
US.forget()
adds(0)
t = texts("Vincent", MON)
check("W1 Monday with new clusters + supply block: Vincent still gets 'Add 20 new creators'", bool(has_add(t)), t)
adds(7)
t = has_add(texts("Vincent", MON))
check("W2 the text shows '7 of 20 added this week'", bool(t) and "7 of 20 added this week" in t[0], t)
t = has_add(texts("Vincent", WED))
check("W3 Wednesday with 7 of 20: still shown", bool(t), t)
adds(20)
check("W4 20 of 20: gone", not has_add(texts("Vincent", WED)), texts("Vincent", WED))
adds(7, at=datetime(2026, 11, 29, 16, 30, tzinfo=timezone.utc))   # Sunday 16:30 UTC = Sunday 23:30 ICT: last week
t = has_add(texts("Vincent", MON))
check("W2b an add on Sunday 23:30 ICT counts for last week (0 of 20 this week)", bool(t) and "0 of 20" in t[0], t)
adds(7, at=datetime(2026, 11, 29, 17, 30, tzinfo=timezone.utc))   # Monday 00:30 ICT: this week
t = has_add(texts("Vincent", MON))
check("W2c an add on Monday 00:30 ICT counts for this week", bool(t) and "7 of 20" in t[0], t)
adds(5, by="Elle")
t = has_add(texts("Vincent", MON))
check("W2d Elle's direct adds count toward the week's 20", bool(t) and "5 of 20" in t[0], t)
adds(0)
e = texts("Elle", MON)
check("W5 Elle's list has no add-creators task", not [x for x in e if "add" in x.lower() and "creator" in x.lower()], e)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"weekly_creators": True, "elle_suggests": True}}))
US.forget()
e = texts("Elle", MON)
check("W5b with elle_suggests on she gets 'Suggest creators' (Vincent approves), never 'Add'",
      any("Suggest" in x and "creator" in x for x in e) and not [x for x in e if "add" in x.lower() and "creator" in x.lower()], e)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"weekly_creators": True}}))
US.forget()

import day_shape as DS  # noqa: E402
wt = DS.weekly_tasks("Vincent", MON, 7)
cr = [x for x in wt if (x.get("src") or {}).get("id") == "w-creators"]
check("W6 day shape: the creators task is on Monday and says 20", len(cr) == 1 and cr[0]["day"] == MON.isoformat() and "20" in cr[0]["title"], cr)
import day_planner as DP  # noqa: E402
try:
    bl = DP.blocks_for("Vincent", MON, datetime(2026, 11, 30, 2, tzinfo=timezone.utc), {})
except Exception as exc:  # noqa: BLE001
    bl = [{"error": repr(exc)}]
cb = [b for b in bl if b.get("id") == "w-creators"]
check("W6 day planner: Monday has the creators block and it says 20", len(cb) == 1 and "20" in cb[0].get("title", ""), [b.get("title") for b in bl])
try:
    tue = DP.blocks_for("Vincent", MON + timedelta(days=1), datetime(2026, 12, 1, 2, tzinfo=timezone.utc), {})
except Exception as exc:  # noqa: BLE001
    tue = [{"error": repr(exc)}]
check("W6 day planner: Tuesday no longer has it", not [b for b in tue if b.get("id") == "w-creators"], [b.get("title") for b in tue])

# ---- W7: switch off -> the old behaviour until the rule goes live
(TMP / "upstream.json").write_text(json.dumps({"switches": {"weekly_creators": False}}))
US.forget()
adds(0)
check("W7 switch off: no 'Add 20' task (old rule: Mondays, only with no new cluster)", not has_add(texts("Vincent", MON)), texts("Vincent", MON))
DM._no_new_clusters = lambda: True
DM._source_short = lambda: {}
t = texts("Vincent", MON)
check("W7 switch off: the old Monday ~10 handles task is back", any("~10 new handles" in x for x in t), t)
e = texts("Elle", MON)
check("W7 switch off: the old Elle ~5 handles task is back", any("~5" in x for x in e), e)
wt = DS.weekly_tasks("Vincent", MON, 7)
cr = [x for x in wt if (x.get("src") or {}).get("id") == "w-creators"]
check("W7 switch off: day shape keeps the Tuesday 5-10 task", len(cr) == 1 and cr[0]["day"] == (MON + timedelta(days=1)).isoformat(), cr)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
