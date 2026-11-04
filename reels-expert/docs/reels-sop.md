# Reels Expert — Master SOP (living document)

> Captured from operator interviews, 2026-07-06. ❓ marks unconfirmed/missing knowledge.
> Historical interview snapshot. Current authority is project `AGENTS.md`, project `SOP.md`,
> `workflow-authority.md`, and the live OFM document with explicit operator overrides.
> Historical routing, costs and automatic-selection examples below do not authorize execution.

> Current operating model (owner 2026-10-20): see project `SOP.md` "Operating model and roles" - Dot posts approved
> Reels from the server, What to do on Next steps is the single to-do, videos go through the owner-confirmed Storage
> list after analysis, and qualification is 6 Reels / 30% organic USR / read 48 h after the last Reel.

---

## 0. The business

AI OnlyFans (Fanvue) — virtual model sells PPV. Traffic: IG Reels, FB content, X + Threads engagement.
Core content play: **recreating proven viral reels** with our model's identity.

---

## 1. Proven formats → engine routing

> **CURRENT ROUTING OVERRIDE (2026-09-19):** The rules below are historical production notes, not the
> current routing authority. Use `core/production_router.py` and
> `references/production-method-router.md`. SCAIL-2 for dancing and the carousel lane are confirmed.
> WAN is confirmed for cheaper 1:1 character/outfit copies and Seedance for complex stories,
> complicated blocking, or multiple characters. For overlapping capabilities, Codex recommends the
> engine and method per Reel, a saved queue choice wins, and the operator approves the exact immutable
> plan before generation.

> **RULE 0 — ONE ENGINE PER REEL.** A single reel is generated end-to-end by ONE tool. NEVER split one reel
> across Seedance + Kling (or any mix). "We only use 1 model at a time." (operator, 2026-07-11)
> **RULE 1 — STORY / COMPLEX-SCENE REELS = SEEDANCE, ALWAYS (the PRIORITY format).** Any story-like reel —
> multi-scene, narrative, complex/changing scenes, POV "come with me" / follow-me / walk-and-talk / day-in-life,
> AND any long reel (>15s) that tells a story — is **Seedance, always**. Not Kling. (operator, 2026-07-11)
> **RULE 2 — DECIDE BY FORMAT, NOT LENGTH.** A **static talking head** (girl talking/yapping straight to camera,
> STATIC captions, stationary) is a talking head → Kling OR Seedance talking-head — but we do **NOT prioritize**
> this format. **Length is NOT a constraint and never picks the engine: Kling Motion Control does up to 30s**
> (Kling i2v/Multi-Shot video-gen ~15s/gen). Route by FORMAT only. (operator, 2026-07-11)
> **RULE 3 — WATCH BEFORE YOU RECREATE.** Before planning ANY recreation, run **`python core/watch.py <video>`** —
> Gemini watches the whole clip and returns a second-by-second shot list, the exact transcribed hook, the risky
> beats (hands / close-ups / rotations that morph), and how many FACE ANGLES the ref sheet needs. Never plan a
> recreation off a few frames. (operator, 2026-07-11)
> **RULE 4 — REF-PIC FACTORY, IN ORDER:** GPT-web faceswap → identity QC → **Grok breast-enhance** → QC →
> **multi-angle sheet (front + left + right profile)** → lock. Never skip the Grok enhance or the side angles for a
> story reel. Then Seedance keep-scene faceswap with generate_audio=true + the original audio retained. (operator, 2026-07-11)

| # | Format | Engine(s) | Notes |
|---|--------|-----------|-------|
| 1 | **Talking head** (TOP format: talking head in car) | Kling Motion Control 3.0 (mostly) / AIO Motion Control / Seedance | Element flow via Hole AI legacy automation |
| 2 | **Dancing** | Kling Motion Control | Driving video = scraped dance reel |
| 3 | **Girl + captions/hook** | Kling web (non-MC) | We write prompt → Playwright types it into Kling web. ❓ TODO: real example prompt + who burns caption text on |
| 4 | **Virals / skits** | Seedance | Simple: faceswap prompts. Max control: storyboard method |
| 5 | **Carousels** (NEW feature) | GPT web or API — our choice | ❓ flow to be designed |
| 6 | **Story reel** (multi-scene / POV "come with me" / follow-me / walk-and-talk / day-in-life) | **Seedance — ALWAYS (one engine, whole reel)** | Direct-copy = keep-scene faceswap (`reference_video` = source reel → carries walk/POV-hand/camera; `reference_image` = her ref). Segment >~10s + stitch. Max control = storyboard method. NEVER Kling. |

---

