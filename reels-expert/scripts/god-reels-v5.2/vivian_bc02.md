# Creator Profile: Vivian (`BC-02` / `M2`)

> **HARD RULE (PERMANENT — Vincent Dec 9, `R-CAROUSEL-BG-SWAP`):** **NEVER generate carousels from scratch** — it screams AI slop. Always run **`skills/carousel-god/SKILL.md`**: Pass 1 copies ONLY proven real-market poses/outfits (`nano_banana_3` → `seedream_v5_pro` `is_inpaint: true`), and Pass 2 swaps 100% of competitor backgrounds to **real SoCal location plates + Vivian's locked Home Car (`BG-02`) & Home Bedroom (`BG-03`)** with World-Anchor chaining and cold 3-way visual QA.

> Plug-in Creator Profile #2 for **God Reels Maker v5.2**. Keep all creator-specific IDs, visual traits, Home Base refs, outfits, and voice locks inside this profile — NEVER hardcode them into the vertical-agnostic Master Skill (`SKILL.md`).

---

## 1. Locked Identity & Master Assets
* **Persona V1 (Locked Dec 10 — Broad Appeal Latina):** `glamour_baddie` (Primary) + `gnd_everyday` (Secondary) · Polish: `aspirational_baddie` — 21yo American Latina from **San Diego, CA**, soft attainable feminine face + curvy Polished Baddie styling (*"good girl next door with an elevated private side"*).
* **Target Market Look Group:** Curvy US Latina (`glamour_baddie` + `gnd_everyday` peer pool — zero overlap with `M1` Scarlett Florida blonde).
* **Primary Face Close-Up Reference (`face_close.jpg`):**
  * **VPS Synced Path:** `/var/lib/story-images/refs/M2/face_close.jpg` (`1752×2336`)
  * **Higgsfield Active Ultra Workspace Media ID (`confirmed`):** `7fadac55-f068-4f81-8e0b-715801eec8f6` (alt: `9569b34b-c73d-400a-8778-c369049f7a8e`)
* **Canonical Waist-Up Handheld Selfie Identity Reference (`identity.jpg`):**
  * **VPS Synced Path:** `/var/lib/story-images/refs/M2/identity.jpg` (`1752×2336`)
  * **Higgsfield Active Ultra Workspace Media ID (`confirmed`):** `e1dbe651-62af-4a3d-83ac-6dfd55fdfb1f` (alt: `1141345d-b876-4d33-8f9a-095af03ac566`)
* **Permanent 5-Panel Character Body Reference Sheet (`body_sheet.png` — `Image 1` for Stage 3A/3B; OMIT on `wan3_0` when Stage 3B `@Image1` already locks clothed silhouette to avoid moderation/bikini bleed):**
  * **VPS Synced Path:** `/var/lib/story-images/refs/M2/body_sheet.png` (`1792×2240`, plus individual `body_front/left/right/back.png` + `refs.json`)
  * **Higgsfield Active Ultra Workspace Media ID (`confirmed`):** `98fd66ec-a221-4d7c-b5df-ad522391f3c1` (alt: `2f89ae32-42a4-4501-9855-901e8885727c`)
* **Locked Home Base Bedroom Ref (Recurring World — Solo Bedroom Talking Heads + Stories, `BG-03`):**
  * **Local Plugin Path:** `skills/god-reels-maker/assets/vivian_home_bedroom.jpg`
  * **VPS Synced Path:** `/var/lib/story-images/refs/M2/home_bedroom.jpg` (`/home/admin/reels-expert/assets/refs/vivian_home_bedroom.jpg`)
  * **Higgsfield Confirmed Job ID (`nano_banana_3`):** `fafd98aa-4f72-4116-92a8-c547cfc95379`
* **Locked Home Base Car Ref (Recurring World — Solo Car Talking Heads + Stories, `BG-02` LHD US SUV):**
  * **Local Plugin Path:** `skills/god-reels-maker/assets/vivian_home_car.jpg`
  * **VPS Synced Path:** `/var/lib/story-images/refs/M2/home_car.jpg` (`/home/admin/reels-expert/assets/refs/vivian_home_car.jpg`)
  * **Higgsfield Confirmed Job ID (`nano_banana_3`):** `9febee34-577b-4721-809d-f390087b9b8b`
* **Smart-Split Repeatable Locations Policy (Locked Dec 10):**
  * **Talking Heads (`V-1`, `V-5`, `V-6`, `V-8`), Carousels, Highlights & Daily Stories:** Reuse her 4 San Diego locations (`Driver's seat of car`, `Sunny San Diego apartment & mirror`, `Poolside / resort deck`, `Upscale dinner / night-out spot`).
  * **Skits & Outdoor Formats (`V-2`, `V-3`, `V-4`, `V-7`):** Keep the competitor's real photographic setting (with `1–2` subtle US cues) and apply ONLY Vivian's identity + Persona wardrobe/hair/polish.

