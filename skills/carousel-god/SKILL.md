---
name: carousel-god
description: >-
  Anti-Slop Pose-Only & Real-Plate Background-Swap Carousel Skill (v1.0 — Dec 9 2026, R-CAROUSEL-BG-SWAP).
  Multi-model (M1 Scarlett, M2 Vivian, M3+). NEVER generates carousels from scratch. Copies ONLY proven
  real-market poses, framing, expressions, outfits, and lighting physics via 2-Stage Craft (Stage 3A
  nano_banana_3 / gpt_image_2_6 + Human Scene-Aware Continuity -> Stage 3B seedream_v5_pro is_inpaint:true
  bust/silhouette lock), then runs Stage 3C Real-Plate Background Swap (using locked Model Home Base worlds
  or real unedited location plates + Slide 1 World-Anchor chaining + unified relighting & contact shadows)
  and cold 3-Way Visual QA so every carousel is 100% original with zero faceswap tells and zero AI slop.
---

# Carousel God Skill (`v1.0` — Pose-Only Original Recreation, `R-CAROUSEL-BG-SWAP`)

> **RULE #0 (HARD PERMANENT BAN — Vincent Dec 9 2026):**
> **NEVER generate a carousel from scratch** — text-invented carousels scream AI slop.
> **100% of carousels MUST start from a proven real-market carousel** (copying ONLY its proven poses, camera angle, framing, expressions, outfits, and lighting class), and then replace the competitor's background with **our model's own real-world location plate or locked Home Base world** so zero faceswap tells remain.

---

## 1. Multi-Model Canonical Assets
Always load the active model's canonical refs (NEVER mix `M1` Scarlett and `M2` Vivian!):
- **`M1` (Scarlett Rose — `BC-01`):** `/var/lib/story-images/refs/` (`face_close.jpg`, `identity.jpg`, `body_sheet.png`) + `M1` Home Base Car (`BG-02`) & Home Base Bedroom (`BG-03`).
- **`M2` (Vivian — `BC-02`):** `/var/lib/story-images/refs/M2/` (`face_close.jpg`, `identity.jpg`, `body_sheet.png`) + `M2` Home Base Car (`vivian_home_car.jpg`) & Home Base Bedroom (`vivian_home_bedroom.jpg`) + pre-staged SoCal plates in `/data/OpenBot/Shared/carousel-bg-plates/M2/`.
- **Higgsfield-only for carousels:** `nano_banana_3`, `gpt_image_2_6`, and `seedream_v5_pro` (`is_inpaint: true`). **NEVER** use `seedream_5_5`, **NEVER** `soul_2`, **NEVER** WaveSpeed unless Higgsfield is explicitly down.

---

## 2. Mandatory 3-Stage Anti-Slop Pipeline

### Step 0 — Whole-Carousel Scene Map (`source_analysis.md`)
1. Visually inspect **ALL real source slides (`1..N`)** via `read_file` BEFORE generating Slide 1.
2. Group slides into **Same-Scene Groups** vs **Pattern Breaks** (new location, outfit, or time-of-day) and record exact lighting physics (overhead garage fluorescent, direct night iPhone flash, harsh outdoor sun + water bounce, soft dim bedroom light) in `source_analysis.md`.
3. Upload every actual source slide (`slide_01..0N.jpg`) to Higgsfield via `media_upload` → `curl PUT` → `media_confirm`.

---

### Stage 3A — Direct Pose & Outfit Copy (`nano_banana_3`, `2k`, `thinking_level: "high"`)
- **Slide 1 (World Anchor):** Pass `medias = [source_slide_01, model_face_close, model_identity]` (omit `face_close` ONLY on pure back-view slides so the model never rotates her face forward).
  - Start every prompt with an explicit numbered reference legend (`Image 1 = exact source slide to copy pose/framing/outfit/expression; Image 2 = canonical face lock; Image 3 = canonical identity & curvy proportions lock`).
  - Keep **100% of the source slide's pose, camera angle, framing, outfit, lighting, and expression**. Swap ONLY the subject into the active model.
  - **Skin & Trait Lock:** Explicit full-body uniform skin match across face, neck, chest, arms, back, and legs (kills `PIC_SKIN` bronzed-body drift). For Vivian (`M2`): horizontally long almond dark-brown eyes + upper tightline (**NEVER write `"sleepy"`**, NEVER startled bug-eyes), flat passive brows, rose-pink lips, bare fair creamy-olive skin with real micro-pores, sleek bone-straight jet-black center-part hair (**ZERO bangs, ZERO blonde/brown leak**).
  - **ZERO text, stickers, watermarks, or app UI on any slide.**
- **Slides `2..N` (Human Scene-Aware Continuity):**
  - Same scene as Slide 1 → pass `[source_slide_0N, generated_slide_01 (World Anchor), model_face_close, model_identity]`.
  - Pattern break → drop Slide 1 anchor, pass `[source_slide_0N, model_face_close, model_identity]`, and make that slide the new mini-anchor.
- **NSFW Fallback:** If `nano_banana_3` returns `status: nsfw` on swimwear/bodysuit slides, DO NOT change the outfit or pose — immediately switch THAT slide to `gpt_image_2_6` or `seedream_v5_pro` with clean editorial swimwear wording.

---

### Stage 3B — Mandatory Bust & Silhouette Lock (`seedream_v5_pro`, `is_inpaint: true`, `count: 1`, `2k`)
- Run `seedream_v5_pro` (`is_inpaint: true`, `count: 1`, `resolution: "2k"`) on **EVERY front-facing / upper-body slide** to lock the active model's exact curvy silhouette to her canonical `identity` / `body_sheet` proportions and add raw smartphone skin/fabric micro-texture.
- Skip Stage 3B ONLY on pure back-view slides with no front chest visible. **NEVER** use `seedream_5_5`.

