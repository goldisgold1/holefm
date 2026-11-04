# Seedance — Faceswap, KEEP original scene ("Motion Control — same background as VIDEO")

**Lane:** Seedance (WaveSpeed API)
**Use when:** Recreating a reel 1:1 — her motion, her camera, her environment — only the identity becomes our model.
**Inputs:** `@image1` = identity reference pic (from Stage 0) · `@video1` = scraped reference reel

> **AUDIO RULE (operator, 2026-07-11) — ALWAYS RETAIN THE ORIGINAL AUDIO.** The hook IS the reel. Set
> `generate_audio: true` AND keep the source video's audio track (mux `@video1`'s audio onto the output).
> NEVER ship a story recreation silent or with invented audio. (`generate_audio:false` = the bug.)

---

## PROMPT (verbatim)

@image1 is the exact identity reference for the new subject. Replace the original person in @video1 with the person from @image1.

Use @video1 as the complete motion and scene reference.

Preserve the original video completely:

* keep the exact same camera movement, camera angle, lens perspective, framing, zoom, stabilization, and composition
* keep the exact same body movements, gestures, timing, speed, posture changes, facial expressions, and interaction with the environment
* keep the same motion trajectory and choreography from the original subject
* preserve every shot, cut, transition, and scene timing exactly as the original video

Only change the identity of the person:

* replace the entire subject identity with @image1, including face, facial structure, hairstyle, and physical characteristics
* make the replacement look natural and realistic
* maintain the original person's movements exactly, as if the person from @image1 was the one filmed originally

Facial identity preservation:

* use @image1 as the only facial identity reference
* fully replace the original person's face with the face from @image1
* preserve the exact facial structure, bone structure, face shape, eyes, nose, lips, jawline, and unique facial characteristics from @image1
* maintain the same person identity in every frame

Identity separation:

* do not blend the original face with the reference face
* remove all facial features from the original subject
* do not keep any resemblance, structure, or characteristics from the original person
* the final subject must look like the person from @image1, not a mixture of both people

Temporal consistency:

* keep the same identity throughout all shots and cuts
* maintain facial likeness during head turns, profile views, fast motion, and changing expressions
* prevent identity drift during the entire video

Visual preservation:

* keep the original background, lighting, shadows, colors, atmosphere, and environment from @video1
* do not redesign or reinterpret the scene

Important:

* do not create new movements
* do not change the camera
* do not modify the scene
* do not add cinematic effects
* do not alter the timing
* do not create new shots

The final result should look like the original video was filmed with the person from @image1 from the beginning, with identical motion, camera work, editing, and environment.

Caption/text-overlay rule:

* do not reproduce captions, text overlays, emojis, subtitles, logos, or watermarks from either reference
* reconstruct the affected background cleanly and add no new text