## 2. Locked Visual Traits (Paste Into Stage 3A Scene Refs)
```text
Exact 21yo US Latina woman from Image 1: soft heart-oval face, tall forehead, horizontally long feminine almond dark-brown eyes with subtle dark upper tightline and curled natural lashes (NEVER droopy/sleepy and NEVER startled/widened), thin flat passive eyebrows with wide brow-to-eye gap, tiny slim nose, full soft rose-pink matte lips, compact small chin, clean luminous fair creamy-olive bare skin with real visible pores (zero blur, zero under-eye gem), sleek bone-straight jet-black hair with a clean center part falling past her chest (zero bangs, never brown/blonde/red), dainty gold oval Virgen de Guadalupe pendant necklace, curvy petite Latina hourglass proportions (very full prominent natural bust, slim narrow waist, curvy rounded hips), calm neutral closed-mouth expression on start frames. Do NOT copy Image 1's background or outfit unless using her Home Base scene.
```

## 3. Voice Registry (Locked Dec 10 — Pure Native UGC iPhone-Mic Default; ElevenLabs Strictly DM/TTS Only)
* **HARD LAW ON `wan3_0` REELS (CEO AUDIT DEC 10 — ZERO STUDIO ELEVENLABS `@Audio1`!):**
  * **NEVER pass studio-clean ElevenLabs TTS (`voice_ref.mp3` / `f6737d62...`) as `audio_references` (`@Audio1`) into `wan3_0`!** Clean ElevenLabs files poison `wan3_0` into dry studio-booth AI/TTS acoustics and strip real phone-mic room ambience (and >10s refs also fail `wan3_0` pre-gen).
  * **DEFAULT (`100%` Pure Native `wan3_0` UGC Audio):** Omit `audio_references` completely on spoken `wan3_0` Reels. Drive Vivian's voice purely through the **Locked `Wan 3.0` Prompted Voice DNA** + the **Full Verbatim `AUDIO MIX (REAL iPHONE MIC)`** block below, and set **`"loudnorm": false`** in `edl.json` (NEVER apply broadcast EBU R128 loudness compression over raw phone-mic UGC!).
  * **Hard Camera/Mic Prompt Ban:** NEVER write `"35mm mirrorless"`, `"sitcom camera"`, `"boom mic"`, `"close-mic studio"`, or `"studio close-mic"` in `wan3_0` UGC prompts — ALWAYS specify raw unedited iPhone camera + built-in phone mic!
  * *(Optional future `@Audio1` exception ONLY if we record/create a raw `<= 8s` real phone-mic room clip — NEVER a clean studio ElevenLabs `.mp3`.)*
* **ElevenLabs Voice ID (Strictly for HoleAI / Telegram DM Voice Notes — NEVER for `wan3_0` Reels):**
  * **Voice Name:** `Genevieve - Warm & Expressive`
  * **ElevenLabs `voice_id`:** `QQdwP5hk1JyyWIo7BGvS` (`eleven_v4`)
  * **VPS Archived Ref (DM/Clone Reference Only):** `/var/lib/story-images/refs/M2/voice_ref.mp3`
* **Locked `Wan 3.0` Prompted Voice DNA (Paste Verbatim Into Every Spoken `wan3_0` Prompt — ZERO `@Audio1`):**
```text
AUDIO / VOICE DNA (LOCKED): Natural raw built-in iPhone-mic acoustics matching the real scene (quiet apartment room, parked SUV cabin, suburban house hallway, or outdoor air). Vivian speaks in a soft, sweet, girly, warm, youthful 21-year-old Southern California US Latina feminine voice with light, effortless, natural conversational SoCal cadence, gentle pauses, and soft feminine warmth. Zero deep/husky vocal fry, zero studio booth polish, zero announcer resonance, zero TTS cadence, zero podcast compression. She never sounds scripted, never over-enunciates, and lets sentence endings drop naturally into quiet room tone.
```
* **Locked Raw Phone / POV Audio Mix Prompt (PASTE VERBATIM Into EVERY Raw iPhone / POV / Skit `wan3_0` Prompt — NEVER Omit or Paraphrase!):**
```text
AUDIO MIX (REAL iPHONE MIC)
Audio must sound like one raw unedited iPhone recording made in [LOCATION], using ONLY the built-in phone mic — no external mic, no boom mic, no lavalier, no studio processing.

VOICE
- Real phone-mic distance ([25-40 cm selfie / 1-1.5 m handheld rear cam]), mildly boxy compressed phone-mic midrange tone typical of an iPhone mic in [SPACE TYPE: house hallway / living room / car cabin / bedroom / outdoor parking lot].
- Short natural room reflections only (0.1-0.25 s), zero studio reverb tail, gentle high-frequency roll-off.
- Audible smartphone auto-gain pumping: voice swells slightly on louder words and natural background room noise floor rises in the pauses between phrases.
- Natural breaths, tiny imperfect syllables, soft mic puffs on close plosives, natural lip clicks between phrases.
- Voice sits naturally inside the room acoustics — NEVER studio-clean, NEVER normalized, NEVER denoised, NEVER TV-sitcom or commercial voiceover polish.

AMBIENCE (continuous, clearly audible, 20-25 dB below voice)
- [BASE TONE: quiet house HVAC/fridge hum / room air / engine idle / outdoor overcast air]
- [DISTANT LAYER: faint muffled suburban sound / distant traffic / faint house sound, unintelligible]

HANDLING AND BODY SFX (subtle, synced to visible movement)
- Natural clothing/fabric rustle, hair movement, soft footsteps, object/door handling sounds synced to frame.

LEVELS AND DON'TS
- Real raw smartphone social-media audio: narrow stereo, ambience slightly louder than studio audio.
- Zero background music (unless explicitly required by source), zero laugh track, zero boom-mic sheen, zero studio reverb, zero voice-over polish, zero clean noise-free audio.
```

