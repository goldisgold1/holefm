"""Safe Kie Seedance 2, WAN 3.0, and GPT Image 2.5 command line lane.

Examples (run from the project root):
  python -m core.kie_cli dry-run --prompt-file prompts/seedance-codex-volunteers-motion.md
  python -m core.kie_cli status TASK_ID

The dry-run never contacts Kie or consumes credits.  Generation is deliberately
explicit: use ``create`` only after reviewing the printed payload.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from clients.kie_client import (KieClient, SEEDANCE_MODEL, WAN3_MODEL,
                                GPT_IMAGE_EDIT_MODEL, GPT_IMAGE_TEXT_MODEL, GPT_IMAGE_MODELS)


MODEL_ALIASES = {"seedance": SEEDANCE_MODEL, "wan3": WAN3_MODEL,
                 "gpt-image-edit": GPT_IMAGE_EDIT_MODEL, "gpt-image-text": GPT_IMAGE_TEXT_MODEL,
                 SEEDANCE_MODEL: SEEDANCE_MODEL, WAN3_MODEL: WAN3_MODEL,
                 GPT_IMAGE_EDIT_MODEL: GPT_IMAGE_EDIT_MODEL, GPT_IMAGE_TEXT_MODEL: GPT_IMAGE_TEXT_MODEL}


def _input_from_args(a, model: str) -> dict:
    prompt = Path(a.prompt_file).read_text(encoding="utf-8") if a.prompt_file else a.prompt
    if model in GPT_IMAGE_MODELS:
        inp = {"prompt": prompt, "aspect_ratio": a.aspect_ratio,
               "resolution": a.resolution or "2K", "background": a.background}
        if model == GPT_IMAGE_EDIT_MODEL:
            inp["input_urls"] = a.reference_image or []
        return inp
    inp = {
        "prompt": prompt,
        "aspect_ratio": a.aspect_ratio,
        "resolution": a.resolution or ("720P" if model == WAN3_MODEL else "720p"),
        "duration": a.duration,
    }
    if model == WAN3_MODEL:
        inp["audio"] = not a.no_audio
        if a.seed is not None:
            inp["seed"] = a.seed
    else:
        inp["generate_audio"] = not a.no_audio
        inp["web_search"] = False
        inp["return_last_frame"] = False
    if a.nsfw_checker is not None:
        inp["nsfw_checker"] = a.nsfw_checker
    for attr, key in (("reference_image", "reference_image_urls"),
                      ("reference_video", "reference_video_urls"),
                      ("reference_audio", "reference_audio_urls")):
        values = getattr(a, attr, None) or []
        inp[key] = values
    if a.first_frame:
        inp["first_frame_url"] = a.first_frame
    if a.last_frame:
        inp["last_frame_url"] = a.last_frame
    if model == WAN3_MODEL:
        inp["reference_file_urls"] = a.reference_file or []
        inp["reference_link_urls"] = a.reference_link or []
    return inp


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m core.kie_cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    def add_common(q):
        q.add_argument("--model", choices=tuple(MODEL_ALIASES), default="seedance")
        q.add_argument("--prompt")
        q.add_argument("--prompt-file")
        q.add_argument("--aspect-ratio", default="9:16")
        q.add_argument("--resolution")
        q.add_argument("--background", choices=("opaque", "transparent", "auto"), default="opaque")
        q.add_argument("--duration", type=int, default=5)
        q.add_argument("--no-audio", action="store_true")
        q.add_argument("--first-frame")
        q.add_argument("--last-frame")
        q.add_argument("--reference-image", action="append", default=[])
        q.add_argument("--reference-video", action="append", default=[])
        q.add_argument("--reference-audio", action="append", default=[])
        q.add_argument("--reference-file", action="append", default=[])
        q.add_argument("--reference-link", action="append", default=[])
        q.add_argument("--seed", type=int)
        nsfw = q.add_mutually_exclusive_group()
        nsfw.add_argument("--nsfw-checker", dest="nsfw_checker", action="store_true", default=None)
        nsfw.add_argument("--no-nsfw-checker", dest="nsfw_checker", action="store_false")
    q = sub.add_parser("dry-run"); add_common(q)
    q = sub.add_parser("create"); add_common(q); q.add_argument("--callback-url")
    q = sub.add_parser("status"); q.add_argument("task_id")
    a = p.parse_args(argv)
    if a.cmd in ("dry-run", "create"):
        if not a.prompt and not a.prompt_file:
            p.error("provide --prompt or --prompt-file")
        model = MODEL_ALIASES[a.model]
        client = KieClient.__new__(KieClient)
        # Validate without loading a key: dry-run must work on a new machine/VPS.
        client.base = "https://api.kie.ai/api/v1"
        client.model = model
        payload = KieClient.validate_input(_input_from_args(a, model), model=model)
        if a.cmd == "dry-run":
            print(json.dumps({"dry_run": True, "endpoint": client.base + "/jobs/createTask",
                              "model": client.model, "input": payload,
                              **({"nsfw_checker": payload["nsfw_checker"]}
                                 if "nsfw_checker" in payload else {})}, indent=2))
            return 0
        out = KieClient().create_task(payload, callback_url=a.callback_url, model=model)
        print(json.dumps({k: v for k, v in out.items() if k != "raw"}, indent=2))
        return 0
    out = KieClient().get_task(a.task_id)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
