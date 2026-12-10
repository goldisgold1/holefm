#!/usr/bin/env python3
"""Live telemetry CLI for God Reels Studio (http://127.0.0.1:8788)."""
import argparse
import json
import os
import shutil
import time
from datetime import datetime, timezone

STUDIO_ROOT = r"C:\Users\Administrator\.gemini\antigravity\brain\c0fb9e11-b930-48d4-a8b7-1c05f0909550\scratch\reels_studio"
JOBS_DIR = os.path.join(STUDIO_ROOT, "jobs")
DEFAULT_CHAR_REF = r"C:\Users\Administrator\.gemini\antigravity\brain\c0fb9e11-b930-48d4-a8b7-1c05f0909550\scratch\scarlett_ref.jpg"

PHASES = ["xray", "keyframes", "script_audio", "video_480p", "complete"]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_state(job_dir):
    p = os.path.join(job_dir, "state.json")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(job_dir, state):
    state["updated_at"] = now_iso()
    state["updated_ts"] = time.time()
    tmp = os.path.join(job_dir, "state.json.tmp")
    dst = os.path.join(job_dir, "state.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp, dst)


def cmd_init(args):
    job_dir = os.path.join(JOBS_DIR, args.job_id)
    os.makedirs(job_dir, exist_ok=True)
    char_src = args.char_ref or DEFAULT_CHAR_REF
    if char_src and os.path.exists(char_src):
        shutil.copy2(char_src, os.path.join(job_dir, "character_ref.jpg"))
    if args.outlier_ref and os.path.exists(args.outlier_ref):
        ext = os.path.splitext(args.outlier_ref)[1] or ".mp4"
        shutil.copy2(args.outlier_ref, os.path.join(job_dir, f"source_outlier{ext}"))
    state = {
        "job_id": args.job_id,
        "title": args.title,
        "model_name": args.model_name,
        "outlier_ref": os.path.basename(args.outlier_ref) if args.outlier_ref else "",
        "resolution": args.resolution,
        "worker_role": args.worker_role or "Reel Worker",
        "created_at": now_iso(),
        "created_ts": time.time(),
        "current_phase": "xray",
        "overall_status": "running",
        "phases": {p: {"status": "pending"} for p in PHASES},
        "logs": [{"ts": now_iso(), "msg": f"Initialized job '{args.title}' ({args.resolution})"}],
        "xray": {},
        "look": {},
        "keyframes": {},
        "script_audio": {},
        "video": {},
        "critic": {},
    }
    state["phases"]["xray"]["status"] = "in_progress"
    save_state(job_dir, state)
    print(job_dir)


def cmd_update(args):
    job_dir = os.path.join(JOBS_DIR, args.job_id)
    os.makedirs(job_dir, exist_ok=True)
    state = load_state(job_dir)
    if args.phase:
        state["current_phase"] = args.phase
        state.setdefault("phases", {}).setdefault(args.phase, {})["status"] = args.status or "done"
        if args.status == "done" and args.phase in PHASES:
            idx = PHASES.index(args.phase)
            if idx + 1 < len(PHASES):
                nxt = PHASES[idx + 1]
                if state["phases"].get(nxt, {}).get("status") == "pending":
                    state["phases"].setdefault(nxt, {})["status"] = "in_progress"
                    state["current_phase"] = nxt
        if args.phase == "complete" and args.status == "done":
            state["overall_status"] = "completed"
    if args.data_json and os.path.exists(args.data_json):
        with open(args.data_json, "r", encoding="utf-8-sig") as f:
            payload = json.load(f)
        if args.phase in ("xray", "keyframes", "script_audio"):
            state[args.phase] = payload
        else:
            state.update(payload)
    if args.frame_a:
        state.setdefault("keyframes", {})["frame_a"] = os.path.basename(args.frame_a)
    if args.frame_b:
        state.setdefault("keyframes", {})["frame_b"] = os.path.basename(args.frame_b)
    if args.provider:
        state.setdefault("keyframes" if args.phase == "keyframes" else "video", {})["provider"] = args.provider
    if args.voice:
        state.setdefault("script_audio", {})["voice_file"] = os.path.basename(args.voice)
    if args.voice_name:
        state.setdefault("script_audio", {})["voice_name"] = args.voice_name
    if args.tts_tagged:
        state.setdefault("script_audio", {})["tts_tagged"] = args.tts_tagged
    if args.script_text:
        state.setdefault("script_audio", {})["winning_script"] = args.script_text
    if args.outfit_id:
        state.setdefault("look", {})["outfit_id"] = args.outfit_id
    if args.outfit_label:
        state.setdefault("look", {})["outfit_label"] = args.outfit_label
    if args.outfit_img:
        if os.path.isfile(args.outfit_img):
            ext = os.path.splitext(args.outfit_img)[1] or ".jpg"
            dst = os.path.join(job_dir, f"outfit_ref{ext}")
            shutil.copy2(args.outfit_img, dst)
            state.setdefault("look", {})["outfit_img"] = os.path.basename(dst)
        else:
            state.setdefault("look", {})["outfit_img"] = os.path.basename(args.outfit_img)
    if args.bg_id:
        state.setdefault("look", {})["bg_id"] = args.bg_id
    if args.bg_label:
        state.setdefault("look", {})["bg_label"] = args.bg_label
    if args.bg_img:
        if os.path.isfile(args.bg_img):
            ext = os.path.splitext(args.bg_img)[1] or ".jpg"
            dst = os.path.join(job_dir, f"bg_ref{ext}")
            shutil.copy2(args.bg_img, dst)
            state.setdefault("look", {})["bg_img"] = os.path.basename(dst)
        else:
            state.setdefault("look", {})["bg_img"] = os.path.basename(args.bg_img)
    if args.us_cues:
        cues = [c.strip() for c in args.us_cues.split(",") if c.strip()]
        state.setdefault("look", {})["us_cues"] = cues
        state.setdefault("xray", {})["us_cues"] = cues
    if args.us_fit is not None:
        state.setdefault("look", {})["us_fit"] = args.us_fit
        state.setdefault("xray", {})["us_fit"] = args.us_fit
    if args.raw_video:
        state.setdefault("video", {})["raw_video"] = os.path.basename(args.raw_video)
    if args.final_video:
        state.setdefault("video", {})["final_video"] = os.path.basename(args.final_video)
    if args.critic_json and os.path.exists(args.critic_json):
        with open(args.critic_json, "r", encoding="utf-8-sig") as f:
            state["critic"] = json.load(f)
    if args.note:
        state.setdefault("logs", []).append({"ts": now_iso(), "msg": args.note})
    save_state(job_dir, state)
    print(f"Updated {args.job_id} -> phase={state.get('current_phase')} status={state.get('overall_status')}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init")
    p_init.add_argument("--job-id", required=True)
    p_init.add_argument("--title", required=True)
    p_init.add_argument("--model-name", default="Scarlett")
    p_init.add_argument("--outlier-ref", default="")
    p_init.add_argument("--char-ref", default="")
    p_init.add_argument("--resolution", default="480p")
    p_init.add_argument("--worker-role", default="Reel Worker")
    p_init.set_defaults(func=cmd_init)

    p_up = sub.add_parser("update")
    p_up.add_argument("--job-id", required=True)
    p_up.add_argument("--phase", default="")
    p_up.add_argument("--status", default="done")
    p_up.add_argument("--data-json", default="")
    p_up.add_argument("--frame-a", default="")
    p_up.add_argument("--frame-b", default="")
    p_up.add_argument("--provider", default="")
    p_up.add_argument("--voice", default="")
    p_up.add_argument("--voice-name", default="")
    p_up.add_argument("--tts-tagged", default="")
    p_up.add_argument("--script-text", default="")
    p_up.add_argument("--outfit-id", default="")
    p_up.add_argument("--outfit-label", default="")
    p_up.add_argument("--outfit-img", default="")
    p_up.add_argument("--bg-id", default="")
    p_up.add_argument("--bg-label", default="")
    p_up.add_argument("--bg-img", default="")
    p_up.add_argument("--us-cues", default="")
    p_up.add_argument("--us-fit", type=int, default=None)
    p_up.add_argument("--raw-video", default="")
    p_up.add_argument("--final-video", default="")
    p_up.add_argument("--critic-json", default="")
    p_up.add_argument("--note", default="")
    p_up.set_defaults(func=cmd_update)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
