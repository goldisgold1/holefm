#!/usr/bin/env python3
"""Read-only pullback of the staged C5 first-frame runtime bundle outputs."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import vps


REMOTE_BUNDLE = "/home/admin/reels-expert/work/c5-first-frames-2026-09-22"
EXPECTED_APPROVAL_DIGEST = "D28711E2913B09CF6CE4CBBCFE007CA84AED763B2D9E0C781D49A91959143C2D"
DEFAULT_PULL_ROOT = ROOT / "state" / "batches" / "c5-first-frames-2026-09-22" / "remote-pulls"


def _remote_active() -> bool:
    result = vps.run("pgrep -f '[r]un_c5_first_frame_stage.py' >/dev/null", timeout=30)
    return result.returncode == 0


def _extract_snapshot(destination: Path) -> None:
    remote_command = (
        f"cd '{REMOTE_BUNDLE}' && "
        "if [ -f runtime-status.json ]; then "
        "tar czf - outputs runtime-manifest.json runtime-status.json; "
        "else tar czf - outputs runtime-manifest.json; fi"
    )
    remote = vps._spopen(vps._argv(remote_command), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert remote.stdout is not None
    extract = subprocess.run(
        ["tar", "xzf", "-", "-C", str(destination)],
        stdin=remote.stdout,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    remote.stdout.close()
    _, remote_stderr = remote.communicate(timeout=60)
    if remote.returncode != 0:
        raise RuntimeError(f"remote tar failed: {remote_stderr.decode('utf-8', errors='replace').strip()}")
    if extract.returncode != 0:
        raise RuntimeError(f"local extraction failed: {extract.stderr.strip()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path)
    parser.add_argument(
        "--allow-active",
        action="store_true",
        help="Permit a point-in-time pull while the remote stage runner is still active.",
    )
    args = parser.parse_args()

    if _remote_active() and not args.allow_active:
        raise SystemExit("remote stage runner is active; retry after it exits or pass --allow-active")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = (args.destination or DEFAULT_PULL_ROOT / stamp).resolve()
    if destination.exists():
        raise SystemExit(f"destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")
    if partial.exists():
        raise SystemExit(f"partial destination already exists: {partial}")
    partial.mkdir()

    try:
        _extract_snapshot(partial)
        manifest_path = partial / "runtime-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual = manifest.get("approval", {}).get("approved_manifest_sha256")
        if actual != EXPECTED_APPROVAL_DIGEST:
            raise RuntimeError(f"approval digest mismatch: {actual!r}")
        output_files = sorted(path for path in (partial / "outputs").rglob("*") if path.is_file())
        partial.rename(destination)
    except Exception:
        shutil.rmtree(partial, ignore_errors=True)
        raise

    print(
        json.dumps(
            {
                "ok": True,
                "remote_bundle": REMOTE_BUNDLE,
                "destination": str(destination),
                "output_files": len(output_files),
                "approval_digest": actual,
                "remote_writes": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
