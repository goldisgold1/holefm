# MASTER Prompting Guide — production lanes

The creative director's prompting bible across the tools we actually use: **GPT image-edit API**
(ref pics, edits, storyboards, faceswap), **Kling web 3.0** (video-gen,
Multi-Shot, Motion Control, Elements), **Seedance 2.0** (UGC video). Deep per-tool files:
`prompts/KLING_GUIDE.md`, `prompts/SEEDANCE_GUIDE.md`, `prompts/faceswap-refpic.md`, `prompts/gpt-storyboard.md`,
`prompts/GPT_IMAGE_2_5_GUIDE.md`, `prompts/CHARACTER_REFERENCE_ASSET_BUILDER.md`, and
`prompts/CREATIVE_SCENE_COMPILER.md`.
This file is the consolidated lethal layer + copy-paste templates. Never paraphrase the crown-jewel prompts.

---

## 0. Universal laws (apply to EVERY tool)
1. **Anti-AI-gloss is the whole game.** Commit HARD to the amateur-phone look — half-measures read uncanny.
   `amateur smartphone snapshot, harsh direct flash, slight motion blur, tilted framing, mixed white balance,
   low contrast, raw, candid`.
2. **Skin realism IN:** `visible skin pores, natural skin texture, fine lines, slight skin shine, freckles,
   natural color variation, soft 45° sidelight`. **OUT (delete these — they cause wax):** `8k, masterpiece,
   ultra-HD, flawless, porcelain, smooth skin, airbrushed`.
3. **Dialogue = quotation marks** on every tool with audio/lip-sync: `she says, "you have no idea."` →
   triggers lip-sync. Supports accents/languages (say "American accent").
4. **Anchor hands to objects** — never "she moves her hands"; write "her fingers grip the coffee cup." Hands
   are the #1 video tell.
5. **Never contradict the reference image's lighting** (warm window light in the pic → don't write "cool
   fluorescent"; the model reconciles both = broken).
6. **Iterate ONE variable at a time** (Darwinian — see the campaigns engine). Keep video prompts inside
   their tested provider limits. GPT Image prompts may use a longer structured artifact specification;
   do not impose the video encoder's 200-word heuristic on image generation.
7. **Negatives, always:** `avoid jitter, avoid identity drift, avoid warped/extra fingers, avoid morphing,
   no music, no logo, no text on screen, no plastic/waxy/cgi/beauty-filter skin`.
8. **Declare reference ownership.** For identity locks, first frames, outfit/background variants and
   reusable angles, follow `CHARACTER_REFERENCE_ASSET_BUILDER.md`. For original or storyboard-driven
   Seedance/WAN scenes, follow `CREATIVE_SCENE_COMPILER.md`. Neither module rewrites an exact tested
   direct-copy prompt.

## 1. Which tool for which job (web, cheapest-first)
> **ONE ENGINE PER REEL** — a reel is generated end-to-end by a SINGLE tool. Never split one reel across
> Seedance + Kling. (operator, 2026-07-11)
> **STORY / COMPLEX-SCENE REELS → SEEDANCE, ALWAYS (the priority)** — any story-like reel (multi-scene,
> narrative, POV follow-me, walk-and-talk, day-in-life, or any long >15s story) = Seedance, whole thing. Not Kling.
> **DECIDE BY FORMAT, NOT LENGTH** — a static talking head (girl yapping to cam, static captions) → Kling OR
> Seedance talking-head, but NOT prioritized. **Length is NOT a constraint: Kling Motion Control does up to 30s**
> (Kling i2v/Multi-Shot video-gen ~15s/gen). Route by format only.

| Job | Tool | Why |
|---|---|---|
| **Story reel — multi-scene / POV follow-me / walk-and-talk / day-in-life** | **Seedance 2.0 (ALWAYS)** | one engine owns the whole story; keep-scene faceswap direct-copy (reference_video=source reel) or storyboard |
| Ref pic / identity image / faceswap into a frame / outfit swap | **GPT image-edit API** | stateless parallel jobs, `faceswap-refpic.md` |
| Multi-scene storyboard images | **GPT image API** | `gpt-storyboard.md` |
| Original SINGLE-shot talking head / piece-to-camera (native audio) | **Kling web 3.0** i2v OR **Seedance 2.0** | flat-rate sub vs UGC realism |
| 2–6 beat skit ≤15s in one gen | **Kling web Multi-Shot** | `KLING_GUIDE.md` |
| Copy a viral reel's EXACT motion (dance/talking-head) | **Kling web Motion Control** + element | `kling_mc.py` |
| High-volume UGC talking-head with dialogue | **Seedance 2.0** | best UGC realism + 1-pass audio |

---

## 2. GPT image API (`gpt-web-refs.md` documents the optional browser fallback)
Read `GPT_IMAGE_2_5_GUIDE.md` before drafting a new image or carousel prompt. Keep exact tested prompts
verbatim when they apply. The official guidance layer controls new prompts, reference ownership,
one-change edits, and output QA. The operator-selected default is GPT Image 2.5 Sunburst through
WaveSpeed; Flare or another image model requires an explicit job override.

**Consistency mechanics (this is how you keep ONE model across every image):**
- **Named reference sheet:** send her reference image with a stable role/name; then reference that name in
  the prompt — "keep XXXX's exact face and body." The model pattern-matches the supplied image.
