"""Regression & migration tests for P0B: Vertical IDs (V-1) + Legacy Clusters (C2/C5/NC9) across core/."""
from __future__ import annotations

import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

import vertical_id as VID


def test_vertical_id_helpers():
    assert VID.norm_id("V-1") == "V-1"
    assert VID.norm_id("V1") == "V-1"
    assert VID.norm_id("v-12 · Some Name") == "V-12"
    assert VID.norm_id("C5") == "C5"
    assert VID.norm_id("c2 doorstep") == "C2"
    assert VID.norm_id("NC9") == "NC9"
    assert VID.norm_id({"id": "V-1"}) == "V-1"
    assert VID.norm_id({"strategy_cluster": {"id": "V-1"}}) == "V-1"
    assert VID.norm_id("") is None
    assert VID.norm_id(None) is None

    assert VID.search_id("IG8 · V-1 · Stage A") == "V-1"
    assert VID.search_id("IG8 · C5 · Stage A V2") == "C5"
    assert VID.search_id("NC9 test") == "NC9"
    assert VID.search_id("no cluster V2 only") is None

    assert VID.parse_source_for("good creator; source_for: V-1, C5, NC9, v2") == ["V-1", "C5", "NC9", "V-2"]
    assert VID.parse_source_for("source_for: C2, C5") == ["C2", "C5"]

    app = VID.approved_verticals()
    assert "V-1" in app


def test_account_stage_cid():
    import account_stage as AS
    assert AS._cid({"strategy_cluster": {"id": "V-1"}}) == "V-1"
    assert AS._cid({"strategy_cluster": {"id": "V1"}}) == "V-1"
    assert AS._cid({"strategy_cluster": {"id": "C5"}}) == "C5"
    assert AS._cid({"strategy_cluster": {"id": "NC9"}}) == "NC9"


def test_slot_plan_cid_of():
    import slot_plan as SP
    assert SP.cid_of({"strategy_cluster": {"id": "V-1"}}) == "V-1"
    assert SP.cid_of("V1 something") == "V-1"
    assert SP.cid_of("c5 doorstep") == "C5"
    assert SP.cid_of("NC13") == "NC13"


def test_portfolio_engine_cid():
    import portfolio_engine as PE
    assert PE._cid({"strategy_cluster": {"id": "V-1"}}) == "V-1"
    assert PE._cid({"strategy_cluster": {"id": "C2"}}) == "C2"
    assert PE._cid({"strategy_cluster": {"id": "NC9"}}) == "NC9"


def test_conquer_view_and_goals_banner():
    import conquer_view as CV
    import goals_banner as GB
    # Verify both modules import cleanly and norm_id handles V-1 / C5 / NC9
    assert hasattr(CV, "money_block")
    assert hasattr(GB, "_clusters_proven")
    assert VID.norm_id("V-1") == "V-1"


def test_cluster_evidence_vertical():
    import cluster_evidence as CE
    clusters = [{"id": "V-1", "label": "Test V1"}, {"id": "C2", "label": "Doorstep"}, {"id": "NC9", "label": "NC9"}]
    assert CE._cluster_of({"strategy_cluster": {"id": "V-1"}}, clusters) == "V-1"
    assert CE._cluster_of({"strategy_cluster": {"id": "v1"}}, clusters) == "V-1"
    assert CE._cluster_of({"strategy_cluster": {"id": "c2_foo"}}, clusters) == "C2"
    assert CE._cluster_of({"strategy_cluster": {"id": "NC9"}}, clusters) == "NC9"
    props = CE.proposals()
    pids = {p["cluster_id"] for p in props}
    assert "V-1" in pids and "C2" in pids and "C5" in pids


def test_market_desire_and_supply():
    import market_desire as MD
    import market_supply as MS
    assert MD._cluster_of({"strategy_cluster": {"id": "V-1"}}) == "V-1"
    assert MD._cluster_of({"strategy_cluster": {"id": "C5"}}) == "C5"
    assert MD._cluster_of({"strategy_cluster": {"id": "NC9"}}) == "NC9"
    assert MS.cluster_id("Reel for V-1 vertical") == "V-1"
    assert MS.cluster_id("Reel for C5 vertical") == "C5"
    assert MS.cluster_id("Reel for NC9 vertical") == "NC9"


