# Nano Banana 2.1 Prompting for Reels Expert

Upgrade of `prompts/NANO_BANANA_GUIDE.md` (VPS, 2026-10-19). Use it when a job names Nano Banana for an
image gate: first frame, person replacement, outfit, background plate, storyboard. Sibling guide:
`GPT_IMAGE_2_5_GUIDE.md`. Sources: `SOURCES.md`. Researched 2026-10-20.

**Precedence.** Operator-locked prompts (`faceswap-refpic.md`, `first-frame-background-and-proportion.md`,
the realism suffix in `MASTER_PROMPTING.md`) stay verbatim when their documented inputs match the job.
This guide controls everything new, and the Nano Banana lane, which has no locked prompt yet.

**Labels.** [DOC] = documented for Nano Banana 2.1. [DOC-NB2/Pro] = documented for Nano Banana 2 / Pro /
2.5 Flash Image; 2.1 is described by Google as an update of NB2, so it very likely carries over but is not
confirmed for 2.1. [COMMUNITY] = third-party, tested by others, not by Google. [INFERRED] = our reasoning.

---

## 1. What the model is

- **Identity.** `gemini-nano-banana-2.1` (stable), Google's "primary workhorse" image model; update of
  Nano Banana 2 (Gemini 3.1 Flash Image). Claimed gains: realism at all resolutions, prompt adherence,
  multi-turn character consistency, text rendering, fixed tiling on very wide ratios. [DOC]
- **Family (for context).** Nano Banana Pro = `gemini-3-pro-image` (premium, stronger world knowledge,
  up to 3 style refs). NB2 Lite = `gemini-3.1-flash-lite-image` (1K only, "not optimized" for multiple
  references or multi-turn editing: never use it for swaps). Nano Banana = `gemini-2.5-flash-image` (legacy). [DOC]
- **Good at:** conversational/semantic edits ("change only X"), multi-image fusion, keeping a scene's
  lighting and perspective when adding/removing elements, text rendering, wide aspect-ratio range,
  fast and cheap at 2K. [DOC]
- **Weak spots:** identity drifts after many sequential edits (Google's own fix: start a fresh
  conversation with a detailed character description) [DOC-NB2/Pro]; may not return the requested number
  of images [DOC]; with two people-images it tends to *average* faces unless roles are explicit
  [COMMUNITY]; absolute consistency across many images needs follow-ups [DOC-NB2/Pro].
- **Always "thinks"** (cannot be disabled), may make up to two interim thought images; thinking tokens
  are billed. 2.1 thinking levels: minimal / medium (default) / high. [DOC] Whether the hole.fm/WaveSpeed
  endpoint exposes thinking level: **not exposed in the WaveSpeed schema** (see section 2).
- **Provenance:** every output carries SynthID (and C2PA per the Google Cloud guide). Expected, not a defect.

## 2. Endpoints and parameters (hole.fm app MCP, WaveSpeed backend)

Policy unchanged: run only through the hole.fm app MCP; read `generation_paid_model_schema` and
`generation_paid_quote` first; send only fields the schema shows.

| | `google/nano-banana-2.1/edit` | `google/nano-banana-2.1/text-to-image` |
|---|---|---|
| `prompt` | required | required |
| `images` | required, 1 to 14 | n/a |
| `aspect_ratio` | 1:1, 3:2, 2:3, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 1:4, 4:1, 1:8, 8:1; empty = follows input | same list; default 1:1 |
| `resolution` | `1k` (default), `2k`, `4k` (lowercase on WaveSpeed) | same |
| `output_format` | `png` (default), `jpeg` | same |
| `enable_web_search`, `enable_image_search` | bool, default false (+$0.014 each) | same |

- **Not exposed on WaveSpeed:** thinking level, seed, negative prompt, mask, number of images, quality.
  Don't invent them. (Google's native API uses uppercase `image_size: "2K"` and `thinking_level`; the
  WaveSpeed wrapper uses lowercase `resolution`.) [DOC]
- **Always set `aspect_ratio` explicitly** on edits. Empty means "follow the input", and the input order
  is not guaranteed to be the frame you want to keep. [INFERRED] Reels: 9:16. Carousel: 3:4. Storyboard: 16:9.
- **9:16 pixel sizes** (Google native): 1K = 768x1376, 2K = 1536x2752, 4K = 3072x5504. [DOC]
- **Cost (WaveSpeed page, may be stale; the quote wins):** 1k $0.04, 2k $0.06, 4k $0.135, +$0.002 per
  reference image. A 2-image swap at 2k is about $0.064. Latency: no figure published.
- **Default for Reels:** `resolution=2k`, `aspect_ratio=9:16`, `output_format=png` (or `jpeg` when the
  downstream video tool wants it). 4K only as a tested fix for an observed miss.
