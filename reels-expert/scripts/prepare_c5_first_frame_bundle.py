#!/usr/bin/env python3
"""Stage the approved C5 first-frame inputs into one portable runtime bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "state" / "batches" / "c5-first-frames-2026-09-22" / "manifest.json"
PROMPT_FACE = ROOT / "prompts" / "faceswap-refpic.md"
PROMPT_BG_BODY = ROOT / "prompts" / "first-frame-background-and-proportion.md"
OUTFIT_PROMPT = (
    "Change the outfit of the woman in the first image into the outfit shown in the second image. "
    "Keep everything else exactly the same — her face, hair, body, pose, lighting and background. "
    "Photorealistic, same camera angle, no other edits."
)


def _copy(src: str, dest: Path) -> str:
    source = Path(src)
    if not source.is_file():
        raise FileNotFoundError(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)
    return dest.as_posix()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _fenced(path: Path, index: int = 0) -> str:
    blocks = re.findall(r"```(?:text)?\s*(.*?)```", path.read_text(encoding="utf-8"), re.DOTALL)
    try:
        return blocks[index].strip()
    except IndexError as exc:
        raise RuntimeError(f"missing fenced prompt {index} in {path}") from exc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    manifest = args.manifest.resolve()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    out = (args.out or manifest.parent / "runtime").resolve()
    inputs = out / "inputs"
    outputs = out / "outputs"
    inputs.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(parents=True, exist_ok=True)

    approved_manifest = out / "approved-manifest.json"
    shutil.copy2(manifest, approved_manifest)

    identities = []
    for index, raw in enumerate(data["character"]["identity_images"], start=1):
        src = Path(raw)
        rel = Path("inputs") / f"identity-{index}{src.suffix.lower()}"
        _copy(raw, out / rel)
        identities.append(rel.as_posix())
    data["character"]["identity_images"] = identities

    cached_backgrounds: dict[str, str] = {}
    for job in data["jobs"]:
        jid = job["id"]
        for field, label in (("first_frame", "source"), ("outfit", "outfit")):
            src = Path(job[field])
            rel = Path("inputs") / f"{jid}-{label}{src.suffix.lower()}"
            _copy(job[field], out / rel)
            job[field] = rel.as_posix()
        original_bg = job["background"]
        if original_bg not in cached_backgrounds:
            src = Path(original_bg)
            rel = Path("inputs") / f"{job['background_lock']}{src.suffix.lower()}"
            _copy(original_bg, out / rel)
            cached_backgrounds[original_bg] = rel.as_posix()
        job["background"] = cached_backgrounds[original_bg]
        job["status"] = "prepared"

    data["status"] = "prepared"
    data["prompts"] = {
        "faceswap": _fenced(PROMPT_FACE, 0),
        "outfit": OUTFIT_PROMPT,
        "background": _fenced(PROMPT_BG_BODY, 0),
        "body": _fenced(PROMPT_BG_BODY, 1),
        "grok_body": _fenced(PROMPT_BG_BODY, 2),
    }
    data["approval"] = {
        "operator_messages": [
            "Ok start , preparing the assets",
            "wtf is the hardcaps? i dont care abotu the hardcap",
            "in the prompt say Neutral expressions please , it keep giving us expresssion whcih is annoying",
        ],
        "approved_manifest_sha256": _sha256(manifest),
        "spend_policy": data["spend"],
    }
    runtime_manifest = out / "runtime-manifest.json"
    runtime_manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    protected = [approved_manifest, runtime_manifest, *sorted(inputs.iterdir())]
    integrity = {
        "schema_version": "1.0",
        "files": {path.relative_to(out).as_posix(): _sha256(path) for path in protected},
    }
    (out / "bundle-integrity.json").write_text(
        json.dumps(integrity, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "ok": True,
        "jobs": len(data["jobs"]),
        "input_files": len(list(inputs.iterdir())),
        "runtime_manifest": str(runtime_manifest),
        "approval_sha256": data["approval"]["approved_manifest_sha256"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
