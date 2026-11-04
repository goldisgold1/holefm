"""
Kling web VIDEO-GENERATION lane (core/kling_video.py) — Kling "Video 3.0".

The CREATIVE lane: make original content from a start image (our ref pic) — a talking head or a
multi-shot skit — with native audio + a bound element for consistency. Distinct from:
  - core/kling_mc.py  (Kling Motion Control — copies a driving reel's motion)
  - core/pipeline.py Seedance lanes (faceswap / storyboard via WaveSpeed API)

Like Kling MC, the actual browser automation lives in Hole AI (main.js already drives Kling multi-shot:
waitForKlingMultiShotRows / multi-shot row select+confirm). We build Hole-AI-compatible job specs +
a SERIAL queue and hand off; we don't rebuild the debugged Playwright flow.

Key mechanics (from the Kling UI + prompts/KLING_GUIDE.md):
  - image-to-video: start frame (+ optional end frame). Motion-only prompt (KLING_GUIDE).
  - Multi-Shot: up to max_shots shots, each {desc, seconds}; the shot seconds SUM to the total length
    (<= max_seconds). Single-shot: one length value.
  - >15s: split into <=15s segments and chain (end frame -> next start frame), stitch in finish.
  - Bind a Kling element (fresh or reused) for face/outfit consistency.
"""
from __future__ import annotations
import json, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import state as S

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "state" / "kling_video_queue.json"


def _max_s() -> int:
    return int(C.get("kling.max_seconds", 15))


def _max_shots() -> int:
    return int(C.get("kling.max_shots", 6))


# ---------------- multi-shot validation + length planning ----------------
def validate_shots(shots: list[dict]) -> dict:
    """shots = [{desc, seconds}]. Returns {ok, total, reason}. Enforces count <= max_shots, each shot
    1..max_seconds, and total <= max_seconds (the sum IS the total length in multi-shot mode)."""
    if not shots:
        return {"ok": False, "total": 0, "reason": "no shots"}
    if len(shots) > _max_shots():
        return {"ok": False, "total": 0, "reason": f"{len(shots)} shots > max {_max_shots()}"}
    total = 0
    for i, s in enumerate(shots, 1):
        sec = s.get("seconds")
        if not isinstance(sec, (int, float)) or sec <= 0:
            return {"ok": False, "total": total, "reason": f"shot {i} has no valid seconds"}
        if not (s.get("desc") or "").strip():
            return {"ok": False, "total": total, "reason": f"shot {i} has no description"}
        total += sec
    if total > _max_s():
        return {"ok": False, "total": total, "reason": f"shots sum {total}s > max {_max_s()}s"}
    return {"ok": True, "total": total, "reason": f"{len(shots)} shots · {total}s"}


def distribute_length(total_seconds: float, n_shots: int) -> list[float]:
    """Auto-split a target length across N shots (e.g. 12s / 3 shots -> [4,4,4]); remainder to the last."""
    total_seconds = min(float(total_seconds), _max_s())
    base = round(total_seconds / n_shots, 0)
    out = [base] * (n_shots - 1)
    out.append(round(total_seconds - base * (n_shots - 1), 0))
    return [max(1.0, x) for x in out]


def plan_segments(total_seconds: float) -> list[float]:
    """>15s -> a list of <=15s segment lengths to generate + chain + stitch. <=15s -> single segment."""
    total = float(total_seconds)
    m = _max_s()
    if total <= m:
        return [total]
    segs, remaining = [], total
    while remaining > 0:
        segs.append(min(m, remaining))
        remaining -= m
    return segs


# ---------------- queue ----------------
def get_queue() -> list[dict]:
    if QUEUE.exists():
        try:
            return json.loads(QUEUE.read_text(encoding="utf-8")).get("jobs", [])
        except Exception:
            return []
    return []


def _save(jobs: list[dict]):
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps({"version": 1, "jobs": jobs}, indent=2, ensure_ascii=False), encoding="utf-8")


