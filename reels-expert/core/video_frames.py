"""video_frames: the market map's frames, cut from the Reel's own video (fix1201 frames; Vincent Dec 1 2026: "yeah it need to do that
and redo fingerprint").

Why: core/fingerprints (the map's picture half) averages every competitors/<handle>/frames/<code>_<n>.jpg of a Reel. For most Reels
those were SCREENSHOTS the burner took while the Reel played (core/browser_scan, pinned): Instagram's overlays, undecoded black frames,
12 shots of the first ~5 s. core/proof_frames.store never overwrites, so the label step's own cut frames never replaced them.

Per Reel (refresh):
  positions  KEEP (= proof_frames.KEEP) frames at 0 s and dur*k/KEEP, k = 1..KEEP-1: core/reel_labels.frames' positions (the first
             frame, the rest spread evenly over the Reel). A black frame (browser_scan._is_black: mean grey < 10 on 32x32) is cut again
             NUDGE seconds later.
  file       JPEG 384 px tall, q 6 (the label step's own cut) at <code>_<n>.jpg, n = 0..KEEP-1: the names the fingerprint reads.
  swap       every frame is cut and checked in a temp folder first; one black or unreadable position = the Reel stays exactly as it is.
             Only then is each old file MOVED (never deleted) to competitors/<handle>/frames_screens/ and the cut frame put in its place;
             old numbers >= KEEP move too (the fingerprint averages every number on disk).
  held       a Reel with a frame cited as proof (reel:<code>#<n> in state/market_poscards.json or market_desire.json) is never touched:
             a card keeps the exact picture it cited (the proof_frames rule).
  done       <code>_0..KEEP-1 all 384 px tall, none black, no other number on disk.
  scope      Reels of state/sourcing.json only (the fingerprint's own list), in the sourcing creator's folder (the one it reads).
Stale: the fingerprint's input hash covers each frame's name + size, so a swapped Reel is re-embedded by the next nightly run by itself.
Callers: reel_labels.label_one (the label step's download), source_fetch._run (burner + yt-dlp), the proof_frames timer (sweep: videos
already on disk, which covers the pinned scan's competitors/<h>/videos) and the one-time backfill.
State: state/video_frames.json {"tries": {code: {n, at, why}}, "seen": {code: frames signature}, "runs": [...]}; this module is its one
writer, one run at a time (run lock); refresh() itself writes only frame files (swap lock).
    python -m core.video_frames backfill [--max N] [--budget-s S] [--log PATH]     # run it niced (nice 15, idle IO)
    python -m core.video_frames show
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
FRAMES_ROOT = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")
STATE = Path(os.environ.get("VIDEO_FRAMES_STATE_DIR") or ROOT / "state")
REEL_SOURCES = Path(os.environ.get("VIDEO_FRAMES_SOURCES") or "/var/lib/reel-sources")
STORE = STATE / "video_frames.json"
KEEP = 6                  # = proof_frames.KEEP (the frames store's own count)
HEIGHT = 384              # = reel_labels.frames / frames_all (scale=-2:384)
QUALITY = 6               # = reel_labels (-q:v 6)
BLACK_MEAN = 10           # = browser_scan._is_black
NUDGE = (0.5, 1.0)        # GUESS: a fade-in or a cut to black rarely lasts over 1 s
MAX_TRIES = 3             # a video that fails this often is given up (never retried by the sweep)
MIN_FREE_GB = 15.0        # owner brief Dec 1: stop when free disk drops under 15 GB
FFMPEG_TIMEOUT_S = 60
CUT_BUDGET_S = 150        # GUESS: one Reel's whole cut (one pass + any re-cuts); measured Dec 1: 3-17 s a Reel under load
TEMP_MAX_AGE_S = 3600     # a .vf-* temp folder older than this was left by a killed run: the backfill removes it
SWEEP_MAX = 20           # GUESS: cut attempts per proof_frames timer run (~2 s each; the labels timer runs every ~12 min)
SWEEP_BUDGET_S = 240
DISK_EVERY = 25           # free disk re-checked every this many cut attempts
ARCHIVE = "frames_screens"
CITE_FILES = ("market_poscards.json", "market_desire.json")
CITE_RE = re.compile(r"reel:([A-Za-z0-9_-]{5,40})#\d{1,3}")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
HANDLE_RE = re.compile(r"^[A-Za-z0-9_.]{1,60}$")
VIDEO_EXT = (".mp4", ".mov", ".webm", ".m4v")
FREE_HOOK = None          # tests: fn(path) -> free GiB
RUNS_KEEP = 20


def _handle(handle) -> str:
    h = str(handle or "").strip().lstrip("@").lower()
    if not HANDLE_RE.match(h) or set(h) <= {"."}:
        raise ValueError(f"bad handle {str(handle)[:60]!r}")
    return h


def _code(code) -> str:
    c = str(code or "").strip()
    if not CODE_RE.match(c):
        raise ValueError(f"bad Reel code {str(code)[:60]!r}")
    return c


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ------------------------------------------------------------------ one frame
def is_black(path) -> bool:
    """True for a (near-)black or unreadable picture (an unreadable frame is never kept)."""
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            return ImageStat.Stat(im.convert("L").resize((32, 32))).mean[0] < BLACK_MEAN   # the mean grey of 32x32
    except Exception:  # noqa: BLE001
        return True


def _height(path) -> int | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return int(im.size[1])
    except Exception:  # noqa: BLE001
        return None


def duration(video) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out)
    except (ValueError, subprocess.SubprocessError, OSError):
        return 0.0


def positions(dur: float) -> list:
    return [0.0] + [dur * k / KEEP for k in range(1, KEEP)]


def _left(deadline: float) -> float:
    left = deadline - time.time()
    if left <= 1:
        raise ValueError(f"over the {CUT_BUDGET_S} s time budget for one Reel")
    return left


def _cut_at(video, t: float, dest: Path, deadline: float) -> bool:
    dest.unlink(missing_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", f"scale=-2:{HEIGHT}", "-q:v", str(QUALITY), str(dest)], capture_output=True,
                   timeout=min(FFMPEG_TIMEOUT_S, _left(deadline)))
    return dest.is_file() and dest.stat().st_size > 0 and _height(dest) == HEIGHT and not is_black(dest)


def _one_pass(video, ts: list, out_dir: Path, deadline: float) -> list:
    """All positions in ONE decode (measured Dec 1: a seek per frame re-decodes a VP9 Reel from its start, 11.5 s a Reel under load):
    frame n = the first frame at or after ts[n]. [] when the pass did not give exactly len(ts) frames (then: a seek per frame)."""
    expr = "+".join(["isnan(prev_selected_t)"] + [f"gte(t\\,{t:.3f})*lt(prev_selected_t\\,{t:.3f})" for t in ts[1:]])
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-an", "-sn", "-vf", f"select={expr},scale=-2:{HEIGHT}",
                        "-fps_mode", "vfr", "-frames:v", str(len(ts)), "-q:v", str(QUALITY), str(out_dir / "s%d.jpg")],
                       capture_output=True, timeout=_left(deadline))
    except subprocess.SubprocessError:
        return []
    got = [out_dir / f"s{i + 1}.jpg" for i in range(len(ts))]
    return got if all(p.is_file() and p.stat().st_size > 0 for p in got) and not (out_dir / f"s{len(ts) + 1}.jpg").exists() else []


def cut(video, out_dir: Path) -> list:
    """KEEP checked frames of the video as out_dir/f<n>.jpg, or ValueError(why). Nothing outside out_dir is written."""
    dur = duration(video)
    if dur <= 1.0:
        raise ValueError(f"duration unreadable or under 1 s ({dur:.2f})")
    deadline = time.time() + CUT_BUDGET_S
    ts = positions(dur)
    first = _one_pass(video, ts, out_dir, deadline)
    out = []
    for n, t in enumerate(ts):
        dest = out_dir / f"f{n}.jpg"
        if first:
            os.replace(first[n], dest)
            if _height(dest) == HEIGHT and not is_black(dest):
                out.append(dest)
                continue
        if not any(_cut_at(video, min(t + dt, max(0.0, dur - 0.2)), dest, deadline) for dt in ((0.0,) if not first else ()) + NUDGE):
            raise ValueError(f"frame {n} at {t:.1f} s is black or unreadable")
        out.append(dest)
    return out


# ------------------------------------------------------------------ one Reel
def frames_on_disk(handle: str, code: str) -> dict:
    d = FRAMES_ROOT / _handle(handle) / "frames"
    pat = re.compile("^" + re.escape(_code(code)) + r"_(\d{1,3})\.jpg$")
    try:
        names = os.listdir(d)
    except OSError:
        return {}
    return {int(m.group(1)): d / n for n, m in ((n, pat.match(n)) for n in names) if m}


def is_done(files: dict) -> bool:
    return sorted(files) == list(range(KEEP)) and all(_height(p) == HEIGHT and not is_black(p) for p in files.values())


def signature(files: dict) -> str:
    sig = []
    for n in sorted(files):
        try:
            sig.append((files[n].name, files[n].stat().st_size))
        except OSError:
            sig.append((files[n].name, -1))
    return hashlib.sha1(json.dumps(sig).encode()).hexdigest()[:16]


_CITES: dict = {}


def cited() -> set:
    """Reel codes a card cites a frame of (reel:<code>#<n>), re-read whenever a list changes (mtime + size). A list that exists but
    cannot be read = RuntimeError (hold, never guess)."""
    out = set()
    for f in CITE_FILES:
        p = STATE / f
        try:
            st = p.stat()
            key = (str(p), st.st_mtime_ns, st.st_size)
            if key not in _CITES:
                _CITES[key] = set(CITE_RE.findall(p.read_text(encoding="utf-8")))
            out |= _CITES[key]
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise RuntimeError(f"proof list {f} unreadable: {exc}") from exc
    return out


_SRC: dict = {}


def _creators() -> dict:
    p = STATE / "sourcing.json"
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return {}
    if _SRC.get("mt") != mt:
        reels = (_read(p, {}) or {}).get("reels") or {}
        reels = {c: r for c, r in reels.items() if isinstance(r, dict)} if isinstance(reels, dict) else {}

        def _x(r):
            try:
                return float(r.get("x") or 0)
            except (TypeError, ValueError):
                return 0.0
        _SRC.clear()
        _SRC.update(mt=mt, creators={c: str(r.get("creator") or "") for c, r in reels.items()}, x={c: _x(r) for c, r in reels.items()})
    return _SRC["creators"]


@contextlib.contextmanager
def _lock(name: str, block: bool = True):
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / name, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def _free_name(arch: Path, name: str) -> Path:
    dst = arch / name
    k = 1
    while dst.exists():
        dst = arch / f"{Path(name).stem}.{k}.jpg"
        k += 1
    return dst


def refresh(handle, code, video, cites: set | None = None) -> dict:
    """Cut one Reel's frames from `video`: {"result": "cut" | "done" | "held" | "skipped" | "failed", "why", "moved", "frames"}.
    A bad video never raises; a bad code or handle does (ValueError)."""
    c = _code(code)
    creator = _creators().get(c)
    if not creator:
        return {"result": "skipped", "why": "not a sourcing Reel (the fingerprint reads only those)"}
    h = _handle(creator)
    v = Path(video)
    if not v.is_file():
        return {"result": "skipped", "why": "no video file"}
    if c in (cited() if cites is None else cites):
        return {"result": "held", "why": "a card cites one of its frames as proof"}
    if is_done(frames_on_disk(h, c)):
        return {"result": "done"}
    base = FRAMES_ROOT / h
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".vf-", dir=str(base)))
    try:
        try:
            new = cut(v, tmp)
        except (ValueError, subprocess.SubprocessError, OSError) as exc:
            return {"result": "failed", "why": f"{type(exc).__name__}: {str(exc)[:160]}"}
        d = base / "frames"
        d.mkdir(parents=True, exist_ok=True)
        with _lock(".video_frames.lock"):
            if c in cited():   # fresh: a card may have cited one of its frames while the video was being cut
                return {"result": "held", "why": "a card cites one of its frames as proof"}
            if is_done(frames_on_disk(h, c)):
                return {"result": "done"}
            arch = base / ARCHIVE
            moved = 0
            try:
                for p in new:
                    os.chmod(p, 0o644)
                for n, p in enumerate(new):
                    dst = d / f"{c}_{n}.jpg"
                    if dst.exists():   # the old picture is kept in the archive (a hard link) before its name is taken
                        arch.mkdir(parents=True, exist_ok=True)
                        os.link(dst, _free_name(arch, dst.name))
                        moved += 1
                    os.replace(p, dst)   # atomic: the name holds the old or the new picture, never nothing
                for n, p in sorted(frames_on_disk(h, c).items()):
                    if n >= len(new):   # numbers past KEEP would still be averaged by the fingerprint: moved, never deleted
                        arch.mkdir(parents=True, exist_ok=True)
                        os.rename(p, _free_name(arch, p.name))
                        moved += 1
            except OSError as exc:
                return {"result": "failed", "why": f"swap stopped: {type(exc).__name__}: {str(exc)[:140]}"}
        return {"result": "cut", "moved": moved, "frames": len(new)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ many Reels
def video_index() -> dict:
    """code -> a video on this disk, in core/reel_observation.find_media's places for competitor Reels: competitors/<h>/videos,
    state/research/cache/<code>, the source fetch manifest, state/reel_observation_media."""
    out: dict = {}
    try:
        hs = sorted(os.listdir(FRAMES_ROOT))
    except OSError:
        hs = []
    for h in hs:
        vd = FRAMES_ROOT / h / "videos"
        try:
            names = sorted(os.listdir(vd))
        except OSError:
            continue
        for n in names:
            p = vd / n
            if p.suffix.lower() in VIDEO_EXT and p.is_file():
                out.setdefault(p.stem, p)
    rc = STATE / "research" / "cache"
    for code in (sorted(os.listdir(rc)) if rc.is_dir() else []):
        if code not in out:
            hit = next((f for f in sorted((rc / code).rglob("*")) if f.suffix.lower() in VIDEO_EXT and f.is_file()), None)
            if hit:
                out[code] = hit
    for k, it in ((_read(REEL_SOURCES / "manifest.json", {}) or {}).get("items") or {}).items():
        if str(k).startswith("ig:") and (it or {}).get("path") and k[3:] not in out and Path(it["path"]).is_file():
            out[k[3:]] = Path(it["path"])
    media = STATE / "reel_observation_media"
    for f in (sorted(media.iterdir()) if media.is_dir() else []):
        if f.suffix.lower() in VIDEO_EXT and f.is_file():
            out.setdefault(f.stem, f)
    return out


def free_gb(path: Path) -> float:
    if FREE_HOOK:
        return float(FREE_HOOK(path))
    st = os.statvfs(path if path.exists() else ROOT)
    return st.f_bavail * st.f_frsize / 1024 ** 3


def load() -> dict:
    d = _read(STORE, {}) or {}
    d.setdefault("schema", "video-frames.v1")
    for k in ("tries", "seen"):
        d.setdefault(k, {})
    d.setdefault("runs", [])
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".vf-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def _video_size(p) -> int:
    try:
        return Path(p).stat().st_size
    except OSError:
        return -1


def _clear_old_temp(now: float) -> int:
    """.vf-* folders a killed run left in competitors/<h>/ (only this module's own temp cuts live there)."""
    n = 0
    for t in FRAMES_ROOT.glob("*/.vf-*"):
        try:
            if t.is_dir() and not t.is_symlink() and now - t.stat().st_mtime > TEMP_MAX_AGE_S:
                shutil.rmtree(t)
                n += 1
        except OSError:
            continue
    return n


def backfill(max_n: int | None = None, budget_s: float | None = None, log=print, kind: str = "backfill") -> dict:
    """Every sourcing Reel with a video on disk whose frames are not done yet, outliers first. max_n caps the cut attempts, budget_s
    the run time; stops when free disk drops under MIN_FREE_GB. One run at a time."""
    t0 = time.time()
    out = {"kind": kind, "reels_with_video": 0, "cut": 0, "done": 0, "held": 0, "failed": 0, "given_up": 0, "skipped": 0,
           "frames_cut": 0, "moved": 0, "left": 0, "stopped": None}
    with _lock(".video_frames.run.lock", block=False) as got:
        if not got:
            return {**out, "busy": True}
        out["temp_cleared"] = _clear_old_temp(t0)
        creators = _creators()
        vids = video_index()
        cites = cited()
        d = load()
        order = sorted((c for c in creators if c in vids), key=lambda c: (-_SRC["x"].get(c, 0.0), c))
        out["reels_with_video"] = len(order)
        free0 = free_gb(FRAMES_ROOT)
        out["free_gb_start"] = round(free0, 2)
        if free0 < MIN_FREE_GB:
            out["stopped"] = f"free disk {free0:.1f} GB is under {MIN_FREE_GB:.0f} GB"
        attempts = 0
        for i, c in enumerate(order):
            if out["stopped"]:
                out["left"] += 1
                continue
            t = d["tries"].get(c) or {}
            if t and t.get("size") != _video_size(vids[c]):   # a new video file: its tries start again
                d["tries"].pop(c, None)
            elif int(t.get("n") or 0) >= MAX_TRIES:
                out["given_up"] += 1
                continue
            if c in cites:
                out["held"] += 1
                continue
            try:
                h = _handle(creators[c])
                files = frames_on_disk(h, c)
            except ValueError:
                out["skipped"] += 1
                continue
            sig = signature(files)
            if files and (d["seen"].get(c) == sig or is_done(files)):   # memo first: no picture opened for a Reel seen as it is
                d["seen"][c] = sig
                out["done"] += 1
                continue
            if (max_n is not None and attempts >= max_n) or (budget_s is not None and time.time() - t0 > budget_s):
                out["left"] += 1
                continue
            if attempts and attempts % DISK_EVERY == 0:
                free = free_gb(FRAMES_ROOT)
                if free < MIN_FREE_GB:
                    out["stopped"] = f"free disk {free:.1f} GB is under {MIN_FREE_GB:.0f} GB"
                    out["left"] += 1
                    continue
            attempts += 1
            try:
                res = refresh(h, c, vids[c], cites=cites)
            except Exception as exc:  # noqa: BLE001  one Reel never stops the run
                res = {"result": "failed", "why": f"{type(exc).__name__}: {str(exc)[:160]}"}
            r = res.get("result")
            if r in ("cut", "done"):
                d["tries"].pop(c, None)
                d["seen"][c] = signature(frames_on_disk(h, c))
                out[r] += 1
                out["frames_cut"] += int(res.get("frames") or 0)
                out["moved"] += int(res.get("moved") or 0)
            elif r == "failed":
                t = d["tries"].setdefault(c, {"n": 0})
                t.update(n=int(t.get("n") or 0) + 1, at=_now(), why=res.get("why"), size=_video_size(vids[c]))
                out["failed"] += 1
            else:
                out[r if r in out else "skipped"] += 1
            if attempts % DISK_EVERY == 0:
                log(f"{time.strftime('%H:%M:%S')} {i + 1}/{len(order)} tried {attempts}: cut {out['cut']}, failed {out['failed']}, "
                    f"held {out['held']}, done {out['done']}, free {free_gb(FRAMES_ROOT):.1f} GB, {int(time.time() - t0)} s")
                _save(d)
        out["free_gb_end"] = round(free_gb(FRAMES_ROOT), 2)
        out["s"] = int(time.time() - t0)
        d["runs"] = d["runs"][-(RUNS_KEEP - 1):] + [{"at": _now(), **out}]
        _save(d)
    log(json.dumps(out))
    return out


def sweep(max_n: int = SWEEP_MAX) -> dict:
    """The proof_frames timer's small run: new videos on disk (the pinned scan's downloads included) get cut frames."""
    return backfill(max_n=max_n, budget_s=SWEEP_BUDGET_S, log=lambda *a: None, kind="sweep")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The market map's frames, cut from the Reel's own video")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill")
    b.add_argument("--max", type=int, default=None)
    b.add_argument("--budget-s", type=float, default=None)
    b.add_argument("--log", default=None)
    sub.add_parser("show")
    ns = ap.parse_args(argv)
    if ns.cmd == "backfill":
        fh = open(ns.log, "a", encoding="utf-8") if ns.log else None

        def log(msg):
            print(msg, flush=True)
            if fh:
                fh.write(str(msg) + "\n")
                fh.flush()
        try:
            backfill(ns.max, ns.budget_s, log=log)
        finally:
            if fh:
                fh.close()
    else:
        d = load()
        print(json.dumps({"tries": len(d["tries"]), "given_up": sum(1 for t in d["tries"].values() if int(t.get("n") or 0) >= MAX_TRIES),
                          "seen": len(d["seen"]), "runs": d["runs"][-3:]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
