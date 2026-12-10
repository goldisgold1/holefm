"""disk_clean: the ONE disk cleaner for the hole.fm server (ap1129 CLN, built from /root/ap1129/CLN/DESIGN.md; owner Nov 29: "use our
skills and design this", then yes to building it and to automatic deleting on its rules). Shipped DRY: every class switch is OFF.

Rule: keep the knowledge (fingerprints, frames, labels, readings, records: small), remove only raw files (large, re-fetchable or
copies) and only when the class's OWNER RECORD says "finished with it" AND nothing open names the file. Unsure, record missing or
record unreadable = keep (refuse, never guess).

Classes (switch per class in state/disk_clean.json; absent / unreadable / not exactly true = off):
  temp           /tmp and the repo's tmp/ top-level entries untouched for 3 days (no sockets / pipes, never systemd-private-*,
                 tmux, X11, ssh-*); pip / npm caches untouched for 14 days. Owner: none (age only).
  bridge_files   /var/lib/dot-bridge: hosted/<key>/ (owner: the link's .meta.json + the job row: link expired AND job ended
                 >= 14 d (failed / blocked 21 d) AND no card or open record names the link, unless every file is a sha-identical
                 copy of the job's stored artifact); incoming/<uuid>/ (staging copies: every file sha-identical to a stored
                 artifact of the bridge's artifacts table, 3 d old); artifacts/<job>/<video> (job ended >= 14 d, not a *-final.mp4
                 (that is "our_reels"), not the stored copy of a link a card names, not named by open work). Images and text stay.
  market_videos  competitors/<h>/videos/<code>.* and outputs/collected/* (owner: the analysis record: frames saved, a
                 fingerprint row with frames, a label (state/reel_labels.json or label text in the fingerprint); 14 d after the
                 newest frame). Frames, metadata and fingerprints are never touched.
  sources        /var/lib/reel-sources files of the download manifest (owner: the card / cluster records: not usable in ANY
                 cluster (state/source_supply.json usable_ids), used up (uses_remaining 0) or rejected / expired / unavailable
                 in the filter queue, every EC card that used it closed (deleted, or all its RVs posted and read 72 h ago),
                 14 d old) and /var/lib/qual-bank/batches/* (old partial output per core/qual_flow) that no record names.
                 Bank masters (QB-*/) and qual-bank/copies/ (live qualification copies) are never candidates.
  our_reels      finished Reels: uploads/reel-workspace/<file>, bridge artifacts/*/<rv>-final.mp4, worker work/*/output/
                 <rv>-final.mp4 (owner: the post record (published_url + published_at >= 30 d) AND the Drive record
                 (/var/lib/holefm-drive/uploaded.json has rv:sha of THIS file) AND Drive's last run connected, 0 failed, < 48 h).
Reference check for every class (any hit = keep): open EC cards, bridge jobs that are not ended (any state but completed /
failed / cancelled / blocked) or are leased, live tests (campaigns without final_read_at), the work records (autopost, wake items,
upscale / stitch / Higgsfield steps, source packs, media autoclean, repost pipeline, work planning, handoff rescue, qual flow,
qual bank), the Analyst's open card + the filter queue's pending / recommended rows, the owner keep list (state/media_keep.json),
"kept by hand" marks, and every file a running process holds open (/proc/*/fd, cwd). If any process's fds cannot be read the
open-file check is incomplete and `run` moves nothing.

Modes:  python -m core.disk_clean plan [--report PATH]   read only: per class count + GB eligible, GB kept and why
        python -m core.disk_clean run                    moves eligible files of switched-on classes to the holding folder
                                                         (same disk); deletes held files after hold_days ONLY for a class whose
                                                         purge switch is exactly true (lights3-1202, decision A41 / B30: emptying
                                                         the holding folder is permanent and stays Vincent's yes; absent = off,
                                                         past-hold files wait and are counted as waiting_purge); off classes only
                                                         report
        python -m core.disk_clean restore PATH           puts a held file back and marks it "kept by hand" for 30 days
        python -m core.disk_clean status
Limits: one run at a time (flock), nice 15 + idle IO, at most MAX_BYTES (20 GB) or MAX_FILES (5,000) moved per run: a run whose
switched-on eligible set is larger moves NOTHING and raises an alarm (that many means a rule is wrong). Every move is logged
before it happens (move_start) and after (move_done); the next run closes an open entry from what is on disk. Once only: a file
(key path + size + mtime) is moved once. Disk over 90%: the hold of the throwaway classes (temp, bridge_files) shortens to 1 day
ONLY when state/disk_clean.json has "short_hold_under_pressure": true (ap1129 STO: off, every file waits the full hold_days);
over 80%: an alarm. "temp_roots": ["tmp"] limits the temp class to /tmp (+ package caches); absent = /tmp and the repo's tmp/. Drive not working: our_reels moves nothing. State: /var/lib/holefm-diskclean/ (log.jsonl, status.json,
report.json, kept_by_hand.json, hold/). Every path is in PATHS and moves under one prefix with configure(prefix=...) (tests).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DAY = 86400
CLASSES = ("temp", "bridge_files", "market_videos", "sources", "our_reels")
THROWAWAY = ("temp", "bridge_files")
TEMP_ROOTS = ("tmp", "repo_tmp")   # ap1129 STO: config "temp_roots" picks which of these the temp class may take (absent = both)
DEFAULT_CONFIG = {"classes": {c: False for c in CLASSES}, "hold_days": 7}
MAX_BYTES = 20 * 10 ** 9      # TARGET (design): more in one run = a rule is wrong
MAX_FILES = 5000              # TARGET (design)
KEPT_BY_HAND_DAYS = 30
TEMP_DAYS, CACHE_DAYS = 1, 14   # disk-1203 (Vincent Dec 3 "ok fix"): builders leave ~10 GB of test copies in /tmp within 2 days; 3 days filled the disk to 91%
BRIDGE_DAYS = {"completed": 14, "cancelled": 14, "failed": 21, "blocked": 21}
MARKET_DAYS, SOURCE_DAYS, INCOMING_DAYS = 14, 14, 3
OURS_DAYS, READ_H, DRIVE_FRESH_H = 30, 72, 48
ALARM_PCT, PRESSURE_PCT = 80, 90
VIDEO = {".mp4", ".mov", ".m4v", ".webm"}
CODE = re.compile(r"^([A-Za-z0-9_-]{11})(?=$|[_.])")
TMP_NEVER = re.compile(r"^(systemd-private-.*|snap-private-tmp|\.X.*|\.ICE-unix|\.font-unix|\.XIM-unix|\.Test-unix|tmux-.*|"
                       r"xvfb-run\..*|\.s\.PGSQL.*|ssh-.*|pulse-.*|\.lock.*|.*\.sock|.*\.pid)$")
DISK_PCT_HOOK = None          # tests: fn() -> float
_rename = os.rename           # tests: replaced to simulate a crash around the move

REPO = "/home/admin/reels-expert"
_DEFAULTS = {
    "repo": REPO,
    "state": f"{REPO}/state",
    "config": f"{REPO}/state/disk_clean.json",
    "keep": f"{REPO}/state/media_keep.json",
    "cards": f"{REPO}/state/episode_cards.json",
    "fingerprints": f"{REPO}/state/fingerprints/index.json",
    "reel_labels": f"{REPO}/state/reel_labels.json",
    "history": f"{REPO}/state/history.json",
    "source_supply": f"{REPO}/state/source_supply.json",
    "filter_queue": f"{REPO}/state/source_filter_queue.json",
    "source_fit": f"{REPO}/state/source_video_fit.json",
    "campaigns": f"{REPO}/state/campaigns.json",
    "competitors": f"{REPO}/competitors",
    "collected": f"{REPO}/outputs/collected",
    "workspace": f"{REPO}/uploads/reel-workspace",
    "repo_tmp": f"{REPO}/tmp",
    "tmp": "/tmp",
    "pip_root": "/root/.cache/pip",
    "pip_admin": "/home/admin/.cache/pip",
    "pip_reels": "/home/reels/.cache/pip",
    "npm_admin": "/home/admin/.npm/_cacache",
    "bridge": "/var/lib/dot-bridge",
    "bridge_db": "/var/lib/dot-bridge/queue.sqlite",
    "work": "/home/reels/.dot-bridge/work",
    "sources": "/var/lib/reel-sources",
    "manifest": "/var/lib/reel-sources/manifest.json",
    "qual_bank": "/var/lib/qual-bank",
    "drive_state": "/var/lib/holefm-drive/uploaded.json",
    "dc_state": "/var/lib/holefm-diskclean",
    "hold": "/var/lib/holefm-diskclean/hold",
    "proc": "/proc",
    "disk_probe": "/",
}
# open-work records (a name found in one of these = keep). Logs (*.jsonl), readings and analysis stores are NOT here: being
# named by knowledge does not make a raw file needed.
WORK_RECORDS = ("autopost.json", "wake_items.json", "rv_upscale.json", "prepub_stitch.json", "higgsfield_step.json",
                "source_packs.json", "media_autoclean.json", "repost_pipeline.json", "work_planning.json", "handoff_rescue.json",
                "qual_flow.json", "qual_bank.json", "qual_batch_default.json", "bridge_masters.json")
PATHS: dict = {}


def configure(prefix: str = "") -> dict:
    """Every path the cleaner reads or writes, all under one prefix ('' = live). Tests pass a temp dir."""
    PATHS.clear()
    PATHS.update({k: (prefix.rstrip("/") + v) if prefix else v for k, v in _DEFAULTS.items()})
    return PATHS


configure(os.environ.get("DC_PREFIX", ""))


def P(k: str) -> Path:
    return Path(PATHS[k])


# ------------------------------------------------------------------ small helpers
def _read(p, default=None, strict: bool = False):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        if strict:
            raise
        return default
    except (OSError, ValueError):
        if strict:
            raise
        return default


def _save(p, data) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix="." + p.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, p)


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _ts(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    from datetime import datetime, timezone
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while c := fh.read(1 << 20):
            h.update(c)
    return h.hexdigest()


def _tree(p: Path) -> tuple[int, float, int, bool]:
    """(bytes, newest mtime, files, has_special) for a file or folder; symlinks are not followed."""
    try:
        st = os.lstat(p)
    except OSError:
        return 0, 0.0, 0, False
    import stat as S
    if not S.S_ISDIR(st.st_mode):
        return st.st_size, st.st_mtime, 1, not (S.S_ISREG(st.st_mode) or S.S_ISLNK(st.st_mode))
    tot, newest, n, special = 0, st.st_mtime, 0, False
    for dp, dn, fn in os.walk(p, followlinks=False):
        for f in fn + dn:
            try:
                s = os.lstat(os.path.join(dp, f))
            except OSError:
                continue
            newest = max(newest, s.st_mtime)
            if S.S_ISSOCK(s.st_mode) or S.S_ISFIFO(s.st_mode) or S.S_ISCHR(s.st_mode) or S.S_ISBLK(s.st_mode):
                special = True
            if f in fn:
                tot += s.st_size
                n += 1
    return tot, newest, n, special


def config() -> dict:
    raw = _read(P("config"), {})
    if not isinstance(raw, dict):
        raw = {}
    cl = raw.get("classes") if isinstance(raw.get("classes"), dict) else {}
    try:
        hold = max(1, int(raw.get("hold_days", 7)))
    except (TypeError, ValueError):
        hold = 7
    roots = raw.get("temp_roots")
    roots = [r for r in roots if r in TEMP_ROOTS] if isinstance(roots, list) else list(TEMP_ROOTS)
    # ap1129 STO (owner Nov 29, roll-out rule "everything still goes through the 7-day hold folder"): the design's 1-day hold
    # under disk pressure is used only when the config says exactly true; absent / anything else = the full hold_days.
    pg = raw.get("purge") if isinstance(raw.get("purge"), dict) else {}   # lights3-1202 (A41 / B30): its own switch, default off
    return {"classes": {c: cl.get(c) is True for c in CLASSES}, "hold_days": hold, "temp_roots": roots,
            "short_hold_under_pressure": raw.get("short_hold_under_pressure") is True,
            "purge": {c: pg.get(c) is True for c in CLASSES}}


def disk_pct() -> float:
    if DISK_PCT_HOOK:
        return float(DISK_PCT_HOOK())
    st = os.statvfs(PATHS["disk_probe"])
    return round(100 - 100 * st.f_bavail / st.f_blocks, 1)


# ------------------------------------------------------------------ the reference check
class Refs:
    """Names found in open work + files open in running processes. Built once per run."""
    TOK_FILE = re.compile(r"([A-Za-z0-9_.\-]+\.(?:mp4|mov|m4v|webm|png|jpe?g|webp))", re.I)
    TOK_CODE = re.compile(r"(?:/reels?/|/p/|/tv/|ig:|\")([A-Za-z0-9_-]{11})(?=[/\"?#_.]|$)")
    TOK_KEY = re.compile(r"/bridge/files/([A-Za-z0-9_-]{20,})/")
    TOK_JOB = re.compile(r"(job-[A-Za-z0-9_.-]{3,120})")

    def __init__(self, now: float):
        self.now = now
        self.names: dict[str, str] = {}      # file basename -> record that names it
        self.codes: dict[str, str] = {}      # Instagram code -> record
        self.keys: dict[str, str] = {}       # hosted key -> record
        self.jobs: dict[str, str] = {}       # bridge job id -> record
        self.card_keys: set[str] = set()     # hosted keys named by ANY card (open or closed): maybe our Reel's only copy
        self.card_names: set[str] = set()    # basenames named by ANY card variant output
        self.errors: list[str] = []
        self.open_paths: set[str] = set()
        self.open_complete = True
        self.cards: dict[str, dict] = {}
        self.keep = set()
        self.by_hand = {}
        self._build()

    def _add(self, text: str, where: str) -> None:
        for rx, store in ((self.TOK_FILE, self.names), (self.TOK_CODE, self.codes), (self.TOK_KEY, self.keys), (self.TOK_JOB, self.jobs)):
            for m in rx.findall(text):
                store.setdefault(m, where)

    def _build(self) -> None:
        now = self.now
        try:
            cards = (_read(P("cards"), strict=True) or {}).get("cards") or []
        except FileNotFoundError:
            cards = []
        except (OSError, ValueError) as e:
            self.errors.append(f"cards unreadable: {type(e).__name__}")
            cards = []
        for c in cards:
            if not isinstance(c, dict):
                continue
            self.cards[str(c.get("id"))] = c
            txt = json.dumps(c.get("variants") or [])
            self.card_keys |= set(self.TOK_KEY.findall(txt))
            self.card_names |= set(self.TOK_FILE.findall(txt))
            if card_open(c, now):
                self._add(json.dumps(c), f"open card {c.get('id')}")
        try:
            for row in bridge_jobs().values():
                if row["state"] not in BRIDGE_DAYS or (row["lease_until"] or 0) > now:
                    self._add(f"{row['job_id']} {row['payload'] or ''} {row['checkpoint'] or ''}", f"bridge job {row['job_id']} ({row['state']})")
        except Exception as e:  # noqa: BLE001
            self.errors.append(f"bridge jobs unreadable: {type(e).__name__}")
        for c in (_read(P("campaigns"), {}) or {}).get("campaigns") or []:
            if isinstance(c, dict) and not c.get("final_read_at"):
                self._add(json.dumps(c), f"live test {c.get('id')}")
        for name in WORK_RECORDS:
            p = P("state") / name
            if not p.exists():
                continue
            try:
                self._add(p.read_text(encoding="utf-8", errors="replace"), f"work record {name}")
            except OSError as e:
                self.errors.append(f"{name} unreadable: {type(e).__name__}")
        q = _read(P("filter_queue"), {}) or {}
        for it in q.get("items") or []:
            if isinstance(it, dict) and it.get("status") in ("pending", "recommended"):
                self._add(json.dumps(it), f"Analyst queue ({it.get('status')})")
        svf = _read(P("source_fit"), {}) or {}
        for code in (((svf.get("analyst_cards") or {}).get("open") or {}).get("codes") or []):
            self.codes.setdefault(str(code), "Analyst open card")
        self.keep = set((_read(P("keep"), {}) or {}).get("keep") or [])
        self.by_hand = {k: v for k, v in ((_read(P("dc_state") / "kept_by_hand.json", {}) or {}).get("paths") or {}).items()
                        if float(v or 0) > now}
        self._open_files()

    def _open_files(self) -> None:
        proc = P("proc")
        try:
            pids = [d for d in os.listdir(proc) if d.isdigit()]
        except OSError:
            self.open_complete = False
            return
        for pid in pids:
            base = proc / pid
            try:
                fds = os.listdir(base / "fd")
            except FileNotFoundError:
                continue      # the process ended
            except OSError:
                self.open_complete = False
                continue
            for fd in fds:
                try:
                    self.open_paths.add(os.readlink(base / "fd" / fd))
                except OSError:
                    pass
            try:
                self.open_paths.add(os.readlink(base / "cwd"))
            except OSError:
                pass

    def why(self, path: Path, code: str | None = None, key: str | None = None, job: str | None = None) -> str | None:
        """The reason to keep this unit (file or folder), or None when nothing open names it."""
        s = str(path)
        if any(o == s or o.startswith(s + "/") for o in self.open_paths):
            return "open by a running process"
        if s in self.by_hand:
            return "kept by hand (restored)"
        rel = s[len(PATHS["repo"]) + 1:] if s.startswith(PATHS["repo"] + "/") else s
        if rel in self.keep or s in self.keep:
            return "on the owner's keep list"
        names = [path.name] if path.suffix else []
        if not path.suffix and path.is_dir():
            try:
                names = [n for n in os.listdir(path)][:50]
            except OSError:
                names = []
        for n in names:
            if n in self.names:
                return f"named by open work ({self.names[n].split(' ')[0]} {self.names[n].split(' ', 1)[-1][:40]})"
        if code and code in self.codes:
            return f"named by open work ({self.codes[code][:60]})"
        if key and key in self.keys:
            return f"named by open work ({self.keys[key][:60]})"
        if job and job in self.jobs:
            return f"named by open work ({self.jobs[job][:60]})"
        return None


def card_open(c: dict, now: float) -> bool:
    """A card is closed when its workspace was deleted, or it has RVs and every RV is posted and its 72 h read is past."""
    if (c.get("workspace") or {}).get("deleted_at"):
        return False
    vs = [v for v in c.get("variants") or [] if isinstance(v, dict)]
    if not vs:
        return True
    for v in vs:
        at = _ts(v.get("published_at"))
        if not (v.get("published_url") and at and at + READ_H * 3600 <= now):
            return True
    return False


_JOBS: dict = {}


def bridge_jobs() -> dict:
    """job_id -> row (state, updated_at, lease_until, payload, checkpoint) from the bridge queue, read-only. Raises when unreadable."""
    db = sqlite3.connect(f"file:{PATHS['bridge_db']}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        return {r["job_id"]: dict(r) for r in db.execute("SELECT job_id, state, updated_at, lease_until, payload, checkpoint FROM jobs")}
    finally:
        db.close()


def bridge_artifacts() -> dict:
    db = sqlite3.connect(f"file:{PATHS['bridge_db']}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    out: dict = {}
    try:
        for r in db.execute("SELECT job_id, name, path, sha256, size FROM artifacts"):
            out.setdefault(r["job_id"], {})[r["name"]] = dict(r)
    finally:
        db.close()
    return out


# ------------------------------------------------------------------ the classes: each yields eligible units and kept units
class Tally:
    def __init__(self, cls: str):
        self.cls = cls
        self.eligible: list[dict] = []
        self.kept: dict[str, dict] = {}

    def keep(self, reason: str, size: int = 0, n: int = 1) -> None:
        k = self.kept.setdefault(reason, {"count": 0, "bytes": 0})
        k["count"] += n
        k["bytes"] += size

    def take(self, path: Path, size: int, why: str, mtime: float | None = None) -> None:
        if mtime is None:
            try:
                mtime = os.lstat(path).st_mtime
            except OSError:
                return
        self.eligible.append({"path": str(path), "bytes": size, "mtime": mtime, "why": why})


def _job_ended(row, now: float) -> str | None:
    """None when the job ended long enough ago, else the reason to keep."""
    if not row:
        return "no bridge job row"
    days = BRIDGE_DAYS.get(row["state"])
    if days is None:
        return f"bridge job still {row['state']}"
    if (row["lease_until"] or 0) > now:
        return "bridge job still leased"
    try:
        upd = float(row["updated_at"] or 0)
    except (TypeError, ValueError):
        return "bridge job times unreadable"
    if not upd or now - upd < days * DAY:
        return f"bridge job ended under {days} days ago"
    return None


def c_temp(t: Tally, refs: Refs, now: float) -> None:
    roots = config()["temp_roots"]
    for root_k in TEMP_ROOTS:
        root = P(root_k)
        if root_k not in roots:   # ap1129 STO: e.g. the repo's tmp/ holds old working files: kept until switched on
            if root.exists():
                t.keep(f"{root} not in temp_roots (kept)", _tree(root)[0])
            continue
        try:
            entries = sorted(os.listdir(root))
        except OSError:
            continue
        for e in entries:
            p = root / e
            size, newest, _, special = _tree(p)
            if TMP_NEVER.match(e):
                t.keep("system temp (never)", size)
            elif os.path.islink(p):
                t.keep("symlink", size)
            elif special:
                t.keep("holds a socket or pipe", size)
            elif now - newest < TEMP_DAYS * DAY:
                t.keep(f"touched in the last {TEMP_DAYS} days", size)
            elif (w := refs.why(p)):
                t.keep(w, size)
            else:
                t.take(p, size, f"temp entry untouched {round((now - newest) / DAY)} days", os.lstat(p).st_mtime)
    for k in ("pip_root", "pip_admin", "pip_reels", "npm_admin"):
        p = P(k)
        if not p.exists():
            continue
        size, newest, _, special = _tree(p)
        if special or now - newest < CACHE_DAYS * DAY:
            t.keep(f"package cache used in the last {CACHE_DAYS} days", size)
        elif (w := refs.why(p)):
            t.keep(w, size)
        else:
            t.take(p, size, f"package cache untouched {round((now - newest) / DAY)} days", os.lstat(p).st_mtime)


def c_bridge(t: Tally, refs: Refs, now: float) -> None:
    B = P("bridge")
    try:
        jobs, arts = bridge_jobs(), bridge_artifacts()
    except Exception as e:  # noqa: BLE001
        for sub in ("hosted", "incoming", "artifacts"):
            t.keep(f"bridge job list unreadable ({type(e).__name__})", _tree(B / sub)[0])
        return
    art_by_name = {}
    for job, d in arts.items():
        for n, a in d.items():
            art_by_name.setdefault((n, a["size"]), []).append(a)
    protected_art = set()    # (job, name) the stored copy of a hosted link a card names (reel_post's fallback)
    hosted = B / "hosted"
    for key in sorted(os.listdir(hosted)) if hosted.is_dir() else []:
        d = hosted / key
        size, newest, nfiles, _ = _tree(d)
        meta = _read(d / ".meta.json")
        if not isinstance(meta, dict) or "expires" not in meta:
            t.keep("hosted: no readable link record", size)
            continue
        files = [f for f in (os.listdir(d) if d.is_dir() else []) if not f.startswith(".")]
        if key in refs.card_keys:
            for f in files:
                protected_art.add((meta.get("job_id"), f))
        try:
            exp = float(meta["expires"])
        except (TypeError, ValueError):
            t.keep("hosted: no readable link record", size)
            continue
        if now <= exp:
            t.keep("hosted: link still live", size)
            continue
        why = _job_ended(jobs.get(meta.get("job_id")), now)
        if why:
            t.keep(f"hosted: {why}", size)
            continue
        dup = bool(files) and all((arts.get(meta.get("job_id")) or {}).get(f, {}).get("sha256") == meta.get("sha256")
                                  and Path((arts[meta["job_id"]][f]["path"])).is_file() for f in files)
        if key in refs.card_keys and not dup:
            t.keep("hosted: a card names this link (may be our Reel's only copy)", size)
            continue
        w = refs.why(d, key=key, job=None)
        if w and not (dup and w.startswith("named by open work")):
            t.keep(f"hosted: {w}", size)
            continue
        t.take(d, size, "hosted link expired, job ended" + (", same file kept as the job's artifact" if dup else ", no record names it"),
               os.lstat(d).st_mtime)
    inc = B / "incoming"
    for u in sorted(os.listdir(inc)) if inc.is_dir() else []:
        d = inc / u
        size, newest, nfiles, special = _tree(d)
        if now - newest < INCOMING_DAYS * DAY:
            t.keep(f"incoming: written in the last {INCOMING_DAYS} days", size)
            continue
        files = []
        for dp, _, fn in os.walk(d):
            files += [Path(dp) / f for f in fn]
        good = bool(files) and not special
        for f in files if good else []:
            try:
                sz = f.stat().st_size
            except OSError:
                good = False
                break
            cands = [a for a in art_by_name.get((f.name, sz), []) if Path(a["path"]).is_file()]
            if not cands:
                good = False
                break
            h = _sha(str(f))
            if not any(a["sha256"] == h for a in cands):
                good = False
                break
        if not good:
            t.keep("incoming: not an exact copy of a stored artifact", size)
            continue
        if (w := refs.why(d)) and w.startswith("open by"):
            t.keep(f"incoming: {w}", size)
            continue
        t.take(d, size, "incoming staging copy; the bridge stored the same bytes as the job's artifact", os.lstat(d).st_mtime)
    A = B / "artifacts"
    for job in sorted(os.listdir(A)) if A.is_dir() else []:
        jd = A / job
        if not jd.is_dir():
            continue
        why_job = _job_ended(jobs.get(job), now)
        for f in sorted(os.listdir(jd)):
            p = jd / f
            try:
                size = os.lstat(p).st_size
            except OSError:
                continue
            if p.suffix.lower() not in VIDEO or not p.is_file() or p.is_symlink():
                t.keep("artifacts: images, reports and text stay (Story feeds and job pages read them)", size)
            elif f.endswith("-final.mp4"):
                t.keep("artifacts: a finished Reel (class our_reels decides)", size)
            elif why_job:
                t.keep(f"artifacts: {why_job}", size)
            elif (job, f) in protected_art:
                t.keep("artifacts: the stored copy of a link a card names", size)
            elif f in refs.card_names:
                t.keep("artifacts: a card names this file", size)
            elif (w := refs.why(p, job=job)):
                t.keep(f"artifacts: {w}", size)
            else:
                t.take(p, size, "intermediate video of a job that ended; no card or open work names it")


def _frames_index() -> dict:
    """code -> (count, newest mtime) over competitors/*/frames/<code>_*.jpg (one listing per handle)."""
    out: dict = {}
    root = P("competitors")
    for h in os.listdir(root) if root.is_dir() else []:
        fd = root / h / "frames"
        try:
            names = os.listdir(fd)
        except OSError:
            continue
        for n in names:
            m = re.match(r"^([A-Za-z0-9_-]{11})_", n)
            if not m:
                continue
            try:
                mt = os.lstat(fd / n).st_mtime
            except OSError:
                continue
            c, x = out.get(m.group(1), (0, 0.0))
            out[m.group(1)] = (c + 1, max(x, mt))
    return out


def c_market(t: Tally, refs: Refs, now: float) -> None:
    vids = []
    comp = P("competitors")
    for h in sorted(os.listdir(comp)) if comp.is_dir() else []:
        vd = comp / h / "videos"
        for f in sorted(os.listdir(vd)) if vd.is_dir() else []:
            vids.append((vd / f, None))
    col = P("collected")
    hist = _read(P("history"), [])
    rows = hist if isinstance(hist, list) else (hist or {}).get("history") or (hist or {}).get("entries") or []
    src = {Path(str(e.get("final") or "")).name: str(e.get("source") or "") for e in rows if isinstance(e, dict) and e.get("final")}
    for f in sorted(os.listdir(col)) if col.is_dir() else []:
        vids.append((col / f, src.get(f)))
    try:
        fp = (_read(P("fingerprints"), strict=True) or {}).get("reels")
        if not isinstance(fp, dict):
            raise ValueError("no reels map")
    except FileNotFoundError:
        fp = {}
    except (OSError, ValueError):
        for p, _ in vids:
            t.keep("analysis record unreadable (fingerprints index)", _size(p))
        return
    labels = (_read(P("reel_labels"), {}) or {}).get("labels") or {}
    frames = _frames_index()
    for p, srcname in vids:
        size = _size(p)
        if p.suffix.lower() not in VIDEO or not p.is_file() or p.is_symlink():
            t.keep("not a video file", size)
            continue
        m = CODE.match(p.stem) or (CODE.match(Path(srcname).stem) if srcname else None)
        if not m:
            t.keep("no Instagram code (no embed to fall back on)", size)
            continue
        code = m.group(1)
        nfr, fr_at = frames.get(code, (0, 0.0))
        row = fp.get(code)
        if not nfr:
            t.keep("analysis not done: no frames saved", size)
        elif not isinstance(row, dict):
            t.keep("analysis not done: no fingerprint", size)
        elif not int(row.get("frames") or 0):
            t.keep("analysis not done: fingerprint has no frames", size)
        elif code not in labels and not int(row.get("text_chars") or 0):
            t.keep("analysis not done: no label", size)
        elif now - fr_at < MARKET_DAYS * DAY:
            t.keep(f"analysed under {MARKET_DAYS} days ago", size)
        elif (w := refs.why(p, code=code)):
            t.keep(w, size)
        else:
            t.take(p, size, f"analysed {round((now - fr_at) / DAY)} days ago (frames + fingerprint + label kept)")


def _size(p: Path) -> int:
    try:
        return os.lstat(p).st_size
    except OSError:
        return 0


def c_sources(t: Tally, refs: Refs, now: float) -> None:
    S = P("sources")
    try:
        man = (_read(P("manifest"), strict=True) or {}).get("items") or {}
        sup = (_read(P("source_supply"), strict=True) or {}).get("clusters")
        if not isinstance(sup, dict):
            raise ValueError("no clusters")
        q = {}
        for it in (_read(P("filter_queue"), strict=True) or {}).get("items") or []:
            c = str(it.get("content_id") or "")
            q[c.split(":", 1)[-1]] = it.get("status")
    except (OSError, ValueError) as e:
        t.keep(f"source records unreadable ({type(e).__name__})", _tree(S)[0])
        return
    usable = set()
    for cl in sup.values():
        usable |= set((cl or {}).get("usable_ids") or [])
    by_path = {}
    for k, it in man.items():
        if isinstance(it, dict) and it.get("path"):
            by_path[str(it["path"])] = (k.split(":", 1)[-1], it)
    for dp, dn, fn in os.walk(S):
        dn[:] = [d for d in dn if d not in ("frames",)]
        for f in fn:
            p = Path(dp) / f
            size = _size(p)
            if p.suffix.lower() not in VIDEO:
                t.keep("not a video (frames, packs, manifest)", size)
                continue
            hit = by_path.get(str(p))
            if not hit:
                t.keep("not in the download manifest (cannot classify)", size)
                continue
            code, it = hit
            clusters = [str(c).upper() for c in it.get("clusters") or []]
            if code in usable:
                t.keep("still usable in a cluster (reusable source)", size)
                continue
            done = []
            for c in clusters or ["?"]:
                uses = ((sup.get(c) or {}).get("uses") or {}).get(code)
                done.append((isinstance(uses, dict) and int(uses.get("uses_remaining", 1) or 0) == 0)
                            or q.get(code) in ("rejected", "expired", "unavailable"))
            if not all(done):
                t.keep("not finished in every cluster (not used up / rejected)", size)
                continue
            ecs = [str(e) for e in it.get("ec_ids") or []]
            missing = [e for e in ecs if e not in refs.cards]
            if missing:
                t.keep("an EC card that used it is not on record", size)
                continue
            if any(card_open(refs.cards[e], now) for e in ecs):
                t.keep("an EC card that used it is still open", size)
                continue
            if now - os.lstat(p).st_mtime < SOURCE_DAYS * DAY:
                t.keep(f"fetched under {SOURCE_DAYS} days ago", size)
                continue
            if (w := refs.why(p, code=code)):
                t.keep(w, size)
                continue
            t.take(p, size, "source finished in every cluster, its cards closed; Instagram still has it")
    qb = P("qual_bank")
    names_qb = set()
    for n in ("qual_flow.json", "qual_bank.json"):
        try:
            names_qb |= set(Refs.TOK_FILE.findall((P("state") / n).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    for dp, dn, fn in os.walk(qb) if qb.is_dir() else []:
        rel = Path(dp).relative_to(qb).parts
        for f in fn:
            p = Path(dp) / f
            size = _size(p)
            if not rel or rel[0] != "batches":
                t.keep("qualification bank master or live copy (never)", size)
            elif p.suffix.lower() not in VIDEO:
                t.keep("qualification batch log", size)
            elif f in names_qb:
                t.keep("qualification record names it", size)
            elif now - os.lstat(p).st_mtime < SOURCE_DAYS * DAY:
                t.keep(f"qualification batch under {SOURCE_DAYS} days old", size)
            elif (w := refs.why(p)):
                t.keep(w, size)
            else:
                t.take(p, size, "old partial qualification output (qual_flow builds copies/ now); no record names it")


def drive_ok(now: float) -> tuple[bool, str, dict]:
    d = _read(P("drive_state"))
    if not isinstance(d, dict):
        return False, "Drive upload record unreadable", {}
    last = (d.get("log") or [None])[-1] or {}
    at = _ts(last.get("at"))
    if not last.get("connected"):
        return False, "Drive not connected (no confirmed copy anywhere off the server)", d
    if int(last.get("failed") or 0):
        return False, f"Drive upload failing ({last.get('failed')} failed on the last logged run, {str(last.get('at'))[:10]})", d
    if not at or now - at > DRIVE_FRESH_H * 3600:
        return False, f"no Drive upload run in the last {DRIVE_FRESH_H} h", d
    return True, "", d


def c_ours(t: Tally, refs: Refs, now: float) -> None:
    ok, why_drive, d = drive_ok(now)
    files = (d.get("files") or {}) if isinstance(d, dict) else {}
    on_drive = {}
    for k in files:
        rv, _, sha = str(k).partition(":")
        on_drive.setdefault(rv, set()).add(sha)
    posted = {}    # basename -> (rv_id, published_at)
    for c in refs.cards.values():
        for v in c.get("variants") or []:
            o = str(v.get("output") or "")
            at = _ts(v.get("published_at"))
            if v.get("published_url") and at:
                posted[o.rsplit("/", 1)[-1]] = (str(v.get("id")), at)
                posted.setdefault(f"{v.get('id')}-final.mp4", (str(v.get("id")), at))
    units = []
    ws = P("workspace")
    for f in sorted(os.listdir(ws)) if ws.is_dir() else []:
        units.append(ws / f)
    for root in (P("bridge") / "artifacts", P("work")):
        for j in sorted(os.listdir(root)) if root.is_dir() else []:
            for sub in ((root / j,) if root.name == "artifacts" else (root / j / "output",)):
                for f in sorted(os.listdir(sub)) if sub.is_dir() else []:
                    if f.endswith("-final.mp4"):
                        units.append(sub / f)
    qb_text = ""
    try:
        qb_text = (P("state") / "qual_bank.json").read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    for p in units:
        size = _size(p)
        if p.suffix.lower() not in VIDEO or not p.is_file() or p.is_symlink():
            t.keep("workspace: not a video", size)
            continue
        hit = posted.get(p.name)
        if not hit:
            t.keep("not a posted Reel (draft, unposted or unknown)", size)
            continue
        rv, at = hit
        if now - at < OURS_DAYS * DAY:
            t.keep(f"posted under {OURS_DAYS} days ago", size)
        elif rv and rv in qb_text:
            t.keep("in the qualification bank", size)
        elif not ok:
            t.keep(why_drive, size)
        elif rv not in on_drive:
            t.keep("no Drive record of this Reel", size)
        elif (w := refs.why(p)):
            t.keep(w, size)
        else:
            try:
                h = _sha(str(p))
            except OSError:
                t.keep("file unreadable", size)
                continue
            if h not in on_drive[rv]:
                t.keep("Drive holds another version, not this file", size)
            else:
                t.take(p, size, f"posted {round((now - at) / DAY)} days ago, same file confirmed on Drive")


SCANNERS = {"temp": c_temp, "bridge_files": c_bridge, "market_videos": c_market, "sources": c_sources, "our_reels": c_ours}


# ------------------------------------------------------------------ log, hold, plan, run
def _log_path() -> Path:
    return P("dc_state") / "log.jsonl"


def _log_rows() -> list[dict]:
    out = []
    try:
        with open(_log_path(), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _log(**row) -> None:
    p = _log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _ledger() -> dict:
    """path -> last log row for that path (state of each moved file)."""
    led: dict = {}
    for r in _log_rows():
        if r.get("path"):
            led[r["path"]] = r
    return led


def _key(e: dict) -> str:
    return f"{e['path']}|{e['bytes']}|{int(e['mtime'])}"


def _report(tallies: dict, cfg: dict, refs: Refs, now: float, mode: str) -> dict:
    out = {"at": _iso(now), "mode": mode, "hold_days": cfg["hold_days"], "disk_pct": disk_pct(),
           "open_file_check": "complete" if refs.open_complete else "incomplete (some processes not readable)",
           "record_errors": refs.errors, "classes": {}}
    for c, t in tallies.items():
        out["classes"][c] = {"on": cfg["classes"][c],
                             "eligible": {"count": len(t.eligible), "bytes": sum(e["bytes"] for e in t.eligible)},
                             "kept": dict(sorted(t.kept.items(), key=lambda kv: -kv[1]["bytes"])),
                             "moved": {"count": 0, "bytes": 0}, "deleted": {"count": 0, "bytes": 0}, "held": {"count": 0, "bytes": 0},
                             "files": sorted(t.eligible, key=lambda e: -e["bytes"])}
    return out


def scan(now: float) -> tuple[dict, Refs]:
    refs = Refs(now)
    tallies = {}
    led = _ledger()
    held = {p for p, r in led.items() if r.get("ev") == "move_done"}
    for c in CLASSES:
        t = Tally(c)
        try:
            SCANNERS[c](t, refs, now)
        except Exception as e:  # noqa: BLE001  a failing class keeps everything it covers
            t.eligible.clear()
            t.keep(f"scanner failed ({type(e).__name__}: {str(e)[:80]}): kept all", 0)
        t.eligible = [e for e in t.eligible if e["path"] not in held]
        tallies[c] = t
    return tallies, refs


def plan(now: float | None = None, report: str | None = None) -> dict:
    """Read only. Writes nothing unless a report path is given."""
    now = now or time.time()
    cfg = config()
    tallies, refs = scan(now)
    rep = _report(tallies, cfg, refs, now, "plan")
    if report:
        _save(report, rep)
    return rep


def _hold_path(src: Path, cls: str, run_id: str) -> Path:
    return P("hold") / run_id / cls / str(src).lstrip("/")


def _resume(rep: dict) -> None:
    """Close log entries a crashed run left open, from what is on disk."""
    for path, r in _ledger().items():
        if r.get("ev") != "move_start":
            continue
        dst = Path(r["hold"])
        if dst.exists() and not os.path.lexists(path):
            _log(ev="move_done", path=path, hold=r["hold"], cls=r["cls"], bytes=r["bytes"], key=r["key"], at=_iso(time.time()), resumed=True)
        else:
            _log(ev="move_abort", path=path, cls=r["cls"], key=r["key"], at=_iso(time.time()), why="crashed before the move")


def _purge(rep: dict, cfg: dict, now: float, pressure: bool) -> None:
    for path, r in _ledger().items():
        if r.get("ev") != "move_done":
            continue
        c = r.get("cls")
        if not cfg["classes"].get(c):
            continue      # a class switched off keeps its held files until it is on again (or restored by hand)
        hold_days = 1 if (pressure and c in THROWAWAY and cfg.get("short_hold_under_pressure")) else cfg["hold_days"]
        moved_at = _ts(r.get("at")) or now
        dst = Path(r["hold"])
        cr = rep["classes"][c]
        if now - moved_at < hold_days * DAY:
            cr["held"]["count"] += 1
            cr["held"]["bytes"] += int(r.get("bytes") or 0)
            continue
        if not cfg.get("purge", {}).get(c):   # lights3-1202 (A41 / B30): past its hold, but the purge needs Vincent's yes
            w = cr.setdefault("waiting_purge", {"count": 0, "bytes": 0})
            w["count"] += 1
            w["bytes"] += int(r.get("bytes") or 0)
            cr["held"]["count"] += 1
            cr["held"]["bytes"] += int(r.get("bytes") or 0)
            continue
        if not str(dst).startswith(str(P("hold")) + "/"):
            continue
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        elif os.path.lexists(dst):
            dst.unlink()
        _log(ev="deleted", path=path, cls=c, bytes=r.get("bytes"), key=r.get("key"), at=_iso(now))
        cr["deleted"]["count"] += 1
        cr["deleted"]["bytes"] += int(r.get("bytes") or 0)


def _nice() -> None:
    try:
        os.nice(15)
    except OSError:
        pass
    try:
        subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], check=False, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def run(now: float | None = None) -> dict:
    now = now or time.time()
    P("dc_state").mkdir(parents=True, exist_ok=True)
    lk = open(P("dc_state") / ".lock", "a")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lk.close()
        return {"refused": "another run holds the lock"}
    try:
        return _run_locked(now)
    finally:
        fcntl.flock(lk, fcntl.LOCK_UN)
        lk.close()


def _run_locked(now: float) -> dict:
    _nice()
    cfg = config()
    pct = disk_pct()
    pressure = pct > PRESSURE_PCT
    tallies, refs = scan(now)
    rep = _report(tallies, cfg, refs, now, "run")
    rep["alarm"] = []
    if pct > ALARM_PCT:
        rep["alarm"].append(f"disk {pct}% full (alarm at {ALARM_PCT}%)")
    _resume(rep)
    _purge(rep, cfg, now, pressure)
    todo = [(c, e) for c in CLASSES if cfg["classes"][c] for e in tallies[c].eligible]
    led = _ledger()
    once = {r.get("key") for r in led.values() if r.get("ev") in ("move_done", "deleted")}
    todo = [(c, e) for c, e in todo if _key(e) not in once]
    if todo and not refs.open_complete:
        rep["refused"] = "open-file check incomplete: nothing moved"
        todo = []
    nbytes = sum(e["bytes"] for _, e in todo)
    non_temp = [(c, e) for c, e in todo if c != "temp"]
    temp_todo = [(c, e) for c, e in todo if c == "temp"]
    if len(non_temp) > MAX_FILES or nbytes > MAX_BYTES:
        rep["alarm"].append(f"run cap: {len(todo)} files / {round(nbytes / 1e9, 2)} GB eligible over the cap "
                            f"({MAX_FILES} files / {MAX_BYTES / 1e9:g} GB): nothing moved, a rule may be wrong")
        todo = []
    elif len(todo) > MAX_FILES:
        room = max(0, MAX_FILES - len(non_temp))
        todo = non_temp + temp_todo[:room]
        rep["temp_batched"] = {"limit": room, "deferred": len(temp_todo) - room}
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    hold_dev = None
    for c, e in todo:
        src = Path(e["path"])
        try:
            st = os.lstat(src)
        except OSError:
            continue
        if st.st_size != e["bytes"] and not src.is_dir() or int(st.st_mtime) != int(e["mtime"]):
            continue      # changed since the scan: next run decides again
        if any(o == str(src) or o.startswith(str(src) + "/") for o in refs.open_paths):
            continue
        dst = _hold_path(src, c, run_id)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if hold_dev is None:
            hold_dev = os.stat(P("hold")).st_dev
        if os.stat(src.parent).st_dev != hold_dev:
            k = rep["classes"][c]["kept"].setdefault("on another disk than the holding folder", {"count": 0, "bytes": 0})
            k["count"] += 1
            k["bytes"] += e["bytes"]
            continue
        _log(ev="move_start", path=str(src), hold=str(dst), cls=c, bytes=e["bytes"], key=_key(e), at=_iso(now), why=e["why"])
        try:
            _rename(str(src), str(dst))
        except OSError as exc:   # e.g. EXDEV across mounts, permission: the file stays where it is
            _log(ev="move_abort", path=str(src), cls=c, key=_key(e), at=_iso(now), why=f"move failed: {exc.__class__.__name__} {exc.errno}")
            k = rep["classes"][c]["kept"].setdefault("move failed (left in place)", {"count": 0, "bytes": 0})
            k["count"] += 1
            k["bytes"] += e["bytes"]
            continue
        _log(ev="move_done", path=str(src), hold=str(dst), cls=c, bytes=e["bytes"], key=_key(e), at=_iso(now))
        rep["classes"][c]["moved"]["count"] += 1
        rep["classes"][c]["moved"]["bytes"] += e["bytes"]
    _save(P("dc_state") / "report.json", rep)
    _save(P("dc_state") / "status.json", {"at": rep["at"], "disk_pct": pct, "alarm": rep["alarm"], "refused": rep.get("refused"),
                                           "classes": {c: {k: v for k, v in r.items() if k != "files"} for c, r in rep["classes"].items()}})
    return rep


def restore(path: str, now: float | None = None) -> dict:
    """Put a held file back where it was and mark it "kept by hand" for 30 days."""
    now = now or time.time()
    r = _ledger().get(str(path))
    if not r or r.get("ev") != "move_done":
        return {"ok": False, "error": "not in the holding folder (never moved, already restored or already deleted)"}
    dst = Path(r["hold"])
    if os.path.lexists(path):
        return {"ok": False, "error": "a file is already at the original place"}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    os.rename(dst, path)
    kb = _read(P("dc_state") / "kept_by_hand.json", {}) or {}
    kb.setdefault("paths", {})[str(path)] = now + KEPT_BY_HAND_DAYS * DAY
    _save(P("dc_state") / "kept_by_hand.json", kb)
    _log(ev="restored", path=str(path), cls=r.get("cls"), key=r.get("key"), at=_iso(now), kept_until=_iso(now + KEPT_BY_HAND_DAYS * DAY))
    return {"ok": True, "path": str(path), "kept_until": _iso(now + KEPT_BY_HAND_DAYS * DAY)}


def text_report(rep: dict) -> str:
    g = lambda b: f"{b / 1e9:.2f} GB"  # noqa: E731
    lines = [f"disk_clean {rep['mode']} at {rep['at']}  disk {rep['disk_pct']}%  hold {rep['hold_days']} d  open-file check: {rep['open_file_check']}"]
    if rep.get("record_errors"):
        lines.append("record errors: " + "; ".join(rep["record_errors"]))
    tot = 0
    for c, r in rep["classes"].items():
        tot += r["eligible"]["bytes"]
        kb = sum(k["bytes"] for k in r["kept"].values())
        lines.append(f"\n[{c}] switch {'ON' if r['on'] else 'off'}: eligible {r['eligible']['count']} units, {g(r['eligible']['bytes'])}; kept {g(kb)}"
                     + (f"; moved {r['moved']['count']} ({g(r['moved']['bytes'])})" if r['moved']['count'] else "")
                     + (f"; deleted {r['deleted']['count']}" if r['deleted']['count'] else ""))
        for why, k in r["kept"].items():
            lines.append(f"    kept {k['count']:6d}  {g(k['bytes']):>10}  {why}")
        for e in r["files"][:8]:
            lines.append(f"    e.g. {g(e['bytes']):>10}  {e['path']}  ({e['why']})")
    lines.append(f"\nTOTAL eligible today: {g(tot)}")
    for a in rep.get("alarm") or []:
        lines.append("ALARM: " + a)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "plan":
        rp = argv[argv.index("--report") + 1] if "--report" in argv else None
        rep = plan(report=rp)
        print(text_report(rep))
        return 0
    if cmd == "run":
        rep = run()
        if rep.get("refused") and "classes" not in rep:
            print("refused:", rep["refused"])
            return 1
        print(text_report(rep))
        return 0
    if cmd == "restore" and len(argv) > 2:
        print(json.dumps(restore(argv[2])))
        return 0
    if cmd == "status":
        print(json.dumps(_read(P("dc_state") / "status.json", {}), indent=1))
        return 0
    print(__doc__.split("Modes:")[1].split("Limits:")[0])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
