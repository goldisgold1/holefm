"""upbank-1125 Task 2.5: the weekly run, the wake, the re-wake (core/pattern_batch.run). Stubs + temp dirs only.
 T1 the real command `python core/pattern_batch.py run --dry` exits 0 and prints the parts (no file is written)
 T2 a saved part is not re-woken
 T3 an unsaved part gets exactly one re-wake after 6 h, then one Coder wake 12 h later, then nothing
 T4 zero readable -> zero wakes
 T5 the judge is the saved record, not the ack (an ack without a save still re-wakes)
 T6 switch batch_readers off: the batch is built but nobody is woken
 T7 never more than PARTS_WEEK wakes + PARTS_WEEK re-wakes in a week
 T8 the build happens only after Sunday 22:00 ICT (Saturday: nothing built)
Usage: python tests/test_pattern_batch_run_1125.py [core_dir]
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)
TMP = Path(tempfile.mkdtemp(prefix="pbr-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["MT_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def sw(on):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"batch_readers": on, "bank_gate": False}}))
    import upstream_switches as US
    US.forget()


# ---- T1: the real command, dry, against a temp state dir
env = dict(os.environ, UPBANK_STATE_DIR=str(TMP / "t1"), MT_STATE_DIR=str(TMP / "t1"))
(TMP / "t1").mkdir()
p = subprocess.run([sys.executable, os.path.join(CORE, "pattern_batch.py"), "run", "--dry"], capture_output=True, text=True, env=env, timeout=300)
try:
    j = json.loads(p.stdout)
    t1 = p.returncode == 0 and "parts" in (j.get("build") or {}) and not list((TMP / "t1").glob("**/batch-*.md"))
except ValueError:
    t1, j = False, p.stdout[-400:] + p.stderr[-600:]
check("T1 `pattern_batch.py run --dry` exits 0, prints the parts, writes no file", t1, j if not t1 else None)

import pattern_batch as PB  # noqa: E402
WAKES = []


def wake(key, bot, ref, account, note, dry):
    if any(w[0] == key for w in WAKES):
        return False
    WAKES.append((key, bot, note))
    return True


WEEK = "2026-W48"
SUN = datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc)   # Sunday 22:30 ICT


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def lab():
    return {"v": 3, "cluster_guess": "new", "new_pattern": {"situation": "she sits on a bed", "central_action": "she whispers goodnight"},
            "facts": {"what_happened": "bed talk"}, "transcript": "hi"}


def inputs(n, now):
    reels = {f"R{i}": {"code": f"R{i}", "creator": "a", "x": 5.0, "views": 100, "posted_at": iso(now - timedelta(days=1))} for i in range(n)}
    return {"src": {"handles": {"a": {}}, "reels": reels}, "labels": {c: lab() for c in reels}, "st": {"discovered": {}, "merged": {}, "archived": {}},
            "catalog": [], "supply": {}, "carry": None}


PB._live_inputs = lambda: CUR["inp"]
PB._bank_run = lambda now, dry: {"skipped": "stub"}
CUR = {"inp": inputs(3, SUN)}
sw(True)

# ---- T8
r8 = PB.run(now=SUN - timedelta(days=1), wake=wake)
check("T8 Saturday: nothing is built, nobody woken", not PB.index()["weeks"] and not WAKES, (r8, WAKES))
# ---- first wake
r = PB.run(now=SUN, wake=wake)
check("T3a Sunday 22:30: the part is built and the Analyst woken once", [w[1] for w in WAKES] == ["analyst"] and "batch-2026-W48-p1.md" in WAKES[0][2], (r, WAKES))
PB.run(now=SUN + timedelta(hours=2), wake=wake)
check("T3b no re-wake before 6 h", len(WAKES) == 1, WAKES)
# ---- T5: an ack arrives but nothing is saved
PB.run(now=SUN + timedelta(hours=6, minutes=5), wake=wake)
check("T5 an ack without a save still re-wakes (judged by the saved record)", len(WAKES) == 2 and WAKES[1][1] == "analyst", WAKES)
PB.run(now=SUN + timedelta(hours=12), wake=wake)
check("T3c exactly one re-wake", len(WAKES) == 2, WAKES)
PB.run(now=SUN + timedelta(hours=18, minutes=10), wake=wake)
PB.run(now=SUN + timedelta(hours=30), wake=wake)
check("T3d 12 h after the re-wake: one Coder wake, then nothing more", [w[1] for w in WAKES] == ["analyst", "analyst", "coder"], WAKES)

# ---- T2: a saved part
TMP2 = TMP / "w2"
PB.INDEX = TMP2 / "pattern_batches.json"
PB.FACTS = TMP2 / "reel_facts"
PB.LOCK = TMP2 / ".lock"
WAKES.clear()
PB.run(now=SUN, wake=wake)
idx = PB.index()
idx["weeks"][WEEK]["parts"][0]["saved"] = {"request_id": "pattern-2026-W48-p1", "at": iso(SUN)}
PB._dump(PB.INDEX, idx)
PB.run(now=SUN + timedelta(hours=7), wake=wake)
PB.run(now=SUN + timedelta(hours=20), wake=wake)
check("T2 a saved part is never re-woken", len(WAKES) == 1, WAKES)

# ---- T4: nothing readable
TMP3 = TMP / "w3"
PB.INDEX, PB.FACTS, PB.LOCK = TMP3 / "pattern_batches.json", TMP3 / "reel_facts", TMP3 / ".lock"
WAKES.clear()
none = inputs(3, SUN)
none["labels"] = {}
CUR["inp"] = none
PB._prioritise = lambda codes: None
PB.run(now=SUN, wake=wake)
PB.run(now=SUN + timedelta(hours=7), wake=wake)
check("T4 zero readable -> zero wakes", not WAKES, WAKES)

# ---- T6: switch off
TMP4 = TMP / "w4"
PB.INDEX, PB.FACTS, PB.LOCK = TMP4 / "pattern_batches.json", TMP4 / "reel_facts", TMP4 / ".lock"
WAKES.clear()
CUR["inp"] = inputs(3, SUN)
sw(False)
o6 = PB.run(now=SUN, wake=wake)
check("T6 switch off: built, nobody woken", not WAKES and len(PB.index()["weeks"].get(WEEK, {}).get("parts") or []) == 1, (o6, WAKES))
sw(True)

# ---- T7: cap
TMP5 = TMP / "w5"
PB.INDEX, PB.FACTS, PB.LOCK = TMP5 / "pattern_batches.json", TMP5 / "reel_facts", TMP5 / ".lock"
WAKES.clear()
PB.PART_MAX = 2
CUR["inp"] = inputs(20, SUN)
for h in range(0, 60, 1):
    PB.run(now=SUN + timedelta(hours=h), wake=wake)
an = [w for w in WAKES if w[1] == "analyst"]
check("T7 at most PARTS_WEEK wakes + PARTS_WEEK re-wakes a week", len(an) <= 2 * PB.PARTS_WEEK and len(an) == 8, len(an))

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
