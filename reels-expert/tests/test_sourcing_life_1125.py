"""upbank-1125 Task 1.2: Sourcing uses the life rules and the niche tag (temp SOURCING_STATE_DIR, SCRAPE_HOOK; no burner, no live file).
 N1 an add without a niche is stored as niche "not_sure"; a banned word as niche is refused
 N1b tick never scrapes more creators in a day than creator_life.day_cap, and a burner block lowers the next day's cap
 N1c a low-yield creator is listed for Vincent ("proposed to drop"), never dropped by the machine
 N2 the row stores niche, niche_by, niche_at
 N3 due_handles skips a dropped creator and returns a quiet one only after 336 h
 N4 "profile not found" increments not_found_runs, a good scrape resets it
 N5 switch elle_suggests on: Elle's add is stored as suggested, not due until Vincent confirms (creators/confirm, Vincent only);
    switch off: Elle's add goes straight in as today (R-ADD-SOURCES: Vincent or Elle add)
 N6 the CLI add-cos path still works with owner words
 N7 the view carries life + niche per creator and the week's intake
 N8 switches off (R-HANDLE-HEALTH / R-ADD-SOURCES not live): old cadence (every 72 h, no life skip), no daily cap, Elle adds as before
Usage: python tests/test_sourcing_life_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="sl-"))
os.environ["SOURCING_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import sourcing as SO  # noqa: E402
import source_add as SA  # noqa: E402
import creator_life as CL  # noqa: E402
import burner_pool as BP  # noqa: E402
import carousel_sources as CS  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


assert str(SO.STATE) == str(TMP), SO.STATE
SA.LOG = TMP / "source_adds.json"
SA.clusters = lambda: []
BP.any_usable = lambda: True
BP.status = lambda: {"total": 1, "ready": 1}
SO._library = lambda: {}
SO._queue = lambda: {}
SO.clusters = lambda: []
SO._kick = lambda: None
CS.extract = lambda *a, **k: None          # never touch the live carousel store
CS.merge_external = lambda *a, **k: {"stub": True}
NOW = datetime(2026, 11, 25, 5, tzinfo=timezone.utc)
iso = lambda d, h=0: (NOW - timedelta(days=d, hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731


def reset(handles=None, reels=None, scraper=None):
    d = SO._empty()
    d["handles"], d["reels"], d["scraper"] = handles or {}, reels or {}, scraper or {}
    SO._write(d)


import upstream_switches as US  # noqa: E402


def switch(on, **more):
    sw = {"elle_suggests": bool(on), "creator_life": True, "weekly_creators": True}   # on: their rules are not live yet
    sw.update(more)
    (TMP / "upstream.json").write_text(json.dumps({"switches": sw}))
    US.forget()


switch(False)
reset()
r = SO.add_handles("@amy", "Vincent", now=NOW)
row = SO.load()["handles"].get("amy") or {}
check("N1 an add without a niche is accepted as not_sure", row.get("niche") == "not_sure", row)
try:
    SO.add_handles("@bea", "Vincent", now=NOW, niche="korean")
    ok = False
except (SO.Refused, ValueError):
    ok = True
check("N1 a banned word as niche is refused", ok and "bea" not in SO.load()["handles"])
SO.add_handles("@cat", "Vincent", now=NOW, niche="Fitness")
row = SO.load()["handles"].get("cat") or {}
check("N2 the row stores niche, niche_by, niche_at", (row.get("niche"), row.get("niche_by"), bool(row.get("niche_at"))) == ("fitness", "Vincent", True), row)

# ---- N3 due by life
reset(handles={
    "dropped": {"handle": "dropped", "added_at": iso(90), "last_scrape": iso(5), "status": "error", "error": "profile not found", "not_found_runs": 3},
    "quiet1": {"handle": "quiet1", "added_at": iso(200), "last_scrape": iso(0, 100), "status": "ok"},
    "quiet2": {"handle": "quiet2", "added_at": iso(200), "last_scrape": iso(0, 340), "status": "ok"},
    "active": {"handle": "active", "added_at": iso(200), "last_scrape": iso(0, 80), "status": "ok"}},
    reels={"Q1": {"code": "Q1", "creator": "quiet1", "posted_at": iso(40), "x": 1.0}, "Q2": {"code": "Q2", "creator": "quiet2", "posted_at": iso(40), "x": 1.0},
           "A1": {"code": "A1", "creator": "active", "posted_at": iso(2), "x": 4.0}})
due = SO.due_handles(SO.load(), NOW)
check("N3 a dropped creator is never due", "dropped" not in due, due)
check("N3 a quiet creator is due only after 336 h", "quiet1" not in due and "quiet2" in due, due)
check("N3 an active creator with an outlier is due after 72 h", "active" in due, due)

# ---- N4 not found runs
pages = {}
SO.SCRAPE_HOOK = lambda h: pages[h]
GOOD = {"objs": [], "html": ""}
reset(handles={"nf": {"handle": "nf", "added_at": iso(10), "last_scrape": iso(5), "status": "ok"}})
pages["nf"] = {"objs": [], "html": "Sorry, this page isn't available"}
SO.tick(log=lambda *a: None, only_handle="nf", now=NOW, force=True)
SO.tick(log=lambda *a: None, only_handle="nf", now=NOW, force=True)
r1 = SO.load()["handles"]["nf"]
SO.extract = lambda objs, h: {"Z1": {"views": 100, "posted_ts": (NOW - timedelta(days=1)).timestamp()}}
pages["nf"] = GOOD
SO.tick(log=lambda *a: None, only_handle="nf", now=NOW, force=True)
r2 = SO.load()["handles"]["nf"]
check("N4 two 'profile not found' scrapes -> not_found_runs 2", r1.get("not_found_runs") == 2, r1)
check("N4 a good scrape resets it", not r2.get("not_found_runs"), r2)
check("N4b the row carries its life state after a scrape", (r2.get("life") or {}).get("state") in CL.STATES, r2.get("life"))

# ---- N1b day cap
hs = {f"c{i}": {"handle": f"c{i}", "added_at": iso(10), "last_scrape": None, "status": "new"} for i in range(40)}
for h in hs:
    pages[h] = GOOD
reset(handles=hs)
ran = 0
for _ in range(20):
    out = SO.tick(log=lambda *a: None, now=NOW)
    ran += len(out.get("ran") or [])
cap = CL.day_cap(0, False)
check("N1b one day never scrapes more than day_cap creators", ran == cap, (ran, cap))
d = SO.load()
before = SO.scrape_cap(d, NOW + timedelta(days=15))
with SO._locked() as dd:
    SO.note_block(dd, NOW + timedelta(days=15))
after = SO.scrape_cap(SO.load(), NOW + timedelta(days=16))
check("N1b two clean weeks raise the cap; a block lowers the next day's cap", before == CL.day_cap(2, False) and after < before, (before, after))

# ---- N1c low yield proposed, never dropped by the machine
reels = {f"L{i}": {"code": f"L{i}", "creator": "lowy", "posted_at": iso(i % 25), "x": 1.0} for i in range(30)}
reset(handles={"lowy": {"handle": "lowy", "added_at": iso(70), "last_scrape": iso(1), "status": "ok", "reel_count": 30}}, reels=reels)
props = SO.drop_proposals(SO.load(), NOW, library={})
check("N1c a low-yield creator is proposed to drop", [p["handle"] for p in props] == ["lowy"] and "drop" in props[0]["why"], props)
check("N1c ... and not dropped by the machine", (SO.load()["handles"]["lowy"].get("life") or {}).get("state") != "dropped"
      and "lowy" in SO.due_handles(SO.load(), NOW + timedelta(days=8)), SO.load()["handles"]["lowy"].get("life"))

# ---- N5 Elle suggests
reset()
SO.add_handles("@ella1", "Elle", now=NOW)
row = SO.load()["handles"].get("ella1") or {}
check("N5 elle_suggests off: Elle's add goes straight in as today (R-ADD-SOURCES), tagged by Elle",
      row.get("status") == "new" and row.get("added_by") == "Elle" and "ella1" in SO.due_handles(SO.load(), NOW), row)
switch(True)
SO.add_handles("@ella2", "Elle", now=NOW)
row = SO.load()["handles"].get("ella2") or {}
check("N5 switch on: Elle's add is stored as suggested", row.get("status") == "suggested", row)
check("N5 a suggestion is not due", "ella2" not in SO.due_handles(SO.load(), NOW))
body, code = SO.api_post("/api/sourcing/v1/creators/confirm", {"handle": "ella2"}, "Elle")
check("N5 Elle cannot confirm (403)", code == 403, (body, code))
body, code = SO.api_post("/api/sourcing/v1/creators/confirm", {"handle": "ella2"}, "Vincent")
row = SO.load()["handles"].get("ella2") or {}
check("N5 Vincent confirms -> watched and due", code == 200 and row.get("status") == "new" and row.get("confirmed_by") == "Vincent"
      and "ella2" in SO.due_handles(SO.load(), NOW), (body, code, row))
switch(False)

# ---- N6 CLI add-cos
rc = SO.main(["add-cos", "@cosgirl", "--words", "Vincent 25 Nov 10:00 ICT: add her"])
check("N6 add-cos still works with owner words", rc == 0 and "cosgirl" in SO.load()["handles"], rc)

# ---- N7 view
SO._CACHE.clear()
v = SO.view({"days": "0"}, "Vincent", now=NOW)
hrow = next((h for h in v["handles"] if h["handle"] == "cosgirl"), {})
check("N7 view rows carry life and niche", "life" in hrow and hrow.get("niche") == "not_sure", hrow)
check("N7 view carries the week's intake", (v.get("week_intake") or {}).get("target") == 20, v.get("week_intake"))

# ---- N8: switches off -> the old behaviour until the rules go live
switch(False, creator_life=False, weekly_creators=False)
reset(handles={
    "dropped": {"handle": "dropped", "added_at": iso(90), "last_scrape": iso(5), "status": "ok", "not_found_runs": 3},
    "quiet1": {"handle": "quiet1", "added_at": iso(200), "last_scrape": iso(0, 100), "status": "ok"}},
    reels={"Q1": {"code": "Q1", "creator": "quiet1", "posted_at": iso(40), "x": 1.0}})
due = SO.due_handles(SO.load(), NOW)
check("N8 switch off: old cadence (quiet after 100 h and the 'dropped' one are due)", "quiet1" in due and "dropped" in due, due)
SO.add_handles("@ella3", "Elle", now=NOW)
check("N8 switch off: Elle adds as before (watched at once)", (SO.load()["handles"].get("ella3") or {}).get("status") == "new")
hs = {f"d{i}": {"handle": f"d{i}", "added_at": iso(10), "last_scrape": None, "status": "new"} for i in range(30)}
for h in hs:
    pages[h] = GOOD
reset(handles=hs)
ran = sum(len(SO.tick(log=lambda *a: None, now=NOW).get("ran") or []) for _ in range(10))
check("N8 switch off: no daily cap (10 runs x 3)", ran == 30, ran)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