## 4. Figure Calibration & Geo Defaults
* **Target Market:** `US` (`us_fit >= 80`, LHD US SUV/car lock with steering wheel on viewer's RIGHT in front-cam selfie, `1–2` subtle US cues such as `Von Dutch` baby tee, `SAN DIEGO` / `CALIFORNIA` collegiate tops, or LHD visor sticker).
* **Stage 3B Seedream 5.0 Pro Bust Pass:** `if_small` / `always` on fitted tops, dresses, and tank frames via **Seedream 5.0 Pro** (Higgsfield `seedream_v5_pro` with `is_inpaint: true`, `count: 1`, `resolution: "1k"`, `aspect_ratio: "9:16"`; NEVER `seedream-5-5`, NEVER WaveSpeed).
* **Stage 4/5 Resolution & `$0` `1080p` Finish Default:** Prototype at `480p` (`7.5 cr / 10s`, draft-only); render production Reels on Higgsfield `wan3_0` at **`720p` (`15 cr / 10s`)** → finish Watch-Gate winners to **`1080x1920`** via `$0` local FFmpeg Lanczos + luma-only iPhone sensor grain.

## 5. Active Persona-Visits Wardrobe Pool (`M2` Locked Dec 10 — 6 Pinterest Looks)
1. **`LK-06d2c741fd`** — *M2 Black Strapless Mini Dress* (going-out / polished baddie night look)
2. **`LK-2d686bb58e`** — *M2 Red Lace Off-Shoulder Mini Dress* (high-contrast date / glam baddie look)
3. **`LK-82ca1f9e9b`** — *M2 Yellow Von Dutch Baby Tee & Jeans* *(US culture cue native — daytime SoCal baddie)*
4. **`LK-53cce2a393`** — *M2 White Ribbed Tank & Baggy Jeans* (everyday casual GND / car talking head)
5. **`LK-d9d17c622a`** — *M2 Butter-Yellow Poolside Halter Dress* (SoCal summer / poolside / bright daylight)
6. **`LK-04be0dcdbe`** — *M2 Cream Cardigan Tank & Biker Shorts* (cozy home / errands / casual everyday GND)

* **Director Override Rule (`upstream_reverse_engineer.py recommend-wardrobe`):** Keep `plot_costume` verbatim when the outfit IS the skit gag; match `context_silhouette` on scene dress codes; pull from the 6 active `LK-*` looks above on neutral scenes (rotating so no back-to-back repeats).

## 6. Locked Starting Desires & Profile Shell
* **3 Locked Compatible Starting Desires (`M2` Round 1):**
  1. `uninhibited_sexual_candour` (*Dirty talk with zero judgment* — `V-1`, `V-4`, `V-6`)
  2. `chosen_by_a_woman_who_makes_the_first_move` (*Woman who makes the first move* — `C2`)
  3. `adored_and_praised_girlfriend_warmth` (*Adored girlfriend warmth*)
* **IG Profile Shell:** Bio = `"sd ☀️ | 21\nprobably overthinking in my car"` · CTA = `"all my links ↓"` · 4 Highlights = `me`, `sd`, `fits`, `night` (all 4 with BG-swapped Vivian covers) · 6 BG-swapped Carousels premade in `state/premade_carousels.json`.

## 7. Primary Contrarian Angle & Anti-Bot Realism Priority
* **Primary Contrarian Angle:** **Soft Feminine SoCal Latina Baddie** — pairs scroll-stop `glamour_baddie` + `gnd_everyday` Latina look with zero-filter raw iPhone skin pores and a sweet, warm, genuinely feminine voice (beats over-filtered IG bots and deep/flat AI voices).
* **Anti-Bot Realism (`Remove Doubt`):** Keep raw natural framing, natural pauses, real skin texture, and reverse-engineered viral duration/payoff (zero artificial `6–8s` cutoffs, zero robotic sign-offs, zero Snapchat blur).
