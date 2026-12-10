# Creator Profile: Scarlett (`BC-01`)

> Plug-in Creator Profile #1 for **God Reels Maker v5.2**. Keep all creator-specific IDs, visual traits, Home Base refs, outfits, and voice locks inside this profile — NEVER hardcode them into the vertical-agnostic Master Skill (`SKILL.md`).

---

## 1. Locked Identity & Master Assets
* **Persona:** 20–21yo American college girl (`FIU | Miami, Florida`), chill, unbothered, conversational US English cadence.
* **Permanent 6-Panel Character Reference Sheet (`Image 1` for `wan3_0`):**
  * **Local Plugin Path:** `skills/god-reels-maker/assets/scarlett_6panel_sheet_v1.png`
  * **VPS Synced Path:** `/home/admin/reels-expert/assets/refs/scarlett_6panel_sheet_v1.png`
  * **Higgsfield Confirmed Media ID (Verified Dec 7 2026):** `d80fa0f5-31d6-4288-ad56-b19c7f9d4968`
* **Face Close-Up Reference (`Image 1` for `1k` `nano_banana_2_1` Stage 3A Scene Refs):**
  * **Local Path:** `scratch/dating_show_proto_1207/scarlett_ref.jpg` (VPS: `/home/admin/reels-expert/assets/refs/scarlett_ref.jpg`)
  * **Higgsfield Confirmed Media ID (Verified Dec 7 2026):** `a2817087-89e8-452b-940d-75e07fca7dca`
* **Locked Home Base Car Ref (Recurring World — Solo Car Talking Heads + Stories):**
  * **Local Path:** `skills/god-reels-maker/assets/scarlett_car_scene_sample.png`
  * **Higgsfield Confirmed Media ID:** `19db3526-38cb-4216-a51c-9f47844402ac`
* **Locked Home Base Bedroom Ref (Recurring World — Solo Bedroom Talking Heads + Stories):**
  * Lock 1 verified dim shadowed US bedroom still (`BG-03`/`BG-04`) matching her separate `Story Maker` Daily Stories so her profile grid feels like ONE real girl's apartment.

## 2. Locked Visual Traits (Paste Into Stage 3A Scene Refs)
```text
Exact young woman from Image 1: soft oval face, exact natural clear open awake hazel eyes directly from Image 1 (NEVER droopy, squinting, or widened), full wispy bangs falling naturally across her forehead, long straight honey-blonde hair with natural flyaways, small straight nose, light freckles, real visible skin pores, dainty thin silver cross pendant necklace, slim-busty petite proportions, calm neutral closed-lip expression on start frames. Do NOT copy Image 1's background or outfit.
```

## 3. Voice Registry
* **Default (`wan3_0` Native Audio):** Generate natural relaxed 20yo American Florida college-girl voice natively inside `wan3_0` matching scene acoustics (car cabin, quiet bedroom, etc.).
* **Locked `Wan 3.0` Prompted Voice DNA (Paste Verbatim Into Every Spoken `wan3_0` Prompt):**
```text
AUDIO / VOICE DNA (LOCKED): Natural native iPhone-mic room acoustics matching the scene (close-mic quiet bedroom, parked car cabin, or casual street air). Scarlett speaks in the voice of a relaxed 20-year-old American Florida college girl — soft warm midrange tone, unhurried conversational cadence with slight natural pauses and soft playful breathiness. Zero studio booth polish, zero announcer resonance, zero TTS cadence, zero podcast compression. She never yells, never over-enunciates, and lets the end of her sentence drop naturally into quiet room tone.
```
* **Locked Raw Phone / POV Audio Mix Prompt (Paste Verbatim Into Every Raw iPhone / POV `wan3_0` Prompt):**
```text
AUDIO MIX (REAL iPHONE MIC)
Audio must sound like one raw iPhone recording made in [LOCATION], with the built-in phone mic, no external mic, no studio processing.

VOICE
- Close to the mic (25-40 cm), with a slight proximity bass boost and a mildly boxy, compressed tone typical of a phone mic in [SPACE TYPE: small cabin / bedroom / garage / street].
- Short natural room reflections only (0.1-0.2 s), no long reverb tail. Gentle high-frequency roll-off.
- Audible auto-gain pumping: the voice swells slightly on louder words and the background noise floor rises in the gaps between phrases.
- Occasional mild clipping on the loudest words, soft mic puffs on plosives (p, b), small natural breaths and lip clicks between phrases.
- The voice sits clearly on top of the mix but is never studio-clean, never normalized, never denoised.

AMBIENCE (continuous, clearly audible, 20-25 dB below the voice)
- [BASE TONE: engine idle / room tone / HVAC hum / street noise]
- [DISTANT LAYER: muffled traffic / neighbors / wind / distant voices, unintelligible]
- 1-2 distant one-off events (a car whoosh, a faraway door, a distant horn), soft and short, never masking words.

HANDLING AND BODY SFX (subtle but audible, synced to what is visible)
- Fabric rustle when arms and hands move, soft swishes when a hand passes near the phone, small handling bumps and thuds when the phone shifts, brief muffled "blocked mic" dips when a hand covers the phone.
- Surface sounds from the scene: seat or chair creak, cable or jewelry clinks, hair or clothing brushing, as the visible movement requires.

LEVELS AND DON'TS
- Levels like real phone-recorded social media audio: narrow stereo, ambience slightly louder than in a studio recording.
- No music, no added sound design, no laugh track, no studio reverb, no voice-over polish, no clean noise-free audio.
```
* **Optional Cross-Reel Voice Lock (`voice_change`):**
  * **Higgsfield `voice_id` (`voice_type: "element"`):** `02390918-962c-4912-a349-ba5be7e8207c` (`"Scarlett BC-01 Master Voice"`)
  * **ElevenLabs Backup Reference:** `Bianca - City girl` (`2bk7ULW9HfwvcIbMWod0`, `eleven_v4`) — strictly opt-in only.

