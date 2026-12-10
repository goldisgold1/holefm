"""stallfix-1115 stub test: re-judges (record count flat, judged_at newer) are progress, not a stall; a real stall still wakes the Coder."""
import json, sys, tempfile, importlib
from pathlib import Path
sys.path.insert(0, "/home/admin/reels-expert/core")
import sensors_watch as SW
mod = sys.argv[1] if len(sys.argv) > 1 else "source_video_fit"
F = importlib.import_module(mod)

box = Path(tempfile.mkdtemp())
SW.STATE, SW.ONEOFF = box, box / "wake_oneoff.json"
SW.ONEOFF.write_text(json.dumps({"tasks": []}))
store = {"clear_loop": {}, "records": {}}
recs = {str(i): {"complete": True, "judged_at": "2026-11-15T01:00:00Z"} for i in range(20)}
F.todo = lambda: [1] * 50
F.load = lambda: {**store, "records": recs}
F.is_grok = lambda r: True
F._write = lambda d: store.update(clear_loop=d["clear_loop"])
class _L:
    def __enter__(self): return self
    def __exit__(self, *a): return False
F._StoreLock = _L
woke = []
def wake(key, bot, *a):
    woke.append((key, bot)); SW.oneoff(key, bot, "", "", "", False)
ok = bad = 0
def chk(name, c):
    global ok, bad
    print(("PASS " if c else "FAIL ") + name); ok += c; bad += (not c)

F.clear_loop(now=10_000, wake=wake)                    # wake 1 (first)
for k in range(3):                                      # three rounds of re-judges only: count flat, judged_at newer
    for i in range(5):
        recs[str(i + 5 * k)]["judged_at"] = f"2026-11-15T0{2 + k}:00:00Z"
    F.clear_loop(now=10_000 + 2000 * (k + 1), wake=wake)
chk("re-judges never wake the Coder", not any(b == "coder" for _, b in woke))
chk("Analyst kept being woken", sum(1 for _, b in woke if b == "analyst") == 4)
chk("stalls stay 0", int(store["clear_loop"].get("stalls") or 0) == 0)
for k in range(2):                                      # real stall: nothing changes
    F.clear_loop(now=20_000 + 2000 * (k + 1), wake=wake)
chk("real stall still wakes the Coder", any(b == "coder" for _, b in woke))
print(f"{ok} pass, {bad} fail")
sys.exit(1 if bad else 0)
