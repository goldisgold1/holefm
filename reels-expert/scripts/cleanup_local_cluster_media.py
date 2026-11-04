"""Remove only local MP4s represented by the packaged cluster report.

Reference frames, transcripts, evidence JSON, and the VPS media cache are not
changed. The explicit ``--apply`` flag prevents accidental deletion on import.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}


def targets() -> list[Path]:
    report = json.loads((ROOT / "clusters" / "report.json").read_text(encoding="utf-8"))
    codes = {
        str(row["content_id"]).split(":", 1)[-1]
        for row in report.get("reels", [])
        if row.get("content_id")
    }
    media_root = (ROOT / "competitors").resolve()
    selected: list[Path] = []
    for path in media_root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS or path.stem not in codes:
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(media_root):
            raise RuntimeError(f"Unsafe target outside competitor cache: {resolved}")
        selected.append(resolved)
    return selected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    selected = targets()
    total_bytes = sum(path.stat().st_size for path in selected)
    if args.apply:
        for path in selected:
            path.unlink()
    print(json.dumps({
        "mode": "deleted" if args.apply else "dry_run",
        "report_media_files": len(selected),
        "bytes": total_bytes,
        "frames_preserved": sum(1 for _ in (ROOT / "competitors").rglob("*.jpg")),
    }))


if __name__ == "__main__":
    main()
