#!/usr/bin/env python3
"""God Reels Compiler v6.0 — Canonical ReelSpec v1 Schema & 14-Day Anti-Repeat Scenario Ledger.

Defines the unified ReelSpec v1 structure for all 4 Reel Families:
  - A_talking_head      (wan3_720p_to_wavespeed_1080p)
  - B_offcam_pov        (wan3_720p_to_wavespeed_1080p)
  - C_two_person_banter (wan3_720p_hybrid_storyboard)
  - D_visual_sfx_loop   (wan3_720p_silent_ffmpeg)

Plus the 14-day anti-repeat memory ledger at `references/used_scenarios.json`.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCES_DIR = os.path.normpath(os.path.join(HERE, "..", "references"))
USED_SCENARIOS_PATH = os.path.join(REFERENCES_DIR, "used_scenarios.json")

SCHEMA_VERSION = "1.0"

VALID_FAMILIES = (
    "A_talking_head",
    "B_offcam_pov",
    "C_two_person_banter",
    "D_visual_sfx_loop",
)

VALID_ENGINES = (
    "wan3_720p_to_wavespeed_1080p",
    "happy_wan_matte3d_to_1080p",
    "wan3_720p_hybrid_storyboard",
    "wan3_720p_silent_ffmpeg",
)

VALID_DURATIONS = (10, 15)

VALID_HEAT_LEVELS = (
    "spicy_bedroom",
    "toxic_baddie",
    "gf_warmth_asmr",
    "playful_tease",
)

VALID_AUDIO_MODES = (
    "raw_native_only",
    "native_plus_1_diegetic",
    "silent_plus_sfx_captions",
)

VALID_SUB_ARCHETYPES = (
    "fast_rant",
    "double_meaning_cutoff",
    "binary_comment_trap",
    "innocent_confession",
    "gf_warmth_asmr",
    "offcam_pov_skit",
    "two_person_banter",
    "visual_sfx_loop",
)

VALID_PRODUCTION_MODES = (
    "copy_verbatim",
    "original_30",
    "winner_milk",
)

VALID_MILK_AXES = (
    "trim_grade_hash",
    "caption_pacing_trim",
    "outfit_color",
    "first_frame_angle",
    "background_swap",
    "plasmid_hook_twist",
)

WINNER_MILK_MAX_VARIANTS = 6
WINNER_MILK_MAX_PER_DAY = 3

REQUIRED_TOP_LEVEL_FIELDS = (
    "reel_id",
    "source_id",
    "family",
    "sub_archetype",
    "engine",
    "duration_sec",
    "heat_level",
    "scene_lock",
    "beats",
    "spoken_script",
    "word_count",
    "target_wps",
    "why_it_converts_ofm",
    "post_fx",
    "ig_caption",
)

REQUIRED_SCENE_LOCK_FIELDS = (
    "us_setting",
    "wardrobe",
    "camera_tier",
    "lighting",
    "neutral_frame_0",
    "props",
)

REQUIRED_BEAT_FIELDS = (
    "t",
    "spoken",
    "visual_action",
    "camera_move",
    "storyboard_panel",
    "sfx",
)

REQUIRED_POST_FX_FIELDS = (
    "audio_mode",
    "hard_trim_sec",
    "sfx_overlays",
    "timed_captions",
    "repurpose_clean",
)

FAMILY_DEFAULT_ENGINE = {
    "A_talking_head": "wan3_720p_to_wavespeed_1080p",
    "B_offcam_pov": "wan3_720p_to_wavespeed_1080p",
    "C_two_person_banter": "wan3_720p_hybrid_storyboard",
    "D_visual_sfx_loop": "wan3_720p_silent_ffmpeg",
}

FAMILY_DEFAULT_AUDIO_MODE = {
    "A_talking_head": "raw_native_only",
    "B_offcam_pov": "native_plus_1_diegetic",
    "C_two_person_banter": "native_plus_1_diegetic",
    "D_visual_sfx_loop": "silent_plus_sfx_captions",
}

ENGINE_CREDIT_ESTIMATES = {
    "wan3_720p_to_wavespeed_1080p": {10: 16.0, 15: 23.0},
    "wan3_720p_hybrid_storyboard": {10: 18.0, 15: 25.0},
    "wan3_720p_silent_ffmpeg": {10: 15.0, 15: 22.0},
}


def clean_spoken_tokens(text: str) -> List[str]:
    """Tokenize spoken text while stripping bracketed stage cues and speaker labels."""
    if not text:
        return []
    cleaned = re.sub(r"\[[^\]]*\]", " ", text)
    cleaned = re.sub(r"\b(?:HER|HIM|GUY|GIRL|SCARLETT|OFFCAM|POV|SHOT\s*\d+)\s*:\s*", " ", cleaned, flags=re.IGNORECASE)
    return re.findall(r"[a-zA-Z0-9']+", cleaned.lower())


def count_spoken_words(text: str) -> int:
    return len(clean_spoken_tokens(text))


def default_engine_for_family(family: str) -> str:
    return FAMILY_DEFAULT_ENGINE.get(family, "wan3_720p_to_wavespeed_1080p")


def default_audio_mode_for_family(family: str) -> str:
    return FAMILY_DEFAULT_AUDIO_MODE.get(family, "raw_native_only")


def estimate_credits(engine: str, duration_sec: int) -> float:
    dur = 15 if int(duration_sec) >= 15 else 10
    return ENGINE_CREDIT_ESTIMATES.get(engine, {10: 16.0, 15: 23.0}).get(dur, 18.0)


def normalize_reel_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a raw dict into canonical ReelSpec v1 shape without mutating input."""
    spec = json.loads(json.dumps(raw))
    family = str(spec.get("family") or "A_talking_head").strip()
    spec["family"] = family

    if not spec.get("engine"):
        spec["engine"] = default_engine_for_family(family)

    dur = spec.get("duration_sec", 15)
    try:
        dur_int = int(round(float(dur)))
    except Exception:
        dur_int = 15
    spec["duration_sec"] = 10 if dur_int <= 12 else 15

    scene_lock = spec.get("scene_lock") if isinstance(spec.get("scene_lock"), dict) else {}
    props = scene_lock.get("props", [])
    if isinstance(props, str):
        props = [p.strip() for p in props.split(",") if p.strip()]
    spec["scene_lock"] = {
        "us_setting": str(scene_lock.get("us_setting") or "").strip(),
        "wardrobe": str(scene_lock.get("wardrobe") or "").strip(),
        "camera_tier": str(scene_lock.get("camera_tier") or "Tier 3 Front-Cam Selfie").strip(),
        "lighting": str(scene_lock.get("lighting") or "").strip(),
        "neutral_frame_0": str(scene_lock.get("neutral_frame_0") or "").strip(),
        "props": list(props) if isinstance(props, list) else [],
    }

    beats_in = spec.get("beats") if isinstance(spec.get("beats"), list) else []
    beats_out = []
    for idx, b in enumerate(beats_in):
        if not isinstance(b, dict):
            continue
        beats_out.append({
            "t": str(b.get("t") or "").strip(),
            "spoken": str(b.get("spoken") or "").strip(),
            "visual_action": str(b.get("visual_action") or "").strip(),
            "camera_move": str(b.get("camera_move") or "").strip(),
            "storyboard_panel": int(b.get("storyboard_panel")) if b.get("storyboard_panel") not in (None, "") else (idx + 1),
            "sfx": str(b.get("sfx") or "").strip(),
        })
    spec["beats"] = beats_out

    spoken_script = str(spec.get("spoken_script") or "").strip()
    if not spoken_script and beats_out and family != "D_visual_sfx_loop":
        spoken_script = " ".join(b["spoken"] for b in beats_out if b["spoken"]).strip()
    spec["spoken_script"] = spoken_script
    spec["word_count"] = count_spoken_words(spoken_script)

    try:
        spec["target_wps"] = round(float(spec.get("target_wps") or 0.0), 2)
    except Exception:
        spec["target_wps"] = 0.0

    post_fx = spec.get("post_fx") if isinstance(spec.get("post_fx"), dict) else {}
    audio_mode = str(post_fx.get("audio_mode") or default_audio_mode_for_family(family)).strip()
    hard_trim = post_fx.get("hard_trim_sec")
    try:
        hard_trim_val = round(float(hard_trim), 2) if hard_trim not in (None, "") else float(spec["duration_sec"])
    except Exception:
        hard_trim_val = float(spec["duration_sec"])

    sfx_overlays = []
    for s in (post_fx.get("sfx_overlays") or []):
        if isinstance(s, dict):
            sfx_overlays.append({
                "t": round(float(s.get("t", 0.0)), 2),
                "sfx_name": str(s.get("sfx_name") or "").strip(),
                "db": round(float(s.get("db", -6.0)), 1),
            })

    timed_captions = []
    for c in (post_fx.get("timed_captions") or []):
        if isinstance(c, dict):
            timed_captions.append({
                "t_start": round(float(c.get("t_start", 0.0)), 2),
                "t_end": round(float(c.get("t_end", spec["duration_sec"])), 2),
                "text": str(c.get("text") or "").strip(),
                "pos": str(c.get("pos") or "upper_middle").strip(),
            })

    spec["post_fx"] = {
        "audio_mode": audio_mode,
        "hard_trim_sec": hard_trim_val,
        "sfx_overlays": sfx_overlays,
        "timed_captions": timed_captions,
        "repurpose_clean": bool(post_fx.get("repurpose_clean", True)),
    }

    spec["reel_id"] = str(spec.get("reel_id") or "").strip()
    spec["source_id"] = str(spec.get("source_id") or "").strip()
    spec["sub_archetype"] = str(spec.get("sub_archetype") or "").strip()
    spec["heat_level"] = str(spec.get("heat_level") or "spicy_bedroom").strip()
    spec["why_it_converts_ofm"] = str(spec.get("why_it_converts_ofm") or "").strip()
    spec["ig_caption"] = str(spec.get("ig_caption") or "").strip()

    prod_mode = str(raw.get("production_mode") or "").strip().lower()
    if not prod_mode and bool(raw.get("verbatim_1to1")):
        prod_mode = "copy_verbatim"
    if prod_mode:
        spec["production_mode"] = prod_mode
    if isinstance(raw.get("winner_milk"), dict):
        spec["winner_milk"] = json.loads(json.dumps(raw["winner_milk"]))
    if isinstance(raw.get("heuristics"), list):
        spec["heuristics"] = [str(h).strip().upper() for h in raw["heuristics"] if str(h).strip()]
    return spec


