#!/usr/bin/env python3
"""God Reels Compiler v6.2 — Deterministic Local ReelSpec Compiler ($0 API) + Yesterday's Proven UGC Craft & ElevenLabs v4 @Audio1 Lock.

Reads any validated ReelSpec v1 (single or batch JSON) + Creator Profile identity anchor
(`profiles/scarlett_bc01.md`) + `ugc_iphone_craft_bible.md` + `wan3_identity_sheet_playbook.md` +
`market-backgrounds/SKILL.md` Smart HDR rules, and deterministically compiles `out/<reel_id>/`:
  - reel_spec.json
  - first_frame_prompt.txt   (Nano Banana 2.1 9:16 1K Smart HDR, strict STATIC vs SELFIE isolation, zero mirror/selfie-arm leaks)
  - elevenlabs_v4.json       (Higgsfield `elevenlabs_v4` Audio-First payload with Scarlett voice_id `02390918-...` -> `@Audio1`)
  - storyboard_prompt.txt    (Family B/C hybrid_storyboard or seedance_2_5_720p 8-panel grid)
  - video_prompt.txt         (Yesterday's proven `@Image1/@Image2/@Audio1` + Framing/Background Lock + Hand-Count Lock + Negative Tail)
  - post_fx.json             (Scarlett locked IDs, ffmpeg hard_trim_sec, sfx_overlays, timed_captions, repurpose_clean)
  - ig_post.json             (caption, family, source_id, heat_level, engine, estimated_credits)

CLI:
  python compile_reel_spec.py <specs.json> --out <dir> [--blueprints <blueprints.json>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import reel_spec_schema as schema
import reel_spec_gate as gate

PROFILE_PATH = os.path.normpath(os.path.join(HERE, "..", "profiles", "scarlett_bc01.md"))
BG_SKILL_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "market-backgrounds", "SKILL.md"))

# Scarlett BC-01 Locked Master Asset IDs (Verified Dec 7 2026 in profiles/scarlett_bc01.md)
SCARLETT_6PANEL_ID = "d80fa0f5-31d6-4288-ad56-b19c7f9d4968"
SCARLETT_FACE_REF_ID = "a2817087-89e8-452b-940d-75e07fca7dca"
SCARLETT_VOICE_ELEMENT_ID = "02390918-962c-4912-a349-ba5be7e8207c"
SCARLETT_TIMBRE_AUDIO_ID = "e6328bd2-ddd3-407d-b7d1-0be2fe2a6d14"
SCARLETT_ELEVENLABS_BACKUP_VOICE_ID = "2bk7ULW9HfwvcIbMWod0"

DEFAULT_IDENTITY_ANCHOR = (
    "Exact young woman from Image 1: soft oval face, exact natural clear open awake hazel eyes "
    "directly from Image 1 (NEVER droopy, squinting, or widened), full wispy bangs falling naturally "
    "across her forehead, long straight honey-blonde hair with natural flyaways, small straight nose, "
    "light freckles, real visible skin pores, dainty thin silver cross pendant necklace, slim-busty "
    "petite proportions, calm neutral closed-lip expression on start frames. Do NOT copy Image 1's "
    "white tank top, blue jeans, or studio background."
)

SMART_HDR_DAYLIGHT_SUFFIX = (
    "Raw unedited vertical 9:16 iPhone 15 Smart HDR, true neutral auto-white-balance "
    "(whites stay crisp white, zero yellow/amber movie LUT), lifted readable shadows, "
    "true-to-life natural saturation, deep 24mm phone focus (subject in clear focus with background "
    "naturally falling out as in any phone photo, zero fake cinema bokeh), natural visible skin pores "
    "and subtle shine. No mirror, no reflection, no warm yellow bulb cast, no golden hour, no glitter, "
    "no studio lighting, no ring light, no shallow bokeh, no second phone visible in frame, no text or watermarks."
)

SMART_HDR_NIGHT_SUFFIX = (
    "Raw unedited vertical 9:16 iPhone front-camera low-light capture, muted low-contrast neutral exposure "
    "(zero golden hour, zero warm yellow bulb cast, zero sunset glow), authentic smartphone high-ISO night grain, "
    "natural shadows, deep 24mm phone focus, visible skin pores. No mirror, no reflection, no warm yellow bulb cast, "
    "no golden hour, no glitter, no studio lighting, no ring light, no white drywall blowout, no shallow bokeh, "
    "no second phone visible in frame, no text or watermarks."
)

# Family A Talking-Head market-backgrounds Anti-Slop Defaults (BG-03/BG-04 dim bedroom or BG-01 night car)
FAMILY_A_DEFAULT_BG03_SETTING = (
    "Dim shadowed American bedroom at night (BG-03/BG-04), dark stained wood ceiling or muted shadowed taupe walls "
    "in heavy low exposure, dark ceiling fan silhouette in shadow"
)
FAMILY_A_DEFAULT_BG03_LIGHTING = (
    "Soft dim phone-screen glow and underexposed muted night bedroom ambient light (BG-03/BG-04), "
    "authentic iPhone low-light grain, natural shadows"
)
FAMILY_A_DEFAULT_BG01_SETTING = (
    "Dark parked left-hand-drive American car cabin at night (BG-01), black leather headrest and dark headliner "
    "falling into deep shadow, faint LHD steering wheel edge on viewer's right, dim blurred US parking lot streetlights outside left window"
)
FAMILY_A_DEFAULT_BG01_LIGHTING = (
    "Pitch-dark night car cabin lit only by soft dim phone-screen glow and weak dashboard ambient light (BG-01), "
    "underexposed moody iPhone night grain"
)
FAMILY_A_DEFAULT_FRAMING_NF0 = (
    "Tight chest-up slightly off-center casual iPhone framing filling 70% of the vertical frame, "
    "Scarlett sitting and leaning casually forward toward her phone, shoulders relaxed, "
    "calm neutral closed-lip expression ready to speak on Frame 1."
)
FAMILY_A_EXPLICIT_MODEL_GUARD = (
    "ALWAYS pass explicit model='wan3_0' on generate_video; SEEDANCE IS PERMANENTLY BANNED across ALL families/presets, "
    "NEVER use 'auto' or 'seedance_2_5', and NEVER submit a bare quote_ref without explicit model='wan3_0'."
)

REAL_IPHONE_MIC_AUDIO_MIX_TEMPLATE = """AUDIO MIX (REAL iPHONE MIC)
Audio must sound like one raw iPhone recording made in {location}, with the built-in phone mic, no external mic, no studio processing.

VOICE
- Close to the mic (25-40 cm), with a slight proximity bass boost and a mildly boxy, compressed tone typical of a phone mic in {space_type}.
- Short natural room reflections only (0.1-0.2 s), no long reverb tail. Gentle high-frequency roll-off.
- Audible auto-gain pumping: the voice swells slightly on louder words and the background noise floor rises in the gaps between phrases.
- Occasional mild clipping on the loudest words, soft mic puffs on plosives (p, b), small natural breaths and lip clicks between phrases.
- The voice sits clearly on top of the mix but is never studio-clean, never normalized, never denoised.

AMBIENCE (continuous, clearly audible, 20-25 dB below the voice)
- {base_tone}
- {distant_layer}
- 1-2 distant one-off events (a car whoosh, a faraway door, a distant horn), soft and short, never masking words.

HANDLING AND BODY SFX (subtle but audible, synced to what is visible)
- Fabric rustle when arms and hands move, soft swishes when a hand passes near the phone, small handling bumps and thuds when the phone shifts, brief muffled "blocked mic" dips when a hand covers the phone.
- Surface sounds from the scene: seat or chair creak, cable or jewelry clinks, hair or clothing brushing, as the visible movement requires.

