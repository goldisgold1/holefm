"""Deploy the editable Cluster Intelligence UI without touching VPS-owned state.

The default deployment contains only the application files and immutable evidence
snapshot. Pass ``--include-media`` after the local cache job finishes to add only
the MP4s and reference frames whose content IDs occur in ``clusters/report.json``.
"""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import vps


CODE_PATHS = (
    # Deploy the complete application code so dashboard changes cannot land with
    # stale supporting modules. Runtime data remains outside these paths in state/.
    Path("core"),
    Path("dashboard"),
    Path("clusters"),
    Path("whiteboard/dist"),
    Path("scripts/sync_cluster_intelligence.py"),
    Path("scripts/cache_cluster_reels.py"),
    Path("scripts/audit_cluster_media.py"),
    Path("scripts/deploy_cluster_intelligence.py"),
    Path("tests/test_cluster_intelligence.py"),
)


def _report_codes() -> set[str]:
    report = json.loads((ROOT / "clusters" / "report.json").read_text(encoding="utf-8"))
    return {
        str(reel["content_id"]).split(":", 1)[-1]
        for reel in report.get("reels", [])
        if reel.get("content_id")
    }


def _media_paths() -> list[Path]:
    codes = _report_codes()
    selected: list[Path] = []
    competitors = ROOT / "competitors"
    if not competitors.exists():
        return selected
    for path in competitors.rglob("*"):
        if not path.is_file():
            continue
        name = path.name
        if any(name == f"{code}{path.suffix}" or name.startswith(f"{code}_") for code in codes):
            selected.append(path.relative_to(ROOT))
    return selected


def _add_path(archive: tarfile.TarFile, relative: Path) -> int:
    source = ROOT / relative
    if not source.exists():
        raise FileNotFoundError(source)
    archive.add(source, arcname=relative.as_posix(), recursive=True)
    if source.is_file():
        return 1
    return sum(1 for item in source.rglob("*") if item.is_file())


def deploy(*, include_media: bool, restart: bool) -> dict:
    config = vps.cfg()
    remote_dir = str(config.get("remote_dir") or "/home/admin/reels-expert")
    key = vps.key_path()
    if not key:
        raise RuntimeError("VPS SSH key is unavailable")
    vps._secure_key(key)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = f"recovery/cluster-intelligence-{stamp}.tar.gz"
    quoted_root = shlex.quote(remote_dir)
    quoted_backup = shlex.quote(f"{remote_dir}/{backup}")
    old_files = " ".join(shlex.quote(path.as_posix()) for path in CODE_PATHS)
    backup_cmd = (
        f"set -eu; mkdir -p {quoted_root}/recovery; "
        f"tar --ignore-failed-read -czf {quoted_backup} -C {quoted_root} {old_files} 2>/dev/null || true"
    )
    backup_result = vps.run(backup_cmd, timeout=180)
    if backup_result.returncode != 0:
        raise RuntimeError(backup_result.stderr.strip() or "VPS backup failed")

    paths = list(CODE_PATHS)
    media = _media_paths() if include_media else []
    paths.extend(media)
    with tempfile.TemporaryDirectory(prefix="cluster-intelligence-") as tmp:
        archive_path = Path(tmp) / "cluster-intelligence.tar.gz"
        file_count = 0
        with tarfile.open(archive_path, "w:gz") as archive:
            for relative in paths:
                file_count += _add_path(archive, relative)

        host = f"{config.get('user', 'root')}@{config['host']}"
        remote_archive = f"/tmp/cluster-intelligence-{stamp}.tar.gz"
        scp = subprocess.run(
            [
                "scp", "-i", str(key), "-o", "StrictHostKeyChecking=accept-new",
                str(archive_path), f"{host}:{remote_archive}",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
        )
        if scp.returncode != 0:
            raise RuntimeError(scp.stderr.strip() or "VPS upload failed")

        remote_cmd = (
            f"set -eu; mkdir -p {quoted_root}; "
            f"tar xzf {shlex.quote(remote_archive)} -C {quoted_root}; "
            f"rm -f {shlex.quote(remote_archive)}"
        )
        if restart:
            remote_cmd += "; systemctl restart reels-dash; systemctl is-active reels-dash"
        extract = vps.run(remote_cmd, timeout=300)
        if extract.returncode != 0:
            raise RuntimeError(extract.stderr.strip() or "VPS extraction failed")

    return {
        "backup": f"{remote_dir}/{backup}",
        "files_packaged": file_count,
        "media_files_packaged": len(media),
        "service_restarted": restart,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-media", action="store_true")
    parser.add_argument("--no-restart", action="store_true")
    args = parser.parse_args()
    print(json.dumps(deploy(include_media=args.include_media, restart=not args.no_restart), indent=2))


if __name__ == "__main__":
    main()