---

### Stage 3C — Anti-Slop Real-Plate Background Swap (`R-CAROUSEL-BG-SWAP` — Eliminates Faceswap Tells!)
> **WHY THIS WORKS:** Normal text-prompted background swaps create plastic HGTV rooms and "sticker-on-wallpaper" cutout lighting. Using **Real Unedited Location Plates + Unified Relighting + World-Anchor Chaining** makes every carousel 100% original to our model's real-world city with ZERO competitor background tells and ZERO AI slop.

1. **Choose Real Unedited Background Plates ONLY (ZERO Text-Invented Rooms!):**
   - **Indoor / Bedroom / Couch carousels** → Model's locked **Home Base Bedroom (`BG-03`)** (ignore the clothing/pose in the Home Base ref; take ONLY the room walls, bed/pillows, blinds, and dim bedroom light).
   - **Car Interior carousels** → Model's locked **Home Base LHD Car (`BG-02`)** (relit to match day vs night flash).
   - **Outdoor / Pool / Beach / Garage / Public carousels** → Real zero-people, zero-watermark camera photographs (Wikimedia/Pinterest real EXIF photos) OR fallback empty raw candid `gpt_image_2_6` 24mm iPhone plates (`"Empty candid raw unedited iPhone 15 24mm rear-camera photo with NO people in frame..."`). **ALWAYS inspect every plate via `read_file` BEFORE compositing.**
   - Pre-staged `M2` SoCal plates on Bot VPS: `/data/OpenBot/Shared/carousel-bg-plates/M2/`.
2. **Slide 1 (New Original World Anchor — `nano_banana_3`, `2k`, `thinking_level: "high"`):**
   - Pass `medias = [Stage-3B Model Slide 1, Real Background Plate, Model Face Close-Up]` (omit `Face Close-Up` on pure back-view slides).
   - **Notice:** The competitor's photo is **NOT** in this pass — `Image 1` is ALREADY our Stage-3B-approved model slide!
   - **Mandatory Prompt Clauses:**
     - Keep 100% of `Image 1`'s pose, expression, camera angle, framing, outfit, hair, jewelry, and Stage 3B curvy silhouette.
     - **Explicitly name & forbid** every recognizable competitor background element from `Image 1` (e.g. old parked car, old plushies/sofa, old pool railing/seagulls, old car visor/stickers).
     - **Unified Lighting & Contact Shadows:** Re-render ambient light spill on skin/hair edges, natural flyaway hair strands against the new plate, realistic physical contact shadows cast by her body onto the new surface (bedding, leather seat, concrete coping, sand, water reflection), deep 24mm iPhone focus (zero fake DSLR bokeh), and unified authentic smartphone sensor grain across subject + environment.
3. **Slides `2..N` (World-Anchor Chaining — Zero Background Teleportation):**
   - Inspect Slide 1 via `read_file` FIRST!
   - Once Slide 1 passes, generate Slides `2..N` passing `medias = [Stage-3B Model Slide N, New Slide 1 World Anchor, Real Background Plate, Model Face Close-Up]`.
   - **Pose-Clone Guardrail:** If a chained slide has a similar pose to Slide 1 and accidentally clones Slide 1's exact framing/arm position, immediately regenerate THAT slide directly against `[Stage-3B Model Slide N, Real Background Plate, Model Face Close-Up]` (dropping the Slide 1 anchor while describing the exact same environment).
   - **NSFW Fallback:** If `nano_banana_3` rejects a swimwear/bodysuit BG-swap slide, switch THAT slide to `gpt_image_2_6` or `seedream_v5_pro` (never change pose or outfit).

---

## 3. Mandatory Cold 3-Way Visual QA (`read_file`)
Before uploading or approving ANY carousel:
1. Build a **3-column QA contact sheet** (`Competitor Source | Stage 1 Faceswap | FINAL Original BG`) for EVERY slide (`1..N`) and inspect via `read_file`.
2. **Hard Reject & Fix if ANY of these appear:**
   - Any leftover competitor prop, vehicle, plushie, skyline, or pool railing;
   - Cutout rim, green-screen glow, or lighting mismatch between subject and plate;
   - Background teleporting/morphing between same-scene slides;
   - Collapsed bust, bronzed-body skin drift, wrong hair color/bangs, sleepy/bug eyes, or waxy AI gloss;
   - Any text, sticker, UI, or watermark on any slide.

---

## 4. Packaging & Post Gates (`R-CAROUSEL-POST-GATE` & `R-MEDIA-BOTH`)
- Upload `slide_01..0N.jpg` (`chmod 0644`), `source_analysis.md` (with Scene Map + Background Plate log), and `manifest.json` (`gen_id`s, `model_used`, `bg_plate`, byte sizes, SHA-256) to `/var/lib/dot-bridge/artifacts/<job_id>/` (`0755`).
- Plain-text US English post caption `<= 125` chars (adapt competitor-specific words like `"blonde"` → `"pool day ✨"` for Latina models).
- Every finished carousel MUST have `needs_media_both: true` so it passes Analyst audit + media tool `output/both` repurposing before posting (`R-MEDIA-BOTH`). Account-less premade models register in `state/premade_carousels.json` (`account: ""`, `premade: true`, `bg_swapped: true`, float Unix `updated_at`) — never post without an assigned account.
