# Family A Reverse-Engineer `70/30` Playbook (No-API HoleBot Runbook)

> **Scope:** Family A = **Solo Talking Head** Reels (one creator, one take, direct to lens: car rants, double-meaning cutoffs, binary comment traps, GF-warmth ASMR, innocent confessions).
> **Cost:** `$0` LLM/media API. No OpenRouter, Grok, Claude API, OpenAI, Higgsfield or WaveSpeed calls during decode/write/gate. Do NOT run `script_writers_room.py` or `grok_script_tournament.py`. **`Gemini 4 Neon (High)` (`gemini-4-neon-high`)** is the default `$0`-API Watch+Write+Critic model (native video+audio vision + high quota headroom, avoiding Opus account rate limits); only local Python runs.
> **First proven run:** Scarlett Batch 1 (`family_a_batch1/`): 6 blueprints -> 6 primary + 6 alt scripts -> `local_gate.py` 0 hard fails.

---

## 1. The Pipeline

```mermaid
flowchart LR
    A["Local .mp4 winner"] --> B["Gemini 4 Neon (High) decoder: watch mp4 + 0.5s contact sheet"]
    B --> C["blueprints.json + blueprints.md (5-Layer)"]
    C --> D["Gemini 4 Neon (High) writer (gemini-4-neon-high): 2 x 70/30 candidates per blueprint"]
    D --> E["scripts.json + scripts.md"]
    E --> F["local_gate.py (deterministic)"]
    F --> G["Cold critic (Gemini 4 Neon High, adversarial)"]
    G -->|"revise (max 2 rounds)"| D
    G -->|"pass"| H["Nano Banana 2.1 first frame -> Wan 3.0 720p -> WaveSpeed 1080p"]
```

| Role | Agent | Owns | Never does |
|---|---|---|---|
| Decoder | **Gemini 4 Neon (High)** (`gemini-4-neon-high`, native video+audio) | `blueprints.json`, `blueprints.md`, `contact_sheets/` | Writes scripts, trusts cached labels without watching |
| Writer | **Gemini 4 Neon (High)** (`gemini-4-neon-high`, default `$0`-API writer — high quota headroom, avoids Opus rate limits) | `<creator>_family_a_scripts.json` + `.md` | Calls any API, paraphrases the source topic, sanitizes heat |
| Gate + Critic | **Gemini 4 Neon (High)** + local Python | `local_gate.py`, `audit_report.md` | Edits scripts (reports; writer fixes) |

Swarm handoffs: decoder posts `@<writer> [done]` -> writer posts `@<critic> [done]` -> critic posts `@<writer> [revise] <line-level fixes>` or `@coordinator [done]`.

---

## 2. Stage 1 - Decode (Gemini 4 Neon High — `gemini-4-neon-high`)

1. **Verify Family A:** watch the `.mp4` with `read_file` (video + audio). Reject or swap anything that isn't a solo English talking head (skits with a second on-camera person = Family B).
2. **Contact sheet at 0.5s** (local ffmpeg, no API):
   ```powershell
   ffmpeg -y -i "<clip>.mp4" -vf "fps=2,scale=270:-1,tile=6x10" -frames:v 1 "contact_sheets\<id>_sheet.jpg"
   ```
   Use it to timestamp gestures (fist-to-lips mime, finger-shush, lean-back reveal, lens brush) to ±0.5s.
3. **Transcribe verbatim** by listening, including non-verbal censors as bracket tags (`[slurp]`, `[snap-tap]`, `[tongue-mime]`). Count words with the gate tokenizer (whitespace split, strip non-alphanumerics, contractions = 1 token).
4. **Write the 5-Layer Blueprint** (schema in §6.1):
   - **L1 Psych trigger:** the desire or ego mechanism (e.g. "absolves silent male insecurity with zero judgment").
   - **L2 Visual/posture hook 0-1.8s:** camera tier, framing, wardrobe, exact gesture timing.
   - **L3 Beat skeleton:** 3-5 timestamped beats with word budgets and function.
   - **L4 Comment/replay trap:** why people rewatch and what they comment.
   - **L5 Vocal pace and cutoff:** measured w/s, pitch/volume shifts, pause lengths, how it ends.
5. Pick `target_wan_duration` (`10` or `15`) and `sub_archetype` from §4.

---

## 3. Stage 2 - Write (Gemini 4 Neon High — `gemini-4-neon-high`)

