"""v216b (task_v216b, Vincent 2026-10-28): the Reel video step runs on Higgsfield through the Grok Producer's own
user-Higgsfield connector (Vincent's account). The server never talks to Higgsfield: it prepares the inputs and takes the
result.

Vincent (exact): 08:06 ICT "Nah lets do 27 credits for wan 3.0 if its longer than 15 sec run it through kling 4.0"
                 11:14 ICT "No test"
                 11:25 ICT "Yes i only need u to use my higgsifield account for genetion" / "The server like claude and shit
                           dojt need it"
(task_v216 = a server-side Higgsfield REST client + key was CANCELLED at 11:25 ICT; nothing of it is used here.)

Per Reel (job x EC) of a live grok Reel job (bridge queue, read-only):
  1. prep (host runner, root): once the EC's USR first-frame audit (core/usr_frame.py, v213/v215) is pass/flagged, the
     record gets the ref pic + identity refs (identity.jpg, face_close.jpg, also in the job's input/) + the source Reel
     clip, each as a signed https link (/media/h/<token>, reels-dash checks the HMAC; ~6 h), the source duration (ffprobe),
     the model by rule (config, not code): <= wan_max_s (15) -> wan3_0 @ 720p; longer -> kling4_0 mode reference-to-video
     @ 720p; job/EC field video_model overrides (wan3_0 | kling4_0 | a motion-transfer option, never silent), a neutral
     suggested prompt and the exact generate_video params JSON -> status awaiting_higgsfield_generation.
     No ref pic -> awaiting_ref (clear message); no usable source -> awaiting_source. No paid call, no Kling/WaveSpeed
     video path, no fallback.
  2. the Grok Producer: bridge_higgsfield_jobs -> media_import_url(signed links) -> generate_video(get_cost=true first;
     stop if cost > expected or balance < floor) -> job_status -> bridge_higgsfield_attach.
  3. attach (bridge hub + worker, not here): download + ffprobe (mp4, duration within 1 s of the source, 9:16) into the
     job's output/, ledger line /var/lib/dot-bridge/higgsfield_ledger.jsonl, board stage video_master done (QA, gates and
     the Analyst path as after a Kling video). This runner reads the ledger and marks the record attached /
     higgsfield_failed.

v220 (task_v220, core/reel_factory.py): each run also fetches look-library images, cuts Reel-brief object crops, ingests
attached first-frame images / variants from the ledger, updates library 48h reads, and adds the step=first_frame image jobs
(swap first frame, Nano Banana 2.1) and step=variant jobs (Genjutsu Lite outfit swap) to the snapshot. Video records are
unchanged; their ledger matching ignores the other steps. Every record carries test_label.

v229 (task_v229, Vincent 2026-10-29 06:52 ICT "launch the Higgsfield-first with WaveSpeed fallback build"): each run also adds
step=story_image rows (core/story_images.higgsfield_records) for live grok image jobs: the Image Producer makes each Story
image on its user-Higgsfield connector first; WaveSpeed (generation_paid_run, hole.fm app MCP) is the recorded fallback.

Files: state/higgsfield_step.json (records, config, log; root), /var/lib/reel-sources/higgsfield/jobs.json (snapshot the
bridge hub reads; root:dot-bridge 0640). Run: python -m core.higgsfield_step run | status | link <path>
"""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import base64
import copy
import fcntl
import grp
import hashlib
import hmac
import json
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("HF_STATE_DIR") or ROOT / "state")
STORE = STATE / "higgsfield_step.json"
LOCK = STATE / ".higgsfield_step.lock"
OUT_DIR = Path(os.environ.get("HF_OUT_DIR") or "/var/lib/reel-sources/higgsfield")
SNAPSHOT = OUT_DIR / "jobs.json"
CLIPS = OUT_DIR / "clips"
BRIDGE_DB = os.environ.get("HF_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite"
LEDGER = Path(os.environ.get("HF_LEDGER") or "/var/lib/dot-bridge/higgsfield_ledger.jsonl")
REF_SHEET = "/var/lib/story-images/refs/body_sheet.png"   # Vincent 2026-11-09: "The face drift can be fix with a full references sheet of Scarlett", "multimodalla so just referecne it in with a good prompting"
IDENTITY_REFS = ("/var/lib/story-images/refs/identity.jpg", "/var/lib/story-images/refs/face_close.jpg", REF_SHEET)
LINK_ROOTS = ("/var/lib/reel-sources", "/var/lib/story-images/refs",
              "/var/lib/story-inspo")   # v229: Story image sources (core/story_images.higgsfield_records)
SCHEMA = "higgsfield_step.v216b"
OWNER_WORDS = ('Vincent 2026-10-28 08:06 ICT: "Nah lets do 27 credits for wan 3.0 if its longer than 15 sec run it through'
               ' kling 4.0" / 11:14 ICT: "No test" / 11:25 ICT: "Yes i only need u to use my higgsifield account for genetion"'
               ' / "The server like claude and shit dojt need it"')

# rule values (config, not code: state/higgsfield_step.json "config" overrides these defaults)
DEFAULTS = {
    "enabled": True,                 # the bridge refuses Kling MCP video calls while on (no silent fallback)
    "wan_max_s": 15,                 # source <= 15 s -> Wan 3.0, longer -> Kling 4.0 (Vincent 08:06 ICT)
    "wan_ref_max_s": None,           # audit1-1202: a Wan reference render (frame + identity + source video) is cut to this many s (core/engine_rule; None = off)
    "short_model": "wan3_0",
    "long_model": "kling4_0",
    "long_mode": "reference-to-video",
    "resolution": "720p",
    "aspect_ratio": "9:16",
    "expected_credits": {"wan3_0@720p": 27},   # Vincent 08:06 ICT "27 credits for wan 3.0"; others: the get_cost preflight
    "expected_credits_per_s": {"wan3_0@720p": 3},   # MEASURED Nov 28-30: 30 Wan renders of 7-15 s, each 3 credits a second (wanlong-1130)
    "wan_max_since": None,           # ISO time the current wan_max_s took effect (older renders are judged by 15; core/system_map r5)
    "director": False,               # director-1130: core/reel_director watches the source + looks at the first frame and writes the outfit / extra element / action lines
    "director_model": None,          # None = core/reel_director.MODEL
    "director_hold": True,           # director-hold-1201 (Vincent Dec 1: no silent fallback): no director read = the video row WAITS
    "credit_floor": 150,             # soft: stop and tell COS when the balance is under this
    "link_ttl_h": 6,
    "duration_tol_s": 1.0,
    "max_import_mb": 50,             # media_import_url limit; a bigger source gets a 720p copy
    "recent_h": 48,
}
MODELS = {   # min/max whole seconds per model (models_explore 2026-10-28 11:27 ICT)
    "wan3_0": (2, 30), "kling4_0": (3, 30),
    "motion_control": (3, 30), "hf_mult_motion_control": (3, 30), "kling3_0_motion_control": (3, 30),
}
MOTION_OPTIONS = ("motion_control", "hf_mult_motion_control", "kling3_0_motion_control")
LIVE_JOB_STATES = ("claimed", "running", "waiting")
NOT_REEL_WORKSTREAMS = ("carousels", "carousel", "stories")
_IMG = (".jpg", ".jpeg", ".png", ".webp")
_VID = (".mp4", ".mov", ".webm", ".m4v")
PROMPT = ("Recreate the reference video exactly with the woman from the reference image: copy the source motion, body"
          " movement, timing, camera movement and framing exactly; add no new action, gesture, object or camera move. Keep"
          " her face and identity, hair, outfit and background exactly as in the reference image (her identity photos are the"
          " same woman). Neutral relaxed face unless the source motion changes it. Vertical 9:16, natural handheld phone-camera"
          " look, realistic skin and lighting. The reference video gives only her motion, timing, camera and words: never"
          " take the face, hair, outfit, body or any person from the video.")   # R-SOURCE-VIDEO 2026-11-07


class Refused(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(ts) -> float:
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _read(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _dump(path: Path, data, mode=0o600, group: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.stem + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h, ensure_ascii=False, indent=1)
            h.flush()
            os.fsync(h.fileno())
        os.chmod(name, mode)
        if group and os.geteuid() == 0:
            try:
                os.chown(name, 0, grp.getgrnam(group).gr_gid)
            except KeyError:
                pass
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _flock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as h:
        fcntl.flock(h.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(h.fileno(), fcntl.LOCK_UN)


def _empty() -> dict:
    return {"schema": SCHEMA, "config": {}, "records": {}, "log": [], "owner_words": OWNER_WORDS}


def load() -> dict:
    d = _read(STORE, _empty())
    for k, v in _empty().items():
        d.setdefault(k, copy.deepcopy(v))
    return d


def _save(d: dict) -> None:
    d["updated_at"] = _now()
    d["log"] = d.get("log", [])[-400:]
    _dump(STORE, d)


def config(d: dict | None = None) -> dict:
    d = d if d is not None else load()
    c = copy.deepcopy(DEFAULTS)
    c.update({k: v for k, v in (d.get("config") or {}).items() if k in DEFAULTS})
    return c


# ---------------------------------------------------------------- signed links (/media/h/<token>, reels-dash)
def _ro():
    import reel_observation as RO
    return RO


def media_link(path: str, ttl_s: int) -> dict:
    RO = _ro()
    p = Path(str(path)).resolve()
    exp = int(time.time() + max(300, min(int(ttl_s), 12 * 3600)))
    payload = RO._b64(json.dumps({"p": str(p), "e": exp}, separators=(",", ":")).encode())
    sig = RO._b64(hmac.new(RO._key(), b"higgsfield:" + payload.encode(), hashlib.sha256).digest())
    return {"url": f"{RO.MEDIA_HOST}/media/h/{payload}.{sig}", "expires_at": datetime.fromtimestamp(exp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def media_verify(token: str):
    """The file a /media/h/ token points at, or None (bad signature, expired, outside the media roots, not image/video)."""
    try:
        RO = _ro()
        payload, sig = str(token).split(".", 1)
        good = RO._b64(hmac.new(RO._key(), b"higgsfield:" + payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, sig):
            return None
        dd = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(dd["e"]) < time.time():
            return None
        raw = str(dd["p"])
        if raw.startswith(RO._WORKER_ROOT + "/"):   # coder-1123: links signed inside the Marketing MCP worker (its bind mount of ROOT), as RO v199
            raw = str(RO.ROOT) + raw[len(RO._WORKER_ROOT):]
        p = Path(raw).resolve()
        if p.suffix.lower() not in _IMG + _VID or not p.is_file():
            return None
        roots = [Path(r) for r in LINK_ROOTS] + list(RO.media_roots())
        if not any(str(p).startswith(str(r.resolve()) + os.sep) for r in roots if r.exists()):
            return None
        return p
    except Exception:
        return None


# ---------------------------------------------------------------- inputs
def ffprobe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise Refused("ffprobe failed: " + (r.stderr or "")[:200])
    j = json.loads(r.stdout or "{}")
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), None)
    if not v:
        raise Refused("no video stream")
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = str((v.get("tags") or {}).get("rotate") or "") or next((str(int(abs(float(x.get("rotation", 0))))) for x in v.get("side_data_list") or [] if "rotation" in x), "")
    if rot in ("90", "270"):
        w, h = h, w
    dur = float((j.get("format") or {}).get("duration") or v.get("duration") or 0)
    return {"duration_s": round(dur, 3), "width": w, "height": h, "codec": v.get("codec_name"),
            "format": (j.get("format") or {}).get("format_name"), "bytes": int((j.get("format") or {}).get("size") or 0)}


def _code(url: str) -> str | None:
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{5,40})", str(url or ""))
    return m.group(1) if m else (str(url)[3:] if str(url).startswith("ig:") else None)


def _card(ec_id: str) -> dict:
    cards = (_read(STATE / "episode_cards.json", {}).get("cards") or {})
    c = cards.get(ec_id) if isinstance(cards, dict) else next((x for x in cards if isinstance(x, dict) and x.get("id") == ec_id), None)
    return c if isinstance(c, dict) else {}


# capclean-1115 (Coder, wake camp_0015 volume: job-20261112-camp0015-c2-ec18-rv1 failed QA, 26.25 credits): wan3_0 copies a source's
# burned-in captions even with five NO CAPTIONS lines in the prompt (4 Wan cases; Kling drops them). The source pack already knows
# the caption boxes, so a Wan render gets Video 1 with the captions inpainted out (/usr/local/bin/caption-inpaint: OpenCV inpaint,
# no blur band, free). A clip that still shows caption text after the passes is never handed out (no paid render on it).
# kclean-1129 (Coder, wake camp_0015 volume: job-20261128-camp0015-c2-de5rb3-rv1, Kling 4.0 render 0f5b79ac, 54 credits, copied all
# four burned-in captions of De-5rB3RIx2): Kling does copy captions too, so its Video 1 gets the same clean pass.
CLEAN_MODELS = ("wan", "kling")
CAPTION_INPAINT = "/usr/local/bin/caption-inpaint"


def _pack_captions(code: str | None) -> list:
    import source_pack as SP
    return list((SP.load()["packs"].get(code or "") or {}).get("captions") or [])


def _caption_bands(caps: list) -> list:
    """Caption boxes -> height bands (fractions), padded 0.01, overlapping ones merged."""
    bands = []
    for c in sorted(caps, key=lambda c: float(c.get("y0") or 0)):
        try:
            a, b = max(float(c["y0"]) - 0.01, 0.0), min(float(c["y1"]) + 0.01, 1.0)
        except (KeyError, TypeError, ValueError):
            continue
        if bands and a <= bands[-1][1]:
            bands[-1] = (bands[-1][0], max(bands[-1][1], b))
        else:
            bands.append((a, b))
    return bands


def _caption_left(path: Path, caps: list, bands: list) -> list:
    """Caption-like words still seen inside the bands at each caption window's middle (OCR, as the source pack reads them)."""
    import source_pack as SP
    left = []
    for c in caps:
        s0, e0 = float(c.get("start") or 0), float(c.get("end") or 0)
        k = max(1, min(6, int((e0 - s0) / 0.75)))   # [coder-1119 box2] was the middle only: EC33 kept a box at 10.75 s in a 10.25-12.25 window
        for t in sorted({round(s0 + (e0 - s0) * (i + 0.5) / k, 2) for i in range(k)} | {round((s0 + e0) / 2, 2)}):
            im = SP._frame_or_none(str(path), t, 720)
            if im is None:
                continue
            for w in SP._read_text(im):
                y = w["y"] + w["h"] / 2
                if any(a <= y <= b for a, b in bands) and sum(ch.isalnum() for ch in w["t"]) >= 3:
                    left.append(f"{t:g}s:{w['t']}")
    return left


CLEAN_WIDTH = 720       # preflight1203 C-MK10: Wan renders at 720p; a wider source is cleaned from a 720 px copy (1440 px = 4x the pixels)
CLEAN_PASS_S = 420      # one caption-inpaint pass (unchanged limit)
CLEAN_RETRY_S = 1800    # a failed clean waits 30 min before the same clip is tried again (not every 2 min inside the lock)
# making2-1202 C-MK13: the clean runs in its own step (python -m core.higgsfield_step clean, higgsfield-clean.timer, own 30-min
# unit and lock), never inside the step's locked 15-minute run: the run queues the clip and the row waits for the cleaned copy.
CLEAN_QUEUE = OUT_DIR / "clean_queue.json"
CLEAN_QLOCK = OUT_DIR / ".clean_queue.lock"
CLEAN_RUN_LOCK = OUT_DIR / ".clean_run.lock"
CLEAN_RUN_S = 1500      # the clean step starts no new clip after 25 min (its unit allows 30)
CLEAN_KEEP_H = 48       # a request the run has not asked for again in 2 days is dropped
CLEAN_WAIT = ("source clip waits for its caption removal (the separate clean step, every 2 min, outside this run); "
              "nothing is generated meanwhile")


def _clean_fail_file(out: Path) -> Path:
    return out.with_name(out.name + ".fail.json")


def _inpaint(cur: Path, nxt: Path, a: float, b: float) -> None:
    """One caption-inpaint pass. A pass over its time limit is a plain Refused (C-MK10: TimeoutExpired used to escape)."""
    try:
        r = subprocess.run([CAPTION_INPAINT, str(cur), str(nxt), f"{a:.3f}", f"{b:.3f}"], capture_output=True, text=True,
                           timeout=CLEAN_PASS_S)
    except subprocess.TimeoutExpired:
        for t in (nxt, Path(str(nxt) + ".v.mp4")):
            try:
                t.unlink()
            except OSError:
                pass
        raise Refused(f"caption clean: one pass ran over {CLEAN_PASS_S // 60} min (busy server or long clip); the source's"
                      f" captions are not removed yet, tried again in {CLEAN_RETRY_S // 60} min")
    if r.returncode != 0 or not nxt.is_file():
        raise Refused("caption inpaint failed: " + (r.stderr or r.stdout or "")[-200:])


def _clean_clip(src: Path, key: str, caps: list, max_width: int = CLEAN_WIDTH) -> Path:
    """Video 1 without the source's burned-in captions (Wan renders). No captions in the pack = the source as is.
    C-MK10 (preflight1203): a source wider than max_width is cleaned from a max_width copy (CLEAN_WIDTH=720 for Wan sources;
    max_width=0 preserves native resolution for 1080p finished-master wipes); a failed clean is recorded next to the clip and
    the same clip waits CLEAN_RETRY_S before the next try."""
    bands = _caption_bands(caps)
    if not bands:
        return src
    CLIPS.mkdir(parents=True, exist_ok=True)
    out = _clean_out(key)
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        if max_width > 0:
            return out
        try:
            if int(ffprobe(out).get("width") or 0) >= int(ffprobe(src).get("width") or 0):
                return out
        except Refused:
            pass
    fail = _clean_fail_file(out)
    try:
        last = json.loads(fail.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    if isinstance(last, dict) and time.time() - float(last.get("ts") or 0) < CLEAN_RETRY_S \
            and float(last.get("src_mtime") or 0) == src.stat().st_mtime:
        raise Refused(f"caption clean failed at {last.get('at')} ({str(last.get('why') or '')[:120]}); the next try is"
                      f" {CLEAN_RETRY_S // 60} min after that")
    cur, tmps, left = src, [], []
    try:
        try:
            width = int(ffprobe(src).get("width") or 0)
        except Refused:
            width = 0
        if max_width > 0 and width > max_width:   # C-MK10: Wan source passes run on a 720 px copy (same frames, timing and sound)
            w = CLIPS / f".{out.stem}.w{max_width}.mp4"
            tmps.append(w)
            try:
                r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(src), "-vf", f"scale={max_width}:-2",
                                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "128k",
                                    "-movflags", "+faststart", str(w)], capture_output=True, text=True, timeout=CLEAN_PASS_S)
            except subprocess.TimeoutExpired:
                raise Refused(f"caption clean: the {max_width} px copy took over {CLEAN_PASS_S // 60} min (busy server);"
                              f" tried again in {CLEAN_RETRY_S // 60} min")
            if r.returncode != 0 or not w.is_file():
                raise Refused(f"caption clean: could not make the {max_width} px copy: " + (r.stderr or "")[-200:])
            cur = w
        for a, b in bands:   # one pass removes the strongest line in the band; a band taller than one line gets a second pass
            for _ in range(2 if b - a > 0.06 else 1):
                nxt = CLIPS / f".{out.stem}.p{len(tmps)}.mp4"
                tmps.append(nxt)
                _inpaint(cur, nxt, a, b)
                cur = nxt
        left = _caption_left(cur, caps, bands)
        if left:   # one more pass over every band, then it must be clean
            for a, b in bands:
                nxt = CLIPS / f".{out.stem}.p{len(tmps)}.mp4"
                tmps.append(nxt)
                _inpaint(cur, nxt, a, b)
                cur = nxt
            left = _caption_left(cur, caps, bands)
        # capqa-1118 (Vincent: "the bots not suppose to stop ... Yes on B, upgrade the qa"): leftover words never park the Reel. The
        # best-cleaned clip goes out (the prompt carries NO_TEXT_LINE) and autopost QA judges the render's captions: clean ones are
        # kept with no second subtitle layer, garbled ones are held. The leftovers are recorded next to the clip.
        os.chmod(cur, 0o644)
        os.replace(cur, out)
        tmps.remove(cur)
        _left_file(out).write_text(json.dumps(left[:20]), encoding="utf-8")
        try:
            fail.unlink()
        except OSError:
            pass
        return out
    except Refused as exc:
        try:
            fail.write_text(json.dumps({"ts": time.time(), "at": _now(), "why": str(exc)[:300],
                                        "src_mtime": src.stat().st_mtime}), encoding="utf-8")
        except OSError:
            pass
        raise
    finally:
        for t in tmps:
            try:
                t.unlink()
            except OSError:
                pass


def _clean_out(key: str) -> Path:
    return CLIPS / (re.sub(r"[^A-Za-z0-9._-]", "_", key) + "-clean.mp4")


def _read_queue() -> dict:
    try:
        q = json.loads(CLEAN_QUEUE.read_text(encoding="utf-8"))
        return q if isinstance(q, dict) else {}
    except (OSError, ValueError):
        return {}


CLEAN_AHEAD_MAX = 4    # blocks-1202: whole-source cleans queued ahead of jobs at once (the server is busy; live rows go first)


def source_clean_key(src: Path) -> str:
    """blocks-1202: the clean-queue key of a whole source file, cleaned BEFORE its job exists (slot_ready.inputs_check)."""
    return "src-" + Path(src).name


def source_clean(src: Path, caps: list, queue: bool = True):
    """blocks-1202: the caption-clean clip of this whole source file when the clean step has made it (fresh for this file), else None
    (queued for the clean step when queue=True). No captions = the source as is. Never cleans here (the clean step does)."""
    src = Path(src)
    if not _caption_bands(caps):
        return src
    out = _clean_out(source_clean_key(src))
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    if queue:
        key = source_clean_key(src)
        with _flock(CLEAN_QLOCK):
            q = _read_queue()
            old = q.get(key) or {}
            if not old and sum(1 for k in q if str(k).startswith("src-")) >= CLEAN_AHEAD_MAX:
                return None   # full: asked again on the next check

            q[key] = {"src": str(src), "caps": caps, "asked_at": _now(), "ts": time.time(),
                      "first_ts": old.get("first_ts") if old.get("src") == str(src) else time.time()}
            _dump(CLEAN_QUEUE, q, mode=0o640)
    return None


def _clean_cached(src: Path, key: str, caps: list) -> Path:
    """C-MK13, inside the locked run: the cleaned clip when the clean step made it (fresh for this source); else the clip is
    queued for the clean step and the row waits (a recorded failed clean is the reason). No captions = the source as is.
    blocks-1202: a clean of the whole source made before the job (source_clean) is used first."""
    if not _caption_bands(caps):
        return src
    pre = _clean_out(source_clean_key(src))
    if pre.is_file() and pre.stat().st_mtime >= src.stat().st_mtime:
        return pre
    out = _clean_out(key)
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    with _flock(CLEAN_QLOCK):
        q = _read_queue()
        old = q.get(key) or {}
        q[key] = {"src": str(src), "caps": caps, "asked_at": _now(), "ts": time.time(),
                  "first_ts": old.get("first_ts") if old.get("src") == str(src) else time.time()}
        _dump(CLEAN_QUEUE, q, mode=0o640)
    try:
        last = json.loads(_clean_fail_file(out).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    if isinstance(last, dict) and float(last.get("src_mtime") or 0) == src.stat().st_mtime:
        raise Refused(f"caption clean failed at {last.get('at')} ({str(last.get('why') or '')[:120]}); the clean step tries again"
                      f" {CLEAN_RETRY_S // 60} min after that")
    raise Refused(CLEAN_WAIT)


def clean_run(log=print, max_s: float = CLEAN_RUN_S) -> dict:
    """C-MK13: the clean step. Cleans the queued clips (oldest request first) with _clean_clip, outside the Higgsfield step's lock;
    one clean step at a time; a clip in its retry wait stays queued; a source that is gone, or not asked for in CLEAN_KEEP_H, is
    dropped. Spends nothing (local caption-inpaint)."""
    out = {"cleaned": [], "waiting": [], "dropped": [], "busy": False}
    CLEAN_RUN_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(CLEAN_RUN_LOCK, "a+b") as h:
        try:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {**out, "busy": True}
        t0 = time.time()
        with _flock(CLEAN_QLOCK):
            q = _read_queue()
        for key, r in sorted(q.items(), key=lambda kv: (str(kv[0]).startswith("src-"), float((kv[1] or {}).get("first_ts") or 0))):   # blocks-1202: live rows first
            if time.time() - t0 > max_s:
                break
            src = Path(str((r or {}).get("src") or ""))
            done = None
            if not src.is_file() or time.time() - float((r or {}).get("ts") or 0) > CLEAN_KEEP_H * 3600:
                done = "dropped"
            else:
                try:
                    _clean_clip(src, key, (r or {}).get("caps") or [])
                    done = "cleaned"
                except Exception as exc:  # noqa: BLE001  a failed or waiting clean stays queued; the run's row says why
                    out["waiting"].append({"key": key, "why": str(exc)[:200]})
                    log(f"clean {key}: {str(exc)[:160]}")
            if done:
                out[done].append(key)
                with _flock(CLEAN_QLOCK):
                    q2 = _read_queue()
                    if (q2.get(key) or {}).get("src") == (r or {}).get("src"):
                        q2.pop(key, None)
                        _dump(CLEAN_QUEUE, q2, mode=0o640)
    return out


def _left_file(clip: Path) -> Path:
    return clip.with_name(clip.name + ".left.json")


def caption_leftovers(clip: Path) -> list:
    """Caption-like words still readable in a cleaned clip (capqa-1118); [] when clean or unknown."""
    try:
        return list(json.loads(_left_file(Path(clip)).read_text(encoding="utf-8")) or [])
    except (OSError, ValueError):
        return []


def _clip_for_import(src: Path, key: str, max_mb: int) -> Path:
    """media_import_url takes <= 50 MB: a bigger source gets one 720p H.264 copy (same motion/timing; audio kept)."""
    if src.stat().st_size <= max_mb * 1024 * 1024:
        return src
    CLIPS.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT_DIR, 0o750)
    out = CLIPS / (re.sub(r"[^A-Za-z0-9._-]", "_", key) + "-720.mp4")
    if out.is_file() and out.stat().st_size <= max_mb * 1024 * 1024 and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    tmp = out.with_name("." + out.name + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(src), "-vf", "scale=720:-2", "-c:v", "libx264",
                        "-preset", "medium", "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not tmp.is_file():
        raise Refused("could not make the 720p import copy: " + (r.stderr or "")[:200])
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)
    if out.stat().st_size > max_mb * 1024 * 1024:
        raise Refused(f"the source clip is still over {max_mb} MB at 720p")
    return out


def _live_jobs() -> list[dict]:
    """Live grok Reel jobs from the bridge queue (read-only)."""
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return []
    try:
        rows = db.execute("SELECT job_id, state, payload FROM jobs WHERE state IN (%s)" % ",".join("?" * len(LIVE_JOB_STATES)),
                          LIVE_JOB_STATES).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        db.close()
    out = []
    for job_id, state, payload in rows:
        try:
            p = json.loads(payload or "{}")
        except ValueError:
            continue
        if str(p.get("executor") or "") != "grok" or str(p.get("workstream") or "") in NOT_REEL_WORKSTREAMS:
            continue
        cards = [c for c in p.get("reel_cards") or [] if isinstance(c, dict) and c.get("ec_id")]
        if cards:
            out.append({"job_id": job_id, "state": state, "payload": p, "cards": cards})
    return out


def _job_states(ids) -> dict:
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=10)
        try:
            return {j: s for j, s in db.execute("SELECT job_id, state FROM jobs WHERE job_id IN (%s)" % ",".join("?" * len(ids)), list(ids))}
        finally:
            db.close()
    except sqlite3.Error:
        return {}


def _override(payload: dict, ec_id: str, card: dict) -> str | None:
    for v in ((payload.get("plan") or {}).get("video_model"), payload.get("video_model"), card.get("video_model")):
        if isinstance(v, dict):
            v = v.get(ec_id) or v.get("*")
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _trim_clip(src: Path, key: str, seconds: float) -> Path:
    """ap1128 E (R-ENGINE-WAN): a COPY of the source cut to its first `seconds` (re-encoded so the cut is exact; audio kept). Same
    ffmpeg shape as _clip_for_import; the original file is never touched. The same copy is reused while it is newer than the source."""
    CLIPS.mkdir(parents=True, exist_ok=True)
    out = CLIPS / (re.sub(r"[^A-Za-z0-9._-]", "_", key) + f"-t{seconds:g}.mp4")
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    tmp = out.with_name("." + out.name + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(src), "-t", f"{seconds:.3f}", "-c:v", "libx264",
                        "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not tmp.is_file():
        raise Refused(f"could not make the {seconds:g} s copy of the source: " + (r.stderr or "")[:200])
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)
    return out


def _render_source(src: Path, key: str, code, cfg: dict, override, model_id, ok) -> dict:
    """The engine for this Reel and the clip it is rendered from. R-ENGINE-WAN (core/engine_rule) decides once it is live; until
    then exactly the old choose_model path. {model, why, duration, info, clip, lock, captions_removed, captions_left}."""
    import engine_rule as ER
    info = ffprobe(src)
    dur = info["duration_s"]
    pick = ER.choose(dur, cfg, override, model_id=model_id, ok=ok)
    model, why = pick["model"], pick["why"]
    base = src
    if pick["trim_to"]:
        base = _trim_clip(src, key, float(pick["trim_to"]))
        cut = ffprobe(base)
        info = dict(info, duration_s=cut["duration_s"], bytes=cut["bytes"], original_duration_s=dur, trimmed_to_s=float(pick["trim_to"]))
        dur = cut["duration_s"]
    lo, hi = MODELS[model]
    duration = int(round(dur))
    if not lo <= duration <= hi:
        raise Refused(f"source is {dur:.1f} s; {model} makes {lo}-{hi} s (no trim/fallback here: tell COS)")
    caps = _pack_captions(code) if model.startswith(CLEAN_MODELS) else []
    _clean = _clean_cached(base, key, caps) if model.startswith(CLEAN_MODELS) else base   # C-MK13: never cleaned in the run
    left = caption_leftovers(_clean) if _clean != base else []
    clip = _clip_for_import(_clean, key, int(cfg["max_import_mb"]))
    return {"model": model, "why": why, "duration": duration, "info": info, "clip": clip, "lock": pick["lock"],
            "captions_removed": bool(model.startswith(CLEAN_MODELS) and _caption_bands(caps)), "captions_left": left}


def expected_for(model: str, duration, cfg: dict):
    """wanlong-1130 (Vincent Nov 30: Wan 3.0 now makes more than 15 s, no Kling route): the credit ceiling the Producer stops at.
    The flat number covers a render up to 15 s; a longer one is priced by the second, so the ceiling is the larger of the two.
    None = no number on record for this model (the get_cost preflight and the credit floor decide)."""
    key = f"{model}@{cfg['resolution']}"
    flat = (cfg.get("expected_credits") or {}).get(key)
    per = (cfg.get("expected_credits_per_s") or {}).get(key)
    if per is None:
        return flat
    by_len = int(-(-float(per) * float(duration or 0) // 1))
    return by_len if flat is None else max(flat, by_len)


def choose_model(duration_s: float, cfg: dict, override: str | None = None) -> tuple[str, str]:
    if override:
        if override not in MODELS:
            raise Refused(f"video_model {override!r} is not one of {', '.join(MODELS)}")
        return override, "job/EC field video_model = " + override + (" (motion-transfer option, chosen explicitly)" if override in MOTION_OPTIONS else "")
    if duration_s <= float(cfg["wan_max_s"]) + 0.5:   # whole seconds: a 15.4 s source is a 15 s generation
        return cfg["short_model"], f"source {duration_s:.1f} s <= {cfg['wan_max_s']} s -> {cfg['short_model']}"
    return cfg["long_model"], f"source {duration_s:.1f} s > {cfg['wan_max_s']} s -> {cfg['long_model']} ({cfg['long_mode']})"


SINGLE_TAKE_BAD = re.compile(r"\b(then|next scene|cut to|second angle|scene 2|after that|meanwhile)\b", re.I)


def _producer_prompt(job_id: str, ec_id: str, p: dict, card_ref: dict, n_cards: int) -> tuple[str | None, str]:
    """[Coder 2026-11-03] The Producer's own per-Reel video prompt (skill step 5). Sources, first hit wins: reel_cards[].prompt,
    plan.video_prompt[ec] / plan.video_prompt, payload video_prompt, <jobdir>/output/video_prompt.<EC>.txt, output/video_prompt.txt (one-EC jobs).
    None + a reason when missing."""
    cands = [("reel card prompt", card_ref.get("prompt"))]
    vp = (p.get("plan") or {}).get("video_prompt")
    cands += [("plan.video_prompt", vp.get(ec_id) if isinstance(vp, dict) else vp), ("payload video_prompt", (p.get("video_prompt") or {}).get(ec_id)
              if isinstance(p.get("video_prompt"), dict) else p.get("video_prompt"))]
    jd = Path("/home/reels/.dot-bridge/work") / job_id / "output"
    files = [jd / f"video_prompt.{ec_id}.txt"] + ([jd / "video_prompt.txt"] if n_cards == 1 else [])
    for f in files:
        try:
            cands.append((f"job file {f.name}", f.read_text(encoding="utf-8")))
        except OSError:
            pass
    for src, v in cands:
        if isinstance(v, str) and v.strip():
            v = v.strip()
            if len(v) < 60:
                return None, f"the prompt from {src} is too short ({len(v)} chars): use prompt_template"
            # [Coder 2026-11-05] Vincent ~12:00 ICT on PB-BF999E910E: "drop the check"; the Producer audits its own one-take prompt
            return v, src
    return None, ("no per-Reel video prompt from the Producer: write it with bridge_grok_write_output as video_prompt." + ec_id
                  + f".txt: it starts with the numbered reference legend (prompt_template: Image 1 = approved first frame, 2-3 = {_N1U}"
                  " IDENTITY in Brand Core words, 4 = her reference sheet, Video 1 = the source Reel), then the fixed lines and the exact spoken words in quotes")


# ---- Pre-payment gates (Vincent 2026-11-07 ~23:00-23:15 ICT; PC Claude): R-SOURCE-VIDEO, R-REF-LEGEND, R-RENDER-CAP -------------
# Every check runs in prepare(), BEFORE a row hands out its signed links: a Reel that fails any of them spends 0 credits.
GATES_VERSION = "gates-20261107"
RENDER_CAP = 2          # paid Higgsfield video renders per EC, across its r2/r3 jobs; then ONE decision card (default park)
FRAME_MIN = 75          # R-FRAME-BAR: the chosen first frame of a "pass" USR audit
N_IMAGES = 4            # build_params image_references, upload order: ref_pic, face_close, identity, body_sheet
HELD = "awaiting_ref_lock"   # facelock-1201: a video / first-frame row held because her locked pictures do not match refs.json
DIRECTOR_WAIT = "awaiting_director"   # director-hold-1201: a video row waiting for the smart prompter's read (0 credits)
DIRECTOR_CARD = None        # director-hold-1201: tests put a card stub here; None = the card helper core/stop_alarms uses
PAID_EXTRA = STATE / "higgsfield_paid_extra.json"   # paid renders the ledger never recorded (e.g. EC32 job c6, attached by hand)
CAP_WORDS = ('Vincent 2026-11-07: "Yeah they ruined my credits recently shit" / "yeah please implement thats painful it burn my '
             'credits"')
_HAIR_COLOURS = ("blonde", "blond", "brown", "brunette", "black", "dark", "red", "auburn", "ginger", "platinum", "grey", "gray",
                 "silver", "pink", "blue", "purple", "copper", "chestnut", "caramel", "strawberry", "raven", "jet")
_LEG_IMG = re.compile(r"^\s*(?:[-*]\s*)?Image\s+(\d+)\s*[=:]\s*(.+)$", re.I | re.M)
_LEG_VID = re.compile(r"^\s*(?:[-*]\s*)?Video(?:\s+1)?\s*[=:]\s*(.+)$", re.I | re.M)
_SRC_PERSON = re.compile(r"\b(?:source|original|other)[- ](?:woman|girl|lady|creator|model|person)\b"
                         r"|\b(?:woman|girl|lady) (?:in|from) the (?:video|source|reference video)\b", re.I)
_NEG = re.compile(r"\b(?:never|not|no|don'?t|do not|without|only)\b", re.I)


def _find_bc(o):
    if isinstance(o, dict):
        if o.get("id") == "BC-01":
            return o
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = _find_bc(v) if isinstance(v, (dict, list)) else None
            if r:
                return r
    return None


_M1_NAME, _M1_TONES = f"{_N1}", " with no orange, copper or ginger tones"


class NoModel(Exception):
    pass


def model_of(payload: dict) -> str:
    """[models-1111] The model a job is for. One model on the server = her (today's behaviour). Two or more = the job must
    resolve to one (its own model_id, its Test, its account) or nothing is generated."""
    import models as _MD
    d = _MD.load()
    _why = _MD.job_conflict(payload or {}, d)   # ap1129 FX2 (simulator M3c): fields that disagree = refused, never one of them
    if _why:
        raise NoModel(_why)
    mid = _MD.of_job(payload or {}, d)
    if not mid and len(d["models"]) == 1:
        mid = _MD.default(d)
    if not mid:
        raise NoModel("this job's account belongs to no model: Vincent or Elle sets it on the Models page; nothing is generated until then")
    return mid


def _model_or_none(job: dict) -> str | None:
    """ap1129 D4: model_of() for a caller that only needs to know whose pictures to use; a refusal is None (the caller keeps
    today's path and the refusal itself happens in prepare())."""
    try:
        return model_of((job or {}).get("payload") or {})
    except Exception:  # noqa: BLE001
        return None


def identity_refs(model_id: str | None = None) -> tuple:
    """[models-1111] Upload order identity, face close-up, reference sheet, from THIS model's folder only."""
    if model_id:
        import models as _MD
        idn = _MD.identity(model_id)
        if idn is not None:
            return (idn["refs"]["identity"], idn["refs"]["face_close"], idn["refs"]["sheet"])
    return IDENTITY_REFS


def _renamed(text, bc: dict | None):
    """[models-1111] The fixed lines are written for the first model; another model gets her own name, hair words and Brand Core id."""
    if not text or not bc or bc.get("name", _M1_NAME) == _M1_NAME:
        return text
    base = brand_core()
    tones = (" with no " + bc["hair_avoid"] + " tones") if bc.get("hair_avoid") else ""
    return (str(text).replace(_M1_TONES, tones).replace(base["hair"], bc["hair"]).replace("Brand Core " + base["id"], "Brand Core " + bc["id"])
            .replace(_M1_NAME.upper(), bc["name"].upper()).replace(_M1_NAME, bc["name"]))


def _persona_hair(model_id: str | None) -> str | None:
    """personalooks-1123: the words of her persona hairstyle look (models.json workshop.persona.hair_ref -> look store hair entry)."""
    try:
        reg = _read(STATE / "models.json", {})
        models = reg.get("models") or {}
        mid = model_id or next((k for k, m in models.items() if m.get("offer_source") == "business_state"), None)
        ref = str((((models.get(mid) or {}).get("workshop") or {}).get("persona") or {}).get("hair_ref") or "")
        m = re.search(r"LK-[0-9a-f]{6,}", ref)
        e = (_read(STATE / "look_library.json", {}).get("entries") or {}).get(m.group(0)) if m else None
        if e and e.get("family") == "hair" and e.get("status") == "active":
            return str(e.get("description") or e.get("tag") or "").strip()[:160] or None
    except Exception:  # noqa: BLE001
        pass
    return None


def brand_core(model_id: str | None = None) -> dict:
    out = _brand_core(model_id)
    hw = _persona_hair(model_id)
    if hw:
        out = {**out, "hair": hw}
    return out


def _brand_core(model_id: str | None = None) -> dict:
    """Identity words. No model / the first model: Scarlett's, from Brand Core BC-01 (state/brand_cores.json,
    never_change_without_instruction). Another model: her own record (core/models.identity); incomplete = Refused."""
    if model_id:
        import models as _MD
        idn = _MD.identity(model_id)
        if idn is not None:
            if not idn["ready"]:
                raise Refused("model " + idn["name"] + " is not set up yet (missing: " + ", ".join(idn["missing"]) + "): nothing is generated for her")
            return {"id": idn["id"], "name": idn["name"], "hair": idn["hair"], "hair_avoid": idn["hair_avoid"], "model": model_id}
    hair = "long honey-brown hair with bangs"
    try:
        bc = _find_bc(_read(STATE / "brand_cores.json", {})) or {}
        hair = next((str(t) for t in bc.get("never_change_without_instruction") or [] if "hair" in str(t).lower()), hair)
    except Exception:  # noqa: BLE001
        pass
    return {"id": "BC-01", "name": f"{_N1}", "hair": hair}


NO_TEXT_LINE = "No subtitles, no on-screen text, no captions anywhere in the video; clean frame."   # Vincent 2026-11-09 ~17:00 ICT: "it didnt add the no subtitles no onscreen text to the promtp"


def no_text_check(prompt: str) -> str | None:
    """Pre-payment gate: the exact line must be in the prompt, outside the quoted spoken words. 'No new captions' does not count: it lets the source's captions through."""
    outside = re.sub(r'["\u201c][^"\u201d]*["\u201d]', " ", str(prompt or "")).replace("\u2011", "-").replace("\u2013", "-")
    if NO_TEXT_LINE.rstrip(".").lower() not in re.sub(r"\s+", " ", outside).lower():
        return f"the prompt must contain this exact line, outside the quoted words: '{NO_TEXT_LINE}'"
    return None


GEN_MODES = ("source", "prompt_only")


def gen_mode_of(job: dict | None = None, item: dict | None = None, cfg: dict | None = None) -> str:
    """nosource-1207 (BRIEF-no-source-mode.md): per-job generation mode. Default 'source' (zero live change until Vincent switches)."""
    for src in (item or {}, (job or {}).get("payload") or {}, job or {}, cfg or {}):
        if isinstance(src, dict) and src.get("gen_mode") == "prompt_only":
            return "prompt_only"
    return "source"


def prompt_template(bc: dict | None = None, gen_mode: str = "source") -> str:
    """The legend every Higgsfield Reel video prompt starts with (upload order = build_params), then the per-Reel take."""
    if bc and bc.get("name", _M1_NAME) != _M1_NAME:
        return _renamed(prompt_template(gen_mode=gen_mode), bc)
    bc = bc or brand_core()
    img_legend = (
        f"Image 1 = APPROVED FIRST FRAME of {_N1U}: her outfit, the setting, the light and her starting pose. Keep it exactly.\n"
        f"Image 2 = {_N1U} IDENTITY, face close-up (Brand Core {bc['id']}: her face, {bc['hair']}). Identity only.\n"
        f"Image 3 = {_N1U} IDENTITY, full photo (Brand Core {bc['id']}: her face, {bc['hair']}). Identity only,"
        " never its clothes or body size.\n"
        f"Image 4 = {_N1U} REFERENCE SHEET: use it only for her face and features from every angle. Never take her body size, pose, outfit or background from it. Her body and outfit come from Image 1."
    )
    if gen_mode == "prompt_only":
        return (
            img_legend + "\n\n"
            f"{_N1} (Images 1-4) starts in the exact pose, outfit and setting of Image 1. {_N1} is the woman in every frame. "
            f"Her face and {bc['hair']} stay exactly as in Images 2, 3 and 4 in every frame, also when she turns her head, with no orange, copper or ginger tones. "
            + NO_TEXT_LINE
        )
    return (img_legend + "\n"
            "Video 1 = the source Reel: copy only the movement, gestures, timing, camera and spoken words. Never copy the source"
            " woman's face, hair, body or outfit, or any captions or on-screen text in it. NO CAPTIONS.\n\n"
            f"{_N1} (Images 1-4) recreates Video 1, starting in the exact pose of Image 1. {_N1} is the woman in every shot, including right after every cut; no other woman takes her place at any point. Anyone else in Video 1 stays as they are. If Video 1 is one continuous take, stay one take; if it has cuts, keep the same cuts. Same movement, gestures,"
            ' timing, camera and words as Video 1. Spoken words, exactly as in the source audio: "<the exact transcript from the Analyst\'s read; if none, write: No spoken words.>"'
            f" Her face and {bc['hair']} stay exactly as in Images 2, 3 and 4 in every frame, also when she turns her head, with no orange, copper or ginger tones. " + NO_TEXT_LINE)


_TAKE_LINE = "same movement, gestures, timing, camera and words as video 1"
_TAKE_MAX = 1500   # the take outside the quoted words: the fixed lines fit, a scene description does not
_TAKE_BAN = re.compile(r"\b(pans?|panning|zooms?|zooming|dolly|tilts?|tilting|tracking shot|handheld|hand-held|close-ups?|wide shot|push[- ]in|pull[- ]back|orbits?|camera (?:moves?|follows?|shakes?|cuts?|stays?)"
                       r"|background|setting|scene|room|location|lighting|outfit|wearing|she wears)\b", re.I)


DIRECTOR_LINES = ("Direction: ", "Outfit: ", "Also in Video 1, keep it: ", "What happens: ")   # core/reel_director.lines


def take_check(prompt: str) -> str | None:
    """USR rework + R-SOURCE-VIDEO (Vincent 2026-11-09 "That went entirely off coures and wasnt copying the sourec video"): after the legend the prompt copies Video 1. It may not describe the scene, action or camera itself."""
    text = str(prompt or "")
    lines = text.splitlines()
    last = max((i for i, ln in enumerate(lines) if re.match(r"\s*(?:[-*]\s*)?(?:Image\s+\d+|Video\s+1)\s*[=:]", ln, re.I)), default=-1)
    # director-1130: the director's own lines (server-written from watching Video 1) may describe the outfit and the action
    take = "\n".join(ln for ln in lines[last + 1:] if not ln.startswith(DIRECTOR_LINES))
    outside = re.sub(r'["\u201c][^"\u201d]*["\u201d]', " ", take)
    if _TAKE_LINE not in re.sub(r"\s+", " ", outside).lower():
        return f"after the legend the prompt must say '{_TAKE_LINE}' (use prompt_template)"
    m = _TAKE_BAN.search(outside)
    if m:
        return f"after the legend, do not describe the scene or camera ('{m.group(0)}'): Video 1 and Image 1 carry them. Only the fixed lines and the exact spoken words in quotes"
    if len(outside) > _TAKE_MAX:
        return f"the take is {len(outside)} characters outside the quoted words (max {_TAKE_MAX}): do not describe the action, Video 1 carries it"
    return None


def legend_check(prompt: str, n_images: int = N_IMAGES, bc: dict | None = None, gen_mode: str = "source") -> str | None:
    return _renamed(_legend_check(prompt, n_images, bc, gen_mode=gen_mode), bc)


def hair_check(text: str, bc: dict) -> str | None:
    """Her hair words come only from Brand Core (R-REF-LEGEND); also used for the worker's first-frame prompt (workerprompt-1202)."""
    text = str(text or "")
    allowed = {w.lower().strip(",.;:()") for w in bc["hair"].split() if "-" in w}   # e.g. honey-brown
    for m in re.finditer(r"((?:[\w'-]+ ){0,3})(?:hair|haired)\b", text, re.I):   # the words right before "hair" (no comma)
        for w in m.group(1).lower().split():
            w = w.strip(".;:'\"()")
            if w and w not in allowed and w not in bc["hair"].lower().split() and any(part in _HAIR_COLOURS for part in w.split("-")):
                return f"hair word '{w}' is not {_N1}'s: her hair comes only from Brand Core {bc['id']} ('{bc['hair']}')"
    hit = re.search(r"\b(?:blonde?|brunette|redhead)\b", text, re.I)
    if hit and hit.group(0).lower() not in bc["hair"].lower():
        return f"'{hit.group(0)}' is not {_N1}'s hair: use Brand Core {bc['id']} words only ('{bc['hair']}')"
    return None


def _legend_check(prompt: str, n_images: int = N_IMAGES, bc: dict | None = None, gen_mode: str = "source") -> str | None:
    """None when the prompt opens with a valid numbered reference legend and stays about Scarlett; else the reason (R-REF-LEGEND)."""
    bc = bc or brand_core()
    text = str(prompt or "")
    first = next((ln for ln in text.strip().splitlines() if ln.strip()), "")
    if not re.match(r"^\s*(?:[-*]\s*)?Image\s+1\s*[=:]", first, re.I):
        return "the prompt must START with the numbered reference legend ('Image 1 = ...', one line per uploaded image, then 'Video 1 = ...')"
    head = text[:3000]
    imgs = [(int(m.group(1)), m.group(2)) for m in _LEG_IMG.finditer(head)]
    nums = [n for n, _ in imgs]
    if nums != list(range(1, len(nums) + 1)):
        return f"the legend must number the images 1..N in upload order (found {nums})"
    if len(nums) != n_images:
        return (f"the legend lists {len(nums)} images but the job uploads {n_images} (Image 1 = approved first frame, 2 = face"
                " close-up, 3 = identity photo, 4 = reference sheet): one legend line per uploaded image")
    ident = [t for _, t in imgs if "IDENTITY" in t and str(bc.get("name") or _M1_NAME).lower() in t.lower()]   # the label, in capitals
    if not ident:
        return f"no image is labelled {_N1U} IDENTITY in the legend"
    if not any(bc["hair"].lower() in t.lower() for t in ident):
        return f"the {_N1U} IDENTITY line must carry the Brand Core {bc['id']} hair words '{bc['hair']}'"
    src = [n for n, t in imgs if re.search(r"\bsource\b", t, re.I)]
    if src:
        return (f"Image {src[0]} is a source image: never upload a source-woman image as an image reference (the source Reel is"
                " only Video 1, for the movement)")
    vid = _LEG_VID.search(head)
    if gen_mode == "prompt_only":
        if vid:
            return "in prompt_only mode, do not include 'Video 1 = ...' in the legend: no source video is sent to generation"
    else:
        if not vid:
            return "the legend needs 'Video 1 = the source Reel: copy only the movement, gestures, timing and camera ...'"
        vt = vid.group(1).lower()
        if not any(w in vt for w in ("movement", "motion", "gesture", "timing")) or "never" not in vt:
            return ("the Video 1 line must say it gives only the movement, gestures, timing and camera, and never the source woman's"
                    " face, hair, body or outfit")
    bad = hair_check(text, bc)
    if bad:
        return bad
    for m in _SRC_PERSON.finditer(text):
        before = re.split(r"[.!?\n]", text[:m.start()])[-1]
        if not _NEG.search(before):
            return (f"the prompt describes the source woman ('{m.group(0)}'): the prompt is about {_N1} only; the source Reel"
                    " gives only the movement (Video 1)")
    return None


def _frame_score(au: dict | None):
    au = au or {}
    att = next((a for a in au.get("attempts") or [] if a.get("n") == au.get("chosen_attempt")), None)
    try:
        return float((att or {}).get("score"))
    except (TypeError, ValueError):
        return None


def paid_renders(ec_id: str) -> list[dict]:
    """Paid Higgsfield video renders of this EC across all its jobs (r2, r3 ...): ledger rows attached, or failed with credits."""
    seen, out = set(), []
    for e in _ledger():
        if e.get("ec_id") != ec_id or (e.get("step") or "video") != "video":
            continue
        if str(e.get("model") or "").startswith(("nano_", "seedream", "gpt_image", "genjutsu")):
            continue
        if not (e.get("kind") == "attached" or (e.get("kind") == "failed" and float(e.get("credits_used") or 0) > 0)):
            continue
        hid = e.get("higgsfield_job_id") or f"{e.get('job_id')}|{e.get('at')}"
        if hid in seen:
            continue
        seen.add(hid)
        out.append({"job_id": e.get("job_id"), "model": e.get("model"), "credits": float(e.get("credits_used") or 0),
                    "at": str(e.get("at") or ""), "note": str(e.get("note") or e.get("reason") or "")[:160], "higgsfield_job_id": hid})
    for x in (_read(PAID_EXTRA, {}).get("ecs") or {}).get(ec_id) or []:
        if x.get("higgsfield_job_id") not in seen:
            out.append(x)
    return out


def render_cap(ec_id: str) -> int:
    """RENDER_CAP + one per "Remake once more" answer Vincent gave on this EC's cap cards."""
    n = RENDER_CAP
    try:
        import problems as PB
        for p in PB._read().get("problems") or []:
            if str(p.get("key") or "").startswith(f"hfcap-{ec_id}-") and str((p.get("answer") or {}).get("text") or "").lower().startswith("remake"):
                n += 1
    except Exception:  # noqa: BLE001
        pass
    return n


def _cap_card(rec: dict, paid: list[dict], cap: int) -> None:
    """ONE decision card for Vincent per EC and count (problems.log dedupes on the key). Default: park."""
    try:
        import problems as PB
        sv = (_read(STATE / "source_video.json", {}).get("jobs") or {})
        why = []
        for p in paid:
            r = sv.get(p.get("job_id")) or {}
            why.append(f"- {p.get('job_id')} {p.get('model')} {p.get('credits'):g} credits ({str(p.get('at'))[:10]})"
                       + (": rendered without the source video (R-SOURCE-VIDEO)" if r.get("source_video") is False else "")
                       + (f": {p['note']}" if p.get("note") else ""))
        cr = sum(float(p.get("credits") or 0) for p in paid)
        ec = rec["ec_id"]
        PB.log(title=(f"Bottleneck: S5 Reel factory. {rec.get('rv_id') or ec} has {len(paid)} paid renders (cap {cap}, {cr:g} credits): remake once"
                      " more, skip the source, or park?"),
               owner="ceo", raised_by="Reel factory guard (R-RENDER-CAP)", kind="decision",
               details=(f"{CAP_WORDS}. {ec} ({rec.get('cluster') or ''}, Test {rec.get('test_id') or '-'}) has {len(paid)} paid Higgsfield"
                        f" video renders; the cap is {cap}. What was made and why it was redone:\n" + "\n".join(why)
                        + "\nNothing more is generated for this Reel until you choose. Default: park."),
               asks_for=["Remake once more (one extra paid render)", "Skip this source (no more renders)", "Park (default)"],
               recommendation="Park (default): nothing more is spent on this Reel until you choose", severity="normal",
               links={"ec_id": ec, "test_id": rec.get("test_id"), "job_id": rec.get("job_id")},
               key=f"hfcap-{ec}-{len(paid)}", actor="core/higgsfield_step R-RENDER-CAP")
    except Exception as exc:  # noqa: BLE001
        rec["cap_card_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"


def _owner_ok(job_id: str, ec_id: str) -> tuple[bool, str]:
    """[Coder 2026-11-03] skill step 4/6: the video row opens only after a PERSON approved the first_frame gate (not the 10-min auto approval)."""
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=10)
        try:
            rows = db.execute("SELECT decision, by, ec_id, ts FROM gates WHERE job_id=? AND gate='first_frame' ORDER BY ts", (job_id,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error as exc:
        return False, f"cannot read the bridge gates ({type(exc).__name__})"
    # [Coder 2026-11-09] the gate tool also stores the short id ("EC04"), so match it too; the rows are already this job's only
    mine = [r for r in rows if str(r[2]).startswith(ec_id) or (str(r[2]) and ec_id.endswith("-" + str(r[2])))]
    ok = [r for r in mine if r[0] == "approved" and not str(r[1] or "").lower().startswith("auto")]
    if ok and (not mine or mine[-1][0] == "approved" or ok[-1][3] >= mine[-1][3]):
        return True, f"approved by {ok[-1][1]}"
    return False, ("no owner OK yet on the first frame (the auto approval does not count): show the owner the single first-frame image (links.ref_pic)"
                   " and get the first_frame gate approved by a person (bridge_gate_decision / jobs page)")


def build_params(model: str, duration: int, cfg: dict, prompt: str = "", gen_mode: str = "source") -> dict:
    """The generate_video params the Producer pastes (media ids come from its own media_import_url calls)."""
    medias = [{"value": "<MEDIA_ID of ref_pic (the approved body-matched frame)>", "role": "image_references"},
              {"value": "<MEDIA_ID of face_close>", "role": "image_references"},
              {"value": "<MEDIA_ID of identity>", "role": "image_references"},
              {"value": "<MEDIA_ID of body_sheet>", "role": "image_references"}]
    if gen_mode != "prompt_only":
        medias.append({"value": "<MEDIA_ID of source_clip>", "role": "video_references"})
    p = {"model": model, "prompt": prompt, "medias": medias,
         "aspect_ratio": cfg["aspect_ratio"], "duration": duration, "resolution": cfg["resolution"],
         "enable_thinking": True, "generate_audio": True, "get_cost": True}
    if model == "kling4_0":
        p["mode"] = cfg["long_mode"]
    if model in MOTION_OPTIONS and gen_mode != "prompt_only":
        p["medias"] = [{"value": "<MEDIA_ID of ref_pic>", "role": "start_image"},
                       {"value": "<MEDIA_ID of source_clip>", "role": "video_references"}]
        p["note"] = "motion-transfer option: check its schema with models_explore before the get_cost preflight"
    return p


def _usr_audits() -> dict:
    d = _read(STATE / "usr_frame.json", {})
    return d.get("audits") or {}


def _usr_enabled() -> bool:
    try:
        import usr_frame as UF
        return bool(UF.config()["enabled"])
    except Exception:
        return bool((_read(STATE / "usr_frame.json", {}).get("config") or {}).get("enabled"))


def _audit_for(audits: dict, ec_id: str, job_id: str) -> dict | None:
    hits = [a for a in audits.values() if a.get("ec_id") == ec_id and a.get("job_id") == job_id]
    hits = hits or [a for a in audits.values() if a.get("ec_id") == ec_id and a.get("status") in ("pass", "flagged")]
    return sorted(hits, key=lambda a: a.get("created_at") or "")[-1] if hits else None


# ---- [Coder 2026-11-10, job-20261110-prerender, card PB-87AE8AB4F8] free pre-render check: face vs Scarlett + setting vs source --------------
# core/prerender_check.py (dlib + numpy, local CPU, 0 credits). prepare() only LOOKS UP the result (it runs under the state lock); run() computes
# it BEFORE taking the lock. Fail = status awaiting_prerender_check, no links. Error / missing input = row flagged prerender_unverified and the
# old behaviour continues (volume never stops on a bug). A person lets a row through with prerender_override {by, words} (row field, or
# state/prerender_override.json under "<job>|<ec>" or the EC id). Package swap (audit mode swap): the setting is meant to change, never checked.
_PRC_PREPASS_OK = False   # set by run(): the pre-pass ran, so a missing result means "computing", not "broken"


def _prerender_gate(rec: dict, au: dict | None, job: dict) -> bool:
    """True = the row is closed here (rec updated, no links). Never raises."""
    try:
        import prerender_check as PC
        ref, src, mode = PC.audit_inputs(au or {})
        res = PC.lookup(ref, src, mode) if ref else None
        if res is None:
            if not _PRC_PREPASS_OK:
                rec["prerender_unverified"] = ["the pre-render pass did not run in this process: not checked"]
                return False
            rec.update(status="awaiting_prerender_check", ref_pic=ref, gates=GATES_VERSION, message=(
                "the free pre-render check (face + setting, 0 credits) has not run on this first frame yet: it runs on the next prep pass,"
                " no links until then"))
            return True
        rec["prerender"] = PC.summary(res)
        if res.get("verdict") == "fail":
            ov = PC.override_for(rec["key"], rec["ec_id"], job.get("_row_override"))
            if ov:
                rec["prerender_override"] = ov
                rec["prerender"]["override"] = {"by": ov.get("by"), "words": str(ov.get("words"))[:200]}
                return False
            rec.update(status="awaiting_prerender_check", ref_pic=ref, gates=GATES_VERSION, message=PC.fail_message(res))
            return True
        if res.get("verdict") == "unverified":
            # blocks-1202 (Vincent Dec 2, "implement and go pull why"): a check that could not measure never stops a row. MEASURED:
            # Nov 30 job ...113098ce32 sat 267 min at awaiting_prerender_check on "no background left once the people are masked",
            # Dec 1 job ...f7afebd17e the same; both blocked. Not measured = recorded as "not measured" and the row goes on. The old
            # switch prerender_unverified_holds (core/factory_settings) is no longer read here. A measured fail still holds.
            rec["prerender_unverified"] = list(res.get("unverified") or ["not verified"])
            ov = PC.override_for(rec["key"], rec["ec_id"], job.get("_row_override"))
            if ov:   # a person's word is still recorded beside it
                rec["prerender_override"] = ov
                rec["prerender"]["override"] = {"by": ov.get("by"), "words": str(ov.get("words"))[:200]}
            rec["prerender_not_measured"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                             "why": rec["prerender_unverified"][:3]}
            rec["prerender_would_hold"] = dict(rec["prerender_not_measured"])   # the doctor's count (core/doctor prerender_would_hold)
        return False
    except Exception as exc:  # noqa: BLE001
        rec["prerender_unverified"] = [f"pre-render check error: {type(exc).__name__}: {str(exc)[:160]}"]
        rec["prerender_not_measured"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "why": rec["prerender_unverified"]}
        return False


def _prerender_prepass(log=print) -> None:
    """Outside the state lock: compute the free check for the first frames of live video rows (cached by file mtime)."""
    global _PRC_PREPASS_OK
    _PRC_PREPASS_OK = False
    try:
        import prerender_check as PC
        d = load()
        cfg = config(d)
        if not cfg["enabled"]:
            _PRC_PREPASS_OK = True
            return
        audits, todo, seen = _usr_audits(), [], set()
        for job in _live_jobs():
            for c in job["cards"]:
                cur = (d["records"] or {}).get(f"{job['job_id']}|{c['ec_id']}")
                if cur and cur.get("status") in ("attached", "higgsfield_failed"):
                    continue
                au = _audit_for(audits, c["ec_id"], job["job_id"])
                if not au or au.get("status") not in ("pass", "flagged"):
                    continue
                ref, src, mode = PC.audit_inputs(au)
                try:   # [models-1111] the face is compared with the references of this job's model
                    _m = model_of(job["payload"])
                except NoModel:
                    continue
                if ref and Path(str(ref)).is_file() and (_m, ref, src, mode) not in seen:
                    seen.add((_m, ref, src, mode))
                    todo.append((_m, ref, src, mode))
        import models as _MD
        for _m in dict.fromkeys(t[0] for t in todo):
            with _MD.working_for(_m):
                PC.precompute([t[1:] for t in todo if t[0] == _m], log=log)
        _PRC_PREPASS_OK = True
    except Exception as exc:  # noqa: BLE001
        log(f"prerender prepass failed (rows carry on flagged prerender_unverified): {type(exc).__name__}: {str(exc)[:200]}")


# ---- [B2 ap1128, Nov 28] identity gate on the first frame: her face + hair vs her identity picture (core/identity_gate.py) --------------
# Local CPU, 0 credits. Switch file state/identity_gate.on (default OFF = the verdict is only recorded on the row, rec["identity_gate"]).
# Same pattern as the pre-render check: run() computes BEFORE the state lock, prepare() only looks up.
_IDG_PREPASS_OK = False


def _identity_prepass(log=print) -> None:
    global _IDG_PREPASS_OK
    _IDG_PREPASS_OK = False
    try:
        import identity_gate as IG
        import models as _MD
        d = load()
        if not config(d)["enabled"]:
            _IDG_PREPASS_OK = True
            return
        audits, todo = _usr_audits(), []
        for job in _live_jobs():
            for c in job["cards"]:
                cur = (d["records"] or {}).get(f"{job['job_id']}|{c['ec_id']}")
                if cur and cur.get("status") in ("attached", "higgsfield_failed"):
                    continue
                au = _audit_for(audits, c["ec_id"], job["job_id"])
                ref = (au or {}).get("ref_pic") if (au or {}).get("status") in ("pass", "flagged") else None
                if not ref or not Path(str(ref)).is_file():
                    continue
                try:
                    _m = model_of(job["payload"])
                except NoModel:
                    continue
                if (_m, ref) not in todo:
                    todo.append((_m, ref))
        for _m in dict.fromkeys(t[0] for t in todo):
            with _MD.working_for(_m):
                IG.precompute([t[1] for t in todo if t[0] == _m], log=log)
        _IDG_PREPASS_OK = True
    except Exception as exc:  # noqa: BLE001
        log(f"identity prepass failed (rows carry on, identity unverified): {type(exc).__name__}: {str(exc)[:200]}")


def _ref_lock(used=()) -> list:
    """facelock-1201: problem lines from core/ref_lock (her locked pictures vs refs.json; `used` = the pictures this render sends).
    A check that cannot run is a problem too, never read as fine."""
    try:
        import ref_lock as RL
        return RL.problems(used)
    except Exception as exc:  # noqa: BLE001
        return [f"the face lock check could not run ({type(exc).__name__}: {str(exc)[:120]})"]


def _held_message(found: list) -> str:
    return ("held by the face lock: " + "; ".join(str(f) for f in found)[:300] + ". Nothing is generated until her locked pictures"
            " match their lock record again (Vincent has one card)")


def _ref_lock_prepass(log=print) -> list:
    """facelock-1201 (owner rule: a live model's face and body never change): once per run, BEFORE the state lock (a card can take
    ~30-45 s), her locked pictures + the picture paths the first-frame rows send (usr_frame config) are checked. Any problem holds
    every video and first-frame row this run and raises ONE owner card (core/ref_lock.hold)."""
    try:
        import usr_frame as UF
        uc = UF.config()
        found = _ref_lock([uc.get("identity_ref")] + ([uc.get("face_ref")] if uc.get("send_face_ref") else []))
    except Exception as exc:  # noqa: BLE001
        found = [f"the first-frame picture paths cannot be read ({type(exc).__name__}: {str(exc)[:120]})"]
    try:
        import ref_lock as RL
        if found:
            log("face lock: renders held: " + "; ".join(found)[:300])
            RL.hold(found, "the render step (higgsfield_step)", log=log)
        else:
            RL.ok()
    except Exception as exc:  # noqa: BLE001
        log(f"face lock: no card ({type(exc).__name__}: {str(exc)[:120]})")
    return found


def _hold_rows(rows: dict, found: list) -> dict:
    """facelock-1201: while the face lock is broken, a ready first-frame row goes out held: no links, no params."""
    if not found:
        return rows
    keep = ("key", "step", "stage", "job_id", "ec_id", "audit_id", "attempt", "pick_no", "test_id", "test_label", "prepared_at",
            "created_at")
    out = {}
    for k, r in rows.items():
        if r.get("step") == "first_frame" and r.get("status") == "awaiting_higgsfield_generation":
            r = {x: r[x] for x in keep if r.get(x) is not None}
            r.update(status=HELD, message=_held_message(found))
        out[k] = r
    return out


def _identity_gate(rec: dict, ref: str, model_id) -> bool:
    """True = the row is closed (switch ON and the first frame is not her). Never raises."""
    try:
        import identity_gate as IG
        import models as _MD
        with _MD.working_for(model_id):
            return IG.gate(rec, ref, _IDG_PREPASS_OK)
    except Exception as exc:  # noqa: BLE001
        rec["identity_gate"] = {"verdict": "unverified", "unverified": [f"gate error: {type(exc).__name__}: {str(exc)[:160]}"]}
        return False


def _director_wait_message(why: str) -> str:
    """director-hold-1201: what the Producer reads on a waiting video row."""
    return (f"HELD: the smart prompter has no usable read of this Reel yet ({str(why)[:220]}). 0 credits spent: nothing is generated"
            " with the old fixed prompt. Do not render, do not write a prompt yourself, do not block or cancel this job: end your turn."
            " The server tries the read again every 30 min and opens the video step by itself when it works.")


def _plain_director_why(why: str) -> str:
    w = str(why or "").lower()
    if "paused by the owner" in w:   # gemini-pause-1202
        return "Gemini is paused: you paused all Gemini spend. They are read once you switch Gemini back on."
    if "402" in w or "credits are depleted" in w or "prepayment" in w:
        return "Gemini has no credit left (the prepaid balance is used up). Top up Gemini in AI Studio."
    if "429" in w or "quota" in w or "spending cap" in w or "rate" in w:
        return "Gemini refused for its limit (spending cap or rate). Raise the cap or wait; it tries again by itself."
    if "daily cap" in w:
        return "the machine's own daily limit of reads was reached; it starts again tomorrow."
    if "clip over" in w:
        return "the source clip is too big for it to watch."
    if "check" in w:
        return "the direction it wrote did not pass the checks every render must pass."
    return "it could not read them (the reason is on each Reel's row)."


def _director_alarm(d: dict, held: list, card=None, log=print) -> dict:
    """director-hold-1201: ONE owner card per outage while any Reel waits for the smart prompter (key = when the outage began);
    the outage ends when none waits, so the next one gets its own card. A card that failed is tried again next run. Never raises."""
    mem = d.setdefault("director_hold", {})
    if not held:
        if mem.get("since"):
            mem.update(since=None, raised=None, card=None, cleared_at=_now())
        return {}
    if not mem.get("since"):
        mem.update(since=_now(), n=int(mem.get("n") or 0) + 1)   # n: each outage its own card key, even two in one second
    if mem.get("raised"):
        return {"raised": False}
    key = "director-hold-" + str(mem["since"]) + "-" + str(mem.get("n") or 1)
    try:
        if card or DIRECTOR_CARD:
            fn, owner = card or DIRECTOR_CARD, "ceo"
        else:
            import ref_lock as RL
            fn, owner = RL._card_helper()
        whys = [str(r.get("director_why") or "") for r in held]
        top = max(set(whys), key=whys.count)
        n = len(held)
        title = f"Reels held: the smart prompter cannot read them ({n} waiting)"
        body = (f"{n} Reel{'s are' if n != 1 else ' is'} ready to render but waiting. The smart prompter (it watches the source Reel"
                " and writes what the video must keep) could not read " + ("them" if n != 1 else "it") + ": " + _plain_director_why(top)
                + "\n\nNothing was rendered and no credits were spent: the old fixed prompt is not used, because it loses what the"
                " Reel is about. The machine tries again every 30 minutes and renders on its own once the read works.")
        r = fn("custom", owner, title[:200], body[:2000], "", key, True, links_ok=False)
        mem.update(raised=_now(), card=(r or {}).get("id"), key=key, held=n)
        log(f"director hold: card raised ({n} waiting)")
        return {"raised": True, "card": (r or {}).get("id")}
    except Exception as exc:  # noqa: BLE001 - the rows stay held; the next run raises the card
        log(f"director hold: card not raised ({type(exc).__name__}: {str(exc)[:160]}); the next run tries again")
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def _worker_on() -> bool:
    """workerprompt-1202: the cutover switch lives in core/worker_prompt's store (state/worker_prompts.json config.on). Unreadable = off."""
    try:
        import worker_prompt as WP
        return WP.on()
    except Exception:  # noqa: BLE001
        return False


def _worker_changed(cur: dict) -> bool:
    try:
        import worker_prompt as WP
        return WP.changed(cur)
    except Exception:  # noqa: BLE001
        return False


def _plan_rows(live: list, cfg: dict) -> dict:
    """workerprompt-1202: one row per live Reel (job|EC|plan) with a signed link to the source video, so the worker can download and
    WATCH it before anything is made; its status says whether the plan is stored. Snapshot only (rebuilt each run). Never raises."""
    out = {}
    try:
        import worker_prompt as WP
        if not WP.on():
            return out
        ttl = int(float(cfg["link_ttl_h"]) * 3600)
        for job in live:
            if str((job.get("payload") or {}).get("workstream") or "").lower() in NOT_REEL_WORKSTREAMS:
                continue
            for c in job.get("cards") or []:
                ec = c["ec_id"]
                key = f"{job['job_id']}|{ec}|plan"
                rec = {"key": key, "step": "plan", "job_id": job["job_id"], "ec_id": ec, "rv_id": c.get("rv_id"), "prepared_at": _now(),
                       "created_at": _now()}
                try:
                    code = _code(str(_card(ec).get("source_url") or ""))
                    src = _ro().find_media("ig:" + code) if code else None
                    watch = {"source_video": media_link(str(src), ttl)["url"]} if src else {}
                except Exception:  # noqa: BLE001
                    watch = {}
                plan = WP.plan_of(job["job_id"], ec)
                f = WP.FILES["plan"].format(ec=ec)
                rec.update(status="plan_stored" if plan else WP.WAIT_PLAN, watch=watch, write={"file": f},
                           message=("plan stored: write the first-frame and video prompts from it" if plan else
                                    f"WATCH watch.source_video end to end (download it, then read the mp4), then write {f} with"
                                    f" bridge_grok_write_output ({WP.SKILL})" if watch else
                                    "the source video is not on the server yet (source-fetch downloads it); nothing to watch yet"))
                out[key] = rec
    except Exception:  # noqa: BLE001
        pass
    return out


def prepare(job: dict, card_ref: dict, cfg: dict, audits: dict, usr_on: bool, log=print) -> dict:
    """One record (pure apart from ffprobe/ffmpeg + the signed links)."""
    job_id, ec_id = job["job_id"], card_ref["ec_id"]
    p, card = job["payload"], _card(ec_id)
    rec = {"key": f"{job_id}|{ec_id}", "job_id": job_id, "ec_id": ec_id, "rv_id": card_ref.get("rv_id"),
           "account": p.get("account"), "test_id": p.get("marketing_test") or p.get("test_id"), "cluster": p.get("cluster"),
           "workstream": p.get("workstream"), "prepared_at": _now(), "status": None, "message": None, "step": "video"}
    try:   # v220 plain test label next to the Test ID
        import reel_factory as RF
        rec["test_label"] = RF.test_label(rec["test_id"])
    except Exception:
        rec["test_label"] = rec["test_id"]
    try:   # [models-1111] which model is this job for; her name, hair words and reference pictures
        _mid = model_of(p)
        _bc = brand_core(_mid)
        rec["model_id"] = _mid
    except (NoModel, Refused) as exc:
        rec.update(status="awaiting_ref", message=str(exc)[:400])
        return rec
    _found = _ref_lock(() if _bc.get("model") else identity_refs(_mid))   # facelock-1201: her locked pictures vs refs.json, first (before any slow or paid step)
    if _found:
        rec.update(status=HELD, gates=GATES_VERSION, message=_held_message(_found))
        return rec
    au = _audit_for(audits, ec_id, job_id)
    rec["usr_audit"] = {"audit_id": (au or {}).get("audit_id"), "status": (au or {}).get("status"), "flags": (au or {}).get("flags")}
    ref = (au or {}).get("ref_pic") if (au or {}).get("status") in ("pass", "flagged") else None
    if not ref or not Path(ref).is_file():
        st = (au or {}).get("status")
        rec["status"] = "awaiting_ref"
        rec["message"] = (
            f"no ref pic yet: USR first-frame audit {au['audit_id']} is {st}; the video step opens when it is pass/flagged"
            if au and st not in ("pass", "flagged", "skipped") else
            f"source skipped: USR audit {au['audit_id']} ({str(au.get('resolution') or '')[:160]}). 0 video credits, nobody to ask: go to the next source"
            if au and st == "skipped" and "usr_frame_under_bar_skip" in (au.get("flags") or []) else
            f"no ref pic: USR audit {au['audit_id']} was skipped ({str(au.get('resolution') or '')[:160]}). Higgsfield needs the"
            " ref pic as image_references and there is no fallback: tell COS (a new audit for this EC makes one)"
            if au and st == "skipped" else
            f"no ref pic: audit {au['audit_id'] if au else ''} says {st} but the image is missing" if au else
            ("no USR first-frame audit for this EC in this job: call marketing_usr_frame_audit(action=start, ec_id, job_id) first"
             if usr_on else "the USR first-frame audit is off, so the server has no ref pic for this EC: tell COS (no fallback)"))
        return rec
    sc = _frame_score(au)   # pre-payment gate (2026-11-07): USR audit passed AND the chosen first frame scored 75+
    if (au or {}).get("skill_flow") and (au or {}).get("status") == "pass" and not (au or {}).get("final_attempt") and str((au or {}).get("created_at") or "") >= "2026-11-08":
        rec.update(status="awaiting_frame_75", ref_pic=ref, gates=GATES_VERSION, message="this frame was passed before the final check existed: it goes through the final check first, automatically (0 credits)")
        return rec
    if (au or {}).get("status") != "pass" or sc is None or (sc < FRAME_MIN and not (au or {}).get("person_pick")):
        rec.update(status="awaiting_frame_75", ref_pic=ref, gates=GATES_VERSION, message=(
            f"first frame not cleared for a paid video: USR audit {(au or {}).get('audit_id')} is {(au or {}).get('status')}, chosen"
            f" frame score {sc if sc is not None else 'none'} (needs a pass at {FRAME_MIN}+). Make a new first frame"
            " (marketing_usr_frame_audit) before any paid render: nothing is generated until then"))
        return rec
    if _identity_gate(rec, ref, _mid):   # [B2 ap1128] first frame must be her (face + hair) before any paid step; OFF = shadow record only
        rec["gates"] = GATES_VERSION
        return rec
    paid = paid_renders(ec_id)   # pre-payment gate (2026-11-07): R-RENDER-CAP, counted across this EC's jobs
    cap = render_cap(ec_id)
    rec["paid_renders"], rec["render_cap"] = len(paid), cap
    if len(paid) >= cap:
        rec.update(status="awaiting_cap_decision", gates=GATES_VERSION, message=(
            f"R-RENDER-CAP: {ec_id} already has {len(paid)} paid video renders ({sum(p['credits'] for p in paid):g} credits); the cap is"
            f" {cap}. Hard stop: Vincent has ONE decision card (remake once more / skip the source / park; default park)"))
        _cap_card(rec, paid, cap)
        return rec
    import remake_ok as RO   # R-REMAKE-OK (Vincent 2026-11-07 "No i will approve them in review"): a remake waits for his Review Approve
    ok_r, why_r = RO.check(ec_id, "video", rv_id=str(rec.get("rv_id") or ""), source_url=str(card.get("source_url") or ""), paid=paid)
    rec["remake_ok"] = why_r
    if not ok_r:
        rec.update(status="awaiting_review_ok", gates=GATES_VERSION, message=why_r)
        return rec
    if (au or {}).get("skill_flow") and cfg.get("owner_ok_gate", False) and not (au or {}).get("person_pick") and not RO.frame_ok(ec_id, (au or {}).get("audit_id")):
        ok, why_ok = _owner_ok(job_id, ec_id)
        rec["owner_ok"] = why_ok
        if not ok:
            rec["status"] = "awaiting_owner_ok"
            rec["message"] = why_ok
            rec["ref_pic"] = ref
            return rec
    prompt, psrc = None, ""
    _wp = _worker_on()   # workerprompt-1202: the Reel Worker writes the prompt; the server only checks it (below, after the links)
    if not _wp:
        try:   # the server writes the prompt from the source pack (Wan 3 guide + what is really in the source); hand-written prompts were today's failures
            import source_pack as SP
            try:   # Image 1's second in the source (USR audit), so the "exact pose of Image 1" line lands on that shot; missing = shot 1
                _ft = float((au or {}).get("source_frame_t"))
            except (TypeError, ValueError):
                _ft = None
            prompt = SP.prompt_for(_code(str(card.get("source_url") or "")), _ft, bc=_bc)
            psrc = "server (source pack)" if prompt else ""
        except Exception:  # noqa: BLE001
            prompt = None
        if not prompt:   # [Coder 2026-11-12 srcguard] no current server source pack (or no usable words yet) = the row WAITS; it is never handed out with a hand-written prompt (EC-DRAFT-332D9F3047: pack came 68 min after the row)
            rec["prompt_template"] = prompt_template(_bc)
            rec.update(status="awaiting_source", gates=GATES_VERSION, message=(
                "waiting for the server source pack (reels-source-pack.timer builds it, every 5 min): this row becomes ready by itself once the pack exists;"
                " do not write the prompt by hand"))
            return rec
        rec["prompt_template"] = prompt_template(_bc)
        if not prompt:
            rec["status"] = "awaiting_prompt"
            rec["message"] = psrc
            return rec
        bad = legend_check(prompt, bc=_bc) or take_check(prompt) or no_text_check(prompt)   # pre-payment gate (2026-11-07): R-REF-LEGEND, the prompt is about Scarlett only
        if bad:
            rec.update(status="awaiting_prompt", gates=GATES_VERSION, prompt_source=psrc, message=(
                f"R-REF-LEGEND: {bad}. Rewrite video_prompt.{ec_id}.txt starting with the legend in prompt_template (upload order"
                " ref_pic, face_close, identity, body_sheet + the source clip as Video 1); nothing is generated until it passes"))
            return rec
        rec["prompt_source"] = psrc
    import models as _MD
    with _MD.working_for(_mid):   # [models-1111] her references
        _closed = _prerender_gate(rec, au, job)
    if _closed:   # [Coder 2026-11-10] free face + setting check: a fail hands out no links
        return rec
    code = _code(card.get("source_url") or "")
    try:
        if not code:
            raise Refused("the EC card has no source Reel URL")
        src = _ro().find_media("ig:" + code)
        if not src:
            raise Refused(f"the source Reel ig:{code} is not on the server yet (source-fetch downloads it)")
        _rs = _render_source(Path(src), rec["key"], code, cfg, _override(p, ec_id, card), _mid, job.get("_engine_ok"))
        model, why, duration, info, clip = _rs["model"], _rs["why"], _rs["duration"], _rs["info"], _rs["clip"]
        if _rs["captions_left"]:
            rec["captions_left"] = _rs["captions_left"][:12]   # capqa-1118: shown to QA; never a stop
        if _rs["lock"]:   # ap1128 E: R-ENGINE-WAN is live for this row; the attach refuses another engine
            rec["engine_lock"] = _rs["lock"]
        if job.get("_engine_ok"):
            rec["engine_ok"] = job["_engine_ok"]
    except Refused as exc:
        rec.update(status="awaiting_source", message=str(exc)[:400])
        return rec
    ttl = int(float(cfg["link_ttl_h"]) * 3600)
    links = {"ref_pic": media_link(ref, ttl), "source_clip": media_link(str(clip), ttl)}
    ids = [r for r in identity_refs(_mid) if Path(r).is_file()]
    if len(ids) != len(IDENTITY_REFS):   # [models-1111] a missing reference picture never goes out as a paid render; facelock-1201: the first model too (it was silently dropped)
        rec.update(status="awaiting_ref", message="a reference picture of this model is missing on the server: nothing is generated")
        return rec
    for r in ids:
        links[Path(r).stem] = media_link(r, ttl)
    _gm = gen_mode_of(job, card, cfg)
    rec["gen_mode"] = _gm
    _w = {}
    if _wp:   # workerprompt-1202 (Vincent Dec 2: "move the video prompter to the reel worker itself"): its exact text or nothing
        import worker_prompt as WP
        _w = WP.state(job_id, ec_id, "video", bc=_bc, gen_mode=_gm)
        if _w.get("status") != "ok":   # no plan / no prompt / failed / held: the row waits, 0 credits, never a server prompt instead
            rec.update(WP.row_fields(_w, "video", ec_id, legend=WP.video_legend(_bc, gen_mode=_gm),
                                     watch={"source_clip": links["source_clip"]["url"], "first_frame": links["ref_pic"]["url"]}),
                       gates=GATES_VERSION, prompt_source="worker", gen_mode=_gm)
            return rec
        prompt, psrc = _w["prompt"], "worker (checked)"
    _dwhy = ""
    if cfg.get("director") and not _wp:   # director-1130. director-hold-1201 (Vincent Dec 1 2026, audit Part 6: "No silent fallback: if Gemini
        # can't read what the Reel can't lose, hold the render (no money spent) and raise a card" -> "aight"). Seen: switched on Nov 30
        # 10:00 UTC, the two live renders after it got "Gemini 402" and went out on the template with nothing said. Now no read, a
        # refused direction or an error = the row WAITS (director_hold; off = the old template way).
        try:
            import reel_director as RD
            import source_pack as SP
            _ct, _ms = "", ""
            try:   # vars-1130: the source's variables card + what the last try of this card got wrong
                import reel_vars as RV
                _ct, _ms = RV.text(RV.card(code, str(clip))), RV.last_miss(ec_id)
                rec["director_ctx"] = {"card": bool(_ct), "miss": _ms[:200]}
            except Exception:  # noqa: BLE001
                pass
            _dl = RD.lines(RD.direct(code, str(clip), ref, model=cfg.get("director_model"), card_text=_ct, miss=_ms))
            if not _dl:
                _dwhy = RD.failure(code, ref, card_text=_ct, miss=_ms) or "no read yet"
            _dp = SP.prompt_for(code, _ft, bc=_bc, director=_dl) if _dl else None
            _dbad = (legend_check(_dp, bc=_bc) or take_check(_dp) or no_text_check(_dp)) if _dp else None
            if _dp and not _dbad:
                prompt, psrc = _dp, "server (director + source pack)"
            elif _dl:
                _dwhy = f"its direction failed a pre-payment check: {_dbad}" if _dp else "the source pack gave no prompt with its lines"
        except Exception as exc:  # noqa: BLE001
            _dwhy = _dwhy or f"{type(exc).__name__}: {str(exc)[:200]}"
        if psrc != "server (director + source pack)" and cfg.get("director_hold", True):
            rec.update(status=DIRECTOR_WAIT, gates=GATES_VERSION, prompt_source=psrc, director_why=(_dwhy or "no read")[:300],
                       message=_director_wait_message(_dwhy or "no read"))
            return rec
    exp_key = f"{model}@{cfg['resolution']}"
    rec.update({
        "status": "awaiting_higgsfield_generation",
        "message": "ready: import the signed links (media_import_url), get_cost preflight, generate, poll, then bridge_higgsfield_attach",
        "ref_pic": ref, "identity_refs": ids, "identity_in_job_input": ["input/identity.jpg", "input/face_close.jpg"],
        "source": {"code": code, "url": card.get("source_url"), "path": str(src), "clip": str(clip), "captions_removed": _rs["captions_removed"], **info},
        "model": model, "model_rule": why, "resolution": cfg["resolution"], "duration": duration,
        "mode": cfg["long_mode"] if model == "kling4_0" else None,
        "expected_credits": expected_for(model, duration, cfg), "credit_floor": cfg["credit_floor"],
        "gen_mode": _gm,
        "links": {k: v["url"] for k, v in links.items() if not (_gm == "prompt_only" and k == "source_clip")},
        "links_expire_at": min(v["expires_at"] for v in links.values()),
        "prompt": prompt, "prompt_source": psrc, "suggested_prompt": None,
        "params": build_params(model, duration, cfg, prompt, gen_mode=_gm),
        "prompt_check": {"ok": True, "images": N_IMAGES, "sha": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16],
                         "brand_core": _bc["id"], "gen_mode": _gm}, "gates": GATES_VERSION,
        "how": (
            ("1) media_import_url {url: links.ref_pic, type: image}, {url: links.face_close, type: image}, {url: links.identity, type: image}, {url: links.body_sheet, type: image}"
             " -> media_ids (image_references order: ref_pic, face_close, identity, body_sheet; NO video_references in prompt_only mode);"
             " 2) generate_video {params} with those 4 image ids and get_cost=true (no job): stop if the cost is over expected_credits"
             " (when set) or balance is under credit_floor; 3) the same params with get_cost=false; 4) job_status {jobId,"
             " sync:true} until done; 5) bridge_higgsfield_attach(job_id, claim_token, ec_id, higgsfield_job_id, output_url,"
             " model, resolution, duration, credits_used, note: 'gen_mode=prompt_only images=4'). Source Reel stays on the job for"
             " audit/fidelity checks only and is NEVER sent to generation. Failed/refused: attach with failed=true + reason.")
            if _gm == "prompt_only" else
            ("1) media_import_url {url: links.ref_pic, type: image}, {url: links.face_close, type: image}, {url: links.identity, type: image}, {url: links.body_sheet, type: image} and"
             " {url: links.source_clip, type: video} -> media_ids (image_references order: ref_pic, face_close, identity, body_sheet; never start_image);"
             " 2) generate_video {params} with those ids and get_cost=true (no job): stop if the cost is over expected_credits"
             " (when set) or balance is under credit_floor; 3) the same params with get_cost=false; 4) job_status {jobId,"
             " sync:true} until done; 5) bridge_higgsfield_attach(job_id, claim_token, ec_id, higgsfield_job_id, output_url,"
             " model, resolution, duration, credits_used, note: 'source_video=<media id of links.source_clip> images=4'). R-SOURCE-VIDEO"
             " (Vincent 2026-11-07: \"it need to include the source video\"): the source clip is ALWAYS in the generation;"
             " a render without it is refused at attach. Failed/refused: attach with failed=true + reason.")
        ),
    })
    if _wp:   # workerprompt-1202: the attach must name the checked text (the bridge refuses another sha)
        _aw = list(_w.get("audio_warnings") or [])
        rec["prompt_check"].update(by="worker", sha_required=True, plan_sha=_w.get("plan_sha"),
                                   audio_blocks_ok=not _aw, audio_warnings=_aw)
        if _aw:
            rec["audio_warnings"] = _aw
            rec["message"] = rec["message"] + " [AUDIO WARNING: " + "; ".join(_aw) + "]"
        rec["how"] = rec["how"].replace("images=4'", f"images=4 prompt_sha={rec['prompt_check']['sha']}'")
    try:   # how the worker watches the source (core/source_pack); no pack = none, never a stop
        import source_pack as SP
        _pack = SP.row(code, ttl)
        if _pack:
            rec["source_pack"] = _pack
    except Exception:  # noqa: BLE001
        pass
    return rec


LEDGER_MIRROR = STATE / "higgsfield_ledger_mirror.jsonl"   # ledgerfix-1110: copy for processes that may not open LEDGER
MIRROR_STALE_S = 600                                       # a copy older than this is not trusted (TARGET; refreshed each minute)


def _ledger_text() -> str | None:
    """ledgerfix-1110 (Vincent 2026-11-10 "Fix any relevant thing"). Measured: the Marketing write worker runs as root with no
    capabilities and /var/lib/dot-bridge is 0750 dot-bridge, so it could not open the ledger; the old code swallowed that and
    counted 0 paid renders (an approved remake was refused as "0 renders", an unlisted remake passed as "not a remake").
    Now: the ledger itself, else the copy the wake tick keeps in state/ (mirror_ledger). None = no copy can be trusted."""
    try:
        return LEDGER.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except OSError:
        pass
    try:
        if time.time() - LEDGER_MIRROR.stat().st_mtime > MIRROR_STALE_S:
            return None
        return LEDGER_MIRROR.read_text(encoding="utf-8")
    except OSError:
        return None


def ledger_ok() -> bool:
    return _ledger_text() is not None


def mirror_ledger() -> bool:
    """Called each minute by the wake tick (root): keep state/higgsfield_ledger_mirror.jsonl equal to the ledger. Read-only on
    the ledger. The ledger is append-only, so the same size means the same content and only the time stamp is renewed."""
    try:
        src = LEDGER.read_bytes()
    except OSError:
        return False
    try:
        if LEDGER_MIRROR.is_file() and LEDGER_MIRROR.stat().st_size == len(src):
            os.utime(LEDGER_MIRROR, None)
            return True
        tmp = LEDGER_MIRROR.with_name(LEDGER_MIRROR.name + ".tmp")
        tmp.write_bytes(src)
        os.chmod(tmp, 0o644)
        os.replace(tmp, LEDGER_MIRROR)
        return True
    except OSError:
        return False


def _ledger() -> list[dict]:
    out = []
    for line in (_ledger_text() or "").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def _row_gate_changed(cur: dict, audits: dict, job_id: str, ec_id: str, model_id: str | None = None) -> bool:
    """[Coder 2026-11-09] A ready row keeps its links only while its gates still hold: the audit still passes on the same frame, and the prompt still carries the no-text line.
    True = prepare() runs again and closes the row (UFA-3ffbf171e1dc stayed ready after its final check failed)."""
    au = _audit_for(audits, ec_id, job_id)
    if not au or au.get("status") != "pass" or str(au.get("ref_pic") or "") != str(cur.get("ref_pic") or ""):
        return True
    try:   # [Coder 2026-11-10] a ready row also keeps its links only while the free pre-render check holds (cached result, no compute here)
        import prerender_check as PC
        ref, src, mode = PC.audit_inputs(au)
        if ref and not (model_id or (cur or {}).get("for_model")):   # lights2-1202 C-LH41: the audit names her (its model, Test, card)
            import models as _MDA
            model_id = _MDA.for_audit(au)
        res = _lookup_for(PC, model_id or (cur or {}).get("for_model"), ref, src, mode) if ref else None
        if res is not None:
            if "prerender" not in cur and "prerender_unverified" not in cur:
                return True   # a row made before the check existed: it goes through the check first
            if res.get("verdict") == "fail" and not PC.override_for(f"{job_id}|{ec_id}", ec_id, cur.get("prerender_override")):
                return True
    except Exception:  # noqa: BLE001
        pass
    return bool(no_text_check(str(cur.get("prompt") or (cur.get("params") or {}).get("prompt") or "")))


def _lookup_for(PC, model_id, ref, src, mode):
    """ap1129 D4 (model isolation): the cached pre-render result is keyed by the face pictures of the model the row is FOR, so the
    look-up runs inside models.working_for(her). It used to run with no model set (1,742 "face check with no model" log lines
    since Nov 17, one per ready row every 2 min), which would raise in enforce mode. No model known = today's call (logged)."""
    import models as _MD   # lights2-1202 C-LH41: never an unscoped look-up; no model with two models = NoModel (caller keeps the row)
    with _MD.working_for(model_id):
        return PC.lookup(ref, src, mode)


def _engine_ok_changed(cur) -> bool:
    try:
        import engine_rule as ER
        return ER.ok_changed(cur)
    except Exception:  # noqa: BLE001
        return False


def _engine_mismatch(e: dict, r: dict) -> str | None:
    try:
        import engine_rule as ER
        return ER.attach_problem(e.get("model"), r.get("engine_lock"))
    except Exception:  # noqa: BLE001
        return None


def run(log=print) -> dict:
    _prerender_prepass(log)   # [Coder 2026-11-10] free CPU work BEFORE the state lock is taken
    _identity_prepass(log)    # [B2 ap1128] free identity check of the first frames, also BEFORE the lock
    held = _ref_lock_prepass(log)   # facelock-1201: her locked pictures, once per run, BEFORE the lock (its card can be slow)
    with _flock(LOCK):
        d = load()
        cfg = config(d)
        recs = d["records"]
        try:   # v220: library images, brief crops, ledger ingest (first frames -> usr_frame, variants), library 48h reads
            import reel_factory as RF
            out_rf = RF.run(log=log)
        except Exception as exc:
            out_rf = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        audits, usr_on = _usr_audits(), _usr_enabled()
        out = {"prepared": 0, "waiting": 0, "attached": 0, "failed": 0, "ended": 0, "relinked": 0}
        live = _live_jobs() if cfg["enabled"] else []
        seen = set()
        for job in live:
            for c in job["cards"]:
                key = f"{job['job_id']}|{c['ec_id']}"
                seen.add(key)
                cur = recs.get(key)
                if cur and cur.get("status") in ("attached", "higgsfield_failed"):
                    continue
                stale = cur and cur.get("status") == "awaiting_higgsfield_generation" and (
                    _parse(cur.get("links_expire_at")) - time.time() < 2 * 3600 or not Path(str(cur.get("ref_pic"))).is_file()
                    or _row_gate_changed(cur, audits, job["job_id"], c["ec_id"], _model_or_none(job)) or _engine_ok_changed(cur)
                    or bool(held)   # facelock-1201: a ready row is checked again (prepare holds it) while the lock is broken
                    or _worker_changed(cur))   # workerprompt-1202: the switch moved, or the worker's file is not the checked one
                if cur and cur.get("status") == "awaiting_higgsfield_generation" and not stale and cur.get("gates") == GATES_VERSION:
                    continue
                try:
                    new = prepare(dict(job, _row_override=(cur or {}).get("prerender_override"), _engine_ok=(cur or {}).get("engine_ok")),
                                  c, cfg, audits, usr_on, log=log)
                except Exception as exc:   # one bad Reel never stops the others
                    new = {"key": key, "job_id": job["job_id"], "ec_id": c["ec_id"], "status": "awaiting_source",
                           "message": f"prep error: {type(exc).__name__}: {str(exc)[:300]}", "prepared_at": _now()}
                new["created_at"] = (cur or {}).get("created_at") or _now()
                if (cur or {}).get("engine_ok"):   # ap1128 E: a person's per-Reel engine OK stays on the row
                    new["engine_ok"] = cur["engine_ok"]
                try:   # model-iso-1117: the row says whose it is; the bridge refuses (or logs) an attach from another model's job
                    new["for_model"] = model_of(job["payload"])
                except Exception:  # noqa: BLE001
                    new["for_model"] = None
                changed = not cur or cur.get("status") != new["status"] or cur.get("message") != new["message"]
                if stale:
                    out["relinked"] += 1
                recs[key] = new
                if new["status"] == "awaiting_higgsfield_generation":
                    out["prepared"] += 1 if changed else 0
                else:
                    out["waiting"] += 1
                if changed:
                    d["log"].append({"at": _now(), "key": key, "event": new["status"], "message": new["message"][:300]})
                    log(f"{key}: {new['status']} - {new['message'][:160]}")
        # results from the bridge hub's ledger (attach / failed)
        for e in _ledger():
            if e.get("step") in ("first_frame", "variant", "story_image"):   # v220: reel_factory; v229: story_images
                continue
            key = f"{e.get('job_id')}|{e.get('ec_id')}"
            r = recs.get(key)
            if not r:
                continue
            st = "attached" if e.get("kind") == "attached" else "higgsfield_failed" if e.get("kind") == "failed" else None
            if not st or (r.get("result") or {}).get("at", "") >= e.get("at", ""):
                continue
            r["status"], r["result"] = st, e
            _mm = _engine_mismatch(e, r) if st == "attached" else None
            if _mm:   # ap1128 E: recorded on the row; /api/factory/attach and the hand-off rescue refuse this Reel
                r["engine_mismatch"] = _mm
            r["message"] = (f"attached {e.get('higgsfield_job_id')} ({e.get('model')}, {e.get('credits_used')} credits) at {e.get('at')}"
                            if st == "attached" else f"Higgsfield failed ({e.get('failure_kind')}): {str(e.get('reason') or '')[:200]}")
            d["log"].append({"at": _now(), "key": key, "event": st, "higgsfield_job_id": e.get("higgsfield_job_id")})
            out["attached" if st == "attached" else "failed"] += 1
        # jobs that ended while still waiting
        open_keys = [k for k, r in recs.items() if r.get("status", "").startswith("awaiting") and k not in seen]
        states = _job_states({recs[k]["job_id"] for k in open_keys}) if open_keys else {}
        for k in open_keys:
            st = states.get(recs[k]["job_id"])
            if st not in LIVE_JOB_STATES:
                recs[k]["status_before_end"] = recs[k]["status"]
                recs[k]["status"], recs[k]["message"] = "job_ended", f"the bridge job is {st or 'gone'}; nothing to generate"
                out["ended"] += 1
        try:   # director-hold-1201: ONE owner card while Reels wait for the smart prompter (ends when none waits)
            _director_alarm(d, [r for k, r in recs.items() if k in seen and r.get("status") == DIRECTOR_WAIT]
                            if cfg.get("director") and cfg.get("director_hold", True) else [], log=log)
        except Exception:  # noqa: BLE001
            pass
        _save(d)
        extra = {}
        if cfg["enabled"]:
            try:   # v220: first-frame image jobs + Genjutsu Lite variant jobs (live, not stored in records)
                extra.update(_hold_rows(RF.image_records(_usr_audits(), cfg, log=log), held))   # facelock-1201
                extra.update(RF.variant_records(cfg, log=log))
            except Exception as exc:
                out_rf["records_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            extra.update(_plan_rows(live, cfg))   # workerprompt-1202: the worker's watch link + plan status (switch on only; never raises)
            try:   # v229: Story image jobs, Higgsfield first (the Image Producer; WaveSpeed generation_paid_run = fallback)
                import story_images as SI
                sr = SI.higgsfield_records(cfg, log=log)
                extra.update(sr)
                out["story_images"] = len(sr)
            except Exception as exc:
                out["story_images_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        out["reel_factory"] = out_rf
        out["snapshot"] = write_snapshot(d, cfg, extra)
    return out


def write_snapshot(d: dict, cfg: dict, extra: dict | None = None) -> dict:
    """The file the bridge hub reads (bridge_higgsfield_jobs, attach checks, the Kling video refusal)."""
    keep = time.time() - float(cfg["recent_h"]) * 3600
    recs = {k: r for k, r in d["records"].items()
            if r.get("status", "").startswith("awaiting") or _parse(r.get("prepared_at")) >= keep
            or _parse((r.get("result") or {}).get("at")) >= keep}
    recs.update(extra or {})   # v220 step=first_frame / step=variant records (core/reel_factory.py)
    try:
        import reel_factory as RF
        rc = RF.config()
        step_models = {"image_models": [rc["image_model"], rc["image_backup_model"], "seedream_v5_pro"], "variant_models": [rc["variant_model"]]}   # [Coder 2026-11-03] + body match
    except Exception:
        step_models = {"image_models": ["nano_banana_2_1", "gpt_image_2_5", "seedream_v5_pro"], "variant_models": ["genjutsu_lite"]}   # [Coder 2026-11-03] + body match
    snap = {"schema": SCHEMA, "enabled": bool(cfg["enabled"]), "updated_at": _now(), "owner_words": OWNER_WORDS,
            "config": {k: cfg[k] for k in ("wan_max_s", "short_model", "long_model", "long_mode", "resolution", "aspect_ratio",
                                           "expected_credits", "credit_floor", "duration_tol_s", "link_ttl_h")} | step_models,
            "records": recs}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT_DIR, 0o750)
    if os.geteuid() == 0:
        try:
            os.chown(OUT_DIR, 0, grp.getgrnam("dot-bridge").gr_gid)
        except KeyError:
            pass
    _dump(SNAPSHOT, snap, mode=0o640, group="dot-bridge")
    return {"enabled": snap["enabled"], "records": len(recs)}


def status() -> dict:
    d = load()
    cfg = config(d)
    by = {}
    for r in d["records"].values():
        by[r.get("status")] = by.get(r.get("status"), 0) + 1
    return {"enabled": cfg["enabled"], "config": cfg, "counts": by, "log_tail": d["log"][-10:]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "status", "link", "clean"])
    ap.add_argument("path", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(), indent=1, default=str))
    elif a.cmd == "status":
        print(json.dumps(status(), indent=1, default=str)[:6000])
    elif a.cmd == "clean":   # C-MK13: the separate clean step (higgsfield-clean.timer)
        print(json.dumps(clean_run(), indent=1, default=str))
    else:
        print(json.dumps(media_link(a.path, 900)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
