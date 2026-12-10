"""Tests for Workstream 1: Desire Co-Occurrence Compatibility Graph, Stacks, Coherence,
Multi-Desire Stacking, Dynamic Usable Floor, and Cockpit API Enrichment (Dec 9 2026)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import birdseye_cockpit as BC
import desire_map as DM
import models as M
import next_test as NT


def test_pairwise_compatibility_tiers_and_polarity_guard():
    # A & B: 6 shared creators out of min(6, 7) = 100.0% -> proven_stack
    # A & C: 4 shared creators out of min(7, 5) = 80.0%, shared=4 (3..4) -> thin_proof
    # A & D: 2 shared creators out of min(7, 2) = 100.0%, shared=2 (<3) -> clash_or_unproven
    # E & F: 5 shared creators out of 10 = 50.0% (35..65) -> thin_proof
    # Warm GF vs Findom/Humiliation: 6 shared creators (100%) -> hard polarity guard -> clash_or_unproven
    creator_desires = {}
    for i in range(1, 7):
        creator_desires[f"creator_{i}"] = {
            "desire_a": 5,
            "desire_b": 3,
            "adored_and_praised_girlfriend_warmth": 4,
            "other:findom_humiliation_tribute": 4,
        }
    creator_desires["creator_7"] = {"desire_a": 2}
    for i in range(1, 5):
        creator_desires[f"creator_{i}"]["desire_c"] = 2
    creator_desires["creator_c_only"] = {"desire_c": 1}
    creator_desires["creator_1"]["desire_d"] = 1
    creator_desires["creator_2"]["desire_d"] = 1

    # E and F: 10 creators each, 5 shared -> 50% overlap -> thin_proof
    for i in range(1, 6):
        creator_desires[f"ef_shared_{i}"] = {"desire_e": 2, "desire_f": 2}
    for i in range(1, 6):
        creator_desires[f"e_only_{i}"] = {"desire_e": 1}
        creator_desires[f"f_only_{i}"] = {"desire_f": 1}

    active_keys = [
        "desire_a",
        "desire_b",
        "desire_c",
        "desire_d",
        "desire_e",
        "desire_f",
        "adored_and_praised_girlfriend_warmth",
        "other:findom_humiliation_tribute",
    ]
    names = {k: k.replace("_", " ").title() for k in active_keys}
    verif = {
        "desire_a": {"own": {"has_verified_buyers": True}},
        "desire_b": {"own": {"has_verified_buyers": False}},
    }

    compat, stacks, top_creators = DM._build_compatibility_and_stacks(
        creator_desires, active_keys, names, verif
    )

    assert compat["desire_a"]["desire_b"]["tier"] == "proven_stack"
    assert compat["desire_a"]["desire_b"]["shared_creators"] == 6
    assert compat["desire_a"]["desire_b"]["overlap_pct"] == 100.0

    assert compat["desire_a"]["desire_c"]["tier"] == "thin_proof"
    assert compat["desire_a"]["desire_c"]["shared_creators"] == 4

    assert compat["desire_a"]["desire_d"]["tier"] == "clash_or_unproven"
    assert compat["desire_a"]["desire_d"]["shared_creators"] == 2

    assert compat["desire_e"]["desire_f"]["tier"] == "thin_proof"
    assert compat["desire_e"]["desire_f"]["overlap_pct"] == 50.0

    # Hard polarity guard overrides 100% / 6 shared creators
    pol = compat["adored_and_praised_girlfriend_warmth"]["other:findom_humiliation_tribute"]
    assert pol["shared_creators"] == 6
    assert pol["overlap_pct"] == 100.0
    assert pol["tier"] == "clash_or_unproven"

    # Connected component STK-1 includes desire_a, desire_b, warm GF, and findom?
    # Note: desire_a & desire_b have proven_stack edges with both warm GF and findom in this fixture,
    # so let us verify top_creator_stacks sorting & handles
    assert len(top_creators) <= 10
    assert top_creators[0]["handle"].startswith("@")
    assert all(
        top_creators[i]["total_reels"] >= top_creators[i + 1]["total_reels"]
        for i in range(len(top_creators) - 1)
    )
    assert len(stacks) >= 1
    assert stacks[0]["id"] == "STK-1"
    assert stacks[0]["has_verified_buyers"] is True
    assert all(h.startswith("@") for h in stacks[0]["top_creators"])


def test_connected_component_stacks_separate_clusters():
    creator_desires = {}
    # Cluster 1: k1, k2, k3 (6 shared creators)
    for i in range(1, 7):
        creator_desires[f"alpha_{i}"] = {"k1": 10 + i, "k2": 5, "k3": 2}
    # Cluster 2: k4, k5 (5 shared creators, disjoint from cluster 1)
    for i in range(1, 6):
        creator_desires[f"beta_{i}"] = {"k4": 4, "k5": 3}
    # Isolated: k6 (only 1 creator)
    creator_desires["solo_1"] = {"k6": 2}

    compat, stacks, top_creators = DM._build_compatibility_and_stacks(
        creator_desires,
        ["k1", "k2", "k3", "k4", "k5", "k6"],
        {"k1": "One", "k2": "Two", "k3": "Three", "k4": "Four", "k5": "Five", "k6": "Six"},
        {"k1": {"own": {"has_verified_buyers": True}}},
    )

    assert len(stacks) == 2
    assert stacks[0]["id"] == "STK-1"
    assert stacks[0]["desire_keys"] == ["k1", "k2", "k3"]
    assert stacks[0]["shared_creators_2plus"] == 6
    assert stacks[0]["shared_creators_3plus"] == 6
    assert stacks[0]["has_verified_buyers"] is True
    assert len(stacks[0]["top_creators"]) == 5

    assert stacks[1]["id"] == "STK-2"
    assert stacks[1]["desire_keys"] == ["k4", "k5"]
    assert stacks[1]["shared_creators_2plus"] == 5
    assert stacks[1]["shared_creators_3plus"] == 0
    assert stacks[1]["has_verified_buyers"] is False

    assert compat["k1"]["k4"]["tier"] == "clash_or_unproven"
    assert len(top_creators) == 10
    assert top_creators[0]["handle"] == "@alpha_6"


def test_desire_map_build_persists_0644_zero_usd(tmp_path, monkeypatch):
    monkeypatch.setattr(DM, "STATE", tmp_path)
    monkeypatch.setattr(DM, "NOW_HOOK", lambda: "2026-12-09T00:00:00Z")
    # Seed a 0600 desire_money.json with raw USD to ensure ZERO USD leaks into 0644 desire_map.json
    (tmp_path / "desire_money.json").write_text(
        json.dumps({
            "by_desire": [{
                "key": "uninhibited_sexual_candour",
                "posts": 10,
                "reach": 50000,
                "profile_visits": 1500,
                "total_credited_net_usd": 9876.54,
                "verdict": "whale_driver",
            }]
        }),
        encoding="utf-8",
    )

    labels = {}
    reels = {}
    for i in range(1, 7):
        cr = f"creator{i}"
        for idx, dk in enumerate(["uninhibited_sexual_candour", "adored_and_praised_girlfriend_warmth"]):
            code = f"C_{i}_{idx}"
            labels[code] = {"desire": dk}
            reels[code] = {"creator": cr, "views": 10000, "x": 4.0}

    monkeypatch.setattr(DM, "LABELS_HOOK", lambda: labels)
    monkeypatch.setattr(DM, "REELS_HOOK", lambda: reels)

    out = DM.build()
    dm_path = tmp_path / "desire_map.json"
    assert dm_path.is_file()
    assert (os.stat(dm_path).st_mode & 0o777) == 0o644
    raw = dm_path.read_text(encoding="utf-8")
    assert "9876.54" not in raw
    assert "total_credited_net_usd" not in raw
    assert "compatibility" in out
    assert "stacks" in out and len(out["stacks"]) == 1
    assert out["stacks"][0]["has_verified_buyers"] is True
    assert "top_creator_stacks" in out and len(out["top_creator_stacks"]) == 6


def test_check_desire_stack_coherence():
    dm = {
        "compatibility": {
            "d1": {
                "d2": {"shared_creators": 12, "overlap_pct": 85.0, "tier": "proven_stack"},
                "d3": {"shared_creators": 3, "overlap_pct": 45.0, "tier": "thin_proof"},
                "d4": {"shared_creators": 1, "overlap_pct": 10.0, "tier": "clash_or_unproven"},
            },
            "d2": {
                "d1": {"shared_creators": 12, "overlap_pct": 85.0, "tier": "proven_stack"},
                "d3": {"shared_creators": 3, "overlap_pct": 40.0, "tier": "thin_proof"},
                "d4": {"shared_creators": 0, "overlap_pct": 0.0, "tier": "clash_or_unproven"},
            },
        }
    }

    ok_single = M.check_desire_stack_coherence(["d1"], desire_map=dm)
    assert ok_single == {"status": "ok", "clashes": [], "thin": [], "proven_pairs": []}

    ok_pair = M.check_desire_stack_coherence(["d1", "d2"], desire_map=dm)
    assert ok_pair["status"] == "ok"
    assert len(ok_pair["proven_pairs"]) == 1
    assert ok_pair["thin"] == []
    assert ok_pair["clashes"] == []

    warn_thin = M.check_desire_stack_coherence(["d1", "d3"], desire_map=dm)
    assert warn_thin["status"] == "warn"
    assert len(warn_thin["thin"]) == 1
    assert warn_thin["clashes"] == []

    warn_clash = M.check_desire_stack_coherence(["d1", "d4"], desire_map=dm)
    assert warn_clash["status"] == "warn"
    assert len(warn_clash["clashes"]) == 1

    # Missing edge -> treated as clash_or_unproven
    warn_missing = M.check_desire_stack_coherence(["d1", "unknown_desire"], desire_map=dm)
    assert warn_missing["status"] == "warn"
    assert len(warn_missing["clashes"]) == 1


def _make_temp_models_env(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(M, "STATE", tmp_path)
    monkeypatch.setattr(M, "STORE", tmp_path / "models.json")
    monkeypatch.setattr(M, "LOCK", tmp_path / ".models.lock")
    if hasattr(M, "REFS"): monkeypatch.setattr(M, "REFS", tmp_path / "model_refs")
    monkeypatch.setattr(M, "_campaigns", lambda: [])
    monkeypatch.setattr(M, "_profiles", lambda: [])
    dm = {
        "desires": [
            {"key": "d_win1", "name": "Win 1", "truth_tier": "market_proven", "contrarian_pick": False, "contrarian_score": 15.0},
            {"key": "d_win2", "name": "Win 2", "truth_tier": "market_proven", "contrarian_pick": False, "contrarian_score": 14.0},
            {"key": "d_compat", "name": "Compat Next", "truth_tier": "market_proven", "contrarian_pick": True, "contrarian_score": 25.0},
            {"key": "d_clash", "name": "Clash Next", "truth_tier": "market_proven", "contrarian_pick": False, "contrarian_score": 10.0},
        ],
        "emerging": [],
        "compatibility": {
            "d_win1": {
                "d_win2": {"shared_creators": 20, "overlap_pct": 90.0, "tier": "proven_stack"},
                "d_compat": {"shared_creators": 15, "overlap_pct": 80.0, "tier": "proven_stack"},
                "d_clash": {"shared_creators": 1, "overlap_pct": 10.0, "tier": "clash_or_unproven"},
            },
            "d_win2": {
                "d_win1": {"shared_creators": 20, "overlap_pct": 90.0, "tier": "proven_stack"},
                "d_compat": {"shared_creators": 12, "overlap_pct": 75.0, "tier": "proven_stack"},
                "d_clash": {"shared_creators": 1, "overlap_pct": 10.0, "tier": "clash_or_unproven"},
            },
            "d_compat": {
                "d_win1": {"shared_creators": 15, "overlap_pct": 80.0, "tier": "proven_stack"},
                "d_win2": {"shared_creators": 12, "overlap_pct": 75.0, "tier": "proven_stack"},
            },
            "d_clash": {
                "d_win1": {"shared_creators": 1, "overlap_pct": 10.0, "tier": "clash_or_unproven"},
                "d_win2": {"shared_creators": 1, "overlap_pct": 10.0, "tier": "clash_or_unproven"},
            },
        },
        "stacks": [{
            "id": "STK-1",
            "label": "Win 1 + Win 2 + Compat Next",
            "desire_keys": ["d_win1", "d_win2", "d_compat"],
            "desire_names": ["Win 1", "Win 2", "Compat Next"],
            "shared_creators_2plus": 20,
            "shared_creators_3plus": 12,
            "has_verified_buyers": False,
            "top_creators": ["@top1"],
        }],
        "top_creator_stacks": [{
            "handle": "@top1",
            "total_reels": 40,
            "desire_count": 3,
            "desires": [{"key": "d_win1", "name": "Win 1", "count": 20}],
        }],
    }
    (tmp_path / "desire_map.json").write_text(json.dumps(dm), encoding="utf-8")
    (tmp_path / "models.json").write_text(
        json.dumps({
            "models": {
                "M2": {"id": "M2", "name": "DraftModel", "status": "draft", "workshop": {}},
            }
        }),
        encoding="utf-8",
    )
    return dm


def test_multi_desire_winning_stacking_and_compatible_next_desires(tmp_path, monkeypatch):
    dm = _make_temp_models_env(tmp_path, monkeypatch)
    M.set_starting_desires("M2", ["d_win1", "d_win2"], "Vincent")

    bank_rows = {
        "V-1": {"have": {"usable": 40, "creators": 15}, "weeks": {"2026-W49": 8}},
        "V-2": {"have": {"usable": 35, "creators": 12}, "weeks": {"2026-W49": 6}},
        "V-3": {"have": {"usable": 25, "creators": 10}, "weeks": {"2026-W49": 5}},
        "V-4": {"have": {"usable": 22, "creators": 8}, "weeks": {"2026-W49": 4}},
        "V-5": {"have": {"usable": 16, "creators": 9}, "weeks": {"2026-W49": 4}},  # below dynamic floor 18
    }
    st = {"verticals": list(bank_rows), "clusters": bank_rows, "catalog_bank": bank_rows, "joins": {}}
    vmeta = {
        "V-1": {"desire": "d_win1", "format": "talking"},
        "V-2": {"desire": "d_win2", "format": "talking"},
        "V-3": {"desire": "d_compat", "format": "skit"},
        "V-4": {"desire": "d_clash", "format": "skit"},
        "V-5": {"desire": "d_win1", "format": "pov_clip"},  # distinct format, but usable=16 < 18
    }
    rows = [{"cluster_id": k} for k in vmeta]
    accounts = [{"profile_id": "acc_m2", "model": "M2"}]
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)

    # Case A: Only 1 passing vertical (V-1 in d_win1), V-2 failed, V-5 is below dynamic floor 18 ->
    # no round2_eligible exists AND passing_verticals_count == 1 (<2) -> compatible_next_desires suggests d_compat (NOT d_clash)!
    tests_one_win = [
        {"id": "T-1", "profile_id": "acc_m2", "strategy_cluster": {"id": "V-1"},
         "qualification_read": {"us_pct": 35.0, "pvr": 3.0, "decision": {"value": "PASS"}}},
        {"id": "T-2", "profile_id": "acc_m2", "strategy_cluster": {"id": "V-2"}, "failed": True},
    ]
    with mock.patch("verticals.is_vertical", lambda cid, _st=None: cid in vmeta),          mock.patch("cluster_bank.gate_cfg", lambda: {"usable": 18, "creators": 5}):
        rs_a = NT.desire_round_state("M2", tests=tests_one_win, st=st, accounts=accounts, desire_map=dm, vmeta=vmeta, failed=set(), now=now)
        assert rs_a["winning_desires"] == ["d_win1"]
        assert rs_a["passing_verticals_count"] == 1
        assert rs_a["per_desire"]["d_win1"]["round2_eligible"] == []  # V-5 blocked by dynamic floor 18
        cnext_keys = [c["key"] for c in rs_a["compatible_next_desires"]]
        assert cnext_keys == ["d_compat"]  # d_clash excluded

        ord_a = NT.usable_order(rows, "M2", tests=tests_one_win, st=st, now=now, failed=set(), accounts=accounts, desire_map=dm, vmeta=vmeta)
        by_id_a = {r["cluster_id"]: r for r in ord_a}
        assert "V-5" not in by_id_a  # skipped under dynamic floor 18
        assert by_id_a["V-3"]["round_tier"] == 2
        assert by_id_a["V-3"]["is_compatible_next_desire"] is True
        assert by_id_a["V-4"]["round_tier"] == 3  # clash desire stays Open Exploration

        # Case B: BOTH d_win1 (V-1) and d_win2 (V-2) pass Round 1 -> BOTH kept in winning_desires,
        # passing_verticals_count == 2 -> compatible_next_desires is empty (no need to expand yet)!
        tests_two_wins = [
            {"id": "T-1", "profile_id": "acc_m2", "strategy_cluster": {"id": "V-1"},
             "qualification_read": {"us_pct": 35.0, "pvr": 3.0, "decision": {"value": "PASS"}}},
            {"id": "T-2", "profile_id": "acc_m2", "strategy_cluster": {"id": "V-2"},
             "qualification_read": {"us_pct": 33.0, "pvr": 2.9, "decision": {"value": "PASS"}}},
        ]
        rs_b = NT.desire_round_state("M2", tests=tests_two_wins, st=st, accounts=accounts, desire_map=dm, vmeta=vmeta, failed=set(), now=now)
        assert rs_b["winning_desires"] == ["d_win1", "d_win2"]
        assert rs_b["passing_verticals_count"] == 2
        assert rs_b["compatible_next_desires"] == []


def test_cockpit_compatibility_stacks_and_stagea_dynamic_need():
    # Non-CEO blocked from studio state (403)
    res_elle, code_elle = BC.api_studio_state({"model": ["M2"]}, "Elle")
    assert code_elle == 403
    assert res_elle.get("ok") is False

    # CEO gets compatibility, stacks, top_creator_stacks, stack_coherence in studio state
    st_res, st_code = BC.api_studio_state({"model": ["M2"]}, "Vincent")
    assert st_code == 200
    assert isinstance(st_res.get("compatibility"), dict)
    assert isinstance(st_res.get("stacks"), list) and len(st_res["stacks"]) >= 1
    assert isinstance(st_res.get("top_creator_stacks"), list) and len(st_res["top_creator_stacks"]) >= 1
    assert isinstance(st_res.get("stack_coherence"), dict)
    assert st_res["stack_coherence"]["status"] in ("ok", "warn")

    # Non-CEO blocked from api_birdseye_full (403)
    full_elle, full_elle_code = BC.api_birdseye_full({"model": ["M2"], "refresh": ["1"]}, "Elle")
    assert full_elle_code == 403

    # CEO api_birdseye_full gets compatibility/stacks/top_creator_stacks/stack_coherence
    full_ceo, full_ceo_code = BC.api_birdseye_full({"model": ["M2"], "refresh": ["1"]}, "Vincent")
    assert full_ceo_code == 200
    db_ceo = full_ceo.get("desire_board") or {}
    assert isinstance(db_ceo.get("compatibility"), dict)
    assert isinstance(db_ceo.get("stacks"), list) and len(db_ceo["stacks"]) >= 1
    assert isinstance(db_ceo.get("top_creator_stacks"), list)
    assert isinstance(db_ceo.get("stack_coherence"), dict)

    # Non-CEO _build_desire_board gets compatibility/stacks/coherence with ZERO ceo_money / raw USD
    db_elle = BC._build_desire_board("M2", "Elle")
    assert isinstance(db_elle.get("compatibility"), dict)
    assert isinstance(db_elle.get("stacks"), list) and len(db_elle["stacks"]) >= 1
    assert isinstance(db_elle.get("top_creator_stacks"), list)
    assert isinstance(db_elle.get("stack_coherence"), dict)
    for drow in db_elle.get("desires") or []:
        assert "ceo_money" not in drow
        assert "total_credited_net_usd" not in drow

    # api_stagea_visual aligns `need` dynamically to cluster_bank.gate_cfg()["usable"]
    with mock.patch("cluster_bank.gate_cfg", lambda: {"usable": 18, "creators": 5}):
        sa_res, sa_code = BC.api_stagea_visual({"model": ["M2"], "fresh": ["1"]}, "Vincent")
        assert sa_code == 200
        verts = sa_res.get("verticals") or []
        assert len(verts) >= 1
        assert all(v["need"] == 18 for v in verts)
