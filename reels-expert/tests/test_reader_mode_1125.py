"""upbank-1125 Task 2.6 (+ Owner answer 10): batch mode replaces the one-Reel path; Elle's "Add all passed". Stubs + temp dirs only.
 X1 batch mode: no 15-Reel card is opened, no cluster is born from a name key (cards() and discover() are not called)
 X2 batch mode: a person's pick still gets its single read (the clear loop wakes for picks only, naming them); other waiting Reels wake nobody
 X3 add_all_passed by Elle adds passed Reels of bank / main-posting clusters through cluster_intelligence.add_reel (stub), not a watch-list
    cluster's, not a Reel over 30 s; a bot is refused (Owner answer 10: the Nov 15 rule stays, Elle adds with one button)
 X4 a Reel Elle removed by hand is not added again
 X5 single mode (switch off): cards() and discover() run exactly as before (rollback)
 X6 stuck check: passed Reels of a bank cluster waiting 24 h+ -> one plain line; none waiting -> None
Usage: python tests/test_reader_mode_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="rm-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def sw(on):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"batch_readers": on, "bank_gate": False}}))
    import upstream_switches as US
    US.forget()


import source_video_fit as SVF  # noqa: E402
import source_supply as SS  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SS.QUEUE_LOCK = TMP / ".queue.lock"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.LOCK = TMP / ".svf.lock"
SVF.CLUSTER_LOG = TMP / "log"
SVF.STORE.write_text(json.dumps({"records": {}}))
CALLS = []
SVF.cards = lambda log=print, dry=False: CALLS.append("cards") or {}
SVF.discover = lambda log=print, dry=False: CALLS.append("discover") or []
SVF.merges = lambda log=print, dry=False: []
SVF._download_some = lambda items, log=print: 0
SVF.catalog_row = lambda cid, dna=None, log=print: None
SVF._close_old_clear_wakes = lambda keep_key=None: 0   # never touch the live wake file
SVF.clear_loop = (lambda real: real)(SVF.clear_loop)
ITEMS = [{"content_id": "ig:PICK1", "cluster": "NC9"}, {"content_id": "ig:OTHER1", "cluster": "C5"}]
SVF.todo = lambda *a, **k: list(ITEMS)
SVF.facts_for = lambda code: {"what_happened": "x"}
SS.person_picks = lambda: {"PICK1": {"cluster": "NC9", "by": "Vincent"}}
WAKES = []


def wake(key, bot, ref, account, note, dry):
    WAKES.append((bot, note))
    return True


real_loop = SVF.clear_loop
SVF.clear_loop = lambda dry=False, log=print, now=None, wake=None: {}

# ---- X1 / X5
sw(True)
CALLS.clear()
SVF._run_core(log=lambda *a: None)
x1 = list(CALLS)
sw(False)
CALLS.clear()
SVF._run_core(log=lambda *a: None)
x5 = list(CALLS)
check("X1 batch mode: no Analyst card, no cluster birth from name keys", x1 == [], x1)
check("X5 single mode: cards and discover run as before", "cards" in x5 and "discover" in x5, x5)

# ---- X2
SVF.clear_loop = real_loop
sw(True)
r2 = SVF.clear_loop(log=lambda *a: None, now=1_800_000_000.0, wake=wake)
check("X2 batch mode: the clear loop wakes for the person's pick only and names it", len(WAKES) == 1 and "PICK1" in WAKES[0][1]
      and "OTHER1" not in WAKES[0][1] and r2.get("waiting") == 1, (r2, WAKES))
WAKES.clear()
ITEMS[:] = [{"content_id": "ig:OTHER1", "cluster": "C5"}]
SVF.STORE.write_text(json.dumps({"records": {}}))
r2b = SVF.clear_loop(log=lambda *a: None, now=1_800_100_000.0, wake=wake)
check("X2b batch mode: waiting Reels that nobody picked wake nobody", not WAKES, (r2b, WAKES))
sw(False)

# ---- X3 / X4
NOW = datetime(2026, 11, 26, 5, 0, tzinfo=timezone.utc)
Q = [{"content_id": "ig:OK1", "cluster": "C5", "status": "recommended", "recommended_at": "2026-11-20T00:00:00Z"},
     {"content_id": "ig:OK2", "cluster": "NC42", "status": "recommended", "recommended_at": "2026-11-25T12:00:00Z"},
     {"content_id": "ig:WATCH1", "cluster": "NC9", "status": "recommended", "recommended_at": "2026-11-20T00:00:00Z"},
     {"content_id": "ig:LONG1", "cluster": "C5", "status": "recommended", "too_long": True},
     {"content_id": "ig:GONE1", "cluster": "C5", "status": "recommended", "recommended_at": "2026-11-20T00:00:00Z"},
     {"content_id": "ig:DONE1", "cluster": "C5", "status": "accepted"}]
SRC = {"OK1": {"url": "u1", "creator": "a"}, "OK2": {"url": "u2", "creator": "b"}}
ST = {"discovered": {"NC42": {"bank": {"state": "bank"}}, "NC9": {"live": True, "bank": {"state": "watch"}}}, "merged": {}, "archived": {}}
ADDED = []


class CI:
    @staticmethod
    def add_reel(cluster, payload):
        ADDED.append((cluster, payload.get("url")))
        return {}


LIB = [{"url": "https://www.instagram.com/reel/GONE1/", "normalized_cluster_id": "C5", "selection_bucket": "rejected", "flagged_by": "Elle"}]
try:
    SS.add_all_passed("strategist", queue=Q, src=SRC, st=ST, main={"C5"}, lib=LIB, ci=CI, now=NOW)
    x3a = False
except PermissionError:
    x3a = True
try:
    r3 = SS.add_all_passed("Elle", queue=Q, src=SRC, st=ST, main={"C5"}, lib=LIB, ci=CI, now=NOW)
except Exception as e:  # noqa: BLE001
    r3 = {"error": repr(e)}
codes = sorted(c for c in (r3.get("added") or []))
check("X3 Elle's Add all passed adds bank / main-posting passed Reels (not watch-list, not over 30 s); a bot is refused",
      x3a and codes == ["OK1", "OK2"] and sorted(a[0] for a in ADDED) == ["C5", "NC42"], (x3a, r3, ADDED))
check("X4 a Reel removed by hand is not added again", "GONE1" not in codes and "OK1" in codes, r3)

# ---- X6
try:
    x6 = SS.passed_waiting(Q, ST, {"C5"}, NOW, lib=LIB)
    x6b = SS.passed_waiting([q for q in Q if q["content_id"] in ("ig:OK2", "ig:WATCH1")], ST, {"C5"}, NOW, lib=LIB)
except Exception as e:  # noqa: BLE001
    x6, x6b = repr(e), "err"
check("X6 passed Reels of a bank cluster waiting 24 h+ -> one plain line; only fresh ones -> None",
      isinstance(x6, str) and "1 passed" in x6 and "Add all passed" in x6 and x6b is None, (x6, x6b))

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