LEVELS AND DON'TS
- Levels like real phone-recorded social media audio: narrow stereo, ambience slightly louder than in a studio recording.
- No music, no added sound design, no laugh track, no studio reverb, no voice-over polish, no clean noise-free audio."""


def _render_real_iphone_mic_block(us_setting: str) -> str:
    s = (us_setting or "").lower()
    if any(k in s for k in ("car", "cabin", "suv", "truck", "steering", "seatbelt")):
        loc, sp, base, dist = (
            "a parked American car cabin",
            "small cabin",
            "Soft engine idle and quiet enclosed car cabin room tone",
            "Muffled street traffic and distant wind outside closed windows, unintelligible",
        )
    elif any(k in s for k in ("parking", "street", "campus", "outdoor", "sidewalk", "plaza", "driveway")):
        loc, sp, base, dist = (
            "an outdoor US parking lot / street",
            "street",
            "Open street noise and dusk/daylight evening air",
            "Muffled traffic, light wind, and distant voices, unintelligible",
        )
    elif any(k in s for k in ("store", "cafe", "restaurant", "chipotle", "gym", "office", "elevator")):
        loc, sp, base, dist = (
            "an indoor public space",
            "indoor room",
            "Steady HVAC hum and casual room tone",
            "Muffled distant voices and soft background activity, unintelligible",
        )
    else:
        loc, sp, base, dist = (
            "a quiet American bedroom",
            "bedroom",
            "Quiet bedroom room tone and faint HVAC hum",
            "Very faint muffled neighbors or distant street traffic outside, unintelligible",
        )
    return REAL_IPHONE_MIC_AUDIO_MIX_TEMPLATE.format(
        location=loc, space_type=sp, base_tone=base, distant_layer=dist
    )

# Concise per-preset camera physics & wrapper rules (injected ONLY for the active --camera-preset — zero prompt bloat!)
CAMERA_PRESET_RULES: Dict[str, Dict[str, str]] = {
    "direct_cam": {
        "first_frame": "Direct front-cam iPhone talking-head framing (chest-up slightly off-center, deep 24mm focus, natural direct eye contact).",
        "video": "Direct front-cam talking-head physics (wan3_0 locked, 100% native iPhone-mic room audio, direct eye contact, zero stray phone object).",
    },
    "meta_glasses_pov": {
        "first_frame": "Meta Glasses 1st-person POV opening frame (subtle wide-angle 22-24mm eye-level wearer perspective from bystander/boyfriend side, candid natural eye-contact reaction).",
        "video": "Meta Glasses 1st-person POV physics: subtle wide-angle eye-level head-bob and natural bystander/boyfriend approach drift in one uncut take (NO cuts), candid natural eye-contact reaction, chest-up end framing.",
    },
    "third_person_pov": {
        "first_frame": "3rd-person candid POV filmed by a friend/bystander from medium distance (5-8 ft, waist-up or 3/4 off-axis observer angle — kills tripod/passport mugshot framing).",
        "video": "3rd-person candid friend-cam physics: organic rear-iPhone handheld observer breath from medium distance, relaxed off-axis posture, natural glances between environment and friend behind lens (zero stiff centered tripod look).",
    },
    "snapchat_bar": {
        "first_frame": "Snapchat-style raw low-light front-cam in dim bedroom (BG-03/BG-04) or dark night car (BG-01), unpolished high-ISO smartphone look, ZERO baked-in caption bar or text (translucent grey bar added in FFmpeg post).",
        "video": "Snapchat-style raw front-cam physics (wan3_0 locked, 100% native iPhone-mic audio, dim bedroom/car high-ISO grain, ZERO baked-in text — translucent rgba(0,0,0,0.58) caption bar rendered via ugc_realism_and_overlays.py --skin snapchat-bar --bar-y-frac 0.55).",
    },
    "mic_interview": {
        "first_frame": "1-on-1 mic-in-frame interview: medium-close candid rear-iPhone frame, off-camera hand holding a compact black foam handheld mic at lower edge of frame, subject glancing slightly off-lens (10-15 deg) toward interviewer, quiet 1-on-1 setting with ZERO crowds.",
        "video": "1-on-1 mic-in-frame interview physics (wan3_0 locked, 100% native voice): off-camera hand keeps black foam handheld mic steady at frame edge, natural off-lens eye-line toward interviewer, relaxed candid answers, strictly 1-on-1 with ZERO background crowds.",
    },
}


def _resolve_camera_preset(spec: Dict[str, Any], override: str = "") -> str:
    val = str(override or spec.get("camera_preset") or "direct_cam").strip().lower()
    return val if val in CAMERA_PRESET_RULES else "direct_cam"

# Yesterday's Mandatory Verbatim Quality & Negative Tail (ugc_iphone_craft_bible.md Section 3F)
UGC_NEGATIVE_TAIL = (
    "Facial features clear and undistorted, consistent clothing throughout. Shot on iPhone front camera, "
    "natural lighting, deep focus, 23mm-wide phone look, pore-level skin with no smoothing, real contact shadows "
    "and hair/fabric physics. No on-screen text, no subtitles, no captions, no watermarks, no cinematic grade, "
    "no film grain, no bokeh, no lens flare, no fisheye lens, no ultra-wide distortion, no slow motion, "
    "no beauty filter, no third arm, no extra hands, no duplicated limbs, no deformed hands, no mirrors or reflections, "
    "no phone object visible in frame, no background music."
)

_LEAKED_TRAIT_RE = re.compile(
    r"\b(?:dark\s+hair|brown\s+hair|chestnut\s+hair|black\s+hair|brunette|red\s+hair|"
    r"wavy\s+hair|curly\s+hair|blonde\s+hair|long\s+hair|short\s+hair|hair|"
    r"brown\s+eyes|blue\s+eyes|dark\s+eyes|green\s+eyes|hazel\s+eyes|eyes|"
    r"bangs|freckles)\b",
    re.IGNORECASE,
)

_PHONE_PROP_RE = re.compile(
    r"\b(?:phone|iphone|smartphone|screen\s+facing|blank\s+dark\s+screen|dark\s+blank\s+screen|propped\s+by\s+the|leaned\s+on\s+the)\b",
    re.IGNORECASE,
)

_BAD_LIGHT_OR_MIRROR_RE = re.compile(
    r"\b(?:bathroom\s+mirror|mirror\s+behind|mirror|reflection|warm\s+yellow\s+bulb|golden\s+hour|sunset\s+cast|glitter|shimmer|sparkle|bokeh)\b",
    re.IGNORECASE,
)


def load_identity_anchor(profile_path: str = PROFILE_PATH) -> str:
    """Extract the locked visual traits block from profiles/scarlett_bc01.md."""
    if not os.path.exists(profile_path):
        return DEFAULT_IDENTITY_ANCHOR
    try:
        with open(profile_path, "r", encoding="utf-8") as f:
            txt = f.read()
        m = re.search(r"##\s*2\.\s*Locked Visual Traits.*?```text\s*(.*?)```", txt, flags=re.S | re.I)
        if m:
            return " ".join(m.group(1).strip().split())
    except Exception:
        pass
    return DEFAULT_IDENTITY_ANCHOR


def _pick_realism_suffix(scene_lock: Dict[str, Any]) -> str:
    """market-backgrounds: ONLY use night/dim preset on genuine night/dim scenes; never force dark LUTs onto daylight/office/studio skits."""
    blob = f"{scene_lock.get('us_setting', '')} {scene_lock.get('lighting', '')}".lower()
    day_or_indoor_cues = ("daylight", "outdoor sun", "bright", "office led", "recessed pot", "studio", "podcast", "overcast", "daytime")
    if any(k in blob for k in day_or_indoor_cues):
        return SMART_HDR_DAYLIGHT_SUFFIX
    night_cues = (
        "night", "1am", "2am", "3am", "late-night", "shadowed bedroom",
        "parked car at night", "dark cabin", "dim shadowed", "bedside",
    )
    if any(k in blob for k in night_cues):
        return SMART_HDR_NIGHT_SUFFIX
    return SMART_HDR_DAYLIGHT_SUFFIX


def _sanitize_wardrobe(wardrobe: str) -> str:
    """Strip any leaked hair/eye/face descriptors so Scarlett's locked identity anchor is never contradicted."""
    raw = str(wardrobe or "").strip().rstrip(".")
    if not raw:
        return "oversized gray varsity jersey, dainty silver necklace"
    parts = [p.strip(" ,;.") for p in re.split(r"[,;]+", raw) if p.strip(" ,;.")]
    clean_parts = [p for p in parts if not _LEAKED_TRAIT_RE.search(p)]
    if not clean_parts:
        return "oversized gray varsity jersey, dainty silver necklace"
    return ", ".join(clean_parts)


