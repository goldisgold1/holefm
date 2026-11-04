"""Serially cache every uncached Reel in the packaged Strategy Cluster report.

Uses the same zero-model-call whiteboard importer as the dashboard. Progress is checkpointed by the
normal whiteboard import state, so rerunning safely skips completed Reels.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import cluster_intelligence as CI  # noqa: E402
import whiteboard as W  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="Cache only N missing Reels; 0 means all")
    parser.add_argument("--reverse", action="store_true", help="Process missing Reels from the end")
    parser.add_argument(
        "--only-code",
        action="append",
        default=[],
        help="Cache only this Reel content code; repeat the flag for multiple codes",
    )
    args = parser.parse_args()
    missing = [row for row in CI.dataset()["reels"] if not row.get("playable") and row.get("url")]
    if args.only_code:
        wanted = set(args.only_code)
        missing = [row for row in missing if row.get("code") in wanted]
    if args.reverse:
        missing.reverse()
    if args.limit > 0:
        missing = missing[: args.limit]
    ok, failed = 0, []
    for index, reel in enumerate(missing, 1):
        label = f"[{index}/{len(missing)}] {reel.get('creator')} {reel.get('content_id')}"
        print(label, flush=True)
        try:
            result = W.scrape_reel(reel["url"], log=lambda message: print(f"  {message}", flush=True))
            if result.get("ok"):
                ok += 1
            else:
                failed.append({"content_id": reel.get("content_id"), "error": "unknown import failure"})
        except Exception as exc:
            failed.append({"content_id": reel.get("content_id"), "error": str(exc)[:240]})
            print(f"  ERROR: {str(exc)[:240]}", flush=True)
    print(json.dumps({"requested": len(missing), "cached": ok, "failed": failed}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
