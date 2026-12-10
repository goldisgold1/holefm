#!/usr/bin/env python3
"""God Reels Maker v5.0 — 3-Pass Multi-Format Fast-Paced Viral Script Writers' Room.

Fixes EVERY weakness of v4.1 single-pass Grok:
1. Real-market pacing budgets (3.0-3.8 w/s for fast_rant / punchy_tease vs 1.6 w/s grandma speed).
2. Grounded in real watched 442K-14.8M outlier DNA (viral_script_dna_bank.json).
3. Hard-bans the robotic `[Clause] ... [fragment]. [2-word tagline].` AI cadence deterministically.
4. Supports 8 non-dance market formats (talking rants, girl-code exposes, cutoff wordplay,
   comment traps, GF warmth, solo+off-cam POV guy skits, 2-shot hypocrisy skits, pose+text hooks).
5. TRUE 3-Pass Writers' Room with SEPARATE adversarial Critic model (no self-grading bias!).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DNA_PATH = os.path.join(HERE, "..", "references", "viral_script_dna_bank.json")

BANNED_SLOP = {
    "delve", "elevate", "tapestry", "journey", "symphony", "chaos",
    "unleash", "game-changer", "obsessed", "revolutionary", "vibes",
    "testament", "beacon", "hack", "mind-blowing", "stunning", "transformative",
    "seamless", "effortless", "leverage", "unreal", "narrative", "masterclass",
}

BANNED_PHRASES = [
    "link in bio", "comment below", "follow for more", "hey guys",
    "welcome back", "let's dive in", "you need this", "in this video",
    "holy grail", "changed my life", "hits different", "trust me on this",
    "ten out of ten", "10/10", "and honestly?", "stop scrolling", "story time",
]

BANNED_FIRST_OPENERS = [
    "okay wait", "okay so", "alright so", "yeah so", "right so",
    "wait what", "hold on", "so basically", "hey guys", "oh my god",
    "ok", "okay", "alright", "so", "um", "well", "like", "wait", "omg", "guys",
]

IG_UNSAFE_EXPLICIT = {
    "cock", "dick", "pussy", "cum", "cumming",
    "blowjob", "fuck", "fucking", "onlyfans", "nsfw",
}

# Catches the classic AI `[clause] ... [1-3 words]. [1-3 words].` robotic tagline template
ROBOTIC_DOUBLE_FRAG_RE = re.compile(
    r"(?:\.\.\.|—)\s*[^.!?]{2,28}[.!?]\s+[A-Za-z0-9' ]{2,20}[.!?]\s*$"
)


def get_openrouter_key():
    if os.environ.get("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"].strip()
    ssh_key = r"<YOUR_SSH_KEY_PATH>"
    if os.path.exists(ssh_key):
        cmd = [
            "ssh", "-i", ssh_key, "-o", "StrictHostKeyChecking=no",
            "root@<MAIN_VPS_IP>",
            "grep -E '^OPENROUTER_API_KEY=' /home/admin/reels-expert/.env | head -n 1 | cut -d= -f2-"
        ]
        out = subprocess.check_output(cmd, text=True, timeout=12).strip().strip('"').strip("'")
        if out:
            return out
    raise RuntimeError("OPENROUTER_API_KEY not found in local env or VPS .env")


def clean_tokens(text):
    t = re.sub(r"\[[^\]]*\]", " ", text.lower())
    t = re.sub(r"\b(?:her|him|guy|girl|shot\s*\d+)\s*:\s*", " ", t)
    return re.findall(r"[a-z0-9']+", t)


def max_4gram_overlap(cand_text, source_text):
    if not source_text:
        return 0, []
    src_toks = clean_tokens(source_text)
    cand_toks = clean_tokens(cand_text)
    if len(src_toks) < 4 or len(cand_toks) < 4:
        return 0, []
    src_4 = {tuple(src_toks[i:i + 4]) for i in range(len(src_toks) - 3)}
    hits = [" ".join(cand_toks[i:i + 4]) for i in range(len(cand_toks) - 3) if tuple(cand_toks[i:i + 4]) in src_4]
    return len(hits), hits


def call_llm(api_key, prompt, system_prompt, model_candidates, temperature=0.95):
    last_err = None
    for slug in model_candidates:
        payload = {
            "model": slug,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        }
        if slug.startswith("x-ai/grok-4."):
            payload["reasoning"] = {"effort": "low"}
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://hole.fm",
                "X-Title": "GodReelsWritersRoomV5",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=50) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"].strip()
                # Strip markdown code fences if a non-strict model wraps JSON
                if content.startswith("```"):
                    content = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", content, flags=re.S).strip()
                return slug, json.loads(content)
        except Exception as e:
            last_err = f"{slug}: {e}"
            continue
    raise RuntimeError(f"All OpenRouter models failed ({model_candidates}): {last_err}")


def pick_word_window(dna, pace_mode, duration_sec, min_override, max_override, fmt_key):
    if fmt_key == "pose_text_hook":
        return (min_override or 0, max_override or 6)
    pb = dna["measured_pacing_benchmarks"][pace_mode]["word_budgets"]
    # Pick closest duration bucket
    buckets = sorted((int(k), v) for k, v in pb.items())
    lo, hi = buckets[-1][1]
    for sec, rng in buckets:
        if duration_sec <= sec + 1.0:
            lo, hi = rng
            break
    if duration_sec > 16:
        wps = dna["measured_pacing_benchmarks"][pace_mode]["target_wps"]
        lo = int(round(duration_sec * (wps - 0.3)))
        hi = int(round(duration_sec * (wps + 0.35)))
    return (min_override or lo, max_override or hi)


def detect_formula_tells(spoken, banned_closers):
    tells = []
    lower = spoken.lower().strip()
    if "..." in spoken:
        # Ellipses slow Wan 3.0 down into theatrical TTS pauses; allow at most 0 on fast_rant, 1 on soft
        tells.append("contains_ellipsis")
    if ROBOTIC_DOUBLE_FRAG_RE.search(spoken):
        tells.append("robotic_double_fragment_closer")
    # Check ending 4 words for banned sassy AI closers
    tail = re.sub(r"[^a-z0-9'\s]", " ", lower).strip()
    tail_words = " ".join(tail.split()[-4:])
    for cl in banned_closers:
        if tail.endswith(cl) or (f" {cl}" in f" {tail_words}" and len(tail_words) <= len(cl) + 8):
            tells.append(f"banned_ai_closer:{cl}")
    return tells


def deterministic_gate(cand, min_w, max_w, source_transcript, pace_mode, fmt_key, banned_closers):
    spoken = (cand.get("spoken_script") or cand.get("wan3_exact_script") or "").strip()
    toks = clean_tokens(spoken)
    wc = len(toks)
    lower_sp = spoken.lower()
    slop_hits = sorted(set(toks) & BANNED_SLOP)
    phrase_hits = [p for p in BANNED_PHRASES if p in lower_sp]
    explicit_hits = sorted(set(toks) & IG_UNSAFE_EXPLICIT)

    first_one = toks[0] if toks else ""
    first_two = " ".join(toks[:2]) if len(toks) >= 2 else ""
    bad_opener = ""
    if fmt_key != "pose_text_hook":
        bad_opener = first_two if first_two in BANNED_FIRST_OPENERS else (first_one if first_one in BANNED_FIRST_OPENERS else "")

    ov_count, ov_phrases = max_4gram_overlap(spoken, source_transcript)
    formula_tells = detect_formula_tells(spoken, banned_closers)
    if pace_mode == "intimate_asmr":
        formula_tells = [t for t in formula_tells if t != "contains_ellipsis"]

    tol = 3 if fmt_key != "pose_text_hook" else 2
    in_window = (max(0, min_w - tol)) <= wc <= (max_w + tol)

    hard_fails = []
    if not in_window:
        hard_fails.append(f"word_count_{wc}_outside_{min_w}-{max_w}")
    if slop_hits or phrase_hits:
        hard_fails.append("slop:" + ",".join(slop_hits + phrase_hits))
    if explicit_hits:
        hard_fails.append("ig_explicit:" + ",".join(explicit_hits))
    if bad_opener:
        hard_fails.append(f"bad_word1:{bad_opener}")
    if ov_count > 0:
        hard_fails.append("4gram_overlap")
    if any(t.startswith("banned_ai_closer") or t == "robotic_double_fragment_closer" for t in formula_tells):
        hard_fails.append("ai_formula_closer")
    if pace_mode == "fast_rant" and "contains_ellipsis" in formula_tells:
        hard_fails.append("slow_ellipsis_in_fast_rant")

    return {
        "word_count": wc,
        "in_window": in_window,
        "slop_hits": slop_hits + phrase_hits,
        "ig_explicit_hits": explicit_hits,
        "bad_first_word": bad_opener or None,
        "four_gram_overlaps": ov_phrases,
        "formula_tells": formula_tells,
        "hard_fails": hard_fails,
        "gate_passed": len(hard_fails) == 0,
    }


def main():
    dna = json.load(open(DNA_PATH, encoding="utf-8"))
    fmt_choices = list(dna["formats"].keys())

    ap = argparse.ArgumentParser()
    ap.add_argument("--job-dir", required=True)
    ap.add_argument("--format", dest="fmt_key", choices=fmt_choices, default="talking_girl_code_expose")
    ap.add_argument("--pace", choices=["fast_rant", "punchy_tease", "intimate_asmr", "auto"], default="auto")
    ap.add_argument("--vertical", default="US College Girlfriend · Candid Car / Bedroom Viral Reels (Men 20-34)")
    ap.add_argument("--creator-persona", default="playful, sharp-tongued 20yo Miami college girl talking to her camera like she's ranting to one friend on FaceTime")
    ap.add_argument("--target-geo", default="US")
    ap.add_argument("--scene", default="dim parked night car interior, oversized US varsity jersey")
    ap.add_argument("--angle", default="", help="Specific premise, joke, or outlier concept to explore")
    ap.add_argument("--source-transcript", default="")
    ap.add_argument("--duration-sec", type=float, default=0.0)
    ap.add_argument("--min-words", type=int, default=0)
    ap.add_argument("--max-words", type=int, default=0)
    ap.add_argument("--count", type=int, default=8, help="Pass 1 raw ideas to generate (top 6 rewritten & judged)")
    args = ap.parse_args()

    fmt_spec = dna["formats"][args.fmt_key]
    pace_mode = fmt_spec["default_pace"] if args.pace == "auto" else args.pace
    duration_sec = args.duration_sec or float(fmt_spec["default_duration"])
    min_w, max_w = pick_word_window(dna, pace_mode, duration_sec, args.min_words, args.max_words, args.fmt_key)
    pace_spec = dna["measured_pacing_benchmarks"][pace_mode]
    banned_closers = dna["banned_ai_closer_cliches"]

    api_key = get_openrouter_key()

    # =========================================================================
    # PASS 1 — RAW UNHINGED WRITERS' ROOM IDEATION (Grok 4.7, high creativity)
    # =========================================================================
    benchmarks_txt = "\n".join(f"  - {b}" for b in fmt_spec["real_benchmarks"])
    rules_txt = "\n".join(f"  - {r}" for r in fmt_spec["structural_rules"])

    p1_sys = (
        "You are the head comedy & viral Instagram Reels writers' room director for a top 0.1% US creator. "
        "You HATE AI-sounding copywriting, corny thirst-bot begging, and formulaic punchlines. "
        "You think in real human psychology, relatable chaos, sharp IG-Safe Explicit-Intent OFM Heat (bedroom, horny, toxic-baddie, ASMR buyer intent — ZERO PG-13 sanitization), "
        "banning ONLY raw explicit anatomy/platform nouns (cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw). "
        "Return strict JSON only."
    )
    p1_user = f"""Brainstorm {args.count} WILDLY DIFFERENT, genuinely funny/sharp Reel concepts for this format:

