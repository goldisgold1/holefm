"""Pre-publish stitch / join check (task_v247 item 6; Vincent 12:20 CDT Oct 29: "Make sure wan 3.0 didnt have that two clip sticthc
together like before"). A Production Reel is ONE continuous take; a join of two clips shows up as a jump cut, a reset or repeat
mid-clip, or a sudden face / body / background change.

- Root timer (reels-prepub-stitch.timer, every 10 min) over the same RVs as the transcript check (core/prepub_transcript.candidates:
  finished, unpublished, attached in the last 7 days). One result per RV output (a new output = a new check). No paid call: ffmpeg
  decodes small grey frames (FPS a second, 96x170) on this host.
- Signals (pure, numpy): cut = the frame-to-frame difference jumps far above the local motion level (CUT_RATIO x the rolling median,
  and at least CUT_MIN grey levels) outside the first / last EDGE_S seconds; reset = after the picture moved away from the opening
  frame, a later frame snaps back to it (loop / restart mid-clip).
- Verdicts: clean, stitch (a hard cut: FAIL), suspect (a softer jump or a reset: the Analyst confirms), not_checked (no file /
  decode error; the reason is kept). stitch / suspect / not_checked are FLAGS in core/reel_post (post check: stitch is a FAIL reason,
  a blocker in block mode) and in the Publisher's post_ready note (stitch = skip). Nothing here posts, re-renders or changes an RV.
- Store: state/prepub_stitch.json (0644, read by hole-mcp through reel_post.stitch_check).

    python -m core.prepub_stitch run [--rv RV_ID]
    python -m core.prepub_stitch file PATH        (read one local video, print the signals; writes nothing)
    python -m core.prepub_stitch show [RV_ID]
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("PS_STATE_DIR") or ROOT / "state")
STORE = STATE / "prepub_stitch.json"
LOCK = STATE / ".prepub_stitch.lock"
SCHEMA = "prepub-stitch.v247"
FPS = 15
W, H = 96, 170
EDGE_S = 0.25             # ignore the first / last quarter second (fade-in, encoder start)
CUT_RATIO = 6.0           # frame difference this many times the rolling median motion ...
CUT_MIN = 14.0            # ... and at least this many grey levels (0-255 mean absolute difference) = a jump
STITCH_RATIO = 10.0       # a jump this sharp ...
STITCH_MIN = 24.0         # ... and this big = a hard cut (stitch)
RESET_AWAY = 22.0         # the picture moved at least this far from the opening frame ...
RESET_BACK = 5.0          # ... then a frame came back within this distance of it = reset / restart
RESET_MIN_S = 1.5
RECENT_DAYS = 7
MAX_PER_RUN = 6
FLAG_VERDICTS = ("stitch", "suspect", "not_checked")
OWNER_WORDS = 'Vincent 12:20 CDT 2026-10-29: "Make sure wan 3.0 didnt have that two clip sticthc together like before"'
FRAMES_HOOK = None        # tests: fn(path) -> (numpy array [n, H, W] uint8, fps)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).isoformat(timespec="seconds")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("schema", SCHEMA)
    d.setdefault("rvs", {})
    d.setdefault("by_output", {})   # outkey-1113: by exact file; generic RV ids (RV1, NEW-RV1) collide across ECs
    for _k, _r in list(d["rvs"].items()):   # one-time carry-over of the old id-keyed rows
        if isinstance(_r, dict) and _r.get("output"):
            d["by_output"].setdefault(_r["output"], {**_r, "rv_id": _r.get("rv_id") or _k})
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".prepub_stitch-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


# ------------------------------------------------------------------ frames + signals
def frames(path: Path):
    import numpy as np
    if FRAMES_HOOK:
        return FRAMES_HOOK(path)
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-an", "-vf", f"fps={FPS},scale={W}:{H},format=gray",
           "-f", "rawvideo", "-"]
    p = subprocess.run(cmd, capture_output=True, timeout=180)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + p.stderr.decode("utf-8", "replace")[-200:])
    a = np.frombuffer(p.stdout, dtype=np.uint8)
    n = a.size // (W * H)
    if n < 3:
        raise RuntimeError(f"only {n} frames decoded")
    return a[: n * W * H].reshape(n, H, W), FPS


def analyze(fr, fps: float) -> dict:
    """Pure: grey frames -> {verdict, cuts[], reset, diffs summary}."""
    import numpy as np
    f = fr.astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))                    # d[i] = frame i -> i+1
    n = len(d)
    half = max(2, int(fps))                                              # rolling median over +-1 s (the jump itself excluded)
    edge = int(EDGE_S * fps)
    cuts = []
    for i in range(edge, n - edge):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        ctx = np.concatenate([d[lo:i], d[i + 1:hi]])
        med = float(np.median(ctx)) if ctx.size else 0.0
        ratio = float(d[i]) / (med + 1.0)
        if d[i] >= CUT_MIN and ratio >= CUT_RATIO:
            cuts.append({"at_s": round((i + 1) / fps, 2), "diff": round(float(d[i]), 1), "ratio": round(ratio, 1),
                         "hard": bool(d[i] >= STITCH_MIN and ratio >= STITCH_RATIO)})
    first = f[: max(1, int(0.2 * fps))].mean(axis=0)
    away = np.abs(f - first).mean(axis=(1, 2))
    reset = None
    start = int(RESET_MIN_S * fps)
    moved = False
    for i in range(start, len(away) - edge):
        if away[i] >= RESET_AWAY:
            moved = True
        elif moved and away[i] <= RESET_BACK:
            reset = {"at_s": round(i / fps, 2), "distance": round(float(away[i]), 1), "max_away": round(float(away[:i].max()), 1)}
            break
    hard = [c for c in cuts if c["hard"]]
    verdict = "stitch" if hard else "suspect" if (cuts or reset) else "clean"
    return {"verdict": verdict, "cuts": cuts[:8], "reset": reset, "frames": int(len(fr)), "fps": fps,
            "seconds": round(len(fr) / fps, 2), "motion_median": round(float(np.median(d)), 2), "diff_max": round(float(d.max()), 1)}


def summary_line(res: dict) -> str:
    v = res.get("verdict")
    if v == "stitch":
        c = next((c for c in res.get("cuts") or [] if c.get("hard")), {})
        return f"stitch/join: hard cut at {c.get('at_s')} s (picture jumps {c.get('ratio')}x the motion around it): two clips joined"
    if v == "suspect":
        bits = [f"jump at {c['at_s']} s ({c['ratio']}x)" for c in (res.get("cuts") or [])[:3]]
        if res.get("reset"):
            bits.append(f"picture snaps back to the opening frame at {res['reset']['at_s']} s (reset / repeat)")
        return "possible stitch/join: " + "; ".join(bits) + " - the Analyst confirms"
    if v == "follows_source":
        return "has cuts, and so does the source: a faithful copy"
    if v == "not_checked":
        return "stitch/join not checked yet: " + str(res.get("reason") or "")[:120]
    return "one continuous take (no jump cut, reset or repeat found)"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _source_cuts(source_id: str | None) -> bool | None:
    """Does the source Reel itself have cuts? None = could not read it."""
    if not source_id:
        return None
    try:
        import higgsfield_step as HS
        f = HS._ro().find_media(str(source_id))
        if not f:
            return None
        fr, fps = frames(Path(f))
        return analyze(fr, fps).get("verdict") in ("stitch", "suspect")
    except Exception:  # noqa: BLE001
        return None


def _follow_source(res: dict, c: dict) -> dict:
    """Vincent 2026-11-09: one take applies only when the source is one take. Cuts the source has are a faithful copy; a hard cut in a one-take source still fails; unreadable source = the Analyst looks, never an automatic fail."""
    if res.get("verdict") not in ("stitch", "suspect"):
        return res
    has = _source_cuts(c.get("source_id"))
    if has:
        return {**res, "verdict": "follows_source", "source_has_cuts": True}
    if has is None and res.get("verdict") == "stitch":
        return {**res, "verdict": "suspect", "source_unread": True}
    return res


def check_one(c: dict) -> dict:
    import reel_post as RP
    res = {"ec_id": c["ec_id"], "output": c["output"], "at": _iso()}
    try:
        path, tmp = RP._local_file(c["output"])
    except Exception as exc:  # noqa: BLE001  expired link / no file: a flag, not a pass
        return {**res, "verdict": "not_checked", "reason": f"RV video not readable here: {str(exc)[:160]}"}
    try:
        fr, fps = frames(Path(path))
        return _follow_source({**res, "rv_sha": _sha(Path(path)), **analyze(fr, fps), "engine": f"ffmpeg grey {W}x{H} @ {FPS} fps"}, c)
    finally:
        if tmp:
            Path(path).unlink(missing_ok=True)


def run(only_rv: str | None = None, log=print, now: datetime | None = None) -> dict:
    import prepub_transcript as PT
    out = {"checked": [], "skipped": 0}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another run"}
        d = load()

        def due(c):
            prev = d["by_output"].get(c["output"]) or {}
            if only_rv:
                return c["rv_id"] == only_rv
            if prev.get("output") != c["output"]:
                return True
            return prev.get("verdict") == "not_checked" and (_now() - datetime.fromisoformat(prev["at"])).total_seconds() > 3600
        todo = [c for c in PT.candidates(now) if due(c)]
        out["skipped"] = max(0, len(todo) - MAX_PER_RUN)
        for c in todo[:MAX_PER_RUN]:
            try:
                r = check_one(c)
            except Exception as exc:  # noqa: BLE001
                r = {"ec_id": c["ec_id"], "output": c["output"], "at": _iso(), "verdict": "not_checked",
                     "reason": f"{type(exc).__name__}: {str(exc)[:160]}"}
            r["summary"] = summary_line(r)
            d["rvs"][c["rv_id"]] = r
            d["by_output"][c["output"]] = {**r, "rv_id": c["rv_id"]}
            out["checked"].append({"rv_id": c["rv_id"], "verdict": r["verdict"]})
            log(f"{c['rv_id']}: {r['summary']}")
            _write(d)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--rv")
    f = sub.add_parser("file")
    f.add_argument("path")
    s = sub.add_parser("show")
    s.add_argument("rv", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(a.rv), indent=1, default=str))
    elif a.cmd == "file":
        fr, fps = frames(Path(a.path))
        res = analyze(fr, fps)
        res["summary"] = summary_line(res)
        print(json.dumps(res, indent=1))
    else:
        d = load()
        rows = {a.rv: d["rvs"].get(a.rv)} if a.rv else d["rvs"]
        for k, v in rows.items():
            print(k, (v or {}).get("verdict"), "-", (v or {}).get("summary"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
