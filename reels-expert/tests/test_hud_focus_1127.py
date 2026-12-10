"""hud_focus (Vincent Nov 27: "how do CEO not miss task" -> plan docs/superpowers/plans/2026-11-27-ceo-never-miss.md; "dont forget to
update COO stuff as well"). What each person must see on the HUD: blockers (with days), their 3 (COS / Rosie picks), the week status.
Rides the planner feed as steps (Self passes planner steps through; no Self release). Usage: python tests/test_hud_focus_1127.py"""
import json, os, sys, tempfile
from datetime import date, datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hf-"))
os.environ["HUD_FOCUS_STATE"] = str(TMP / "hud_focus.json")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import hud_focus as HF  # noqa: E402
except ImportError as exc:
    print("FAIL F0 core/hud_focus.py exists", repr(exc)); sys.exit(1)

BREACH = "Removes the breach: the numbers cannot be trusted (newest read 15 days old)"
TIGHT = "Removes the tightest step (Too few Reels started)"


def day(v_slots, e_slots, v_subj, e_subj):
    def p(slots, subj):
        return {"slots": {str(i + 1): s for i, s in enumerate(slots)},
                "auto": {"proposed": [{"text": s["text"], "why": s["why"], "subjects": sj} for s, sj in zip(slots, subj)]}}
    return {"Vincent": p(v_slots, v_subj), "Elle": p(e_slots, e_subj)}


VR = {"id": "a", "text": "Get the reads back with Elle: no test can be judged", "why": BREACH, "src": "auto"}
VS = {"id": "b", "text": "Add creators on Sourcing: approve good source Reels", "why": TIGHT, "src": "auto"}
ER = {"id": "c", "text": "Get the Pixel reads back today: phone online", "why": BREACH, "src": "auto"}
DAYS = {d: day([VR, VS], [ER], [["reads"], ["sourcing"]], [["reads"]]) for d in ("2026-11-25", "2026-11-26", "2026-11-27")}
DAYS["2026-11-24"] = day([VS], [], [["sourcing"]], [])   # the reads breach started on the 25th
HF.MITS_HOOK = lambda: DAYS
HF.WEEKS_HOOK = lambda: {"2026-11-16": {"tasks": [{"id": "549c207a", "text": "Add APIFY_TOKEN to the reels-expert .env", "owner": "Vincent", "done": False}]},
                         "2026-11-23": {"top3": [], "tasks": []}}
HF.TAGS_HOOK = lambda: {"apify": {"title": "Apify token", "owner": "Vincent", "minutes": 15, "since": "2026-11-16",
                                  "blocks": "supply refill + profile picks wait", "clear_env": "APIFY_TOKEN"}}
HF.ENV_HOOK = lambda: {"OPENAI_API_KEY"}
TODAY = date(2026, 11, 27)

v = HF.build("Vincent", TODAY)
blk = {b["key"]: b for b in v["blocking"]}
check("F1 a tagged blocker shows with days since it started (Apify: Nov 16 -> 11)", blk.get("apify", {}).get("days") == 11, v["blocking"])
check("F2 a breach pick is a blocker; days = the longer of its run on the list (3) and the age the pick itself states (15 days old)", blk.get("reads", {}).get("days") == 15, v["blocking"])
check("F3 on Vincent's HUD the reads blocker is Elle's to do (she has the same pick)", blk.get("reads", {}).get("owner") == "Elle", blk.get("reads"))
check("F4 a tightest-step pick is NOT a blocker (only breaches and tags)", "sourcing" not in blk, list(blk))
check("F5 longest-blocking first", [b["key"] for b in v["blocking"]] == ["reads", "apify"], [b["key"] for b in v["blocking"]])
# ap1129 OWNER1 (owner Nov 29: the phone-read job shows once): slot 1 is the same job as the reads blocker, so it is not repeated
check("F6 his 3: the COS picks in slot order minus the blocker's own job, then no week plan", [m.get("text") or m.get("empty") for m in v["mine"]] == [VS["text"], "No week plan"]
      and [m["slot"] for m in v["mine"]] == [2, 3], v["mine"])