def validate_schema_structure(spec: Dict[str, Any]) -> List[str]:
    """Return list of structural schema errors (empty list = structurally valid ReelSpec v1)."""
    errors: List[str] = []
    if not isinstance(spec, dict):
        return ["spec_not_a_dict"]

    for field in REQUIRED_TOP_LEVEL_FIELDS:
        if field not in spec:
            errors.append(f"missing_field:{field}")

    if not str(spec.get("reel_id") or "").strip():
        errors.append("empty_reel_id")
    if not str(spec.get("source_id") or "").strip():
        errors.append("empty_source_id")

    family = spec.get("family")
    if family not in VALID_FAMILIES:
        errors.append(f"invalid_family:{family}")

    engine = spec.get("engine")
    if engine not in VALID_ENGINES:
        errors.append(f"invalid_engine:{engine}")

    dur = spec.get("duration_sec")
    if dur not in VALID_DURATIONS:
        errors.append(f"invalid_duration_sec:{dur}")

    heat = spec.get("heat_level")
    if heat not in VALID_HEAT_LEVELS:
        errors.append(f"invalid_heat_level:{heat}")

    sl = spec.get("scene_lock")
    if not isinstance(sl, dict):
        errors.append("scene_lock_not_dict")
    else:
        for f in REQUIRED_SCENE_LOCK_FIELDS:
            if f not in sl:
                errors.append(f"missing_scene_lock_field:{f}")
            elif f != "props" and not str(sl.get(f) or "").strip():
                errors.append(f"empty_scene_lock_field:{f}")
        if "props" in sl and not isinstance(sl.get("props"), list):
            errors.append("scene_lock_props_not_list")

    beats = spec.get("beats")
    if not isinstance(beats, list) or len(beats) < 2:
        errors.append("beats_must_have_at_least_2_items")
    else:
        for i, b in enumerate(beats):
            if not isinstance(b, dict):
                errors.append(f"beat_{i}_not_dict")
                continue
            for bf in REQUIRED_BEAT_FIELDS:
                if bf not in b:
                    errors.append(f"beat_{i}_missing:{bf}")
            if not str(b.get("t") or "").strip():
                errors.append(f"beat_{i}_empty_t")
            if not str(b.get("visual_action") or "").strip():
                errors.append(f"beat_{i}_empty_visual_action")

    pfx = spec.get("post_fx")
    if not isinstance(pfx, dict):
        errors.append("post_fx_not_dict")
    else:
        for pf in REQUIRED_POST_FX_FIELDS:
            if pf not in pfx:
                errors.append(f"missing_post_fx_field:{pf}")
        am = pfx.get("audio_mode")
        if am not in VALID_AUDIO_MODES:
            errors.append(f"invalid_audio_mode:{am}")
        if pfx.get("repurpose_clean") is not True:
            errors.append("repurpose_clean_must_be_true")
        if not isinstance(pfx.get("sfx_overlays"), list):
            errors.append("sfx_overlays_not_list")
        if not isinstance(pfx.get("timed_captions"), list):
            errors.append("timed_captions_not_list")

    if not str(spec.get("why_it_converts_ofm") or "").strip():
        errors.append("empty_why_it_converts_ofm")
    if not str(spec.get("ig_caption") or "").strip():
        errors.append("empty_ig_caption")

    return errors


