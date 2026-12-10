# Wave-2 & Mode-4 Format Playbooks (Formats #8–#12 — Closing to ~95% of All AI-Doable Outliers)

> Extends [kling4_wave1_playbooks.md](./kling4_wave1_playbooks.md) from 7 formats (`76.2%` of AI-doable outliers) to **all 12 watched formats (`~95%` of all `80` AI-doable outliers across our `n=150` sweep)**. Always enforce [scarlett_character_passport.md](./scarlett_character_passport.md) FACS Cause + Physical Tells and `0/22` Prop-Lock rules.

---

### Format #8 — `prop_or_physical_gag` (Simple Prop Reveal / Keyframe Bridge — `6/16` Doable)
- **When to Green-Light vs Skip:**
  - **GREEN-LIGHT:** Single clean prop held/lifted/revealed (iced coffee cup, phone screen reveal, sunglasses drop, clothing/bra hanger size reveal, DoorDash bag).
  - **SKIP (Hard AI Wall):** Running water droplets on skin, rigid bicycle handlebar physics, extreme tongue/eye-roll contortions, complex juggling.
- **Execution Mode (`Mode 2: Pose-to-Pose Keyframe Bridge`):**
  1. Generate `frame_a.png` (setup pose — prop already cleanly in Scarlett's loose hand!).
  2. **Image-edit `frame_a.png` → `frame_b.png`** (same face, lighting, room, new prop/reveal position).
  3. **Tier Routing:**
     - Everyday props (`cup`, `phone`, `bag`, `jacket`): `nano_banana_2_1` (`2K`) → `kling4_0` (`start_image: frame_a`, `end_image: frame_b`, `6–8s`).
     - IG-legal suggestive props (`bikini top`, `lace bra on retail hanger`, `hoodie lift tease` — **strictly ZERO nudity**): WaveSpeed **`seedream-5-5`** (`frame_a` + `frame_b`) → WaveSpeed **`wan-3.0`** (`480p`, `first_frame` + `last_frame`).
  4. **Fast-Motion Fix (`smixs`):** Prompt prop lift as `"unhurried smooth lift"` and apply `frame_chain_and_stitch.py trim-dead-air --speed 1.12` to keep all 5 fingers razor crisp!

---

### Format #9 — `dance_or_trend_lip_sync` (`viral_sound_lip_sync` — `5/8` Doable, `10.3%` of `>=10x` Audio Mode)
- **When to Green-Light vs Skip:**
  - **GREEN-LIGHT:** Iconic viral spoken audio memes, sassy lip-sync reactions, beat-synced head-bob / shoulder sway (`0–1` simple hand gesture).
  - **SKIP:** Full-body TikTok choreography with rapid crisscrossing arms/legs.
- **Execution Mode (`Kling 4.0 Flash Base Performance → Higgsfield sync_so`):**
  1. Prep the target viral audio clip (`viral_audio.mp3`, `4–12s`, `48kHz`, trimmed tight) → upload via `media_upload` → `curl.exe -X PUT` → `media_confirm(type="audio")`.
  2. Generate `frame_a.png` (`nano_banana_2_1` `2K`, Scarlett in casual bedroom/car daylight, relaxed expression).
  3. Render expressive silent/base performance clip (`kling_4_0_flash`, `duration: match audio sec`, `720p`): prompt her **eyebrows, head tilts, attitude pauses, and shoulder groove** timed to the audio beats — keep mouth movement relaxed/natural so `sync_so` drives exact phoneme lock cleanly.
  4. Call Higgsfield **`generate_video(model="sync_so")`** with `medias: [{"role": "input_video", "value": "<kling_job_or_media_id>"}, {"role": "input_audio", "value": "<confirmed_audio_media_id>"}]`, `sync_mode: "cut_off"`, `active_speaker_detection: true`.
  5. Finish via `ugc_realism_and_overlays.py` (`--skin active_word_karaoke` or `small_tiktok_subs` driven by **`--scribe-json`** from ElevenLabs `creative_transcribe_audio`!).

---

### Format #10 — `whip_pan_or_street_shock` (`2/5` Doable, e.g. `DgCjBbbHEMw` `25.5x` / `878K`)
- **Execution Mode (`Mode 3: Directional Motion-Blur Whip-Pan`):**
  1. **Clip A (`4.5s`, Scarlett Selfie Reaction):** `Nano Banana 2.1` night/street phone-flash still (`blown_out_night_street` lighting, slightly overexposed foreground flash!) → `kling_4_0_flash` (`5s`): Scarlett walking casually, hears something absurd off-screen right, quick genuine laugh + hand briefly near mouth (`<1.2s`), at `3.8s` whips the phone camera fast to the right.
  2. **Clip B (`4.5s`, Absurd Visual Payoff Plate):** Separate `Nano Banana 2.1` raw night-street phone still of the funny/absurd payoff (never multi-person violence/weapons — keep it comedic/viral absurd like a giant inflatable duck in a crosswalk, guy walking a pig on a leash, or ridiculous car wrap) → `kling_4_0_flash` (`5s`, handheld camera zooming slightly in shaky phone zoom).
  3. **Deterministic Stitch:** Run `frame_chain_and_stitch.py whip-pan-cut --clip-a clip_a.mp4 --clip-b clip_b.mp4 --duration 0.22 --direction left` (hides the hard cut inside horizontal `avgblur` peak velocity per `vargHQ/transition-craft` rule 3!).
  4. **Overlay:** `ig_classic_white` or `snapchat_bar` deadpan 5-word caption (`"bro why does this only happen to me 😭"`).

---

### Format #11 — `street_interview_1on1` (`twitch_or_street_interview`, `1/4` Doable — `vargHQ P4` Rule)
- **Why Most Fail & How to Succeed:** Multi-person night-street crowds melt faces. **Strictly shoot 1-on-1** with the interviewer **100% off-camera** except a single foreground right hand holding a fuzzy grey mini-mic entering from lower-left (`vargHQ/ugc-prompts P4`)!
- **Execution Mode (`Single-Take 10–15s Kling 4.0`):**
  1. `frame_a.png` (`nano_banana_2_1` `2K`): Scarlett standing on sunlit US street (`LK-59f5734268` Miami Beach or US downtown sidewalk), waist-up candid phone framing (`~4 ft`), small black clip-on/fuzzy mini-mic already anchored in lower-left edge of frame (`0/22` prop-lock!).
  2. `kling4_0` (`10–12s`, `P1–P4` dialogue):
     - `0.0–2.5s`: `[Off-camera young American guy, casual street mic]: "<SPICY_QUESTION>"` — Scarlett blinks, subtle smirk, looks briefly sideways.
     - `2.5–8.5s`: `[Scarlett, playful deadpan young American woman]: "<HONEST_DOUBLE_MEANING_ANSWER>"` — loose shoulder shrug, real AU6 laugh.
     - `8.5–11.5s`: Off-camera guy laughs + Scarlett delivers `3`-word killer kicker.
  3. Finish via `ugc_realism_and_overlays.py --skin active_word_karaoke --scribe-json ...` (add `--twitch-hud` when styling as an IRL stream clip!).

---

### Format #12 — `couple_skit_mode4_ots` (`couple_or_multi_skit`, `3/35` Cleanly Viable — Strict 2-Person OTS ONLY!)
- **Hard Reality Gate (`n=150` Empirical Proof):** `32/35` multi-person skits involve hugging, shoving, doorway collisions, or 3–4 people overlapping in one frame — **SKIP ALL OF THOSE** (AI melts limbs & faces). **ONLY shoot 2-person dialogue/reaction skits using strict `Mode 4` Shot/Reverse-Shot OTS** (`Starbucks Jealous GF` reaction, `Doorway Surprise`, `"Wait that's your mom?!"` cut)!
- **Execution Mode (`Mode 4: Locked Co-Star + 180° Eyeline Coverage`):**
  1. **Lock 3 Visual Anchors First:**
     - `character_a_ref.jpg` (Scarlett `BC-01`)
     - `character_b_ref.jpg` (Generate ONCE on `nano_banana_2_1` — e.g. `MC-01`: 23yo casual American guy, short brown hair, plain dark hoodie/tee, candid phone lighting)
     - `location_plate.jpg` (Shared `LK-*` person-free US plate: `LK-fbd7374fa2` kitchen or `LK-f218d0c64e` living room)
  2. **Never Put Both Speaking Faces Front-On in One Long Clip:**
     - **Shot 1 (`0.0–4.0s`, Co-Star Setup):** Medium close-up of `MC-01` looking **`15°` screen-right** (optional soft out-of-focus edge of Scarlett's blonde hair/shoulder in foreground left) → `kling4_0` (`4s`) speaking Line 1.
     - **Shot 2 (`4.0–8.5s`, Scarlett Reaction + Payoff):** Close-up of Scarlett (`BC-01`) in identical room lighting looking **`15°` screen-left** → `1.0s` FACS held-in reaction (`AU4+AU7` or `AU14`) → snaps eyes **or** answers deadpan to him (`kling4_0`, `4.5s` + `voice_change` locked Scarlett voice `02390918-962c-4912-a349-ba5be7e8207c`).
     - **Shot 3 (`8.5–12.0s`, Button / Twist):** Optional `3.5s` cut back to `MC-01` stunned OR Scarlett glancing directly `0°` into lens with knowing AU6 smirk.
  3. **Deterministic Stitch & Room-Tone Glue:**
     - Join shots via `frame_chain_and_stitch.py concat-hard --room-tone-db -34` (continuous `-34 dB` shared room tone glues hard cuts so it feels like 1 live room!) + `ugc_realism_and_overlays.py --skin active_word_karaoke --scribe-json ...` + `-15 LUFS`.