check("F7 week: this week has no plan", v["week"]["planned"] is False, v["week"])
e = HF.build("Elle", TODAY)
eb = {b["key"]: b for b in e["blocking"]}
check("F8 COO: Elle sees her own reads blocker as hers; never Vincent's Apify tag", eb.get("reads", {}).get("owner") == "You" and "apify" not in eb, e["blocking"])
check("F9 COO: her 3 = Rosie's picks minus the job her blocker already shows (ap1129 OWNER1)", e["mine"] == [], e["mine"])
HF.ENV_HOOK = lambda: {"APIFY_TOKEN"}
check("F10 the Apify blocker clears by itself once the key is in .env (value never read); clearedx-1128: crossed out today, not open", "apify" not in {b["key"] for b in HF.build("Vincent", TODAY)["blocking"] if not b.get("done")})
HF.ENV_HOOK = lambda: set()
st = HF.steps("Vincent", TODAY)
ids = [s["id"] for s in st]
check("F11 feed steps: blockers, then the 3, then the week, all with planner-safe ids", ids[:2] == ["fblk-reads", "fblk-apify"] and "fmit-2" in ids and "fmit-1" not in ids and ids[-1] == "fweek-none"
      and all(len(i) <= 80 and all(c.isalnum() or c in "_:.-" for c in i) for i in ids), ids)
check("F12 a blocker step carries its days as time '15d' (the HUD reads it)", st[0]["time"] == "15d" and st[0]["part"] == "am", st[0])
HF.tick("Vincent", "fmit-2", True, TODAY)
check("F13 a tick marks that step done", [s for s in HF.steps("Vincent", TODAY) if s["id"] == "fmit-2"][0]["done"] is True
      and not [s for s in HF.steps("Vincent", TODAY) if s["id"] == "fmit-1"], HF.steps("Vincent", TODAY))
try:
    HF.tick("Vincent", "fzzz-1", True, TODAY); bad = False
except ValueError:
    bad = True
check("F14 only focus ids are ours; an unknown one is refused", HF.is_focus("fblk-apify") and HF.is_focus("fmit-2") and not HF.is_focus("sop:am-wake") and bad)
HF.tick("Vincent", "fblk-apify", True, TODAY)
HF.sweep_cleared(TODAY)   # clearedx-1128: the 5-minute sweep records the clear day
check("F15 ticking a blocker clears it (it stays cleared the next day)", "apify" not in {b["key"] for b in HF.build("Vincent", date(2026, 11, 28))["blocking"]})
# chase: one card per blocker per day, to COS (Vincent) / Rosie (Elle)
sent = []
HF.SEND_HOOK = lambda person, key, title, text: sent.append((person, key))
HF.CHASE_ON_HOOK = lambda: True
HF.chase(TODAY); HF.chase(TODAY)
check("F16 day-1 chase: the doer gets ONE card a day (Elle for the readings; Vincent is not chased for her task; a second run sends nothing)",
      sent == [("Elle", "blk-Elle-reads-2026-11-27")], sent)