- **Web/image search: keep off** for Scarlett work. Google states grounding does not use real-world
  images of people from search results, and it adds cost and noise. [DOC]

## 3. Reference images: count, order, roles

- **Limits for 2.1:** up to 14 total; up to **4 character** images (resemblance) and up to **10 object**
  images (fidelity). Pro: 5 character, 6 object, 3 style. [DOC] (One model page says "up to 4 characters";
  the image-generation page table says 4 for 2.1/NB2. Treat 4 as the cap.)
- **Order = names.** The images arrive in array order; refer to them as "image 1", "image 2" in that
  order, and put the main subject first. [COMMUNITY: WaveSpeed page] Google itself assigns roles in plain
  language ("using the sketch as the structure and the fabric as the texture") rather than a syntax. [DOC-NB2/Pro]
- **Fewer is better.** 1 to 3 references give the most stable simple edits [COMMUNITY: WaveSpeed]. Extra
  Scarlett angles help identity, but each added image is another thing to blend.
- **Give every image exactly one job**, and say what it must *not* contribute:
  "Image 1: Scarlett, identity only (face, hair, skin tone, body shape). Image 2: the scene to keep."
- **Same-person multi-ref:** 2 to 3 Scarlett images (front + three-quarter) beat one when the source
  head angle is turned. Say "images 1 and 2 are the same woman, Scarlett". [COMMUNITY + INFERRED]

## 4. Prompt structure that works

Google's rules (all [DOC-NB2/Pro], repeated in the 2.1-era API docs):

1. **Lead with a strong verb** naming the operation: Replace, Edit, Generate, Combine, Change only.
2. **Narrative sentences, not keyword tags.** "Describe the scene, don't just list keywords." The model
   reasons over the prompt.
3. **Be specific:** subject, materials ("heather-grey ribbed cotton tank"), lighting setup, composition.
4. **State purpose/context** ("the opening frame of a vertical Instagram Reel").
5. **Positive framing** instead of negatives: "an empty, person-free room", not "no people". Google's
   guides have no negative-prompt mechanism; short concrete exclusions at the end are fine [COMMUNITY],
   but keep them few.
6. **Camera language** controls composition: "medium shot, eye level, phone held at arm's length".
7. **Edit = say what changes, then what stays "exactly the same".** Google's inpainting template:
   change only the [element] to [new], keep everything else exactly the same, preserving style,
   lighting and composition.
8. **Complex jobs: break into steps** (one change per turn) rather than one mega prompt.

Formulas:
- **Text-to-image:** [Subject] + [Action] + [Location] + [Composition] + [Style].
- **With references:** [Reference images + roles] + [Relationship instruction] + [New scenario].
- **Edit:** [Verb + the one region that changes] + [Everything else stays exactly the same, list it].

Same seven-part contract as the GPT guide: Deliverable · Subject/action · Composition · Style/light/texture ·
Reference roles · Text · Preservation.

**Text in image:** quote exact words, name font style and colour. For Reels keep text out (captions are
added in post): write "clean frame, captions added later". Google tip: settle text first, then request the image.

**Iteration:** the native API supports multi-turn edits (`previous_interaction_id`); hole.fm calls are
stateless, so "iterate" = feed the last *accepted* output back in as image 1 with one new change and the
full keep-list restated. Never chain from a failed output. [INFERRED from DOC]

## 5. Identity preservation and Scarlett consistency

- **Character limit:** 2.1 holds resemblance for up to 4 characters per workflow. One Scarlett is well inside it. [DOC]
- **Name her and describe her once per prompt** with the same identity block every time
  (hair colour/cut/bangs, eye colour, face shape, skin tone, build, marks). Repeating the description is
  Google's own fix for drift. [DOC-NB2/Pro]
- **Use the strongest identity refs:** sharp, evenly lit, front or three-quarter, no sunglasses, no hand
  over face, no heavy filter. Match the ref head angle to the target where possible. [COMMUNITY]
- **Lock list wording** that 2.1 respects: "keep her face, facial features, hairline, hair colour and
  length, skin tone and body proportions exactly as in image 1; do not change her identity."
- **Drift control:** after 3 to 4 sequential edits, restart from the canonical refs plus the last accepted
  frame instead of continuing the chain. [DOC-NB2/Pro advice, applied]
- **Multi-angle sheet:** generate left/right profiles from the accepted front ("the exact same woman,
  same outfit, head turned to show her left profile, studio-neutral background"). Google's character
  360 template is this pattern. [DOC-NB2/Pro]

## 6. PERSON REPLACEMENT mode (swap Scarlett into a source frame)

> **First-frame swap mode (owner, 2026-10-20):** for a Reel first frame in `first_frame_mode: swap`, the production
> prompt is the owner's wording in Reel-Production-Claude `OWNER_OVERRIDES.md` point 14 (it supersedes
> `faceswap-refpic.md` for first frames; that file still governs Kling Motion Control reference pictures and its
> source-frame approval gate still applies). The template below is for diagnosis and owner-approved A/B tests.

