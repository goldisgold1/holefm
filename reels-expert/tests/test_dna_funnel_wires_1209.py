"""Tests for Wire #4: End-to-End Desire & Stimulus DNA Funnel (1209).

Covers:
  1. worker_prompt.stamp_stimulus_dna (full, partial, vertical fallback, store persistence)
  2. desire_money multi-hop post->desire resolution (Hops 1-4) + 0600 revenue guard
  3. story_image_feed.build_home_base_miami_spec + resolve_active_model_desire + plan dry-run + model_desire_routing.json
  4. carousel_plan desire default + stimulus_dna stamping
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path("/home/admin/reels-expert")
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

FORBIDDEN_USD_KEYS = {
    "net_usd",
    "traced_net_usd",
    "guess_net_usd",
    "total_credited_net_usd",
    "net_per_1m_views",
    "whales_200_plus",
}


def _find_forbidden_keys(obj, path="") -> list[str]:
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_USD_KEYS:
                hits.append(f"{path}.{k}" if path else k)
            hits.extend(_find_forbidden_keys(v, f"{path}.{k}" if path else k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(_find_forbidden_keys(v, f"{path}[{i}]"))
    return hits


# ---------------------------------------------------------------------------
# 1. worker_prompt.stamp_stimulus_dna
# ---------------------------------------------------------------------------
def test_worker_prompt_stamp_stimulus_dna_full_and_partial(tmp_path, monkeypatch):
    import worker_prompt as WP

    monkeypatch.setattr(WP, "STATE", tmp_path)
    (tmp_path / "verticals.json").write_text(
        json.dumps({"approved": {"V-1": {"desire": "uninhibited_sexual_candour"}}}),
        encoding="utf-8",
    )

    entry = {"sha": "abc123"}
    res = WP.stamp_stimulus_dna(
        entry,
        plan_doc={
            "format": "talking",
            "desire": "chosen_by_a_woman_who_makes_the_first_move",
            "heuristics": ["H01", "H04", "H07"],
            "us_scene": "bedroom_miami",
            "outfit": "LK-7802797b86",
        },
        job_meta={"ec_id": "C2-PROD-EC01"},
    )
    assert res is entry
    dna = entry["stimulus_dna"]
    assert dna["dna_id"].startswith("DNA-")
    assert dna["format"] == "talking"
    assert dna["desire"] == "chosen_by_a_woman_who_makes_the_first_move"
    assert dna["us_scene"] == "bedroom_miami"
    assert dna["outfit"] == "lk-7802797b86"
    assert dna["valid_genotype"] is True
    assert "heuristics" not in dna

    # Vertical fallback from ec_id prefix + partial fields never raises
    partial = {}
    WP.stamp_stimulus_dna(partial, plan_doc={"start_frame_t": 0.0, "action_clothing": []}, job_meta={"ec_id": "V-1-STAGEA-EC02", "kind": "video"})
    assert partial["stimulus_dna"]["desire"] == "uninhibited_sexual_candour"
    assert partial["stimulus_dna"]["valid_genotype"] is True
    assert "heuristics" not in partial["stimulus_dna"]

    # Completely empty inputs never raise
    empty = {}
    WP.stamp_stimulus_dna(empty, None, None)
    assert "stimulus_dna" in empty
    assert empty["stimulus_dna"]["dna_id"].startswith("DNA-")


def test_worker_prompt_ingest_stamps_dna_into_store(tmp_path, monkeypatch):
    import worker_prompt as WP

    state_dir = tmp_path / "state"
    work_dir = tmp_path / "work"
    state_dir.mkdir()
    out_dir = work_dir / "job-test-1" / "output"
    out_dir.mkdir(parents=True)

    monkeypatch.setattr(WP, "STATE", state_dir)
    monkeypatch.setattr(WP, "STORE", state_dir / "worker_prompts.json")
    monkeypatch.setattr(WP, "LOCK", state_dir / ".worker_prompts.lock")
    monkeypatch.setattr(WP, "WORK", work_dir)

    plan_doc = {
        "start_frame_t": 0.5,
        "action_clothing": ["crop top"],
        "format": "talking",
        "desire": "singled_out_a_personal_invitation_to_him",
        "heuristics": ["H01", "H04", "H06"],
        "us_scene": "miami_bedroom",
    }
    (out_dir / "plan.C5-TEST-EC01.json").write_text(json.dumps(plan_doc), encoding="utf-8")

    st = WP.state("job-test-1", "C5-TEST-EC01", "frame", bc={"id": "BC-01", "name": "Scarlett", "hair": "blonde"})
    assert st["status"] == "missing"  # no frame_prompt yet, plan ingested cleanly

    stored = WP.load()
    reel = stored["reels"]["job-test-1|C5-TEST-EC01"]
    assert reel["plans"][0]["ok"] is True
    assert reel["plans"][0]["stimulus_dna"]["dna_id"].startswith("DNA-")
    assert reel["plans"][0]["stimulus_dna"]["valid_genotype"] is True
    assert "heuristics" not in reel["plans"][0]["stimulus_dna"]
    assert reel["stimulus_dna"]["desire"] == "singled_out_a_personal_invitation_to_him"


# ---------------------------------------------------------------------------
# 2. desire_money multi-hop resolution + 0600 guard
# ---------------------------------------------------------------------------
def test_desire_money_multi_hop_resolution_and_0600(tmp_path):
    import desire_money as DM

    (tmp_path / "verticals.json").write_text(
        json.dumps({"approved": {"V-1": {"desire": "uninhibited_sexual_candour"}}}),
        encoding="utf-8",
    )
    (tmp_path / "cluster_bank.json").write_text(
        json.dumps({"aliases": {"OLD-V1": "V-1"}}),
        encoding="utf-8",
    )
    (tmp_path / "market_desire.json").write_text(
        json.dumps({
            "cluster_tags": {
                "C9": {"key": "adored_and_praised_girlfriend_warmth"},
            }
        }),
        encoding="utf-8",
    )
    (tmp_path / "reel_labels.json").write_text(
        json.dumps({
            "labels": {
                "SRC_CODE_1": {"desire": {"key": "playful_double_meaning_tease"}},
                "SRC_CODE_2": {"desire": "singled_out_a_personal_invitation_to_him"},
            }
        }),
        encoding="utf-8",
    )
    (tmp_path / "reel_production.json").write_text(
        json.dumps({
            "jobs": {
                "job-rp-1": {"ec_id": "EC-HOP3-RP", "source_url": "https://www.instagram.com/reel/SRC_CODE_2/"}
            }
        }),
        encoding="utf-8",
    )
    (tmp_path / "campaigns.json").write_text(
        json.dumps({
            "campaigns": [
                {
                    "id": "camp_99",
                    "ofm_stage": "production",
                    "evidence_domain": "reel",
                    "profile_ids": ["acct_hop4"],
                    "start": "2026-11-01",
                    "end": None,
                    "strategy_cluster": {"id": "C2"},
                }
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "accounts.json").write_text(
        json.dumps({"profiles": [{"id": "acct_hop4", "ig_handle": "@test", "platform": "instagram"}]}),
        encoding="utf-8",
    )
    (tmp_path / "desire_map.json").write_text(json.dumps({"desires": [], "emerging": []}), encoding="utf-8")

    posts = [
        # Hop 1: stimulus_dna.desire
        {
            "profile_id": "acct_hop1",
            "published_at": "2026-11-05T12:00:00Z",
            "views": 1000,
            "stimulus_dna": {"desire": "makes_viewer_jealous"},
        },
        # Hop 2a: cluster_bank alias OLD-V1 -> V-1 -> uninhibited_sexual_candour
        {
            "profile_id": "acct_hop2a",
            "published_at": "2026-11-05T12:00:00Z",
            "views": 1000,
            "cluster_id": "OLD-V1",
        },
        # Hop 2b: market_desire cluster_tags C9 -> adored_and_praised_girlfriend_warmth
        {
            "profile_id": "acct_hop2b",
            "published_at": "2026-11-05T12:00:00Z",
            "views": 1000,
            "cluster": "C9",
        },
        # Hop 3a: source_code -> reel_labels dict {"key": ...}
        {
            "profile_id": "acct_hop3a",
            "published_at": "2026-11-05T12:00:00Z",
            "views": 1000,
            "source_code": "SRC_CODE_1",
        },
        # Hop 3b: ec_id -> reel_production.json source_url -> reel_labels string
        {
            "profile_id": "acct_hop3b",
            "published_at": "2026-11-05T12:00:00Z",
            "views": 1000,
            "ec_id": "EC-HOP3-RP",
        },
        # Hop 4: active campaign covering pub_ts on acct_hop4 -> C2 -> chosen_by_a_woman_who_makes_the_first_move
        {
            "profile_id": "acct_hop4",
            "published_at": "2026-11-06T15:00:00Z",
            "views": 1000,
            "kind": "bonus",
        },
    ]

    res = DM.build(state_dir=tmp_path, posts_override=posts, stacked_override={"fans": []}, write_file=True)
    by_key = {row["key"]: row for row in res["by_desire"]}
    assert "unmapped" not in by_key
    assert by_key["makes_viewer_jealous"]["posts"] == 1
    # Hop 2a (OLD-V1 -> V-1 -> uninhibited_sexual_candour) + Hop 3a (SRC_CODE_1 -> playful_double_meaning_tease, merged into uninhibited_sexual_candour)
    assert by_key["uninhibited_sexual_candour"]["posts"] == 2
    assert "playful_double_meaning_tease" not in by_key
    assert by_key["adored_and_praised_girlfriend_warmth"]["posts"] == 1
    assert by_key["singled_out_a_personal_invitation_to_him"]["posts"] == 1
    assert by_key["chosen_by_a_woman_who_makes_the_first_move"]["posts"] == 1

    # Verify 0600 file mode
    out_file = tmp_path / "desire_money.json"
    assert stat.S_IMODE(os.stat(out_file).st_mode) == 0o600
    # Verify CEO-only guard
    body, code = DM.api_get("Elle", state_dir=tmp_path)
    assert code == 403 and body["ok"] is False


def test_live_desire_money_json_is_0600():
    p = ROOT / "state" / "desire_money.json"
    if p.exists():
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


# ---------------------------------------------------------------------------
# 3. story_image_feed + resolve_active_model_desire + model_desire_routing.json
# ---------------------------------------------------------------------------
def test_resolve_active_model_desire_cascade(tmp_path):
    import story_image_feed as SIF

    (tmp_path / "desire_map.json").write_text(
        json.dumps({
            "desires": [
                {"key": "uninhibited_sexual_candour", "name": "Dirty talk", "sells": "Escapes prudishness", "truth_tier": "market_proven"},
                {"key": "chosen_by_a_woman_who_makes_the_first_move", "name": "Chases him first", "sells": "Escapes rejection", "truth_tier": "verified_real_buyer_desire"},
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "models.json").write_text(
        json.dumps({
            "default": "M1",
            "models": {
                "M1": {"name": "Scarlett", "workshop": {}},
                "M2": {"name": "Vivian", "workshop": {"starting_desires": ["uninhibited_sexual_candour"]}},
            },
        }),
        encoding="utf-8",
    )
    (tmp_path / "winning_plasmids.json").write_text(
        json.dumps({
            "conjugation_packets": [
                {"target_model_id": "M3", "workshop_desire": "uninhibited_sexual_candour"},
            ]
        }),
        encoding="utf-8",
    )

    # M3 hits winning_plasmids.json
    r3 = SIF.resolve_active_model_desire("M3", state_dir=tmp_path)
    assert r3["desire_key"] == "uninhibited_sexual_candour"
    assert not _find_forbidden_keys(r3)

    # M2 hits models.json workshop.starting_desires[0]
    r2 = SIF.resolve_active_model_desire("M2", state_dir=tmp_path)
    assert r2["desire_key"] == "uninhibited_sexual_candour"

    # M1 falls back to desire_map.json top verified_real_buyer_desire
    r1 = SIF.resolve_active_model_desire("M1", state_dir=tmp_path)
    assert r1["desire_key"] == "chosen_by_a_woman_who_makes_the_first_move"
    assert r1["truth_tier"] == "verified_real_buyer_desire"


def test_story_image_feed_home_base_miami_spec_and_plan_dry_run():
    import story_image_feed as SIF

    # Daylight HBB-01 regular (4-gene genotype, zero H01-H14 heuristics)
    s0 = SIF.build_home_base_miami_spec(0, "regular", model_id="M1")
    assert s0["scene_id"] == "HBB-01"
    assert "heuristics" not in s0
    assert s0["desire_key"]
    assert s0["stimulus_dna"]["dna_id"].startswith("DNA-")
    assert s0["stimulus_dna"]["valid_genotype"] is True
    assert "heuristics" not in s0["stimulus_dna"]

    # CTA selfie
    s1 = SIF.build_home_base_miami_spec(1, "cta", model_id="M1")
    assert "heuristics" not in s1
    assert s1["stimulus_dna"]["valid_genotype"] is True

    # Night bedroom HBB-02 (idx=2) regular
    s2 = SIF.build_home_base_miami_spec(2, "regular", model_id="M1")
    assert s2["scene_id"] == "HBB-02"
    assert "heuristics" not in s2
    assert s2["stimulus_dna"]["dna_id"].startswith("DNA-")

    # Dry-run CLI `plan` exits 0 (NEVER --live)
    proc = subprocess.run(
        [sys.executable, str(CORE / "story_image_feed.py"), "plan"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    parsed = json.loads(proc.stdout)
    assert "active_desire" in parsed
    assert not _find_forbidden_keys(parsed["active_desire"])


def test_model_desire_routing_json_0644_and_zero_raw_usd():
    p = ROOT / "state" / "model_desire_routing.json"
    assert p.is_file()
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o644
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert not _find_forbidden_keys(doc)
    for mid in ("M1", "M2"):
        m = doc["models"][mid]
        assert m["desire_key"]
        assert m["desire_name"]
        assert m["anti_bot_realism"] is True
        assert "story_pins" not in m
        assert "carousel_pins" not in m
        assert "chat_ppv_pins" not in m


# ---------------------------------------------------------------------------
# 4. carousel_plan desire default + stimulus_dna stamping
# ---------------------------------------------------------------------------
def test_carousel_plan_desire_default_and_dna_stamping(tmp_path, monkeypatch):
    import carousel_plan as CP

    monkeypatch.setattr(CP, "STATE", tmp_path)
    (tmp_path / "models.json").write_text(
        json.dumps({
            "default": "M1",
            "accounts": {"acct_m1": {"model": "M1"}},
            "models": {"M1": {"name": "Scarlett", "workshop": {}}},
        }),
        encoding="utf-8",
    )
    (tmp_path / "desire_map.json").write_text(
        json.dumps({
            "desires": [
                {
                    "key": "chosen_by_a_woman_who_makes_the_first_move",
                    "name": "A hot girl chases him first",
                    "sells": "Escapes rejection",
                    "truth_tier": "verified_real_buyer_desire",
                }
            ]
        }),
        encoding="utf-8",
    )

    reg = {
        "clusters": {
            "CC1": {"cluster_id": "CC1", "name": "Selfie dumps", "format": "selfie_dumps", "desire": None, "status": "confirmed", "market_score": 85},
            "CC2": {"cluster_id": "CC2", "name": "Mirror selfies", "format": "mirror_selfies", "desire": "uninhibited_sexual_candour", "status": "confirmed", "market_score": 80},
        }
    }
    inp = {
        "acc": {"active": [{"profile_id": "acct_m1", "account": "@scarlett"}], "skipped": []},
        "bank": {"version": 1, "desires": {
            "chosen_by_a_woman_who_makes_the_first_move": "A hot girl chases him first",
            "uninhibited_sexual_candour": "Dirty talk with zero judgment",
        }},
        "met": {},
        "okr": [],
        "refs": {},
    }
    res = CP.pick(datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc), "2026-12-07", reg, inp)
    assert len(res["items"]) == 3

    cc1_items = [it for it in res["items"] if it["cluster_id"] == "CC1"]
    cc2_items = [it for it in res["items"] if it["cluster_id"] == "CC2"]
    assert cc1_items and cc2_items

    # CC1 had desire=None -> defaulted to M1's active desire
    assert cc1_items[0]["desire"]["key"] == "chosen_by_a_woman_who_makes_the_first_move"
    assert cc1_items[0]["stimulus_dna"]["dna_id"].startswith("DNA-")
    assert cc1_items[0]["stimulus_dna"]["valid_genotype"] is True
    assert "heuristics" not in cc1_items[0]["stimulus_dna"]

    # CC2 kept its explicit desire
    assert cc2_items[0]["desire"]["key"] == "uninhibited_sexual_candour"
    assert cc2_items[0]["stimulus_dna"]["desire"] == "uninhibited_sexual_candour"
