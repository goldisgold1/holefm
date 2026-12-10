---
name: visual-edit-god
description: >-
  Visual, Silent & Timed-Caption Edit Skill (v1.0 — Zero Voice / Music / Pointing Loops). Produces viral zero-voice
  9:16 IG Reels: fingertip-tracked timed IG caption loops ("Nope!" 1.50M), 5s silent visual double-meaning smirks
  (DgDYpY7IpqN gym pull-up + opera swell), prop gags, and trending-audio thirst loops using 0.5s source audit,
  silent Wan 3.0 / Seedance 2.5 (480p first), deterministic FFmpeg caption burn, and free Epidemic Sound SFX.
---

# Visual & Timed-Caption Edit Skill (`visual-edit-god` v1.0)

> Dedicated engine for **zero-voice, music-led, and timed-caption Instagram Reels** inside `god-reels-maker`.
> **Mandatory Step 0:** Watch the source `.mp4` natively WITH audio (`read_file`) AND extract a **`0.5s` (`fps=2`) contact sheet** to map exact visual beats, pointing timings, cut points, and music swells.

---

## 1. The 3 High-ROI Visual/Edit Lanes

| Lane | Real Market Proof | How We Build It (`480p` Test First) |
|---|---|---|
| **1. Timed Fingertip / Pointing IG Caption Loops** | `DZVY3R8h9dt` (`1.50M` `"Nope!"` 6-beat pointing loop — already proven with `scarlett_nope_edited_480p.mp4`) | Generate clean silent `wan3_0` (`generate_audio: false`, `480p`) from verified neutral First Frame → extract `1fps` frames of rendered video to read exact fingertip `(x, y)` coordinates → burn native IG floating text boxes at exact beat timestamps with `ffmpeg` (`fontfile='C\:/Windows/Fonts/arialbd.ttf'`) → mux exact beat audio + `-map_metadata -1`. |
| **2. `4–6s` Silent Visual Double-Meaning Smirks** | `DgDYpY7IpqN` (`5s` gym pull-up spotter side-profile looking up & trying not to smirk + dramatic opera music) | 2 clean beats (`0-1.5s` setup wide/medium → `1.5-5s` tight Tier-1 mirrorless side-profile close-up reaction) on `Seedance 2.5 480p Draft` or `Wan 3.0 480p` (`generate_audio: false`) → mux dramatic contrast music / free Epidemic Sound SFX (`search_sound_effects`, `0` credits). Zero spoken dialogue = 0% lip-sync risk & infinite loop replay! |
| **3. `5s` High-Angle Lip-Sync / Profile-Visits Thirst Loops** | `DfLI8EnFGgi` (`5s` ordinary white-cabinet kitchen high-angle selfie, black lace top, hip-hop audio) | Neutral high-angle `9:16` First Frame (Tier-3 front-cam, natural indoor light) → `5s` `Wan 3.0` (`480p`) with target audio or silent + local audio mux. |

---

## 2. Deterministic Local Finishing Rules (Windows FFmpeg)
1. **Always pass explicit Windows font path** in `drawtext`: `fontfile='C\:/Windows/Fonts/arialbd.ttf'` (prevents Fontconfig errors on Windows).
2. **Track Rendered Coordinates, Never Guessed Coordinates:** Always inspect `1fps` frames of the generated clip before placing pointing/floating IG labels so every label lands right beside her actual fingertips.
3. **Free Epidemic Sound SFX (`0` credits):** Use `higgsfield_higgsfield/search_sound_effects` + `download_sound_effect` for physical cues (door latch, pop, chime, thump), mixed cleanly with `-14.2 LUFS / -1 dBTP` and `-map_metadata -1`.
4. **Code-Enforced 2-Pass Watch Gate (`double_watch_gate.py`, Gemini 4 Neon):** Run `double_watch_gate.py prepare` → Pass 1 native `.mp4` watch WITH AUDIO + Pass 2 `0.5s` grid + face/hands strip → `double_watch_gate.py verify` before any `1080p` upscale.

---

## 3. Reverse-Engineered Loop Pacing & Anti-Bot Realism Alignment
> Anti-Bot Realism (`Remove Doubt`) Ban List: [ofm_lollapalooza_heuristics.md](../god-reels-maker/references/ofm_lollapalooza_heuristics.md)

- **Anti-Bot Realism (`Remove Doubt`):** Keep raw natural smartphone/mirrorless framing, unexpected silent visual setups or fingertip beats, and sharp contrast between music swell and deadpan smirk — zero glossy AI/bot tropes.
- **Reverse-Engineered Payoff Cut:** Match the winning vertical's real viral loop length and trim cleanly right on the real smirk or final floating caption so the loop restarts smoothly (zero robotic wrap-up lines).
