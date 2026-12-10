---
name: copy-reel-god
description: >-
  Copy Reel God Skill (v1.0 — Mode 1: 100% Stage A & 70% Stage B Proven Market Copies). Aligned 1:1 with live VPS
  rules (R-MIX, R-SLOT-SPLIT, R-STAGEA, R-POST-GATE, R-PERSONA-ARMS, R-FIX-SIZE). Enforces 100% verbatim proven source
  scripts (>= 0.90 transcript match, zero invented lines), 0.5s (fps=2) source audit, 6 distinct ECs x 1 (ZERO RV2),
  100% original prompt_only footage + native wan3_0 voice default (plus legacy source-mode fallback), and --production-mode
  copy_verbatim gating.
---

# Copy Reel God Skill (`copy-reel-god` v1.0 — Mode 1: `100%` Stage A & `70%` Stage B Copy)

> **Purpose:** Recreate proven winning competitor Reels 1:1 onto our creator (`profiles/*.md`, default `scarlett_bc01.md`) with **100% verbatim spoken words** and **100% original footage & native audio** (`prompt_only` default per `R-MIX`), or via legacy `source` driving-video mode when explicitly requested by the server.

---

## 1. Live VPS Rule Alignment (Non-Negotiable)

| Live VPS Rule | Hard Requirement |
|---|---|
| **`R-MIX`** | Footage & audio are **`100%` original** (`prompt_only` + native `wan3_0` voice). Scripts are **`100%` proven market copies** until Gate 2 PVR passes. |
| **`R-SLOT-SPLIT`** | Governs **`100%`** of Stage A slots (before a proven vertical), **`70%`** of post-Stage-A / pre-PVR slots, **`70%`** of post-PVR skill-format slots (**`65%`** on `copy_only` formats), and any fallback slot when no winner/original skill is active. |
| **`R-STAGEA`** | Direct Stage A = **`6` distinct ECs × `1`** (`rv_id = RV1` ONLY — **ZERO `RV2` duplicate variants**, **ZERO duplicate `source_code` in a batch**). Borderline `18–29.9%` US extends Stage A cap to **`12` distinct ECs**. |
| **`R-POST-GATE`** | Finished Copy Reel must hit **`>= 0.90` transcript match** against the source Reel. **NEVER rewrite the script** and **NEVER run `grok_script_tournament.py` or `god-script-translator`** in Copy mode! |
| **`R-PERSONA-ARMS` / `R-SWAP`** | Stage A always wears her **locked current look**. Production look arms swap **EXACTLY 1 variable** per arm (outfit OR hair — never both on one line). |
| **`R-SOURCE-US` / `R-FIX-SIZE`** | Default: **`1` subtle US cue** (`BG-03`/`BG-04`/`BG-01` or US attire — never prop-stuffing). On a `24–29.9%` US cue-repair test (`R-FIX-SIZE`), keep scene & outfit and add **`+1` clearly visible US cue**. |
| **`R-CAPTION`** | Video model draws **ZERO on-screen captions/text**. Output **clean un-captioned cuts by default** (ZERO raw FFmpeg `drawtext`); only burn captions when explicitly requested using Pillow centered IG-native overlays (safe zones: `top_banner` at `y=0.07-0.09` above heads, `split_v` subs at `y=0.84-0.88`, NEVER over faces/bangs). Post text = **the source Reel's caption**. |

---

## 2. The 2-Part Direct Copy Background & Recurring World Rule (Locked)

