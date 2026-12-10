---
name: skit-god
description: >-
  Skit God Skill (v2.1 — Wan 3.0 Locked, Director Asset Harvesting, 0.5s Frame-Audit + 3-Pass Multi-Rewatch Skit Gate).
  Produces viral vertical 9:16 IG Reels skits with mandatory 0.5s (fps=2) frame-by-frame inspection + native watch, 100%
  verbatim source scripts, 100% native room/street audio + Voice-ID-Only @Audio1, surgical Director SFX/prop/motion
  harvesting with anti-clone hygiene, 3-Tier Wardrobe selection, and 3-Pass Multi-Rewatch verification on Wan 3.0.
---

# Skit God Skill (v2.0 — Zero Motion Control, `0.5s` Audit + Hybrid Engine)

> **Mandatory Step 0 (3-Pass Upstream Reverse-Engineering Gate — `scripts/upstream_reverse_engineer.py`):** NEVER write a skit prompt from a single quick watch or coarse 3s frames.
> 1. Run `python scripts/upstream_reverse_engineer.py prepare <src.mp4> --out <upstream_dir>` → complete **Pass 1** (watch ENTIRE source `.mp4` natively WITH audio via `read_file`), **Pass 2** (inspect timestamped `0.5s` `fps=2` contact sheet + cut/speech detection), and **Pass 3** (inspect high-res candidate cam frames for Viral Outfit Lock & 180° eye-lines) → `upstream_reverse_engineer.py verify` BEFORE spending credits!
> 2. **100% Verbatim Script & Original Physical Gag Lock (ZERO Pre-Censoring!):** Copy the source spoken lines and original viral gag 100% verbatim. **NEVER sanitize, soften, or omit physical prank/contact actions visible in the `0.5s` Pass 2 grid** (touches, sight gags, shock beats) — prompt the exact physical choreography verbatim first, and only adjust phrasing minimally if a video API literally returns a hard moderation rejection.
> 3. **Director Surgical Asset Harvesting (Silent Pure-3D `wan_genjutsu_prep.py` + `extract-sfx --wash` + `extract-prop`, `Wan 3.0` Default; `Seedance` & `hf_mult_motion_control` 100% Permanently Banned):**
>    - Default stays **`100%` `prompt_only` `Wan 3.0`** — drop/skip sources whose punchline relies on weird body/face spasms (`e3317471`) on prompt-only `Wan 3.0` unless routed via surgical motion-ref below.
>    - **3-Mode Pure-3D `Wan 3.0` Genjutsu Motion Ref (`wan_genjutsu_prep.py` — Replaces Raw RGB `trim-action` & `hf_mult_motion_control`!):** Whenever a skit shot has tricky comedic micro-timing, physical spasms, ASMR gestures, or moving-camera walking choreography, run `python scripts/wan_genjutsu_prep.py <src.mp4> --start S --end E --bg-mode matte|full_depth --max-faces 1..3 --out <dir>` to generate a **SILENT Pure-3D Inferno Depth + 478-Point Color-Coded Face Mesh** puppet (`0%` raw competitor `.mp4` video/audio, `hflip` + `5%` crop) and feed it as `@Video1` into **`Wan 3.0` (`model: "wan3_0"`)** alongside a **`Nano Banana 2.1` redrawn Scarlett keyframe** (keeping the `hflip`ped source's real background/lighting/0.0s framing while swapping Scarlett + her locked `M1` wardrobe / subtle US cue + `Seedream 5.0 Pro` bust pass) so `Wan 3.0` generates `100%` fresh video & native audio. Never use `hf_mult_motion_control`, `hf_mult_replace_object`, or raw RGB driving video clips.
>    - **Surgical Viral SFX / Studio Laugh & Prop Harvesting (`extract-sfx --wash` & `extract-prop`):** When a skit's punchline relies on a signature non-speech sound effect, studio group laugh, pop, thud, or sting that `Wan 3.0` native room audio leaves too quiet, harvest it via `upstream_reverse_engineer.py extract-sfx <src.mp4> --start S --end E --out <sfx.wav>` (auto-washed `+0.4st` pitch / `1.01x` tempo / EQ / metadata strip, strictly `<= 4.5s` non-dialogue punctuation & `< 25%` of Reel, layered under `100%` fresh `Wan 3.0` dialogue at fresh EDL timestamps) or crop visual prop cards via `extract-prop` → `edl_assembler.py` `image_overlays`. Log every harvested piece in `harvested_assets` (NEVER rip full dialogue tracks or clone the original stream!).
> 4. **100% Native Audio + Voice-ID-Only `@Audio1`:** NEVER use studio IELTS ElevenLabs line-reads on skits. Pass Scarlett's voice sample (`e6328bd2-ddd3-407d-b7d1-0be2fe2a6d14`) as `@Audio1` strictly for female voice timbre ONLY (*"DO NOT copy @Audio1's words, timing, or delivery"*).
> 5. **Code-Enforced 3-Pass Multi-Rewatch Skit Gate (`double_watch_gate.py --mode skit --source <src.mp4>`):** Inspect EVERY generated image via `read_file` before video. Skits are hard — NEVER approve from a single skim! Run `double_watch_gate.py prepare <raw_cam.mp4> --mode skit` on EACH raw camera clip before EDL assembly AND `double_watch_gate.py prepare <final.mp4> --mode skit --source <src.mp4>` on the final cut, completing **Pass 1** (Native Watch #1 WITH AUDIO checking transcript, clipped syllables/laughs, SFX sync), **Pass 2** (`360px` `0.5s` grid + face/hands strip + **5** challenge timestamps), and **Pass 3** (**2nd full native `.mp4` rewatch** + uncropped `9:16` cut/corner-edge grid + `SOURCE vs FINAL` side-by-side strip + all **10 skit defect lines** incl. `CORNER_EDGES_CLEAN`, `WIDE_IDENTITY_LOCK`, `SOURCE_FIDELITY_RHYTHM`) → `double_watch_gate.py verify` (ZERO glazing).
> 6. **NEVER Blind Text-to-Image Keyframes (`prompt_only` != No Image Ref!):** `"Zero Driving Video"` applies ONLY to `Wan 3.0`. ALWAYS extract the real clean source keyframes from the source `.mp4` (1 per camera angle) and pass them as `image_references` into **Nano Banana 2.1** alongside Scarlett's verified Face Ref + 6-Panel Sheet!
> 7. **Director Wardrobe Rule (`recommend-wardrobe`):** Classify every skit in Pass 3: **`plot_costume`** (outfit/costume/garment-reveal IS the skit gag → 100% keep exact source costume/gag), **`context_silhouette`** (setting dress code or viral silhouette hook → match dress code & swap mismatched school logo `USC -> FLORIDA`), or **`active_pvr_wardrobe`** (neutral scene → pick best-fitting look from the creator's active locked Persona-Visits wardrobe pool once set).

---

## 1. Choose the Right Skit Engine (3 Proven Workflows + Camera Presets)

> **PERMANENT ENGINE LOCK (`Seedance` BANNED):** **`Wan 3.0` (`model: "wan3_0"`, `enable_thinking: true` on Higgsfield / `enable_prompt_expansion: true` on WaveSpeed) IS LOCKED ACROSS ALL MULTI-PERSON & CROWDED `full_depth` SKITS (WORKFLOWS A, B, AND C).** `Seedance 2.5` is **100% PERMANENTLY BANNED** (hard-rejected by `reel_spec_gate.py`). `happy_wan` (`mode: "video_edit"`) is allowed **ONLY** on isolated 1-person `--bg-mode matte` solo talking shots (or `start_image` static 2s reaction cuts) — NEVER on crowded `--bg-mode full_depth` 3D skits until `happy_wan` exposes `enable_thinking`.

### Workflow A — Uncut 1-Shot Moving POV / Meta Glasses 1st-Person POV (`Wan 3.0` `480p` Draft -> `720p` Prod)
*Best for:* `--camera-preset meta_glasses_pov` (subtle wide-angle head-bob, bystander/boyfriend approach, candid natural eye-contact reaction), Dusk Parking Lot POV (`7715e4fa`), Office door walk-in (`C1H7-1rvv0S`), Couch scary-movie POV (`DgItcQ0B363`), Bright daylight parking-lot POV (`DevZ0LYtEKo`).
1. **Generate 1 Neutral `9:16` Opening Frame (`nano_banana_2_1`):**
   - **Camera-Side Geometry Lock:** Camera MUST stand on the EXACT same side of the room/space as the source Reel.
   - **Neutral Expression Lock:** Start face MUST be relaxed/neutral closed-mouth at `0.0s`.
   - **Inspect via `read_file`** before video!
2. **Submit `Wan 3.0` (`model: "wan3_0"`, `resolution: "480p"` draft / `"720p"` prod, `aspect_ratio: "9:16"`, `enable_thinking: true`, `generate_audio: true`, `use_unlim: false`):**
   - `medias` = `image_references` ONLY (NEVER mix `start_image` with `image_references` on `wan3_0`!):
     - `@Image1` = verified neutral `9:16` opening frame
     - `@Image2` = Scarlett Primary Face Ref (`a2817087-89e8-452b-940d-75e07fca7dca`)
     - `@Image3` = Scarlett 6-Panel Sheet (`d80fa0f5-31d6-4288-ad56-b19c7f9d4968`, `DO NOT copy white tank/jeans`)
   - **Prompt:** Explicit `"Open on the exact framing, pose, wardrobe, lighting, and setting of @Image1; single uninterrupted handheld take, NO cuts"`, chronological second blocks matching the `0.5s` grid **verbatim**, lock **chest-up end framing**, and append the locked **`AUDIO MIX (REAL iPHONE MIC)`** block from `profiles/scarlett_bc01.md`.

### Workflow B — Complex / Multi-Person / Whip-Pan / 1-on-1 Mic-in-Frame Interviews (`Wan 3.0` `480p` Hybrid Method)
*Best for:* `--camera-preset mic_interview` (1-on-1 black foam handheld mic at edge of frame, natural off-lens glance, `Wan 3.0` native voice — **skip crowds**!), `--camera-preset third_person_pov` (friend filming from medium distance, kills tripod mugshot), Street interviews (`DgJw_oxxIbM`), Podcast Mic Flirts (`DgaIPGBRj9Z`, `DgkljGURwJM`), Studio Audition / Dating Shows (`DfuuIWXzkuF`, `Dgf8uK4ztP-`), 3-Person Storefronts (`DdAHdJmSPXi`), Physical/Prop Reveals.
1. **Extract 8 Key Source Frames → Generate 1 `16:9` 4×2 Storyboard Sheet (`gpt_image_2_6` or `nano_banana_2_1`):**
   - Zero subtitle overlays on panels. This sheet exists **PURELY** to guide the story, camera whip-pans/cuts, poses, setting, wardrobe, and co-star identity — NEVER rely on its tiny panel faces for Scarlett!
2. **Generate 1 Crystal-Clear Full-Res `9:16` Neutral First Frame of Scarlett (`nano_banana_2_1`, `1k`):**
   - Pass Face Ref (`9302f609...`) + 6-Panel (`ac2948cd...`) + Panel 1 of the storyboard (for exact opening background & outfit).
   - **Neutral relaxed expression** at `0.0s`. **Inspect via `read_file`** to verify 98%+ Scarlett face lock BEFORE video!
3. **Submit `Wan 3.0` (`model: "wan3_0"`, `resolution: "480p"`, `aspect_ratio: "9:16"`, `enable_thinking: true`, `generate_audio: true`):**
   - **Exact 5-Slot Reference Order:**
     - `@Image1` = Full-Res `9:16` Neutral Scarlett First Frame (locks `00:00` face, outfit, lighting, background)
     - `@Image2` = Scarlett Primary Face Ref (`a2817087-89e8-452b-940d-75e07fca7dca`)
     - `@Image3` = Scarlett 6-Panel Multi-Angle Identity Sheet (`d80fa0f5-31d6-4288-ad56-b19c7f9d4968`, `DO NOT copy white tank/jeans`)
     - `@Image4` = `16:9` 8-Panel Storyboard Sheet (explicitly declared: **story/whip-pan/blocking/co-star guide ONLY — DO NOT use its face for the woman!**)
     - `@Audio1` = Scarlett Voice-ID (`e6328bd2-ddd3-407d-b7d1-0be2fe2a6d14`, voice timbre ONLY)
   - **MANDATORY Prompt Format — Detailed Second-by-Second Timeline (NEVER `"panel 1, panel 2"`!):**
     - Write explicit second blocks (`00:00-00:02`, `00:02-00:04`, ...) derived directly from the **`0.5s` (`fps=2`) contact sheet audit**.
     - Include EVERY micro-beat: exact casual voice energy, proximity edge crossovers (her hand entering his frame, his sleeve/phone at edge), head tilts, chin-finger gestures, **Listener Reaction Cuts** (cut to the face hearing the punchline), and exact laugh/ending payoff.

### Workflow C — Multi-Cam Shot-by-Shot Studio / Split-Screen Edit (`Wan 3.0` per Camera + `$0` FFmpeg — DEFAULT for Multi-Angle & Shot-Reverse-Shot Skits!)
*Best for:* White-Room Dating Lineups (`Dgf8uK4ztP-`, Jubilee/Cut "20 vs 1"), 2-Person Podcast Flirts (`DgaIPGBRj9Z`), Multi-Angle Interviews, and any skit with distinct camera cuts or top/bottom split-screen reactions. **DO NOT** force one single `Wan 3.0` clip to juggle 3–6 faces and rapid jump-cuts when you can shoot each camera angle cleanly!
1. **Extract 1 Clean Source Keyframe per Camera Angle** directly from the source `.mp4` (e.g., `Cam 1` Scarlett close-up, `Cam 2` co-star/guys medium shot, `Cam 3` wide establisher).
2. **Generate 1 Clean Keyframe per Angle in `nano_banana_2_1` (`1k`, `9:16`):**
   - Pass each extracted source frame as `image_references` (NEVER blind text-to-image!) alongside Scarlett's freshly verified Face Ref (`a2817087-89e8-452b-940d-75e07fca7dca`) + 6-Panel Sheet (`d80fa0f5-31d6-4288-ad56-b19c7f9d4968`) on her cameras. Keep viral outfits/graphic tees intact (swap school logo e.g. `USC -> FLORIDA`).
   - Visually inspect EVERY keyframe via `read_file` before spending video credits.
   - **Back-View / Turn-Around Start-Frame Law:** For any shot starting **from behind** before turning toward camera, generate the **Front Still in the scene/outfit FIRST** → run **`seedream_v5_pro` bust pass** on it → generate the **same-camera From-Behind `0.0s` start frame** from that bust-calibrated front still (same left/right background landmarks!) → pass **BOTH separate `9:16` images** (`@Image1` Back `0.0s`, `@Image2` Bust-Calibrated Front) into `Wan 3.0`.
3. **Render Each Camera Angle as Its Own Clean `Wan 3.0` Clip (`480p` prototype / `720p` → `$0` FFmpeg `1080x1920` Lanczos + luma grain production):**
   - **Wide-Shot Identity Lock (CRITICAL):** EVERY `Wan 3.0` camera where Scarlett is visible on screen — **INCLUDING wide 2-shots & full-body lineups** — MUST pass `medias` role `image_references` = `[cam_keyframe, REF_SCARLETT_FACE (a2817087-89e8-452b-940d-75e07fca7dca), REF_SCARLETT_6PANEL (d80fa0f5-31d6-4288-ad56-b19c7f9d4968)]` (**NEVER** bare `start_image` alone, which causes face drift when she moves/speaks!). Bare `start_image` ALONE is strictly reserved for co-star-only cameras where Scarlett is `100%` off-screen.
   - `Cam 1` (Scarlett solo): 100% Scarlett face/body lock, zero morphing, delivers her lines + silent laugh/reaction beat cleanly.
   - `Cam 2` (Co-star / Guys): Clean natural acting/banter, zero interference with Scarlett's face (bare `start_image` allowed ONLY when Scarlett is `100%` off-screen; for tricky co-star physical gestures/spasms, feed Silent Pure-3D `wan_genjutsu_prep.py` as `@Video1` into `Wan 3.0` with a 100% fresh `nano_banana_2_1` co-star keyframe — NEVER `hf_mult_motion_control`).
   - `Cam 3` (Optional `5s` Wide Establisher): Clean group reaction/laugh payoff — if Scarlett appears in the wide shot, MUST use full `image_references` (`[cam_keyframe, REF_SCARLETT_FACE, REF_SCARLETT_6PANEL]`).
4. **3-Pass Multi-Rewatch Skit Gate + `$0` Comedic-Rhythm EDL Assembly (`scripts/edl_assembler.py` + `references/show_presets/`):**
   - Pick the matching Show Preset (`jubilee_dating_show`, `podcast_flirt`, `dating_audition_rhythm`, `friends_sitcom`, `late_night_talk_show`, `campus_2cam_skit`, `pov_prank_vineboom`).
   - Run `scripts/double_watch_gate.py prepare <cam.mp4> --mode skit` + `scripts/edl_assembler.py probe-speech` on EVERY raw clip before assembly so wide-shot face drift, stray corner hands, and clipped syllables are caught early.
   - Compile `edl.json` via `python scripts/edl_assembler.py assemble edl.json --out final.mp4` (defaults to `1080x1920` Lanczos + luma-only iPhone sensor grain `c0s=3:c0f=t+u` + `-crf 16` — NO AI video upscaler!) supporting shot-reverse-shot, `zoom_scale` comedic punch-ins, per-cut `eq` brightness/contrast matching, top/bottom `split_v` (`6px` black bar), independent L/J-cut `audio_cuts`, procedural `bleep_1khz` / `vine_boom` SFX, harvested/washed SFX (`extract-sfx --wash`), optional timed `image_overlays` (`extract-prop`), BGM ducking + `mute_windows`, **clean zero-caption default** (optional Pillow centered IG-native RGBA PNG overlays only when explicitly requested — ZERO raw FFmpeg `drawtext`), `-14.2 LUFS` (or `loudnorm: false` on raw iPhone-mic reels), and `-map_metadata -1`.
   - **Opening Shot Fidelity Lock:** Cut #1 of `edl.json` MUST match Cut #1 of the source Reel (`0.0s`) — NEVER invent a wide establisher opener that wasn't at `0.0s` in the source.
   - **Dialogue Continuity Lock:** NEVER stitch disconnected opening & ending lines while skipping the middle of a long script; either shoot all beats or end on a complete coherent reaction.
   - Run final `double_watch_gate.py prepare final.mp4 --mode skit --source <src.mp4>` → complete all **3 Watch Passes** (`>= 2` full native `.mp4` watches + `360px` `0.5s` grid + uncropped edge/cut grid + `SOURCE vs FINAL` strip + 10 skit defect lines) → `double_watch_gate.py verify`.

---

## 2. Directing & Sound Laws (Synthesized From Higgsfield `short-drama` + OpenArt `shot-plan`)
1. **Listener Reaction Cut:** Give the heaviest punchline to the listener — show the face hearing the line the instant it lands.
2. **Start → Action → End per `2–4s` Beat:** 1–2 connected physical actions per beat; NEVER spam blanket `"don't move / static"` bans (causes stiff AI mannequins).
3. **Off-Camera Lip Lock:** When an off-camera voice speaks, explicitly state `"her mouth stays closed while she reacts silently with her eyes and expression"`.
4. **3-Layer Sound Stack + Surgical Director SFX Harvesting:** Match the source's exact layers — ① Native `Wan 3.0` Voice + ② Room/Street Ambience + ③ Contrast Music / Free Epidemic Sound SFX (`search_sound_effects`, `0` credits) OR short washed source SFX/studio-laugh bursts (`upstream_reverse_engineer.py extract-sfx --wash`, `<= 4.5s`, `< 25%` of Reel, layered under 100% fresh `Wan 3.0` dialogue).
5. **Clean Zero-Caption Default (ZERO Raw FFmpeg `drawtext`):** Output clean un-captioned cuts by default (`"subtitles": []`, no `top_banner`). Only burn captions when explicitly requested, using Pillow centered IG-native overlays (safe zones: `top_banner` at `y=0.07-0.09` above heads, `split_v` subs at `y=0.84-0.88`, NEVER over faces/bangs) after `1080p` approval (`-map_metadata -1`, `-14.2 LUFS`).
6. **Opening Shot Fidelity & Dialogue Continuity Locks:** Cut #1 of `edl.json` MUST match Cut #1 of the source Reel (`0.0s`) — NEVER invent a wide establisher opener that wasn't at `0.0s` in the source. NEVER stitch disconnected opening & ending lines while skipping the middle of a long script; either shoot all beats or end on a complete coherent reaction.

---

## 3. Direct Copy Background Lock & Vertical Pacing Alignment

- **Direct Copy Skits / Outdoor POVs (`Dec 7` Locked Rule):** **Extract the clean `hflip`ped + `5%`-cropped text-free source keyframe(s) into `Nano Banana 2.1` (`1k`, `9:16`) and KEEP the source Reel's real photographic background, lighting, camera geometry, and `0.0s` framing** — swapping **ONLY Scarlett (`M1` face/hair) + her locked `M1` wardrobe / `1–2` subtle US cues** (+ Stage 3B `Seedream 5.0 Pro` bust pass), paired with **Silent Pure-3D `wan_genjutsu_prep.py`** (`0%` raw competitor `.mp4` video or audio uploaded to `Wan 3.0`). Do NOT swap non-US skit/outdoor backgrounds to text-generated rooms — embed subtle US cues on-body/prop so Reels pushes US.
- **Reverse-Engineered Payoff Cut:** Match the winning vertical's real viral duration (`6–15s`) and end cleanly right on the deadpan listener reaction, eyebrow raise, or half-smirk — zero robotic wrap-up lines or sign-offs (never force an artificial `6–8s` cutoff onto a longer skit).
- **Stage A Lock:** Keep `100%` verbatim source lines in Stage A; enforce Anti-Bot Realism and banned AI-slop checks programmatically via `script_translator_gate.py` on unlocked Post-PVR `30%` original skits.