### 3.1 Inputs to load first
- `profiles/<creator>.md` (look lock, attire library, persona vault)
- `references/scripting_engine_70_30.md`, `references/viral_script_dna_bank.json`, `references/ig_slop_lexicon.json`
- `skills/market-backgrounds/SKILL.md` (BG-01..BG-09, camera tiers, realism suffixes)
- `blueprints.json` + `blueprints.md`

### 3.2 The `70/30` contract (per blueprint)

| Layer | 70% LOCKED (copy the mechanism) | 30% INVENTED (never copy the surface) |
|---|---|---|
| L1 Psych trigger | Same exact desire/ego mechanism | New real-life topic that triggers it |
| L2 Hook posture | Same camera tier, framing distance, gesture *type* and timing | New gesture *content* native to the new topic (steering crank instead of slurp mime) |
| L3 Beats | Same beat order, beat functions, proportional timestamps, word budget | New lines in every beat |
| L4 Trap | Same comment/replay mechanism (binary, ambiguity, polarization, loop) | New bait wording |
| L5 Cadence | Same w/s band, pitch shifts, pause placement, cutoff style | New words carrying them |

**Heat-Parity Topic-Invention Test:** If you can describe the new script with the source's exact topic noun, it's a synonym swap. Change the *scenario/angle* inside the **SAME spicy/desire heat tier** — NEVER sanitize a spicy/horny/bedroom/toxic-baddie viral hook into wholesome chores, parking, traffic, car hobbies, or corporate emails. Keep FIU/Florida strictly in visual wardrobe/backgrounds (`FIU` hoodie, palm trees, LHD SUV) — NEVER narrow spoken hooks to hyper-local Miami landmarks (`PG5`, `FIU parking`, `I-95`, `Calle Ocho`). Keep verb collocations real and aimed straight at US male scrollers so they click bio -> Telegram -> buy.

### 3.3 Word budget (duration-normalized)
Long sources won't fit a Wan single take, so never budget against the raw source word count:

```
word_budget_ref = clamp(source_word_count * min(1, T / source_duration_sec),
                        arch_min_wps * T, arch_max_wps * T)
script_word_count within +/-12% of word_budget_ref
```
`T` = `target_wan_duration`. Writer w/s bands: `fast_rant 3.2-3.8`, `double_meaning_cutoff / binary_comment_trap / innocent_confession 2.7-3.3`, `gf_warmth_asmr 1.8-2.4`. Scale every L3 beat timestamp proportionally to `T`, with the last spoken syllable landing at `T - 0.3s` to `T - 0.4s`.

### 3.4 Hard writing laws (zero exceptions)
1. **Word 1 is pure hook.** Banned as literal Word 1: `OK`, `Okay`, `So`, `Wait`, `Like`, `Hold on`, `OMG`, `Hey guys`, `Honestly`, `Listen`, `Bro`, `Yo`, `Literally`, `Alright`, `Um`, `Well`, `Story time`, `Stop scrolling`.
2. No em-dashes, en-dashes, curly quotes, unicode ellipsis. No ASCII `...` on `fast_rant`. No bracket gesture tags inside `spoken_script` (the gate counts them as words); gestures live in the delivery cue.
3. No `ig_slop_lexicon.json` words, phrases or structures (watch `hack`, `vital`, `journey`, `level up`, `you're welcome`, rule-of-three `x, y, and z.` triads, 3+ CAPS words in a row, `who else` / `thoughts?` endings).
4. No cute 2-word tagline closers: `Your move.`, `Just saying.`, `Good luck.`, `Stay mad.`, `Try me.`, `Your call.`, `Earn it.`
5. **IG-Safe Explicit-Intent OFM Heat (NON-NEGOTIABLE):**
   - **Heat Parity Is Part of the 70% Lock:** NEVER sanitize a spicy/horny/bedroom/toxic-baddie viral hook into wholesome chores, parking, traffic, car hobbies, or corporate emails. If the source hook is bedroom/desire/temptation, the `70/30` original MUST stay at the exact same spicy/desire heat level so US male scrollers click bio -> Telegram -> buy.
   - **IG-Safe Boundary (Only Ban Raw Explicit Anatomy Nouns):** Avoid raw banned words (`cock`, `dick`, `pussy`, `cum`, `blowjob`, `fuck`) while keeping 100% unmistakable bedroom/desire intent (`round two`, `two minutes`, `3am`, `lights on`, `on top`, `waking you up`, `ruin every other girl`, `good boy`, `hair messed up`, plus natural `[lip-bite]`/`[smirk]`/`[gesture]` cues in the delivery cue).
   - **National-US Spoken Hook Rule:** Keep FIU/Florida strictly in visual wardrobe/backgrounds (`FIU` hoodie, palm trees, LHD SUV) — NEVER narrow spoken hooks to hyper-local Miami landmarks (`PG5`, `FIU parking`, `I-95`, `Calle Ocho`).
