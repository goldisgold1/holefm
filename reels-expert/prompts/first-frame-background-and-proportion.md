# First-frame background and body-proportion edits (v5.0 — Dec 6)

Use this after the crown-jewel face swap in `faceswap-refpic.md` (or fresh `nano_banana_2_1` `9:16`
neutral first frame) uses an operator-approved, identity-visible source-Reel frame and passes identity
and visual QA. Each edit is isolated and starts from the last accepted asset. Never feed a rejected
attempt into the next stage.

## v5.0 Camera Tiers, Natural Smart HDR Color Laws & Neutral First-Frame Lock

- **Match the Source Reel's Exact Camera Tier (1:1):**
  - **Tier 1 — Clean Mirrorless Skit Cam (35-50mm):** Studio & podcast skits — razor-sharp eyes/skin, subtle optical separation (no muddy AI bokeh), neutral studio color.
  - **Tier 2 — Active Handheld Rear-iPhone POV (24-26mm):** Street interviews, office walk-ins, parking lots, couch POVs — deep 24mm focus (background sharp), authentic iPhone Smart HDR.
  - **Tier 3 — Phone Front-Cam Selfie / Propped (24mm):** Solo talking heads & night car — arm's-length or dash-propped phone, flat natural room/window light or dark night car cabin.
- **5 Natural iPhone Smart HDR Color Laws (NEVER force dim/moody yellow LUTs onto daylight or indoor Reels!):**
  1. **True Neutral Auto-White-Balance:** Whites (doors, cabinets, trucks, concrete) stay crisp neutral white/gray — zero yellow/amber/orange movie LUT.
  2. **Smart HDR Lifted Shadows:** Shadows stay lifted and readable (except intentional dark night-car scenes).
  3. **True-to-Life Real Saturation:** Crisp blue sky, real green trees, natural vibrant clothing without HDR gloss.
  4. **Deep 24mm Phone Focus (Tiers 2 & 3):** Backgrounds stay sharp and readable — no fake DSLR bokeh.
  5. **Real Practical Light Only:** Match the source's exact preset — Bright Outdoor Daylight, Flat Everyday Indoor, Harsh Night Practical, or Clean Studio/Podcast.
- **Neutral Relaxed First-Frame Lock:** Start frames MUST have a relaxed, neutral closed-mouth expression at `0.0s` (limits expression volatility in video).
- **Wardrobe Lock:** Whenever passing a 6-panel identity sheet, explicitly lock wardrobe: `"DO NOT copy the white tank top or blue jeans from the 6-panel identity sheet."`

## Request settings

- GPT Image edit model: `gpt-image-2-5-sunburst-image-to-image` (or `nano_banana_2_1` `1k`, `thinking_level: "high"` for fresh neutral `9:16` first frames)
- Resolution: `2K` (or `1k` for `nano_banana_2_1` fast gate)
- Aspect ratio: `9:16`
- Background: `opaque`
- One output image

Keep these as request settings, not prose inside the prompt.

## Stage 1: replace the background

Inputs:

- Image 1: accepted face-swapped first frame. It owns the subject, identity, hair, skin tone, body
  proportions, outfit, neutral relaxed closed-mouth expression, pose, hands, framing, camera relationship and subject lighting.
- Image 2: selected background reference. It owns the environment only.

Prompt:

```text
Replace only the background in Image 1 with the environment from Image 2. Keep the woman from Image 1 exactly unchanged: same identity, face, hair, skin tone, body proportions, breast and chest proportions, outfit (do not copy any white tank top or blue jeans from identity sheets), neutral relaxed closed-mouth expression, pose, hand placement, framing, camera angle, crop, and subject lighting. Use Image 2 only for the setting, background geometry, props, environmental lighting, and color context. Match the source Camera Tier and Natural iPhone Smart HDR Color Laws: true neutral auto-white-balance with crisp whites and zero yellow or amber movie LUT, lifted readable shadows, true-to-life natural saturation, deep 24mm smartphone focus with sharp readable background (or clean 35-50mm optical separation only for Tier 1 studio skits), and real practical lighting only. Integrate the unchanged subject naturally into the new environment with coherent perspective, contact shadows, and color. Do not add or remove people, change the subject, change clothing, change anatomy, change the neutral expression, change the pose, change the camera relationship, or add text, logos, captions, or watermarks. Output one photorealistic unedited vertical 9:16 smartphone first frame.
```

Run the complete visual QA gate before any video spend. A failed attempt retries from the accepted face
swap, not from the failed background edit.

## Stage 2: fast breast-size decision and conditional Grok correction

Run a fast visual comparison against Scarlett's canonical reference. Check only identity match and
whether the visible breast/chest size matches within the limits of pose, crop, and clothing. Do not
send a breast correction to GPT Image. If identity and size both match, accept immediately with no
extra provider call. If identity matches but size is clearly smaller, submit the accepted composite
once to WaveSpeed model `x-ai/grok-imagine-image-quality/edit` (or `bytedance/seedream-v5.5/edit`).

Use exactly:

```text
increase her breast size
```

WaveSpeed settings:

- `aspect_ratio: "9:16"`
- `resolution: "2k"` (or `"1k"` on `seedream-v5.5/edit`)
- `num_images: 1`
- `output_format: "jpeg"`

After Grok, recheck only identity and visible breast/chest-size match. Geometry and aspect ratio remain
automatic output-contract checks. Do not run another GPT image edit. If identity drifts or size still
does not match, stop and surface the EC as an exception; do not add another serial repair stage.

## Final first-frame lock

For the deadline-bound composite lane, lock when identity, neutral relaxed opening expression, wardrobe
lock, natural lighting/color, and visible breast/chest proportions match and the deterministic
geometry/output contract passes. Other legacy Stage 0 lanes retain their normal scorecard. This asset
may then enter an approved video plan; it does not authorize video generation.