- Format: {args.fmt_key} ({fmt_spec['label']})
- Vertical & Audience: {args.vertical}
- Creator Voice: {args.creator_persona}
- Scene: {args.scene}
- Duration & Real Pacing: {duration_sec:.0f}s @ {pace_mode} ({pace_spec['target_wps']} words/sec -> STRICT {min_w}-{max_w} spoken words!)
- Angle / Seed Premise: {args.angle or 'Pick fresh high-replay ideas native to this format'}
- Source Transcript (ZERO 4-word overlap allowed): {args.source_transcript or 'None (100% original)'}

REAL 442K-14.8M MARKET BENCHMARKS FOR THIS FORMAT (study the psychology & messy human rhythm, NEVER copy lines):
{benchmarks_txt}

FORMAT-SPECIFIC RULES:
{rules_txt}

HARD ANTI-SLOP LAWS:
1. NEVER write thirsty-bot direct invites ('come up', 'stay over tonight', 'crash on my couch'). Let subtext, girl-code exposure, deadpan innocence, or comedy carry 100% of the heat!
2. IG-SAFE EXPLICIT-INTENT OFM HEAT (ZERO PG-13 SANITIZATION): Keep 100% of bedroom/horny/toxic-baddie/ASMR buyer intent; ban ONLY raw explicit anatomy/platform nouns (cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw).
3. ZERO synonym recycling across the {args.count} ideas — every concept must use a DIFFERENT angle, comedic twist, or human truth.
4. For `skit_pov_offcam_guy`, include both her lines (`HER:`) and brief off-camera guy lines (`GUY:`) in the spoken script.
5. For `skit_2shot_hypocrisy`, explicitly split `SHOT 1` (indignant claim) and `SHOT 2` (immediate contradiction).
6. For `pose_text_hook`, keep spoken_script empty or <=5 words and put the killer hook in `on_screen_text`.

