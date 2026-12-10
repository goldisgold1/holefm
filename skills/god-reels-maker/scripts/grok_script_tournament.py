#!/usr/bin/env python3
"""God Reels Maker v4.1 — Dynamic Vertical 70/30 Scripting Tournament (`x-ai/grok-4.7`) + IG-Safety / Anti-Slop / Word-Window Gate."""
import argparse
import json
import os
import re
import subprocess
import urllib.request

BANNED_SLOP = {
    "delve", "elevate", "tapestry", "journey", "symphony", "chaos",
    "unleash", "game-changer", "obsessed", "revolutionary", "vibes",
    "testament", "beacon", "hack", "mind-blowing", "stunning", "transformative",
    "seamless", "effortless", "leverage", "unreal",
}

BANNED_PHRASES = [
    "link in bio",
    "comment below",
    "follow for more",
    "hey guys",
    "welcome back",
    "let's dive in",
    "you need this",
    "in this video",
    "holy grail",
    "changed my life",
    "hits different",
    "trust me on this",
    "ten out of ten",
    "10/10",
    "and honestly?",
    "stop scrolling",
    "story time",
]

# Positional first-word warmup ban (Higgsfield monologue-craft): allowed mid-sentence, BANNED as literal Word 1
BANNED_FIRST_OPENERS = [
    "okay wait", "okay so", "alright so", "yeah so", "right so",
    "wait what", "hold on", "so basically", "hey guys", "oh my god",
    "ok", "okay", "alright", "so", "um", "well", "like", "wait", "omg", "guys",
]

IG_UNSAFE_EXPLICIT = {
    "cock", "dick", "pussy", "cum", "cumming",
    "blowjob", "fuck", "fucking", "onlyfans", "nsfw",
}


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


