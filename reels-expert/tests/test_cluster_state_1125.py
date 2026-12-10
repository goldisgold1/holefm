"""upbank-1125 Task 0.7: one state per cluster id (merged > archived > bank state > live_legacy) and a one-off clean of stale rows.
 K1 a row with live True that is also in `archived` -> state "archived"; merged wins over everything
 K2 on a copy of today's file the clean script sets live False for the rows that are live AND archived, and changes nothing else
 K3 running it twice changes nothing
 K4 stuck check cluster_one_state: red on the uncleaned copy, green after
Usage: python tests/test_cluster_state_1125.py [core_dir] [scripts_dir]
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
SCRIPTS = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(HERE, "..", "scripts")
TMP = Path(tempfile.mkdtemp(prefix="cs-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import cluster_bank as CB  # noqa: E402
except ImportError as exc:
    CB = None
    check("K0 core/cluster_bank.py exists", False, repr(exc))
import stuck_watch as SW  # noqa: E402

ST = {"discovered": {"NC3": {"live": True, "name": "a"}, "NC8": {"live": True, "name": "b"}, "NC9": {"live": True, "name": "c", "bank": {"state": "watch"}},
                     "NC4": {"live": True, "name": "d"}},
      "merged": {"NC4": {"into": "NC8"}}, "archived": {"NC3": {"why": "old"}, "NC4": {"why": "x"}}}
if CB:
    check("K1 live + archived -> archived", CB.state_of("NC3", ST) == "archived", CB.state_of("NC3", ST))
    check("K1 merged wins over archived", CB.state_of("NC4", ST) == "merged", CB.state_of("NC4", ST))
    check("K1 a row's bank state", CB.state_of("NC9", ST) == "watch", CB.state_of("NC9", ST))
    check("K1 no bank state -> live_legacy (C2 too)", CB.state_of("NC8", ST) == "live_legacy" and CB.state_of("C2", ST) == "live_legacy",
          (CB.state_of("NC8", ST), CB.state_of("C2", ST)))
    (TMP / "source_clusters.json").write_text(json.dumps(ST))
    check("K1 load() reads UPBANK_STATE_DIR in tests", CB.load().get("discovered", {}).get("NC9", {}).get("name") == "c", CB.load())

live = Path(HERE).parent / "state" / "source_clusters.json"
_pre = Path(str(live) + ".bak-upbank-1125")   # the file as it was before the one-off clean (today it is clean)
if _pre.exists():
    live = _pre
work = TMP / "copy" / "source_clusters.json"
work.parent.mkdir()
shutil.copy(live, work)
before = json.loads(work.read_text())
stale = sorted(k for k, v in before["discovered"].items() if v.get("live") and k in before.get("archived", {}))
print("INFO rows live AND archived on today's copy:", stale)
f1 = getattr(SW, "cluster_one_state", None)
check("K4 cluster_one_state is red on the uncleaned copy", f1 is not None and bool(f1(before)), f1 and f1(before))
script = os.path.join(SCRIPTS, "upbank_clean_1125.py")
p = subprocess.run([sys.executable, script, "--file", str(work)], capture_output=True, text=True)
after = json.loads(work.read_text()) if work.exists() else {}
flipped = sorted(k for k in before["discovered"] if before["discovered"][k].get("live") != (after.get("discovered", {}).get(k) or {}).get("live"))
check("K2 the clean sets live False for exactly the stale rows", p.returncode == 0 and flipped == stale and stale,
      (p.returncode, flipped, stale, p.stderr[-300:]))
exp = copy.deepcopy(before)
for k in stale:
    exp["discovered"][k]["live"] = False
check("K2 nothing else changed (whole file equal to the expected)", after == exp, [k for k in exp if exp.get(k) != after.get(k)])
p2 = subprocess.run([sys.executable, script, "--file", str(work)], capture_output=True, text=True)
check("K3 a second run changes nothing", p2.returncode == 0 and json.loads(work.read_text()) == after, p2.stdout[-200:])
check("K4 cluster_one_state is green after the clean", f1 is not None and f1(after) is None, f1 and f1(after))
w2 = TMP / "copy2.json"
shutil.copy(live, w2)
subprocess.run([sys.executable, script, "--file", str(w2), "--dry"], capture_output=True, text=True)
check("K5 --dry writes nothing", json.loads(w2.read_text()) == before)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
