"""Vincent Nov 19 "yes" (Doctor upgrades): 1 every red cockpit lamp is a cause with an owner; 2 a loop with no fresh data is a cause
(Charlie's six-point list: no data log = no loop); 3 every cause has first_seen, a due time by owner kind and a level (1 on time,
2 overdue -> a COS card, 3 a day past due -> pinned on Vincent's HUD); 4 the gold number (Reels posted today vs plan)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as DR  # noqa: E402
import game_events as GE  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
lamps = [{"key": "pixel_reads", "name": "Pixel", "status": "red", "face": "routine OFF; newest read 7 days old"},
         {"key": "views", "name": "Views", "status": "green", "face": "ok"},
         {"key": "provider_blocks", "name": "Generators", "status": "red", "face": "credits blocked"}]
lc = DR.lamp_causes(lamps)
check("only red lamps become causes", [c["id"] for c in lc] == ["lamp_pixel_reads", "lamp_provider_blocks"])
check("pixel lamp is Elle's, at the profile-visit station", lc[0]["owner"] == "Elle" and lc[0]["station"] == "pvr" and "7 days old" in lc[0]["label"])
check("generators lamp is the producer's", lc[1]["owner"] == "producer")

ages = {"positioning": 170.0, "content": 3.0, "money": None, "sources": 50.0}
loops = DR.loop_causes(ages)
ids = {c["id"]: c for c in loops}
check("stale positioning loop (no Pixel read in 170 h) is a cause for Elle", ids["loop_positioning"]["owner"] == "Elle" and ids["loop_positioning"]["oldest_h"] == 170)
check("fresh content loop is not a cause", "loop_content" not in ids)
check("a loop that cannot be read is a cause for code", ids["loop_money"]["owner"] == "code")
check("sources stale after 48 h -> analyst", ids["loop_sources"]["owner"] == "analyst")

seen = {}
c1 = {"id": "render_cap", "model": "M1", "owner": "Vincent", "oldest_h": 13, "n": 1, "label": "x", "station": "made", "fix": "raise or keep"}
DR.stamp_due([c1], seen, NOW)
check("first seen = now minus its age; human due 24 h after first seen", c1["first_seen"] == (NOW - timedelta(hours=13)).isoformat() and c1["due_at"] == (NOW + timedelta(hours=11)).isoformat())
check("on time = level 1", c1["level"] == 1 and c1["overdue"] is False)
later = NOW + timedelta(hours=20)
c2 = dict(c1); DR.stamp_due([c2], seen, later)
check("same cause later keeps its first seen", c2["first_seen"] == c1["first_seen"])
check("9 h past due = level 2 (overdue)", c2["level"] == 2 and c2["overdue"] is True)
c3 = dict(c1); DR.stamp_due([c3], seen, NOW + timedelta(hours=40))
check("over a day past due = level 3 (pinned)", c3["level"] == 3)
b = {"id": "parked:producer", "model": "M1", "owner": "producer", "oldest_h": 2, "n": 3, "label": "y", "station": "made"}
DR.stamp_due([b], {}, NOW)
check("bots get 12 h", b["due_at"] == (NOW + timedelta(hours=10)).isoformat())

cards = []
fns = {"now": NOW + timedelta(hours=20), "wake": lambda *a: True, "card": lambda owner, title, body, key: cards.append((owner, title)) or True}
DR.route([dict(c2, cleared=False, refs=[], sample="")], {}, {}, fns)
check("level 2 opens one COS card naming the owner", any(o == "chief" and "Overdue" in t and "Vincent" in t for o, t in cards))
v = GE.doctor_view([dict(c3, cleared=False)])
check("HUD view carries due, overdue, level", (v[0]["due_at"], v[0]["overdue"], v[0]["level"]) == (c3["due_at"], True, 3))

g = GE.build_gold(posted_today=4, per_account_day=6, accounts_working=2)
check("gold number = Reels posted today vs 6 x accounts", g == {"label": "Reels posted today", "done": 4, "target": 12})
check("gold unknown when posting cannot be read", GE.build_gold(None, 6, 2)["done"] is None)
sys.exit(1 if fails else 0)
