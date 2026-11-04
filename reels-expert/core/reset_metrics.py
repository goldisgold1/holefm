"""Reset stale dashboard measurements while preserving accounts, tests and Reel lineage.

This is an explicit operator action, never a scheduled task. It archives the files first, clears the
latest funnel/account snapshots and time series, and blanks metric payloads inside the Zernio Reel
cache without deleting Reel URLs, test assignments or lineage.
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
METRIC_DIRS = ("daily", "funnel_series", "insights", "facebook_insights")
METRIC_FILES = ("funnel.json", "scrape_log.json")


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def reset() -> dict:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    backup = ROOT / "backups" / f"metrics-reset-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    archived = 0
    cleared = 0

    for name in METRIC_FILES:
        source = STATE / name
        if source.exists():
            shutil.copy2(source, backup / name)
            archived += 1
    for name in METRIC_DIRS:
        source = STATE / name
        if source.exists():
            shutil.copytree(source, backup / name)
            archived += sum(1 for item in source.rglob("*") if item.is_file())

    my_reels_root = STATE / "my_reels"
    if my_reels_root.exists():
        shutil.copytree(my_reels_root, backup / "my_reels")
        archived += sum(1 for item in my_reels_root.rglob("*.json") if item.is_file())

    (STATE / "funnel.json").write_text(
        json.dumps({"version": 1, "profiles": {}}, indent=2) + "\n", encoding="utf-8")
    (STATE / "scrape_log.json").write_text("{}\n", encoding="utf-8")
    cleared += 2

    for name in METRIC_DIRS:
        folder = STATE / name
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            continue
        if not _inside(folder, STATE):
            raise RuntimeError(f"refusing to reset outside state: {folder}")
        for item in folder.rglob("*"):
            if item.is_file():
                item.unlink()
                cleared += 1

    reels_cleared = 0
    if my_reels_root.exists():
        for path in my_reels_root.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            data["account"] = {}
            data["updated_at"] = None
            data["insights_updated_at"] = None
            for reel in data.get("reels") or []:
                if reel.get("metrics"):
                    reel["metrics"] = {}
                    reels_cleared += 1
                evidence = reel.get("instagram_insights") or {}
                if evidence.get("status") != "LOGIN_REQUIRED":
                    reel.pop("instagram_insights", None)
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {"ok": True, "backup": str(backup), "archived_files": archived,
            "cleared_files": cleared, "reel_metric_rows_cleared": reels_cleared}


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset dashboard metrics, preserving configuration and lineage")
    parser.add_argument("--confirm", action="store_true", help="required explicit mutation flag")
    args = parser.parse_args()
    if not args.confirm:
        parser.error("--confirm is required")
    print(json.dumps(reset(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