def test_reel_factory_test_name():
    import reel_factory as RF
    labels = RF._cluster_labels()
    assert "V-1" in labels
    name_v1 = RF.test_name({"strategy_cluster": {"id": "V-1"}, "ofm_stage": "stage_a", "profile_id": "ig_1"}, accts={}, clabels=labels)
    assert "V-1" in name_v1
    name_v1_from_title = RF.test_name({"name": "IG8 · V-1 · Stage A", "ofm_stage": "stage_a", "profile_id": "ig_1"}, accts={}, clabels=labels)
    assert "V-1" in name_v1_from_title
    name_c5 = RF.test_name({"strategy_cluster": {"id": "C5"}, "ofm_stage": "stage_a", "profile_id": "ig_1"}, accts={}, clabels=labels)
    assert "C5" in name_c5


def test_job_exclusions_vertical():
    import job_exclusions as JE
    assert JE.cluster_id("V-1") == "V-1"
    assert JE.cluster_id("V1") == "V-1"
    assert JE.cluster_id({"id": "V-1"}) == "V-1"
    assert JE.cluster_id("C10 · Small Gesture") == "C10"
    assert JE.cluster_id("NC9") == "NC9"


def test_producer_picks_regex():
    import producer_picks as PP
    import json
    rows = [
        ("job-1", "completed", "2026-12-03T00:00:00Z", "2026-12-03T00:00:00Z", json.dumps({"workstream": "production", "cluster": "V-1 Test"}), "{}"),
        ("job-2", "completed", "2026-12-03T00:00:00Z", "2026-12-03T00:00:00Z", json.dumps({"workstream": "production", "cluster": "C5 Test"}), "{}"),
        ("job-3", "completed", "2026-12-03T00:00:00Z", "2026-12-03T00:00:00Z", json.dumps({"workstream": "production", "cluster": "NC9 Test"}), "{}"),
    ]
    got = PP.jobs(rows)
    assert {g["job_id"] for g in got} == {"job-1", "job-2", "job-3"}


def test_format_level_vertical():
    import format_level as FL
    known = [{"id": "V-1", "label": "Test V1"}, {"id": "C5", "label": "C5"}, {"id": "NC9", "label": "NC9"}]
    assert FL.parse_answer("Another cluster — V-1", {}, known) == "V-1"
    assert FL.parse_answer("Another cluster — C5", {}, known) == "C5"
    assert FL.parse_answer("Another cluster — NC9", {}, known) == "NC9"
    row_v1 = FL._row_of("V-1", {})
    assert row_v1.get("name")


def test_wake_dispatch_and_events_and_face_gemini():
    import wake_dispatch as WD
    import wake_events as WE
    import face_gemini as FG
    assert WD._EC_RX.search("V-1-PROD-20261204-EC1")
    assert WD._EC_RX.search("C5-PROD-20261204-EC1")
    assert WD._EC_RX.search("NC9-PROD-20261204-EC1")
    assert WD._SLOT_RX.search("batch:pb-2026-12-04:ig_1:V-1:1")
    assert WD._SLOT_RX.search("batch:pb-2026-12-04:ig_1:C5:fill2")
    assert FG.REEL_ID.match("V-1-PROD-20261204-EC1-RV1")
    assert FG.REEL_ID.match("C5-PROD-20261204-EC1-RV1")
    assert FG.REEL_ID.match("NC9-PROD-20261204-EC1-RV1")
    # wake_events det_autopilot_todo cluster extraction
    from datetime import datetime, timezone
    snap = {
        "now": datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc),
        "tests": {},
        "inputs": {"bot_tasks": [
            {"id": "sources:V-1:SOURCE_RECOMMENDED", "bot": "Analyst", "code": "SOURCE_RECOMMENDED"},
            {"id": "sources:C5:SOURCE_RECOMMENDED", "bot": "Analyst", "code": "SOURCE_RECOMMENDED"},
            {"id": "sources:NC9:SOURCE_RECOMMENDED", "bot": "Analyst", "code": "SOURCE_RECOMMENDED"},
        ]},
    }
    ev = WE.det_autopilot_todo(snap)
    assert [e["cluster"] for e in ev] == ["V-1", "C5", "NC9"]


