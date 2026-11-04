"""Audit that every report Reel resolves to a non-empty, decodable cached video."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}


def _duration(path: Path) -> float | None:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if result.returncode:
        return None
    try:
        value = float(result.stdout.strip())
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None


def audit(*, ffprobe: bool) -> dict:
    report = json.loads((ROOT / "clusters" / "report.json").read_text(encoding="utf-8"))
    wanted = {
        str(row["content_id"]).split(":", 1)[-1]: str(row.get("normalized_cluster_id") or "")
        for row in report.get("reels", [])
    }
    candidates: dict[str, list[Path]] = defaultdict(list)
    competitors = ROOT / "competitors"
    if competitors.exists():
        for path in competitors.rglob("*"):
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS and path.stem in wanted:
                candidates[path.stem].append(path)

    chosen: dict[str, Path] = {}
    too_small: list[str] = []
    for code in wanted:
        viable = [path for path in candidates.get(code, []) if path.stat().st_size > 20_000]
        if viable:
            chosen[code] = max(viable, key=lambda path: path.stat().st_size)
        elif candidates.get(code):
            too_small.append(code)

    undecodable: list[str] = []
    if ffprobe:
        for code, path in chosen.items():
            if _duration(path) is None:
                undecodable.append(code)

    playable_by_cluster = defaultdict(int)
    for code in chosen:
        if code not in undecodable:
            playable_by_cluster[wanted[code]] += 1
    clusters_without_examples = [
        str(cluster.get("id"))
        for cluster in report.get("clusters", [])
        if playable_by_cluster[str(cluster.get("id"))] == 0
    ]
    missing = sorted(set(wanted) - set(chosen))
    result = {
        "report_reels": len(wanted),
        "cached_reels": len(chosen),
        "decodable_reels": len(chosen) - len(undecodable),
        "missing_codes": missing,
        "too_small_codes": sorted(too_small),
        "undecodable_codes": sorted(undecodable),
        "clusters_without_playable_examples": clusters_without_examples,
        "ok": not missing and not too_small and not undecodable and not clusters_without_examples,
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffprobe", action="store_true", help="Decode-check all cached media")
    args = parser.parse_args()
    result = audit(ffprobe=args.ffprobe)
    print(json.dumps(result, indent=2))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
