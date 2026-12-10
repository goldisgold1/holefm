#!/usr/bin/env python3
"""God Reels Compiler v6.2 — Full 4-Family Voice-Craft OFM Showrunner CLI.

Upgrades in v6.2:
  - Dynamic routing across all 4 Reel Families (`A_talking_head`, `B_offcam_pov`,
    `C_two_person_banter`, `D_visual_sfx_loop`), defaulting to `A_talking_head` for
    100% backward compatibility with existing Family A blueprints.
  - Anti-Synonym-Swap Fresh Premise Law in Step 1 (forbids re-skinning source nouns;
    requires 5 genuinely distinct real-life scenarios hitting `layer1_psych_trigger`).
  - Wan 3.0 Visual-Safe Action Rule in Step 2 Packager (forbids explicit sexual
    hand-mimes and visible second phones in selfie/propped props).
  - Dedicated Family D Silent Visual-SFX Loop 2-step flow (0-3 spoken words max,
    default "", timed_captions + sfx_overlays -> post_fx.json).
  - Automatic 8-panel `storyboard_prompt.txt` compilation for Family B & C.

CLI:
  python ofm_showrunner.py --blueprints <blueprints.json> --writer grok4.7 --out <dir> [--ids ID1,ID2] [--limit N]
  python ofm_showrunner.py --from-json <specs.json> --blueprints <blueprints.json> --out <dir>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import reel_spec_schema as schema
import reel_spec_gate as gate
import compile_reel_spec as compiler

GROK_MODEL_CHAIN = ("x-ai/grok-4.7", "x-ai/grok-4.6", "x-ai/grok-4.5")
VIRAL_BANK_PATH = os.path.normpath(os.path.join(HERE, "..", "references", "viral_transcripts_bank.json"))

FAMILY_CONFIG: Dict[str, Dict[str, str]] = {
    "A_talking_head": {
        "prefix": "fa",
        "engine": "wan3_720p_to_wavespeed_1080p",
        "audio_mode": "raw_native_only",
        "default_sub": "fast_rant",
    },
    "B_offcam_pov": {
        "prefix": "fb",
        "engine": "seedance_2_5_720p",
        "audio_mode": "native_plus_1_diegetic",
        "default_sub": "offcam_pov_skit",
    },
    "C_two_person_banter": {
        "prefix": "fc",
        "engine": "wan3_720p_hybrid_storyboard",
        "audio_mode": "native_plus_1_diegetic",
        "default_sub": "two_person_banter",
    },
    "D_visual_sfx_loop": {
        "prefix": "fd",
        "engine": "wan3_720p_silent_ffmpeg",
        "audio_mode": "silent_plus_sfx_captions",
        "default_sub": "visual_sfx_loop",
    },
}

VOICE_WRITER_SYSTEM_PROMPT = """You are writing raw spoken Instagram Reels scripts for Scarlett (21yo American college girl, chill, unfiltered, funny, high-converting US IG funnel).

THE 4 REAL VIRAL VOICE LAWS (DERIVED FROM 200K-14.8M PROVEN OUTLIERS):
1. 5TH-6TH GRADE 1AM VOICE-NOTE ENGLISH ONLY:
   - Write the EXACT way a real 21-year-old girl talks into her iPhone front camera in a parked car, dim bedroom, or casual US hangout spot.
   - ALWAYS use natural contractions ("don't", "can't", "won't", "I'm", "you're", "gonna", "I got you"). NEVER write stiff uncontracted robot phrases ("I do not", "I cannot", "I will not", "I have you", "you do not", "it does not").
   - Messy natural spoken rhythm is GOOD: casual fillers, quick self-interruptions, simple everyday words, deadpan timing, repeating a simple word for emphasis ("I'm sorry. I'm sorry.", "No, literally.").
2. CONTRAST = HEAT (ZERO WATTPAD / ZERO OF-AD / ZERO COFFEE-SHOP SANITIZATION):
   - Keep 100% of the blueprint's sexual / bedroom / toxic-baddie / GF-warmth desire voltage!
   - NEVER sanitize a spicy blueprint into homework, parking, or PG-13 fluff.
   - AND NEVER write romance-novel, erotica, yoga-instructor, or OF-ad copy! Strictly banned: "savoring", "stamina", "ride that stamina", "soften your shoulders", "quiet life", "lose focus", "breathless", "intoxicating", "irresistible", "surrender", "temptation", "whispering softly", "comment which", "comment below", "your move", "stay mad", "try me".
   - Real viral girls talk about bold or taboo topics with the EXACT casual, giggly, deadpan, or overly enthusiastic everyday voice of someone talking about a snack or a hobby — OR use an innocent-sounding double-meaning, playful ultimatum, or abrupt cutoff.
3. ANTI-SYNONYM-SWAP FRESH PREMISE LAW (100% ORIGINAL SCENARIOS):
   - STRICTLY FORBIDDEN: re-skinning the source blueprint's nouns or beat-for-beat plot (e.g. caffeine -> Monster/Celsius, lunch -> dinner, Starbucks -> Dunkin, office folder -> clipboard, pulling out -> backing up).
   - Your 5 candidates MUST be 5 GENUINELY DISTINCT real-life US scenarios hitting the SAME `layer1_psych_trigger` with completely different settings, hooks, and twists.
4. HARD HYGIENE:
   - ZERO 4-word overlap (4-gram) with the target blueprint's verbatim_transcript OR ANY transcript in the Voice Bank below.
   - ONLY ban these 10 raw explicit anatomy/platform words: cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw.
   - ZERO Miami-local spoken landmarks (pg5, fiu parking, i-95, calle ocho, brickell, wynwood). Keep spoken references 100% nationwide relatable US.
   - ZERO em-dashes (—) and ZERO curly quotes (‘ ’ “ ”). Use plain straight ASCII punctuation only (commas, periods, question marks, straight apostrophes).
   - ZERO AI hype-bro openers as Word 1 (pov, attention, listen, gentlemen, fellas, behold, imagine, picture, unpopular).

Return STRICT valid JSON only — no markdown fences, no commentary."""

FAMILY_D_WRITER_SYSTEM_PROMPT = """You are designing silent visual-gag / timed-caption Instagram Reels loops (`D_visual_sfx_loop`) for Scarlett (21yo American college girl, chill, unfiltered, funny, high-converting US IG funnel).

FAMILY D SILENT LOOP LAWS:
1. ZERO SPEECH (0-3 SPOKEN WORDS MAX, DEFAULT ""):
   - The reel is driven 100% by visual micro-expressions, pointing/shrugging/smirking, timed on-screen captions (`timed_captions`), and crisp FFmpeg SFX cues (`sfx_overlays`).
2. ANTI-SYNONYM-SWAP FRESH PREMISE LAW:
   - STRICTLY FORBIDDEN: re-skinning the source blueprint's nouns/numbers (e.g., 1 hr -> 60 mins, gym pull-ups -> gym push-ups).
   - Invent 5 GENUINELY DISTINCT real-life silent visual-gag / timed-caption loop concepts hitting the SAME `layer1_psych_trigger` in different lived-in US settings.
3. CASUAL 21YO TEXT VOICE:
   - Timed on-screen captions MUST read like a real 21yo girl's IG text overlays: short, punchy, lowercase or natural casual phrasing, high contrast / spicy subtext, ZERO Wattpad/erotica prose, ZERO AI slop, ZERO banned explicit nouns (cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw), ZERO em-dashes, ZERO curly quotes.
4. WAN 3.0 VISUAL-SAFE ACTING ONLY:
   - Use smirks, raised eyebrows, head shakes, pointing up-left/up-right, open palms, hair-tuck, lean-in, everyday props. NEVER use explicit sexual hand-mimes or a visible second phone in selfie/propped props.

Return STRICT valid JSON only — no markdown fences, no commentary."""

PACKAGER_SYSTEM_PROMPT = """You are the God Reels Compiler v6.2 ReelSpec Packager for Scarlett (21yo American college girl).
Your ONLY job is to wrap an ALREADY-LOCKED winning script or silent visual loop concept into a valid canonical ReelSpec v1 JSON object with renderable visual beats, natural US setting, and clothing-only wardrobe.

