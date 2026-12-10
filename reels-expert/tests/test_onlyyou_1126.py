"""onlyyou-1126 (mockup birdseye-v11): the live "Only you" strip gets the NON-decision owner tasks, each from live state, each
gone by itself when its state clears. Vincent only.
 OY1 broken state -> one plain line each: Apify token missing, Gemini top-up (labels out of credit), paid tools blocked by credit,
     no burner can sign in, Insights phone offline, rule changes waiting for Monday; labels behind + creators to label mirrored in
 OY2 the same inputs fixed -> no line at all (nothing hardcoded)
 OY3 labels stuck for another cause -> no top-up line; the labels call keeps the live cause words ("video download blocked by
     Instagram"); Apify switched off on purpose -> no line
 OY4 placement: owner tasks sit on "you" and count there; the labels / creators-to-label calls stay on Labels (counted there)
     and are mirrored in the strip (not counted twice)
 OY5 wording: one plain line, no codes, never the word Pixel, no "hold"
 OY6 Elle never gets it (live() None)
 OY7 a tracker read older than 6 h says how old it is
Usage: python tests/test_onlyyou_1126.py [core_dir]
"""
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:700]}"))
    if not ok:
        fails.append(name)


import node_calls as NC  # noqa: E402

if not hasattr(NC, "owner_tasks"):
    check("OY0 node_calls.owner_tasks exists", False, dir(NC))
    print(f"{len(fails)} FAIL")
    sys.exit(1)

NOW = datetime(2026, 11, 26, 2, 0, tzinfo=timezone.utc)
FRESH = "2026-11-26T01:05:58+00:00"
BAD = {
    "tracker": {"generated_at": FRESH, "boxes": {
        "provider_blocks": {"status": "red", "face": "3 jobs blocked by credit in 24 h (WaveSpeed)"},
        "scraper": {"status": "yellow", "face": "46 of 48 creators scraped in 72 h (96%); burners ready 0 of 2; 5 dead handle(s)"},
        "pixel_reads": {"status": "red", "face": "routine OFF; newest read 14 days old; Vincent's PC push 4 min ago"}}},
    "health": [{"key": "labels", "state": "red", "value": 444, "why": "444 Reels of the last 7 days wait for labels; failing: Gemini credits or quota (labels are a payment, Vincent's) 400"}],
    "apify": {"on": False, "why": "no APIFY_TOKEN on the server yet"},
    "pending": [{"rule": "R-A", "apply_at": "2026-11-29T23:00:00Z"}] * 17,
}
GOOD = {
    "tracker": {"generated_at": FRESH, "boxes": {
        "provider_blocks": {"status": "green", "face": "no job blocked by credit in 24 h"},
        "scraper": {"status": "green", "face": "46 of 48 creators scraped in 72 h (96%); burners ready 1 of 1"},
        "pixel_reads": {"status": "green", "face": "newest read 2 h old"}}},
    "health": [{"key": "labels", "state": "green", "value": 0, "why": "0 Reels wait"}],
    "apify": {"on": True, "why": ""},
    "pending": [],
}


def run(s, now=NOW):
    return NC.owner_tasks(s["tracker"], s["health"], s["apify"], s["pending"], now)


bad = run(BAD)
ids = [t["id"] for t in bad]
check("OY1 broken state -> apify, gemini top-up, paid tools, burners, phone, rules",
      ids == ["owner:apify", "owner:gemini", "owner:credits", "owner:burners", "owner:phone", "owner:rules"], ids)
T = {t["id"]: t for t in bad}
check("OY1 Apify: add the token on the server", "Apify token" in T["owner:apify"]["title"], T["owner:apify"])
check("OY1 Gemini: top up, with the live count waiting", T["owner:gemini"]["title"].startswith("Top up Gemini") and "444" in T["owner:gemini"]["sub"], T["owner:gemini"])
check("OY1 paid tools: the tracker's own words", "blocked by credit" in T["owner:credits"]["sub"], T["owner:credits"])
check("OY1 burners: 0 of 2 can work", "0 of 2" in T["owner:burners"]["sub"], T["owner:burners"])
check("OY1 phone: offline + how old the newest read is", "Insights phone" in T["owner:phone"]["title"] and "14 days" in T["owner:phone"]["sub"], T["owner:phone"])
check("OY1 rules: 17 changes, bind Monday 06:00", T["owner:rules"]["title"].startswith("17 rule changes") and "Mon 06:00" in T["owner:rules"]["sub"], T["owner:rules"])
check("OY2 fixed state -> no line at all", run(GOOD) == [], run(GOOD))

mixed = dict(GOOD, health=[{"key": "labels", "state": "yellow", "value": 10, "why": "10 Reels of the last 7 days wait for labels; failing: video download blocked by Instagram 9"}],
             apify={"on": False, "why": "switched off (trend_settings apify_on)"})
check("OY3 labels stuck on Instagram downloads -> no top-up line; Apify off on purpose -> no line", run(mixed) == [], run(mixed))

MODELS = [{"id": "M1", "name": "Scarlett", "status": "live", "road": [{"key": "main_posting", "here": True}]}]
GOLD = [{"handle": "@a", "gold": "x", "read": "y", "state": "open"}]
pl = NC.place([], MODELS, [], mixed["health"], GOLD, [], {}, owner=bad)
you = [i for i in pl["items"] if i["where"] == "you"]
check("OY4 owner tasks sit on 'you', red, counted there", [i["id"] for i in you] == ids and all(i["kind"] == "owner" and i["tone"] == "red" for i in you)
      and pl["count"].get("you") == len(ids), (you, pl["count"]))
lab = [i for i in pl["items"] if i["where"] == "machine:labels"]
check("OY4 labels behind + creators to label stay on Labels (counted there), mirrored in the strip",
      sorted(i["kind"] for i in lab) == ["gold", "labels"] and all("you" in i["also"] for i in lab) and pl["count"].get("machine:labels") == 2, lab)
check("OY3 the labels call keeps the live cause words", "video download blocked by Instagram" in next(i for i in lab if i["kind"] == "labels")["src"]["why"], lab)
pl0 = NC.place([], MODELS, [], GOOD["health"], [], [], {}, owner=run(GOOD))
check("OY2 fixed state -> the strip has nothing", pl0["total"] == 0 and not pl0["count"].get("you"), pl0)

CODES = re.compile(r"\b(camp_\d+|wp_[0-9a-f]+|N?C\d{1,2}|EC\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|FB\d)\b")
txt = " ".join(t["title"] + " " + t["sub"] for t in bad)
check("OY5 plain words: no codes, never Pixel, no hold", not CODES.search(txt) and "Pixel" not in txt and "hold" not in txt.lower(), txt)
check("OY5 one line each (title under 60 chars, sub under 90)", all(len(t["title"]) <= 60 and len(t["sub"]) <= 90 for t in bad), [(len(t["title"]), len(t["sub"])) for t in bad])
check("OY6 Elle never gets it", NC.live(MODELS, "Elle") is None)

old = dict(BAD, tracker=dict(BAD["tracker"], generated_at="2026-11-25T12:00:00+00:00"))
o = {t["id"]: t for t in run(old)}
check("OY7 an old tracker read says its age on the lines it feeds", "checked 14 h ago" in o["owner:phone"]["sub"] and "checked" not in o["owner:apify"]["sub"], o)

print(f"{len(fails)} FAIL" if fails else "ALL OK")
sys.exit(1 if fails else 0)