Return JSON:
{{
  "ideas": [
    {{
      "id": 1,
      "angle_tag": "2-4 word label",
      "premise": "1 sentence explaining the real human psychology / joke why people replay & comment",
      "raw_draft": "rough spoken draft ({min_w}-{max_w} words, fast natural speech)",
      "on_screen_text": "optional punchy IG text overlay (empty string if pure spoken)",
      "ending_type": "abrupt_cutoff | mid_laugh | deadpan_question | hard_cut_reveal | warm_fade",
      "energy_level": "3.5/5 to 5/5 (or 2/5 for ASMR)"
    }}
  ]
}}"""

    p1_model, p1_raw = call_llm(
        api_key, p1_user, p1_sys,
        ["x-ai/grok-4.7", "x-ai/grok-4.6", "openai/gpt-4.1"],
        temperature=0.98,
    )
    ideas = p1_raw.get("ideas", [])[:args.count]

    # =========================================================================
    # PASS 2 — MESSY SPOKEN AMERICAN HUMANIZATION & FAST-PACING REWRITE
    # =========================================================================
    p2_sys = (
        "You are an elite spoken-dialogue script doctor who turns drafts into 100% indistinguishable, fast-paced, "
        "messy real 20-year-old American speech for Instagram Reels (3.2-3.8 words/second). "
        "You Ruthlessly DESTROY anything that sounds written, symmetric, or AI-generated. Return strict JSON only."
    )
    ellipsis_rule = (
        "ZERO `...` ellipses anywhere (ellipses make the video AI pause slowly!). Use rapid commas, em-dashes `—` for self-interruptions, and brisk phrasing."
        if pace_mode != "intimate_asmr"
        else "Gentle natural pauses allowed for soft bedtime warmth."
    )
    p2_user = f"""Rewrite these {len(ideas)} concepts into FINAL, camera-ready spoken scripts that sound 100% like an unscripted 20yo US girl talking fast on her iPhone.