HARD PACKAGER RULES:
1. SPOKEN LOCK: For Families A/B/C, NEVER change, add, delete, or paraphrase a single word of `locked_spoken_script`! `spoken_script` and the concatenation of `beats[].spoken` MUST match `locked_spoken_script` verbatim. For Family D (`D_visual_sfx_loop`), keep `spoken_script` as "" (or <=3 words if explicitly locked) and populate `post_fx.timed_captions` and `post_fx.sfx_overlays` with the winning concept's overlays.
2. WARDROBE & US ATTIRE RULE (market-backgrounds US-ATT-01..04): `scene_lock.wardrobe` MUST describe CLOTHING AND ACCESSORIES ONLY — NEVER mention hair color, hair length, hair style, eye color, bangs, freckles, or facial features. Strongly prefer proven US college/varsity attire: US-ATT-01 (oversized gray off-shoulder varsity football jersey with burgundy 84), US-ATT-02 (distressed FIU / MIAMI / FLORIDA college ribbed tank, baby tee, or faded gray college crewneck), US-ATT-03 (charcoal/navy tee or knit with tiny embroidered US flag), or US-ATT-04 (faded heather-gray collegiate zip hoodie or white off-shoulder ribbed knit).
3. MARKET SETTINGS, CAMERA TIERS & NON-LITERAL ACTING:
   - For Family A (`A_talking_head`), ALWAYS use one of the 3 proven 1M-4.34M settings: (a) Dark Night LHD US Car Cabin, (b) Overcast Dark-Interior US SUV/Truck, or (c) Dim Shadowed US Bedroom Close-Up. NEVER put Family A in a bathroom, in front of a mirror, or under a warm yellow bulb!
   - For Families B/C/D, match the source's exact Camera Tier (Tier 1 Clean Mirrorless 35-50mm / Tier 2 Active Handheld Rear-iPhone POV 24mm / Tier 3 Front-Cam 24mm) and 4 Lighting Presets (Bright Outdoor Daylight, Flat Everyday Indoor, Harsh Night Practical, Clean Studio/Podcast — NEVER force dim shadows onto daylight or office skits!).
   - NON-LITERAL MICRO-BEHAVIORS: Keep gestures understated and human (brow shift, subtle glance break, tiny nod, half-smile). NEVER literally mime or flight-attendant point out spoken words!
   - WAN 3.0 VISUAL-SAFE ACTION RULE: STRICTLY FORBIDDEN in `neutral_frame_0` and `beats[].visual_action`: explicit sexual hand-mimes (`closed fist to pursed lips`, `fist-to-mouth`, `oral mime`, `sucking gesture`, `stroking gesture`, `jerking gesture`, `masturbation gesture`). NEVER include a visible second phone in `scene_lock.props` when filming selfie/propped!
4. RENDERABILITY: No tiny readable phone screen text, no juggling or complex object handoffs, no mirror-reflection speaking. For Family A, ONLY Scarlett speaking (no 2nd actor, no HER:/GUY: labels). For Family B, ONLY Scarlett visible on screen (guy stays strictly off-camera).
5. `ig_caption`: Short 3-9 word candid lowercase IG caption matching a real 21yo (no AI slop, no Wattpad words, no em-dash, no curly quotes, no banned explicit nouns, no "comment which").
6. ZERO em-dashes (—) and ZERO curly quotes anywhere in the JSON.

