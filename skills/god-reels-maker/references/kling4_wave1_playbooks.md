# Kling 4.0 & Wave-1 Viral Format Playbooks (v3.0 — Empirically Built From 150 Watched Outliers)

> Combines our `n=150` watched-video empirical sweep (`68` `>=10x` mega-outliers across `41` creators) with verified production laws from `smixs/visual-skills` (`kling.md`, `fixes_skeletons.md`, `camera_lighting.md`) and `vargHQ/skills` (`ai-ugc-video`, `transition-craft`, `caption-styles`, `short-form-ffmpeg-cookbook`).

---

## 1. Empirical Wave Triage Gate (`n=150` Watched Outliers)

**Law:** Do NOT waste credits fighting Wave-3 multi-person physics while 7 Wave-1 formats deliver `10.9x–12.9x` median lift at `76%–100%` AI success rate!

| Wave | Format Bucket | `n` (of 150) | Median Mult | 1-Take % | AI-Doable Now | Target Stack & Mode |
|---|---|---|---|---|---|---|
| **WAVE 1 (Green Light)** | `pov_fantasy_intimate` | `27` (`18.0%`) | **`11.3x`** | `89%` | `56%` (solo/POV) | `NB 2.1` + `kling_4_0_flash` / `kling4_0` (`0` words or short whisper) |
| **WAVE 1 (Green Light)** | `talking_head_double_meaning` | `19` (`12.7%`) | **`10.9x`** | `63%` | **`79%`** | `NB 2.1` + `kling4_0` (`P1–P4` speech) + `voice_change` + karaoke subs |
| **WAVE 1 (Green Light)** | `silent_voyeur_gaze` | `10` (`6.7%`) | **`11.6x`** | **`100%`** | **`80%`** | `NB 2.1` + `kling_4_0_flash` (`generate_audio: false`) + music + IG text |
| **WAVE 1 (Green Light)** | `car_hook_or_rant` | `9` (`6.0%`) | `8.0x` | `78%` | **`100%`** | `NB 2.1` (LHD US SUV) + `kling4_0` (`6–20s`) + `voice_change` |
| **WAVE 1 (Green Light)** | `beat_drop_outfit_reveal` | `8` (`5.3%`) | **`12.9x`** | `0%` (2-clip) | **`100%`** | 2x `NB 2.1` + 2x `kling_4_0_flash` + `frame_chain_and_stitch.py occlusion-cut` |
| **WAVE 1 (Green Light)** | `asmr_whisper_foley` | `4` (`2.7%`) | `8.9x` | **`100%`** | **`100%`** | `NB 2.1` (warm bedroom) + `kling4_0` + `audio_foley_and_voice.py` |
| **WAVE 1 (Green Light)** | `interactive_loop_or_quiz` | `2` (`1.3%`) | **`12.1x`** | **`100%`** | **`100%`** | `NB 2.1` + `kling_4_0_flash` + floating choice labels (`ugc_realism_and_overlays.py`) |
| **WAVE 2 (Script-Assisted)** | `whip_pan_or_street_shock` | `5` (`3.3%`) | `9.4x` | `0%` (2-clip) | `60%` | 2x clips stitched via `frame_chain_and_stitch.py whip-pan-cut` |
| **WAVE 2 (Script-Assisted)** | `prop_or_physical_gag` (simple) | `16` (`10.7%`) | `7.1x` | `63%` | `44%` | Only if prop is anchored in `frame_a.png` (`start_image` + `end_image`) |
| **WAVE 3 (Defer / Skip)** | `couple_or_multi_skit` | `35` (`23.3%`) | `9.3x` | `49%` | **`9%`** | Defer unless strict shot/reverse-shot OTS (`Mode 4`); skip 3–4 person blocking |
| **WAVE 3 (Defer / Skip)** | `dance_or_trend_lip_sync` / `twitch_or_street_interview` | `12` (`8.0%`) | `8.8x` | `50%` | `17%` | Skip complex choreography, water droplets, or multi-person crowds |

---

