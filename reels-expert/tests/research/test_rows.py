from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research import rows, store, contracts
from core.research import contracts as contract_mod


def _analysis_block() -> dict[str, Any]:
    def field(value: str, status: str = "observed", *, evidence=None) -> dict:
        return {
            "value": value,
            "status": status,
            "confidence": "low",
            "evidence_ref_ids": evidence if evidence is not None else [],
            "note": "",
        }

    return {
        "Face archetype": field("soft feminine", status="observed", evidence=["snap"]),
        "Broad Persona": field("Testing Persona", status="inferred", evidence=["snap"]),
        "Position": field("Consistent positioning", status="observed", evidence=["snap"]),
        "Relationship role": field("Tease", status="observed", evidence=["snap"]),
        "Recurring Strategy Clusters": field("Cluster A", status="observed", evidence=["snap"]),
        "Dominant Format": field("Reel", status="observed", evidence=["snap"]),
        "Proof signals": field("Caption + frame loop", status="observed", evidence=["snap"]),
        "Market proof": field("Comments and reposts", status="observed", evidence=["snap"]),
        "Saturation": field("medium", status="inferred", evidence=["snap"]),
        "Novelty dependence": field("low", status="inferred", evidence=["snap"]),
        "Buyer compatibility": field("low friction", status="observed", evidence=["snap"]),
        "Hypothesized ICP": {
            "adult_market": "Western men",
            "language_cultural_code": "English",
            "audience_context": "IG short videos",
            "core_desire": "attention",
            "relationship_role": "initiator",
            "top_content_triggers": ["humor", "tease"],
            "profile_continuation": "follow profile",
            "paid_continuation": "PPV",
            "evidence": ["snap"],
            "confidence": "low",
            "unknowns": [],
            "status": "observed",
        },
    }


def _with_temp_store():
    tmp_root = Path(tempfile.mkdtemp(prefix="research_rows_")) / "state" / "research"
    snapshot = {
        "RESEARCH_ROOT": store.RESEARCH_ROOT,
        "SCHEMA_FILE": store.SCHEMA_FILE,
        "BATCHES_FILE": store.BATCHES_FILE,
        "EVENT_DIR": store.EVENT_DIR,
        "INDEX_DIR": store.INDEX_DIR,
        "INSPECTION_CACHE": store.INSPECTION_CACHE,
        "LATEST_ROWS_FILE": store.LATEST_ROWS_FILE,
        "CREATOR_ALIAS_FILE": store.CREATOR_ALIAS_FILE,
    }
    store.RESEARCH_ROOT = tmp_root
    store.SCHEMA_FILE = tmp_root / "schema_version.json"
    store.BATCHES_FILE = tmp_root / "batches.json"
    store.EVENT_DIR = tmp_root / "events"
    store.INDEX_DIR = tmp_root / "indexes"
    store.INSPECTION_CACHE = tmp_root / "cache"
    store.LATEST_ROWS_FILE = store.INDEX_DIR / "latest_rows.json"
    store.CREATOR_ALIAS_FILE = store.INDEX_DIR / "creator_aliases.json"
    return tmp_root, snapshot


def _restore(snapshot: dict[str, Path]) -> None:
    for key, val in snapshot.items():
        setattr(store, key, val)


def _cleanup_tmp(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)


def _new_row_payload() -> dict[str, Any]:
    creator_id = contracts.normalize_creator_id("creator_one")
    return {
        "source": {"creator_id": creator_id},
        "analysis": _analysis_block(),
        "evidence": {"supporting_reels": ["ig:ABC123"]},
    }


def run() -> None:
    tmp_root, snapshot = _with_temp_store()
    try:
        store.ensure_research_state()
        creator = contracts.normalize_creator_id("creator_one")
        row_data = _new_row_payload()

        row_id, rev_id, warnings = rows.prepare_row_revision(
            row_id=None,
            parent_revision_id=None,
            state="DRAFT",
            source=row_data["source"],
            analysis=row_data["analysis"],
            evidence=row_data["evidence"],
            change_note="seed",
            actor="codex",
        )
        assert row_id and rev_id
        assert warnings
        assert warnings[0].startswith("created new row_id")

        store.append_row_revision(
            run_id="run-1",
            request_id="req-1",
            creator_id=creator,
            status="ok",
            revision_id=rev_id,
            row_id=row_id,
            parent_revision_id=None,
            data={
                "row_id": row_id,
                "revision_id": rev_id,
                "parent_revision_id": None,
                "state": "DRAFT",
                "source": row_data["source"],
                "analysis": row_data["analysis"],
                "evidence": row_data["evidence"],
            },
            missing=[],
        )
        assert len(store.get_row_revisions(row_id=row_id)) == 1
        assert store.get_row_leaves(row_id), "expected a leaf revision"

        _, rev2, _ = rows.prepare_row_revision(
            row_id=row_id,
            parent_revision_id=rev_id,
            state="NEEDS_CORRECTION",
            source=row_data["source"],
            analysis=row_data["analysis"],
            evidence=row_data["evidence"],
            change_note="fix",
            actor="codex",
        )
        store.append_row_revision(
            run_id="run-2",
            request_id="req-2",
            creator_id=creator,
            status="ok",
            revision_id=rev2,
            row_id=row_id,
            parent_revision_id=rev_id,
            data={
                "row_id": row_id,
                "revision_id": rev2,
                "parent_revision_id": rev_id,
                "state": "NEEDS_CORRECTION",
                "source": row_data["source"],
                "analysis": row_data["analysis"],
                "evidence": row_data["evidence"],
                "change_note": "fix",
                "framework_marker": rows.framework_marker(),
            },
            missing=[],
        )

        all_rows = store.get_research_rows(
            approved_only=False,
            creator_ids=[],
            broad_personas=[],
            positions=[],
            reviewed_from=None,
            reviewed_to=None,
            include_evidence=False,
            include_history=False,
            limit=100,
        )["rows"]
        assert any(r["row_id"] == row_id for r in all_rows)

        by_creator = store.get_research_rows(
            approved_only=False,
            creator_ids=[creator],
            broad_personas=[],
            positions=[],
            reviewed_from=None,
            reviewed_to=None,
            include_evidence=False,
            include_history=False,
            limit=100,
        )["rows"]
        assert all(r["row_id"] == row_id for r in by_creator)

        by_bad_creator = store.get_research_rows(
            approved_only=False,
            creator_ids=[contracts.normalize_creator_id("@other")],
            broad_personas=[],
            positions=[],
            reviewed_from=None,
            reviewed_to=None,
            include_evidence=False,
            include_history=False,
            limit=100,
        )["rows"]
        assert len(by_bad_creator) == 0
        print("research rows test: ok")
    finally:
        _restore(snapshot)
        _cleanup_tmp(tmp_root)