Return STRICT valid JSON only — no markdown fences, no commentary."""


def select_fewshot_transcripts(
    sub_archetype: str,
    exclude_code: str,
    bank_path: str = VIRAL_BANK_PATH,
    limit: int = 7,
) -> List[Dict[str, Any]]:
    """Pick 4-5 examples from matching sub_archetype + 2-3 top >=1M spoken examples from other sub-archetypes.

    Strictly excludes `exclude_code` and prefers diverse creators.
    """
    if not os.path.exists(bank_path):
        return []
    with open(bank_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("items", []) if isinstance(data, dict) else data
    pool = [x for x in items if isinstance(x, dict) and str(x.get("code") or "") != str(exclude_code or "")]

    same = [x for x in pool if x.get("sub_archetype") == sub_archetype]
    same.sort(key=lambda x: (int(x.get("views") or 0), float(x.get("mult") or 0.0)), reverse=True)

    if sub_archetype == "visual_sfx_loop":
        other = []
    elif sub_archetype in ("offcam_pov_skit", "two_person_banter"):
        other = [
            x for x in pool
            if x.get("sub_archetype") in ("offcam_pov_skit", "two_person_banter", "pov_skit")
            and x.get("sub_archetype") != sub_archetype
        ]
    else:
        other = [
            x for x in pool
            if x.get("sub_archetype") not in (sub_archetype, "pov_skit", "visual_sfx_loop", "offcam_pov_skit", "two_person_banter")
        ]
    other.sort(key=lambda x: (int(x.get("views") or 0), float(x.get("mult") or 0.0)), reverse=True)

    chosen: List[Dict[str, Any]] = []
    seen_codes = set()
    creator_counts: Dict[str, int] = {}

    def _add_from(candidates: List[Dict[str, Any]], max_take: int, max_per_creator: int = 2) -> None:
        taken = 0
        for item in candidates:
            if taken >= max_take or len(chosen) >= limit:
                break
            code = str(item.get("code") or "")
            if not code or code in seen_codes:
                continue
            cr = str(item.get("creator") or "").lower()
            if cr and creator_counts.get(cr, 0) >= max_per_creator:
                continue
            chosen.append(item)
            seen_codes.add(code)
            if cr:
                creator_counts[cr] = creator_counts.get(cr, 0) + 1
            taken += 1

    # First pass: 4-5 same sub-archetype (prefer 1 per creator first, then allow 2)
    same_target = limit if sub_archetype == "visual_sfx_loop" else 5
    _add_from(same, same_target, max_per_creator=2 if sub_archetype in ("visual_sfx_loop", "offcam_pov_skit", "two_person_banter") else 1)
    if len(chosen) < same_target:
        _add_from(same, same_target - len(chosen), max_per_creator=4)

    # Second pass: adjacent examples if slots remain
    _add_from(other, limit - len(chosen), max_per_creator=1)
    if len(chosen) < limit:
        _add_from(other, limit - len(chosen), max_per_creator=2)

    return chosen[:limit]


def get_openrouter_key() -> str:
    """Read OPENROUTER_API_KEY from local env or VPS .env via SSH. NEVER print or log the key."""
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if env_key:
        return env_key

    ssh_key = r"<YOUR_SSH_KEY_PATH>"
    if os.path.exists(ssh_key):
        cmd = [
            "ssh",
            "-i", ssh_key,
            "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=5",
            "-o", "ServerAliveCountMax=2",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=no",
            "root@<MAIN_VPS_IP>",
            "grep -E '^OPENROUTER_API_KEY=' /home/admin/reels-expert/.env | head -n 1 | cut -d= -f2-",
        ]
        try:
            out = subprocess.check_output(cmd, text=True, timeout=18).strip().strip('"').strip("'")
            if out:
                return out
        except Exception as exc:
            raise RuntimeError(f"Failed to read OPENROUTER_API_KEY from VPS .env: {type(exc).__name__}") from None

    raise RuntimeError("OPENROUTER_API_KEY not found in local environment or VPS .env")


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", txt, flags=re.S).strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", txt, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


def call_grok_openrouter(
    api_key: str,
    user_prompt: str,
    system_prompt: str,
    preferred_models: Tuple[str, ...] = GROK_MODEL_CHAIN,
    temperature: float = 0.85,
    reasoning_effort: str = "medium",
    max_tokens: int = 3000,
) -> Tuple[str, Dict[str, Any]]:
    """Call OpenRouter starting with x-ai/grok-4.7, retrying transient 402/429 up to 4x before fallback."""
    last_err = ""
    for slug in preferred_models:
        payload: Dict[str, Any] = {
            "model": slug,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if slug.startswith("x-ai/grok-4."):
            payload["reasoning"] = {"effort": reasoning_effort}

        body = json.dumps(payload).encode("utf-8")
        for attempt in range(4):
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=body,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://hole.fm",
                    "X-Title": "GodReelsCompilerV61",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    used_slug = data.get("model") or slug
                    content = data["choices"][0]["message"]["content"]
                    return used_slug, _extract_json_object(content)
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="ignore")[:280]
                except Exception:
                    pass
                last_err = f"{slug} HTTP {e.code}: {err_body}"
                if e.code in (402, 429, 502, 503) and attempt < 3:
                    # If outright insufficient credits (not transient in_flight), still wait once or break cleanly
                    if e.code == 402 and "in_flight" not in err_body.lower() and "hold" not in err_body.lower():
                        break
                    time.sleep(4.0 * (attempt + 1))
                    continue
                break
            except Exception as e:
                last_err = f"{slug} {type(e).__name__}: {str(e)[:200]}"
                if attempt < 2:
                    time.sleep(3.0 * (attempt + 1))
                    continue
                break

    raise RuntimeError(f"All OpenRouter Grok models failed ({preferred_models}): {last_err}")


def _word_budget_for_blueprint(bp: Dict[str, Any]) -> Tuple[int, int, int, Tuple[float, float]]:
    dur = 10 if int(bp.get("target_wan_duration", 15)) <= 12 else 15
    sub = str(bp.get("sub_archetype") or "fast_rant")
    lo_wps, hi_wps = gate.WPS_BOUNDS.get(sub, (2.4, 3.7))
    min_w = int(round(dur * (lo_wps + 0.12)))
    max_w = int(round(dur * (hi_wps - 0.12)))
    if min_w > max_w:
        min_w = int(round(dur * lo_wps))
        max_w = int(round(dur * hi_wps))
    return dur, min_w, max_w, (lo_wps, hi_wps)


def _heat_level_for_sub_archetype(sub_archetype: str) -> str:
    return {
        "fast_rant": "spicy_bedroom",
        "double_meaning_cutoff": "toxic_baddie",
        "binary_comment_trap": "spicy_bedroom",
        "innocent_confession": "playful_tease",
        "gf_warmth_asmr": "gf_warmth_asmr",
        "offcam_pov_skit": "playful_tease",
        "two_person_banter": "toxic_baddie",
        "visual_sfx_loop": "playful_tease",
    }.get(sub_archetype, "spicy_bedroom")


def _format_voice_bank_block(fewshots: List[Dict[str, Any]]) -> str:
    if not fewshots:
        return "(no bank items loaded)"
    lines = []
    for i, item in enumerate(fewshots, start=1):
        views = int(item.get("views") or 0)
        v_str = f"{views/1_000_000:.2f}M" if views >= 1_000_000 else (f"{views/1_000:.0f}K" if views >= 1000 else "viral")
        mult = item.get("mult") or 0
        lines.append(
            f"{i}. [{item.get('sub_archetype')} | {v_str} | {mult}x | {item.get('voice_dna_tag', '')}]\n"
            f"   \"{item.get('transcript', '')}\""
        )
    return "\n".join(lines)


def _check_spoken_candidate_text(
    spoken_text: str,
    bp: Dict[str, Any],
    extra_ban_transcripts: List[str],
) -> Dict[str, Any]:
    """Run deterministic spoken-text checks on a Step 1 candidate BEFORE packaging."""
    dur, min_w, max_w, (lo_wps, hi_wps) = _word_budget_for_blueprint(bp)
    toks = schema.clean_spoken_tokens(spoken_text)
    wc = len(toks)
    implied_wps = round(wc / max(float(dur), 1.0), 2)
    fails: List[str] = []

    if wc == 0:
        fails.append("empty_spoken_script")
    elif not (lo_wps <= implied_wps <= hi_wps):
        fails.append(f"wps_out_of_bounds:{implied_wps}_not_in_{lo_wps}-{hi_wps}_({wc}w_need_{min_w}-{max_w}w)")

    overlaps = gate.find_4gram_overlaps(spoken_text, str(bp.get("verbatim_transcript") or ""))
    for ex in extra_ban_transcripts:
        overlaps.extend(gate.find_4gram_overlaps(spoken_text, ex))
    overlaps = sorted(set(overlaps))
    if overlaps:
        fails.append(f"4gram_overlap:{';'.join(overlaps[:3])}")

    first_word = toks[0] if toks else ""
    if first_word in gate.BANNED_WORD1_OPENERS:
        fails.append(f"banned_word1_opener:{first_word}")

    slop = gate._find_slop_hits(spoken_text)
    if slop:
        fails.append(f"ai_slop:{','.join(slop[:4])}")

    wattpad = gate._find_wattpad_hits(spoken_text)
    if wattpad:
        fails.append(f"wattpad_slop:{','.join(wattpad[:4])}")

    taglines = gate._find_cute_tagline_hits(spoken_text)
    if taglines:
        fails.append(f"cute_2word_tagline:{','.join(taglines)}")

    if "\u2014" in spoken_text:
        fails.append("em_dash_forbidden")
    if any(q in spoken_text for q in gate.CURLY_QUOTES):
        fails.append("curly_quotes_forbidden")

    explicit = sorted(set(toks) & gate.BANNED_EXPLICIT_NOUNS)
    if explicit:
        fails.append(f"banned_explicit_noun:{','.join(explicit)}")

    miami = gate._find_miami_landmarks(spoken_text)
    if miami:
        fails.append(f"miami_local_landmark:{','.join(miami)}")

    return {
        "passed": len(fails) == 0,
        "word_count": wc,
        "implied_wps": implied_wps,
        "fails": fails,
    }


def _check_family_d_candidate(concept: Dict[str, Any], bp: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic check on a Family D Step 1 silent visual-gag / timed-caption loop concept."""
    fails: List[str] = []
    if not isinstance(concept, dict):
        return {"passed": False, "word_count": 0, "fails": ["concept_not_dict"]}

    spoken = str(concept.get("spoken_script") or "").strip()
    toks = schema.clean_spoken_tokens(spoken)
    wc = len(toks)
    if wc > 3:
        fails.append(f"family_d_step1_too_many_spoken_words:{wc}_max_3")

    t_caps = concept.get("timed_captions") if isinstance(concept.get("timed_captions"), list) else []
    sfx = concept.get("sfx_overlays") if isinstance(concept.get("sfx_overlays"), list) else []
    if len(t_caps) == 0 and len(sfx) == 0:
        fails.append("family_d_missing_timed_captions_and_sfx_overlays")

    cap_texts = [str(c.get("text") or "") for c in t_caps if isinstance(c, dict)]
    blob = " ".join([spoken] + cap_texts)
    if "\u2014" in blob:
        fails.append("em_dash_forbidden")
    if any(q in blob for q in gate.CURLY_QUOTES):
        fails.append("curly_quotes_forbidden")
    slop = gate._find_slop_hits(blob)
    if slop:
        fails.append(f"ai_slop:{','.join(slop[:4])}")
    wattpad = gate._find_wattpad_hits(blob)
    if wattpad:
        fails.append(f"wattpad_slop:{','.join(wattpad[:4])}")
    explicit = sorted(set(schema.clean_spoken_tokens(blob)) & gate.BANNED_EXPLICIT_NOUNS)
    if explicit:
        fails.append(f"banned_explicit_noun:{','.join(explicit)}")

    return {
        "passed": len(fails) == 0,
        "word_count": wc,
        "timed_captions_count": len(t_caps),
        "sfx_overlays_count": len(sfx),
        "fails": fails,
    }