## 2. Kling 4.0 Master Prompt Protocol (`smixs` P1–P4 + Cost & Quirk Laws)

### Model & Cost Tiering (Higgsfield MCP)
- **Fast Draft / Silent / Visual-Only (`40%` Cheaper):** `kling_4_0_flash` (`mode: "image-to-video"`, `resolution: "720p"`, `duration: 6–10s`, **`9 credits` per `6s`**). Ideal for `pov_fantasy_intimate`, `silent_voyeur_gaze`, `beat_drop_outfit_reveal`, and `interactive_loop_or_quiz` with `generate_audio: false`!
- **Hero Spoken Talking-Head / Whisper (`6–30s`):** `kling4_0` (`mode: "image-to-video"`, `resolution: "720p"` draft / `"1080p"` master, **`15 credits` per `6s`**).
- **Tier B Only (IG-legal suggestive / safety refusal — zero nudity):** WaveSpeed `seedream-5-5` + `wan-3.0` (`480p`).
- **Hard Bans:** NEVER use `seedance_2_5` or `veo3_1` for talking heads; NEVER pass competitor `.mp4`s into `video_references`.

### The 4-Part `P1–P4` Spoken Dialogue Protocol (`smixs/kling.md`)
1. **`P1` Character Anchor:** Name the single character cleanly (`Scarlett`, anchored to `start_image: frame_a.png`). Do NOT waste 100 words re-describing her shirt — Kling already sees `frame_a.png`!
2. **`P2` Physical Micro-Action Bound Before Every Line:** Bind a tiny concrete physical move right before every spoken line (head tilt, blink, finger tap on coffee cup, glance sideways) so lip-sync locks cleanly and never starts from a statue freeze.
3. **`P3` Inline Vocal Tone & Room Ambience:** Specify delivery inline (`[Scarlett, casual low conversational young American woman's voice, unhurried]: "..."`) + real room tone (`quiet parked car cabin ambience`).
4. **`P4` Explicit Temporal Linkers (`at t s`):** Models obey `"at 0.5s"`, `"at 3.2s — 1.0s silent pause"`, `"immediately at 4.5s"` far better than vague `"then"`. Always leave a `1.0s` silent micro-beat between setup and payoff!

### 4 Mandatory Kling 4.0 Quirks & Fixes (`smixs`)
1. **Bare-Noun Negatives ONLY:** Inside any negative prompt or avoid clause, use bare nouns (`distorted hands, extra fingers, subtitles, captions, wide eyes, plastic skin, background music, identity drift`) — NEVER `"no X"` inside negative fields.
2. **No-Music Quirk:** Negative-prompting music inside spoken prompts can still leak faint elevator music occasionally. For **silent / trending-music Reels**, strip raw video audio cleanly in post via `audio_foley_and_voice.py mix-music --replace-audio` (note: Higgsfield `kling_4_0_flash` does not take a `generate_audio` param — always replace audio cleanly in post!).
3. **Fast-Motion Slow-Mo Trick:** If a hand gesture or outfit reveal tends to blur/warp at full speed, prompt it as `"unhurried smooth movement"` in Kling and apply `1.12x` speed ramp in `frame_chain_and_stitch.py`.
4. **15–25s Extended Duration Chaining:** For `15–25s` rants (`33.0%` of our 150 outliers!), either render `12–15s` native `kling4_0` OR chain two `8–10s` clips via `frame_chain_and_stitch.py extract-last-frame` → Clip 2 `start_image` → `concat-hard` + continuous `-34 dB` room tone!

### Raw Phone Camera & Lighting Vocabulary (`95.3%` Phone / `88.0%` Non-Studio Proven)
Use ONLY authentic phone camera cues from our `n=150` dataset:
- **Camera Physics:** `static propped smartphone on dashboard/table (48.0%)`, `natural handheld POV phone sway with slight breathing (33.3%)`, `arm's-length selfie camera 24mm with subtle wrist drift (14.0%)`.
- **Raw Lighting:** `soft bedroom window daylight + warm bedside lamp (36.7%)`, `raw overcast/afternoon daylight inside parked US car (35.3%)`, `slightly blown-out night street streetlights (12.7%)`, `dark car interior lit by soft phone screen glow (3.3%)`.
- **Banned Cinema Terms:** `cinematic`, `dolly zoom`, `anamorphic`, `volumetric`, `gimbal glide`, `ring light`, `8k studio`.