def _sanitize_props(props: Any) -> List[str]:
    """Strip any visible second-phone props so Nano Banana / Wan 3.0 never render a stray phone."""
    if not isinstance(props, list):
        return []
    clean: List[str] = []
    for p in props:
        s = str(p or "").strip()
        if not s or _PHONE_PROP_RE.search(s):
            continue
        clean.append(s)
    return clean


def _detect_camera_mode(scene_lock: Dict[str, Any], beats: List[Dict[str, Any]]) -> str:
    """Strict STATIC vs SELFIE classifier (ugc_iphone_craft_bible.md Section 3B)."""
    tier = str(scene_lock.get("camera_tier") or "").lower()
    setting = str(scene_lock.get("us_setting") or "").lower()
    nf0 = str(scene_lock.get("neutral_frame_0") or "").lower()
    blob = f"{tier} {setting} {nf0}"
    if "not a selfie" in blob or "locked-off" in blob or "static" in tier:
        return "STATIC"
    static_cues = ("propped", "stationary", "nightstand", "dash", "dashboard", "shelf", "desk", "counter", "pillow", "sink edge", "tripod")
    handheld_cues = ("arm's-length", "arms-length", "handheld selfie", "holding camera")
    if any(k in blob for k in static_cues) and not any(k in tier for k in handheld_cues):
        return "STATIC"
    return "SELFIE"


def _strip_conflicting_camera_words(text: str, camera_mode: str) -> str:
    """Enforce strict STATIC vs SELFIE word isolation so video models never camera-jump or spawn stray phones."""
    s = str(text or "").strip()
    if not s:
        return s
    if camera_mode == "STATIC":
        s = re.sub(r"\b(?:handheld\s+)?front-?cam(?:era)?\s+selfie\b", "stationary front-camera frame", s, flags=re.I)
        s = re.sub(r"\bselfie\b", "stationary frame", s, flags=re.I)
        s = re.sub(r"\b(?:subtle\s+|slight\s+|minimal\s+|tiny\s+)?(?:handheld\s+)?(?:micro-?)?(?:shake|sway|wobble|drift)\b", "locked stillness", s, flags=re.I)
        s = re.sub(r"\bhandheld\b", "stationary", s, flags=re.I)
    else:
        s = re.sub(r"\b(?:mirror\s+selfie|looking\s+at\s+her\s+phone|phone\s+in\s+her\s+hand|holding\s+phone\s+up\s+to\s+face|phone\s+screen\s+visible)\b", "arm's-length front-camera view", s, flags=re.I)
        s = re.sub(r"\bpropped(?:\s+on\s+[^,.;]+)?\b", "arm's-length handheld", s, flags=re.I)
    return re.sub(r"\s{2,}", " ", s).strip()