TARGET SPECS:
- Format: {args.fmt_key} | Duration: {duration_sec:.0f}s | Pace: {pace_mode} ({pace_spec['target_wps']} w/s)
- STRICT Spoken Word Count: {min_w} to {max_w} words TOTAL per script! (Hit the REAL fast-paced 210 WPM density!)
- {ellipsis_rule}

FATAL AI PATTERNS YOU MUST EXTERMINATE ON SIGHT:
1. ZERO CLEVER METAPHORS OR CREATIVE-WRITING WIT: Real 20yo girls NEVER say quirky brand-deck metaphors like "plastic reunion", "emotionally clocked out", "overtime moment", "auditioning for a hostage scene", or announce the bit ("Peak girl-code:", "Pro tip:"). Use PLAIN, BLUNT, SIMPLE EVERYDAY WORDS a real college girl actually says out loud!
2. NEVER end with a cute 2-word sassy closer or fragment tagline (STRICTLY BANNED endings: {', '.join(banned_closers[:18])}, "zero chance", etc. — NO `[clause] ... [2-word]. [2-word].` rhythm!).
3. NEVER start literal Word 1 with recording-warmup filler (`OK`, `Okay`, `So`, `Wait`, `Alright`, `Um`, `Well`, `Like`, `Hold on`, `OMG`, `Hey guys`, `Guys`). Start straight mid-thought, mid-rant, or direct challenge!
4. SPOKEN SENTENCE FLOW (Shorts Studio Law): Most sentences should be 10-18 words chained casually with "and", "so", "but", "then", "because" — occasional short punch or rhetorical question ("right?", "what did you think?"), NEVER a string of choppy fragments or symmetrical AI clauses!
5. Bake 1-2 natural CAPS vocal emphasis spikes max (e.g. `ACTUALLY`, `NEVER`, `EVERY`) — never respell phonetically.
6. Keep 100% IG-Safe Explicit-Intent OFM Heat (ban ONLY raw explicit anatomy/platform nouns: cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw; NEVER sanitize bedroom heat into PG-13 coffee-shop fluff). Zero 4-word overlap with source transcript: {args.source_transcript or 'None'}.