# =============================================================================
# 14-DAY ANTI-REPEAT SCENARIO LEDGER (`references/used_scenarios.json`)
# =============================================================================

def _utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _normalize_scenario_key(text: str) -> str:
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())
    return " ".join(toks[:12])


def load_used(path: str = USED_SCENARIOS_PATH, retention_days: int = 14) -> List[Dict[str, Any]]:
    """Load recent scenario entries (within `retention_days`, default 14 days)."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    entries = data.get("entries", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    cutoff = _utc_now() - _dt.timedelta(days=retention_days)
    recent: List[Dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        ts_str = str(item.get("recorded_at") or "")
        try:
            ts = _dt.datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo= _dt.timezone.utc)
            if ts >= cutoff:
                recent.append(item)
        except Exception:
            recent.append(item)
    return recent


def is_recent_duplicate(
    scenario_text: str,
    used_entries: Optional[List[Dict[str, Any]]] = None,
    path: str = USED_SCENARIOS_PATH,
    retention_days: int = 14,
    jaccard_threshold: float = 0.55,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Check if a scenario/setting+premise overlaps too closely with any entry from the last 14 days."""
    entries = used_entries if used_entries is not None else load_used(path=path, retention_days=retention_days)
    cand_norm = _normalize_scenario_key(scenario_text)
    cand_set = set(cand_norm.split())
    if not cand_set:
        return False, None

    for entry in entries:
        prev_norm = _normalize_scenario_key(
            f"{entry.get('scenario_summary', '')} {entry.get('us_setting', '')} {entry.get('hook_lead', '')}"
        )
        prev_set = set(prev_norm.split())
        if not prev_set:
            continue
        if cand_norm == prev_norm:
            return True, entry
        inter = len(cand_set & prev_set)
        union = len(cand_set | prev_set)
        if union > 0 and (inter / union) >= jaccard_threshold:
            return True, entry
    return False, None


