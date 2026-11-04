# Method 03 — Seedance (API lane, PARALLEL) — the volume lane

**Engine:** Seedance via WaveSpeed API (`clients/wavespeed_client.py`, model path in `config.json`).
**Access:** API. Parallel-safe — fan out many reels at once.
**Use when:** virals/skits, and any faceswap recreation.

## Three modes

### 3a — Faceswap, KEEP scene  → `prompts/seedance-faceswap-keep-scene.md`
`@image1` = identity pic · `@video1` = reference reel. 1:1 recreation, only identity swapped.

### 3b — Faceswap, REPLACE scene → `prompts/seedance-faceswap-replace-scene.md`
`@image1` = scene/world pic · `@image2` = identity pic · `@video1` = reference reel (motion only).
Her motion, OUR world. This is how a bedroom reel becomes a car reel, and how any
"make it <place>" tweak is executed.

### 3c — Storyboard method (max control, multi-scene skits) — the 3-model relay
1. **Gemini** describe → `prompts/gemini-describe.md` (Variant B; scene count = shot count).
2. **GPT** (logged-in browser) → `prompts/gpt-storyboard.md`: 1 image per scene, same face/body,
   **amateur-snapshot style line is mandatory**.
3. **Seedance** ← storyboard images + the modified Gemini analysis as the ONLY prompt.

> **Prompt craft:** follow [../../prompts/SEEDANCE_GUIDE.md](../../prompts/SEEDANCE_GUIDE.md) —
> 6-step formula, ONE action + ONE camera move per shot, a lighting line, ≤7 references, 60–100
> words, append negatives (`avoid jitter / bent limbs / identity drift`). Never use "fast".

> **Virals / skits route TWO ways:** (a) **storyboard** (3c, images-only, max control) OR
> (b) **replace-identity** (3b, video-driven, simpler). Default storyboard; use replace when a
> clean single driving video exists / operator prefers it (`spec.prefer_lane="replace"`).

## Model + payload (CONFIRMED from Hole AI src/App.tsx)
- **Faceswap prompts (3a/3b) → `bytedance/seedance-2.0/text-to-video`.** It is the ONLY Seedance
  model exposing `reference_images` + `reference_videos` + `reference_audios` — which is exactly
  what the `@video1` / `@image1` / `@image2` prompts reference. Payload defaults in
  `config.json → seedance_payload_defaults.text_to_video_refs` (9:16, 1080p, generate_audio).
  - 3a keep-scene: `reference_videos=[ref reel]`, `reference_images=[identity pic]`.
  - 3b replace-scene: `reference_videos=[ref reel]`, `reference_images=[scene pic, identity pic]`
    (map @image1=scene, @image2=identity in the prompt).
- **Storyboard renders (3c) →** `image-to-video` per scene from each storyboard panel.
- Load prompt files VERBATIM; fill only `@`-refs and marked slots. Ref pics from Stage 0.

## Resolution policy (MANDATORY)
- **Always generate at 720p, never 1080p.** Then upscale with `bytedance/video-upscaler`
  (`WaveSpeedClient.upscale_video`, ~$0.0072/run) to 1080p/2k/4k. Cheaper and higher quality than
  native 1080p Seedance. Config: `seedance_payload_defaults` (720p) + `finish_chain.upscale`.

## Multi-segment (anti-drift)
Use **`bytedance/seedance-2.0/image-to-video-turbo`** — it has a `last_image` field. Chain
**last-frame of segment N → first-frame (`image`) of segment N+1**, or set `last_image` to pin the
handoff. Then stitch (ffmpeg, mirror the Hole AI stitch step). This is native, not a hack.

## Open questions
- The `XXXX` precision + `DESCRIBE CONTEXT` fill examples for the Gemini step.