6. **Zero 4-gram overlap** with `verbatim_transcript` (gate tokenizer). Watch for: `i dont care its`, `and i dont care`, `before we go to`, `it has to happen`, `the most fun thing`, `what is wrong with`, `good good good youre`.
7. Real spoken US Gen-Z English: `gonna`, `wanna`, `don't`, `you're`, `kinda`, self-corrections (`Sorry. No I'm not.`), 1-2 CAPS peaks max.
8. **Specificity pass:** add 2-3 concrete markers per script as digits or mid-sentence proper nouns (`2 minutes`, `3am`, `round 2`, `10 minutes`, `Sunday morning`, `2am text`, `45 minutes`, `Friday night`). Spelled-out numbers and ALL-CAPS acronyms don't count for `ig_human_detect` specificity.
9. **Burstiness pass:** for 25+ word scripts, use 4+ sentences of 3+ words with lengths that swing hard (e.g. 4 / 14 / 3 / 5). Sentences of 2 words or fewer are ignored by the detector.

### 3.5 Candidates
For each blueprint, write **2 radically different candidates**: `option_a_primary` (strongest) and `option_b_alt` (backup in a different domain, not a reword of A). Then self-check by running `local_gate.py` locally before posting `[done]`.

---

## 4. Sub-Archetype Cheat Sheet (Family A)

| `sub_archetype` | Writer w/s | Gate w/s | Wan T | Locked skeleton | Cutoff |
|---|---|---|---|---|---|
| `fast_rant` | 3.2-3.8 | 3.0-4.0 | 15 | Bold thesis > nasal strawman > "No!" snap-back > excuses > soft 2nd-person reassurance | Crisp hand-drop on the last word |
| `double_meaning_cutoff` | 2.7-3.3 | 2.4-3.6 | 10 | Vice 1 > Vice 2 (deadpan fry) > "But me?" lean-back reveal > bright payoff | Hard cut <150ms after the final consonant |
| `binary_comment_trap` | 2.7-3.3 | 2.4-3.6 | 15 | Two-gesture either/or > mock-apology insistence > whisper-lean question > two-point pitch + own joy > callback CTA | 0.4s closed-lip smirk |
| `innocent_confession` | 2.7-3.3 | 2.4-3.6 | 15 | "Girls who hate X" hot take + mime > hands-on details > "try again" logic > whiny parody of other girls > 0.6s stare > exasperated one-liner | Loud snap-close punchline |
| `gf_warmth_asmr` | 1.8-2.4 | 1.6-2.6 | 15 | Shush (+lens brush) > soft command > "I'm just..." tactile action at lens edge > praise word/cascade | Drawn-out whisper + 0.3s gaze |

---

## 5. Synonym Swap (FAIL) vs True `70/30` (PASS)

| Source (`id`) | FAIL: synonym swap / paraphrase | Why it fails | PASS: true 70/30 (IG-Safe Explicit-Intent OFM Heat) |
|---|---|---|---|
| `DaQ_HiRt1E5` "Coke's going to ruin your nose... alcohol... liver... ruin your life" | "Weed's gonna wreck your lungs, sugar's gonna wreck your teeth. But me? I'm gonna wreck your life." | Same vice-damages-body-part domain, same verbs swapped for synonyms, same payoff word | "Late nights are gonna ruin your sleep, and bad habits are gonna ruin your focus. But me? I'm gonna ruin every other girl for you after one weekend." |
| `DWugBMdErdH` "more than 30 minutes, I don't care... too much caffeine" | "If it takes over half an hour, whatever. Maybe you had too much coffee." | Same act, same time claim, caffeine became coffee. 4-gram risk on `i dont care its` | "If you only last 2 minutes the first time, I don't care. Maybe you waited all week for me, maybe you're nervous. Relax, we're doing round 2 anyway." |
| `DbObZUypbB_` "I'm just fixing your blanket. Good." | "I'm just tucking in your comforter. Nice." | Blanket became comforter, Good became Nice | "Keep the lights on for me. Don't move, I'm climbing on top and pulling your hair back. There. Good boy." |
| `DcByC9ZhNc3` "go to sleep for me... fixing your blanket... good, good, good" | "Get some rest for me... straightening your sheets... good, good, good, good" | Same action, and `good good good good` is a 4-gram hard fail | "Shh, it's 3am, stop talking. Lay back for me, hands on my waist, stay right there while I take care of you. Good. Good boy." |
| `DW7JhjFkv5j` "before we go to sleep, I'm either [A] or [B]... You pick." | "Before we fall asleep, it's either [A] or [B]. You choose." | Same frame word-for-word with synonyms, same gesture pair | "At 3am I'm either waking you up with my hair messed up, or keeping you up for round 2. First, you won't sleep, second, you won't complain. You pick." |
| `DWiJGj0DFlO` "I don't understand girls who hate [X]... What is wrong with you?" | "I don't get girls who dislike [X]... What's wrong with you?" | Same act, same closer, only filler changed | "Girls who hate keeping the lights on confuse me so bad. I wanna see your face when you lose control, watch you beg for round 2. Ugh, I'm shy. Grow up." |