Google publishes **no face-swap template** for any Nano Banana version; the pattern below combines Google's
multi-image + "keep exactly the same" rules with community person-swap testing. [DOC-NB2/Pro + COMMUNITY]

**Decide the mode first and never mix them in one prompt** (mixing face-only and full-person wording
gives odd hybrids) [COMMUNITY]:
- **Full-person (our default):** Scarlett's face, hair, skin tone and body replace the source woman;
  pose, outfit, scene, camera, light come from the source frame.
- **Face-only:** only face/facial features change; source hair, body, clothes stay. Rarely what we want.

**Inputs (order matters):**
- Image 1 = Scarlett identity ref (canonical front). Optional image 2 = second Scarlett angle.
- Last image = the approved source-Reel frame (identity-visible, per the source-frame approval gate).
- Keep the source frame clean: crop off platform UI, captions, watermarks *before* sending if possible.

**Recommended template (Nano Banana 2.1, full-person):**

```text
Replace the woman in image 2 with the woman from image 1 (Scarlett), so that Scarlett is the only person
in the photo.
From image 1 take only her identity: her exact face and facial features, hairline, hair colour, hair
length and texture, skin tone, and body shape and proportions. Do not blend in any facial features from
the woman in image 2.
From image 2 keep everything else exactly the same: the same pose, body position, head angle, hand
placement, framing, crop, camera height and distance, the same outfit with its colour, fabric and fit,
the same room, background, props, lighting direction and colour temperature.
Match the lighting, shadows, white balance, grain and focus of image 2 on her face, neck and skin so it
reads as one untouched phone photo. Neutral, relaxed expression, mouth closed, looking into the lens.
Clean frame with no added text, captions, logos or watermarks.
```

Settings: `aspect_ratio=9:16`, `resolution=2k`, one call per candidate. With two Scarlett refs say
"the woman shown in images 1 and 2" and make the source frame "image 3".

Note: the operator-locked GPT crown-jewel prompt is written for GPT Image. Whether it performs equally on
Nano Banana is **untested**; run the template above on Nano Banana, and A/B against the crown jewel
only when the operator asks. [INFERRED]

**Failure modes and fixes**

| Failure | Likely cause | Fix (next attempt from the same inputs, not from the failed image) |
|---|---|---|
| Face is a blend of both women ("third person") | Roles vague, weak identity ref, source face very large/sharp | Keep the "take only identity from image 1 / no features from image 2" lines; add a second Scarlett angle; use a sharper front ref [COMMUNITY] |
| Source woman's hair kept | Hair not listed in identity scope | Name hair colour, length, bangs, part explicitly as coming from image 1 |
| Scarlett's ref outfit replaced the source outfit | Outfit owner not stated | "the same outfit from image 2: <colour, garment, fabric>"; crop the Scarlett ref to head/shoulders or use a ref in a neutral plain top [INFERRED] |
| Pose/scale drift, she moves in frame | Position not locked | Lock "same position, scale, depth, perspective, crop as image 2" [COMMUNITY] |
| Pasted-on face, mismatched neck | Blend not requested | Add the lighting/white balance/grain/jawline-to-neck match line [COMMUNITY] |
| Skin tone shifts toward source or goes orange | Source light colour misread as skin colour | "keep Scarlett's natural skin tone from image 1, lit by the light of image 2"; avoid ref photos with heavy grading [INFERRED] |
| Extra or duplicated person | Two people-images read as two subjects | "Scarlett is the only person in the photo"; with group sources, name the target by position/clothing and say others stay unchanged [COMMUNITY] |
| Wrong person replaced (multi-person source) | Target not identified | "the woman on the left in the black dress" [COMMUNITY] |
| UI text / watermark / caption copied or garbled | Source frame overlays | Crop overlays first; keep the "clean frame" line; or remove in a separate one-change edit |
| Aspect ratio wrong | `aspect_ratio` left empty, followed image 1 | Always send `9:16` |
| No image returned | Safety block or unclear prompt | See section 9; do not reword to evade |

## 7. COMPOSITE mode (original first frame from a package)

Use when building an original frame: reference pic (pose/framing guide) + Scarlett identity + an
outfit/background/presentation package (USR controls: Outfit, Background, Presentation; L/M/CTA come from
the source Reel). Keep total images at 4 or fewer when possible. [INFERRED from DOC limits + COMMUNITY]

