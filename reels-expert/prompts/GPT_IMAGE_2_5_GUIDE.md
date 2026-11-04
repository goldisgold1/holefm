# GPT Image 2.5 Prompting for Reels Expert

Upgrade of `prompts/GPT_IMAGE_2_5_GUIDE.md` (VPS, source checked 2026-09-19). Covers GPT Image 2.5
Sunburst and Flare for identity assets, first frames, person replacement, outfit/background edits,
carousels and storyboards. Sibling guide: `NANO_BANANA_2_1_GUIDE.md`. Sources: `SOURCES.md`.
Researched 2026-10-20.

**Precedence.** Operator-locked prompts stay verbatim when their inputs match: the crown-jewel swap
(`faceswap-refpic.md`), the background and body-proportion stages (`first-frame-background-and-proportion.md`),
the storyboard prompt and the realism suffix (`MASTER_PROMPTING.md`). This guide governs new prompts and
explains how to diagnose and fix those lanes.

**Labels.** [DOC] = documented by OpenAI for GPT Image 2.5. [DOC-OLD] = documented for gpt-image-1 / 1.5 /
2 only. [PROVIDER] = WaveSpeed/fal model page. [COMMUNITY] = third-party. [INFERRED] = our reasoning.

**Fix to the old guide:** it said the default route was Kie (`gpt-image-2-5-sunburst-image-to-image`)
and that the schema has no `quality` field. `MASTER_PROMPTING.md` and this task say hole.fm/WaveSpeed
(`openai/gpt-image-2.5-sunburst/edit`), whose schema **does** expose `quality`. Read the live schema
of whatever hole.fm routes to and follow it; the table below is the WaveSpeed schema.

---

## 1. What the models are

- **Released 2026-09-08** (snapshot `gpt-image-2.5-sunburst-2026-09-08`). [DOC]
- **Sunburst** = base model, optimised for quality and editing precision; "tighter control across
  edits", longer generation. **Flare** = small model, optimised for speed, quality "comparable to GPT
  Image 2" per the prompting guide (the launch copy says higher). Same token rate card for both. [DOC]
- The variant and the quality setting are **separate choices**: Sunburst is not "Flare at high". [DOC via Grida]
- **Claimed improvements over GPT Image 2:** better lighting and texture, better preservation of subjects
  from reference photos, targeted edits that keep the surrounding composition, more consistent carryover
  across successive revisions. [DOC via launch post summaries]
- **Good at:** instruction-following edits, multi-reference compositing (person + garments + scene),
  exact text, photoreal texture when asked for a "real photograph". [DOC]