def test_research_row_revision_lifecycle() -> None:
    run()


def test_approval_requires_evidence_on_inferred_fields() -> None:
    tmp_root, snapshot = _with_temp_store()
    try:
        store.ensure_research_state()
        row_data = _new_row_payload()
        broken = _analysis_block()
        # Inferred field with no evidence should be rejected when saving as APPROVED.
        broken["Position"] = {"value": "Sexual tease", "status": "inferred", "confidence": "low", "evidence_ref_ids": [], "note": ""}
        try:
            rows.prepare_row_revision(
                row_id=None,
                parent_revision_id=None,
                state="APPROVED",
                source=row_data["source"],
                analysis=broken,
                evidence=row_data["evidence"],
                change_note="seed",
                actor="codex",
            )
            assert False, "expected validation error for inferred field without evidence"
        except contract_mod.ResearchContractError as e:
            assert "evidence_ref_ids" in str(e).lower()
    finally:
        _restore(snapshot)
        _cleanup_tmp(tmp_root)


def test_approval_requires_evidence_on_every_chosen_field() -> None:
    tmp_root, snapshot = _with_temp_store()
    try:
        store.ensure_research_state()
        row_data = _new_row_payload()
        broken = _analysis_block()
        broken["Face archetype"] = {
            "value": "soft feminine", "status": "observed", "confidence": "high",
            "evidence_ref_ids": [], "note": "",
        }
        try:
            rows.prepare_row_revision(
                row_id=None, parent_revision_id=None, state="APPROVED",
                source=row_data["source"], analysis=broken, evidence=row_data["evidence"],
                change_note="seed", actor="codex",
            )
            assert False, "expected validation error for chosen field without evidence"
        except contract_mod.ResearchContractError as e:
            assert "evidence_ref_ids" in str(e).lower()
    finally:
        _restore(snapshot)
        _cleanup_tmp(tmp_root)


def test_history_filtering_with_history() -> None:
    tmp_root, snapshot = _with_temp_store()
    try:
        store.ensure_research_state()
        row_data = _new_row_payload()
        row_id, rev1, _ = rows.prepare_row_revision(
            row_id=None,
            parent_revision_id=None,
            state="DRAFT",
            source=row_data["source"],
            analysis=row_data["analysis"],
            evidence=row_data["evidence"],
            change_note="v1",
            actor="codex",
        )
        payload = {
            "row_id": row_id,
            "revision_id": rev1,
            "parent_revision_id": None,
            "state": "DRAFT",
            "source": row_data["source"],
            "analysis": row_data["analysis"],
            "evidence": row_data["evidence"],
            "change_note": "v1",
            "framework_marker": rows.framework_marker(),
        }
        store.append_row_revision(
            run_id="run-1",
            request_id="req-1",
            creator_id=row_data["source"]["creator_id"],
            status="ok",
            revision_id=rev1,
            row_id=row_id,
            parent_revision_id=None,
            data=payload,
            missing=[],
        )
        row_id2, rev2, _ = rows.prepare_row_revision(
            row_id=row_id,
            parent_revision_id=rev1,
            state="NEEDS_CORRECTION",
            source=row_data["source"],
            analysis=row_data["analysis"],
            evidence=row_data["evidence"],
            change_note="v2",
            actor="codex",
        )
        payload.update(
            {
                "revision_id": row_id2,
                "parent_revision_id": rev1,
                "state": "NEEDS_CORRECTION",
                "change_note": "v2",
            }
        )
        store.append_row_revision(
            run_id="run-2",
            request_id="req-2",
            creator_id=row_data["source"]["creator_id"],
            status="ok",
            revision_id=row_id2,
            row_id=row_id,
            parent_revision_id=rev1,
            data=payload,
            missing=[],
        )

        history_payload = store.get_research_rows(
            approved_only=False,
            creator_ids=[],
            broad_personas=[],
            positions=[],
            reviewed_from=None,
            reviewed_to=None,
            include_evidence=False,
            include_history=True,
            limit=10,
        )
        rows_for_id = [r for r in history_payload["rows"] if r["row_id"] == row_id]
        assert len(rows_for_id) == 2
        assert history_payload["count"] >= 1
    finally:
        _restore(snapshot)
        _cleanup_tmp(tmp_root)


if __name__ == "__main__":
    run()
