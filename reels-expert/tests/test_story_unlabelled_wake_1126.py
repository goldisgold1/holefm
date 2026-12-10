"""upstream-1126 (Vincent Nov 26 "Yes, plan and build"): Story labelling stopped on Nov 13 because nothing ever woke the Story Maker to
label: story_inspo only scrapes, and labels come only through the story_inspo_label tool. 0 of 107 Stories scraped since Nov 19 were
labelled. Rule: while any scraped Story or highlight item has no label, the Story Maker gets ONE story_unlabelled item a day (so it
rides the same wake as story_runway_low and costs no extra wake), with the count in the note. Not held by the Stories hold: reading
sources is not making Stories."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
from datetime import datetime, timezone
import wake_events as WE

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
snap = {"now": NOW, "stories_hold": {"by": "Vincent", "words": "hold"}}
fails = []


def check(name, ok, got=None):
    if not ok:
        fails.append(name)
        print("FAIL", name, got)


WE.STORY_UNLABELLED_HOOK = lambda: 7
rows = WE.det_story_unlabelled(snap)
check("one item when 7 are unlabelled", len(rows) == 1, rows)
r = rows[0] if rows else {}
check("goes to the Story Maker", r.get("bot") == "story_maker" and r.get("event") == "story_unlabelled", r)
check("one key per day (ICT)", r.get("key") == "storylab:2026-11-26", r)
check("note carries the count", "7" in str(r.get("note")), r)
check("not held by the Stories hold", not r.get("held"), r)

WE.STORY_UNLABELLED_HOOK = lambda: 0
check("nothing when all are labelled", WE.det_story_unlabelled(snap) == [])


def boom():
    raise RuntimeError("store unreadable")


WE.STORY_UNLABELLED_HOOK = boom
check("an unreadable store wakes nobody", WE.det_story_unlabelled(snap) == [])

reg = [e for e in WE.REGISTRY if e.get("event") == "story_unlabelled"] if hasattr(WE, "REGISTRY") else \
      [e for e in WE.EVENTS if e.get("event") == "story_unlabelled"]
check("registered for the Story Maker, not urgent", len(reg) == 1 and reg[0]["bot"] == "story_maker" and not reg[0]["urgent"], reg)
check("instruction names the label tool", reg and "story_inspo_label" in reg[0]["instruction"], reg)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