PLAIN REAL-HUMAN RHYTHM EXAMPLE (notice ZERO metaphors, ZERO sassy 2-word closers — just plain fast speech):
"Do guys genuinely think I keep accidentally leaving my charger at their place? Because I pack a spare one in my bag on purpose just so I have an excuse to pull back up at midnight."

INPUT IDEAS:
{json.dumps(ideas, ensure_ascii=False, indent=2)}

For EACH concept, output a rewritten candidate with:
- `id`: matching id
- `angle_tag`: short label
- `spoken_script`: exact plain spoken script for Wan 3.0 ({min_w}-{max_w} words; if `skit_pov_offcam_guy`, format as `HER: ... / GUY: ...`; if `skit_2shot_hypocrisy`, format as `SHOT 1: ... | SHOT 2: ...`)
- `on_screen_text`: punchy optional IG overlay (empty string if pure talking head)
- `delivery_direction`: 1 concrete sentence telling Wan 3.0 the exact vocal speed, energy arc, lean-in/expression shift, and ending cut (e.g., rapid-fire 3.5 w/s, mocking eyebrow raise mid-line, abrupt cut right on the last syllable)
- `audio_bed_rec`: `car_cabin_raw` | `room_tone_raw` | `outdoor_air_raw` | `soft_music_under_voice` | `trending_music_no_voice`
- `hook_swaps`: 2 radically different 0-2s opening hooks (ZERO banned Word-1 openers!)
- `innocent_surface_70`: short summary of IG-safe cover
- `subtext_hook_30`: short summary of why people replay / comment / click profile

Return JSON: {{"candidates": [ ... ]}}"""

    p2_model, p2_raw = call_llm(
        api_key, p2_user, p2_sys,
        ["anthropic/claude-sonnet-4.5", "anthropic/claude-3.7-sonnet", "openai/gpt-4.1", "x-ai/grok-4.7"],
        temperature=0.82,
    )
    rewritten = p2_raw.get("candidates", [])

    def run_critic(cands_in, critic_models):
        gated_loc = []
        for idx, c in enumerate(cands_in):
            c["id"] = c.get("id", idx + 1)
            g = deterministic_gate(c, min_w, max_w, args.source_transcript, pace_mode, args.fmt_key, banned_closers)
            c["gate"] = g
            c["measured_wps"] = round(g["word_count"] / max(duration_sec, 1.0), 2)
            gated_loc.append(c)

        p3_sys_loc = (
            "You are a brutally honest, cynical Instagram Reels Creative Director who rejects 80% of scripts. "
            "You do NOT grade gently. Any line that sounds like an LLM wrote it, uses quirky creative-writing metaphors, "
            "a predictable setup-pause-tagline rhythm, begs awkwardly like a thirst-bot, or moves too slowly for 2026 IG Reels gets crushed below 7.0. "
            "Only genuinely plain, sharp, fast, real-human, replay-worthy scripts clear 8.5+. Return strict JSON only."
        )
        p3_user_loc = f"""Brutally critique and rank these {len(gated_loc)} candidates for format `{args.fmt_key}` ({duration_sec:.0f}s @ {pace_mode}, target {min_w}-{max_w} words).