def _sanitize_setting_and_lighting(text: str, camera_mode: str) -> str:
    s = _strip_conflicting_camera_words(text, camera_mode)
    # Remove any explicit mention of a phone object sitting in frame
    s = re.sub(r",?\s*phone\s+(?:propped|leaned|resting)\s+on\s+[^,.;]+", "", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,.")
    return s


def build_first_frame_prompt(spec: Dict[str, Any], identity_anchor: str, camera_preset: str = "") -> str:
    sl = spec["scene_lock"]
    beats = spec.get("beats") or []
    preset = _resolve_camera_preset(spec, camera_preset)
    preset_ff_rule = CAMERA_PRESET_RULES[preset]["first_frame"]
    cam_mode = _detect_camera_mode(sl, beats)
    clean_wardrobe = _sanitize_wardrobe(sl["wardrobe"])
    clean_props = _sanitize_props(sl.get("props"))
    props_str = ", ".join(clean_props) if clean_props else "none"
    clean_setting = _sanitize_setting_and_lighting(sl["us_setting"], cam_mode)
    clean_lighting = _sanitize_setting_and_lighting(sl["lighting"], cam_mode)
    clean_nf0 = _strip_conflicting_camera_words(sl["neutral_frame_0"], cam_mode)
    suffix = _pick_realism_suffix(sl)

    if cam_mode == "STATIC":
        framing_lock = (
            "Locked-off stationary phone resting on a surface (NOT a handheld selfie — NEITHER arm extended "
            "toward the camera lens; both shoulders and arms relaxed naturally inside or below frame). "
            "Tight chest-up slightly off-center casual iPhone framing (sitting or leaning casually, NEVER a stiff "
            "standing passport mugshot), deep 24mm phone focus."
        )
    else:
        framing_lock = (
            "Tight chest-up slightly off-center arm's-length handheld front-camera framing (sitting or leaning casually, "
            "NEVER a stiff standing passport mugshot; one arm extending naturally toward the bottom corner out of frame, "
            "other hand relaxed out of frame; ZERO phone visible in frame). Deep 24mm phone focus."
        )

    antislop_note = (
        "Max 1 subtle US cue (either US attire OR natural setting cue; ZERO logo-facing Starbucks cups, ZERO stacked dorm props, "
        "ZERO bright white-wall Airbnb mugshot lighting)."
        if spec.get("family") == "A_talking_head"
        else "Natural lived-in framing matching source Camera Tier, zero staged corporate logo walls."
    )

    lines = [
        f"[NANO BANANA 2.1 | 9:16 | 1K | FIRST FRAME LOCK | {cam_mode} | PRESET={preset} | {spec['reel_id']}]",
        f"Subject Identity Anchor: {identity_anchor}",
        f"Wardrobe: {clean_wardrobe}.",
        f"US Setting: {clean_setting}.",
        f"Camera Preset ({preset}): {preset_ff_rule}",
        f"Camera Mode & Framing ({cam_mode}): {framing_lock}",
        f"Anti-Slop Guard: {antislop_note}",
        f"Lighting: {clean_lighting}.",
        f"Neutral Start Frame (t=0.0s): {clean_nf0} Calm, neutral closed-lip expression ready to speak on Frame 1 (mouth relaxed and closed, no mid-word distortion).",
        f"Visible Props: {props_str}.",
        f"Color & Realism Law (market-backgrounds Smart HDR + UGC Anti-Editorial): {suffix}",
    ]
    if spec.get("production_mode") == "winner_milk" and isinstance(spec.get("winner_milk"), dict):
        wm = spec["winner_milk"]
        ch = (wm.get("changed_variables") or [""])[0]
        lines.append(
            f"Winner Milking 1-Variable Lock (R-WINNER-RECYCLE V{wm.get('variant_index')} | axis={wm.get('axis')}): "
            f"Change ONLY '{ch}'; keep every other element of winning Reel {wm.get('winner_reel_id')} unchanged."
        )
    return "\n".join(lines) + "\n"


def build_elevenlabs_v4_json(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Compile yesterday's proven Audio-First ElevenLabs v4 payload (`higgsfield_higgsfield/generate_audio`)."""
    spoken = str(spec.get("spoken_script") or "").strip()
    sub = str(spec.get("sub_archetype") or "fast_rant")
    sl = spec.get("scene_lock") or {}
    setting_low = f"{sl.get('us_setting', '')} {sl.get('lighting', '')}".lower()
    is_night_intimate = any(k in setting_low for k in ("bedroom", "1am", "2am", "3am", "bed", "pillow", "dim"))

    if sub == "gf_warmth_asmr":
        lead_tag = "[softly, warmly]" if is_night_intimate else "[warmly]"
        style_prompt = "21yo American college girl, soft intimate warm 1am voice, clearly voiced and gentle (never unvoiced air-only whisper)"
        # Add natural [short pause] after opening Shh./Hey. if present
        tagged_text = re.sub(r"^(Shh\.|Hey\.)\s+", r"\1 [short pause] ", spoken, count=1, flags=re.I)
        tagged_text = f"{lead_tag} {tagged_text}"
    elif sub == "fast_rant":
        lead_tag = "[amused, brisk]"
        style_prompt = "Fast cheeky 21yo American college girl spilling tea casually like a 1am FaceTime voice note"
        tagged_text = f"{lead_tag} {spoken}"
    elif sub in ("binary_comment_trap", "double_meaning_cutoff", "innocent_confession"):
        lead_tag = "[playful, cheeky]"
        style_prompt = "Natural playful 21yo American college girl teasing directly into her phone camera"
        tagged_text = f"{lead_tag} {spoken}"
    else:
        lead_tag = "[conversational]"
        style_prompt = "Natural unscripted 21yo American college girl"
        tagged_text = f"{lead_tag} {spoken}"

    return {
        "reel_id": spec["reel_id"],
        "family": spec["family"],
        "sub_archetype": sub,
        "mcp_server": "higgsfield_higgsfield",
        "mcp_tool": "generate_audio",
        "params": {
            "model": "elevenlabs_v4",
            "batch_size": 1,
            "use_unlim": False,
            "prompt": style_prompt,
            "dialogue": [
                {
                    "text": tagged_text,
                    "voice_id": SCARLETT_VOICE_ELEMENT_ID,
                    "voice_type": "element",
                }
            ],
        },
        "elevenlabs_mcp_backup": {
            "model_id": "eleven_v4",
            "voice_id": SCARLETT_ELEVENLABS_BACKUP_VOICE_ID,
            "prompt": tagged_text,
        },
        "workflow_instructions": (
            "1. Call higgsfield_higgsfield/generate_audio with `params` above (Scarlett Master Voice element).\n"
            "2. Download the .mp3, listen via read_file (verify zero bracket tags read aloud & clean pacing), and measure exact duration via ffprobe.\n"
            "3. Set wan3_0 `duration` = clamp(ceil(mp3_sec + 0.8), 5, 15) and pass the generate_audio job_id as "
            "`{\"role\": \"audio_references\", \"value\": \"<job_id>\"}` (@Audio1) alongside @Image1 (6-Panel) and @Image2 (Start Frame)!"
        ),
    }


def _expand_to_8_panels(beats: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map beats[] deterministically 1:1 into an 8-panel chronological storyboard grid."""
    if not beats:
        return []
    panels: List[Dict[str, Any]] = []
    if len(beats) >= 8:
        for idx in range(8):
            b = beats[idx]
            panels.append({
                "panel": idx + 1,
                "t": b["t"],
                "visual_action": b["visual_action"],
                "camera_move": b["camera_move"],
                "spoken": b["spoken"],
            })
        return panels

    n = len(beats)
    for p in range(8):
        beat_idx = min(n - 1, (p * n) // 8)
        b = beats[beat_idx]
        phase = "establishing" if (p == 0 or ((p - 1) * n) // 8 != beat_idx) else "continuation/reaction"
        panels.append({
            "panel": p + 1,
            "t": b["t"],
            "visual_action": f"({phase}) {b['visual_action']}",
            "camera_move": b["camera_move"],
            "spoken": b["spoken"],
        })
    return panels


def build_storyboard_prompt(spec: Dict[str, Any], identity_anchor: str) -> str:
    """Generate an 8-panel chronological grid prompt for Family B/C hybrid_storyboard or Seedance."""
    sl = spec["scene_lock"]
    beats = spec.get("beats") or []
    cam_mode = _detect_camera_mode(sl, beats)
    clean_wardrobe = _sanitize_wardrobe(sl["wardrobe"])
    clean_props = _sanitize_props(sl.get("props"))
    props_str = ", ".join(clean_props) if clean_props else "none"
    clean_setting = _sanitize_setting_and_lighting(sl["us_setting"], cam_mode)
    clean_lighting = _sanitize_setting_and_lighting(sl["lighting"], cam_mode)
    suffix = _pick_realism_suffix(sl)
    scene_lock_str = (
        f"Setting={clean_setting} | Wardrobe={clean_wardrobe} | "
        f"CameraMode={cam_mode} | Lighting={clean_lighting} | Props={props_str}"
    )

    panels = _expand_to_8_panels(beats)
    lines = [
        f"[16:9 4x2 8-PANEL CHRONOLOGICAL STORYBOARD SHEET | ZERO SUBTITLE OVERLAYS | {spec['reel_id']} | {spec['family']}]",
        "LAYOUT: 16:9 widescreen 4 columns x 2 rows grid (8 chronological panels, left-to-right top row 1-4, bottom row 5-8). Purely to guide story, camera whip-pans/cuts, poses, setting, wardrobe, and co-star blocking — NEVER used as Scarlett's face reference!",
        f"Identity Anchor (LOCKED across all 8 panels): {identity_anchor}",
        f"SCENE LOCK (IDENTICAL across all 8 panels — ZERO wardrobe, hair, lighting, or room drift): {scene_lock_str}",
        "",
        "PANEL SEQUENCE (4x2 grid, panels 1 through 8):",
    ]
    for p in panels:
        spoken_note = f" | Dialogue cue: \"{p['spoken']}\"" if p["spoken"] else ""
        lines.append(
            f"Panel {p['panel']} [{p['t']}]: {p['visual_action']} | Camera: {_strip_conflicting_camera_words(p['camera_move'], cam_mode)}{spoken_note}"
        )
    lines.extend([
        "",
        "GRID RULES: 16:9 4x2 grid with clean thin borders, ZERO subtitle overlays, ZERO text labels or numbers printed on any panel, exact same outfit/lighting/setting across all 8 panels.",
        f"Color & Realism Law: {suffix}",
    ])
    return "\n".join(lines) + "\n"


def _register_description(sub_archetype: str) -> str:
    if sub_archetype == "gf_warmth_asmr":
        return (
            "CALM 2/5 Soft Intimate Register — warm, quiet, unhurried late-night girlfriend cadence "
            "(clearly voiced and gentle, understated natural brow/eye warmth, tiny unguarded half-smile, "
            "ZERO theatrical over-acting and ZERO literal word-pointing)."
        )
    if sub_archetype == "fast_rant":
        return (
            "HYPED/NATURAL 4.5/5 Fast-Paced Animated Rant — lively, sharp-tongued 21yo American college girl "
            "talking fast like spilling tea on FaceTime; brisk conversational tempo, expressive brows, tiny scoff-laugh, "
            "never flat or staged screaming."
        )
    return (
        "NATURAL 3.5/5 Playful Conversational Register — warm, cheeky, genuinely engaged 21yo American college girl "
        "with natural eyebrow shifts, subtle glance break, and relaxed human rhythm."
    )


def build_video_prompt(
    spec: Dict[str, Any],
    identity_anchor: str,
    use_elevenlabs_v4: bool = False,
    camera_preset: str = "",
) -> str:
    engine = spec["engine"]
    family = spec["family"]
    sub = spec["sub_archetype"]
    sl = spec["scene_lock"]
    pfx = spec["post_fx"]
    beats = spec["beats"]
    preset = _resolve_camera_preset(spec, camera_preset)
    preset_vid_rule = CAMERA_PRESET_RULES[preset]["video"]
    cam_mode = _detect_camera_mode(sl, beats)
    clean_wardrobe = _sanitize_wardrobe(sl["wardrobe"])
    clean_props = _sanitize_props(sl.get("props"))
    props_str = ", ".join(clean_props) if clean_props else "none"
    clean_setting = _sanitize_setting_and_lighting(sl["us_setting"], cam_mode)
    clean_lighting = _sanitize_setting_and_lighting(sl["lighting"], cam_mode)
    is_silent = family == "D_visual_sfx_loop" or pfx.get("audio_mode") == "silent_plus_sfx_captions"

    # skit-god Workflow A: Uncut 1-Shot Moving POV (Family B -> Wan 3.0 ONLY; Seedance permanently banned!)
    if family == "B_offcam_pov":
        iphone_audio_block = _render_real_iphone_mic_block(clean_setting)
        lines = [
            f"[WAN 3.0 UNCUT 1-SHOT POV | model=\"wan3_0\" | 480p DRAFT FIRST -> 720p PROD (enable_thinking=true, generate_audio=true) | PRESET={preset} | {spec['duration_sec']}s | {spec['reel_id']} | {family}]",
            "REFERENCE BINDING (skit-god Workflow A — Wan 3.0 ONLY, Seedance PERMANENTLY BANNED):",
            "- @Image1 = Verified Neutral 9:16 Opening Frame (Camera-Side Geometry Lock: camera stands on the EXACT same side of the room/space as the source).",
            f"- @Image2 = Scarlett Primary Face Ref ({SCARLETT_FACE_REF_ID}).",
            f"- @Image3 = Scarlett 6-Panel Sheet ({SCARLETT_6PANEL_ID}) — DO NOT copy @Image3's white tank top, blue jeans, or studio background.",
            f"Scene Lock: {clean_setting}. Wardrobe: {clean_wardrobe}. Lighting: {clean_lighting}. Props: {props_str}.",
            f"CAMERA PRESET ({preset}): {preset_vid_rule}",
            "CAMERA & DIRECTING LOCK: Open on the exact framing, pose, wardrobe, lighting, and setting of @Image1. Single uninterrupted handheld POV take, NO cuts, camera is ALIVE with natural first-person movement, lock chest-up end framing (never extreme face macro). 100% native phone/glasses mic audio, ZERO background music, ZERO studio TTS.",
            "OFF-CAMERA LIP LOCK: When any [OFF-CAM GUY] voice speaks, Scarlett's mouth stays CLOSED while she reacts silently with her eyes and expression.",
            "",
            "SECOND-BY-SECOND TIMELINE:",
        ]
        for b in beats:
            parts = [f"[{b['t']}] @Image1: {b['visual_action']}"]
            if b["camera_move"]:
                parts.append(f"Camera: {b['camera_move']}.")
            if b["spoken"]:
                parts.append(f"Dialogue: {{{b['spoken']}}}")
            if b["sfx"]:
                parts.append(f"<{b['sfx']}>")
            lines.append(" ".join(parts))
        lines.extend([
            "",
            f"FULL VERBATIM SPOKEN SCRIPT ({spec['word_count']} words, target {spec['target_wps']} w/s):",
            f"{{{spec['spoken_script']}}}",
            "",
            iphone_audio_block,
            "QUALITY LOCK: avoid jitter, avoid identity drift, avoid bent limbs, avoid extra people.",
            UGC_NEGATIVE_TAIL,
        ])
        return "\n".join(lines) + "\n"

    # skit-god Workflow B: Complex / Multi-Person / Whip-Pan / Multi-Cut Skit (Family C -> Wan 3.0 480p Hybrid 5-Slot first!)
    if family == "C_two_person_banter" or engine == "wan3_720p_hybrid_storyboard":
        lines = [
            f"[WAN 3.0 HYBRID 5-SLOT | 480p DRAFT FIRST -> 720p PROD (enable_thinking=true, generate_audio=true) | {spec['duration_sec']}s | {spec['reel_id']} | {family}]",
            "EXACT 5-SLOT REFERENCE ORDER (skit-god Workflow B):",
            "- @Image1 = Full-Res 9:16 Neutral Scarlett First Frame (locks 00:00 face, outfit, lighting, background).",
            f"- @Image2 = Scarlett Primary Face Ref ({SCARLETT_FACE_REF_ID}).",
            f"- @Image3 = Scarlett 6-Panel Multi-Angle Sheet ({SCARLETT_6PANEL_ID}) — DO NOT copy @Image3's white tank top, blue jeans, or studio background.",
            "- @Image4 = 16:9 4x2 8-Panel Storyboard Sheet — story, whip-pan/cut blocking, poses, and co-star guide ONLY; DO NOT use @Image4's face for the woman!",
            f"- @Audio1 = Scarlett Voice-ID Timbre ({SCARLETT_TIMBRE_AUDIO_ID}) — strictly for female voice timbre ONLY; DO NOT copy @Audio1's words, timing, or delivery.",
            f"Scene Lock: {clean_setting}. Wardrobe: {clean_wardrobe}. Lighting: {clean_lighting}. Props: {props_str}.",
            "DIRECTING & SOUND LOCK: 100% native room/street audio (NO studio TTS, NO background music unless diegetic). Use Start -> Action -> End per beat, Listener Reaction Cuts on punchlines, and Off-Camera Lip Lock (her mouth stays closed whenever the other person speaks). NEVER refer to 'panel 1, panel 2' — direct chronologically in seconds.",
            "",
            "SECOND-BY-SECOND TIMELINE:",
        ]
        for b in beats:
            parts = [f"[{b['t']}] {b['visual_action']}"]
            if b["camera_move"]:
                parts.append(f"| Camera: {b['camera_move']}")
            if b["spoken"]:
                parts.append(f"| Dialogue: \"{b['spoken']}\"")
            if b["sfx"]:
                parts.append(f"| Diegetic SFX: {b['sfx']}")
            lines.append(" ".join(parts))
        lines.extend([
            "",
            f"EXACT VERBATIM SPOKEN SCRIPT ({spec['word_count']} words, target {spec['target_wps']} w/s):",
            f"\"{spec['spoken_script']}\"",
            "",
            UGC_NEGATIVE_TAIL,
        ])
        return "\n".join(lines) + "\n"

    # visual-edit-god v1.0: Family D Silent Visual / Timed-Caption Loop (`generate_audio: false`, 480p test first)
    if is_silent:
        p1_silent = (
            f"[WAN 3.0 SILENT VISUAL LOOP | 480p DRAFT FIRST | generate_audio=false | {spec['duration_sec']}s | {spec['reel_id']} | {family}]\n"
            f"@Image1 is a multi-view identity sheet defining only the young woman's face, hazel eyes, honey-blonde wispy bangs, "
            f"and proportions; its layout, white tank top, blue jeans, and studio background are NOT the scene. "
            f"@Image2 defines the exact {clean_setting}, {clean_wardrobe}, {clean_lighting}, and locked-off framing. "
            f"SILENT VISUAL PERFORMANCE (generate_audio=false): ZERO spoken dialogue, ZERO lip-sync, ZERO on-screen text baked by video model "
            f"(timed captions + free Epidemic Sound SFX will be burned deterministically in Windows FFmpeg after 1fps fingertip coordinate tracking)."
        )
        beat_lines = [f"- [{b['t']}] {_strip_conflicting_camera_words(b['visual_action'], cam_mode)}" for b in beats]
        return "\n\n".join([
            p1_silent,
            "Framing & Hand-Count Lock: Locked-off stationary frame matching @Image2 throughout; zero camera zoom snaps, zero extra hands or limbs, crisp readable fingertip pointing / micro-expressions.",
            "SECOND-BY-SECOND SILENT MICRO-ACTING TIMELINE:\n" + "\n".join(beat_lines),
            UGC_NEGATIVE_TAIL,
        ]) + "\n"

    # Proven Wan 3.0 prompt_only + UGC Craft Prompt Structure (`@Image1 / @Image2`, ZERO driving video)
    # Default: 100% Native wan3_0 iPhone-Mic Room Audio (elevenlabs_v4 strictly opt-in via --use-elevenlabs-v4)
    pfx_use_el = bool(use_elevenlabs_v4 or pfx.get("use_elevenlabs_v4") or pfx.get("audio_mode") == "elevenlabs_v4")
    framing_phrase = (
        "locked-off stationary propped camera framing"
        if cam_mode == "STATIC"
        else "steady arm's-length handheld front-camera framing"
    )
    if not is_silent:
        if pfx_use_el:
            audio_binding = (
                " @Audio1 is this take's spoken performance reference (opt-in ElevenLabs v4): exact Scarlett voice, words, delivery, pace, "
                "and pauses. Generate the presenter's audible speech and synchronized mouth movements following @Audio1. "
                "Speak the line once, without rewriting, adding, or repeating words."
            )
        else:
            audio_binding = (
                " 100% NATIVE WAN 3.0 IPHONE-MIC ROOM AUDIO (generate_audio=true, NO studio TTS, NO ElevenLabs dubbing, "
                "NO background music, ZERO driving video): generate Scarlett's natural relaxed 21yo American college-girl voice "
                "directly inside wan3_0 matching the exact room/car iPhone microphone acoustics, natural breaths, and synchronized "
                "lip movements. Speak the exact verbatim script once, without rewriting, adding, or repeating words.\n\n"
                + _render_real_iphone_mic_block(clean_setting)
            )
    else:
        audio_binding = (
            " SILENT VISUAL PERFORMANCE: NO spoken dialogue and NO background music; natural quiet ambient room tone only "
            "(SFX and timed captions will be layered in FFmpeg post)."
        )

    p1_binding = (
        f"[WAN 3.0 PROMPT_ONLY 1:1 | model=\"wan3_0\" | PRESET={preset} | ZERO DRIVING VIDEO | {'OPT-IN ELEVENLABS V4' if pfx_use_el else '100% NATIVE IPHONE-MIC ROOM AUDIO'} | {spec['duration_sec']}s | {spec['reel_id']} | {family}]\n"
        f"EXPLICIT MODEL GUARD: {FAMILY_A_EXPLICIT_MODEL_GUARD}\n"
        f"Camera Preset ({preset}): {preset_vid_rule}\n"
        f"@Image1 is a multi-view identity sheet defining only the young woman's face, hazel eyes, honey-blonde wispy bangs, "
        f"and proportions; its layout, white tank top, blue jeans, and studio background are NOT the scene. "
        f"@Image2 defines the exact {clean_setting}, {clean_wardrobe}, {clean_lighting}, and {framing_phrase}.{audio_binding}"
    )

    if cam_mode == "STATIC":
        p2_framing = (
            "Framing & Background Lock: Single continuous unbroken vertical take matching @Image2 throughout on a "
            "locked-off static camera — absolutely static, zero camera movement of any kind, NO camera zoom snaps, "
            "NO backward/forward framing jumps, NO pans, NO cuts, NO shake, NO wobble, NO drift. "
            "Background stays 100% consistent throughout. 23mm-wide phone look, deep focus."
        )
        p3_hands = (
            f"Hand-Count Lock: Both arms stay natural inside or below frame (neither arm EVER extends toward the lens "
            f"to grab or hold the camera; maximum two hands ever visible; zero extra hands or limbs; props: {props_str}). "
            "Keep gestures understated and natural — NEVER literally mime or point out spoken words like a flight attendant."
        )
    else:
        p2_framing = (
            "Framing & Background Lock: Single continuous unbroken vertical handheld front-facing selfie take matching "
            "@Image2 throughout with only slight natural handheld micro-shake from her grip. NO camera pans, NO cuts, "
            "NO zoom snaps, NO jumps, and the background stays 100% consistent throughout. 23mm-wide lens look, deep focus, "
            "mild edge distortion (never fisheye)."
        )
        p3_hands = (
            f"Hand-Count Lock: Her left hand stays parked off-frame steadying the framing the entire clip; her right hand "
            f"stays relaxed or makes at most ONE brief natural casual gesture (maximum one free hand ever visible in frame; "
            f"zero extra hands or limbs; props: {props_str})."
        )

    beat_lines = []
    for b in beats:
        vis = _strip_conflicting_camera_words(b["visual_action"], cam_mode)
        if b["spoken"] and not is_silent:
            beat_lines.append(f"- [{b['t']}] On \"{b['spoken']}\": {vis}")
        else:
            beat_lines.append(f"- [{b['t']}] {vis}")

    p4_perf_lines = [
        f"Delivery & Energy ({_register_description(sub)}):",
        "Frame 1 opens ALREADY MID-MOTION (soft natural shift/breath at 0.1s — never frozen), staying completely natural and unscripted.",
        *beat_lines,
        "Finish speaking cleanly with at least a 1.0s relaxed closed-lip quiet settle and warm steady eye contact at the end so final syllables never clip.",
    ]
    if spec.get("production_mode") == "winner_milk" and isinstance(spec.get("winner_milk"), dict):
        wm = spec["winner_milk"]
        ch = (wm.get("changed_variables") or [""])[0]
        p4_perf_lines.append(
            f"WINNER MILKING 1-VARIABLE GUARD (R-WINNER-RECYCLE V{wm.get('variant_index')} | axis={wm.get('axis')}): "
            f"Change ONLY '{ch}'; lock winning desire, pacing, and all other elements of {wm.get('winner_reel_id')} unchanged."
        )
    if not is_silent:
        script_mode_label = (
            "following @Audio1 word-for-word"
            if pfx_use_el
            else "100% native wan3_0 iPhone-mic room audio, verbatim word-for-word"
        )
        p4_perf_lines.extend([
            "",
            f"EXACT VERBATIM SPOKEN SCRIPT ({spec['word_count']} words, {script_mode_label}):",
            f"\"{spec['spoken_script']}\"",
        ])

    return "\n\n".join([
        p1_binding,
        p2_framing,
        p3_hands,
        "\n".join(p4_perf_lines),
        UGC_NEGATIVE_TAIL,
    ]) + "\n"


def build_post_fx_json(spec: Dict[str, Any], use_elevenlabs_v4: bool = False, camera_preset: str = "") -> Dict[str, Any]:
    pfx = spec["post_fx"]
    sl = spec.get("scene_lock") or {}
    preset = _resolve_camera_preset(spec, camera_preset)
    cam_mode = _detect_camera_mode(sl, spec.get("beats") or [])
    is_silent = spec["family"] == "D_visual_sfx_loop" or pfx.get("audio_mode") == "silent_plus_sfx_captions"
    el_enabled = bool(
        (use_elevenlabs_v4 or pfx.get("use_elevenlabs_v4") or pfx.get("audio_mode") == "elevenlabs_v4")
        and spec["family"] == "A_talking_head"
        and not is_silent
    )
    prod_mode = str(spec.get("production_mode") or "").strip().lower()
    posting_surface = "trial_reel" if prod_mode == "winner_milk" else "normal_reel"
    out: Dict[str, Any] = {
        "reel_id": spec["reel_id"],
        "production_mode": prod_mode or "legacy_original",
        "posting_surface": posting_surface,
        "family": spec["family"],
        "engine": spec["engine"],
        "camera_preset": preset,
        "video_model": "wan3_0" if spec["family"] == "A_talking_head" else (
            "seedance_2_5" if spec["engine"] == "seedance_2_5_720p" else "wan3_0"
        ),
        "explicit_model_guard": FAMILY_A_EXPLICIT_MODEL_GUARD if spec["family"] == "A_talking_head" else (
            "Always pass explicit model parameter on generate_video; never submit bare quote_ref without explicit model."
        ),
        "gen_mode": "prompt_only",
        "video_references_sent": False,
        "verbatim_1to1": bool(spec.get("verbatim_1to1", False)),
        "draft_first_480p": True,
        "camera_mode": cam_mode,
        "duration_sec": spec["duration_sec"],
        "audio_mode": pfx["audio_mode"],
        "native_iphone_room_audio": (not is_silent) and (not el_enabled),
        "audio_first_elevenlabs_v4": el_enabled,
        "skit_native_timbre_only": spec["family"] in ("B_offcam_pov", "C_two_person_banter"),
        "locked_creator_assets": {
            "image1_6panel_id": SCARLETT_6PANEL_ID,
            "face_ref_id": SCARLETT_FACE_REF_ID,
            "scarlett_voice_element_id": SCARLETT_VOICE_ELEMENT_ID,
            "skit_timbre_audio_id": SCARLETT_TIMBRE_AUDIO_ID,
            "elevenlabs_backup_voice_id": SCARLETT_ELEVENLABS_BACKUP_VOICE_ID,
        },
        "hard_trim_sec": pfx["hard_trim_sec"],
        "sfx_overlays": pfx["sfx_overlays"],
        "timed_captions": pfx["timed_captions"],
        "repurpose_clean": bool(pfx.get("repurpose_clean", True)),
        "ffmpeg_pipeline": {
            "trim_to_sec": pfx["hard_trim_sec"],
            "strip_native_audio": pfx["audio_mode"] == "silent_plus_sfx_captions",
            "apply_sfx_overlays": len(pfx["sfx_overlays"]) > 0,
            "burn_timed_captions": len(pfx["timed_captions"]) > 0,
            "overlay_skin": "snapchat-bar" if preset == "snapchat_bar" else "none",
            "bar_y_frac": 0.55 if preset == "snapchat_bar" else None,
            "run_repurpose_scrub": bool(pfx.get("repurpose_clean", True)),
        },
    }
    if is_silent:
        out["visual_edit_god"] = {
            "generate_audio": False,
            "fontfile": "C\\:/Windows/Fonts/arialbd.ttf",
            "track_rendered_1fps_coordinates": True,
            "epidemic_sfx_mcp": "higgsfield_higgsfield/search_sound_effects",
            "target_lufs": -14.2,
            "true_peak_dbtp": -1.0,
            "strip_metadata": True,
        }
    if prod_mode == "winner_milk" and isinstance(spec.get("winner_milk"), dict):
        out["winner_milk"] = spec["winner_milk"]
    return out


def build_ig_post_json(spec: Dict[str, Any], camera_preset: str = "") -> Dict[str, Any]:
    preset = _resolve_camera_preset(spec, camera_preset)
    prod_mode = str(spec.get("production_mode") or "").strip().lower()
    out_ig: Dict[str, Any] = {
        "reel_id": spec["reel_id"],
        "production_mode": prod_mode or "legacy_original",
        "posting_surface": "trial_reel" if prod_mode == "winner_milk" else "normal_reel",
        "caption": spec["ig_caption"],
        "family": spec["family"],
        "sub_archetype": spec["sub_archetype"],
        "camera_preset": preset,
        "source_id": spec["source_id"],
        "heat_level": spec["heat_level"],
        "engine": spec["engine"],
        "video_model": "wan3_0" if spec["family"] == "A_talking_head" else (
            "seedance_2_5" if spec["engine"] == "seedance_2_5_720p" else "wan3_0"
        ),
        "duration_sec": spec["duration_sec"],
        "estimated_credits": schema.estimate_credits(spec["engine"], spec["duration_sec"]),
    }
    if prod_mode == "winner_milk" and isinstance(spec.get("winner_milk"), dict):
        out_ig["winner_milk"] = spec["winner_milk"]
    return out_ig


def build_verbatim_spec_from_blueprint(bp: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically build a 1:1 prompt_only ReelSpec preserving exact source spoken words verbatim.

    Applies market-backgrounds Anti-Slop defaults for Family A (BG-03/BG-04 dim shadowed bedroom or BG-01 night car,
    tight chest-up slightly off-center casual iPhone framing, max 1 subtle US cue, explicit model='wan3_0',
    100% native wan3_0 iPhone-mic room audio, ZERO driving video).
    """
    src_id = str(bp.get("id") or bp.get("source_id") or "src_unknown").strip()
    verbatim = str(bp.get("verbatim_transcript") or bp.get("spoken_script") or "").strip()
    family = str(bp.get("family") or "A_talking_head").strip()
    if family not in schema.VALID_FAMILIES:
        family = "A_talking_head"
    sub = str(bp.get("sub_archetype") or ("visual_sfx_loop" if family == "D_visual_sfx_loop" else "fast_rant")).strip()
    raw_dur = bp.get("source_duration_sec") or bp.get("duration_sec") or 10
    try:
        raw_dur_f = float(raw_dur)
        dur_int = 10 if raw_dur_f <= 12.0 else 15
    except Exception:
        raw_dur_f = 10.0
        dur_int = 10
    hard_trim_sec = round(min(max(raw_dur_f, 3.0), float(dur_int)), 2)

    cam_raw = str(bp.get("camera_tier") or bp.get("camera_mode") or "").lower()
    is_static = any(k in cam_raw for k in ("static", "propped", "stationary", "tripod", "locked-off"))
    camera_tier = "Tier 2 Propped Static (NOT a selfie)" if is_static else "Tier 3 Front-Cam Selfie"

    bg_hint = f"{bp.get('bg_preset', '')} {bp.get('us_setting', '')} {bp.get('setting_hint', '')}".lower()
    use_bg01_car = ("bg-01" in bg_hint or "night car" in bg_hint or "car cabin" in bg_hint)

    default_setting = FAMILY_A_DEFAULT_BG01_SETTING if use_bg01_car else FAMILY_A_DEFAULT_BG03_SETTING
    default_lighting = FAMILY_A_DEFAULT_BG01_LIGHTING if use_bg01_car else FAMILY_A_DEFAULT_BG03_LIGHTING

    us_setting = str(bp.get("us_setting") or "").strip() or default_setting
    # Max 1 subtle US cue: US-ATT-02 collegiate top carries the US signal cleanly with zero stacked props
    wardrobe = str(bp.get("wardrobe") or "").strip() or (
        "US-ATT-02 faded gray FIU varsity crewneck sweatshirt, dainty thin silver cross pendant necklace"
    )
    lighting = str(bp.get("lighting") or "").strip() or default_lighting
    props = bp.get("props") if isinstance(bp.get("props"), list) else []
    neutral_frame_0 = str(bp.get("neutral_frame_0") or "").strip() or FAMILY_A_DEFAULT_FRAMING_NF0

    beats_in = bp.get("beats") if isinstance(bp.get("beats"), list) and len(bp.get("beats")) >= 2 else None
    if beats_in:
        beats = beats_in
    else:
        words = verbatim.split()
        mid = max(1, len(words) // 2)
        part1 = " ".join(words[:mid]).strip()
        part2 = " ".join(words[mid:]).strip()
        t_mid = round(dur_int * 0.45, 1)
        beats = [
            {
                "t": f"0.0s-{t_mid}s",
                "spoken": part1,
                "visual_action": "Opens already mid-motion with a natural breath and direct eye contact, speaking casually with understated brow movement.",
                "camera_move": "Locked-off stationary frame" if is_static else "Steady arm's-length handheld front-camera framing",
                "storyboard_panel": 1,
                "sfx": "",
            },
            {
                "t": f"{t_mid}s-{float(dur_int):.1f}s",
                "spoken": part2,
                "visual_action": "Delivers the payoff naturally with a subtle amused glance and relaxes into a 1.0s quiet closed-lip settle at the end.",
                "camera_move": "Locked-off stationary frame" if is_static else "Steady arm's-length handheld front-camera framing",
                "storyboard_panel": 2,
                "sfx": "",
            },
        ]

    wc = schema.count_spoken_words(verbatim)
    wps = round(wc / max(float(dur_int), 1.0), 2)
    return {
        "reel_id": f"verbatim_1to1_{src_id}",
        "source_id": src_id,
        "family": family,
        "sub_archetype": sub,
        "engine": "wan3_720p_to_wavespeed_1080p" if family == "A_talking_head" else schema.default_engine_for_family(family),
        "video_model": "wan3_0" if family == "A_talking_head" else (
            "seedance_2_5" if schema.default_engine_for_family(family) == "seedance_2_5_720p" else "wan3_0"
        ),
        "duration_sec": dur_int,
        "heat_level": str(bp.get("heat_level") or "playful_tease"),
        "gen_mode": "prompt_only",
        "verbatim_1to1": True,
        "scene_lock": {
            "us_setting": us_setting,
            "wardrobe": wardrobe,
            "camera_tier": camera_tier,
            "lighting": lighting,
            "neutral_frame_0": neutral_frame_0,
            "props": props,
        },
        "beats": beats,
        "spoken_script": verbatim,
        "word_count": wc,
        "target_wps": wps,
        "why_it_converts_ofm": str(bp.get("why_it_converts_ofm") or "1:1 verbatim market recreation in prompt_only mode with zero driving video"),
        "post_fx": {
            "audio_mode": schema.default_audio_mode_for_family(family),
            "hard_trim_sec": hard_trim_sec,
            "sfx_overlays": bp.get("sfx_overlays") or [],
            "timed_captions": bp.get("timed_captions") or [],
            "repurpose_clean": True,
        },
        "ig_caption": str(bp.get("ig_caption") or bp.get("source_caption") or "be honest").strip(),
    }


def compile_single_spec(
    raw_spec: Dict[str, Any],
    out_root: str,
    identity_anchor: Optional[str] = None,
    record_scenario: bool = False,
    use_elevenlabs_v4: bool = False,
    camera_preset: str = "",
    production_mode: str = "",
) -> Dict[str, Any]:
    """Compile a single ReelSpec dict into `out_root/<reel_id>/`. Returns manifest of written files."""
    spec = schema.normalize_reel_spec(raw_spec)
    preset = _resolve_camera_preset(raw_spec, camera_preset)
    spec["camera_preset"] = preset
    eff_mode = str(production_mode or raw_spec.get("production_mode") or spec.get("production_mode") or "").strip().lower()
    if eff_mode:
        spec["production_mode"] = eff_mode
    if isinstance(raw_spec.get("winner_milk"), dict):
        spec["winner_milk"] = json.loads(json.dumps(raw_spec["winner_milk"]))
    if raw_spec.get("rv_id"):
        spec["rv_id"] = str(raw_spec["rv_id"]).strip().upper()
    if raw_spec.get("source_code"):
        spec["source_code"] = str(raw_spec["source_code"]).strip()
    if raw_spec.get("verbatim_1to1"):
        spec["verbatim_1to1"] = True
    if raw_spec.get("gen_mode"):
        spec["gen_mode"] = str(raw_spec["gen_mode"])
    anchor = identity_anchor or load_identity_anchor()
    reel_id = spec["reel_id"] or f"reel_{spec['source_id']}"
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", reel_id)
    job_dir = os.path.join(out_root, safe_id)
    os.makedirs(job_dir, exist_ok=True)

    written: Dict[str, str] = {}
    pfx = spec.get("post_fx") or {}
    el_enabled = bool(
        (use_elevenlabs_v4 or pfx.get("use_elevenlabs_v4") or pfx.get("audio_mode") == "elevenlabs_v4")
        and spec["family"] == "A_talking_head"
    )

    # 1. reel_spec.json
    p_spec = os.path.join(job_dir, "reel_spec.json")
    with open(p_spec, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
    written["reel_spec.json"] = p_spec

    # 2. first_frame_prompt.txt
    p_ff = os.path.join(job_dir, "first_frame_prompt.txt")
    with open(p_ff, "w", encoding="utf-8") as f:
        f.write(build_first_frame_prompt(spec, anchor, camera_preset=preset))
    written["first_frame_prompt.txt"] = p_ff

    # 3. elevenlabs_v4.json (STRICTLY OPT-IN via --use-elevenlabs-v4; Family A defaults to 100% Native wan3_0 iPhone-Mic Room Audio)
    if el_enabled and str(spec.get("spoken_script") or "").strip():
        p_el = os.path.join(job_dir, "elevenlabs_v4.json")
        with open(p_el, "w", encoding="utf-8") as f:
            json.dump(build_elevenlabs_v4_json(spec), f, indent=2, ensure_ascii=False)
        written["elevenlabs_v4.json"] = p_el

    # 4. storyboard_prompt.txt (Family B/C or hybrid_storyboard/seedance)
    needs_storyboard = (
        spec["family"] in ("B_offcam_pov", "C_two_person_banter")
        or spec["engine"] in ("wan3_720p_hybrid_storyboard", "seedance_2_5_720p")
    )
    if needs_storyboard:
        p_sb = os.path.join(job_dir, "storyboard_prompt.txt")
        with open(p_sb, "w", encoding="utf-8") as f:
            f.write(build_storyboard_prompt(spec, anchor))
        written["storyboard_prompt.txt"] = p_sb

    # 5. video_prompt.txt
    p_vid = os.path.join(job_dir, "video_prompt.txt")
    with open(p_vid, "w", encoding="utf-8") as f:
        f.write(build_video_prompt(spec, anchor, use_elevenlabs_v4=el_enabled, camera_preset=preset))
    written["video_prompt.txt"] = p_vid

    # 6. post_fx.json
    p_pfx = os.path.join(job_dir, "post_fx.json")
    with open(p_pfx, "w", encoding="utf-8") as f:
        json.dump(build_post_fx_json(spec, use_elevenlabs_v4=el_enabled, camera_preset=preset), f, indent=2, ensure_ascii=False)
    written["post_fx.json"] = p_pfx

    # 7. ig_post.json
    p_ig = os.path.join(job_dir, "ig_post.json")
    with open(p_ig, "w", encoding="utf-8") as f:
        json.dump(build_ig_post_json(spec, camera_preset=preset), f, indent=2, ensure_ascii=False)
    written["ig_post.json"] = p_ig

    if record_scenario:
        schema.record_used(spec)

    return {
        "reel_id": reel_id,
        "production_mode": spec.get("production_mode") or "legacy_original",
        "posting_surface": "trial_reel" if spec.get("production_mode") == "winner_milk" else "normal_reel",
        "source_id": spec["source_id"],
        "family": spec["family"],
        "engine": spec["engine"],
        "camera_preset": preset,
        "audio_mode": "elevenlabs_v4_opt_in" if el_enabled else "native_wan3_iphone_room_audio",
        "verbatim_1to1": bool(spec.get("verbatim_1to1", False)),
        "job_dir": job_dir,
        "files": written,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="God Reels Compiler v6.5 — Deterministic Local 3-Mode prompt_only Compiler ($0)")
    ap.add_argument("specs_path", help="Path to single ReelSpec JSON, batch JSON, or blueprints JSON (with --verbatim-from-blueprint)")
    ap.add_argument("--out", required=True, help="Output directory root")
    ap.add_argument("--blueprints", default="", help="Optional blueprints.json for pre-compile gate check")
    ap.add_argument(
        "--production-mode",
        choices=list(schema.VALID_PRODUCTION_MODES),
        default="",
        help="Production mode: copy_verbatim | original_30 | winner_milk",
    )
    ap.add_argument(
        "--camera-preset",
        choices=list(CAMERA_PRESET_RULES.keys()),
        default="",
        help="Camera/wrapper preset injecting ONLY that preset's physics/wrapper rules (zero prompt bloat)",
    )
    ap.add_argument("--use-elevenlabs-v4", action="store_true", help="Opt-in ElevenLabs v4 studio dubbing for Family A (default: 100% native wan3_0 iPhone-mic room audio)")
    ap.add_argument("--verbatim-from-blueprint", action="store_true", help="1:1 market recreation mode: preserve exact source spoken words verbatim with ZERO driving video")
    ap.add_argument("--skip-gate", action="store_true", help="Compile even if gate has failures (not recommended)")
    ap.add_argument("--record-used", action="store_true", help="Record compiled specs into references/used_scenarios.json")
    args = ap.parse_args()

    with open(args.specs_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    effective_mode = args.production_mode or ("copy_verbatim" if args.verbatim_from_blueprint else "")

    bp_map = gate.load_blueprints_map(args.blueprints or None)
    if args.verbatim_from_blueprint:
        raw_items = (
            payload if isinstance(payload, list)
            else payload.get("blueprints", payload.get("specs", payload.get("reels", [payload])))
        )
        specs = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            if "scene_lock" in item and "reel_id" in item:
                # Existing ReelSpec: lock spoken_script verbatim from matching blueprint if available
                s_copy = json.loads(json.dumps(item))
                src_id = str(s_copy.get("source_id") or "")
                if src_id and src_id in bp_map and bp_map[src_id].get("verbatim_transcript"):
                    s_copy["spoken_script"] = str(bp_map[src_id]["verbatim_transcript"]).strip()
                s_copy["verbatim_1to1"] = True
                s_copy["gen_mode"] = "prompt_only"
                s_copy["production_mode"] = effective_mode or "copy_verbatim"
                specs.append(s_copy)
            else:
                built = build_verbatim_spec_from_blueprint(item)
                built["production_mode"] = effective_mode or "copy_verbatim"
                specs.append(built)
    else:
        specs = gate.extract_specs_list(payload)
        if effective_mode:
            for s in specs:
                s["production_mode"] = effective_mode

    if args.camera_preset:
        for s in specs:
            s["camera_preset"] = args.camera_preset

    anchor = load_identity_anchor()
    reports = gate.gate_batch(
        specs,
        bp_map,
        allow_verbatim=args.verbatim_from_blueprint,
        production_mode=effective_mode,
    )

    compiled: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    for s, rep in zip(specs, reports):
        if not rep["gate_passed"] and not args.skip_gate:
            rejected.append({"reel_id": rep["reel_id"], "hard_fails": rep["hard_fails"]})
            continue
        manifest = compile_single_spec(
            s,
            args.out,
            identity_anchor=anchor,
            record_scenario=args.record_used,
            use_elevenlabs_v4=args.use_elevenlabs_v4,
            camera_preset=args.camera_preset,
            production_mode=effective_mode,
        )
        manifest["gate_report"] = rep
        compiled.append(manifest)

    summary = {
        "total": len(specs),
        "compiled_count": len(compiled),
        "rejected_count": len(rejected),
        "out_root": os.path.abspath(args.out),
        "compiled": compiled,
        "rejected": rejected,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if len(rejected) == 0 and len(compiled) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