- **Weak spots (OpenAI's own list):** consistency of recurring characters across separate generations,
  precise composition control, small/dense text at lower quality, drift after repeated edits;
  pixel-exact preservation needs compositing outside the model. [DOC]
- **Face swap / person replacement is not covered** anywhere in OpenAI's guides. Closest documented
  patterns: clothing swap that locks the person, and inserting a person from one photo into another
  scene. [DOC]
- **Our choice:** Sunburst is the operator default for identity work. Flare only as an explicit per-job
  speed/cost override (unchanged policy). OpenAI's own rollout advice: measure cost per *accepted*
  image, don't assume the faster model is cheaper. [DOC]

## 2. Endpoints and parameters (hole.fm app MCP, WaveSpeed backend)

| | `openai/gpt-image-2.5-sunburst/edit` (Flare: `-flare/edit`) | `.../text-to-image` |
|---|---|---|
| `prompt` | required | required |
| `images` | required, up to **16** | n/a |
| `aspect_ratio` | 1:1, 3:2, 2:3, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 2:1, 1:2, 3:1, 1:3, 9:21; default = **from the first input image** | same list; default 1:1 |
| `resolution` | `1k` (default), `2k`, `4k` | same |
| `quality` | `low`, `medium` (default), `high`, `xhigh`, `max` | same |
| `output_format` | `png` (default), `jpeg`, `webp` | same |

- **Not in the WaveSpeed schema:** `input_fidelity`, `background`, mask, `n`, `moderation`, seed. Don't
  send them. Native OpenAI API notes for context: `background` auto/opaque/transparent; `moderation`
  auto/low; masks apply to the first image only and are guidance, not exact; `input_fidelity` is not
  adjustable on GPT Image 2 (inputs always high fidelity) and not listed for 2.5. [DOC] (The old guide's
  `background=opaque` was a Kie field; on WaveSpeed omit it.)
- **Always send `aspect_ratio=9:16`.** Default follows image 1, and in swap mode image 1 is Scarlett's ref,
  not the source frame. [PROVIDER + INFERRED]
- **Quality:** OpenAI says raise quality only to fix an unmet requirement; the same label doesn't mean the
  same output across models. [DOC] Our start point for identity frames: `2k` + `medium`; move to `high`
  only after a QA miss on face/skin detail. [INFERRED, matches PROVIDER advice "start at medium"]
- **Cost (WaveSpeed edit page, includes one input image, +$0.015 per extra image; may be stale, quote wins):**
  2k medium $0.055, 2k high $0.165, 2k xhigh $0.285, 2k max $0.615. Text-to-image 2k medium $0.04.
  Flare edit currently lists the **same prices** as Sunburst on WaveSpeed. Native OpenAI: $8/M image input,
  $30/M image output tokens for both variants. [PROVIDER, DOC]
- **Latency:** complex prompts can take up to ~2 minutes (native docs); Sunburst slower than Flare; no
  figures published. [DOC]
- **Moderation:** sexual-content requests are rejected before generation and not charged [PROVIDER];
  native API returns `moderation_blocked` with stage input/output. [DOC]

## 3. Reference images: count, order, roles

- No maximum stated by OpenAI; WaveSpeed/fal accept 16. OpenAI's examples use 1 to 4 inputs. [DOC, PROVIDER]
- **Label each input by index and role, then state how they combine** ("Image 1: subject. Image 2:
  scene."). OpenAI's examples: woman photo + three garment images for try-on; "place the dog from image 2
  next to the woman in image 1". [DOC]
- Order on the request = index in the prompt. Image 1 also sets the default aspect ratio and is the
  image any mask applies to. [DOC + PROVIDER]
- Keep references visually clear and relevant; each extra image costs money and adds blending risk. [PROVIDER]

## 4. Prompt structure that works

- **Start with the deliverable**, then subject, composition, style, constraints. For complex requests use
  labelled sections (scene / subject / details / constraints). Any readable format works (prose,
  JSON-like). [DOC]
- **Concrete visual facts beat praise words.** Name materials, light sources, lens feel, colours; drop
  "stunning, masterpiece, 8k". [DOC + COMMUNITY: fal]
- **People:** specify framing, scale, gaze, pose, and what hands touch. [DOC]
- **Edits:** "change only X", then list what to preserve (identity, geometry, layout, lighting), then
  exclusions ("no added text, logos or watermarks"). Explicit negatives are fine on GPT Image, unlike
  Google's positive-only advice. [DOC]
- **Iteration:** one change per edit, feed the last accepted output back in, restate the full preserve
  list each time; test the whole edit sequence, not single steps. [DOC]
- **Character consistency:** make a character anchor first, reuse it as input, restate appearance and
  say "do not redesign the character". [DOC]
- **Text:** exact copy in quotes, position and typography, spell hard words letter by letter, "no extra
  text", verify. Use `high` for small text. Reels: no on-image text (captions in post). [DOC]
- **Settings belong in parameters, not prose** (ratio, resolution, quality). [DOC]

Seven-part contract (unchanged from the old guide): Deliverable · Subject/action · Composition/hierarchy ·
Style/light/texture · Reference roles · Text contract · Preservation and exclusions.

## 5. Identity preservation and Scarlett consistency

- OpenAI's try-on lock is the model for any identity lock: do not change her face, facial features, skin
  tone, body shape, pose or identity; change only the clothing; keep background and framing; match
  lighting and shadows. [DOC] Reuse that list, inverted, for person replacement (the *scene* is locked,
  the *identity* is imported).
- Repeat the same Scarlett identity block in every prompt (hair, bangs, eyes, face shape, skin tone,
  build, marks). [DOC pattern + MASTER_PROMPTING]
- Sunburst is documented as better at preserving reference subjects and carrying edits across revisions;
  still, OpenAI lists recurring-character consistency as a limitation, so QA every frame. [DOC]
- Drift: after several chained edits, restart from the canonical refs plus the last accepted asset.
- For pixel-exact regions (e.g. a face already approved), composite outside the model. [DOC]

## 6. PERSON REPLACEMENT mode (swap Scarlett into a source frame)

> **First-frame swap mode (owner, 2026-10-20):** for a Reel first frame in `first_frame_mode: swap`, the production
> prompt is the owner's wording in Reel-Production-Claude `OWNER_OVERRIDES.md` point 14 (it supersedes
> `faceswap-refpic.md` for first frames; that file still governs Kling Motion Control reference pictures and its
> source-frame approval gate still applies). The template below is for diagnosis and owner-approved A/B tests.

**Production default stays the operator-locked crown jewel** (verbatim, `faceswap-refpic.md`): source 1 =
Scarlett, source 2 = approved source-Reel frame, 2K, 9:16. Use the template below only for a new lane,
an operator-approved A/B, or to understand fixes. OpenAI publishes no swap template; this is built from
the documented try-on lock and compositing pattern. [DOC + INFERRED]

**Recommended template (GPT Image 2.5 Sunburst, full-person):**

```text
Edit image 2. Replace the woman in image 2 with the woman from image 1 (Scarlett, our original AI
character), so Scarlett is the only person in the photo.

Identity from image 1 only: her exact face and facial features, hairline, hair colour, length and
texture, natural skin tone, and body shape and proportions. Do not mix in any facial features, hair or
skin tone from the woman in image 2.

Keep from image 2, unchanged: pose, body position, head angle, hand placement, framing, crop, camera
angle and distance; the outfit exactly as worn in image 2 (same garment, colour, fabric, fit); the
setting, background, props, lighting direction and colour temperature.

Match image 2's light, shadows, white balance, grain and focus on her face, neck and skin so it looks
like one unedited iPhone photo, with visible natural skin texture. Neutral relaxed expression.

Do not add text, captions, logos, watermarks or extra people. Do not change the outfit or the background.
```

Settings: `aspect_ratio=9:16` (mandatory, image 1 is the ref), `resolution=2k`, `quality=medium`,
then `high` only after a detail miss. Optional third image: a second Scarlett angle ("images 1 and 2 are
the same woman"), source frame becomes image 3.

**Failure modes and fixes**

| Failure | Cause | Fix |
|---|---|---|
| Feature blending (half Scarlett, half source) | Identity scope not exclusive | Keep the "do not mix in" sentence; add a second Scarlett angle; use sharper front ref [INFERRED + COMMUNITY] |
| Outfit changed to Scarlett's ref outfit (or restyled) | Outfit owner ambiguous | Name the source outfit concretely ("the black ribbed tank and light denim shorts from image 2"); crop the ref to head and shoulders [INFERRED] |
| Pose or crop drift | Weak lock | Restate pose, position, scale and crop; check `aspect_ratio` was sent [DOC pattern] |
| Extra person / two women | Two people-images composited | "Scarlett is the only person"; "no extra people" [DOC: compositing pattern] |
| Skin tone shifts to source's or to the scene grade | Light colour vs skin colour confusion | "her natural skin tone from image 1, lit by image 2's light" [INFERRED] |
| Glossy, retouched face | Default polish | "real photograph", visible pores and imperfections, "avoid heavy retouching"; append realism suffix [DOC] |
| Source UI, captions, watermarks reappear or garble | Overlays in image 2 | Crop overlays before sending; keep the exclusion line [DOC: exclusions] |
| Hands/fingers broken | Pose detail | Anchor hands to objects in the prompt; QA reject [MASTER_PROMPTING] |
| Repeated small drift over edits | Chained edits | One change per edit, restate preserve list, restart from accepted asset [DOC] |
| `moderation_blocked` / rejected | See section 9 | Fix content cause; do not evade |

**Diagnosing the crown jewel:** it is intentionally verbatim; when it fails, don't edit it. Retry once from
the same inputs, try a better source frame, or (with operator approval) A/B the template above.

## 7. COMPOSITE mode (original first frame from a package)

```text
Create the opening frame of a vertical Instagram Reel: a real, unretouched iPhone photo.
Image 1: Scarlett, identity reference. Keep her exact face, hair, skin tone and body proportions; do not
redesign her.
Image 2: pose and framing reference only. Copy its pose, head angle, framing and camera distance; ignore
that person's face, hair and clothes.
Image 3: outfit. Dress Scarlett in exactly this garment, with realistic fit, folds and fabric behaviour.
Image 4: setting. Place her in this location with its light.
Presentation: <what she is doing, gaze, expression, phone position>.
Lighting: <real source and direction>. Slight handheld tilt, natural colour, visible skin texture.
Scarlett is the only person. No text, captions, logos or watermarks.
```

If it fuses badly, run it as separate one-change edits (OpenAI's iterate advice): identity + pose first,
then "change only her outfit to image 2's garment", then the locked background stage. [DOC]

## 8. Social-media phone realism

- Ask for a "real photograph"/"unedited iPhone photo"; describe framing, texture, skin detail,
  imperfections; say what to avoid ("heavy retouching", "cinematic colour grading", studio light). OpenAI's
  scene-insertion example explicitly asks for an unstyled real-photo look. [DOC]
- Camera specs act as appearance cues, not physical simulation: "phone at arm's length, wide lens feel"
  works; f-stops are hints. [DOC]
- Low-light/neon/flash scenes: describe scale, atmosphere and colour, not mood words. [DOC]
- Keep the operator-validated realism suffix (`MASTER_PROMPTING.md`) on swaps and generations.

## 9. Safety and refusals

- **Policy basis:** OpenAI Usage Policies (effective 2025-10-29) prohibit using someone's likeness,
  including photorealistic image, without consent in ways that could confuse authenticity, plus sexual
  content involving real people without consent and anything sexualising minors. [DOC]
- **Common triggers** [PROVIDER + INFERRED]: sexual or nudity wording (WaveSpeed pre-rejects), prompts that
  read as targeting a real person ("put this girl's face on…", names, @handles), humiliating or
  harassing framing (OpenAI's own blocked example), body-enlargement wording, revealing source frames.
- **Legitimate phrasing:** describe Scarlett as "our original AI character", describe the job as placing
  her into the scene; the source frame contributes setting, pose and outfit only, and the source person is
  removed, never preserved or named. Keep wording neutral and visual.
- **On refusal:** check `moderation_stage` if visible (input = fix prompt/images; output = change the
  request). Fix the content cause; never iterate wording just to slip past the filter. Two refusals on
  one EC = escalate to the operator. (The body-proportion step already routes to Grok per the locked file.)

## 10. Checklists

**Before submit**
- [ ] Locked prompt applies? Then use it verbatim and skip the template.
- [ ] Source frame operator-approved, identity-visible, overlays cropped.
- [ ] Images in the order the prompt names them; each image has one role.
- [ ] Sunburst unless the job explicitly says Flare.
- [ ] Settings: `aspect_ratio=9:16`, `resolution=2k`, `quality` per plan; no non-schema fields.
- [ ] Preserve list (pose, framing, outfit, setting, light) and exclusions (text, logos, extra people) present.
- [ ] Identity block for Scarlett present; realism cues present; no gloss words.
- [ ] No real names, sexual or harassing wording. Quote checked.

**After (QA, with `IMAGE_ASSET_QA.md`)**
- [ ] Face, hair, eyes, skin tone = Scarlett canon; zero source-woman features.
- [ ] Outfit is the intended one, unchanged in colour/fabric; pose and crop match the source.
- [ ] One person; hands/anatomy correct; scene geometry intact.
- [ ] Lighting and white balance coherent across face, neck, body, background.
- [ ] No text/UI/watermark artifacts; ratio 9:16 at 2K.
- [ ] Looks like phone footage, not a render.
- [ ] Log model, variant, quality, prompt, cost. Failed outputs never feed the next edit.