Score EACH candidate on 5 strict axes (0.0 to 2.0 each, sum = 0.0 to 10.0):
1. `human_voice` (0-2): Would a real 20yo US girl actually blurt this out plain & unscripted to her phone? Deduct hard for quirky metaphors, brand-deck wit, or sassy 2-word closers!
2. `fast_pace_hook` (0-2): Instant 0.1s scroll-stop + real fast conversational momentum (zero dead air or slow setup)?
3. `true_70_30_wit` (0-2): Clever relatable psychology, girl-code honesty, double-meaning, or comedic hypocrisy — NOT awkward thirst-bot begging — while 100% IG-safe?
4. `comment_replay_pull` (0-2): Gives viewers an irresistible urge to replay, argue in comments, finish a cutoff, or check her profile?
5. `wan3_actability` (0-2): Easy for 1-shot or 2-shot Wan 3.0 to perform expressively with tight lip-sync and zero multi-actor chaos?

CANDIDATES:
{json.dumps([{
    "id": c["id"],
    "angle_tag": c.get("angle_tag"),
    "spoken_script": c.get("spoken_script"),
    "on_screen_text": c.get("on_screen_text"),
    "word_count": c["gate"]["word_count"],
    "wps": c["measured_wps"],
    "hard_fails": c["gate"]["hard_fails"],
} for c in gated_loc], ensure_ascii=False, indent=2)}

Return JSON:
{{
  "verdicts": [
    {{
      "id": 1,
      "human_voice": 1.8,
      "fast_pace_hook": 1.7,
      "true_70_30_wit": 1.8,
      "comment_replay_pull": 1.7,
      "wan3_actability": 1.8,
      "total_score": 8.8,
      "sounds_like_ai": false,
      "brutal_critique": "1 razor-sharp sentence explaining what hits or what kills it"
    }}
  ]
}}"""
        c_model, c_raw = call_llm(api_key, p3_user_loc, p3_sys_loc, critic_models, temperature=0.25)
        vmap = {v["id"]: v for v in c_raw.get("verdicts", [])}
        scored = []
        for c in gated_loc:
            v = vmap.get(c["id"], {})
            scores = [
                float(v.get("human_voice", 1.2)),
                float(v.get("fast_pace_hook", 1.2)),
                float(v.get("true_70_30_wit", 1.2)),
                float(v.get("comment_replay_pull", 1.2)),
                float(v.get("wan3_actability", 1.2)),
            ]
            critic_total = round(sum(scores), 2)
            pen = 0.0
            if not c["gate"]["gate_passed"]:
                pen += 4.0
            if v.get("sounds_like_ai"):
                pen += 2.0
            final_rank = round(max(0.0, critic_total - pen), 2)
            c["critic"] = {
                "model": c_model,
                "human_voice": scores[0],
                "fast_pace_hook": scores[1],
                "true_70_30_wit": scores[2],
                "comment_replay_pull": scores[3],
                "wan3_actability": scores[4],
                "critic_total": critic_total,
                "sounds_like_ai": bool(v.get("sounds_like_ai", False)),
                "brutal_critique": v.get("brutal_critique", ""),
            }
            c["final_rank_score"] = final_rank
            scored.append(c)
        scored.sort(key=lambda x: x["final_rank_score"], reverse=True)
        return c_model, scored

    # =========================================================================
    # PASS 3 — SEPARATE ADVERSARIAL VIRAL CRITIC (Grok 4.7 first — razor sharp!)
    # =========================================================================
    critic_models = ["x-ai/grok-4.7", "openai/gpt-4.1", "anthropic/claude-sonnet-4.5"]
    if p2_model == critic_models[0]:
        critic_models = critic_models[1:] + [critic_models[0]]

    p3_model, final = run_critic(rewritten, critic_models)

    # =========================================================================
    # PASS 4 — SELF-HEALING CRITIC-DRIVEN REPAIR LOOP (Only if top score < 8.2)
    # =========================================================================
    repair_ran = False
    if (not final) or final[0]["final_rank_score"] < 8.2:
        repair_ran = True
        top_for_repair = final[:4]
        p4_user = f"""The Creative Director REJECTED these drafts for sounding too written/metaphorical or missing the {min_w}-{max_w} word window.
