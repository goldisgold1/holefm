"""Sandbox test: a frame pick the write worker cannot see goes through the host runner.
usage: test_frame_pick.py <usr_frame.py> <core dir>   (temp copy of core + temp state + temp vault; nothing live is touched)"""
import os, shutil, sys, tempfile, json
from pathlib import Path
SRC, CORE = Path(sys.argv[1]), Path(sys.argv[2])
T = Path(tempfile.mkdtemp(prefix="fp_"))
shutil.copytree(CORE, T/"core", ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*"))
shutil.copy(SRC, T/"core/usr_frame.py")
(T/"state").mkdir(); (T/"vault").mkdir(); (T/"jobs/j1/output").mkdir(parents=True); (T/"outside").mkdir()
os.environ["USR_VAULT_DIR"] = str(T/"vault"); os.environ["USR_FRAME_ROOTS_EXTRA"] = str(T/"jobs")
sys.path[:] = [str(T/"core")] + [p for p in sys.path if "reels-expert" not in p]
import usr_frame as UF
assert str(UF.STORE).startswith(str(T)), "sandbox leak"
UF.kick = lambda r: None
UF._card = lambda ec: {"id": ec, "source_url": "https://www.instagram.com/reel/ABC", "profile_id": "p", "stage": "production", "strategy_cluster": "C2"}
import remake_ok; remake_ok.check = lambda *a, **k: (True, "")
d = UF.load(); d["config"] = {**d.get("config", {}), "enabled": True, "skill_flow": True}; UF._save(d)
f = T/"jobs/j1/output/f.jpg"; hidden = T/"hide.jpg"; hidden.write_bytes(b"\xff\xd8real")
def start(ec, path, rid):
    return UF.start_audit(ec, job_id="job-"+ec, frame_path=path, by="t", request_id=rid) if hasattr(UF,"start_audit") else None
fails = []
def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ")+name, extra); (ok or fails.append(name))
fn = [getattr(UF,n) for n in ("start_audit","start") if hasattr(UF,n)][0]
call = lambda ec, path, rid: fn(ec, job_id="job-"+ec, frame_path=path, by="t", request_id=rid)
# 1 audit waiting, frame hidden from this process (as in the worker's namespace)
r = call("EC1", "", "r1"); check("no frame -> awaiting_frame_pick", r["status"]=="awaiting_frame_pick", r["status"])
try:
    r = call("EC1", str(f), "r2"); check("hidden frame queued, not refused", bool(r.get("frame_pick_queued")) and r["status"]=="awaiting_frame_pick", r.get("next","")[:50])
except UF.Refused as e:
    check("hidden frame queued, not refused", False, str(e)); print("RESULT fails:",fails); sys.exit(1)
# 2 runner sees it
hidden.rename(f)
o = UF._take_frame_picks(); a = next(x for x in UF.load()["audits"].values() if x["ec_id"]=="EC1")
check("runner took the pick", o==1 and a["status"]!="awaiting_frame_pick" and not a.get("frame_pick_pending"), a["status"])
check("frame in vault", Path(a["source_frame"]).read_bytes()==b"\xff\xd8real")
# 3 never twice
log0 = len(UF.load()["log"]); o = UF._take_frame_picks(); check("second run does nothing", o==0 and len(UF.load()["log"])==log0)
# 4 new audit with a hidden frame in the first call
r = call("EC2", str(T/"jobs/j1/output/late.jpg"), "r3"); check("first call queued", bool(r.get("frame_pick_queued")), r["status"])
# 5 file never turned up: error shows, no retry, new pick works
UF._take_frame_picks(); a = next(x for x in UF.load()["audits"].values() if x["ec_id"]=="EC2")
check("missing file -> error, still waiting", a["status"]=="awaiting_frame_pick" and "existing" in a.get("frame_pick_error","") and not a.get("frame_pick_pending"), a.get("frame_pick_error"))
check("error shown to caller", "frame_pick_error" in UF.compact(a))
# 6 symlink out of the job folder is refused by the runner
(T/"outside/secret.jpg").write_bytes(b"s"); l = T/"jobs/j1/output/ln.jpg"; l.symlink_to(T/"outside/secret.jpg")
r = call("EC3", "", "r4")
au = UF.load(); x = next(a for a in au["audits"].values() if a["ec_id"]=="EC3"); UF._queue_frame_pick(x, au, str(l), "t"); UF._save(au)
UF._take_frame_picks(); x = next(a for a in UF.load()["audits"].values() if a["ec_id"]=="EC3")
check("symlink escape refused", x["status"]=="awaiting_frame_pick" and "job folder" in x.get("frame_pick_error","") and not x.get("source_frame"), x.get("frame_pick_error"))
# 7 path outside the roots still refused up front
try:
    call("EC4", "/etc/x.jpg", "r5"); check("outside roots refused", False)
except UF.Refused: check("outside roots refused", True)
# 8 bar unchanged
check("first-frame bar still 75", UF.US_FIT_MIN==75 and UF.KEEP_ORIGINAL_MIN==75)
print("RESULT fails:", fails); shutil.rmtree(T); sys.exit(1 if fails else 0)
