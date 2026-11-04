"""Repair competitor-card heroes from saved media using Codex CLI vision only.

This command never visits Instagram and never calls Gemini.

Usage:
    python -m core.repair_heroes --dry-run
    python -m core.repair_heroes
    python -m core.repair_heroes --all --limit 10
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import board_data as BD
import state as S


def run(*, force_all: bool = False, limit: int = 0, dry_run: bool = False) -> dict:
    accounts = S.get_competitors().get("accounts", {}) or {}
    selected: list[tuple[str, int]] = []
    skipped_no_media: list[str] = []
    for handle, account in sorted(accounts.items()):
        niche = (account or {}).get("niche") or {}
        current_ok = bool(
            niche.get("hero_face_visible")
            and BD._hero_candidate_ok(niche.get("hero_frame"))
        )
        if current_ok and not force_all:
            continue
        count = len(BD._clean_hero_pool(handle))
        if count:
            selected.append((handle, count))
        else:
            skipped_no_media.append(handle)
    if limit > 0:
        selected = selected[:limit]

    print(
        f"hero review: {len(selected)} account(s) with saved candidates; "
        f"{len(skipped_no_media)} without saved candidates"
    )
    results = {}
    for index, (handle, count) in enumerate(selected, 1):
        if dry_run:
            print(f"[{index}/{len(selected)}] {handle}: {count} saved candidate(s)")
            results[handle] = {"dry_run": True, "candidates": count}
            continue
        print(f"[{index}/{len(selected)}] {handle}: Codex CLI reviewing {count} saved candidate(s)", flush=True)
        try:
            result = BD.ensure_hero(handle, force=True)
        except Exception as exc:
            result = {"error": str(exc)[:200], "face_visible": False}
        results[handle] = result
        if result.get("face_visible"):
            print(f"  selected: {result.get('reason', 'clear face/body')}", flush=True)
        else:
            print(f"  no hero: {result.get('reason') or result.get('error') or 'no suitable face'}", flush=True)
    return {
        "reviewed": len(selected),
        "without_saved_candidates": skipped_no_media,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Re-review accounts that already have a verified hero.")
    parser.add_argument("--limit", type=int, default=0, help="Review at most this many accounts (0 = all).")
    parser.add_argument("--dry-run", action="store_true", help="List candidate counts without invoking Codex.")
    args = parser.parse_args()
    run(force_all=args.all, limit=max(0, args.limit), dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