## 4. Figure Calibration & Geo Defaults
* **Target Market:** `US` (`us_fit >= 80`, LHD US car lock, `1–2` subtle `us_item` cues from `references/us_culture_and_usr_pack.md`).
* **Stage 3B Seedream 5.0 Pro Bust Pass (Calibrated Parity + Skip Rule):** On fitted tops and tank frames where her bust is visibly smaller than locked `body_front.png`, run **Seedream 5.0 Pro** (Higgsfield `seedream_v5_pro` with `is_inpaint: true`, `count: 1`, `resolution: "1k"`/`"2k"`, `aspect_ratio: "9:16"`) on the **existing approved start frame** (`~200%–300%` natural-gravity parity matching `body_front.png`; default `200%`, up to `300%` ONLY if still visibly smaller; NEVER `400%` inflation, NEVER `seedream-5-5`, NEVER regenerate a fresh NBP still). **Explicit `BODY NONE` Skip Rule:** Skip Stage 3B (`BODY NONE`) on **oversized hoodies / baggy crewneck sweatshirts / loose outerwear** or **strapped / structured `plot_costume` outfits** where loose fabric hides contour or inpainting would warp straps.
* **Stage 4/5 Resolution & `$0` `1080p` Finish Default:** Prototype at `480p` (`7.5 cr / 10s`, draft-only); render real production Reels on Higgsfield `wan3_0` at **`720p` (`15 cr / 10s`)** → finish Watch-Gate winners to **`1080x1920`** via **`$0` local FFmpeg Lanczos (`flags=lanczos`) + luma-only iPhone sensor grain (`format=yuv420p,noise=c0s=3:c0f=t+u`, `-crf 16`, `-map_metadata -1`)** using `ugc_realism_and_overlays.py` / `edl_assembler.py` / `frame_chain_and_stitch.py` (NO AI video upscaler on faces — preserves `720p RAW` optical/teeth realism while unlocking IG's `1080p` high-bitrate ladder for `$0`).

## 5. V1 Wardrobe Status & Director Override Rule
* **Active Persona-Visits Wardrobe:** **LOCKED (`6` Active Looks on Live Brand Store — `M1` Scarlett):**
  1. `LK-7802797b86` (`OC-mimi_lyn26-001`): Heather-grey plunging halter sports-bra crop top + matching grey lounge sweatpants.
  2. `LK-3edd7185bc` (`OC-bbyminaam-001`): Chocolate-brown lace-trim deep-V camisole tank top + dainty silver cross necklace.
  3. `LK-6769a2bb81` (`OC-naya_fyyp-004`): Fitted heather-grey spaghetti-strap scoop cami tank + black Nike Pro athletic mini-shorts (outdoor/daytime sporty).
  4. `LK-857466fa34` (`OC-shaine.abbeto-001`): Dark espresso-brown criss-cross halter keyhole cut-out fitted top (evening/going-out).
  5. `LK-59b9839bc4` (`OC-kirapregiato-001`): Sage-green strapless tube top with center silver O-ring clasp.
  6. `LK-293aeb2d8b` (`Florida varsity + cream leggings`): Fitted heather-grey deep-scoop long-sleeve `"FLORIDA"` varsity graphic crop top + cream leggings + silver cross necklace (campus/US cue native).
* **Director Override Rule (`upstream_reverse_engineer.py recommend-wardrobe`):**
  1. **`plot_costume` (Outfit IS the Skit):** Dialogue references her clothes, someone reacts to a specific costume/uniform/graphic tee, or mid-reel `action_clothing` touches/reveals a garment → **100% keep the source costume/gag**.
  2. **`context_silhouette` (Scene Dress Code / Viral Silhouette):** Setting dictates dress code or visual silhouette (gym floor, studio dating lineup swapping `USC -> FLORIDA`, evening restaurant) → **match the scene dress code/silhouette**.
  3. **`active_pvr_wardrobe` (Neutral Scene):** Pick the best-fitting outfit from her active locked Persona-Visits wardrobe pool once set, avoiding back-to-back grid repeats when multiple looks are active.

## 6. Top Persona Vault Fits (`state/persona_map.json` — Pick 1 Per Reel to Raise Profile Visits)
* **`MP52` (`13.06x` med lift):** Intimate Bedroom Routine Creator (`BG-03`/`BG-04`/`BG-05`/`BG-06` + `US-ATT-01/02`)
* **`MP18` (`wt=0.393`):** Chaotic Internet Girlfriend (`BG-01`/`BG-02` dark car + `US-ATT-02`)
* **`MP27` / `MP9` (`1.58x`–`1.63x`):** Playful Flirtatious Companion / Bold Age-Gap Tease (`BG-02`/`BG-07`/`BG-09` + `US-ATT-01/02`)
* **`MP15` / `MP16` (`1.83x`, `4.06M`):** Unfiltered Bedroom Confidante / Bedtime Caregiver (`BG-03`/`BG-04`/`BG-05` + `US-ATT-02/03`)

## 7. Anti-Bot Realism Signature & Contrarian Priority
* **Anti-Bot Realism (`Remove Doubt`):** Ground every Reel, Story, and Carousel in natural iPhone Smart HDR candid texture, relaxed US English cadence, and real-girl imperfection. Zero AI-slop clichés, zero corny sign-offs, zero robotic chatter scripts.
* **4-Gene Genotype:** `Format × Desire × US Scene × Outfit` — pair her locked `M1` wardrobe looks and Miami/Home Base scenes with her active buyer-verified desire.