| Reel Type | Direct Copy Background Rule | Why |
|---|---|---|
| **Skits, Moving POV, Public, Outdoor & Multi-Shot Reels** *(street, store, cafe, gym, office, studio, parking lot)* | **Extract the clean `hflip`ped + `5%`-cropped text-free source keyframe(s) into `Nano Banana 2.1` (`1k`, `9:16`) and KEEP the source Reel's real photographic background, lighting, camera geometry, and `0.0s` framing** — swapping **ONLY Scarlett (`M1` face/hair) + her locked `M1` wardrobe / `1–2` subtle US cues** (plus Stage 3B `Seedream 5.0 Pro` bust pass; Front -> `Seedream 5.0 Pro` -> Back-View order on from-behind openers). Then drive **`Wan 3.0`** with **Silent Pure-3D `wan_genjutsu_prep.py`** (`--bg-mode matte` on static studio cams, `--bg-mode full_depth` on moving/walking POVs, split at every cut via `--start/--end`; `0%` raw competitor `.mp4` video or audio ever uploaded to `Wan 3.0`). Do NOT swap non-US skit/outdoor backgrounds to invented AI rooms — embed subtle US cues on-body/prop so Reels pushes US. | Preserves real-world photographic realism, exact `0.0s` framing & comedic blocking with zero AI room slop and broken visual/audio/file fingerprints. |
| **Solo Bedroom or Car Talking Heads** *(Scarlett's Home Base)* | **Drop Scarlett into her locked Home Base Bedroom or locked Home Base LHD Car reference** (matching her separate Daily Stories), keeping the source Reel's exact framing, pose, and camera distance. | Keeps her profile grid feeling like ONE real girl's apartment & car (Recurring World), avoids inventing random rooms from text, and guarantees US geo. |
| **Director Wardrobe Rule (`recommend-wardrobe`)** | **`plot_costume`:** Outfit/costume/garment-reveal IS the skit gag → keep exact source costume 1:1. **`context_silhouette`:** Scene dress code or viral silhouette hook (gym, studio dating lineup `USC -> FLORIDA`, evening out) → match dress code/silhouette. **`active_pvr_wardrobe`:** Neutral talking/POV scene → pick best-fitting look from the creator's active locked Persona-Visits wardrobe pool once set (avoiding back-to-back repeats). | Protects skit gags while feeding neutral Reels from whatever Persona-Visits wardrobe is active for the creator. |

---

## 3. Path A — `prompt_only` Mode (Default per `R-MIX`, Zero Driving Video)

Use Path A for all `prompt_only` Stage A (`100%`) and Stage B (`70%`) Copy jobs:

1. **Mandatory 3-Pass Upstream Reverse-Engineering (`scripts/upstream_reverse_engineer.py`) + Source Intake Gate:**
   - Download the source `.mp4` (via `https://instavideodl.com/` in browser if `yt-dlp`/Apify is blocked).
   - **Skip Quirky Physical-Spasm Comedy Without Motion Control:** Drop/skip sources whose punchline relies on weird body/face spasms (e.g., `e3317471`) on prompt-only `Wan 3.0`.
   - Run `python scripts/upstream_reverse_engineer.py prepare <src.mp4> --out <upstream_dir>` → complete **Pass 1** (watch full `.mp4` WITH AUDIO, **100% verbatim transcript & original viral gag — ZERO pre-censoring!**), **Pass 2** (`0.5s` `fps=2` grid + cuts/speech + `extract-cams`), **Pass 3** (high-res camera frames + Viral Outfit Lock + 180° eye-lines) → `verify` BEFORE spending credits.
2. **Extract the Copy Plan (Zero Invented Lines):**
   - **Verbatim transcript:** Exact spoken words word-for-word (`>= 0.90` `R-POST-GATE`).
   - **Camera Framing & Raw iPhone UGC Audio Lock:** Match the source's framing distance and natural Smart HDR lighting ([market-backgrounds](../market-backgrounds/SKILL.md)), **ALWAYS** prompting raw unedited iPhone camera + built-in phone mic on UGC Reels (**NEVER** prompt `"35mm mirrorless"`, `"sitcom camera"`, `"boom_broadcast"`, or `"dry_studio"` on `wan3_0` UGC!). Listen to `pass1_source_audio.mp3` audio-only so every music bed, hard-cut, and reaction SFX is preserved, and keep final cut pacing within **`±25%`** of source duration.
   - **Action Clothing (`action_clothing`):** Explicitly note every garment touched, lifted, adjusted, or removed mid-Reel (with its exact timestamp) so the opening frame never invents conflicting clothes (e.g., jeans over a bikini bottom).
3. **Neutral `9:16` First Frame(s) via Extracted Source Keyframes + Visual QA Gate (`read_file`):**
   - **NEVER blind text-to-image keyframes!** `"Zero Driving Video"` applies ONLY to `Wan 3.0` / `Seedance 2.5` — ALWAYS extract the real clean keyframe(s) from the source `.mp4` (1 per camera angle on multi-cam skits!) and pass them as `image_references` into `nano_banana_2_1` alongside Scarlett's freshly verified Face Ref + 6-Panel Sheet (`DO NOT copy 6-panel white tank top or blue jeans`):
     - **Skits / POV / Public / Outdoor:** pass the extracted **source Frame(s)** (keeping source background/lighting/viral outfit intact and embedding `1–2` subtle US cues via attire/prop), OR
     - **Solo Bedroom / Car Talking Head:** pass Scarlett's **locked Home Base Bedroom or Car reference** (matching the source's framing, pose, and camera distance — tight chest-up off-center casual framing, max `1` subtle US cue, zero white-wall Airbnb mugshots or stiff standing).
   - Calm neutral closed-mouth expression at `0.0s`. Visually inspect EVERY keyframe via `read_file` BEFORE video generation.
4. **Compile & Gate (`--production-mode copy_verbatim`):**
   ```bash
   python scripts/compile_reel_spec.py <blueprints.json> --out <dir> \
     --production-mode copy_verbatim --verbatim-from-blueprint \
     --camera-preset <direct_cam|meta_glasses_pov|third_person_pov|snapchat_bar|mic_interview>
   ```
   - `copy_verbatim` allows `100%` verbatim source wording (never false-fails on source 4-grams or natural competitor openers) while hard-enforcing: ZERO `RV2`, ZERO duplicate `source_code` in batch, explicit `wan3_0` lock on Talking/`direct_cam`/`snapchat_bar`/`mic_interview`, Family A anti-slop, renderability, and zero banned explicit anatomy nouns.