## 2. Stage 0 — Reference picture factory

**Every reel needs a reference picture first.** Paths:

| Engine | Used for | Access |
|--------|----------|--------|
| **GPT Image 2.5 Sunburst** | Create/edit ref pics and storyboards | **Kie API, parallel and stateless** |
| **Premade avatar library** | Established talking-head avatars — pick + restyle | Local files. ❓ location on disk, count, what defines one avatar |
| **Wan 2.7 Image Edit Pro** | Outfit changes / slightly-revealing outfits | WaveSpeed API |
| **Grok Image Edit** | Breast enhancement ONLY | WaveSpeed API |
| Nano Banana 2/pro | UNUSED / outdated | WaveSpeed API |

Typical top-format path: GPT-prompt a new pic **or** premade avatar → Wan 2.7 outfit swap.

### Stage 0 Identity QC gate (MANDATORY — hard stop)
Every generated reference picture MUST pass identity QC before it becomes `@image1`:
- Compare the new pic against her **identity set** (`config.assets.model_identity_set` — a
  collection of her canonical images = ground truth).
- **Two layers:** (1) face-embedding similarity score ≥ `identity_qc.match_threshold` (objective
  hard gate); (2) Codex vision sanity check (face structure/features match, no drift/deformity).
- Fail → reject + regenerate/re-prompt, loop up to `max_regen_attempts`.
- Stuck → escalate to human (don't ship an off-model pic, don't burn attempts forever).
- Applies to ALL Stage 0 paths: GPT web, Wan outfit edit, Grok enhance, premade-avatar restyle.
  (An outfit/enhance edit can still drift the face — QC after every edit, not just at creation.)

---

## 3. Lanes — browser vs API

| Lane | Access | Throughput |
|------|--------|-----------|
| Kling Motion Control 3.0 | **Web UI via browser automation** (Hole AI already automates: login recovery, element create/select, 1080p verify, generate-once guard, download recovery) | Serial queue |
| Kling 3.0 (non-MC) | **Web UI via Playwright** — write prompt into the box | Serial queue |
| GPT images / storyboards | **Logged-in ChatGPT browser session** | Serial queue |
| AIO Motion Control | aio.fm studio (`aio-mc-3-0`) | ❓ browser or API |
| Seedance | WaveSpeed API | **Parallel** — the volume lane |
| Wan 2.7 / Grok / Nano Banana image edits | WaveSpeed API | Parallel |

**Design consequence:** browser lanes = serial quality queue (drain overnight); API lanes = parallel volume. Weekly mix is a ratio between the two.

---

## 4. Kling Motion Control flow (formats 1–2)

1. Get/prepare identity reference pic (Stage 0).
2. **Elements are REUSABLE per avatar** — the Hole AI legacy automation creates/selects the avatar's element. ❓ confirm: automation selects existing element per avatar rather than creating fresh per reel
3. Driving video = the scraped reference reel. ❓ prep rules (trim/crop/length limits) not yet captured
4. Generate via Kling web (automated), 1080p, download.

❓ Voice/lip-sync: does MC carry lip movement from driving video acceptably? Where does audio come from (original reel audio / TTS / muted+captions)?

---

## 5. Seedance flows (format 4 + any recreation)

### 5a. Simple faceswap recreation — "keep scene"
Reference reel + identity pic → [prompts/seedance-faceswap-keep-scene.md](prompts/seedance-faceswap-keep-scene.md)
→ 1:1 recreation, only identity swapped.

### 5b. Faceswap + scene transplant — "replace scene"
Reference reel (motion only) + scene pic + identity pic → [prompts/seedance-faceswap-replace-scene.md](prompts/seedance-faceswap-replace-scene.md)
→ her motion, our world (bedroom reel becomes car reel).

### 5c. Storyboard method (skits / max control) — the three-model relay
1. **Gemini (eyes):** describe the reel — [prompts/gemini-describe.md](prompts/gemini-describe.md) (Variant B for edited videos; scene count = shot count).
2. **GPT (hands):** Gemini response + model ref pics → storyboard, 1 image/scene, amateur-smartphone aesthetic — [prompts/gpt-storyboard.md](prompts/gpt-storyboard.md).
3. **Seedance (renderer):** storyboard images + the modified Gemini analysis as the prompt. Operator: "I only use that prompt."

---

## 5d. Two recreation modes
- **Direct Copy** (`mode=direct_copy`, default) — video-driven 1:1 faceswap (Seedance keep/replace).
  Preserves motion/camera/timing exactly, swaps identity only. **Long reels auto-segment**:
  40s → ~3 clips of ~13s (config `modes.direct_copy.max_clip_seconds`=15) → faceswap each → stitch.
  Cost scales per segment (~$2.30/clip): 40s ≈ $7, 63s ≈ $11.50.
