# Seedance 2.0 Prompting Guide (incorporated best practices)

Distilled from ByteDance/Dreamina official + community guides (see sources at bottom). Apply these
when writing or modifying ANY Seedance prompt (keep / replace / storyboard). Our crown-jewel
prompts already encode the identity-lock rules; this adds the motion/camera/lighting craft.

## The 6-step formula (text-to-video / storyboard body)
`[Subject] → [Action] → [Environment] → [Camera] → [Style] → [Constraints]`
1. **Subject** — concrete visual features ("young woman, blonde bangs, white top").
2. **Action** — ONE clear movement, quantified ("slowly turns, breeze lifts hair"). One action per shot.
3. **Environment** — place + LIGHTING + atmosphere ("car cabin at golden hour, soft window light").
4. **Camera** — ONE primary move only (see list). Compound moves = chaos.
5. **Style** — visual reference ("amateur smartphone snapshot, low contrast, raw" ← our house style).
6. **Constraints** — negatives (see below).

**Word count: 60–100 words.** Longer degrades quality. One variable changed per iteration.

## 8 camera movements (use exact film terms — model understands them natively)
`push-in` · `pull-out` · `pan` · `tracking` · `orbit` · `aerial` · `handheld` · `fixed`
Golden rule: **one camera move per shot.** Pacing words only ("slow, smooth, gentle, stable") —
never technical specs ("24fps", "f/2.8", "fast").

## Lighting = highest-impact single element
If you add one thing to improve quality, add lighting: `golden hour · rim light · natural light ·
neon · backlit · overcast · soft window light`. One good lighting line beats five adjectives.

## Multimodal / @ reference rules
- **Sweet spot 6–7 total references.** 8–9 confuses the model; 10–12 drops quality. Keep it lean.
- Max 9 images (<30MB), 3 videos (2–15s), 3 audios (<15s). Order matters (@image_1, @image_2…).
- image-to-video / with references → emphasize MOTION + "preserve composition and colors."
- Note: some Seedance UIs block *real identifiable* faces; our subjects are synthetic model identities
  (our prompts already state "consented/synthetic model, not a real person").

## Negatives / pitfalls (append to Constraints)
Always: `avoid jitter`. Character videos: `avoid bent limbs`, `avoid identity drift`.
Longer clips: `avoid temporal flicker`. 
**Never use as keywords:** "fast" (chaos), "epic/amazing/beautiful" (vague), "lots of movement" (jitter).

## Pre-send checklist
- [ ] one action per shot · [ ] one camera move · [ ] a lighting line present
- [ ] 60–100 words · [ ] ≤7 references · [ ] negatives appended · [ ] no banned keywords

## How this maps to our lanes
- **keep / replace faceswap** (video-driven): the identity-lock prompt already governs identity;
  keep the *added* text minimal — mostly "preserve composition and colors" + lighting + `avoid
  identity drift`. Don't over-prompt; the driving video carries motion + camera.
- **storyboard** (images-only): the Gemini-JSON body IS the 6-step content — when editing it, enforce
  one-action/one-camera per beat and a lighting line per scene; keep total ≤100 words per shot.

## Sources
- ByteDance/Dreamina official guide (ModelArk / BytePlus)
- "Official Prompt Guide In-depth: 6-Step Formula + 8 Camera Movements + Pitfall Checklist" (apiyi)
- Seedance community prompt guides + awesome-seedance-2-prompts (character-consistency tips)
