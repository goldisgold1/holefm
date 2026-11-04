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

import base64
import copy
import fcntl
import grp
import hashlib
import hmac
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
IDENTITY_REFS = ("/var/lib/story-images/refs/identity.jpg", "/var/lib/story-images/refs/face_close.jpg")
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
    "short_model": "wan3_0",
    "long_model": "kling4_0",
    "long_mode": "reference-to-video",
    "resolution": "720p",
    "aspect_ratio": "9:16",
    "expected_credits": {"wan3_0@720p": 27},   # Vincent 08:06 ICT "27 credits for wan 3.0"; others: the get_cost preflight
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
          " look, realistic skin and lighting.")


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
        p = Path(dd["p"]).resolve()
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
    None + a reason when missing or not a single continuous take."""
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
                return None, f"the prompt from {src} is too short ({len(v)} chars): describe the whole single continuous take"
            if SINGLE_TAKE_BAD.search(v):
                return None, f"the prompt from {src} describes cuts/next scenes: it must be ONE uninterrupted take (skill step 5)"
            return v, src
    return None, ("no per-Reel video prompt from the Producer: write it with bridge_grok_write_output as video_prompt." + ec_id
                  + ".txt (one continuous take: recreate the reference video with the woman from the image references, first image reference = the exact look)")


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
    mine = [r for r in rows if str(r[2]).startswith(ec_id)]
    ok = [r for r in mine if r[0] == "approved" and not str(r[1] or "").lower().startswith("auto")]
    if ok and (not mine or mine[-1][0] == "approved" or ok[-1][3] >= mine[-1][3]):
        return True, f"approved by {ok[-1][1]}"
    return False, ("no owner OK yet on the first frame (the auto approval does not count): show the owner the single first-frame image (links.ref_pic)"
                   " and get the first_frame gate approved by a person (bridge_gate_decision / jobs page)")


def build_params(model: str, duration: int, cfg: dict, prompt: str = "") -> dict:
    """The generate_video params the Producer pastes (media ids come from its own media_import_url calls)."""
    p = {"model": model, "prompt": prompt,
         "medias": [{"value": "<MEDIA_ID of ref_pic (the approved body-matched frame)>", "role": "image_references"},
                    {"value": "<MEDIA_ID of face_close>", "role": "image_references"},
                    {"value": "<MEDIA_ID of identity>", "role": "image_references"},
                    {"value": "<MEDIA_ID of source_clip>", "role": "video_references"}],
         "aspect_ratio": cfg["aspect_ratio"], "duration": duration, "resolution": cfg["resolution"],
         "enable_thinking": True, "generate_audio": True, "get_cost": True}
    if model == "kling4_0":
        p["mode"] = cfg["long_mode"]
    if model in MOTION_OPTIONS:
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
    au = _audit_for(audits, ec_id, job_id)
    rec["usr_audit"] = {"audit_id": (au or {}).get("audit_id"), "status": (au or {}).get("status"), "flags": (au or {}).get("flags")}
    ref = (au or {}).get("ref_pic") if (au or {}).get("status") in ("pass", "flagged") else None
    if not ref or not Path(ref).is_file():
        st = (au or {}).get("status")
        rec["status"] = "awaiting_ref"
        rec["message"] = (
            f"no ref pic yet: USR first-frame audit {au['audit_id']} is {st}; the video step opens when it is pass/flagged"
            if au and st not in ("pass", "flagged", "skipped") else
            f"no ref pic: USR audit {au['audit_id']} was skipped ({str(au.get('resolution') or '')[:160]}). Higgsfield needs the"
            " ref pic as image_references and there is no fallback: tell COS (a new audit for this EC makes one)"
            if au and st == "skipped" else
            f"no ref pic: audit {au['audit_id'] if au else ''} says {st} but the image is missing" if au else
            ("no USR first-frame audit for this EC in this job: call marketing_usr_frame_audit(action=start, ec_id, job_id) first"
             if usr_on else "the USR first-frame audit is off, so the server has no ref pic for this EC: tell COS (no fallback)"))
        return rec
    if (au or {}).get("skill_flow") and cfg.get("owner_ok_gate", True):
        ok, why_ok = _owner_ok(job_id, ec_id)
        rec["owner_ok"] = why_ok
        if not ok:
            rec["status"] = "awaiting_owner_ok"
            rec["message"] = why_ok
            rec["ref_pic"] = ref
            return rec
    prompt, psrc = _producer_prompt(job_id, ec_id, p, card_ref, len(job["cards"]))
    if not prompt:
        rec["status"] = "awaiting_prompt"
        rec["message"] = psrc
        return rec
    rec["prompt_source"] = psrc
    code = _code(card.get("source_url") or "")
    try:
        if not code:
            raise Refused("the EC card has no source Reel URL")
        src = _ro().find_media("ig:" + code)
        if not src:
            raise Refused(f"the source Reel ig:{code} is not on the server yet (source-fetch downloads it)")
        info = ffprobe(Path(src))
        dur = info["duration_s"]
        model, why = choose_model(dur, cfg, _override(p, ec_id, card))
        lo, hi = MODELS[model]
        duration = int(round(dur))
        if not lo <= duration <= hi:
            raise Refused(f"source is {dur:.1f} s; {model} makes {lo}-{hi} s (no trim/fallback here: tell COS)")
        clip = _clip_for_import(Path(src), rec["key"], int(cfg["max_import_mb"]))
    except Refused as exc:
        rec.update(status="awaiting_source", message=str(exc)[:400])
        return rec
    ttl = int(float(cfg["link_ttl_h"]) * 3600)
    links = {"ref_pic": media_link(ref, ttl), "source_clip": media_link(str(clip), ttl)}
    ids = [r for r in IDENTITY_REFS if Path(r).is_file()]
    for r in ids:
        links[Path(r).stem] = media_link(r, ttl)
    exp_key = f"{model}@{cfg['resolution']}"
    rec.update({
        "status": "awaiting_higgsfield_generation",
        "message": "ready: import the signed links (media_import_url), get_cost preflight, generate, poll, then bridge_higgsfield_attach",
        "ref_pic": ref, "identity_refs": ids, "identity_in_job_input": ["input/identity.jpg", "input/face_close.jpg"],
        "source": {"code": code, "url": card.get("source_url"), "path": str(src), "clip": str(clip), **info},
        "model": model, "model_rule": why, "resolution": cfg["resolution"], "duration": duration,
        "mode": cfg["long_mode"] if model == "kling4_0" else None,
        "expected_credits": (cfg.get("expected_credits") or {}).get(exp_key), "credit_floor": cfg["credit_floor"],
        "links": {k: v["url"] for k, v in links.items()}, "links_expire_at": min(v["expires_at"] for v in links.values()),
        "prompt": prompt, "suggested_prompt": None, "params": build_params(model, duration, cfg, prompt),
        "how": ("1) media_import_url {url: links.ref_pic, type: image}, {url: links.face_close, type: image}, {url: links.identity, type: image} and"
                " {url: links.source_clip, type: video} -> media_ids (image_references order: ref_pic, face_close, identity; never start_image);"
                " 2) generate_video {params} with those ids and get_cost=true (no job): stop if the cost is over expected_credits"
                " (when set) or balance is under credit_floor; 3) the same params with get_cost=false; 4) job_status {jobId,"
                " sync:true} until done; 5) bridge_higgsfield_attach(job_id, claim_token, ec_id, higgsfield_job_id, output_url,"
                " model, resolution, duration, credits_used). Failed/refused: attach with failed=true + reason."),
    })
    return rec


def _ledger() -> list[dict]:
    out = []
    try:
        for line in LEDGER.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def run(log=print) -> dict:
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
                    _parse(cur.get("links_expire_at")) - time.time() < 2 * 3600 or not Path(str(cur.get("ref_pic"))).is_file())
                if cur and cur.get("status") == "awaiting_higgsfield_generation" and not stale:
                    continue
                try:
                    new = prepare(job, c, cfg, audits, usr_on, log=log)
                except Exception as exc:   # one bad Reel never stops the others
                    new = {"key": key, "job_id": job["job_id"], "ec_id": c["ec_id"], "status": "awaiting_source",
                           "message": f"prep error: {type(exc).__name__}: {str(exc)[:300]}", "prepared_at": _now()}
                new["created_at"] = (cur or {}).get("created_at") or _now()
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
        _save(d)
        extra = {}
        if cfg["enabled"]:
            try:   # v220: first-frame image jobs + Genjutsu Lite variant jobs (live, not stored in records)
                extra.update(RF.image_records(_usr_audits(), cfg, log=log))
                extra.update(RF.variant_records(cfg, log=log))
            except Exception as exc:
                out_rf["records_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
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
    ap.add_argument("cmd", choices=["run", "status", "link"])
    ap.add_argument("path", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(), indent=1, default=str))
    elif a.cmd == "status":
        print(json.dumps(status(), indent=1, default=str)[:6000])
    else:
        print(json.dumps(media_link(a.path, 900)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