sent.clear(); HF.CHASE_ON_HOOK = lambda: False; HF.chase(date(2026, 11, 28))
check("F17 chase is off until the rule is live (Monday window)", sent == [], sent)
# no-week-plan alarm (Saturday) + weekly review slot (Friday 17:00)
alarms, items = [], []
HF.SEND_HOOK = lambda person, key, title, text: alarms.append(key)
HF.ADD_ITEM_HOOK = lambda person, d, title, at: items.append((person, d.isoformat(), title, at))
HF.daily(date(2026, 11, 28))   # Saturday, next week (Nov 30) has nothing
HF.daily(date(2026, 11, 28))
check("F18 Saturday with no plan for next week -> ONE COS card", alarms == ["noweek-2026-11-30"], alarms)
HF.daily(date(2026, 11, 27))   # Friday
HF.daily(date(2026, 11, 27))
check("F19 Friday -> the weekly review sits on Vincent's day at 17:00, once", items == [("Vincent", "2026-11-27", "Weekly review: plan next week + Accept", "17:00")], items)
HF.CHASE_ON_HOOK = lambda: False
m1 = [s for s in HF.steps("Vincent", TODAY) if s["id"] == "fmit-2"][0]
check("F20 a 3-box title is the short action (before ':' / '('), the full line rides in how", m1["title"] == "Add creators on Sourcing" and "approve good source" in m1["how"], m1)
# nudge-1127 (Vincent's list, "finish all"): an Elle-owned blocker on his HUD has a Nudge; one Rosie message to Elle a day
sent2 = []
HF.SEND_HOOK = lambda person, key, title, text: sent2.append((person, key))
HF.CHASE_ON_HOOK = lambda: False
vs = HF.steps("Vincent", TODAY)
nud = [s for s in vs if s["id"] == "fnudge-reads"]
check("F21 Vincent's feed has a nudge step for Elle's readings blocker (none for his own)", len(nud) == 1 and not any(s["id"] == "fnudge-apify" for s in vs), [s["id"] for s in vs])
HF.tick("Vincent", "fnudge-reads", True, TODAY)
HF.tick("Vincent", "fnudge-reads", True, TODAY)
check("F22 Nudge sends Elle ONE message today (a second press sends nothing) and the step shows done",
      sent2 == [("Elle", "nudge-reads-2026-11-27")] and [s for s in HF.steps("Vincent", TODAY) if s["id"] == "fnudge-reads"][0]["done"] is True, sent2)
check("F23 Elle's own feed has no nudge steps", not any(s["id"].startswith("fnudge-") for s in HF.steps("Elle", TODAY)))
# habitmiss-1127 (Vincent: "what happen if we miss it" -> weekly slides once, COS line after 3 misses in a row)
from datetime import timedelta as _td
H_ALL = {"id": "w", "title": "wind down", "days": list(range(7)), "start": "19:30", "minutes": 30, "self": "m-wind"}
H_SUN = {"id": "m", "title": "Meal Preps", "days": [6], "start": "10:00", "minutes": 60, "self": "m-prep"}
fri = date(2026, 11, 27)
check("F24 three scheduled days missed in a row (up to yesterday) = streak 3", HF.miss_streak(H_ALL, {"2026-11-23"}, fri) == 3 and
      HF.miss_streak(H_ALL, {"2026-11-25"}, fri) == 1, (HF.miss_streak(H_ALL, {"2026-11-23"}, fri), HF.miss_streak(H_ALL, {"2026-11-25"}, fri)))
mon = date(2026, 11, 30)
check("F25 a weekly habit missed yesterday slides to today once; logged or not weekly = no slide",
      HF.slide_today(H_SUN, set(), mon) and not HF.slide_today(H_SUN, {"2026-11-29"}, mon) and not HF.slide_today(H_ALL, set(), mon)
      and not HF.slide_today(H_SUN, set(), date(2026, 12, 1)))
sent3, moved3 = [], []
HF.SEND_HOOK = lambda person, key, title, text: sent3.append(key)
HF.HABITS_HOOK = lambda person: ([H_ALL, H_SUN], {"m-wind": set(), "m-prep": set()}) if person == "Vincent" else ([], {})
HF.MOVE_HOOK = lambda person, ds, key, s, e: moved3.append((person, ds, key, s, e))
_st = HF._store(); _st.setdefault("habit_since", {})["Vincent:w"] = "2026-11-20"; HF._write(HF.STORE, _st)   # on the calendar since a week ago
HF.habit_rules(mon); HF.habit_rules(mon)
check("F26 nightly: ONE COS line for the 3-day miss, and Meal Preps slides to Monday 10:00 once",
      sum(1 for k in sent3 if k.startswith("hmiss-Vincent-w")) == 1 and moved3 == [("Vincent", "2026-11-30", "habit:m", "10:00", "11:00")], (sent3, moved3))
check("F27 misses only count from the day the habit went on the calendar (no alarm for old history)",
      HF.miss_streak(H_ALL, set(), fri, since=date(2026, 11, 26)) == 1 and HF.miss_streak(H_ALL, set(), fri, since=fri) == 0)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