def _build_step1_voice_prompt(
    bp: Dict[str, Any],
    fewshots: List[Dict[str, Any]],
    recent_used: List[Dict[str, Any]],
    family: str = "A_talking_head",
) -> str:
    dur, min_w, max_w, (lo_wps, hi_wps) = _word_budget_for_blueprint(bp)
    cfg = FAMILY_CONFIG.get(family, FAMILY_CONFIG["A_talking_head"])
    sub = str(bp.get("sub_archetype") or cfg["default_sub"])
    heat = _heat_level_for_sub_archetype(sub)

    used_lines = [
        f"- {u.get('reel_id')}: {u.get('us_setting')} | {u.get('hook_lead')}"
        for u in recent_used[-10:]
    ]
    used_block = "\n".join(used_lines) if used_lines else "- (none yet)"
    bank_block = _format_voice_bank_block(fewshots)

    if family == "B_offcam_pov":
        family_rules = (
            "FAMILY B (`B_offcam_pov`) FORMAT RULES:\n"
            "- ONLY Scarlett is visible on screen. The guy is strictly `[OFF-CAM GUY]` (short 2-6 word reactive lines or silent POV hand/camera).\n"
            "- Format dialogue cleanly with `SCARLETT:` and `[OFF-CAM GUY]:` speaker labels (tags are ignored in word count).\n"
            "- Include clear, fun physical POV blocking in `scenario_summary` (e.g. walking into doorway, leaning over desk/car window, hopping onto counter).\n"
        )
        take_desc = "5 genuinely different raw off-cam POV skit drafts (ONLY Scarlett visible on screen, guy strictly `[OFF-CAM GUY]`)"
    elif family == "C_two_person_banter":
        family_rules = (
            "FAMILY C (`C_two_person_banter`) FORMAT RULES:\n"
            "- Snappy 2-person banter (`2-4` fast back-and-forth lines between `SCARLETT:` and `GUY:` + a sharp punchline twist at the end).\n"
            "- Format dialogue cleanly with `SCARLETT:` and `GUY:` speaker labels (tags are ignored in word count).\n"
            "- Keep the rhythm punchy, overlapping, and hilarious like a real US couple/flirtatious duo caught on candid phone video.\n"
        )
        take_desc = "5 genuinely different snappy 2-person banter scripts (`2-4` fast back-and-forth lines + sharp punchline twist)"
    else:
        family_rules = (
            "FAMILY A (`A_talking_head`) FORMAT RULES:\n"
            "- Single continuous talking-head take: ONLY Scarlett speaking directly to her iPhone front camera (NO 2nd speaker, NO HER:/GUY: labels).\n"
        )
        take_desc = "5 genuinely different fresh talking-head spoken takes Scarlett (21yo US college girl) could actually say out loud into her iPhone front camera"

    return f"""REAL VIRAL VOICE BANK (STUDY THE CASUAL CADENCE, CONTRACTIONS, MESSY REALISM & CONTRAST — ZERO 4-WORD COPYING FROM ANY OF THESE!):
{bank_block}

TARGET BLUEPRINT TO ADAPT (100% FRESH ORIGINAL SCENARIO — ANTI-SYNONYM-SWAP LAW APPLIES!):
- source_id: {bp['id']}
- family: {family}
- sub_archetype: {sub}
- heat_level: {heat}
- target_duration_sec: {dur}s
- STRICT word count budget: {min_w} to {max_w} spoken words (implied w/s MUST stay inside [{lo_wps}, {hi_wps}]; speaker labels like SCARLETT:/GUY:/[OFF-CAM GUY]: do NOT count as spoken words)
- target_source_transcript (ZERO 4-word overlap AND ZERO synonym-swapping of its nouns/plot!):
  "{bp.get('verbatim_transcript', '')}"
- psych_trigger: {bp.get('layer1_psych_trigger', '')}
- beat_skeleton: {json.dumps(bp.get('layer3_beat_skeleton', []), ensure_ascii=False)}
- vocal_pace_and_cutoff: {bp.get('layer5_vocal_pace_and_cutoff', '')}

{family_rules}
RECENTLY USED SCENARIOS (DO NOT REPEAT THESE SETUPS):
{used_block}

YOUR TASK — WRITE {take_desc}, THEN BRUTALLY KILL THE 4 WEAKEST:
1. ANTI-SYNONYM-SWAP LAW: Do NOT re-skin the source blueprint's nouns or setting! Invent 5 completely distinct real-life US scenarios hitting the SAME `psych_trigger`.
2. Every single candidate MUST be between {min_w} and {max_w} spoken words.
3. Read each candidate out loud in your head. If ANY sentence sounds like an author wrote it, sounds like a romance novel / Wattpad / OF ad / yoga instructor, uses uncontracted stiff English ("I do not", "I cannot", "I have you"), or feels like a lazy synonym-swap of the source, KILL IT ruthlessly in `brutal_critique`.
4. Pick the single rawest, most human, highest-replay take as `winner_index` (0..4) and put the clean final spoken text in `winning_spoken_script`.

Return ONLY this strict JSON object:
{{
  "candidates": [
    {{"angle": "short 3-6 word angle label", "spoken_script": "exact raw spoken script ({min_w}-{max_w} words)"}},
    {{"angle": "...", "spoken_script": "..."}},
    {{"angle": "...", "spoken_script": "..."}},
    {{"angle": "...", "spoken_script": "..."}},
    {{"angle": "...", "spoken_script": "..."}}
  ],
  "brutal_critique": [
    "Candidate 0: 1 blunt sentence judging if it sounds human, fresh, or written/AI/synonym-swap",
    "Candidate 1: ...",
    "Candidate 2: ...",
    "Candidate 3: ...",
    "Candidate 4: ..."
  ],
  "winner_index": 0,
  "winning_spoken_script": "Exact final raw spoken script ({min_w}-{max_w} words, plain ASCII only, natural contractions)",
  "scenario_summary": "1 sentence describing the fresh US setting, physical blocking, time of day, and delivery vibe"
}}"""


def _build_step1_family_d_prompt(
    bp: Dict[str, Any],
    fewshots: List[Dict[str, Any]],
    recent_used: List[Dict[str, Any]],
) -> str:
    dur = 10 if int(bp.get("target_wan_duration", 15)) <= 12 else 15
    sub = str(bp.get("sub_archetype") or "visual_sfx_loop")
    heat = _heat_level_for_sub_archetype(sub)

    used_lines = [
        f"- {u.get('reel_id')}: {u.get('us_setting')} | {u.get('hook_lead')}"
        for u in recent_used[-10:]
    ]
    used_block = "\n".join(used_lines) if used_lines else "- (none yet)"
    bank_block = _format_voice_bank_block(fewshots)

    return f"""REAL VIRAL SILENT VISUAL-LOOP BANK (STUDY THE TIMED-CAPTION RHYTHM, SFX BEATS & SILENT SUBTEXT — ZERO COPYING!):
{bank_block}

TARGET BLUEPRINT TO ADAPT (100% FRESH ORIGINAL VISUAL-GAG LOOP — ANTI-SYNONYM-SWAP LAW APPLIES!):
- source_id: {bp['id']}
- family: D_visual_sfx_loop
- sub_archetype: {sub}
- heat_level: {heat}
- target_duration_sec: {dur}s
- spoken_script budget: 0 to 3 words MAX (strongly prefer "" — pure silent visual performance!)
- source_on_screen_text (DO NOT synonym-swap these exact labels/numbers!):
  "{bp.get('on_screen_text', '')}"
- psych_trigger: {bp.get('layer1_psych_trigger', '')}
- visual_hook_reference: {bp.get('layer2_visual_hook_0_to_1_8s', '')}
- beat_skeleton: {json.dumps(bp.get('layer3_beat_skeleton', []), ensure_ascii=False)}

RECENTLY USED SCENARIOS (DO NOT REPEAT THESE SETUPS):
{used_block}

YOUR TASK — WRITE 5 GENUINELY DIFFERENT SILENT VISUAL-GAG / TIMED-CAPTION LOOP CONCEPTS, THEN BRUTALLY KILL THE 4 WEAKEST:
1. ANTI-SYNONYM-SWAP LAW: Do NOT re-skin the source blueprint's numbers or nouns! Invent 5 completely distinct real-life US silent visual-gag / timed-caption loops hitting the SAME `psych_trigger`.
2. Every candidate MUST include:
   - `angle`: short 3-6 word angle label
   - `visual_concept`: 1-2 sentences describing Scarlett's silent Wan-safe physical acting (pointing, smirks, head shakes, eyebrow raise, open palms, hair-tuck — NO explicit hand-mimes, NO 2nd phone in props)
   - `timed_captions`: list of 2-6 timed caption dicts `{{"t_start": 0.0, "t_end": 2.5, "text": "...", "pos": "upper_middle"}}` spanning 0.0s to {float(dur)}s
   - `sfx_overlays`: list of 1-5 SFX cue dicts `{{"t": 2.0, "sfx_name": "nope_buzzer", "db": -6.0}}` (e.g. `nope_buzzer`, `pop_chime`, `warm_ding`, `soft_whoosh`, `car_chime`)
   - `spoken_script`: "" (default empty string, max 3 words)
3. Brutally kill the 4 weakest concepts in `brutal_critique` and pick 1 winner (`winner_index` 0..4) copied into `winning_concept`.

Return ONLY this strict JSON object:
{{
  "candidates": [
    {{
      "angle": "short 3-6 word label",
      "visual_concept": "1-2 sentences of Wan-safe silent physical acting",
      "timed_captions": [
        {{"t_start": 0.0, "t_end": 3.0, "text": "short casual setup text", "pos": "upper_middle"}},
        {{"t_start": 3.0, "t_end": {float(dur)}, "text": "punchline reveal text", "pos": "center"}}
      ],
      "sfx_overlays": [
        {{"t": 3.0, "sfx_name": "pop_chime", "db": -6.0}}
      ],
      "spoken_script": ""
    }}
  ],
  "brutal_critique": [
    "Candidate 0: 1 blunt sentence judging scroll-stop power, freshness, and loopability",
    "Candidate 1: ...",
    "Candidate 2: ...",
    "Candidate 3: ...",
    "Candidate 4: ..."
  ],
  "winner_index": 0,
  "winning_concept": {{
    "angle": "...",
    "visual_concept": "...",
    "timed_captions": [],
    "sfx_overlays": [],
    "spoken_script": ""
  }},
  "scenario_summary": "1 sentence describing the fresh US setting, time of day, and silent visual vibe"
}}"""