---

## 3. Copy-Paste Playbooks for All 7 Wave-1 Formats

---

### Format #1 — `pov_fantasy_intimate` (`n=27`, `11.3x` med, `89%` 1-take)
- **Proven Outliers:** `DT6dIGGEZyO` (`405.9x`, `6.7s`, `0` words, handheld selfie half-heart + shy smile), `C3k-sCLxxFc` (`71.6x`, `11.2s`), `Dd-M0tAhLDt` (`399.9x`, `13.0s`, cafe table half-heart).
- **Duration & Audio:** `6–10s` · `0` spoken words (`generate_audio: false`) + clean warm indie/mood music bed via `audio_foley_and_voice.py`.
- **Overlay Skin:** `ig_classic_white` or `snapchat_bar` (`4–8` words at `y=18%–24%`, e.g., `"POV: she didn't expect you to actually sit next to her"` or `"I think I just found my wife"`).
- **Keyframe (`Nano Banana 2.1`, `2K`, `9:16`):**
  ```text
  <Scarlett Passport Block>. Wearing <LK-7d169c606d white off-shoulder knit top or LK-5e9fc561c2 cream camisole>. Sitting casually across a warm wooden American cafe booth table (or cozy sunlit NY loft bedroom LK-6ae7c19147) with an iced Starbucks coffee cup resting beside her elbow. Raw candid vertical 9:16 iPhone 15 photo taken from directly across the table ~3 feet away (waist-up natural framing), warm soft window daylight from frame-left, eyes glancing slightly off to the side with natural clear hazel eyes matching Image 1 and calm closed lips as if caught mid-thought before noticing the viewer. <Operator Realism Suffix>.
  ```
- **Video (`kling_4_0_flash` `9 cr` or `kling4_0`, `duration: 8`, `generate_audio: false`):**
  ```text
  Candid handheld POV iPhone video from across the table, subtle natural breathing sway. At 0.4s Scarlett hears someone sit down right across from her: her eyes shift slowly from frame-right straight into the lens with natural clear hazel eyes matching Image 1. At 2.0s she holds a tiny surprised beat, takes a quiet visible breath out, and softens into a genuine shy smile with lifted cheeks and faint outer-eye crinkles. At 4.2s her right hand lifts casually to tuck a loose honey-blonde hair strand behind her ear, head tilting gently as she holds warm playful eye contact until 8.0s. Natural skin pores, loose shoulders, warm window daylight, slight phone sensor grain. Avoid wide eyes, avoid exaggerated toothy grin, avoid stiff posture, avoid subtitles, avoid extra fingers.
  ```
- **Post CLI Pipeline:** `ugc_realism_and_overlays.py --skin ig_classic_white` (or `snapchat_bar`) + `--shake subtle` + `--grain light` → `audio_foley_and_voice.py mix-music` → `0.2s` loop tail trim.

---

