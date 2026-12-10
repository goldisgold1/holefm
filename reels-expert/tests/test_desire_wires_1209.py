"""Tests for 4-Wire End-to-End Desire & Stimulus Swarm (Wires #1, #2, #3)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import birdseye_cockpit as BC
import models as M
import next_test as NT


USD_FORBIDDEN_KEYS = {
    "ceo_money",
    "net_usd",
    "traced_net_usd",
    "guess_net_usd",
    "total_credited_net_usd",
    "net_per_1m_views",
    "whales_200_plus",
}


def _walk_keys(obj) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(str(k))
            found |= _walk_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            found |= _walk_keys(item)
    return found


def _make_temp_models_env(tmp_path: Path, monkeypatch):
    sdir = tmp_path / "state"
    sdir.mkdir(parents=True, exist_ok=True)
    dm = {
        "desires": [
            {
                "key": "uninhibited_sexual_candour",
                "name": "Dirty talk with zero judgment",
                "sells": "Dirty talk without judgment",
                "reels": 500,
                "creators": 40,
                "contrarian_score": 7.2,
                "contrarian_pick": False,
                "truth_tier": "market_proven",
                "verification": {"own": {"has_verified_buyers": False}},
            },
            {
                "key": "chosen_by_a_woman_who_makes_the_first_move",
                "name": "A hot girl chases him first",
                "sells": "She initiates first",
                "reels": 300,
                "creators": 25,
                "contrarian_score": 8.5,
                "contrarian_pick": True,
                "truth_tier": "verified_real_buyer_desire",
                "verification": {"own": {"has_verified_buyers": True}},
            },
            {
                "key": "adored_and_praised_girlfriend_warmth",
                "name": "Girlfriend warmth when he's lonely",
                "sells": "Cozy affection",
                "reels": 200,
                "creators": 18,
                "contrarian_score": 6.1,
                "contrarian_pick": False,
                "truth_tier": "market_proven",
                "verification": {"own": {"has_verified_buyers": False}},
            },
            {
                "key": "weak_desire_key",
                "name": "Weak empty reach",
                "sells": "Weak",
                "reels": 50,
                "creators": 5,
                "contrarian_score": 1.0,
                "contrarian_pick": False,
                "truth_tier": "empty_reach_or_weak",
                "verification": {"own": {"has_verified_buyers": False}},
            },
        ],
        "emerging": [
            {"key": "other:new_spark", "name": "New spark", "reels": 5, "creators": 3, "truth_tier": "emerging"},
            {"key": "other:tiny_noise", "name": "Tiny noise", "reels": 1, "creators": 1, "truth_tier": "emerging"},
        ],
    }
    (sdir / "desire_map.json").write_text(json.dumps(dm), encoding="utf-8")
    (sdir / "desire_money.json").write_text(
        json.dumps({
            "owner_only": True,
            "by_desire": [
                {
                    "key": "chosen_by_a_woman_who_makes_the_first_move",
                    "total_credited_net_usd": 1234.56,
                    "traced_net_usd": 900.0,
                    "guess_net_usd": 334.56,
                    "whales_200_plus": 3,
                    "net_per_1m_views": 420.0,
                    "verdict": "buyer_driver",
                }
            ],
        }),
        encoding="utf-8",
    )
    models_doc = {
        "v": 1,
        "models": {
            "M1": {
                "id": "M1",
                "name": "Scarlett",
                "status": "live",
                "offer_source": "business_state",
                "refs": {"face_close": "locked_face.jpg", "identity": "locked_body.jpg"},
                "workshop": {
                    "persona_versions": [{"n": 1, "locked": ["face", "build", "chest"]}],
                },
            },
            "M2": {
                "id": "M2",
                "name": "Vivian",
                "status": "draft",
                "offer_source": "own",
                "refs": {},
                "workshop": {
                    "desire": {"key": "uninhibited_sexual_candour", "label": "Dirty talk with zero judgment"},
                },
            },
        },
        "accounts": {"acc_m2_1": {"model": "M2", "role": "tester"}},
        "default": "M1",
        "log": [],
    }
    (sdir / "models.json").write_text(json.dumps(models_doc), encoding="utf-8")
    monkeypatch.setattr(M, "STATE", sdir)
    monkeypatch.setattr(M, "STORE", sdir / "models.json")
    monkeypatch.setattr(M, "LOCK", sdir / ".models.lock")
    return sdir, dm


def test_starting_desires_read_write_and_m1_lock_safety(tmp_path, monkeypatch):
    _make_temp_models_env(tmp_path, monkeypatch)

    # Fallback to workshop.desire.key when starting_desires is not yet set
    assert M.starting_desires("M2") == ["uninhibited_sexual_candour"]
    assert M.starting_desires("M1") == []
    assert M.starting_desires("M99") == []

    # Validation checks
    with pytest.raises(PermissionError):
        M.set_starting_desires("M2", ["uninhibited_sexual_candour"], "grok")
    with pytest.raises(ValueError):
        M.set_starting_desires("M2", [], "Vincent")
    with pytest.raises(ValueError):
        M.set_starting_desires(
            "M2",
            [
                "uninhibited_sexual_candour",
                "chosen_by_a_woman_who_makes_the_first_move",
                "adored_and_praised_girlfriend_warmth",
                "weak_desire_key",
            ],
            "Vincent",
        )
    with pytest.raises(ValueError):
        M.set_starting_desires("M2", ["nonexistent_desire_xyz"], "Vincent")

    # Deduplication + alias resolution (playful_double_meaning_tease -> uninhibited_sexual_candour)
    saved = M.set_starting_desires(
        "M2",
        [
            "playful_double_meaning_tease",
            "uninhibited_sexual_candour",
            "chosen_by_a_woman_who_makes_the_first_move",
        ],
        "Vincent",
    )
    assert saved == ["uninhibited_sexual_candour", "chosen_by_a_woman_who_makes_the_first_move"]
    assert M.starting_desires("M2") == saved

    # M1 lock safety: setting starting_desires on M1 must NEVER touch refs or locked persona_versions
    m1_before = M.get("M1")
    M.set_starting_desires("M1", ["chosen_by_a_woman_who_makes_the_first_move"], "Vincent")
    m1_after = M.get("M1")
    assert m1_after["refs"] == m1_before["refs"]
    assert m1_after["offer_source"] == m1_before["offer_source"]
    assert m1_after["workshop"]["persona_versions"] == m1_before["workshop"]["persona_versions"]
    assert M.starting_desires("M1") == ["chosen_by_a_woman_who_makes_the_first_move"]


def test_live_m2_seeded_and_m1_untouched():
    assert M.starting_desires("M2") == [
        "uninhibited_sexual_candour",
        "chosen_by_a_woman_who_makes_the_first_move",
        "adored_and_praised_girlfriend_warmth",
    ]
    m1 = M.get("M1")
    assert m1["offer_source"] == "business_state"
    assert m1["status"] == "live"


def _synthetic_bank_state():
    return {
        "verticals": ["V-1", "V-2", "V-3", "V-4", "V-5", "V-6"],
        "clusters": {
            "V-1": {"have": {"usable": 40, "creators": 20}, "weeks": {"2026-W49": 5}},
            "V-2": {"have": {"usable": 30, "creators": 15}, "weeks": {"2026-W49": 4}},
            "V-3": {"have": {"usable": 25, "creators": 12}, "weeks": {"2026-W49": 3}},
            "V-4": {"have": {"usable": 35, "creators": 18}, "weeks": {"2026-W49": 2}},
            "V-5": {"have": {"usable": 28, "creators": 10}, "weeks": {"2026-W49": 1}},
            "V-6": {"have": {"usable": 50, "creators": 22}, "weeks": {"2026-W49": 6}},
        },
        "catalog_bank": {
            "V-1": {"have": {"usable": 40, "creators": 20}, "weeks": {"2026-W49": 5}},
            "V-2": {"have": {"usable": 30, "creators": 15}, "weeks": {"2026-W49": 4}},
            "V-3": {"have": {"usable": 25, "creators": 12}, "weeks": {"2026-W49": 3}},
            "V-4": {"have": {"usable": 35, "creators": 18}, "weeks": {"2026-W49": 2}},
            "V-5": {"have": {"usable": 28, "creators": 10}, "weeks": {"2026-W49": 1}},
            "V-6": {"have": {"usable": 50, "creators": 22}, "weeks": {"2026-W49": 6}},
        },
    }


def test_desire_round_state_and_usable_order_rounds(tmp_path, monkeypatch):
    _, dm = _make_temp_models_env(tmp_path, monkeypatch)
    M.set_starting_desires(
        "M2",
        [
            "uninhibited_sexual_candour",
            "chosen_by_a_woman_who_makes_the_first_move",
            "weak_desire_key",
        ],
        "Vincent",
    )
    st = _synthetic_bank_state()
    vmeta = {
        "V-1": {"desire": "uninhibited_sexual_candour", "format": "talking"},
        "V-2": {"desire": "uninhibited_sexual_candour", "format": "skit"},
        "V-3": {"desire": "uninhibited_sexual_candour", "format": "pov_clip"},
        "V-4": {"desire": "chosen_by_a_woman_who_makes_the_first_move", "format": "talking"},
        "V-5": {"desire": "weak_desire_key", "format": "talking"},
        "V-6": {"desire": "adored_and_praised_girlfriend_warmth", "format": "talking"},
    }
    rows = [{"cluster_id": k} for k in vmeta]
    accounts = [{"profile_id": "acc_m2_1", "model": "M2"}]
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)

    with mock.patch("verticals.is_vertical", lambda cid, _st=None: cid in vmeta), \
         mock.patch("cluster_bank.gate_cfg", lambda: {"usable": 14}):
        # Graceful empty for model=None or model without starting_desires
        assert NT.desire_round_state(None)["has_starting_desires"] is False
        assert NT.desire_round_state("M1")["has_starting_desires"] is False

        # Round 1: V-1 (rank 1 of desire 1) and V-4 (rank 1 of desire 2) are Tier 1;
        # V-5 (weak_desire_key -> empty_reach_or_weak) is Tier 4 deprioritized!
        rs1 = NT.desire_round_state("M2", tests=[], st=st, accounts=accounts, desire_map=dm, vmeta=vmeta, failed=set(), now=now)
        assert rs1["has_starting_desires"] is True
        assert rs1["current_round"] == 1
        assert rs1["per_desire"]["uninhibited_sexual_candour"]["status"] == "round1_pending"
        assert rs1["per_desire"]["weak_desire_key"]["status"] == "round1_failed"

        ord1 = NT.usable_order(rows, "M2", tests=[], st=st, now=now, failed=set(), accounts=accounts, desire_map=dm, vmeta=vmeta)
        by_id1 = {r["cluster_id"]: r for r in ord1}
        assert [r["cluster_id"] for r in ord1[:2]] == ["V-1", "V-4"]
        assert by_id1["V-1"]["round_tier"] == 1
        assert by_id1["V-4"]["round_tier"] == 1
        assert by_id1["V-2"]["round_tier"] == 3  # Format #2 waits for Round 1 pass
        assert by_id1["V-5"]["round_tier"] == 4  # Deprioritized weak desire
        assert ord1[-1]["cluster_id"] == "V-5"

        # Round 1 -> Round 2: V-1 passes via US>=30 & PVR>=2.5, V-4 is running (not pending)
        tests_r2 = [
            {
                "id": "T-1",
                "profile_id": "acc_m2_1",
                "strategy_cluster": {"id": "V-1"},
                "qualification_read": {"us_pct": 34.0, "pvr": 3.1, "decision": {"value": "PASS"}},
            },
            {
                "id": "T-2",
                "profile_id": "acc_m2_1",
                "strategy_cluster": {"id": "V-4"},
                "ofm_stage": "stage_a",
            },
        ]
        rs2 = NT.desire_round_state("M2", tests=tests_r2, st=st, accounts=accounts, desire_map=dm, vmeta=vmeta, failed=set(), now=now)
        assert rs2["current_round"] == 2
        assert rs2["per_desire"]["uninhibited_sexual_candour"]["round1_passed"] is True
        assert rs2["per_desire"]["chosen_by_a_woman_who_makes_the_first_move"]["round1_running"] is True

        ord2 = NT.usable_order(rows, "M2", tests=tests_r2, st=st, now=now, failed=set(), accounts=accounts, desire_map=dm, vmeta=vmeta)
        by_id2 = {r["cluster_id"]: r for r in ord2}
        # V-4 (running Round 1) is Tier 1, V-2 & V-3 (Formats #2-#3 of passed desire) are Tier 2!
        assert by_id2["V-4"]["round_tier"] == 1
        assert by_id2["V-2"]["round_tier"] == 2
        assert by_id2["V-3"]["round_tier"] == 2
        assert by_id2["V-2"]["format_rank_in_desire"] == 2
        assert by_id2["V-3"]["format_rank_in_desire"] == 3
        assert by_id2["V-6"]["round_tier"] == 3
        assert by_id2["V-5"]["round_tier"] == 4


def test_usable_order_backward_compatible_without_starting_desires(tmp_path, monkeypatch):
    _, dm = _make_temp_models_env(tmp_path, monkeypatch)
    st = _synthetic_bank_state()
    vmeta = {
        "V-1": {"desire": "uninhibited_sexual_candour"},
        "V-4": {"desire": "chosen_by_a_woman_who_makes_the_first_move"},
    }
    rows = [{"cluster_id": "V-1"}, {"cluster_id": "V-4"}]
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)

    with mock.patch("verticals.is_vertical", lambda cid, _st=None: cid in vmeta), \
         mock.patch("cluster_bank.gate_cfg", lambda: {"usable": 14}):
        # M1 has no starting_desires -> legacy sort puts contrarian_pick=True (V-4) before V-1 despite lower usable
        out = NT.usable_order(rows, "M1", tests=[], st=st, now=now, failed=set(), accounts=[], desire_map=dm, vmeta=vmeta)
        assert [r["cluster_id"] for r in out] == ["V-4", "V-1"]
        assert "round_tier" not in out[0]


def test_cockpit_desire_endpoints_and_ceo_only_usd_guard(tmp_path, monkeypatch):
    sdir, _ = _make_temp_models_env(tmp_path, monkeypatch)
    monkeypatch.setattr(BC, "STATE", sdir)

    # 1. Direct _build_desire_board CEO vs non-CEO guard
    ceo_board = BC._build_desire_board("M2", "Vincent")
    elle_board = BC._build_desire_board("M2", "Elle")
    anon_board = BC._build_desire_board("M2", None)

    assert any(d.get("ceo_money") is not None for d in ceo_board["desires"])
    assert (_walk_keys(elle_board) & USD_FORBIDDEN_KEYS) == set()
    assert (_walk_keys(anon_board) & USD_FORBIDDEN_KEYS) == set()

    # 2. Non-CEO 403 checks on all endpoints
    for fn, arg in (
        (BC.api_studio_state, {"model": ["M2"]}),
        (BC.api_studio_save, {"model": "M2", "slot": "desires", "starting_desires": ["uninhibited_sexual_candour"]}),
        (BC.api_stagea_visual, {"model": ["M2"], "fresh": ["1"]}),
        (BC.api_birdseye_full, {"model": ["M2"], "refresh": ["1"]}),
    ):
        res_e, code_e = fn(arg, "Elle")
        res_n, code_n = fn(arg, None)
        assert code_e == 403 and res_e["ok"] is False
        assert code_n == 403 and res_n["ok"] is False

    # 3. Studio state & studio save (slot="desires") + POST /api/birdseye/v2/studio/desires
    st_res, st_code = BC.api_studio_state({"model": ["M2"]}, "Vincent")
    assert st_code == 200
    assert st_res["starting_desires"] == ["uninhibited_sexual_candour"]
    assert len(st_res["models"]) == 2
    # emerging count >= 3 included, count < 3 excluded
    opt_keys = {o["key"] for o in st_res["desire_options"]}
    assert "other:new_spark" in opt_keys
    assert "other:tiny_noise" not in opt_keys

    BC._STAGEA_MEMO["M2"] = (9999999999.0, {"stale": True}, 60.0)
    BC._BIRDSEYE_FULL_MEMO["M2"] = (9999999999.0, {"stale": True})
    sv_res, sv_code = BC.api_post(
        "/api/birdseye/v2/studio/desires",
        {"model": "M2", "starting_desires": ["chosen_by_a_woman_who_makes_the_first_move", "adored_and_praised_girlfriend_warmth"]},
        "Vincent",
    )
    assert sv_code == 200 and sv_res["ok"] is True
    assert sv_res["starting_desires"] == [
        "chosen_by_a_woman_who_makes_the_first_move",
        "adored_and_praised_girlfriend_warmth",
    ]
    assert "M2" not in BC._STAGEA_MEMO
    assert "M2" not in BC._BIRDSEYE_FULL_MEMO

    # Invalid desires list returns 400
    bad_res, bad_code = BC.api_studio_save({"model": "M2", "slot": "desires", "starting_desires": ["nope"]}, "Vincent")
    assert bad_code == 400 and bad_res["ok"] is False


def test_round2_rejects_duplicate_format_and_lt5_creators(tmp_path, monkeypatch):
    _, dm = _make_temp_models_env(tmp_path, monkeypatch)
    M.set_starting_desires("M2", ["uninhibited_sexual_candour"], "Vincent")
    bank_rows = {
        "V-1": {"have": {"usable": 80, "creators": 20}, "weeks": {"2026-W49": 10}},
        "V-2": {"have": {"usable": 40, "creators": 12}, "weeks": {"2026-W49": 8}},  # duplicate format 'talking'
        "V-3": {"have": {"usable": 30, "creators": 4}, "weeks": {"2026-W49": 6}},   # distinct format 'skit' but <5 creators
        "V-4": {"have": {"usable": 25, "creators": 8}, "weeks": {"2026-W49": 5}},   # distinct format 'skit' and >=5 creators -> PASS
    }
    st = {
        "verticals": ["V-1", "V-2", "V-3", "V-4"],
        "clusters": bank_rows,
        "catalog_bank": bank_rows,
        "joins": {},
    }
    vmeta = {
        "V-1": {"desire": "uninhibited_sexual_candour", "format": "talking"},
        "V-2": {"desire": "uninhibited_sexual_candour", "format": "talking"},
        "V-3": {"desire": "uninhibited_sexual_candour", "format": "skit"},
        "V-4": {"desire": "uninhibited_sexual_candour", "format": "skit"},
    }
    rows = [{"cluster_id": k} for k in vmeta]
    accounts = [{"profile_id": "acc_m2_1", "model": "M2"}]
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    tests_r2 = [
        {
            "id": "T-1",
            "profile_id": "acc_m2_1",
            "strategy_cluster": {"id": "V-1"},
            "qualification_read": {"us_pct": 35.0, "pvr": 3.2, "decision": {"value": "PASS"}},
        }
    ]
    with mock.patch("verticals.is_vertical", lambda cid, _st=None: cid in vmeta),          mock.patch("cluster_bank.gate_cfg", lambda: {"usable": 14}):
        rs = NT.desire_round_state("M2", tests=tests_r2, st=st, accounts=accounts, desire_map=dm, vmeta=vmeta, failed=set(), now=now)
        pinfo = rs["per_desire"]["uninhibited_sexual_candour"]
        assert pinfo["round1_passed"] is True
        assert pinfo["round2_eligible"] == ["V-4"]
        ordered = NT.usable_order(rows, "M2", tests=tests_r2, st=st, now=now, failed=set(), accounts=accounts, desire_map=dm, vmeta=vmeta)
        by_id = {r["cluster_id"]: r for r in ordered}
        assert by_id["V-4"]["round_tier"] == 2
        assert by_id["V-2"]["round_tier"] == 3  # duplicate format rejected from Round 2
        assert by_id["V-3"]["round_tier"] == 3  # <5 creators rejected from Round 2
