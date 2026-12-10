"""Verification suite for seedream-200-1208:
1. Locked M1 body reference (body_front.png) & face_gemini.locked_pictures('M1') integrity.
2. body_match enabled in both core/usr_frame.py CONFIG default and state/usr_frame.json.
3. Seedream 200% pass prompts (BODY_200 / BODY_100 / BODY_PROMPT) & _body_record() instructions.
4. FINAL_NEXT explicit 'body too small' rejection trigger in core/usr_frame.py.
5. state/playbooks/reel_checklist.md BODY section tightened to Scarlett's locked ref pic (body_front.png)
   and still cleanly parsed by core/reel_inspector.py.
"""
import json
import sys
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

import core.face_gemini as FG
import core.reel_factory as RF
import core.reel_inspector as RI
import core.usr_frame as UF


def test_locked_m1_body_ref():
    body_front = Path("/var/lib/story-images/refs/body_front.png")
    assert body_front.is_file(), f"missing {body_front}"
    assert body_front.stat().st_size > 100_000, "body_front.png unexpectedly small"
    pics, err = FG.locked_pictures("M1")
    assert err == "", f"locked_pictures('M1') error: {err}"
    assert len(pics) == 2, f"expected 2 locked pictures, got {len(pics)}"
    names = [n for n, _ in pics]
    assert "identity.jpg" in names and "face_close.jpg" in names


def test_body_match_enabled():
    assert UF.DEFAULTS["body_match"] is True, "DEFAULTS['body_match'] must be True"
    state_cfg = json.loads((ROOT / "state" / "usr_frame.json").read_text(encoding="utf-8")).get("config", {})
    assert state_cfg.get("body_match") is True, "state/usr_frame.json config.body_match must be True"


def test_seedream_200_prompts_and_body_record():
    want_200 = (
        "increase breast size by 200%. Keep her exact face, wispy bangs, long honey-blonde hair, "
        "neutral expression, silver cross necklace, <outfit>, <scene>, natural skin texture, "
        "lighting, and camera framing 100% identical."
    )
    want_100 = (
        "increase breast size by 100%. Keep her exact face, wispy bangs, long honey-blonde hair, "
        "neutral expression, silver cross necklace, <outfit>, <scene>, natural skin texture, "
        "lighting, and camera framing 100% identical."
    )
    assert RF.BODY_200 == want_200
    assert RF.BODY_PROMPT == want_200
    assert RF.BODY_100 == want_100
    assert "20% fuller" not in RF.BODY_PROMPT
    assert "50% fuller" not in RF.BODY_PROMPT

    au = {
        "audit_id": "UFA-TEST-1208",
        "job_id": "job-test-1208",
        "ec_id": "EC-TEST-1208",
        "swap_pick": 1,
        "attempts": [{"n": 1, "higgsfield_job_id": "hf-test-1208", "image": "", "score": 82}],
        "created_at": "2026-12-08T00:00:00Z",
    }
    rec = RF._body_record(au, {}, 3600)
    assert rec["status"] == "awaiting_higgsfield_generation"
    assert rec["params"]["model"] == "seedream_v5_pro"
    assert rec["params"]["prompt"] == want_200
    assert rec["prompt"] == want_200
    assert rec["prompt_100"] == want_100
    assert rec["wavespeed_fallback_model"] == "bytedance/seedream-v5.5/edit"
    how = rec["how"]
    assert "body_front.png" in how
    assert "BODY NONE" in how
    assert "bytedance/seedream-v5.5/edit" in how
    assert "NEVER shrink down" in how


def test_resolve_enters_awaiting_body_generation():
    d = {"config": {"body_match": True}, "log": []}
    au = {
        "audit_id": "UFA-RES-1208",
        "skill_flow": True,
        "flags": [],
        "attempts": [{"n": 1, "image": "/tmp/fake.jpg", "score": 85, "higgsfield_job_id": "hf-1"}],
    }
    UF._resolve(au, "pass", None, "swap ok", d)
    assert au["status"] == "awaiting_body_generation", f"got {au.get('status')}"
    assert au["swap_pick"] == 1


def test_final_next_has_body_too_small():
    assert "'body too small'" in UF.FINAL_NEXT
    assert "'body too big'" in UF.FINAL_NEXT
    assert "body_front.png" in UF.FINAL_NEXT
    assert "flat-chested" in UF.FINAL_NEXT


def test_checklist_body_section_and_parser():
    cl_text = (ROOT / "state" / "playbooks" / "reel_checklist.md").read_text(encoding="utf-8")
    ids = RI.line_ids(cl_text)
    assert "BODY" in ids, f"BODY missing from parsed checklist ids: {ids}"
    assert "primary body-size truth" in cl_text
    assert "body_front.png" in cl_text
    assert "rk-49.mp4" in cl_text
    assert "ngực nhỏ quá" in cl_text
    assert "Never nitpick small differences" not in cl_text


if __name__ == "__main__":
    for fn in (
        test_locked_m1_body_ref,
        test_body_match_enabled,
        test_seedream_200_prompts_and_body_record,
        test_resolve_enters_awaiting_body_generation,
        test_final_next_has_body_too_small,
        test_checklist_body_section_and_parser,
    ):
        fn()
        print("PASS:", fn.__name__)
    print("ALL 6 TESTS PASSED")