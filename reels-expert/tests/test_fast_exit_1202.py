"""C-SL03 fast exit (Vincent Nov 30, "true true" to the loose door + fast exit: "the weak-creator flag (after 5 judged Reels, under
20% usable) drops her automatically instead of waiting for a person"). Scope decided Dec 2 by goal: the exit is the door's other half,
so it drops creators the MACHINE added; a creator a person added keeps the person's call (the Friday handle list), and a person who
adds a dropped creator again makes her theirs. Switch fast_exit (state/upstream.json switches; absent = off). Temp SOURCING_STATE_DIR,
temp queue file; no burner, no live file.
Usage: python tests/test_fast_exit_1202.py [core_dir]"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="fx-"))
os.environ["SOURCING_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import creator_life as CL  # noqa: E402
import sourcing as SO  # noqa: E402
import source_add as SA  # noqa: E402
import upstream_switches as US  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


assert str(SO.STATE) == str(TMP), SO.STATE
SA.LOG = TMP / "source_adds.json"
SA.clusters = lambda: []
SO._kick = lambda: None
NOW = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)
T = NOW.timestamp()
iso = lambda d: (NOW - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
M = "machine:creator_feed"

# ---- the pure rule (creator_life)
check("F1 a machine add with 5 judged Reels and none usable is dropped by the fast exit",
      (CL.fast_exit({"added_by": M}, 5, 0) or "").startswith("fast exit"), CL.fast_exit({"added_by": M}, 5, 0))
check("F2 4 judged: too early to tell, she stays", CL.fast_exit({"added_by": M}, 4, 0) is None)
check("F3 exactly 20% usable (1 of 5) is not under 20%: she stays", CL.fast_exit({"added_by": M}, 5, 1) is None)
check("F4 1 of 10 usable (10%): dropped", CL.fast_exit({"added_by": M}, 10, 1) is not None)
check("F5 the Market machine's adds count as machine adds too", CL.fast_exit({"added_by": "Market machine"}, 6, 0) is not None)
check("F6 a creator Vincent added keeps his call (the Friday list), never the fast exit", CL.fast_exit({"added_by": "Vincent"}, 30, 0) is None)
check("F7 ... and the same for Elle and the Chief of Staff", CL.fast_exit({"added_by": "Elle"}, 30, 0) is None
      and CL.fast_exit({"added_by": "Chief of Staff"}, 30, 0) is None)
row = {"added_by": M, "added_at": iso(20), "last_scrape": iso(1)}
st = CL.state(row, T - 2 * 86400, T, (8, 0))
check("F8 state(): given the counts, an active machine add with 0 of 8 usable is dropped, with the reason",
      st["state"] == "dropped" and "0 of 8" in st["why"], st)
check("F9 state(): without counts (the exit off) she is active as before", CL.state(row, T - 2 * 86400, T)["state"] == "active")


# ---- Sourcing uses it only with the switch on
def switch(fx):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"creator_life": True, "fast_exit": bool(fx)}}))
    US.forget()


Q = TMP / "queue.json"
SO.QUEUE = Q
items = [{"content_id": f"ig:m{i}", "handle": "@mach", "status": "rejected"} for i in range(6)]
items += [{"content_id": f"ig:v{i}", "handle": "@vin", "status": "rejected"} for i in range(6)]
items += [{"content_id": f"ig:g{i}", "handle": "@good", "status": "accepted" if i < 3 else "rejected"} for i in range(6)]
Q.write_text(json.dumps({"items": items}))
d = SO._empty()
d["handles"] = {"mach": {"handle": "mach", "added_by": M, "added_at": iso(20), "last_scrape": iso(8), "status": "ok"},
                "vin": {"handle": "vin", "added_by": "Vincent", "added_at": iso(20), "last_scrape": iso(8), "status": "ok"},
                "good": {"handle": "good", "added_by": M, "added_at": iso(20), "last_scrape": iso(8), "status": "ok"}}
d["reels"] = {f"{h}{i}": {"creator": h, "posted_at": iso(2), "code": f"{h}{i}"} for h in ("mach", "vin", "good") for i in range(3)}
SO._write(d)
switch(False)
d = SO.load()
check("S1 switch fast_exit off: the weak machine add stays active (no change from today)",
      SO.life_of("mach", d["handles"]["mach"], d, NOW)["state"] == "active", SO.life_of("mach", d["handles"]["mach"], d, NOW))
check("S2 switch off: she is still due for a read", "mach" in SO.due_handles(d, NOW))
switch(True)
d = SO.load()
lm = SO.life_of("mach", d["handles"]["mach"], d, NOW)
check("S3 switch on: the weak machine add (0 of 6 usable) is dropped by herself, with the reason", lm["state"] == "dropped"
      and "fast exit" in lm["why"], lm)
check("S4 ... and is no longer read (due_handles skips her)", "mach" not in SO.due_handles(d, NOW), SO.due_handles(d, NOW))
check("S5 a creator Vincent added with the same numbers stays (his Friday call)",
      SO.life_of("vin", d["handles"]["vin"], d, NOW)["state"] == "active" and "vin" in SO.due_handles(d, NOW))
check("S6 a machine add with 3 of 6 usable stays", SO.life_of("good", d["handles"]["good"], d, NOW)["state"] == "active")
with SO._locked() as dd:   # what a tick stores
    dd["handles"]["mach"]["life"] = SO.life_of("mach", dd["handles"]["mach"], dd, NOW)
r = SO.add_handles("@mach", "Vincent", now=NOW)
d = SO.load()
check("S7 Vincent adding her again makes her his creator: new, read again, the fast exit no longer applies",
      r["added"] == ["@mach"] and d["handles"]["mach"]["added_by"] == "Vincent"
      and SO.life_of("mach", d["handles"]["mach"], d, NOW)["state"] == "new" and "mach" in SO.due_handles(d, NOW), (r, d["handles"]["mach"]))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