def call_grok(api_key, prompt, system_prompt, model_slug="x-ai/grok-4.7"):
    last_err = None
    for slug in [model_slug, "x-ai/grok-4.6", "x-ai/grok-4.5", "openai/gpt-4.1-mini"]:
        payload = {
            "model": slug,
            "temperature": 0.92,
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
                "X-Title": "GodReelsStudioV41",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                return slug, json.loads(content)
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"OpenRouter Grok call failed: {last_err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-dir", required=True)
    ap.add_argument("--vertical", required=True, help="Active vertical brief / audience / vibe (e.g. 'US College GF Car Rants', 'Goth Alt Late-Night', 'Gym Girl POV')")
    ap.add_argument("--creator-persona", default="chill, unbothered 21-year-old American girl recording a candid iPhone Reel")
    ap.add_argument("--target-geo", default="US")
    ap.add_argument("--mode", choices=["remix_70_30", "original_70_30"], default="original_70_30")
    ap.add_argument("--scene", default="vertical-native candid lived-in location")
    ap.add_argument("--voltage", type=int, default=8)
    ap.add_argument("--duration-sec", type=float, default=10.0)
    ap.add_argument("--min-words", type=int, default=0)
    ap.add_argument("--max-words", type=int, default=0)
    ap.add_argument("--raw-subtext", default="")
    ap.add_argument("--source-transcript", default="")
    ap.add_argument("--vocal-env", choices=["daytime", "bedroom_asmr"], default="daytime")
    args = ap.parse_args()

    # Exact Higgsfield wan3_0 spoken word budgets
    if args.duration_sec <= 6.5:
        min_w = args.min_words or 9
        max_w = args.max_words or 14
    elif args.duration_sec <= 11.0:
        min_w = args.min_words or 18
        max_w = args.max_words or 24
    else:
        min_w = args.min_words or 29
        max_w = args.max_words or 37

    api_key = get_openrouter_key()
    system_prompt = (
        f"You are a top-0.1% viral Instagram Reels scriptwriter adapting dynamically to the active vertical: {args.vertical}. "
        f"Creator voice & persona: {args.creator_persona}. Target market: {args.target_geo}. "
        "You master IG-Safe Explicit-Intent OFM Heat (ZERO PG-13 sanitization): keep 100% of bedroom, horny, toxic-baddie, "
        "and ASMR buyer intent while banning ONLY raw explicit anatomy/platform nouns (cock, dick, pussy, cum, cumming, "
        "blowjob, fuck, fucking, onlyfans, nsfw). NEVER write corny LLM poetry ('Earn it. I'm patient.'), ad voice, or raw banned nouns. "
        "Sound 100% like an unscripted real human talking casually to one friend. Return strict JSON only."
    )

    prompt = f"""Generate 8 distinct viral Instagram Reels spoken scripts tailored to this vertical for Higgsfield Wan 3.0 ({args.duration_sec}s):

- Vertical: {args.vertical}
- Mode: {args.mode}
- Target Geo / Idioms: {args.target_geo}
- Scene Context: {args.scene}
- Target Emotional / Desire Voltage: {args.voltage}/10
- Core Angle / Subtext Direction: {args.raw_subtext or 'Adapt naturally to what wins inside this vertical'}
- Source Outlier Transcript (ZERO shared 4-word sequences allowed): {args.source_transcript or 'None (100% original)'}
- STRICT Word Window: {min_w} to {max_w} spoken words TOTAL (calibrated for {args.duration_sec}s Wan 3.0 natural speech + 1 natural breath pause + 0.8s unbothered outro — NEVER exceed {max_w} words!).

NON-NEGOTIABLE RULES:
1. IG-SAFE EXPLICIT-INTENT OFM HEAT (ZERO PG-13 SANITIZATION): Keep 100% of bedroom/horny/toxic-baddie/ASMR buyer intent (spicy bedroom phrasing like round two, 3am, lights on, on top, good boy is ENCOURAGED); ban ONLY raw explicit anatomy/platform nouns (cock, dick, pussy, cum, cumming, blowjob, fuck, fucking, onlyfans, nsfw) and link-in-bio.
2. POSITIONAL FIRST-WORD BAN (0.1s HOOK LAW): Literal Word 1 MUST be pure hook content (drop straight mid-thought / mid-event / direct challenge). STRICTLY FORBIDDEN as the literal first word(s): 'OK', 'Okay', 'Okay so', 'Okay wait', 'Alright', 'So', 'Yeah so', 'Um', 'Well', 'Like', 'Wait', 'Wait what', 'Hold on', 'OMG', 'Hey guys', 'Story time', 'Stop scrolling'. (Fine mid-sentence, NEVER Word 1!)
3. PERFORMED HUMAN SPEECH (NO LLM POETRY): Use natural contractions ('gonna', 'don't', 'you're'), 1-2 CAPS emphasis words max for real vocal peak (e.g. 'My AC just DIED again'), 1 natural '...' breath pause before the twist, and a blunt real-world closer ('Poor me.', 'Big sacrifice.', 'Be for real.'). NEVER write dramatic two-sentence romance-novel closers or banned filler ('literally', 'obsessed', 'hits different', 'game-changer').
4. TRUE VARIATION: Rotate angle, friction point, hook pattern (H1-H5), and emotional temperature across all 8 candidates — zero synonym recycling.

For EACH of the 8 candidates, return JSON fields:
- `mechanism`: short label for the psychological hook used
- `wan3_exact_script`: exact plain spoken string with natural `...` pause ready for Wan 3.0 `EXACT SCRIPT:`
- `hook_swaps`: array of 2 alternate 0-2s opening lines that pair with the same payoff
- `innocent_surface_70`: 5-word summary of the innocent 70% cover
- `subtext_voltage_30`: 5-word summary of the 30% hook/subtext
- `highlight_word`: single punchiest trigger word for optional caption emphasis
- `emotional_temp`: short tone label (e.g. `chill_unbothered`, `soft_warm`, `dry_deadpan`, `playful_amused`)
- `scroll_stop_score`: honest 1.0-10.0 score for target audience thumb-stop + 70/30 deniability + replay/comment pull
- `why`: 1 short sentence why it wins in this vertical

Return strict JSON: {{"candidates": [ ... ]}}"""

    used_model, raw = call_grok(api_key, prompt, system_prompt)
    cands = raw.get("candidates", [])
    evaluated = []
    for idx, c in enumerate(cands):
        spoken = (c.get("wan3_exact_script") or c.get("spoken_clean") or "").strip()
        toks = clean_tokens(spoken)
        lower_sp = spoken.lower()
        wc = len(toks)
        slop_hits = sorted(set(toks) & BANNED_SLOP)
        phrase_hits = [p for p in BANNED_PHRASES if p in lower_sp]
        explicit_hits = sorted(set(toks) & IG_UNSAFE_EXPLICIT)
        first_one = toks[0] if toks else ""
        first_two = " ".join(toks[:2]) if len(toks) >= 2 else ""
        bad_opener = first_two if first_two in BANNED_FIRST_OPENERS else (first_one if first_one in BANNED_FIRST_OPENERS else "")
        ov_count, ov_phrases = max_4gram_overlap(spoken, args.source_transcript)
        in_window = (min_w - 2) <= wc <= (max_w + 2)
        passed = in_window and (not slop_hits) and (not phrase_hits) and (not explicit_hits) and (not bad_opener) and (ov_count == 0)
        score = float(c.get("scroll_stop_score") or c.get("eleven_pm_guy_score") or 7.0)
        if not passed:
            score -= 5.0
        c["id"] = idx + 1
        c["spoken_clean"] = spoken
        c["word_count"] = wc
        c["target_window"] = f"{min_w}-{max_w}"
        c["slop_hits"] = slop_hits + phrase_hits
        c["bad_first_word"] = bad_opener or None
        c["ig_explicit_hits"] = explicit_hits
        c["four_gram_overlaps"] = ov_phrases
        c["gate_passed"] = passed
        c["final_rank_score"] = round(score, 2)
        evaluated.append(c)

    evaluated.sort(key=lambda x: x["final_rank_score"], reverse=True)
    winner = evaluated[0] if evaluated else {}
    out = {
        "version": "4.1",
        "vertical": args.vertical,
        "target_geo": args.target_geo,
        "model_used": used_model,
        "mode": args.mode,
        "duration_sec": args.duration_sec,
        "target_word_window": f"{min_w}-{max_w}",
        "target_voltage": args.voltage,
        "winner": winner,
        "candidates": evaluated,
    }
    os.makedirs(args.job_dir, exist_ok=True)
    out_path = os.path.join(args.job_dir, "tournament.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(json.dumps({"model": used_model, "vertical": args.vertical, "winner": winner, "passed_count": sum(1 for x in evaluated if x["gate_passed"]), "saved": out_path}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