def _build_step1_family_d_repair_prompt(
    bp: Dict[str, Any],
    failed_concept: Dict[str, Any],
    check_report: Dict[str, Any],
) -> str:
    dur = 10 if int(bp.get("target_wan_duration", 15)) <= 12 else 15
    return f"""Your winning Family D silent loop concept failed a mechanical check. Fix ONLY the listed failures while keeping the casual 21yo IG vibe.

FAILED CONCEPT:
{json.dumps(failed_concept, indent=2, ensure_ascii=False)}

EXACT FAILURES TO FIX:
{json.dumps(check_report['fails'], indent=2)}

REQUIREMENTS:
- `spoken_script` MUST be "" (0-3 words max).
- Include at least 2 crisp `timed_captions` spanning 0.0s to {float(dur)}s AND at least 1 `sfx_overlays` cue.
- Plain straight ASCII punctuation only (NO em-dash, NO curly quotes), ZERO AI slop / Wattpad / banned explicit nouns.

Return ONLY this JSON object:
{{
  "winning_concept": {{
    "angle": "...",
    "visual_concept": "...",
    "timed_captions": [{{"t_start": 0.0, "t_end": 3.0, "text": "...", "pos": "upper_middle"}}],
    "sfx_overlays": [{{"t": 3.0, "sfx_name": "pop_chime", "db": -6.0}}],
    "spoken_script": ""
  }},
  "scenario_summary": "1 sentence US setting + vibe"
}}"""


def _build_step1_voice_repair_prompt(
    bp: Dict[str, Any],
    failed_spoken: str,
    check_report: Dict[str, Any],
) -> str:
    dur, min_w, max_w, (lo_wps, hi_wps) = _word_budget_for_blueprint(bp)
    return f"""Your winning spoken script failed a mechanical check. Fix ONLY the listed failures while keeping the exact raw, casual 21yo spoken voice (ZERO Wattpad/erotica/formal prose!).

FAILED SPOKEN SCRIPT ({check_report['word_count']} words, {check_report['implied_wps']} w/s):
"{failed_spoken}"

EXACT FAILURES TO FIX:
{json.dumps(check_report['fails'], indent=2)}

REQUIREMENTS:
- Word count MUST be strictly between {min_w} and {max_w} words for {dur}s (implied w/s in [{lo_wps}, {hi_wps}]).
- Natural contractions only (NO "I do not", "I cannot", "I have you").
- Plain straight ASCII punctuation only (NO em-dash, NO curly quotes).
- ZERO 4-word overlap with source or voice bank.

Return ONLY this JSON object:
{{
  "winning_spoken_script": "fixed raw spoken script ({min_w}-{max_w} words)",
  "scenario_summary": "1 sentence US setting + vibe"
}}"""


def _build_step2_packager_prompt(
    bp: Dict[str, Any],
    idx: int,
    reel_id: str,
    locked_spoken_script: str,
    scenario_summary: str,
    family: str = "A_talking_head",
) -> str:
    dur, min_w, max_w, (lo_wps, hi_wps) = _word_budget_for_blueprint(bp)
    cfg = FAMILY_CONFIG.get(family, FAMILY_CONFIG["A_talking_head"])
    sub = str(bp.get("sub_archetype") or cfg["default_sub"])
    heat = _heat_level_for_sub_archetype(sub)
    engine = cfg["engine"]
    audio_mode = cfg["audio_mode"]
    wc = len(schema.clean_spoken_tokens(locked_spoken_script))
    actual_wps = round(wc / max(float(dur), 1.0), 2)

    if family == "B_offcam_pov":
        cam_example = "Tier 2 First-Person POV Handheld (24mm eye-level seated or doorway POV)"
        blocking_note = (
            "FAMILY B BLOCKING RULE: ONLY Scarlett is visible on screen across all beats (the guy stays strictly off-camera!). "
            "Write 4-6 vivid chronological `beats[]` with clear physical blocking (walking into frame, leaning in, sitting/perching, eye contact, natural prop use) "
            "so the 8-panel hybrid storyboard renders seamlessly."
        )
    elif family == "C_two_person_banter":
        cam_example = "Tier 2 Handheld Candid Phone Video (24mm two-shot medium framing)"
        blocking_note = (
            "FAMILY C SEEDANCE 2.5 BLOCKING RULE: Write 4-6 crisp chronological `beats[]` capturing the 2-person back-and-forth reactions, "
            "body language, playful glances, and sharp punchline twist for Seedance 2.5 720p + 8-panel storyboard."
        )
    else:
        cam_example = "Tier 3 Front-Cam Selfie (24mm propped or handheld)"
        blocking_note = (
            "FAMILY A SINGLE-SHOT RULE: ONLY Scarlett on screen speaking in one continuous unbroken take (no 2nd actor, no cuts). "
            "NEVER include a visible second phone in `props` when filming selfie/propped."
        )

    return f"""Package the LOCKED spoken script below into one canonical ReelSpec v1 JSON object for `{family}` (`{engine}`).

LOCKED SPOKEN SCRIPT (COPY VERBATIM — DO NOT CHANGE A SINGLE WORD!):
"{locked_spoken_script}"

SCENARIO SUMMARY: {scenario_summary}

{blocking_note}

BLUEPRINT VISUAL/CAMERA REFERENCE:
- source_id: {bp['id']}
- family: {family}
- sub_archetype: {sub}
- engine: {engine}
- duration_sec: {dur}
- word_count: {wc} (target_wps: {actual_wps})
- heat_level: {heat}
- visual_hook_reference: {bp.get('layer2_visual_hook_0_to_1_8s', '')}
- vocal_pace_and_cutoff: {bp.get('layer5_vocal_pace_and_cutoff', '')}

REQUIRED OUTPUT JSON SCHEMA (return ONLY this single JSON object):
{{
  "reel_id": "{reel_id}",
  "source_id": "{bp['id']}",
  "family": "{family}",
  "sub_archetype": "{sub}",
  "engine": "{engine}",
  "duration_sec": {dur},
  "heat_level": "{heat}",
  "scene_lock": {{
    "us_setting": "Authentic lived-in US setting matching scenario_summary.",
    "wardrobe": "CLOTHING AND ACCESSORIES ONLY (e.g. oversized gray varsity jersey, white ribbed tank, dainty silver necklace, French-tip nails). NEVER mention hair color, hair length, eyes, bangs, or face!",
    "camera_tier": "{cam_example}",
    "lighting": "Specific natural iPhone lighting matching the setting (Smart HDR neutral or dim night phone-screen glow)",
    "neutral_frame_0": "Exact calm closed-lip starting posture and eye contact at t=0.0s before speaking (Wan-safe, zero explicit hand-mimes)",
    "props": ["optional simple physical prop if needed; NEVER tiny readable phone text; NEVER a visible second phone when filming selfie/propped"]
  }},
  "beats": [
    {{
      "t": "0.0s-3.5s",
      "spoken": "Exact slice 1 of LOCKED SPOKEN SCRIPT",
      "visual_action": "Concrete Wan-safe facial expression / physical blocking / lean-in / everyday prop action",
      "camera_move": "Subtle handheld sway or locked propped frame",
      "storyboard_panel": 1,
      "sfx": ""
    }}
  ],
  "spoken_script": "{locked_spoken_script}",
  "word_count": {wc},
  "target_wps": {actual_wps},
  "why_it_converts_ofm": "1-2 sentences explaining why this drives US male profile visits, replays, comments, and OFM funnel conversion.",
  "post_fx": {{
    "audio_mode": "{audio_mode}",
    "hard_trim_sec": {float(dur)},
    "sfx_overlays": [],
    "timed_captions": [],
    "repurpose_clean": true
  }},
  "ig_caption": "Short 3-9 word candid lowercase IG caption (no AI slop, no Wattpad words, no em-dash, no curly quotes, no banned explicit nouns)."
}}

DOUBLE-CHECK:
- Concatenate all `beats[].spoken` — it MUST equal `spoken_script` verbatim!
- `scene_lock.wardrobe` contains ZERO hair or eye descriptions!
- ZERO Wan-unsafe explicit hand-mimes and ZERO visible second phone in selfie/propped `props`!"""