- **Creative** (`mode=creative`) — storyboard method (images-only): adopt the format, recreate
  creatively, not frame-exact. For skits / max control / new scenes.

## 6. Routing rubric (draft — to be refined)

- Exact motion IS the content (dance, transition, choreography) → **Kling MC**
- Talking head → **Kling MC / AIO MC** mostly; Seedance sometimes. ❓ the tell that flips the decision (cost? driving-video availability? quality ceiling?)
- 1:1 recreation, keep her world → **Seedance 5a**
- Keep motion, move to our set → **Seedance 5b**
- Multi-scene skit / max control → **Seedance 5c storyboard**
- Simple girl-clip + caption hook → **Kling web prompt**

---

## 7. Open questions

**RESOLVED (found in Hole AI source, 2026-07-06):**
- ✅ Seedance model paths — see §9. Faceswap prompts use `bytedance/seedance-2.0/text-to-video`
  (only model with `reference_videos`/`reference_images`); chaining uses `image-to-video-turbo`
  (`last_image` field). All WaveSpeed model slugs confirmed from `src/App.tsx`.
- ✅ Outlier signal — **platform is Instagram.** Primary signal = reel PLAYS (shown on the IG
  reels grid + reel page; must be captured on run 1 — ig-downloader pulls media, not plays).
  Robust fallback = LIKES (always visible; run outlier math on likes if plays are flaky).
  TikTok `addTikTokItem` is kept only as a code reference for the scrape shape, not the target.

**Still owed (need operator voice-dump):**
1. `XXXX` precision-slot + `DESCRIBE CONTEXT` — real filled examples for the Gemini prompts.
2. Girl+captions: real Kling prompt example + caption burning tool (CapCut? ffmpeg? IG native?).
3. Voice/talking heads: audio source + MC lip fidelity.
4. Avatar library: confirm `Desktop/AI OFM/Final Avatares` is right, count, definition of an avatar.
5. Talking-head routing tell (MC vs Seedance).
6. Carousel dream flow + current manual pain.
7. QC: reject list, retry limits, cost per attempt per engine.
8. Post-gen chain: upscale? → stitch → audio → repurposer settings → export specs per platform.

## 9. Confirmed model catalog (from Hole AI src/App.tsx)

**Seedance (video, WaveSpeed):**
- `bytedance/seedance-2.0/text-to-video` — has `reference_images/videos/audios` → **faceswap lane**
- `bytedance/seedance-2.0/image-to-video` — storyboard-panel → clip
- `bytedance/seedance-2.0/image-to-video-turbo` — has `last_image` → **anti-drift chaining**
- `bytedance/seedance-2.0-fast/image-to-video` — cheap/fast variant

**Image providers:**
- Wan 2.7 outfit/reveal: `alibaba/wan-2.7/image-edit-pro`
- Grok (breast enhance ONLY): `x-ai/grok-imagine-image-quality/edit`
- Nano Banana (unused): `google/nano-banana-pro/edit`
- GPT image edit default: `gpt-image-2-5-sunburst-image-to-image` through Kie
- GPT text-to-image default: `gpt-image-2-5-sunburst-text-to-image` through Kie
- GPT Image defaults: `resolution=2K`, `background=opaque`
- GPT Image output ratios: 9:16 for Reel assets; 3:4 for carousel slides; 16:9 for storyboard sheets

**Gemini:** `gemini-3.1-pro-preview` · storyboard aspect `16:9`, 8 frames sampled.

---

## 8. Existing infrastructure map (what the system will reuse)

| Capability | Where it lives |
|------------|----------------|
| Gemini reel analysis (rich JSON spec) | Hole AI `main.js` → `callGeminiForSeedanceAi` |
| WaveSpeed generic prediction runner | Hole AI `main.js` → `runWaveSpeedPredictionMain` |
| Kling MC browser automation + elements | Hole AI `main.js` (legacy AI automation) |
| AIO MC | Hole AI (`aio-mc-3-0`, studio playground URL) |
| Serverless ComfyUI/Kling worker | `Hole AI/runpod-comfy-kling-worker/` |
| Content repurposer (hash-bust, EXIF strip, mirror) | Hole AI in-app |
| IG scraping | Hole AI IG Cloner / LocalScraper / gallery-dl |
| X/Threads engagement | `HoleAI-AdsPower-Extensions/` |
| Avatar/content assets | `Desktop/AI OFM/` |