**Rule of thumb:** a PASS script should make a viewer who knows the source think "same energy, different girl, different story", never "she copied that".

---

## 6. JSON Schemas

### 6.1 `blueprints.json` (decoder output: array)
```json
{
  "id": "DWugBMdErdH",
  "mp4_path": "C:\\...\\DWugBMdErdH.mp4",
  "contact_sheet_path": "C:\\...\\contact_sheets\\DWugBMdErdH_sheet.jpg",
  "duration_sec": 23.172,
  "target_wan_duration": 15,
  "sub_archetype": "fast_rant",
  "verbatim_transcript": "If I'm [slurp] and it takes more than 30 minutes, ...",
  "word_count": 78,
  "measured_wps": 3.37,
  "on_screen_text": "",
  "layer1_psych_trigger": "string",
  "layer2_visual_hook_0_to_1_8s": "string",
  "layer3_beat_skeleton": [
    {"beat": "hook", "time_range": "0.0s-3.5s", "word_budget": 12, "function": "string"}
  ],
  "layer4_comment_replay_hook": "string",
  "layer5_vocal_pace_and_cutoff": "string"
}
```

### 6.2 `<creator>_family_a_scripts.json` (writer output: array, 1 object per blueprint)
```json
{
  "source_id": "DWugBMdErdH",
  "title": "We're Doing Round Two Anyway (2-Minute Reassurance Rant)",
  "sub_archetype": "fast_rant",
  "target_wan_duration": 15,
  "source_word_count": 78,
  "source_duration_sec": 23.172,
  "word_budget_ref": 51,
  "spoken_script": "If you only last 2 minutes the first time, I don't care. ...",
  "word_count": 56,
  "target_wps": 3.73,
  "layer3_beat_map": [
    {"beat": "hook", "time_range": "0.0s-3.8s", "words": 14, "line": "string"}
  ],
  "why_70_30_works": "70% LOCKED: ...\n30% INVENTED: ...",
  "first_frame_cue": "Nano Banana 2.1 prompt (BG archetype + creator lock + US attire + realism suffix)",
  "wan3_720p_delivery_cue": "Wan 3.0 720p single-take direction with timestamps and cutoff",
  "ig_caption": "short lowercase raw caption",
  "option_b_alt": {
    "title": "string",
    "scenario": "string",
    "spoken_script": "string",
    "word_count": 55
  }
}
```
Required by `local_gate.py`: `source_id`, `title`, `sub_archetype`, `target_wan_duration`, `spoken_script`, `word_count`, `target_wps`, `why_70_30_works`, `first_frame_cue`, `wan3_720p_delivery_cue`, `ig_caption`, `option_b_alt`. Recommended: `word_budget_ref`, `source_word_count`, `source_duration_sec`, `layer3_beat_map`. Keep `word_count` equal to the gate tokenizer count (±1 or the gate warns).

---

## 7. Stage 3 - Local Gate + Cold Critic

### 7.1 `local_gate.py` HARD FAILS (any one fails the script)
| Check | Rule |
|---|---|
| Word budget | `abs(word_count - word_budget_ref) / word_budget_ref > 18%` (raw source drift is logged as info only) |
| Pace | `word_count / target_wan_duration` outside the gate w/s band (§4) |
| 4-gram | Any shared 4-gram with `verbatim_transcript` (lowercased, whitespace tokens stripped to `[a-z0-9]`) |
| Word 1 | First token in `{ok, okay, so, wait, like, hold, omg, hey, honestly, listen, bro, yo, literally}` |
| Typography | Em-dash, en-dash, curly quotes, unicode ellipsis, hard/invisible spaces, `...` on `fast_rant` |
| Slop | Any `ig_slop_lexicon.json` word, phrase or structure regex |
| Closers | `your move`, `just saying`, `good luck`, `stay mad`, `try me` anywhere |
| IG-Safe | Only raw explicit anatomy/banned nouns (`cock`, `dick`, `pussy`, `cum`, `blowjob`, `fuck`, `onlyfans`); unmistakable bedroom/desire intent (`round two`, `two minutes`, `3am`, `lights on`, `on top`, `waking you up`, `ruin every other girl`, `good boy`, `hair messed up`) is ALLOWED and REQUIRED for Heat Parity |