def record_used(
    spec: Dict[str, Any],
    scenario_summary: str = "",
    path: str = USED_SCENARIOS_PATH,
    retention_days: int = 14,
) -> Dict[str, Any]:
    """Append a compiled/approved ReelSpec to `references/used_scenarios.json` and prune >14d entries."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    entries = load_used(path=path, retention_days=retention_days)
    spoken = str(spec.get("spoken_script") or "").strip()
    hook_lead = " ".join(clean_spoken_tokens(spoken)[:8])
    sl = spec.get("scene_lock") if isinstance(spec.get("scene_lock"), dict) else {}

    new_entry = {
        "reel_id": spec.get("reel_id", ""),
        "source_id": spec.get("source_id", ""),
        "family": spec.get("family", ""),
        "sub_archetype": spec.get("sub_archetype", ""),
        "heat_level": spec.get("heat_level", ""),
        "us_setting": sl.get("us_setting", ""),
        "wardrobe": sl.get("wardrobe", ""),
        "hook_lead": hook_lead,
        "scenario_summary": scenario_summary or f"{sl.get('us_setting', '')} | {hook_lead}",
        "recorded_at": _utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    # Deduplicate by reel_id if re-recording
    entries = [e for e in entries if e.get("reel_id") != new_entry["reel_id"]]
    entries.append(new_entry)

    payload = {
        "schema_version": SCHEMA_VERSION,
        "retention_days": retention_days,
        "updated_at": new_entry["recorded_at"],
        "entries": entries,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return new_entry


if __name__ == "__main__":
    print(json.dumps({
        "schema_version": SCHEMA_VERSION,
        "families": VALID_FAMILIES,
        "engines": VALID_ENGINES,
        "used_scenarios_path": USED_SCENARIOS_PATH,
        "recent_used_count": len(load_used()),
    }, indent=2))
