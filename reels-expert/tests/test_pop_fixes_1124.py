"""popup-1124 final-review fixes (each reproduces a reviewer finding; RED before the fix):
 F1 a test's Reels are keyed by their EC card id (from handoffs), so the Reel popup opens it (was: 'EC04' -> 404)
 F4 Review state comes only from that card's own remake record (no borrowing another test's EC11)
 F5 the Reel popup lists only that card's jobs (was LIKE '%ec04%' across every test)
 F6 a job with several handoff rows counts as posted if ANY row has a post_url
 F2 Elle's account popup carries no test why/verdict (US / PVR numbers)
 F3 Elle's test popup drops why/verdict whatever the number format; window keeps no US/PVR %
 F7 an action (fresh read) clears the popup memo so other spellings of the same object show the new state
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import pop_views as PV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


JOBS = [("job-20261121-camp0017-c1-ec04-rv2", "running", 9), ("job-20261112-camp0017-c1-ec04-straight-render", "completed", 5),
        ("job-20261111-camp0017-c1-ec03-finish", "completed", 4), ("job-20261112-camp0017-c1-ec02-rv1", "blocked", 3)]
HAND = [("job-20261121-camp0017-c1-ec04-rv2", "C1-REPAIR-20261112-EC04", None), ("job-20261112-camp0017-c1-ec04-straight-render", "C1-REPAIR-20261112-EC04", None),
        ("job-20261111-camp0017-c1-ec03-finish", "C1-REPAIR-20261108-EC03", None), ("job-20261111-camp0017-c1-ec03-finish", "C1-REPAIR-20261108-EC03", "https://ig/p/1")]


def fake_bridge(sql, args):
    if "FROM handoffs" in sql and "ec_card = ?" in sql:
        return [(j, None) for j, c, u in HAND if c == args[0]]
    if "FROM handoffs" in sql:
        return [(j, c, u) for j, c, u in HAND]
    if "FROM jobs WHERE job_id IN" in sql:
        return [(j, s, t) for j, s, t in JOBS if j in args]
    return list(JOBS)


PV._bridge = fake_bridge
REM = {"C1-REPAIR-20261112-EC04": {"state": "waiting"}, "C1-REPAIR-20261108-EC03": {"state": "waiting"},
       "C1-REPAIR-20261020-EC02": {"state": "published_as_is"}}   # another C1 batch's EC02: must NOT be borrowed
rs = PV.reels_of("camp0017", REM)
ids = [r["ec"] for r in rs]
check("F1 Reels keyed by EC card id", "C1-REPAIR-20261112-EC04" in ids and "C1-REPAIR-20261108-EC03" in ids, ids)
ec02 = next((r for r in rs if r["ec"].endswith("EC02")), None)
check("F4 no borrowed Review state (EC02 has no handoff card -> not the other batch's published record)", ec02 and ec02["step"] != "Posted", ec02)
ec03 = next(r for r in rs if r["ec"] == "C1-REPAIR-20261108-EC03")
check("F6 any handoff row with a post_url = posted", ec03["step"] == "Posted", ec03)

PV._j = (lambda real: (lambda name, default=None: {"ecs": REM} if name == "remake_ok.json" else real(name, default)))(PV._j)
rv = PV.reel("C1-REPAIR-20261112-EC04", "Vincent")
check("F1 the Reel popup opens that card", rv is not None and rv["id"] == "C1-REPAIR-20261112-EC04", rv)
check("F5 only that card's jobs", rv and sorted(j["job"] for j in rv["jobs"]) == sorted(["job-20261121-camp0017-c1-ec04-rv2", "job-20261112-camp0017-c1-ec04-straight-render"]), rv and rv["jobs"])

LANE = [("M1", "Scarlett", {"handle": "@scarlett.isz.rose", "state": "production", "next": None,
                            "test": {"id": "camp_0011", "stage": "stage_a", "cluster": "C2", "window": "day 25 · US 26.6%, PVR 1.2% so far",
                                     "why": "so far under target: US 26% under the line, PVR 1.2% (target 2.5%).", "verdict": "Not yet: PVR 1.2%"}})]
PV._lanes = lambda: LANE
t = PV.test("camp_0011", "Elle")
check("F3 Elle's test: no why/verdict", t and not t.get("why") and not t.get("verdict"), t and (t.get("why"), t.get("verdict")))
check("F3 Elle's test window: no US/PVR %", t and "%" not in str(t.get("window")), t and t.get("window"))
check("F3 healthy: Vincent keeps why", (PV.test("camp_0011", "Vincent") or {}).get("why"))
a = PV.account("scarlett.isz.rose", "Elle")
check("F2 Elle's account popup: tests carry no why/verdict", a and all(not (x.get("test") or {}).get("why") and not (x.get("test") or {}).get("verdict") for x in a["tests"]), a and a["tests"])

PV._MEMO.clear()
PV.api_get("Vincent", {"o": "account", "id": "scarlett.isz.rose"})
PV.api_get("Vincent", {"o": "account", "id": "@scarlett.isz.rose", "fresh": "1"})
check("F7 a fresh read clears the other spellings' memo", ("Vincent", "account", "scarlett.isz.rose") not in PV._MEMO, list(PV._MEMO))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