It also reports `ig_human_detect.py --json` (`BURSTINESS`, `SPECIFICITY`, `SLOP DENSITY`, `FINGERPRINT`, `VOICE`) honestly. Scripts under 25 words, or with fewer than 4 sentences of 3+ words, sit at the 50.0 floor; that's format-limited, not slop. Target `PASS (>=70, min>=55)` on every 15s script.

Run it:
```powershell
cd <batch_dir>; python local_gate.py
```

### 7.2 Cold critic rubric (each primary scored 1-10, ship at >= 8.5)
1. **True 70/30 originality + Heat Parity + National-US Spoken Hook:** angle changed while matching the source's exact spicy/desire heat tier (zero wholesome sanitization, zero hyper-local Miami landmarks in speech), not a disguised paraphrase (§5 test).
2. **Real 20yo voice:** sounds like an off-the-cuff iPhone take, with zero copywriter cadence and zero "seductive poetry".
3. **First 1.8s scroll-stop + comment/replay tension:** gesture plus first clause hook instantly, and L4 bait is present.
4. **Wan single-shot feasibility:** one take, no props Wan can't render (hands leave frame instead of holding tiny objects), no lighting changes mid-shot, last syllable before `T - 0.3s`.

Repair loop: critic posts `[revise]` with line-level fixes, the writer makes surgical edits to BOTH `.json` and `.md` and re-runs the gate, then posts `[revised]`. Max 2 rounds, then escalate to the coordinator.

---

## 8. Production Handoff: Wan 3.0 `720p` -> WaveSpeed `1080p`

1. **First frame:** Nano Banana 2.1 (`nano_banana_2_1`, `1k`, `9:16`, `thinking_level: high`), Image 1 = creator face ref. Use the exact BG archetype from `market-backgrounds` that matches the source's camera tier and lighting preset (night car = BG-01, overcast SUV = BG-02, low-angle wood-ceiling bedroom = BG-03, phone-glow bedroom = BG-04, pillow = BG-05, garage = BG-08, overcast Florida exterior = BG-09). Neutral closed-lip start expression and the realism suffix are mandatory. Visual-gate via `read_file`.
2. **Optional bust pass:** per the creator profile (WaveSpeed Seedream 5.5 edit), re-gated via `read_file`.
3. **Video:** Higgsfield `wan3_0` at **`720p` (`15 cr`)**, `10s` or `15s`, Image 1 = 6-panel character sheet, Image 2 = approved first frame. Prompt = `wan3_720p_delivery_cue` + the `spoken_script` verbatim in quotes. Native audio only: no music, no added SFX, no cuts, no zooms unless the source did one. Every ASMR sound (pull-chain click, cable click, fabric rustle) must come from an on-screen or just-off-frame hand action.
4. **Watch-gate the 720p:** lip-sync on the final word, no invented extra words after the last line, cutoff lands where the cue says, eyes stay open and awake (creator lock), no RHD or foreign tells.
5. **Upscale winners:** WaveSpeed `bytedance/video-upscaler` -> `1080p` (`$0.015`), then mux the untouched original Wan audio back in. Never re-generate the voice at this stage.
6. **Post:** use the `ig_caption` as-is (lowercase, no hashtag wall). If the source relied on an on-screen POV overlay (e.g. `DbObZUypbB_`), move that ambiguity into the caption instead of burning text into the video.

---

## 9. Quick Run Checklist (HoleBot)
- [ ] Decoder watched every `.mp4` and built 0.5s contact sheets
- [ ] `blueprints.json` has all 5 layers + `verbatim_transcript` + `word_count` + `duration_sec`
- [ ] Writer computed `word_budget_ref` per §3.3 and scaled beat timestamps
- [ ] 2 candidates per blueprint in different domains, primary + alt
- [ ] `local_gate.py`: 0 primary hard fails, 0 alt hard fails
- [ ] `ig_human_detect` PASS on 15s scripts (or the floor is explained)
- [ ] Cold critic >= 8.5/10 on all primaries
- [ ] Handoff: Nano Banana 2.1 -> Wan 3.0 720p -> watch-gate -> WaveSpeed 1080p + original audio
