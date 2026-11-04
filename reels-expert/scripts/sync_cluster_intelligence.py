"""Package a Reel Intelligence report for the editable VPS Strategy Cluster workspace.

The command replaces only the immutable evidence snapshot and copies referenced contact sheets.
It deliberately leaves ``state/cluster_intelligence`` untouched, preserving operator edits, custom
clusters, and attached Reels across future competitor-analysis refreshes.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEST_REPORT = ROOT / "clusters" / "report.json"
DEST_EVIDENCE = ROOT / "clusters" / "evidence"


def sync(report_path: Path, evidence_root: Path) -> dict:
    report_path = report_path.resolve()
    evidence_root = evidence_root.resolve()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    clusters = data.get("clusters") or []
    reels = data.get("reels") or []
    if not isinstance(clusters, list) or not isinstance(reels, list):
        raise ValueError("report must contain cluster and reel arrays")
    ids = [str(item.get("id") or "") for item in clusters if isinstance(item, dict)]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("cluster IDs must be present and unique")

    copied, missing = 0, []
    for reel in reels:
        if not isinstance(reel, dict):
            continue
        rel = str(reel.get("contact_sheet_rel") or "").replace("\\", "/").lstrip("/")
        if not rel:
            continue
        source = (evidence_root / rel).resolve()
        if not str(source).startswith(str(evidence_root)) or not source.is_file():
            missing.append(rel)
            continue
        destination = (DEST_EVIDENCE / rel).resolve()
        if not str(destination).startswith(str(DEST_EVIDENCE.resolve())):
            raise ValueError(f"unsafe evidence path: {rel}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists() or destination.stat().st_size != source.stat().st_size:
            shutil.copy2(source, destination)
        copied += 1

    if missing:
        preview = ", ".join(missing[:5])
        raise FileNotFoundError(f"{len(missing)} contact sheets are missing: {preview}")
    DEST_REPORT.parent.mkdir(parents=True, exist_ok=True)
    temporary = DEST_REPORT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(DEST_REPORT)
    return {
        "report": str(DEST_REPORT),
        "clusters": len(clusters),
        "reels": len(reels),
        "contact_sheets": copied,
        "operator_state_preserved": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(sync(args.report, args.evidence_root), indent=2))


if __name__ == "__main__":
    main()