5. **Route to the Matching Format Engine:**
   - **Lane 1 — Solo Talking / Snap Bar:** `Wan 3.0` (`model: "wan3_0"` explicit, NEVER `"auto"` or `"seedance_2_5"`, **`100%` pure native `wan3_0` raw iPhone-mic room audio — ZERO studio ElevenLabs `@Audio1`**, FULL verbatim `AUDIO MIX (REAL iPHONE MIC)` block, ZERO `35mm/sitcom/boom` camera/mic wording, `"loudnorm": false`; `480p` draft-only, **`720p` → `$0` FFmpeg `1080x1920` Lanczos + luma grain** for production).
   - **Lane 2 — Uncut 1-Shot Moving POV (`meta_glasses_pov`):** [skit-god](../skit-god/SKILL.md) Workflow A (`Wan 3.0` locked, `Seedance` permanently banned, same camera side of room, `NO cuts`).
   - **Lane 3 — Multi-Person / Multi-Angle / Studio / Mic Interview:** [skit-god](../skit-god/SKILL.md) **Workflow C (Multi-Cam Shot-by-Shot per camera + `$0` FFmpeg split-screen/cuts — DEFAULT for multi-angle skits!)** or Workflow B (`Wan 3.0` Hybrid 8-Panel for continuous whip-pans). When needed, harvest short non-dialogue viral SFX/studio laughs via `upstream_reverse_engineer.py extract-sfx --wash` (`<= 4.5s`, `< 25%` of Reel, layered under 100% fresh `Wan 3.0` dialogue) or prop cutouts via `extract-prop` → `edl_assembler.py` `image_overlays`.
   - **Lane 4 — Silent / Pointing / Timed-Caption Loops:** [visual-edit-god](../visual-edit-god/SKILL.md) (silent render + tracked FFmpeg caption burn + free Epidemic Sound SFX).
   - **Opening Shot Fidelity Lock:** Cut #1 of `edl.json` MUST match Cut #1 of the source Reel (`0.0s`) — NEVER invent a wide establisher opener that wasn't at `0.0s` in the source.
   - **Dialogue Continuity Lock:** NEVER stitch disconnected opening & ending lines while skipping the middle of a long script; either shoot all beats or end on a complete coherent reaction.
   - **Clean Zero-Caption Default (ZERO Raw FFmpeg `drawtext`):** Output clean un-captioned cuts by default; only burn captions when explicitly requested using Pillow centered IG-native overlays (safe zones: `top_banner` at `y=0.07-0.09` above heads, `split_v` subs at `y=0.84-0.88`, NEVER over faces/bangs).
6. **Code-Enforced Multi-Rewatch Watch Gate & Clean Finish (`scripts/double_watch_gate.py` v2.0):**
   - On **skits / multi-cam copies**, run `double_watch_gate.py prepare <mp4> --mode skit --source <src.mp4>` on EACH raw cam (`--mode skit`) AND on the final assembled cut (`--mode skit --source <src.mp4>`), completing **3 Watch Passes** (`>= 2` full native `.mp4` watches + `360px` `0.5s` grid + uncropped `9:16` cut/corner-edge grid + `SOURCE vs FINAL` side-by-side strip + 5 challenges + all 10 skit defect lines) → `double_watch_gate.py verify`.
   - On **solo talking copies**, run `double_watch_gate.py prepare <mp4> --mode standard --source <src.mp4>` → Pass 1 + Pass 2 + Source-vs-Final fidelity check → `verify`.
   - Finish approved `720p` production render → `1080x1920` via `$0` local FFmpeg Lanczos + luma-only iPhone sensor grain (`c0s=3:c0f=t+u`, `-crf 16`, `-map_metadata -1`) via `ugc_realism_and_overlays.py` / `edl_assembler.py` (NO AI video upscaler on faces), and keep post caption = source Reel's caption (`R-CAPTION`).

---

## 4. Path B — `source` Mode (Legacy Driving-Video Fallback on Bot VPS)

Applies **ONLY** when a server job explicitly passes a driving video (`video_references_sent: true`):
- Delegate directly to Bot VPS skill **`reel-face-swap-wan-3-0-render`**:
  - Write `plan.<EC>.json` (start frame in opening beat + `action_clothing` + lower body + must-stay beats), `frame_prompt.<EC>.txt`, `video_prompt.<EC>.txt`, and `selfcheck.<EC>.json`.
  - ONE continuous-take `Wan 3.0` render (zero stitched/joined hard cuts), zero on-screen captions, metadata stripped (`-map_metadata -1`), `$0` FFmpeg `1080x1920` Lanczos + luma grain finish.