- **Reusable identity block** (paste into EVERY prompt): `[MODEL]: strawberry-blonde hair, wispy bangs, [eye
  color], [face shape], slim + busty, [distinguishing marks]`. Keep it identical every time.
- **5 elements every image:** subject · setting · style · **lighting (the mood driver)** · composition (angle+framing).
- To vary: "place the SAME person in [new setting], maintain exact facial identity + realism."
- **REALISM SUFFIX — OPERATOR-VALIDATED (2026-07-10, tested good on the model's faceswap).** Append after the
  faceswap / image-gen prompt:
  ```
  Realistic skin: visible skin pores, natural skin texture, fine lines, slight skin shine (not matte), light
  freckles, natural color variation. Amateur candid smartphone photo, low contrast, raw look. No smooth or
  plastic or waxy or airbrushed or porcelain skin, no beauty filter, no 8k, no flawless, no cgi.
  ```
  This is where wax is beaten at the SOURCE — a clean ref pic keeps every downstream Kling/Seedance video clean.

**Faceswap edit (CROWN JEWEL — `faceswap-refpic.md`, verbatim):**
> Swap the face, hair, body and skin tone of source 1 into source 2, and keep the setting, lighting, facial expression, pose and lighting of source 2. Keep body proportions of 1 the same. keep the image 2's outfit without classic, using identities of image 1, keep  skincolour of image 1, keep image 2's expression@

For Kling first frames, identity-QA this swap first. A separate background edit may follow; it does not
need to match Source 2 one-to-one, but must preserve the accepted subject, Source 2 outfit, expression,
pose, framing and motion-compatible camera relationship. Re-run QA after the background edit. Then run
the separate breast/body-proportion correction and compare it against Scarlett's canonical body refs.
Use `first-frame-background-and-proportion.md` for the exact background prompt, operator correction
prompts, two-error GPT-to-Grok fallback, and locked 2K/9:16 settings.

**Storyboard (CROWN JEWEL — `gpt-storyboard.md`, verbatim):**
> [--GEMINI RESPONSE--] Recreate a Story Board in "X" scenes, with 1 picture by scene. Use the references
> pictures to create the storyboard with the same facial features body shape of this girl. The pictures looks
> amateurish, casual snapshot with smartphone, low contrast and raw look

## 3. Kling web 3.0 (video gen · Multi-Shot · Motion Control · Elements — full guide: `KLING_GUIDE.md`)
- **Order:** Scene → Characters → Action → Camera → Audio & Style.
- **Image-to-video (start frame = our ref pic): MOTION-ONLY** — do NOT re-describe appearance (the image carries
  it). Write camera move + 2–3 action beats + one dialogue line in quotes + negatives.
- **Bind an Element** (built from up to 4 angles) so face + voice persist across shots + across separate gens.
- **Multi-Shot:** up to 6 shots ≤15s total; each shot = framing + subject + motion (+dialogue). In multi-shot
  mode the shot seconds SUM to the total length (the length slider is single-shot only).
- **>15s → segment + chain** (end frame → next start frame) + stitch.

**Kling i2v talking-head template (paste, start frame = ref pic):**
> She looks into the camera and speaks casually, one hand tucking her hair. Soft morning window light, candid,
> amateur smartphone, low contrast. She says, "XXXX_HOOK" (American accent). Camera: fixed, slight handheld.
> avoid jitter, avoid identity drift, no text on screen.

## 4. Seedance 2.0 (UGC video — full craft: `SEEDANCE_GUIDE.md`)
**6 ingredients:** camera identity · subject anchor · location · **action beats with timestamps** · lighting ·
negative cues. **Lead with** `UGC creator, iPhone handheld, harsh midday sun` (instantly biases to real phone
footage + imperfect framing). Dialogue in quotes with timestamps triggers lip-sync. **End every prompt with**
`No music, No logo, no text on screen`. Sweet spot **6–10s** (not 15). `@mention` reference system for identity
lock (`@Image1 as first frame, @Video1 for camera movement`).

**Seedance 2.0 UGC talking-head template (paste):**
> UGC creator, iPhone handheld, harsh midday sun. [MODEL identity block], sitting in the front seat of a car,
> seatbelt on. She looks into the lens, candid, not performative. 0–3s: she says, "XXXX_HOOK". 4–8s: she tucks
> her hair, glances away, small laugh. Handheld shaky energy, medium shot, soft window light. visible skin pores,
> natural texture. No music, No logo, no text on screen. avoid identity drift, avoid warped fingers.

## 5. Realism negative-prompt library (reuse everywhere)
`smooth skin, plastic, waxy, airbrushed, over-smoothed, doll, cgi, 3d render, beauty filter, porcelain, 8k,
masterpiece, flawless, warped hands, extra fingers, morphing, identity drift, jitter, on-screen text, watermark,
logo, subtitles, studio lighting, ring light`

## 6. The lethal loop
Prompt → generate → the realism/anti-gloss layer is enforced in `finish.py` (grade + grain) → identity QC gate
(`identity_qc.py`) → measure what converts → iterate ONE variable (campaigns engine). The prompt is the lever;
the funnel tells you which lever moved the needle.

## Sources
GPT: openai cookbook image-gen prompting guide, contentladder AI-influencer, prompt.hearmemanai, aimeetsgirlboss ·
Seedance: videoai.me UGC prompts, wavespeed prompt-template blog, higgsfield full library, atlabs UGC ·
Kling: see KLING_GUIDE.md sources. Realism: myaiforce, wearview skin-texture.