def _build_step2_family_d_packager_prompt(
    bp: Dict[str, Any],
    idx: int,
    reel_id: str,
    winning_concept: Dict[str, Any],
    scenario_summary: str,
) -> str:
    dur = 10 if int(bp.get("target_wan_duration", 15)) <= 12 else 15
    sub = str(bp.get("sub_archetype") or "visual_sfx_loop")
    heat = _heat_level_for_sub_archetype(sub)
    spoken = str(winning_concept.get("spoken_script") or "").strip()
    wc = len(schema.clean_spoken_tokens(spoken))
    actual_wps = round(wc / max(float(dur), 1.0), 2)

    return f"""Package the LOCKED Family D silent visual-gag / timed-caption loop concept below into one canonical ReelSpec v1 JSON object (`D_visual_sfx_loop`, `wan3_720p_silent_ffmpeg`).

LOCKED WINNING CONCEPT:
{json.dumps(winning_concept, indent=2, ensure_ascii=False)}

SCENARIO SUMMARY: {scenario_summary}

BLUEPRINT REFERENCE:
- source_id: {bp['id']}
- family: D_visual_sfx_loop
- sub_archetype: {sub}
- engine: wan3_720p_silent_ffmpeg
- duration_sec: {dur}
- heat_level: {heat}

REQUIRED OUTPUT JSON SCHEMA (return ONLY this single JSON object):
{{
  "reel_id": "{reel_id}",
  "source_id": "{bp['id']}",
  "family": "D_visual_sfx_loop",
  "sub_archetype": "{sub}",
  "engine": "wan3_720p_silent_ffmpeg",
  "duration_sec": {dur},
  "heat_level": "{heat}",
  "scene_lock": {{
    "us_setting": "Authentic lived-in US setting matching scenario_summary.",
    "wardrobe": "CLOTHING AND ACCESSORIES ONLY (e.g. oversized heather-gray hoodie, dainty silver necklace, French-tip nails). NEVER mention hair color, hair length, eyes, bangs, or face!",
    "camera_tier": "Tier 3 Front-Cam Selfie (24mm propped locked frame)",
    "lighting": "Specific natural iPhone lighting matching the setting (Smart HDR neutral or soft bedroom LED/lamp glow)",
    "neutral_frame_0": "Exact calm closed-lip starting posture and direct eye contact at t=0.0s (Wan-safe, zero explicit hand-mimes)",
    "props": ["optional simple physical prop; NEVER tiny readable phone text; NEVER a visible second phone in selfie/propped"]
  }},
  "beats": [
    {{
      "t": "0.0s-3.5s",
      "spoken": "",
      "visual_action": "Concrete Wan-safe silent acting synced to timed_captions (e.g. points up-right, skeptical eyebrow raise, subtle head shake)",
      "camera_move": "Locked propped frame",
      "storyboard_panel": 1,
      "sfx": "nope_buzzer"
    }}
  ],
  "spoken_script": "{spoken}",
  "word_count": {wc},
  "target_wps": {actual_wps},
  "why_it_converts_ofm": "1-2 sentences explaining why this silent loop drives >150% watch-time replays, comments, and OFM profile visits.",
  "post_fx": {{
    "audio_mode": "silent_plus_sfx_captions",
    "hard_trim_sec": {float(dur)},
    "sfx_overlays": {json.dumps(winning_concept.get('sfx_overlays') or [], ensure_ascii=False)},
    "timed_captions": {json.dumps(winning_concept.get('timed_captions') or [], ensure_ascii=False)},
    "repurpose_clean": true
  }},
  "ig_caption": "Short 3-9 word candid lowercase IG caption (no AI slop, no Wattpad words, no em-dash, no curly quotes, no banned explicit nouns)."
}}

DOUBLE-CHECK:
- `post_fx.audio_mode` MUST be `"silent_plus_sfx_captions"`.
- `post_fx.timed_captions` and `post_fx.sfx_overlays` MUST be populated from the winning concept!
- `spoken_script` MUST stay empty `""` (or <=3 words) and `beats[].spoken` MUST be `""`.
- `scene_lock.wardrobe` contains ZERO hair or eye descriptions!
- ZERO Wan-unsafe explicit hand-mimes and ZERO visible second phone in selfie/propped `props`!"""


def _build_repair_prompt(
    bp: Dict[str, Any],
    failed_spec: Dict[str, Any],
    gate_report: Dict[str, Any],
) -> str:
    family = str(failed_spec.get("family") or bp.get("family") or "A_talking_head")
    dur, min_w, max_w, (lo_wps, hi_wps) = _word_budget_for_blueprint(bp)
    if family == "D_visual_sfx_loop":
        wc_rule = (
            f"2. Keep `spoken_script` as \"\" (0-3 words max), `post_fx.audio_mode` as \"silent_plus_sfx_captions\", "
            f"and ensure `post_fx.timed_captions` and/or `post_fx.sfx_overlays` has >= 1 valid item."
        )
        wc_stat = f"- word_count: {gate_report['word_count']} (REQUIRED: 0 to 3 words for Family D silent loop!)"
    else:
        wc_rule = f"2. Adjust `spoken_script` and `beats[].spoken` so they match verbatim AND total word count is STRICTLY between {min_w} and {max_w} words."
        wc_stat = f"- word_count: {gate_report['word_count']} (REQUIRED: {min_w} to {max_w} words so implied_wps is inside [{lo_wps}, {hi_wps}] for {dur}s!)"

    return f"""Your ReelSpec JSON FAILED the deterministic gate! Fix EVERY failure below while keeping the raw, casual 21yo voice/vibe (ZERO Wattpad prose, ZERO uncontracted robot English) and returning the COMPLETE corrected ReelSpec v1 JSON object.

EXACT GATE FAILURES TO FIX:
{json.dumps(gate_report['hard_fails'], indent=2)}

MEASURED STATS:
{wc_stat}
- implied_wps: {gate_report['implied_wps']}
- first_word: {gate_report['first_word']}
- four_gram_overlaps: {gate_report['four_gram_overlaps']}
- slop_hits: {gate_report['slop_hits']}
- wattpad_hits: {gate_report.get('wattpad_hits', [])}
- explicit_hits: {gate_report['explicit_hits']}
- miami_hits: {gate_report['miami_hits']}
- render_fails: {gate_report['render_fails']}

FAILED SPEC TO REPAIR:
{json.dumps(failed_spec, indent=2, ensure_ascii=False)}

REPAIR RULES:
1. Keep `reel_id`, `source_id`, `family`, `sub_archetype`, `engine`, `duration_sec`, and `heat_level` intact.
{wc_rule}
3. Replace any em-dash with a comma or period, use straight ASCII quotes only, and keep natural contractions.
4. Keep `scene_lock.wardrobe` clothing/accessories ONLY (no hair/eye descriptors), remove any Wan-unsafe explicit hand-mimes, and NEVER put a visible second phone in selfie/propped `props`.
5. Return ONLY the complete repaired ReelSpec JSON object."""


