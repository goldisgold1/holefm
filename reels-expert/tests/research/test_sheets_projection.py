from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research import sheets_projection, store


def test_projection_has_field_level_evidence_and_reel_coverage() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="research_sheet_"))
    old_outbox = sheets_projection.OUTBOX_DIR
    try:
        sheets_projection.OUTBOX_DIR = tmp / "outbox"
        analysis = {}
        for field in sheets_projection.CANONICAL_FIELDS[:-1]:
            analysis[field] = {
                "value": f"value for {field}", "status": "inferred", "confidence": "medium",
                "evidence_ref_ids": ["ig:ABC123"], "note": "Repeated in several sampled Reels.",
            }
        analysis["Hypothesized ICP"] = {
            "adult_market": "Adult men", "core_desire": "desired attention",
            "relationship_role": "initiator", "top_content_triggers": ["humor"],
            "evidence": ["ig:ABC123"], "confidence": "low", "unknowns": ["buyer status"],
        }
        data = {
            "row_id": "row_1", "revision_id": "rev_1", "state": "DRAFT",
            "source": {"creator_id": "ig-handle:creator_one", "content_ids": ["ig:ABC123"]},
            "analysis": analysis, "evidence": {"supporting_reels": ["ig:ABC123"]},
        }
        projection, path = sheets_projection.enqueue_projection(data)
        assert (tmp / "outbox" / "rev_1.json").exists()
        assert path.endswith("rev_1.json")
        assert list(projection["tabs"])[0] == "Competitor Review"
        assert projection["tabs"]["Competitor Review"][0]["Creator"] == "@creator_one"
        assert len(projection["tabs"]["Field Evidence"]) == 12
        assert projection["tabs"]["Field Evidence"][0]["Why"] == "Repeated in several sampled Reels."
        assert projection["tabs"]["Analyzed Reels"][0]["Content ID"] == "ig:ABC123"
    finally:
        sheets_projection.OUTBOX_DIR = old_outbox
        shutil.rmtree(tmp, ignore_errors=True)
