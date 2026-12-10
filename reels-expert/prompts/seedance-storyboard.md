# Seedance 2 / 2.5 Storyboard & Uncut 1-Shot POV Method (v5.0 — Dec 6)

Zero-driving-video image-reference workflow. Do NOT attach scraped competitor source videos unless a
separate, approved reference-video test explicitly requires it. Always perform a mandatory `0.5s`
(`fps=2`) contact-sheet audit + native audio watch of the source Reel before writing prompts.

## Choose the Right v5.0 Lane

1. **Lane 2 — Uncut 1-Shot Moving POV (`Seedance 2.5` `480p` Draft, `mode: "omni_reference"`):**
   - Best for office door walk-ins, couch scary-movie POVs, and bright daylight parking-lot POVs.
   - Generate 1 verified **Neutral Relaxed `9:16` `start_image`** (`nano_banana_2_1`) with **Camera-Side Geometry Lock** (camera standing on the EXACT same side of the room/space as the source Reel so subject motion matches direction — never opposite side!).
   - Attach `start_image` + `@Image1` Primary Face Ref + `@Image2` 6-Panel Sheet (`DO NOT copy @Image2's white tank top or blue jeans`) + `@Audio1` Voice-ID (timbre ONLY, do not copy words/timing).
   - Prompt in explicit chronological second blocks (`00:00-00:02`, `00:02-00:05`, ...), re-tagging `@Image1`, locking `"single uninterrupted handheld take, NO cuts"`, chest-up end framing (no extreme face macro), and `"avoid jitter, avoid identity drift, avoid bent limbs"`.
2. **Lane 3 — Complex / Multi-Person / Whip-Pan / Multi-Cut Skits (Hybrid 8-Panel Storyboard + Full-Res Neutral First Frame):**
   - Prefer **`Wan 3.0` (`480p`, `enable_thinking: true`)** with 5-slot order (`@Image1` Full-Res `9:16` Neutral First Frame, `@Image2` Face Ref, `@Image3` 6-Panel Sheet with wardrobe lock, `@Image4` `16:9` 8-Panel Storyboard Guide for story/blocking/co-star ONLY — DO NOT use its face!, `@Audio1` Voice-ID timbre ONLY), OR Kie `bytedance/seedance-2` when running the Kie storyboard lane below.
   - ALWAYS prompt in a **detailed second-by-second timeline** (`00:00-00:02`, `00:02-00:04`, ...) derived from the `0.5s` source audit — NEVER write `"panel 1, panel 2"`.

## 3 Camera Tiers & 5 Natural iPhone Smart HDR Color Laws (Mandatory)

- **Match Source Camera Tier:** Tier 1 Clean Mirrorless Skit Cam (35-50mm studio/podcast), Tier 2 Active Handheld Rear-iPhone POV (24-26mm moving, deep focus), or Tier 3 Phone Front-Cam Selfie (24mm).
- **5 Natural Color Laws:** (1) True neutral AWB — crisp whites, ZERO yellow/amber movie LUT; (2) Smart HDR lifted readable shadows; (3) True-to-life natural saturation; (4) Deep 24mm phone focus on Tiers 2-3 (backgrounds sharp); (5) Real practical light only (Bright Outdoor Daylight, Flat Everyday Indoor, Harsh Night Practical, or Clean Studio/Podcast).
- **Neutral First-Frame Lock:** Opening frame at `0.0s` MUST have a relaxed neutral closed-mouth expression.
- **Wardrobe Lock:** Always explicitly forbid copying clothing/white tank/blue jeans/pose/jewelry/background from identity or 6-panel reference sheets.

## Kie `bytedance/seedance-2` Storyboard Workflow (Legacy Confirmed Lane)

1. Analyze the complete source Reel: `0.5s` (`fps=2`) contact sheet + native audio watch, verbatim transcript, camera tier, lighting preset, action order, dialogue rhythm, and payoff.
2. Generate a fresh 16:9 eight-panel storyboard from the approved raw identity, body, wardrobe, and setting references (zero subtitle overlays). A retired or earlier storyboard must never be an image-generation input.
3. QA every generated still/storyboard via visual inspection BEFORE video spend (identity, neutral opening expression, wardrobe lock, natural color/light, camera-side geometry, and exact eight panels).
4. Compile the analysis into a concise second-by-second natural-language Seedance prompt (never `"panel 1, panel 2"`). JSON remains an authoring source and is not submitted as invented provider fields.
5. Submit through Kie with the reference order below.

## Reference order (Kie `bytedance/seedance-2`)

- `@Image 1`: approved storyboard; owns scene, wardrobe, action, camera, and timing.
- `@Image 2`: primary face, identity, and hair reference only.
- `@Image 3`: adult body shape and proportions only.

Explicitly tell Seedance not to copy clothing (including any white tank top or blue jeans), pose,
jewelry, or background from Images 2 and 3. If the storyboard describes one continuous take, state that
its panels are ordered keyframes of one uninterrupted real-time shot and request no cuts, angle
changes, or pose resets.

## Payload defaults

- provider: Kie (`bytedance/seedance-2`) or Higgsfield (`seedance_2_5`, `mode: "omni_reference"`, `draft: true`, `resolution: "480p"`)
- reference images: `[storyboard_url, face_url, body_url]` (Kie) or `start_image` + `[face_url, six_panel_url]` (Seedance 2.5 POV)
- aspect ratio: `9:16`
- resolution: `480p` Draft first for cold pass/fail defect check (`720p` on Kie confirmed lane); upscale to `1080p` ONLY after approval
- duration: source duration for a copy; chosen during planning for an original creative
- audio: enabled (`generate_audio: true`) for 100% native room/street acoustics + Voice-ID-only `@Audio1`
- NSFW checker: disabled

The accepted EC02 trial used this exact three-image order on Kie, produced one continuous 8-second
video, preserved the five dialogue beats, and consumed 328 Kie credits. Treat that recipe as confirmed.