### Format #2 — `talking_head_double_meaning` (`n=19`, `10.9x` med, `79%` AI-doable)
- **Proven Outliers:** `DaQ_HiRt1E5` (`60.9x`, `14s`), `DffZyLdt_mD` (`35.1x`, `22s`, KBBQ eaten for hours), `Dfin4PRxC5r` (`26.4x`, grapes).
- **Duration & Audio:** `8–15s` native `kling4_0` (`P1–P4` quoted speech, `14–28` words from `grok_script_tournament.py` with `70%` proven trigger / `30%` spin + `0` copied 4-grams) → optional `voice_change` (Scarlett locked voice).
- **Overlay Skin:** `active_word_karaoke` (`2–4` words/card, ITU-R `-50ms` lead, `y=58%`).
- **Video (`kling4_0`, `duration: 10` or `12`, `mode: "image-to-video"`):**
  ```text
  Static propped iPhone video on kitchen island/counter (~2.5 feet away), natural soft window daylight. At 0.4s Scarlett leans slightly forward, fingers tapping lightly once on the iced coffee cup on the counter, eyelids relaxed and deadpan: [Scarlett, casual low conversational young American voice, unhurried]: "<SETUP_DOUBLE_MEANING_LINE>" At 4.2s a 1.2-second silent deadpan beat — her eyes flick briefly right, one mouth corner barely twitches as she holds back a laugh, quiet inhale. At 5.5s her eyes snap back to the lens with lifted cheeks and a subtle asymmetric smirk: [Scarlett, teasing warm tone]: "<TWIST_PAYOFF_LINE>" Quiet indoor room tone, upper face subtly moving during speech, loose shoulders. Avoid background music, avoid subtitles, avoid wide eyes, avoid stiff hands, avoid identity drift.
  ```
- **Post CLI Pipeline:** optional `voice_change` → `frame_chain_and_stitch.py trim-dead-air` → `ugc_realism_and_overlays.py --skin active_word_karaoke --lead-ms 50` → `-15 LUFS`.

---

### Format #3 — `silent_voyeur_gaze` (`n=10`, `11.6x` med, `100%` 1-take, `80%` AI-doable)
- **Proven Outliers:** `Dbn5KE8uokJ` (`27.5x`, `8s`), `DdU8qmayNqa` (`26.5x`, `9.3s`, `"cute girl in america"`).
- **Duration & Audio:** `6–9s` · `0` spoken words (`generate_audio: false`) + nostalgic/flirty trending music track.
- **Overlay Skin:** `none` (`38%`) or `ig_classic_white` (`3–5` words top-center, e.g., `"POV: she finally caught you looking"`).
- **Video (`kling_4_0_flash`, `duration: 8`, `generate_audio: false`):**
  ```text
  Candid handheld iPhone video taken from ~6 feet away on a sunlit American street/cafe patio (LK-59f5734268 or LK-3f39acc559), subtle natural phone zoom sway. Scarlett stands slightly angled away in relaxed daylight, wind lifting a few strands of honey-blonde hair. At 1.8s she glances back over her shoulder, catches the camera looking at her, blinks once slowly in quiet recognition. At 3.5s her cheeks lift into a genuine shy smile with outer-eye crinkles, gives a tiny casual two-finger wave near her cheek, then turns slightly shyly away still smiling as the clip ends cleanly at 7.5s. Real daylight exposure, natural skin texture, mild phone grain. Avoid cinematic slow-motion, avoid wide eyes, avoid subtitles.
  ```

---

### Format #4 — `beat_drop_outfit_reveal` (`n=8`, `12.9x` med, **`100%` AI-doable!**)
- **Proven Outliers:** `Deo9L-Gh-Om` (`28.9x`/`36.3x`, `11.2s`, goofy oversized tee lens blackout → dark bedroom glam), `DfJqNoBoagL` (`4.19M`, dress → gym set).
- **Duration & Audio:** `9–12s` total = **Clip A (`4.5s`, casual/goofy setup)** + **Clip B (`5.0s`, glam reveal)** stitched on the exact audio bass drop via `frame_chain_and_stitch.py occlusion-cut` (`generate_audio: false` on both Kling clips!).
- **Overlay Skin:** `ig_classic_white` (`"POV: you only ever see me in my hoodie"` on Clip A → vanish on drop!).
- **Shoot Protocol:**
  1. Generate `frame_a.png` (Scarlett in oversized `LK-217fdb356c` jersey, messy relaxed bedroom daylight) + `frame_b.png` (Scarlett in identical NY loft bedroom `LK-6ae7c19147` now switched to warm low-key evening lamp light, sleek fitted evening top/dress).
  2. Render Clip A (`kling_4_0_flash`, `5s`, `generate_audio: false`): playful casual sway → at `3.8s` her hand reaches directly toward the phone lens, covering the camera into total dark occlusion at `4.5s`.
  3. Render Clip B (`kling_4_0_flash`, `5s`, `generate_audio: false`): starts immediately as hand pulls away from lens (or hard beat impact) into calm confident half-hooded eye contact, slow exhale, gentle hair settle.
  4. Run `outlier_forensics.py` on chosen music track to find exact bass drop timestamp `T_drop`, then run `frame_chain_and_stitch.py occlusion-cut` (`0.15s` blackout peak landing `1` frame before downbeat, `vargHQ/transition-craft` rule!) + `audio_foley_and_voice.py mix-music`.

