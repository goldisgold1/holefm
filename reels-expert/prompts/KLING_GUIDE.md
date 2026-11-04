# Kling Video 3.0 — prompt + generation guide (the Kling web video-gen lane)

Kling **Video 3.0** (native audio · improved element consistency · multi-shot). This is the web
**video-generation** lane (`kling.ai/app` → Video Generation), distinct from **Kling Motion Control**
(copies a driving reel's motion) and **Seedance** (API faceswap/storyboard). Use this lane to create
ORIGINAL content from a start image — a talking head or a multi-shot skit — not to copy a driving video.

## When to pick this lane (creative director rubric)
- Original talking head / piece-to-camera from a single ref pic → **image-to-video, single shot**.
- A short skit / story that needs 2–6 beats in ≤15s → **Multi-Shot**.
- Exact motion of a specific viral reel must be copied → NOT here; use **Kling MC**.
- 1:1 faceswap of a driving video, or images-only storyboard → **Seedance**.

## Prompt structure (in this order)
**Scene → Characters → Action → Camera → Audio & Style.** Ground the environment first.
- **Image-to-video (we have a start frame = our ref pic): MOTION-ONLY.** Do NOT re-describe her face/hair/
  body — the start image carries appearance. Write: camera move + 2–3 action beats (rough timing) + one
  dialogue line in quotes + negatives.
- **Dialogue = quotation marks:** `She says, "you have no idea how my day went."` Supports languages,
  dialects, accents. Turn **Native Audio** ON.
- **Anchor hands to objects** — never "she moves her hands"; write "her fingers grip the coffee cup."
- **Never contradict the start image's lighting** (warm window light in the image → don't write "cool
  fluorescent"; the model reconciles both and it looks wrong).
- **House style still applies** (put in Style): "amateur smartphone snapshot, low contrast, raw, candid."
- **Negatives:** avoid jitter · avoid identity drift · avoid warped/extra fingers · avoid morphing.

## Elements (consistency)
"Bind elements to enhance consistency" = a reusable Kling **element** built from multiple angles of the
model — SAME element system as Kling MC (`createFreshKlingFacialElement`). Bind it so the same face +
outfit persists across shots. Define the subject once at the top; keep it consistent across shots.

## Multi-Shot (the 15s storyboard)
- Up to **6 shots** in one generation; total length **≤ 15s**.
- **Custom Multi-Shot:** each shot = its own `{description, seconds}`. Describe each shot's *framing +
  subject + motion (+ dialogue)*, labeled as a sequence. The shots' seconds must **sum to the target
  length** (that's how you set total length in multi-shot mode — the length slider is only for single-shot).
- Keep continuity across shots (same element, consistent lighting, logical progression).

## Length / resolution / outputs
- **3–15s** per generation (single shot: slider; multi-shot: sum of shots).
- **> 15s → stitch:** generate ≤15s segments, chain them (each segment's **end frame** = the next
  segment's **start frame** for continuity), then stitch in the finish chain. Same idea as Seedance
  i2v-turbo `last_image` chaining.
- **Resolution:** 720p · 1080p (VIP) · 4K (VIP). **Outputs:** 1–4. Rough cost: ~120 credits @ 1080p/10s/1.
- Add an **end frame (optional)** to control the ending / enable clean chaining.

## Worked example (from the Kling UI)
Text-to-video (has appearance — for a fresh gen without a start image):
> "A young woman with strawberry-blonde hair and wispy bangs sits in the front seat of a car, seatbelt
> on, soft morning window light. She looks into the camera and speaks casually, one hand tucking her
> hair. Candid."

Same beat as **image-to-video** (start frame = our ref pic — drop appearance, keep motion + audio):
> "She looks into the camera and speaks casually, one hand tucking her hair. Soft morning window light,
> candid, amateur smartphone. She says, \"XXXX_HOOK\". Camera: fixed, slight handheld. avoid jitter,
> avoid identity drift."

`XXXX_HOOK` = the caption/spoken hook (fill per reel).

## Sources
fal.ai Kling 3.0 prompting guide · klingaio.com Kling 3.0 prompt guide · kling.ai/blog prompt guide ·
atlabs.ai Kling 3.0 guide · videoai.me image-to-video templates. Kling web multi-shot automation already
exists in Hole AI main.js (`waitForKlingMultiShotRows`, multi-shot row select/confirm).
