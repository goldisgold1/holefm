"""Sandbox test: attempt 0 of a USR first-frame audit must be a raw frame of the source video (job-20261109-rawframe).
usage: test_usr_frame_rawframe_20261109.py <usr_frame.py> <core dir> [real-video real-raw-pick real-swapped-pick]
Temp copy of core + temp state + temp vault; nothing live is touched. Exit 1 on any FAIL."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
SRC, CORE = Path(sys.argv[1]), Path(sys.argv[2])
REAL = sys.argv[3:6]
T = Path(tempfile.mkdtemp(prefix="rf_"))
shutil.copytree(CORE, T/"core", ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*"))
shutil.copy(SRC, T/"core/usr_frame.py")
(T/"state").mkdir(); (T/"vault").mkdir(); (T/"jobs/j1/output").mkdir(parents=True)
os.environ["USR_VAULT_DIR"] = str(T/"vault"); os.environ["USR_FRAME_ROOTS_EXTRA"] = str(T/"jobs")
sys.path[:] = [str(T/"core")] + [p for p in sys.path if not p.rstrip("/").endswith(("reels-expert", "reels-expert/core", "reels-expert/tests"))]
import usr_frame as UF, reel_observation as RO, remake_ok
assert str(UF.STORE).startswith(str(T)), "sandbox leak"
UF.kick = lambda r: None
UF._card = lambda ec: {"id": ec, "source_url": "https://www.instagram.com/reel/ABCDE", "profile_id": "p", "stage": "production", "strategy_cluster": "C2"}
remake_ok.check = lambda *a, **k: (True, "")
d = UF.load(); d["config"] = {**d.get("config", {}), "enabled": True, "skill_flow": True}; UF._save(d)

def ff(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True, stdin=subprocess.DEVNULL)
VID = T/"src.mp4"   # moving 9:16 test pattern, 4 s
ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=25:duration=4", "-pix_fmt", "yuv420p", str(VID))
OUT = T/"jobs/j1/output"
ff("-ss", "1.52", "-i", str(VID), "-frames:v", "1", str(OUT/"raw_pick.png"))                       # a genuinely raw pick (png, 0.02 s off the grid)
ff("-ss", "2.0", "-i", str(VID), "-vf", "drawbox=x=40:y=120:w=280:h=330:color=0x8a5a3c:t=fill", "-frames:v", "1", str(OUT/"swapped_pick.jpg"))   # a swapped pick: a big region replaced
RO.find_media = lambda ref: str(VID)
scans = []
_orig = UF._raw_grey if hasattr(UF, "_raw_grey") else None
if _orig:
    UF._raw_grey = lambda args: (scans.append(1), _orig(args))[1]

fails = []
def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name, extra); (ok or fails.append(name))
def audit(ec): return next(a for a in UF.load()["audits"].values() if a["ec_id"] == ec)
def pick(ec, path):
    UF.start(ec, job_id="job-" + ec, frame_path="", by="t", request_id="r-" + ec)
    dd = UF.load(); a = next(x for x in dd["audits"].values() if x["ec_id"] == ec)
    UF._queue_frame_pick(a, dd, str(path), "t"); UF._save(dd)
    return UF._take_frame_picks()

# 1 raw pick -> stored as a fresh cut from the video, time recorded
pick("EC1", OUT/"raw_pick.png"); a = audit("EC1")
check("raw pick taken", a["status"] != "awaiting_frame_pick", a["status"])
check("raw pick: time recorded", abs(float(a.get("source_frame_t", -9)) - 1.52) <= 0.1, str(a.get("source_frame_t")))
check("raw pick: stored file is the re-cut jpg, not a copy of the pick",
      a["source_frame"].endswith("-frame.jpg") and Path(a["source_frame"]).read_bytes() != (OUT/"raw_pick.png").read_bytes())
check("raw pick: no unverified flag", "usr_frame_source_unverified" not in a["flags"])
# 2 swapped pick refused with a clear error, audit keeps waiting, nothing stored
pick("EC2", OUT/"swapped_pick.jpg"); a = audit("EC2")
check("swapped pick refused", a["status"] == "awaiting_frame_pick" and not a.get("source_frame"), a["status"])
check("swapped pick: clear frame_pick_error", "not a frame of the source video" in a.get("frame_pick_error", "") and "time in seconds" in a.get("frame_pick_error", ""), a.get("frame_pick_error", "")[:120])
check("swapped pick: error shown to caller", "frame_pick_error" in UF.compact(a))
check("swapped pick: not retried", not a.get("frame_pick_pending") and UF._take_frame_picks() == 0)
# 3 a raw pick sent after the refusal works on the same audit
dd = UF.load(); a = next(x for x in dd["audits"].values() if x["ec_id"] == "EC2"); UF._queue_frame_pick(a, dd, str(OUT/"raw_pick.png"), "t"); UF._save(dd)
UF._take_frame_picks(); a = audit("EC2")
check("raw pick after a refusal is taken, error cleared", a["status"] != "awaiting_frame_pick" and "frame_pick_error" not in a, a["status"])
# 4 no source video: today's behaviour (copy of the pick), flagged
RO.find_media = lambda ref: None
pick("EC3", OUT/"swapped_pick.jpg"); a = audit("EC3")
check("no video: pick still taken", a["status"] != "awaiting_frame_pick", a["status"])
check("no video: stored bytes = the pick (old behaviour)", Path(a["source_frame"]).read_bytes() == (OUT/"swapped_pick.jpg").read_bytes())
check("no video: flagged unverified", "usr_frame_source_unverified" in a["flags"] and a["source_frame_check"]["status"] == "no_video", str(a.get("source_frame_check")))
RO.find_media = lambda ref: str(VID)
# 5 idempotent: run again, nothing changes, no second scan for the same pick
n0 = len(scans); log0 = len(UF.load()["log"]); before = audit("EC1")["source_frame"]
check("re-run does nothing", UF._take_frame_picks() == 0 and len(UF.load()["log"]) == log0)
m1 = UF.raw_match("ABCDE", str(OUT/"raw_pick.png")); m2 = UF.raw_match("ABCDE", str(OUT/"raw_pick.png"))
check("same pick scanned twice: same time, cached (no extra scan)", m1["t"] == m2["t"] and len(scans) == n0, f"scans {n0}->{len(scans)}")
check("stored frame unchanged after re-run", audit("EC1")["source_frame"] == before)
# 6 bar unchanged
check("first-frame bar still 75", UF.US_FIT_MIN == 75 and UF.KEEP_ORIGINAL_MIN == 75)
# 7 optional real data: video, raw pick, swapped pick
if len(REAL) == 3:
    import time
    RO.find_media = lambda ref: REAL[0]
    t0 = time.time(); r1 = UF.raw_match("X", REAL[1]); t1 = time.time() - t0
    t0 = time.time(); r2 = UF.raw_match("X", REAL[2]); t2 = time.time() - t0
    print("REAL raw", {k: v for k, v in r1.items() if k != "video"}, "%.1fs" % t1); print("REAL swapped", {k: v for k, v in r2.items() if k != "video"}, "%.1fs" % t2)
    check("real raw pick -> raw", r1["status"] == "raw"); check("real swapped pick -> not_raw", r2["status"] == "not_raw")
print("RESULT fails:", fails); shutil.rmtree(T); sys.exit(1 if fails else 0)