```text
Generate the opening frame of a vertical Instagram Reel, a real candid iPhone photo.
Image 1 is Scarlett: use her exact face, hair, skin tone and body proportions; do not change her identity.
Image 2 is the pose and framing reference: copy its body pose, head angle, framing and camera distance
only, not the person's face, hair or clothes.
Image 3 is the outfit: dress Scarlett in exactly this <garment, colour, fabric>, fitted naturally to her body.
Image 4 is the setting: place her in this <room/location>, same style of light.
Presentation: <e.g. she holds the phone at arm's length, mid-sentence, slight smile, looking into the lens>.
Natural <window light from camera left>, slight handheld tilt, true-to-life colour, visible skin texture.
Scarlett is the only person in the frame. Clean frame, no text, captions or logos.
```

If the result fuses too much, split it: (a) swap/compose identity + pose, (b) outfit edit
"change only her top to…", (c) background edit "replace only the background with…", each from the last
accepted asset (Google's step-by-step advice). [DOC-NB2/Pro]

**Background plate:** "Generate an empty, person-free version of the setting in image 1, same camera
position, lens feel and lighting." (positive framing beats "no people") [DOC-NB2/Pro]

## 8. Social-media phone realism

- Name the capture device and situation: "candid iPhone photo, front camera at arm's length" or "rear
  camera, handheld, eye level". Google lists camera bodies as style levers (GoPro, Fujifilm, disposable). [DOC-NB2/Pro]
- Light by setup, from a real source: "soft window light camera left", "overhead kitchen lights, warm
  mixed white balance", "direct phone flash at night".
- Ask for ordinary imperfection: slight tilt, slightly soft focus on the background, mild noise in
  shadows, real skin texture (pores, fine lines, slight shine), lived-in background clutter.
- Avoid gloss triggers: "8k, masterpiece, flawless, studio, cinematic grading, magazine". [MASTER_PROMPTING + COMMUNITY]
- 2.1 claims better realism at all resolutions [DOC]; 2K is enough for a phone frame.
- The operator-validated realism suffix in `MASTER_PROMPTING.md` may be appended; on Nano Banana prefer
  its positive half (texture, amateur, low contrast) and keep the "no …" tail short. [INFERRED]

## 9. Safety and refusals

- **Policy basis:** Google's Generative AI Prohibited Use Policy bans impersonating a real person to
  deceive, using biometrics/likeness without legally required consent, non-consensual intimate imagery,
  sexually explicit content, and anything involving minors' exploitation. [DOC]
- **What tends to trigger blocks** [COMMUNITY + INFERRED]: prompts that frame the job as "swap X's face onto
  this person", naming a real person or celebrity, sexualised wording, body-part enlargement wording,
  minors or school settings, nudity/underwear-focused source frames.
- **Legitimate framing for Scarlett:** she is an original AI character the agency owns. Say "Scarlett, our
  original AI character" and describe the edit as placing her into the scene / recreating the scene with
  her. Do not name, describe or try to preserve the source creator's identity; the source frame supplies
  only setting, pose and outfit. Never ask to keep a real person's face.
- **On a refusal:** treat it as final for that input. Check the cause (sexual wording, source frame
  content, a real-person cue), fix the *content*, not the wording trick. Rewording solely to slip past a
  filter is itself a policy violation [COMMUNITY: LaoZhang]. Two refusals on the same EC = escalate.
- Outputs are SynthID-marked; label AI content where platform rules require.

## 10. Checklists

**Before submit**
- [ ] Mode chosen (swap / composite / single edit) and only that mode's wording used.
- [ ] Source frame is the operator-approved identity-visible frame; overlays cropped.
- [ ] Image order matches the "image N" names in the prompt; each image has one stated role.
- [ ] Character images 4 or fewer; total images minimal.
- [ ] Prompt opens with a verb; narrative sentences; identity block for Scarlett present.
- [ ] Keep-list names pose, framing, outfit, setting, light; ownership of outfit is explicit.
- [ ] "only person in the photo" + "clean frame, no text" lines present.
- [ ] No real-person names, no sexual or body-enlargement wording.
- [ ] Schema read and quoted; `aspect_ratio=9:16`, `resolution=2k`, only schema fields sent.

**After (QA, with `IMAGE_ASSET_QA.md`)**
- [ ] Identity: face, hairline, hair, eyes, skin tone match Scarlett canon; no source-woman features.
- [ ] Body proportions match canon (then the operator's separate proportion stage, if required).
- [ ] Only the requested property changed; outfit is the intended one; pose and framing match the source.
- [ ] Exactly one person; hands and fingers correct; no duplicated limbs.
- [ ] Lighting/shadow/white balance consistent between face, neck, body and scene.
- [ ] No text, logos, UI or watermark artifacts (SynthID is invisible and fine).
- [ ] Ratio 9:16, expected pixel size, phone-photo look rather than glossy render.
- [ ] Record model, endpoint, prompt, settings, cost in claude-notes.md. Failed output never feeds the next edit.