---

### Format #5 — `car_hook_or_rant` (`n=9`, `8.0x` med, **`100%` AI-doable & PROVEN!**)
- **Proven Outliers:** `Db5Uwunj5s8` (`9.1x`, `7s`, seatbelt pull-out pout) + our winning Scarlett `Kling 4.0` Car Reel (`d1933bc2-2186-4e9f-8612-1803a838195c`).
- **Duration & Audio:** `6–15s` (single take `kling4_0`, quoted `70/30` script) → optional `voice_change` (Scarlett locked voice).
- **Mandatory LHD US Car Geometry Lock:** Parked American SUV tan/black interior, steering wheel on HER LEFT (viewer's RIGHT), passenger window & Target/Starbucks parking lot on HER RIGHT (viewer's LEFT), iced Starbucks cup in center console cupholder.
- **Overlay Skin:** `active_word_karaoke` (`y=58%`, `-50ms` lead) or `small_tiktok_subtitles`.
- **0.0s Physical Interrupt:** Adjusting seatbelt lightly OR tapping iced coffee straw (`<1.5s` contact, NEVER frozen hand!).

---

### Format #6 — `asmr_whisper_foley` (`n=4`, `8.9x` med, `100%` 1-take, **`100%` AI-doable!**)
- **Proven Outliers:** `DZp07h3hnno` (`32.5x`/`60.8x`, `8.5s`, bed blanket pull-over `"Come here..."` + `🇺🇸` anchor).
- **Duration & Audio:** `8–10s` · `kling4_0` (`mode: "image-to-video"`, quiet whispered `6–14` words) + subtle layered fabric/blanket rustle foley via `audio_foley_and_voice.py add-foley` + `-15 LUFS`.
- **Overlay Skin:** `small_tiktok_subtitles` (`4–6` words, warm minimal shadow) or `none`.
- **Video Prompt Core:** Soft warm bedside lamp in `LK-6ae7c19147` bedroom, camera propped low on pillow at eye level (`~2 ft` away), Scarlett in `LK-5e9fc561c2` cream ribbed camisole, slow unhurried blink, soft audible whisper right near the phone mic, gentle hand adjustment on duvet edge (`<1.5s`), warm adored smile (AU6).

---

### Format #7 — `interactive_loop_or_quiz` (`n=2`, `12.1x` med, `100%` 1-take, **`100%` AI-doable!**)
- **Proven Outliers:** `DZVY3R8h9dt` (`22.5x`, `7.5s`, pointing at `1 hr / 45 mins / 20 mins` + mouthing `"Nope!"` without giving the answer).
- **Duration & Audio:** `6–8s` seamless hard-cut loop · `kling_4_0_flash` (`generate_audio: false` + trending upbeat pop snippet) OR `kling4_0` for a crisp 1-word `"Nope!"`.
- **Overlay Skin:** `ig_classic_white` top prompt (`"Guess how long I take to get ready 👀"`) + stacked choice labels (`1 hr` / `45 mins` / `20 mins`) rendered cleanly via `ugc_realism_and_overlays.py` on an untreated sharp layer above grain/shake.
- **Video Prompt Core:** Static propped phone in bedroom/kitchen (`~3.5 ft` framing so space sits above her head for choice labels); at `0.5s` she smiles and points smoothly up-left; at `2.2s` shakes head slightly with amused smirk; at `4.0s` points up-right and mouths `"Nope"` playfully; hard-cuts at `6.5s` back to `0.0s` for infinite comment-bait replays!