REWRITE the top {len(top_for_repair)} into 100% PLAIN, BLUNT, FAST, REAL 20-year-old US speech fixing EVERY single critique note below.

STRICT RULES FOR THIS REPAIR:
- Exact word count: STRICTLY {min_w}-{max_w} spoken words! Count carefully!
- ZERO quirky creative-writing metaphors! Plain everyday words ONLY!
- ZERO announcing the joke ("Peak girl-code:", "Pro tip:") and ZERO sassy 2-word tagline closers!
- {ellipsis_rule}
- ZERO banned Word-1 openers (`OK`, `Okay`, `So`, `Wait`, `Like`, `Alright`, `Hold on`, `OMG`).
- Chain natural clauses with "and", "so", "but", "because" like a real voice note or FaceTime rant.

REJECTED DRAFTS + EXACT CRITIC ROASTS:
{json.dumps([{
    "id": c["id"],
    "angle_tag": c.get("angle_tag"),
    "old_script": c.get("spoken_script"),
    "word_count": c["gate"]["word_count"],
    "hard_fails": c["gate"]["hard_fails"],
    "critic_roast": c["critic"]["brutal_critique"],
} for c in top_for_repair], ensure_ascii=False, indent=2)}

Return the exact same JSON schema: {{"candidates": [ ... ]}} with all fields (`id`, `angle_tag`, `spoken_script`, `on_screen_text`, `delivery_direction`, `audio_bed_rec`, `hook_swaps`, `innocent_surface_70`, `subtext_hook_30`)."""
        _, p4_raw = call_llm(
            api_key, p4_user, p2_sys,
            ["anthropic/claude-sonnet-4.5", "anthropic/claude-3.7-sonnet", "x-ai/grok-4.7", "openai/gpt-4.1"],
            temperature=0.78,
        )
        repaired = p4_raw.get("candidates", [])
        if repaired:
            _, repaired_scored = run_critic(repaired, critic_models)
            for r in repaired_scored:
                r["repaired_pass4"] = True
            # Merge best repaired with originals
            final = sorted(repaired_scored + final, key=lambda x: x["final_rank_score"], reverse=True)

    winner = final[0] if final else {}

    out = {
        "version": "5.1",
        "format": args.fmt_key,
        "pace_mode": pace_mode,
        "duration_sec": duration_sec,
        "target_word_window": f"{min_w}-{max_w}",
        "target_wps": pace_spec["target_wps"],
        "models": {"pass1_ideation": p1_model, "pass2_humanize": p2_model, "pass3_critic": p3_model, "pass4_repair_ran": repair_ran},
        "recommended_post_finisher": {
            "speed_multiplier": pace_spec["default_speed_multiplier"],
            "trim_pauses_over_sec": pace_spec["trim_pauses_over_sec"],
            "audio_env": fmt_spec["default_audio_env"],
        },
        "passed_count": sum(1 for x in final if x["gate"]["gate_passed"] and not x["critic"]["sounds_like_ai"]),
        "winner": winner,
        "candidates": final,
    }
    os.makedirs(args.job_dir, exist_ok=True)
    out_path = os.path.join(args.job_dir, f"writers_room_{args.fmt_key}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    # Compact readable summary to stdout
    summary = {
        "saved": out_path,
        "format": args.fmt_key,
        "pace_mode": pace_mode,
        "target_window": f"{min_w}-{max_w}w / {duration_sec:.0f}s",
        "models": out["models"],
        "passed_count": out["passed_count"],
        "top3": [
            {
                "rank": i + 1,
                "score": c["final_rank_score"],
                "wc": c["gate"]["word_count"],
                "wps": c["measured_wps"],
                "gate_ok": c["gate"]["gate_passed"],
                "fails": c["gate"]["hard_fails"],
                "script": c.get("spoken_script"),
                "on_screen_text": c.get("on_screen_text"),
                "critique": c["critic"]["brutal_critique"],
            }
            for i, c in enumerate(final[:3])
        ],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