def run_grok_writer(
    blueprints_path: str,
    out_dir: str,
    max_repairs: int = 2,
    record_used: bool = True,
    resume: bool = False,
    limit: Optional[int] = None,
    only_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    with open(blueprints_path, "r", encoding="utf-8") as f:
        blueprints = json.load(f)
    if isinstance(blueprints, dict):
        blueprints = blueprints.get("blueprints", [])

    if only_ids:
        wanted = [x.strip() for x in only_ids if x.strip()]
        by_id = {str(b.get("id")): b for b in blueprints if isinstance(b, dict)}
        blueprints = [by_id[i] for i in wanted if i in by_id]
    if limit is not None and limit > 0:
        blueprints = blueprints[:limit]

    bp_map = {str(b["id"]): b for b in blueprints if isinstance(b, dict) and b.get("id")}
    api_key = get_openrouter_key()
    recent_used = schema.load_used()
    identity_anchor = compiler.load_identity_anchor()
    os.makedirs(out_dir, exist_ok=True)

    results: List[Dict[str, Any]] = []
    specs_out: List[Dict[str, Any]] = []
    candidates_debug: List[Dict[str, Any]] = []
    models_used: List[str] = []

    for idx, bp in enumerate(blueprints, start=1):
        family = str(bp.get("family") or "A_talking_head").strip()
        if family not in FAMILY_CONFIG:
            family = "A_talking_head"
        cfg = FAMILY_CONFIG[family]
        sub = str(bp.get("sub_archetype") or cfg["default_sub"]).strip()
        expected_id = f"grok47_{cfg['prefix']}_{idx:02d}_{bp['id']}"
        fewshots = select_fewshot_transcripts(sub, exclude_code=str(bp["id"]), limit=7)
        fewshot_texts = [str(x.get("transcript") or "") for x in fewshots]

        existing_spec_path = os.path.join(out_dir, expected_id, "reel_spec.json")
        if resume and os.path.exists(existing_spec_path):
            with open(existing_spec_path, "r", encoding="utf-8") as ef:
                spec = schema.normalize_reel_spec(json.load(ef))
            rep = gate.gate_spec(spec, bp_map, extra_ban_transcripts=fewshot_texts)
            if rep["gate_passed"]:
                specs_out.append(spec)
                job_dir = os.path.join(out_dir, expected_id)
                results.append({
                    "index": idx,
                    "reel_id": spec["reel_id"],
                    "source_id": bp["id"],
                    "family": family,
                    "sub_archetype": sub,
                    "model_used": "x-ai/grok-4.7",
                    "repair_passes": 0,
                    "resumed": True,
                    "gate_report": rep,
                    "compiled_dir": job_dir,
                    "compiled_files": sorted(os.listdir(job_dir)),
                })
                continue

        if family == "D_visual_sfx_loop":
            # --- FAMILY D STEP 1: Silent Visual-Gag / Timed-Caption Loop Writer + Brutal Kill Pass ---
            step1_prompt = _build_step1_family_d_prompt(bp, fewshots, recent_used)
            step1_slug, step1_raw = call_grok_openrouter(
                api_key,
                step1_prompt,
                system_prompt=FAMILY_D_WRITER_SYSTEM_PROMPT,
                temperature=0.92,
                reasoning_effort="medium",
                max_tokens=3000,
            )
            models_used.append(step1_slug)

            winning_concept = step1_raw.get("winning_concept") if isinstance(step1_raw.get("winning_concept"), dict) else {}
            scenario_summary = str(step1_raw.get("scenario_summary") or "Softly lit US bedroom, propped locked selfie frame.").strip()
            candidates = step1_raw.get("candidates") if isinstance(step1_raw.get("candidates"), list) else []

            if not winning_concept and candidates and isinstance(candidates[0], dict):
                w_idx = step1_raw.get("winner_index", 0)
                if isinstance(w_idx, int) and 0 <= w_idx < len(candidates):
                    winning_concept = candidates[w_idx]
                else:
                    winning_concept = candidates[0]

            s1_check = _check_family_d_candidate(winning_concept, bp)
            fallback_picked = None
            if not s1_check["passed"] and candidates:
                for ci, cand in enumerate(candidates):
                    if not isinstance(cand, dict):
                        continue
                    ccheck = _check_family_d_candidate(cand, bp)
                    if ccheck["passed"]:
                        winning_concept = cand
                        s1_check = ccheck
                        fallback_picked = ci
                        break

            step1_repairs = 0
            if not s1_check["passed"]:
                step1_repairs = 1
                time.sleep(1.5)
                rep1_prompt = _build_step1_family_d_repair_prompt(bp, winning_concept, s1_check)
                step1_slug, step1_fix = call_grok_openrouter(
                    api_key,
                    rep1_prompt,
                    system_prompt=FAMILY_D_WRITER_SYSTEM_PROMPT,
                    temperature=0.65,
                    reasoning_effort="medium",
                    max_tokens=1600,
                )
                models_used.append(step1_slug)
                if isinstance(step1_fix, dict) and isinstance(step1_fix.get("winning_concept"), dict):
                    winning_concept = step1_fix["winning_concept"]
                    if step1_fix.get("scenario_summary"):
                        scenario_summary = str(step1_fix["scenario_summary"]).strip()
                    s1_check = _check_family_d_candidate(winning_concept, bp)

            candidates_debug.append({
                "index": idx,
                "reel_id": expected_id,
                "source_id": bp["id"],
                "family": family,
                "sub_archetype": sub,
                "step1_model": step1_slug,
                "fewshot_codes": [x.get("code") for x in fewshots],
                "candidates": candidates,
                "brutal_critique": step1_raw.get("brutal_critique", []),
                "winner_index": step1_raw.get("winner_index"),
                "fallback_candidate_index": fallback_picked,
                "step1_repairs": step1_repairs,
                "locked_winning_concept": winning_concept,
                "scenario_summary": scenario_summary,
                "step1_check": s1_check,
            })

            # --- FAMILY D STEP 2: ReelSpec Compiler Packager ---
            time.sleep(1.5)
            step2_prompt = _build_step2_family_d_packager_prompt(bp, idx, expected_id, winning_concept, scenario_summary)
            used_slug, raw_spec = call_grok_openrouter(
                api_key,
                step2_prompt,
                system_prompt=PACKAGER_SYSTEM_PROMPT,
                temperature=0.4,
                reasoning_effort="low",
                max_tokens=1800,
            )
            models_used.append(used_slug)
        else:
            # --- FAMILIES A/B/C STEP 1: Spoken Script Writer + Brutal Kill Pass (reasoning=medium) ---
            step1_prompt = _build_step1_voice_prompt(bp, fewshots, recent_used, family=family)
            step1_slug, step1_raw = call_grok_openrouter(
                api_key,
                step1_prompt,
                system_prompt=VOICE_WRITER_SYSTEM_PROMPT,
                temperature=0.92,
                reasoning_effort="medium",
                max_tokens=3000,
            )
            models_used.append(step1_slug)

            winning_spoken = str(step1_raw.get("winning_spoken_script") or "").strip()
            scenario_summary = str(step1_raw.get("scenario_summary") or "Dim parked US car at night, candid handheld selfie.").strip()
            candidates = step1_raw.get("candidates") if isinstance(step1_raw.get("candidates"), list) else []

            # Local check on winning_spoken; if it failed a mechanical rule, see if another candidate passed cleanly
            s1_check = _check_spoken_candidate_text(winning_spoken, bp, fewshot_texts)
            fallback_picked = None
            if not s1_check["passed"] and candidates:
                for ci, cand in enumerate(candidates):
                    ctext = str(cand.get("spoken_script") or "").strip() if isinstance(cand, dict) else ""
                    if not ctext:
                        continue
                    ccheck = _check_spoken_candidate_text(ctext, bp, fewshot_texts)
                    if ccheck["passed"]:
                        winning_spoken = ctext
                        s1_check = ccheck
                        fallback_picked = ci
                        break

            step1_repairs = 0
            if not s1_check["passed"]:
                step1_repairs = 1
                time.sleep(1.5)
                rep1_prompt = _build_step1_voice_repair_prompt(bp, winning_spoken, s1_check)
                step1_slug, step1_fix = call_grok_openrouter(
                    api_key,
                    rep1_prompt,
                    system_prompt=VOICE_WRITER_SYSTEM_PROMPT,
                    temperature=0.65,
                    reasoning_effort="medium",
                    max_tokens=1600,
                )
                models_used.append(step1_slug)
                if isinstance(step1_fix, dict) and step1_fix.get("winning_spoken_script"):
                    winning_spoken = str(step1_fix["winning_spoken_script"]).strip()
                    if step1_fix.get("scenario_summary"):
                        scenario_summary = str(step1_fix["scenario_summary"]).strip()
                    s1_check = _check_spoken_candidate_text(winning_spoken, bp, fewshot_texts)

            candidates_debug.append({
                "index": idx,
                "reel_id": expected_id,
                "source_id": bp["id"],
                "family": family,
                "sub_archetype": sub,
                "step1_model": step1_slug,
                "fewshot_codes": [x.get("code") for x in fewshots],
                "candidates": candidates,
                "brutal_critique": step1_raw.get("brutal_critique", []),
                "winner_index": step1_raw.get("winner_index"),
                "fallback_candidate_index": fallback_picked,
                "step1_repairs": step1_repairs,
                "locked_winning_spoken": winning_spoken,
                "scenario_summary": scenario_summary,
                "step1_check": s1_check,
            })

            # --- FAMILIES A/B/C STEP 2: ReelSpec Compiler Packager (reasoning=low) ---
            time.sleep(1.5)
            step2_prompt = _build_step2_packager_prompt(bp, idx, expected_id, winning_spoken, scenario_summary, family=family)
            used_slug, raw_spec = call_grok_openrouter(
                api_key,
                step2_prompt,
                system_prompt=PACKAGER_SYSTEM_PROMPT,
                temperature=0.4,
                reasoning_effort="low",
                max_tokens=1800,
            )
            models_used.append(used_slug)

        spec = schema.normalize_reel_spec(raw_spec)
        rep = gate.gate_spec(spec, bp_map, extra_ban_transcripts=fewshot_texts)
        repair_passes = 0

        while not rep["gate_passed"] and repair_passes < max_repairs:
            repair_passes += 1
            time.sleep(1.5)
            rep_prompt = _build_repair_prompt(bp, spec, rep)
            used_slug, repaired_raw = call_grok_openrouter(
                api_key,
                rep_prompt,
                system_prompt=PACKAGER_SYSTEM_PROMPT,
                temperature=0.45,
                reasoning_effort="low",
                max_tokens=1800,
            )
            models_used.append(used_slug)
            spec = schema.normalize_reel_spec(repaired_raw)
            rep = gate.gate_spec(spec, bp_map, extra_ban_transcripts=fewshot_texts)

        specs_out.append(spec)
        compiled_manifest = None
        if rep["gate_passed"]:
            compiled_manifest = compiler.compile_single_spec(
                spec,
                out_dir,
                identity_anchor=identity_anchor,
                record_scenario=record_used,
            )
            recent_used = schema.load_used()

        results.append({
            "index": idx,
            "reel_id": spec["reel_id"],
            "source_id": bp["id"],
            "family": family,
            "sub_archetype": sub,
            "step1_model": step1_slug,
            "model_used": used_slug,
            "step1_repairs": step1_repairs,
            "repair_passes": repair_passes,
            "fewshot_codes": [x.get("code") for x in fewshots],
            "gate_report": rep,
            "compiled_dir": compiled_manifest["job_dir"] if compiled_manifest else None,
            "compiled_files": list(compiled_manifest["files"].keys()) if compiled_manifest else [],
        })
        time.sleep(1.5)

    # Save batch specs + candidates debug + showrunner report
    batch_specs_path = os.path.join(out_dir, "reel_specs_batch.json")
    with open(batch_specs_path, "w", encoding="utf-8") as f:
        json.dump(specs_out, f, indent=2, ensure_ascii=False)

    debug_path = os.path.join(out_dir, "candidates_debug.json")
    with open(debug_path, "w", encoding="utf-8") as f:
        json.dump(candidates_debug, f, indent=2, ensure_ascii=False)

    report = {
        "writer": "grok4.7_v62_4family",
        "models_used_unique": sorted(set(models_used)),
        "primary_model_used": models_used[0] if models_used else "",
        "total": len(results),
        "passed_and_compiled": sum(1 for r in results if r["gate_report"]["gate_passed"]),
        "failed": sum(1 for r in results if not r["gate_report"]["gate_passed"]),
        "batch_specs_path": batch_specs_path,
        "candidates_debug_path": debug_path,
        "out_dir": os.path.abspath(out_dir),
        "items": results,
    }
    report_path = os.path.join(out_dir, "showrunner_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return report


def run_from_json(
    specs_json_path: str,
    blueprints_path: Optional[str],
    out_dir: str,
    record_used: bool = False,
) -> Dict[str, Any]:
    with open(specs_json_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    specs = gate.extract_specs_list(payload)
    bp_map = gate.load_blueprints_map(blueprints_path)
    identity_anchor = compiler.load_identity_anchor()
    os.makedirs(out_dir, exist_ok=True)

    results: List[Dict[str, Any]] = []
    for idx, raw_spec in enumerate(specs, start=1):
        spec = schema.normalize_reel_spec(raw_spec)
        rep = gate.gate_spec(spec, bp_map)
        compiled_manifest = None
        if rep["gate_passed"]:
            compiled_manifest = compiler.compile_single_spec(
                spec,
                out_dir,
                identity_anchor=identity_anchor,
                record_scenario=record_used,
            )
        results.append({
            "index": idx,
            "reel_id": spec["reel_id"],
            "source_id": spec["source_id"],
            "family": spec["family"],
            "sub_archetype": spec["sub_archetype"],
            "gate_report": rep,
            "compiled_dir": compiled_manifest["job_dir"] if compiled_manifest else None,
            "compiled_files": list(compiled_manifest["files"].keys()) if compiled_manifest else [],
        })

    report = {
        "writer": "from_json",
        "source_json": os.path.abspath(specs_json_path),
        "total": len(results),
        "passed_and_compiled": sum(1 for r in results if r["gate_report"]["gate_passed"]),
        "failed": sum(1 for r in results if not r["gate_report"]["gate_passed"]),
        "out_dir": os.path.abspath(out_dir),
        "items": results,
    }
    report_path = os.path.join(out_dir, "showrunner_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="God Reels Compiler v6.2 — Full 4-Family Voice-Craft OFM Showrunner CLI")
    ap.add_argument("--blueprints", default="", help="Path to 5-Layer blueprints.json")
    ap.add_argument("--writer", choices=["grok4.7"], default=None, help="LLM writer backend (grok4.7 via OpenRouter)")
    ap.add_argument("--from-json", dest="from_json", default="", help="Path to pre-written Swarm/Gemini ReelSpec JSON ($0 API)")
    ap.add_argument("--out", required=True, help="Output directory for compiled job folders")
    ap.add_argument("--max-repairs", type=int, default=2, help="Max auto-repair passes for Step 2 packager (default: 2)")
    ap.add_argument("--no-record-used", action="store_true", help="Do not write to references/used_scenarios.json")
    ap.add_argument("--resume", action="store_true", help="Reuse already-compiled passing specs in --out")
    ap.add_argument("--limit", type=int, default=None, help="Max blueprints to process")
    ap.add_argument("--ids", default="", help="Comma-separated blueprint source_ids to run (e.g. DWugBMdErdH,DW7JhjFkv5j)")
    args = ap.parse_args()

    if not args.writer and not args.from_json:
        ap.error("Specify either --writer grok4.7 or --from-json <specs.json>")

    if args.from_json:
        report = run_from_json(
            specs_json_path=args.from_json,
            blueprints_path=args.blueprints or None,
            out_dir=args.out,
            record_used=not args.no_record_used,
        )
    else:
        if not args.blueprints:
            ap.error("--blueprints is required when using --writer grok4.7")
        only_ids = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else None
        report = run_grok_writer(
            blueprints_path=args.blueprints,
            out_dir=args.out,
            max_repairs=args.max_repairs,
            record_used=not args.no_record_used,
            resume=args.resume,
            limit=args.limit,
            only_ids=only_ids,
        )

    compact = {
        "writer": report["writer"],
        "models_used_unique": report.get("models_used_unique", []),
        "total": report["total"],
        "passed_and_compiled": report["passed_and_compiled"],
        "failed": report["failed"],
        "out_dir": report["out_dir"],
        "items": [
            {
                "reel_id": it["reel_id"],
                "source_id": it["source_id"],
                "family": it.get("family", ""),
                "step1_model": it.get("step1_model", ""),
                "model_used": it.get("model_used", ""),
                "passed": it["gate_report"]["gate_passed"],
                "wc": it["gate_report"]["word_count"],
                "wps": it["gate_report"]["implied_wps"],
                "step1_repairs": it.get("step1_repairs", 0),
                "repairs": it.get("repair_passes", 0),
                "hard_fails": it["gate_report"]["hard_fails"],
                "compiled_files": it.get("compiled_files", []),
                "compiled_dir": it["compiled_dir"],
            }
            for it in report["items"]
        ],
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
    return 0 if report["failed"] == 0 and report["passed_and_compiled"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
