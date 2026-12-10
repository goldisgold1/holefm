#!/usr/bin/env python3
"""God Reels Compiler v6.0 — Deterministic Local ReelSpec Gate ($0 API).

Validates any ReelSpec v1 (or batch JSON) against:
  1. Canonical ReelSpec v1 schema structure
  2. Sub-archetype word-count / implied w/s bounds
  3. 0 4-gram overlap against source verbatim_transcript
  4. 0 banned Word-1 openers
  5. 0 AI slop terms (loaded from references/ig_slop_lexicon.json), 0 em-dashes, 0 curly quotes, 0 cute 2-word taglines
  6. 0 raw banned explicit anatomy nouns (keeps 100% of IG-safe spicy bedroom / toxic baddie / ASMR OFM heat!)
  7. 0 hyper-local Miami spoken landmarks
  8. Wan 3.0 / Seedance Renderability Gate (rejects tiny readable phone text, juggling/handoffs, mirror-reflection speaking, or 2+ speaking actors in Family A)

CLI:
  python reel_spec_gate.py <spec_or_batch.json> --blueprints <blueprints.json>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import reel_spec_schema as schema

SLOP_LEXICON_PATH = os.path.normpath(os.path.join(HERE, "..", "references", "ig_slop_lexicon.json"))

# Implied w/s bounds per sub-archetype
WPS_BOUNDS: Dict[str, Tuple[float, float]] = {
    "fast_rant": (3.0, 4.0),
    "double_meaning_cutoff": (2.4, 3.7),
    "binary_comment_trap": (2.4, 3.7),
    "innocent_confession": (2.4, 3.7),
    "gf_warmth_asmr": (1.5, 2.5),
    "offcam_pov_skit": (2.0, 4.0),
    "two_person_banter": (2.0, 4.0),
    "visual_sfx_loop": (0.0, 0.8),
}

BANNED_WORD1_OPENERS = {
    "pov", "attention", "listen", "gentlemen", "fellas",
    "behold", "imagine", "picture", "unpopular",
}

BANNED_CUTE_2WORD_TAGLINES = (
    "your move",
    "good luck",
    "stay mad",
    "try me",
    "comment which",
    "comment below",
    "drop a comment",
    "tell me below",
    "pick one below",
)

# Formal uncontracted robot phrases + corny Wattpad/erotica/yoga-instructor prose
BANNED_WATTPAD_PHRASES = (
    "i do not",
    "i cannot",
    "i will not",
    "i have you",
    "you do not",
    "it does not",
    "savoring",
    "ride that stamina",
    "stamina",
    "soften your shoulders",
    "quiet life",
    "lose focus",
    "breathless",
    "intoxicating",
    "irresistible",
    "surrender",
    "temptation",
    "whispering softly",
    "comment which",
)

# ONLY ban raw explicit anatomy nouns / platform-ban tokens — NEVER ban spicy bedroom OFM phrasing!
BANNED_EXPLICIT_NOUNS = {
    "cock", "dick", "pussy", "cum", "cumming",
    "blowjob", "fuck", "fucking", "onlyfans", "nsfw",
}

# Hyper-local Miami spoken landmarks banned from spoken script
BANNED_MIAMI_LANDMARKS = (
    "pg5",
    "fiu parking",
    "i-95",
    "i 95",
    "calle ocho",
    "brickell",
    "wynwood",
)

CURLY_QUOTES = ("\u2018", "\u2019", "\u201c", "\u201d")

# Renderability red-flag regexes for single-shot Wan 3.0
UNRENDERABLE_PATTERNS = [
    (
        "tiny_readable_phone_text",
        re.compile(
            r"\b(?:tiny|readable|legible|zoom\s+in\s+on|shows?|holds?\s+up|flashes?)\b[^.]{0,40}\b(?:text\s+message|dm\s+screen|phone\s+screen|screen\s+text|notification\s+text|chat\s+screenshot|iphone\s+screen)\b"
            r"|\b(?:text\s+message|phone\s+screen|dm\s+screenshot|readable\s+text)\b[^.]{0,30}\b(?:readable|legible|clearly\s+visible|reads)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "juggling_or_complex_handoff",
        re.compile(
            r"\b(?:juggl(?:e|es|ing)|complex\s+object\s+handoff|passes?\s+back\s+and\s+forth|toss(?:es|ing)\s+keys|catches?\s+mid-?air|hands?\s+over\s+multiple)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "mirror_reflection_speaking",
        re.compile(
            r"\b(?:mirror\s+reflection|speaks?\s+(?:to|into|through)\s+(?:the\s+)?mirror|talking\s+into\s+(?:the\s+)?mirror|filming\s+(?:her\s+)?reflection\s+in\s+(?:the\s+)?mirror)\b",
            re.IGNORECASE,
        ),
    ),
]

FAMILY_A_MULTI_ACTOR_RE = re.compile(
    r"\b(?:second\s+actor|two\s+people\s+speaking|both\s+speaking|guy\s+walks?\s+into\s+frame|boyfriend\s+enters?\s+frame|two\s+actors?\s+in\s+frame|friend\s+replies?\s+on\s+camera)\b",
    re.IGNORECASE,
)

# Wan 3.0 safety: block explicit sexual hand-mimes in visual_action / neutral_frame_0
UNSAFE_GESTURE_RE = re.compile(
    r"\b(?:closed\s+fist\s+to\s+pursed\s+lips|fist-to-mouth|fist\s+to\s+mouth|oral\s+mime|sucking\s+gesture|stroking\s+gesture|jerking\s+gesture|masturbation\s+gesture)\b",
    re.IGNORECASE,
)

# Family A Anti-Slop Hard Gates (market-backgrounds Layer C + ugc_iphone_craft_bible.md)
_NEGATION_PREFIX_RE = re.compile(r"\b(?:no|zero|never|avoid|without|not)\b", re.IGNORECASE)

FAMILY_A_BANNED_PROP_STUFFING_RE = re.compile(
    r"\b(?:starbucks(?:\s+(?:cup|coffee|iced\s+coffee))?|logo-?facing\s+(?:starbucks|coffee|cup)|"
    r"open\s+amazon(?:\s+smile)?\s+box|symmetrical\s+bedside\s+lamp|corporate-?logo\s+wall|"
    r"staged\s+logo\s+props?)\b",
    re.IGNORECASE,
)

FAMILY_A_BANNED_MUGSHOT_WALL_RE = re.compile(
    r"\b(?:bright\s+(?:white\s+)?(?:drywall|wall|sunlit\s+dorm|casual\s+us\s+college\s+apartment\s+bedroom\s+in\s+daylight|airbnb)|"
    r"blinding\s+white\s+(?:drywall|wall)|white\s+popcorn\s+ceiling|airbnb\s+mugshot|"
    r"passport\s+(?:framing|mugshot|photo)|mugshot\s+framing|centered\s+composition|"
    r"straight-?on\s+(?:mugshot|passport|framing|portrait)|ring-?light)\b",
    re.IGNORECASE,
)

FAMILY_A_BANNED_STIFF_STANDING_RE = re.compile(
    r"\b(?:standing\s+straight(?:\s+at\s+attention)?|at\s+attention|stiff\s+standing|"
    r"stands?\s+stiffly|formal\s+pose|wide\s+full-?body\s+standing)\b",
    re.IGNORECASE,
)

FAMILY_A_US_ATTIRE_RE = re.compile(
    r"\b(?:us-att-0[1-4]|fiu|miami|florida|ucsb|varsity|collegiate|football\s+jersey|us\s+flag)\b",
    re.IGNORECASE,
)

FAMILY_A_STACKED_DORM_CUE_TOKENS = (
    ("starbucks_or_iced_coffee", re.compile(r"\b(?:starbucks|iced\s+coffee\s+cup)\b", re.IGNORECASE)),
    ("college_lanyard", re.compile(r"\b(?:college\s+lanyard|lanyard)\b", re.IGNORECASE)),
    ("us_wall_outlet", re.compile(r"\b(?:us\s+(?:wall|duplex|power)\s+outlet|duplex\s+power\s+outlet)\b", re.IGNORECASE)),
    ("white_drywall", re.compile(r"\b(?:white\s+drywall)\b", re.IGNORECASE)),
)


def _has_unnegated_match(rx: re.Pattern, text: str) -> Optional[str]:
    """Return first matched substring that is NOT immediately preceded by a negation word (no/zero/never/avoid/without)."""
    if not text:
        return None
    for m in rx.finditer(text):
        prefix = text[max(0, m.start() - 28) : m.start()]
        if _NEGATION_PREFIX_RE.search(prefix):
            continue
        return m.group(0).strip().lower()
    return None


VALID_CAMERA_PRESETS = (
    "direct_cam",
    "meta_glasses_pov",
    "third_person_pov",
    "snapchat_bar",
    "mic_interview",
)

WAN3_LOCKED_PRESETS = ("direct_cam", "snapchat_bar", "mic_interview")

# Legacy heuristic pin-counting is permanently retired; kept empty for backwards-compatible imports.
VALID_REEL_HEURISTICS: Tuple[str, ...] = ()

TENSION_KILLING_SIGNOFFS = (
    "anyway bye",
    "hope that helps",
    "have a good night",
    "thanks for listening",
    "thanks for watching",
    "that's all for today",
    "goodnight guys",
    "see you tomorrow",
)

_RV2_REEL_ID_RE = re.compile(r"(?:^|[_\-\s])rv[2-9]\d*(?:$|[_\-\s])", re.IGNORECASE)


def _resolve_production_mode(
    raw_spec: Optional[Dict[str, Any]] = None,
    allow_verbatim: bool = False,
    mode_override: str = "",
) -> str:
    raw = raw_spec if isinstance(raw_spec, dict) else {}
    if mode_override and str(mode_override).strip():
        return str(mode_override).strip().lower()
    raw_mode = str(raw.get("production_mode") or "").strip().lower()
    if raw_mode:
        return raw_mode
    if allow_verbatim or bool(raw.get("verbatim_1to1")):
        return "copy_verbatim"
    return ""


def _check_winner_milk(spec: Dict[str, Any], raw_spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """Validate R-WINNER-RECYCLE Trial-Reel 1-variable milking rules."""
    raw = raw_spec if isinstance(raw_spec, dict) else {}
    wm = raw.get("winner_milk") if isinstance(raw.get("winner_milk"), dict) else spec.get("winner_milk")
    if not isinstance(wm, dict):
        return ["winner_milk_missing_metadata"]
    fails: List[str] = []

    wid = str(wm.get("winner_reel_id") or "").strip()
    if not wid:
        fails.append("winner_milk_missing_winner_reel_id")

    v_idx = wm.get("variant_index")
    try:
        v_idx_int = int(v_idx)
    except (TypeError, ValueError):
        v_idx_int = -1
    if not (1 <= v_idx_int <= schema.WINNER_MILK_MAX_VARIANTS):
        fails.append(f"winner_milk_variant_index_out_of_range:{v_idx}")

    axis = str(wm.get("axis") or "").strip().lower()
    if axis not in schema.VALID_MILK_AXES:
        fails.append(f"winner_milk_invalid_axis:{axis or 'missing'}")

    changed = wm.get("changed_variables")
    if not isinstance(changed, list) or len([c for c in changed if str(c).strip()]) != 1:
        cnt = len(changed) if isinstance(changed, list) else 0
        fails.append(f"winner_milk_requires_exactly_1_changed_variable:{cnt}")

    surface = str(wm.get("posting_surface") or "").strip().lower()
    if surface != "trial_reel":
        fails.append(f"winner_milk_must_be_trial_reel:{surface or 'missing'}")

    if wm.get("daily_count") is not None:
        try:
            dc = int(wm.get("daily_count"))
        except (TypeError, ValueError):
            dc = 999
        if dc > schema.WINNER_MILK_MAX_PER_DAY or dc < 1:
            fails.append(f"winner_milk_exceeds_max_3_per_day:{wm.get('daily_count')}")

    pfx = spec.get("post_fx") if isinstance(spec.get("post_fx"), dict) else {}
    if not bool(pfx.get("repurpose_clean", False)):
        fails.append("winner_milk_requires_repurpose_clean")

    return fails


def _check_original_heuristics(spec: Dict[str, Any], raw_spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """Validate Anti-Bot Realism robotic sign-off ban for original_30 (legacy pin-counting retired)."""
    _ = raw_spec
    fails: List[str] = []

    spoken_lower = str(spec.get("spoken_script") or "").lower()
    for phrase in TENSION_KILLING_SIGNOFFS:
        pattern = r"(?<![a-z0-9'])" + re.escape(phrase) + r"(?![a-z0-9'])"
        if re.search(pattern, spoken_lower):
            fails.append(f"tension_killing_signoff:{phrase}")

    return fails


def _check_camera_preset_and_engine(spec: Dict[str, Any], raw_spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """Enforce valid --camera-preset and 100% Wan 3.0 ONLY lock (Seedance permanently banned)."""
    raw = raw_spec if isinstance(raw_spec, dict) else {}
    fails: List[str] = []

    preset = str(raw.get("camera_preset") or spec.get("camera_preset") or "").strip().lower()
    if preset and preset not in VALID_CAMERA_PRESETS:
        fails.append(f"invalid_camera_preset:{preset}")
        return fails

    raw_engine = str(raw.get("engine") or "").strip().lower()
    norm_engine = str(spec.get("engine") or "").strip().lower()
    raw_model = str(raw.get("video_model") or raw.get("model") or "").strip().lower()
    family = str(spec.get("family") or "").strip()

    uses_seedance = ("seedance" in raw_engine) or ("seedance" in norm_engine) or ("seedance" in raw_model)

    # SEEDANCE IS PERMANENTLY BANNED ACROSS ALL FAMILIES AND PRESETS (Wan 3.0 ONLY!)
    if uses_seedance:
        fails.append("seedance_permanently_banned:use_wan3_0_only")

    return fails


def _check_zero_rv2(spec: Dict[str, Any], raw_spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """Enforce ZERO RV2 duplicate variants (Direct Stage A = 6 distinct ECs, RV1 only)."""
    raw = raw_spec if isinstance(raw_spec, dict) else {}
    fails: List[str] = []

    rv_id = str(raw.get("rv_id") or raw.get("variant_id") or "").strip().upper()
    if rv_id and rv_id != "RV1":
        fails.append(f"rv2_variant_forbidden:{rv_id}")

    reel_id = str(raw.get("reel_id") or spec.get("reel_id") or "").strip()
    if reel_id and _RV2_REEL_ID_RE.search(reel_id):
        fails.append(f"rv2_variant_forbidden_in_reel_id:{reel_id}")

    return fails


def _check_family_a_antislop(spec: Dict[str, Any], raw_spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """Hard Anti-Slop + Explicit wan3_0 Engine Gate for Family A talking heads."""
    if spec.get("family") != "A_talking_head":
        return []
    fails: List[str] = []
    raw = raw_spec if isinstance(raw_spec, dict) else {}

    # 1. Explicit wan3_0 / happy_wan engine/model lock (NEVER 'auto' or 'seedance*' on Family A)
    raw_engine = str(raw.get("engine") or "").strip().lower()
    norm_engine = str(spec.get("engine") or "").strip().lower()
    raw_model = str(raw.get("video_model") or raw.get("model") or "").strip().lower()
    allowed_family_a_models = {"wan3_0", "happy_wan", "happy_wan_prime"}

    if raw_engine in ("auto",) or "seedance" in raw_engine:
        fails.append(f"family_a_wrong_engine:{raw_engine}")
    elif norm_engine not in ("wan3_720p_to_wavespeed_1080p", "happy_wan_matte3d_to_1080p"):
        fails.append(f"family_a_wrong_engine:{norm_engine or 'missing'}")

    if raw_model and (raw_model == "auto" or "seedance" in raw_model or raw_model not in allowed_family_a_models):
        fails.append(f"family_a_wrong_video_model:{raw_model}")

    sl = spec.get("scene_lock") if isinstance(spec.get("scene_lock"), dict) else {}
    beats = spec.get("beats") if isinstance(spec.get("beats"), list) else []
    props = sl.get("props") if isinstance(sl.get("props"), list) else []
    us_setting = str(sl.get("us_setting") or "")
    wardrobe = str(sl.get("wardrobe") or "")
    lighting = str(sl.get("lighting") or "")
    nf0 = str(sl.get("neutral_frame_0") or "")
    props_blob = " ".join(str(p) for p in props)
    beats_blob = " ".join(
        f"{b.get('visual_action', '')} {b.get('camera_move', '')}"
        for b in beats
        if isinstance(b, dict)
    )
    scene_blob = " ".join([us_setting, lighting, nf0, props_blob, beats_blob])

    # 2. Banned prop-stuffing (logo-facing Starbucks cups, open Amazon boxes, staged corporate logos)
    prop_hit = _has_unnegated_match(FAMILY_A_BANNED_PROP_STUFFING_RE, scene_blob)
    if prop_hit:
        fails.append(f"family_a_antislop_banned_prop:{prop_hit}")

    # 3. Stacked props / >1 US cue violation
    stacked_hits = [name for name, rx in FAMILY_A_STACKED_DORM_CUE_TOKENS if _has_unnegated_match(rx, scene_blob)]
    has_us_attire = bool(FAMILY_A_US_ATTIRE_RE.search(wardrobe))
    if len(stacked_hits) >= 2:
        fails.append(f"family_a_antislop_prop_stuffing:stacked_{'+'.join(stacked_hits[:3])}")
    elif len(props) >= 2:
        fails.append(f"family_a_antislop_prop_stuffing:too_many_props_{len(props)}")
    elif has_us_attire and len(stacked_hits) >= 1:
        fails.append(f"family_a_antislop_prop_stuffing:us_attire_plus_{stacked_hits[0]}")

    # 4. Bright white-wall mugshot framing
    wall_hit = _has_unnegated_match(FAMILY_A_BANNED_MUGSHOT_WALL_RE, scene_blob)
    if wall_hit:
        fails.append(f"family_a_antislop_mugshot_wall:{wall_hit}")

    # 5. Stiff standing straight at attention
    stand_hit = _has_unnegated_match(FAMILY_A_BANNED_STIFF_STANDING_RE, scene_blob)
    if stand_hit:
        fails.append(f"family_a_antislop_stiff_standing:{stand_hit}")

    return fails


def _load_slop_lexicon(path: str = SLOP_LEXICON_PATH) -> Tuple[List[str], List[str]]:
    words: List[str] = []
    phrases: List[str] = []
    if not os.path.exists(path):
        return words, phrases
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for item in data.get("words", []):
            term = str(item.get("find") or "").strip().lower()
            if term:
                words.append(term)
        for item in data.get("phrases", []):
            term = str(item.get("find") or "").strip().lower()
            if term:
                phrases.append(term)
    except Exception:
        pass
    return words, phrases


_SLOP_WORDS, _SLOP_PHRASES = _load_slop_lexicon()


def find_4gram_overlaps(candidate_text: str, source_text: str) -> List[str]:
    if not candidate_text or not source_text:
        return []
    src_toks = schema.clean_spoken_tokens(source_text)
    cand_toks = schema.clean_spoken_tokens(candidate_text)
    if len(src_toks) < 4 or len(cand_toks) < 4:
        return []
    src_4grams = {tuple(src_toks[i : i + 4]) for i in range(len(src_toks) - 3)}
    hits: List[str] = []
    for i in range(len(cand_toks) - 3):
        gram = tuple(cand_toks[i : i + 4])
        if gram in src_4grams:
            hits.append(" ".join(gram))
    return hits


def _find_slop_hits(text: str) -> List[str]:
    if not text:
        return []
    lower = text.lower()
    hits: List[str] = []
    for term in _SLOP_WORDS + _SLOP_PHRASES:
        # Word-boundary match so we never false-positive on substrings
        pattern = r"(?<![a-z0-9'])" + re.escape(term) + r"(?![a-z0-9'])"
        if re.search(pattern, lower):
            hits.append(term)
    return sorted(set(hits))


def _find_cute_tagline_hits(spoken: str) -> List[str]:
    if not spoken:
        return []
    lower = re.sub(r"[^a-z0-9'\s]", " ", spoken.lower()).strip()
    tail_words = " ".join(lower.split()[-5:])
    hits = []
    for tag in BANNED_CUTE_2WORD_TAGLINES:
        if lower.endswith(tag) or re.search(r"(?<![a-z0-9'])" + re.escape(tag) + r"(?![a-z0-9'])", tail_words):
            hits.append(tag)
    # Ban "just saying" ONLY when tacked on as the final 2 words (never as natural opener "I'm just saying...")
    if lower.endswith("just saying"):
        hits.append("just saying")
    return sorted(set(hits))


def _find_wattpad_hits(text: str) -> List[str]:
    if not text:
        return []
    lower = text.lower()
    hits = []
    for phrase in BANNED_WATTPAD_PHRASES:
        pattern = r"(?<![a-z0-9'])" + re.escape(phrase) + r"(?![a-z0-9'])"
        if re.search(pattern, lower):
            hits.append(phrase)
    return sorted(set(hits))


def _find_miami_landmarks(spoken: str) -> List[str]:
    if not spoken:
        return []
    lower = spoken.lower()
    hits = []
    for lm in BANNED_MIAMI_LANDMARKS:
        pattern = r"(?<![a-z0-9])" + re.escape(lm) + r"(?![a-z0-9])"
        if re.search(pattern, lower):
            hits.append(lm)
    return hits


def _check_renderability(spec: Dict[str, Any]) -> List[str]:
    fails: List[str] = []
    family = spec.get("family", "")
    engine = spec.get("engine", "")
    sl = spec.get("scene_lock") if isinstance(spec.get("scene_lock"), dict) else {}
    beats = spec.get("beats") if isinstance(spec.get("beats"), list) else []

    visual_blob = " ".join(
        [
            str(sl.get("us_setting") or ""),
            str(sl.get("neutral_frame_0") or ""),
            " ".join(str(p) for p in (sl.get("props") or [])),
        ]
        + [
            f"{b.get('visual_action', '')} {b.get('camera_move', '')}"
            for b in beats
            if isinstance(b, dict)
        ]
    )

    is_single_shot_wan = engine in ("wan3_720p_to_wavespeed_1080p", "happy_wan_matte3d_to_1080p", "wan3_720p_silent_ffmpeg")
    if is_single_shot_wan:
        for label, rx in UNRENDERABLE_PATTERNS:
            if rx.search(visual_blob):
                fails.append(f"unrenderable_wan3:{label}")

    if family == "A_talking_head":
        if FAMILY_A_MULTI_ACTOR_RE.search(visual_blob):
            fails.append("unrenderable_family_a:2plus_speaking_actors")
        # Also check for 2+ distinct speaker labels in spoken_script (e.g. HER: ... GUY: ...)
        spoken = str(spec.get("spoken_script") or "")
        speaker_labels = set(re.findall(r"\b(HER|HIM|GUY|GIRL|SCARLETT|BOYFRIEND|FRIEND)\s*:", spoken, flags=re.IGNORECASE))
        if len(speaker_labels) >= 2:
            fails.append("unrenderable_family_a:multiple_speaker_labels")

    # Check Wan-unsafe explicit sexual hand-mimes in neutral_frame_0 and beats[].visual_action
    gesture_blob = " ".join(
        [str(sl.get("neutral_frame_0") or "")]
        + [str(b.get("visual_action") or "") for b in beats if isinstance(b, dict)]
    )
    for m in UNSAFE_GESTURE_RE.finditer(gesture_blob):
        tag = f"wan_unsafe_gesture:{m.group(0).strip().lower()}"
        if tag not in fails:
            fails.append(tag)

    return fails


def gate_spec(
    raw_spec: Dict[str, Any],
    blueprints_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
    extra_ban_transcripts: Optional[List[str]] = None,
    allow_verbatim: bool = False,
    production_mode: str = "",
) -> Dict[str, Any]:
    """Run all deterministic gates on a single ReelSpec dict. Returns structured gate report."""
    spec = schema.normalize_reel_spec(raw_spec) if isinstance(raw_spec, dict) else {}
    hard_fails: List[str] = []

    mode = _resolve_production_mode(raw_spec, allow_verbatim=allow_verbatim, mode_override=production_mode)
    if mode and mode not in schema.VALID_PRODUCTION_MODES:
        hard_fails.append(f"invalid_production_mode:{mode}")
    is_copy_or_milk = mode in ("copy_verbatim", "winner_milk")

    # 1. Schema validation
    schema_errors = schema.validate_schema_structure(spec)
    hard_fails.extend(schema_errors)

    family = spec.get("family", "")
    sub_arch = spec.get("sub_archetype", "")
    duration_sec = int(spec.get("duration_sec", 15) or 15)
    pfx = spec.get("post_fx") if isinstance(spec.get("post_fx"), dict) else {}
    hard_trim = float(pfx.get("hard_trim_sec") or duration_sec)
    eff_dur = hard_trim if (3.0 <= hard_trim <= float(duration_sec)) else float(duration_sec)

    spoken = str(spec.get("spoken_script") or "")
    caption = str(spec.get("ig_caption") or "")
    toks = schema.clean_spoken_tokens(spoken)
    wc = len(toks)
    implied_wps = round(wc / max(eff_dur, 1.0), 2)

    # 2. Word-count / implied w/s bounds per sub-archetype
    lo_wps, hi_wps = WPS_BOUNDS.get(sub_arch, (2.0, 4.0))
    if family == "D_visual_sfx_loop":
        if wc > 6:
            hard_fails.append(f"family_d_too_many_spoken_words:{wc}")
        if pfx.get("audio_mode") != "silent_plus_sfx_captions":
            hard_fails.append("family_d_requires_silent_plus_sfx_captions")
        if not (len(pfx.get("timed_captions") or []) >= 1 or len(pfx.get("sfx_overlays") or []) >= 1):
            hard_fails.append("family_d_requires_timed_captions_or_sfx_overlays")
    else:
        if wc == 0:
            hard_fails.append("empty_spoken_script")
        elif not (lo_wps <= implied_wps <= hi_wps):
            hard_fails.append(f"wps_out_of_bounds:{implied_wps}_not_in_{lo_wps}-{hi_wps}_for_{sub_arch or 'default'}")

    # 3. 0 4-gram overlap against source verbatim_transcript AND any injected few-shot bank transcripts
    #    (Skipped in copy_verbatim & winner_milk modes where verbatim winning script is required)
    source_id = str(spec.get("source_id") or "")
    source_transcript = ""
    if blueprints_by_id and source_id in blueprints_by_id:
        source_transcript = str(blueprints_by_id[source_id].get("verbatim_transcript") or "")
    overlaps: List[str] = []
    if not is_copy_or_milk:
        overlaps = find_4gram_overlaps(spoken, source_transcript)
    if extra_ban_transcripts and not is_copy_or_milk:
        for extra_tr in extra_ban_transcripts:
            overlaps.extend(find_4gram_overlaps(spoken, str(extra_tr or "")))
    overlaps = sorted(set(overlaps))
    if overlaps:
        hard_fails.append(f"4gram_overlap:{';'.join(overlaps[:3])}")

    # 4. 0 banned Word-1 openers (rewrite-only check: skipped in copy_verbatim & winner_milk)
    first_word = toks[0] if toks else ""
    if not is_copy_or_milk and family != "D_visual_sfx_loop" and first_word in BANNED_WORD1_OPENERS:
        hard_fails.append(f"banned_word1_opener:{first_word}")

    # 5. 0 AI slop terms, 0 em-dashes, 0 curly quotes, 0 cute 2-word taglines
    slop_spoken = [] if is_copy_or_milk else _find_slop_hits(spoken)
    slop_caption = _find_slop_hits(caption)
    slop_all = sorted(set(slop_spoken + slop_caption))
    if slop_all:
        hard_fails.append(f"ai_slop:{','.join(slop_all[:5])}")

    if not is_copy_or_milk:
        if "\u2014" in spoken or "\u2014" in caption:
            hard_fails.append("em_dash_forbidden")
        if any(q in spoken or q in caption for q in CURLY_QUOTES):
            hard_fails.append("curly_quotes_forbidden")

    tagline_hits = [] if is_copy_or_milk else _find_cute_tagline_hits(spoken)
    if tagline_hits:
        hard_fails.append(f"cute_2word_tagline:{','.join(tagline_hits)}")

    wattpad_spoken = [] if is_copy_or_milk else _find_wattpad_hits(spoken)
    wattpad_hits = sorted(set(wattpad_spoken + _find_wattpad_hits(caption)))
    if wattpad_hits:
        hard_fails.append(f"wattpad_slop:{','.join(wattpad_hits[:5])}")

    # 6. 0 raw banned explicit anatomy nouns (check spoken + caption in ALL modes)
    all_toks = set(toks) | set(schema.clean_spoken_tokens(caption))
    explicit_hits = sorted(all_toks & BANNED_EXPLICIT_NOUNS)
    if explicit_hits:
        hard_fails.append(f"banned_explicit_noun:{','.join(explicit_hits)}")

    # 7. 0 Miami-local spoken landmarks (original_30 / legacy)
    miami_hits = [] if is_copy_or_milk else _find_miami_landmarks(spoken)
    if miami_hits:
        hard_fails.append(f"miami_local_landmark:{','.join(miami_hits)}")

    # 8. Wan 3.0 / Seedance Renderability Gate
    render_fails = _check_renderability(spec)
    hard_fails.extend(render_fails)

    # 9. Family A Anti-Slop & Explicit wan3_0 Engine Gate
    antislop_fails = _check_family_a_antislop(spec, raw_spec=raw_spec)
    hard_fails.extend(antislop_fails)

    # 10. Camera Preset & Wan 3.0 vs Seedance 2.5 Engine Split Gate
    preset_fails = _check_camera_preset_and_engine(spec, raw_spec=raw_spec)
    for pf in preset_fails:
        if pf not in hard_fails:
            hard_fails.append(pf)

    # 11. Mode-Specific Gates: Zero RV2 (copy/original) vs Winner Milking (winner_milk) vs Original Heuristics
    rv2_fails: List[str] = []
    winner_milk_fails: List[str] = []
    heuristic_fails: List[str] = []
    if mode == "winner_milk":
        winner_milk_fails = _check_winner_milk(spec, raw_spec=raw_spec)
        hard_fails.extend(winner_milk_fails)
    else:
        rv2_fails = _check_zero_rv2(spec, raw_spec=raw_spec)
        hard_fails.extend(rv2_fails)
        if mode == "original_30":
            heuristic_fails = _check_original_heuristics(spec, raw_spec=raw_spec)
            hard_fails.extend(heuristic_fails)

    passed = len(hard_fails) == 0
    score = 10.0
    if not passed:
        score = max(0.0, round(10.0 - 2.0 * len(hard_fails), 2))

    return {
        "reel_id": spec.get("reel_id", ""),
        "production_mode": mode or "legacy_original",
        "source_id": source_id,
        "source_code": str(raw_spec.get("source_code") or source_id) if isinstance(raw_spec, dict) else source_id,
        "rv_id": str(raw_spec.get("rv_id") or "RV1").strip().upper() if isinstance(raw_spec, dict) else "RV1",
        "camera_preset": str(raw_spec.get("camera_preset") or "direct_cam").strip().lower() if isinstance(raw_spec, dict) else "direct_cam",
        "family": family,
        "sub_archetype": sub_arch,
        "duration_sec": duration_sec,
        "effective_duration_sec": eff_dur,
        "word_count": wc,
        "implied_wps": implied_wps,
        "wps_bounds": [lo_wps, hi_wps],
        "first_word": first_word,
        "four_gram_overlaps": overlaps,
        "slop_hits": slop_all,
        "explicit_hits": explicit_hits,
        "miami_hits": miami_hits,
        "tagline_hits": tagline_hits,
        "wattpad_hits": wattpad_hits,
        "render_fails": render_fails,
        "antislop_fails": antislop_fails,
        "preset_fails": preset_fails,
        "rv2_fails": rv2_fails,
        "winner_milk_fails": winner_milk_fails,
        "heuristic_fails": heuristic_fails,
        "hard_fails": hard_fails,
        "gate_passed": passed,
        "gate_score": score,
    }


def gate_batch(
    specs: List[Dict[str, Any]],
    blueprints_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
    allow_verbatim: bool = False,
    production_mode: str = "",
) -> List[Dict[str, Any]]:
    """Run gate_spec on every spec AND enforce mode-appropriate batch uniqueness rules."""
    reports: List[Dict[str, Any]] = []
    seen_sources: Dict[str, str] = {}
    milk_seen_vidx: Dict[Tuple[str, int], str] = {}
    milk_seen_axis: Dict[Tuple[str, str], str] = {}
    milk_counts: Dict[str, int] = {}

    for s in specs:
        rep = gate_spec(s, blueprints_by_id, allow_verbatim=allow_verbatim, production_mode=production_mode)
        eff_mode = rep.get("production_mode")
        if eff_mode == "winner_milk":
            wm = s.get("winner_milk") if isinstance(s, dict) and isinstance(s.get("winner_milk"), dict) else {}
            wid = str(wm.get("winner_reel_id") or "").strip().lower()
            axis = str(wm.get("axis") or "").strip().lower()
            try:
                vidx = int(wm.get("variant_index"))
            except (TypeError, ValueError):
                vidx = -1
            if wid:
                milk_counts[wid] = milk_counts.get(wid, 0) + 1
                if milk_counts[wid] > schema.WINNER_MILK_MAX_VARIANTS:
                    err = f"winner_milk_batch_exceeds_6_variants:{wid}_count_{milk_counts[wid]}"
                    rep["hard_fails"].append(err)
                    rep["winner_milk_fails"].append(err)
                if vidx >= 1:
                    k_idx = (wid, vidx)
                    if k_idx in milk_seen_vidx:
                        err = f"winner_milk_duplicate_variant_index:{wid}_V{vidx}_first_in_{milk_seen_vidx[k_idx]}"
                        rep["hard_fails"].append(err)
                        rep["winner_milk_fails"].append(err)
                    else:
                        milk_seen_vidx[k_idx] = rep.get("reel_id") or "item"
                if axis:
                    k_ax = (wid, axis)
                    if k_ax in milk_seen_axis:
                        err = f"winner_milk_duplicate_axis:{wid}_{axis}_first_in_{milk_seen_axis[k_ax]}"
                        rep["hard_fails"].append(err)
                        rep["winner_milk_fails"].append(err)
                    else:
                        milk_seen_axis[k_ax] = rep.get("reel_id") or "item"
                if rep["hard_fails"]:
                    rep["gate_passed"] = False
                    rep["gate_score"] = max(0.0, round(10.0 - 2.0 * len(rep["hard_fails"]), 2))
        else:
            src_key = str(rep.get("source_code") or rep.get("source_id") or "").strip().lower()
            if src_key:
                if src_key in seen_sources:
                    dup_err = f"duplicate_source_in_batch:{src_key}_first_seen_in_{seen_sources[src_key]}"
                    rep["hard_fails"].append(dup_err)
                    rep["rv2_fails"].append(dup_err)
                    rep["gate_passed"] = False
                    rep["gate_score"] = max(0.0, round(10.0 - 2.0 * len(rep["hard_fails"]), 2))
                else:
                    seen_sources[src_key] = rep.get("reel_id") or "item_0"
        reports.append(rep)
    return reports


def load_blueprints_map(path: Optional[str]) -> Dict[str, Dict[str, Any]]:
    if not path or not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    items = data if isinstance(data, list) else data.get("blueprints", [])
    return {str(b.get("id")): b for b in items if isinstance(b, dict) and b.get("id")}


def extract_specs_list(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        if "specs" in payload and isinstance(payload["specs"], list):
            return [x for x in payload["specs"] if isinstance(x, dict)]
        if "reels" in payload and isinstance(payload["reels"], list):
            return [x for x in payload["reels"] if isinstance(x, dict)]
        return [payload]
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic ReelSpec v1 Gate ($0)")
    ap.add_argument("spec_path", help="Path to single ReelSpec JSON or batch JSON")
    ap.add_argument("--blueprints", default="", help="Optional path to blueprints.json for 4-gram overlap checks")
    ap.add_argument("--allow-verbatim", action="store_true", help="Allow 1:1 verbatim source spoken words (--verbatim-from-blueprint mode)")
    ap.add_argument(
        "--production-mode",
        choices=list(schema.VALID_PRODUCTION_MODES),
        default="",
        help="Explicit production mode: copy_verbatim | original_30 | winner_milk",
    )
    args = ap.parse_args()

    with open(args.spec_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    specs = extract_specs_list(payload)
    bp_map = load_blueprints_map(args.blueprints or None)
    reports = gate_batch(specs, bp_map, allow_verbatim=args.allow_verbatim, production_mode=args.production_mode)
    passed_count = sum(1 for r in reports if r["gate_passed"])

    out = {
        "total": len(reports),
        "passed": passed_count,
        "failed": len(reports) - passed_count,
        "all_passed": passed_count == len(reports) and len(reports) > 0,
        "reports": reports,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
