"""ap1129 CLN: the one disk cleaner (core/disk_clean.py). Every row of the design's "Rules to prove" table (/root/ap1129/CLN/DESIGN.md),
broken on purpose on TEMP COPIES only. Every path the cleaner can reach is moved under one temp prefix (DC.configure(prefix=...)), and the
test stops before anything else if any root is outside that temp dir (a past test copied 12 GB of real backups through one missed path).
The map / analysis readers are pointed at temp copies by patching their module paths; no real file is opened for writing.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_disk_clean_1129.py"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="dc1129-"))
import disk_clean as DC  # noqa: E402

bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


NOW = time.time()
DAY = 86400
OLD = NOW - 40 * DAY
CODE_A, CODE_B, CODE_C, CODE_D = "DaaaaaaaaaA", "DbbbbbbbbbB", "DcccccccccC", "DdddddddddD"


def fresh(name):
    """A new temp world: every cleaner path under TMP/<name>; asserts no root escapes it."""
    pre = TMP / name
    if pre.exists():
        shutil.rmtree(pre)
    pre.mkdir(parents=True)
    DC.configure(prefix=str(pre))
    DC.DISK_PCT_HOOK = lambda: 50.0
    outside = [f"{k}={v}" for k, v in DC.PATHS.items() if not str(Path(v).resolve()).startswith(str(pre.resolve()))]
    if outside:
        print("STOP: a cleaner path is outside the temp dir:", outside)
        sys.exit(2)
    P = DC.PATHS
    for k in ("state", "dc_state", "competitors", "collected", "sources", "workspace", "bridge", "proc"):
        Path(P[k]).mkdir(parents=True, exist_ok=True)
    for sub in ("hosted", "artifacts", "incoming"):
        (Path(P["bridge"]) / sub).mkdir(parents=True, exist_ok=True)
    _db([])
    _json(P["cards"], {"cards": []})
    _json(P["fingerprints"], {"reels": {}})
    _json(P["manifest"], {"items": {}})
    _json(P["source_supply"], {"clusters": {}})
    _json(P["filter_queue"], {"items": []})
    _json(P["drive_state"], {"files": {}, "log": []})
    return pre


def _json(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d))


def _db(jobs, arts=()):
    p = Path(DC.PATHS["bridge_db"])
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.unlink()
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE jobs(job_id TEXT PRIMARY KEY, state TEXT, payload TEXT, updated_at REAL, lease_until REAL, checkpoint TEXT)")
    db.execute("CREATE TABLE artifacts(job_id TEXT, name TEXT, path TEXT, sha256 TEXT, size INTEGER)")
    for j in jobs:
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?)", (j[0], j[1], json.dumps(j[2] if len(j) > 2 else {}), j[3] if len(j) > 3 else OLD, None, None))
    for a in arts:
        db.execute("INSERT INTO artifacts VALUES(?,?,?,?,?)", a)
    db.commit()
    db.close()


def _file(p, n=1000, mtime=OLD):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(os.urandom(n))
    os.utime(p, (mtime, mtime))
    return p


def analysed_video(code, handle="h1", text=40, frames=True, fp=True, mtime=OLD):
    v = _file(Path(DC.PATHS["competitors"]) / handle / "videos" / f"{code}.mp4", 5000, mtime)
    if frames:
        _file(Path(DC.PATHS["competitors"]) / handle / "frames" / f"{code}_0.jpg", 50, mtime)
    if fp:
        idx = json.loads(Path(DC.PATHS["fingerprints"]).read_text())
        idx["reels"][code] = {"hash": "x", "frames": 1 if frames else 0, "text_chars": text}
        _json(DC.PATHS["fingerprints"], idx)
    return v


def on(*classes, hold=7, purge=True):   # lights3-1202: deletion after the hold needs its own purge switch (A41 / B30)
    _json(DC.PATHS["config"], {"classes": {c: (c in classes) for c in DC.CLASSES}, "hold_days": hold,
                               "purge": {c: (c in classes and purge) for c in DC.CLASSES}})


def cls(rep, c):
    return rep["classes"][c]


def kept_reasons(rep, c):
    return " | ".join(cls(rep, c)["kept"])


# ---------------------------------------------------------------- 0. shipped config is all OFF
ok("shipped config: every class off, hold 7 days", DC.DEFAULT_CONFIG == {"classes": {"temp": False, "bridge_files": False, "market_videos": False,
                                                                          "sources": False, "our_reels": False}, "hold_days": 7})
pre = fresh("t0")
ok("missing config file reads as all off", not any(DC.config()["classes"].values()))
_json(DC.PATHS["config"], "{not json")
Path(DC.PATHS["config"]).write_text("{not json")
ok("unreadable config reads as all off", not any(DC.config()["classes"].values()))

# ---------------------------------------------------------------- 1. a video with no analysis record is kept
pre = fresh("t1")
on("market_videos")
v_nofp = analysed_video(CODE_A, fp=False)
v_noframes = analysed_video(CODE_B, frames=False)
v_notext = analysed_video(CODE_C, text=0)
r = DC.run(now=NOW)
ok("no fingerprint record: file stays", v_nofp.exists())
ok("no frames: file stays", v_noframes.exists())
ok("no label text in the record: file stays", v_notext.exists())
ok("reasons name the missing record", "no fingerprint" in kept_reasons(r, "market_videos") and "no frames" in kept_reasons(r, "market_videos"),
   kept_reasons(r, "market_videos"))
Path(DC.PATHS["fingerprints"]).write_text("{broken")
v_ok = analysed_video(CODE_D, fp=False)
r = DC.run(now=NOW)
ok("record unreadable: every video stays", v_ok.exists() and v_nofp.exists() and "unreadable" in kept_reasons(r, "market_videos"),
   kept_reasons(r, "market_videos"))

# ---------------------------------------------------------------- 2. a source named by an open card is kept
pre = fresh("t2")
on("sources")
src = _file(Path(DC.PATHS["sources"]) / "C2" / f"acc_{CODE_A}.mp4", 4000)
src2 = _file(Path(DC.PATHS["sources"]) / "C2" / f"acc_{CODE_B}.mp4", 4000)
_json(DC.PATHS["manifest"], {"items": {f"ig:{CODE_A}": {"path": str(src), "clusters": ["C2"], "ec_ids": []},
                                       f"ig:{CODE_B}": {"path": str(src2), "clusters": ["C2"], "ec_ids": []}}})
_json(DC.PATHS["source_supply"], {"clusters": {"C2": {"usable_ids": [], "uses": {CODE_A: {"uses_remaining": 0, "use_count": 4},
                                                                                  CODE_B: {"uses_remaining": 0, "use_count": 4}}}}})
_json(DC.PATHS["cards"], {"cards": [{"id": "C2-EC99", "variants": [], "source_ingredients": {"url": f"https://www.instagram.com/x/reel/{CODE_A}/"}}]})
r = DC.plan(now=NOW)
names = [f["path"] for f in cls(r, "sources")["files"]]
ok("open card names source A: A not eligible", str(src) not in names, names)
ok("used-up source B nobody names: B eligible (control)", str(src2) in names, names)
r = DC.run(now=NOW)
ok("open card's source A stays on disk", src.exists())
ok("reason says an open card names it", "open work" in kept_reasons(r, "sources"), kept_reasons(r, "sources"))
_json(DC.PATHS["source_supply"], {"clusters": {"C2": {"usable_ids": [CODE_B], "uses": {}}}})
src3 = _file(Path(DC.PATHS["sources"]) / "C2" / f"acc_{CODE_C}.mp4", 4000)
r = DC.plan(now=NOW)
ok("a usable (reusable) source is never eligible", not any(CODE_B in f["path"] for f in cls(r, "sources")["files"]))
ok("a file outside the manifest is kept (cannot classify)", not any(CODE_C in f["path"] for f in cls(r, "sources")["files"])
   and "not in the download manifest" in kept_reasons(r, "sources"), kept_reasons(r, "sources"))
_db([("job-run-1", "running", {"source": str(src3)})])
_json(DC.PATHS["manifest"], {"items": {f"ig:{CODE_C}": {"path": str(src3), "clusters": ["C2"], "ec_ids": []}}})
_json(DC.PATHS["source_supply"], {"clusters": {"C2": {"usable_ids": [], "uses": {CODE_C: {"uses_remaining": 0}}}}})
r = DC.run(now=NOW)
ok("a running bridge job names the source: it stays", src3.exists(), kept_reasons(r, "sources"))

# ---------------------------------------------------------------- 3. a file in use is kept
pre = fresh("t3")
on("market_videos")
v = analysed_video(CODE_A)
fh = open(v, "rb")
real = os.readlink(f"/proc/self/fd/{fh.fileno()}")
fake = Path(DC.PATHS["proc"]) / "4242" / "fd"
fake.mkdir(parents=True)
os.symlink(real, fake / "7")
r = DC.run(now=NOW)
ok("held-open video stays", v.exists())
ok("reason: a process has it open", "open by a running process" in kept_reasons(r, "market_videos"), kept_reasons(r, "market_videos"))
fh.close()
shutil.rmtree(Path(DC.PATHS["proc"]) / "4242")
blind = Path(DC.PATHS["proc"]) / "4343" / "fd"
blind.mkdir(parents=True)
os.chmod(blind, 0)
r = DC.run(now=NOW)
os.chmod(blind, 0o700)
ok("open-file check incomplete (a process not readable): run moves nothing", v.exists() and r.get("refused"), r.get("refused"))

# ---------------------------------------------------------------- 4 + 7. healthy case; nothing really deleted before the hold ends
pre = fresh("t4")
on("market_videos", hold=7)
v = analysed_video(CODE_A)
size = v.stat().st_size
r1 = DC.run(now=NOW)
held = list(Path(DC.PATHS["hold"]).rglob(f"{CODE_A}.mp4"))
ok("healthy: analysed, unreferenced, old video is moved off its place", not v.exists() and len(held) == 1, (v.exists(), held))
ok("healthy: the move is logged before and after", [e["ev"] for e in DC._log_rows() if e.get("path") == str(v)][:2] == ["move_start", "move_done"])
ok("healthy: report counts it", cls(r1, "market_videos")["moved"]["count"] == 1 and cls(r1, "market_videos")["moved"]["bytes"] == size)
r2 = DC.run(now=NOW + 3 * DAY)
ok("run again inside the hold: still in the holding folder", bool(held) and held[0].exists())
ok("once only: the second run does not move it again", cls(r2, "market_videos")["moved"]["count"] == 0)
res = DC.restore(str(v), now=NOW + 3 * DAY)
ok("restorable inside the hold: back in place, same bytes", v.exists() and v.stat().st_size == size and res.get("ok"), res)
r3 = DC.run(now=NOW + 4 * DAY)
ok("kept by hand: a restored file is not taken again", v.exists() and "kept by hand" in kept_reasons(r3, "market_videos"), kept_reasons(r3, "market_videos"))
r4 = DC.run(now=NOW + 35 * DAY)
ok("kept-by-hand mark ends after 30 days: moved again", not v.exists())
r5 = DC.run(now=NOW + 39 * DAY)
held = list(Path(DC.PATHS["hold"]).rglob(f"{CODE_A}.mp4"))
ok("4 days after the second move (hold 7): not deleted yet", len(held) == 1)
r6 = DC.run(now=NOW + 43 * DAY)
held = list(Path(DC.PATHS["hold"]).rglob(f"{CODE_A}.mp4"))
ok("healthy: deleted after the hold ends", not held and cls(r6, "market_videos")["deleted"]["count"] == 1, (held, cls(r6, "market_videos")["deleted"]))
ok("frames (the knowledge) are never touched", (Path(DC.PATHS["competitors"]) / "h1" / "frames" / f"{CODE_A}_0.jpg").exists())

# ---------------------------------------------------------------- class off = report only
pre = fresh("t4b")
on()
v = analysed_video(CODE_A)
r = DC.run(now=NOW)
ok("class off: run only reports (eligible 1, moved 0, file stays)", v.exists() and cls(r, "market_videos")["eligible"]["count"] == 1
   and cls(r, "market_videos")["moved"]["count"] == 0)
ok("plan never moves anything even with the class on", (on("market_videos"), DC.plan(now=NOW), v.exists())[2])

# ---------------------------------------------------------------- 5. our Reel is kept without a confirmed Drive copy
pre = fresh("t5")
on("our_reels")
reel = _file(Path(DC.PATHS["workspace"]) / "RV1.mp4", 3000)
pub = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 40 * DAY))
_json(DC.PATHS["cards"], {"cards": [{"id": "EC1", "workspace": {}, "variants": [
    {"id": "RV1", "output": "/api/reel-workspace/media/RV1.mp4", "published_url": "https://www.instagram.com/reel/DxxxxxxxxxX/", "published_at": pub}]}]})
sha = DC._sha(str(reel))
_json(DC.PATHS["drive_state"], {"files": {f"RV1:{sha}": {"at": pub}}, "log": [{"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 3600)),
                                                                         "connected": True, "failed": 3, "uploaded": 0}]})
r = DC.run(now=NOW)
ok("Drive upload failing: our Reel stays", reel.exists(), kept_reasons(r, "our_reels"))
ok("reason names the Drive failure", "Drive" in kept_reasons(r, "our_reels"), kept_reasons(r, "our_reels"))
_json(DC.PATHS["drive_state"], {"files": {}, "log": [{"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 3600)),
                                                      "connected": True, "failed": 0, "uploaded": 1}]})
r = DC.run(now=NOW)
ok("Drive fine but no Drive record of THIS file: stays", reel.exists(), kept_reasons(r, "our_reels"))
_json(DC.PATHS["drive_state"], {"files": {f"RV1:{sha}": {"at": pub}}, "log": [{"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 3600)),
                                                                         "connected": True, "failed": 0, "uploaded": 1}]})
r = DC.run(now=NOW)
ok("control: posted 40 days ago + confirmed Drive copy -> moved", not reel.exists(), kept_reasons(r, "our_reels"))

# ---------------------------------------------------------------- 6. the run cap stops a wrong rule
pre = fresh("t6")
on("market_videos")
DC.MAX_FILES, DC.MAX_BYTES = 5, 10 ** 12
vids = [analysed_video("D" + str(i).zfill(9) + "Z") for i in range(8)]
r = DC.run(now=NOW)
ok("over the file cap: nothing moved", all(p.exists() for p in vids))
ok("over the file cap: run says stop + alarm", r.get("alarm") and "cap" in " ".join(r["alarm"]), r.get("alarm"))
st = DC._read(Path(DC.PATHS["dc_state"], "status.json"), {}) if hasattr(DC, "_read") else {}
ok("alarm written to the status file", st.get("alarm"))
DC.MAX_FILES, DC.MAX_BYTES = 10 ** 6, 10 ** 4
r = DC.run(now=NOW)
ok("over the GB cap: nothing moved + alarm", all(p.exists() for p in vids) and r.get("alarm"))
DC.MAX_FILES, DC.MAX_BYTES = 5000, 20 * 10 ** 9

# ---------------------------------------------------------------- crash half-way: resume from the log
pre = fresh("t7")
on("market_videos")
v = analysed_video(CODE_A)
real_rename = os.rename


def crash(a, b):
    raise KeyboardInterrupt("power cut")


DC._rename = crash
try:
    DC.run(now=NOW)
except KeyboardInterrupt:
    pass
DC._rename = real_rename
ok("crash after log, before move: file still in place", v.exists())
r = DC.run(now=NOW)
evs = [e["ev"] for e in DC._log_rows() if e.get("path") == str(v)]
ok("next run resumes: the open entry is closed (aborted), then moved once", evs[:4] == ["move_start", "move_abort", "move_start", "move_done"], evs)


def crash_after(a, b):
    real_rename(a, b)
    raise KeyboardInterrupt("power cut after the move")


v2 = analysed_video(CODE_B)
DC._rename = crash_after
try:
    DC.run(now=NOW)
except KeyboardInterrupt:
    pass
DC._rename = real_rename
r = DC.run(now=NOW)
evs = [e["ev"] for e in DC._log_rows() if e.get("path") == str(v2)]
ok("crash after the move: next run records it as moved (no second move)", evs == ["move_start", "move_done"], evs)

import errno  # noqa: E402


def exdev(a, b):
    raise OSError(errno.EXDEV, "Invalid cross-device link")


v3 = analysed_video(CODE_C)
DC._rename = exdev
r = DC.run(now=NOW)
DC._rename = real_rename
evs = [e["ev"] for e in DC._log_rows() if e.get("path") == str(v3)]
ok("a move that fails (cross-device): file stays, entry closed as aborted, run finishes", v3.exists() and evs == ["move_start", "move_abort"]
   and "move failed" in kept_reasons(r, "market_videos"), (evs, kept_reasons(r, "market_videos")))

# ---------------------------------------------------------------- one run at a time
pre = fresh("t8")
on("market_videos")
v = analysed_video(CODE_A)
import fcntl  # noqa: E402
Path(DC.PATHS["dc_state"]).mkdir(parents=True, exist_ok=True)
lk = open(Path(DC.PATHS["dc_state"]) / ".lock", "w")
fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
r = DC.run(now=NOW)
ok("second run while one holds the lock: refuses, moves nothing", v.exists() and "another run" in str(r.get("refused")), r)
lk.close()

# ---------------------------------------------------------------- bridge files
pre = fresh("t9")
on("bridge_files")
B = Path(DC.PATHS["bridge"])
hk1, hk2, hk3 = "K" * 32, "L" * 32, "M" * 32
h1 = _file(B / "hosted" / hk1 / "clip.mp4", 2000)
_json(B / "hosted" / hk1 / ".meta.json", {"job_id": "job-a", "expires": NOW - 20 * DAY, "sha256": "s1"})
h2 = _file(B / "hosted" / hk2 / "out.mp4", 2000)
_json(B / "hosted" / hk2 / ".meta.json", {"job_id": "job-a", "expires": NOW - 20 * DAY, "sha256": "s2"})
h3 = _file(B / "hosted" / hk3 / "live.png", 2000)
_json(B / "hosted" / hk3 / ".meta.json", {"job_id": "job-b", "expires": NOW + DAY, "sha256": "s3"})
inc = _file(B / "incoming" / "u1" / "art.mp4", 1500)
art = B / "artifacts" / "job-a" / "art.mp4"
art.parent.mkdir(parents=True)
shutil.copy2(inc, art)
inc2 = _file(B / "incoming" / "u2" / "lonely.mp4", 1500)
os.utime(inc.parent, (OLD, OLD))
os.utime(inc2.parent, (OLD, OLD))
_db([("job-a", "completed", {}, NOW - 30 * DAY), ("job-b", "running", {}, NOW)],
    [("job-a", "art.mp4", str(art), DC._sha(str(art)), art.stat().st_size)])
_json(DC.PATHS["cards"], {"cards": [{"id": "EC1", "variants": [{"id": "RV1", "output": f"https://x/bridge/files/{hk2}/out.mp4", "output_history": ["art.mp4"]}]}]})
r = DC.plan(now=NOW)
el = [f["path"] for f in cls(r, "bridge_files")["files"]]
ok("expired hosted link of a job ended 30 days ago, nobody names it: eligible", str(h1.parent) in el, el)
ok("hosted file a card names (maybe our Reel's only copy): kept", str(h2.parent) not in el, kept_reasons(r, "bridge_files"))
ok("hosted link of a running job: kept", str(h3.parent) not in el)
ok("incoming staging copy identical to its stored artifact: eligible", str(inc.parent) in el, el)
ok("incoming file with no stored artifact: kept", str(inc2.parent) not in el)
ok("the stored artifact itself is not touched by the incoming rule", str(art) not in el)

# ---------------------------------------------------------------- temp
pre = fresh("t10")
on("temp")
t_old = _file(Path(DC.PATHS["tmp"]) / "oldjunk" / "a.bin", 100)
os.utime(t_old.parent, (OLD, OLD))
t_new = _file(Path(DC.PATHS["tmp"]) / "newjunk" / "a.bin", 100, NOW)
t_sys = _file(Path(DC.PATHS["tmp"]) / "systemd-private-abc" / "x", 100)
r = DC.plan(now=NOW)
el = [f["path"] for f in cls(r, "temp")["files"]]
ok("temp entry untouched for 40 days: eligible", str(t_old.parent) in el, el)
ok("temp entry touched today: kept", str(t_new.parent) not in el)
ok("systemd private tmp: never", str(t_sys.parent) not in el)

# ---------------------------------------------------------------- ap1129 STO: roll-out switches (temp_roots, 7-day hold under pressure)
pre = fresh("t10b")
_json(DC.PATHS["config"], {"classes": {c: c == "temp" for c in DC.CLASSES}, "hold_days": 7, "temp_roots": ["tmp"]})
t_sys_old = _file(Path(DC.PATHS["tmp"]) / "oldjunk" / "a.bin", 100)
os.utime(t_sys_old.parent, (OLD, OLD))
t_repo_old = _file(Path(DC.PATHS["repo_tmp"]) / "old-working-file.jsonl", 100)
r = DC.plan(now=NOW)
el = [f["path"] for f in cls(r, "temp")["files"]]
ok("STO temp_roots [tmp]: an old /tmp entry is eligible", str(t_sys_old.parent) in el, el)
ok("STO temp_roots [tmp]: an old entry in the repo's tmp/ is kept", str(t_repo_old) not in el and "not in temp_roots" in kept_reasons(r, "temp"),
   kept_reasons(r, "temp"))
DC.DISK_PCT_HOOK = lambda: 95.0
r1 = DC.run(now=NOW)
ok("STO run: the /tmp entry is moved to the hold, the repo tmp/ file stays", not t_sys_old.parent.exists() and t_repo_old.exists())
r2 = DC.run(now=NOW + 2 * DAY)
held = list(Path(DC.PATHS["hold"]).rglob("a.bin"))
ok("STO disk 95% without short_hold_under_pressure: still held after 2 days (full 7-day hold)", len(held) == 1
   and cls(r2, "temp")["deleted"]["count"] == 0, (held, cls(r2, "temp")["deleted"]))
ok("STO restorable on day 2 under pressure", DC.restore(str(t_sys_old.parent), now=NOW + 2 * DAY).get("ok") and t_sys_old.exists())
pre = fresh("t10c")
_json(DC.PATHS["config"], {"classes": {c: c == "temp" for c in DC.CLASSES}, "hold_days": 7, "short_hold_under_pressure": True,
                           "purge": {"temp": True}})
t_old2 = _file(Path(DC.PATHS["tmp"]) / "oldjunk2" / "a.bin", 100)
os.utime(t_old2.parent, (OLD, OLD))
t_repo2 = _file(Path(DC.PATHS["repo_tmp"]) / "x.bin", 100)
DC.DISK_PCT_HOOK = lambda: 95.0
DC.run(now=NOW)
ok("STO temp_roots absent = both roots (design default)", not t_old2.parent.exists() and not t_repo2.exists())
r3 = DC.run(now=NOW + 2 * DAY)
ok("STO short_hold_under_pressure true: the design's 1-day hold still works when chosen", cls(r3, "temp")["deleted"]["count"] == 2,
   cls(r3, "temp")["deleted"])
DC.DISK_PCT_HOOK = lambda: 50.0

# ---------------------------------------------------------------- 8. map and analysis survive a deleted video (copy of the readers' inputs)
pre = fresh("t11")
comp = pre / "readers" / "competitors"
analysed = []
for i, code in enumerate((CODE_A, CODE_B)):
    _file(comp / "h1" / "videos" / f"{code}.mp4", 3000)
    _file(comp / "h1" / "frames" / f"{code}_thumbnail.jpg", 50)
(comp / "h1" / "videos" / f"{CODE_A}.mp4").unlink()   # the cleaner deleted A's raw video; frames + fingerprint stay
import cluster_intelligence as CI  # noqa: E402  (pinned: called, never edited)
CI.MEDIA_ROOT = comp
vids_i, posters = CI._media_indexes()
item = CI._runtime_media({"url": f"https://www.instagram.com/reel/{CODE_A}/", "label": "kept label", "content_id": f"ig:{CODE_A}"}, vids_i, posters)
ok("analysis read: the Reel still reads (label kept, poster frame kept, video None, no crash)",
   item.get("label") == "kept label" and item.get("poster") and item.get("video") is None and item.get("playable") is False, item)
item_b = CI._runtime_media({"url": f"https://www.instagram.com/reel/{CODE_B}/"}, vids_i, posters)
ok("analysis read control: a Reel with its video still plays", item_b.get("playable") is True, item_b)
import board_data as BD  # noqa: E402
BD.ROOT = pre / "readers"
ok("Board read: a deleted video gives an empty link (the page shows the embed), no crash",
   BD._reel_video("h1", f"https://www.instagram.com/reel/{CODE_A}/") == "", BD._reel_video("h1", f"https://www.instagram.com/reel/{CODE_A}/"))
ok("Board read control: a kept video still gives its link", BD._reel_video("h1", f"https://www.instagram.com/reel/{CODE_B}/").endswith(f"{CODE_B}.mp4"))
# the market map (core/market_space) built on a copy: a fingerprint store + sourcing rows in temp; Reel A's video is gone, its frames stay.
embed_py = ROOT / ".venv-embed" / "bin" / "python"
st_copy = pre / "readers" / "state"
(st_copy / "fingerprints").mkdir(parents=True)
codes = [CODE_A, CODE_B, "DeeeeeeeeeE", "DfffffffffF", "DgggggggggG", "DhhhhhhhhhH"]
_json(st_copy / "sourcing.json", {"reels": {c: {"creator": "cr" + str(i % 3)} for i, c in enumerate(codes)}})
_json(st_copy / "fingerprints" / "index.json", {"schema": "fingerprints.v1", "model_v": "clip-b32+minilm-1", "reels": {c: {"hash": "h", "frames": 1, "text_chars": 10} for c in codes}})
script = f"""
import sys, os, json
os.environ['MARKET_SPACE_STATE_DIR'] = {str(st_copy)!r}
os.environ['FINGERPRINTS_STATE_DIR'] = {str(st_copy)!r}
os.environ['PROOF_FRAMES_ROOT'] = {str(comp)!r}
sys.path.insert(0, {str(ROOT / 'core')!r})
import numpy as np
codes = {codes!r}
img = np.array([[1, 0, 0], [0.99, 0.05, 0], [0.98, 0.1, 0], [0.97, 0.12, 0], [0.99, 0.02, 0.01], [0.98, 0.0, 0.1]], dtype=np.float16)
np.savez({str(st_copy / 'fingerprints' / 'reels.npz')!r}, codes=np.array(codes), img=img, txt=np.zeros((6, 1), np.float16),
         has_img=np.ones(6, bool), has_txt=np.zeros(6, bool))
import market_space as MS, fingerprints as FP
assert str(MS.STATE).startswith({str(pre)!r}) and str(FP.STATE).startswith({str(pre)!r}), (MS.STATE, FP.STATE)
res = MS.build('reel', now='2026-11-29T00:00:00Z')
members = sorted(x for g in res['groups'].values() for x in g.get('members') or [])
print(json.dumps({{'groups': len(res['groups']), 'has_A': '{CODE_A}' in members, 'n': len(members)}}))
"""
import subprocess  # noqa: E402
if embed_py.exists():
    out = subprocess.run([str(embed_py), "-c", script], capture_output=True, text=True, timeout=300, cwd=str(pre))
    try:
        got = json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        got = {"err": (out.stderr or "")[-600:]}
    ok("market map build on the copy: Reel A (video deleted) is still placed on the map", got.get("has_A") is True and got.get("groups", 0) >= 1, got)
    ok("market map build wrote only inside the temp copy", (st_copy / "market_space.json").exists())
else:
    ok(".venv-embed present for the map build", False, str(embed_py))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'ALL OK' if not bad else 'FAILED: ' + str(len(bad))}")
sys.exit(1 if bad else 0)