def _next_id() -> str:
    n = 0
    for j in get_queue():
        try:
            n = max(n, int(str(j.get("id", "")).split("_")[-1]))
        except Exception:
            pass
    return f"kvid_{n + 1:04d}"


def _element_for(avatar: dict) -> str:
    """Bind an element for consistency: reuse the avatar's element if present, else a fresh name."""
    aid = (avatar or {}).get("id", "model")
    if not C.get("kling.bind_element", True):
        return ""
    try:
        import kling_mc
        existing = S.element_for(aid)
        return (existing or {}).get("element_name") or kling_mc.fresh_element_name(aid)
    except Exception:
        return aid


# ---------------- build / enqueue ----------------
def build_job(start_frame: str, prompt: str | None = None, shots: list[dict] | None = None,
              end_frame: str | None = None, avatar: dict | None = None, length: float | None = None,
              resolution: str | None = None, n_outputs: int = 1, native_audio: bool | None = None,
              goal: str = "") -> dict:
    """Assemble ONE Kling video-gen job. Multi-shot if `shots` given (validated); else single-shot with
    `prompt` + `length`. Auto-plans stitch segments if the total exceeds max_seconds."""
    avatar = avatar or {}
    resolution = resolution or C.get("kling.default_resolution", "1080p")
    native_audio = C.get("kling.native_audio", True) if native_audio is None else native_audio
    multishot = None
    if shots:
        v = validate_shots(shots)
        if not v["ok"]:
            return {"status": "error", "reason": f"multi-shot invalid: {v['reason']}"}
        multishot = shots
        total = v["total"]
    else:
        total = float(length if length is not None else C.get("kling.default_length", 10))
    segments = plan_segments(total)
    job = {
        "id": _next_id(), "lane": "kling_video", "model": C.get("kling.model", "Video 3.0"),
        "start_frame": start_frame, "end_frame": end_frame, "avatar": avatar.get("id", "model"),
        "element_name": _element_for(avatar), "prompt": prompt, "multishot": multishot,
        "length": total, "segments": segments, "stitch": len(segments) > 1,
        "resolution": resolution, "n_outputs": max(1, min(4, int(n_outputs))),
        "native_audio": bool(native_audio), "goal": goal,
        "web_url": C.get("kling.web_url", "https://kling.ai/app/text-to-video/new"),
        "state": "queued", "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    return job


def enqueue(**kw) -> dict:
    job = build_job(**kw)
    if job.get("status") == "error":
        return job
    jobs = get_queue(); jobs.append(job); _save(jobs)
    return job


def _holeai_spec(job: dict) -> dict:
    """Hole-AI-compatible Kling video-gen job (mirrors its multi-shot flow)."""
    return {
        "jobId": job["id"], "source": "reels-expert", "lane": "kling_video",
        "model": job["model"], "klingUrl": job["web_url"],
        "startFrame": job["start_frame"], "endFrame": job.get("end_frame"),
        "elementName": job["element_name"], "bindElement": bool(job["element_name"]),
        "prompt": job.get("prompt"),
        "multiShot": [{"desc": s["desc"], "seconds": s["seconds"]} for s in (job.get("multishot") or [])],
        "length": job["length"], "segments": job["segments"], "stitch": job["stitch"],
        "resolution": job["resolution"], "nOutputs": job["n_outputs"], "nativeAudio": job["native_audio"],
        "state": "ready_for_kling",
    }


def _shots_to_prompt(multishot: list[dict] | None, base: str | None) -> str:
    """Fold a multi-shot list into one directed prompt for the CLI (image_to_video takes one prompt).
    A single ≤15s Kling gen renders the shot changes described here."""
    if not multishot:
        return base or ""
    parts = [f"Shot {i+1} ({s.get('seconds')}s): {s['desc']}" for i, s in enumerate(multishot)]
    head = (base + " " if base else "")
    return (head + " ".join(parts)).strip()


def dispatch_cli(job: dict, log=lambda m: None) -> dict:
    """Generate via the `kling` CLI (image_to_video, membership credits) — headless, no browser.
    Common case (≤15s, single or multi-shot) = ONE CLI call. >15s plans multiple segments; each is
    generated from the start frame + optional end frame (--tailImage) and flagged for stitching."""
    import gen_cli as G
    if job.get("element_name"):
        S.register_element(job["avatar"], job["element_name"], job["created"])
    prompt = _shots_to_prompt(job.get("multishot"), job.get("prompt")) or "natural motion, subtle expression"
    segs = job.get("segments") or [job.get("length", 10)]
    cli_model = C.get("kling.cli_model", "") or None    # empty -> --omni (Video-3.0-class omni model)
    poll = C.get("kling.poll_seconds", 300)
    outs = []
    for i, seconds in enumerate(segs):
        last = (i == len(segs) - 1)
        r = G.kling_run("image_to_video", prompt, image=job["start_frame"],
                        tail_image=job.get("end_frame") if (last and job.get("end_frame")) else None,
                        model=cli_model, omni=not cli_model, poll=poll,
                        extra={"duration": int(round(seconds))})
        outs.extend(r.get("outputs", []))
        log(f"  seg {i+1}/{len(segs)} ({int(round(seconds))}s) -> {len(r.get('outputs', []))} out")
    job["outputs"] = outs
    job["stitch_needed"] = bool(job.get("stitch") and len(outs) > 1)
    job["state"] = "done_cli" if outs else "cli_submitted"
    if job["stitch_needed"]:
        log(f"  {job['id']}: {len(outs)} segments generated — stitch to one file (>15s long-form)")
    return job


def dispatch(job: dict, log=lambda m: None) -> dict:
    """Route the job. Default = CLI (headless, membership credits). Set kling.dispatch='holeai' to use
    the legacy browser relay (drops a spec into browser_lanes.holeai_inbox_folder)."""
    if C.get("kling.dispatch", "cli") == "cli":
        if job.get("dry_run"):
            job["state"] = "dry_run"; return job
        return dispatch_cli(job, log=log)
    spec = _holeai_spec(job)
    if job.get("element_name"):
        S.register_element(job["avatar"], job["element_name"], job["created"])
    inbox = C.get("browser_lanes.holeai_inbox_folder", "") or ""
    if inbox and Path(inbox).exists():
        p = Path(inbox) / f"{job['id']}.job.json"
        p.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
        job["state"] = "submitted_holeai"; job["dropped"] = str(p)
        log(f"  dropped {job['id']} -> Hole AI ({'multi-shot ' + str(len(job['multishot'])) if job.get('multishot') else 'single'} · {job['length']}s · {job['resolution']})")
    else:
        job["spec"] = spec; job["state"] = "ready_for_holeai"
        log(f"  {job['id']} ready — set browser_lanes.holeai_inbox_folder (or the relay, task #17) to auto-drop")
    return job


def run_queue(log=lambda m: None) -> dict:
    jobs = get_queue(); done = 0
    for job in jobs:
        if job.get("state") == "queued":
            dispatch(job, log=log); done += 1
    _save(jobs)
    return {"dispatched": done, "queued": sum(1 for j in jobs if j.get("state") == "queued"), "total": len(jobs)}


def status() -> dict:
    jobs = get_queue()
    from collections import Counter
    return {"total": len(jobs), "by_state": dict(Counter(j.get("state") for j in jobs)),
            "model": C.get("kling.model"), "web_url": C.get("kling.web_url"),
            "holeai_inbox": C.get("browser_lanes.holeai_inbox_folder", "") or "(not set)"}


if __name__ == "__main__":
    print("Kling video-gen lane:", status())
    print("validate 3 shots (4+4+4):", validate_shots([{"desc": "a", "seconds": 4}, {"desc": "b", "seconds": 4}, {"desc": "c", "seconds": 4}]))
    print("distribute 12s/3:", distribute_length(12, 3))
    print("plan 32s ->", plan_segments(32))
