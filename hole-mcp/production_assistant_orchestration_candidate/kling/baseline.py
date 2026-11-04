"""Read-only binding to the immutable, previously reviewed native Kling source."""
import hashlib
import json
from pathlib import Path
from production_reel_workflow_candidate.contracts import require

ROOT=Path(__file__).resolve().parents[2]
AGREEMENT=ROOT/'production_kling_mcp_handoff_candidate/source-agreement.json'
AGREEMENT_SHA256='75230431f313120d2ce2b0c302268d805159e12407c1a093efc6b6717fe4dda7'


def check_baseline():
    require(AGREEMENT.is_file() and not AGREEMENT.is_symlink()
        and hashlib.sha256(AGREEMENT.read_bytes()).hexdigest()==AGREEMENT_SHA256,
        'unchanged_reviewed_native_kling_baseline_required')
    pins=json.loads(AGREEMENT.read_text(encoding='utf-8'))['runtime_paths']
    require(len(pins)==17,'fixed_native_kling_source_set_required')
    for name,want in pins.items():
        path=ROOT/name
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT)
            and hashlib.sha256(path.read_bytes()).hexdigest()==want,'sealed_native_kling_source_changed')
    return pins