def test_sensors_watch_model_kpis_plain_names():
    import sensors_watch as SW
    import model_kpis as MK
    import plain_names as PN
    assert hasattr(SW, "run") or hasattr(SW, "_cluster_id")
    assert MK._CL.match("V-1 needs sources").group(1) == "V-1"
    assert MK._CL.match("C5 needs sources").group(1) == "C5"
    assert MK._CL.match("NC9 needs sources").group(1) == "NC9"
    nm = PN.names_from([{"cluster_id": "V-1", "label": "My Vertical"}, {"cluster_id": "C5", "label": "Legacy Five"}], {})
    assert nm["V-1"] == PN._short("My Vertical")
    assert nm["C5"] == PN._short("Legacy Five")
    assert PN.plain("Start V-1 and C5", nm) == f"Start {nm['V-1']} and {nm['C5']}"
    assert PN.reel_name("V-1-PROD-20261204-EC14", nm) == f"Reel 14 · {nm['V-1']}"
    assert PN.reel_name("C5-PROD-20261204-EC14", nm) == f"Reel 14 · {nm['C5']}"


def test_decide_view_decision_context_elle_map_line_live_system_tracker():
    import decide_view as DV
    import decision_context as DC
    import elle_map as EM
    import line_live as LL
    import system_tracker as ST
    assert DV._CL.search("Question about V-1").group(1) == "V-1"
    assert DV._CL.search("Question about C5").group(1) == "C5"
    assert DV._CL.search("Question about NC9").group(1) == "NC9"
    assert DC._NAMED.search("Need sources for V-1")
    assert DC._NAMED.search("Need sources for C5")
    assert DC._NAMED.search("Need sources for NC9")
    assert EM.CODE_RX.search("Check V-1 now")
    assert EM.CODE_RX.search("Check C5 now")
    assert LL.scrub("V-1-PROD-20261204-EC1 ready") == "ready"
    assert LL.scrub("C5-PROD-20261204-EC1 ready") == "ready"
    cx = types.SimpleNamespace(_biz={"clusters": {}})
    assert ST.ccode(cx, "V-1") == "V-1"
    assert ST.ccode(cx, "V1") == "V-1"
    assert ST.ccode(cx, "C2") == "C2"
    assert ST.ccode(cx, "NC9") == "NC9"


def test_carousel_reel_id_guard():
    import carousel_plan as CP
    import carousel_sourcing as CS
    for tok in ("V-1", "V1", "C5", "NC9"):
        assert CP.REEL_ID.match(tok), f"carousel_plan REEL_ID missed {tok}"
        assert CS.REEL_ID.match(tok), f"carousel_sourcing REEL_ID missed {tok}"
    assert not CP.REEL_ID.match("CC1")
    assert not CS.REEL_ID.match("CC1")


def test_source_for_tag_parsers():
    import source_supply as SS
    import source_allocation as SA
    import source_filter_view as SFV
    import day_planner as DP
    ws = {"creators": {"@alice": {"handle": "@alice", "notes": "great fit source_for: V-1, C5, NC9"}}}
    assert SS.assigned("V-1", {}, ws) == ["@alice"]
    assert SS.assigned("C5", {}, ws) == ["@alice"]
    assert SS.assigned("NC9", {}, ws) == ["@alice"]
    am = SA.assigned_map(ws=ws, cfg={})
    assert am["@alice"] == {"V-1", "C5", "NC9"}
    assert hasattr(SFV, "assigned_handles")
    assert hasattr(DP, "handle_health")


def test_sourcing_and_source_bank_include_v1_and_legacy():
    import sourcing as SO
    import source_bank as SB
    cl_ids = {c["id"] for c in SO.clusters()}
    assert "V-1" in cl_ids, f"V-1 missing from sourcing.clusters(): {cl_ids}"
    assert "C2" in cl_ids and "C5" in cl_ids

    SB._C["val"] = None
    cv = SB.clusters_view()
    sb_ids = {c["id"] for c in cv["clusters"]}
    assert "V-1" in sb_ids, f"V-1 missing from source_bank.clusters_view(): {sb_ids}"
    assert "C2" in sb_ids and "C5" in sb_ids


def test_split_brain_cleared():
    import cluster_bank as CB
    import stuck_watch as SW
    st = CB.load()
    assert CB.one_state_problems(st) == []
    assert SW.cluster_one_state(st) is None


if __name__ == "__main__":
    fns = [k for k in sorted(globals()) if k.startswith("test_")]
    for k in fns:
        globals()[k]()
        print(f"  PASS {k}")
    print(f"ALL {len(fns)} PASSED")
