"""clrack-1115 stub test: earlier analyst-clear one-offs close when reads move on; stall/other keys untouched."""
import json, sys, tempfile, importlib
from pathlib import Path
sys.path.insert(0, "/home/admin/reels-expert/core")
import sensors_watch as SW
mod = sys.argv[1] if len(sys.argv) > 1 else "source_video_fit"
F = importlib.import_module(mod)

box = Path(tempfile.mkdtemp())
SW.STATE, SW.ONEOFF = box, box / "wake_oneoff.json"
tasks = [{"key": "analyst-clear-20-1", "bot": "analyst"}, {"key": "analyst-clear-21-2", "bot": "analyst"},
         {"key": "analyst-clear-stall-3", "bot": "coder"}, {"key": "other-task", "bot": "analyst"}]
SW.ONEOFF.write_text(json.dumps({"tasks": tasks}))

store = {"clear_loop": {"n": 21, "at_ts": 1, "reads": 10}, "records": {}}
reads = {"n": 15}
F.todo = lambda: [1] * 50
F.load = lambda: {**store, "records": {str(i): {"complete": True} for i in range(reads["n"])}}
F.is_grok = lambda r: True
F._write = lambda d: store.update(clear_loop=d["clear_loop"])
class _L:
    def __enter__(self): return self
    def __exit__(self, *a): return False
F._StoreLock = _L
woke = []
def wake(key, bot, *a):
    woke.append(key); SW.oneoff(key, bot, "", "", "", False)
SW._now = __import__("datetime").datetime.now
ok = 0; bad = 0
def chk(name, c):
    global ok, bad
    print(("PASS " if c else "FAIL ") + name); ok += c; bad += (not c)

r = F.clear_loop(now=10_000, wake=wake)
d = json.loads(SW.ONEOFF.read_text())["tasks"]
by = {t["key"]: t for t in d}
chk("new wake made", r.get("woke") == 22)
chk("old clear 20 closed", by["analyst-clear-20-1"].get("done") is True)
chk("old clear 21 closed", by["analyst-clear-21-2"].get("done") is True)
chk("stall untouched", not by["analyst-clear-stall-3"].get("done"))
chk("other untouched", not by["other-task"].get("done"))
chk("new one open", not by[woke[-1]].get("done"))
# no progress -> nothing closed
r2 = F.clear_loop(now=20_000, wake=wake)
d = {t["key"]: t for t in json.loads(SW.ONEOFF.read_text())["tasks"]}
chk("no progress keeps previous open", not d[woke[0]].get("done"))
print(f"{ok} pass, {bad} fail")
sys.exit(1 if bad else 0)
