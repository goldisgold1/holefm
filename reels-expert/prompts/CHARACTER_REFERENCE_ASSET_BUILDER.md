# Character and Reference Asset Builder

Use this module when preparing identity locks, reusable angle references, first frames, outfit
variants, or scene variants for a video job. It governs the GPT Image 2.5 preparation stage; it does
not choose the video generator or authorize a paid generation.

For a newly drafted GPT Image prompt or a model migration, also read
[GPT_IMAGE_2_5_GUIDE.md](GPT_IMAGE_2_5_GUIDE.md). Keep model, quality, size, background, and output
format as request settings rather than prose. Preserve exact tested prompts when they apply.

## Source precedence

1. The operator's current job instructions.
2. The selected, versioned Character Core.
3. The declared role of each attachment.
4. The exact tested prompt for the selected workflow.
5. Optional composition or repair guidance in this file.

Never infer a missing physical trait, outfit, scene change, or reference role. Preserve an exact
tested prompt verbatim when its documented inputs match the job. In particular, use
[faceswap-refpic.md](faceswap-refpic.md) literally for its matching two-image faceswap workflow.

## Character Core record

Keep one stable record per model. Unknown fields stay unknown until the operator supplies or approves
them.

```yaml
character_id: ""
identity_version: "identity-lock-v1"
canonical_assets: []
permanent_visual_traits:
  face: ""
  hair: ""
  skin: ""
  body: ""
  distinguishing_features: []
behavior:
  voice_and_delivery: ""
  recurring_expressions: []
  movement: ""
  stillness: ""
recurring_world:
  locations: []
  relationship_dynamics: []
never_change_without_instruction: []
approved_experiments: []
```

Create a new identity version when a permanent characteristic changes. Outfit, location, pose,
lighting, makeup, props, and temporary styling remain job-level variables unless the operator makes
one part of the Character Core.

## Reference contract

Before writing an image prompt, map every input explicitly:

| Role | What it controls |
|---|---|
| Identity | Face, hair, skin and other approved permanent traits |
| Body | Body proportions when the identity asset does not establish them clearly |
| Outfit | Garment design, fit, coverage, color and accessories only |
| Pose/composition | Body position, framing and camera relationship |
| Setting | Background, objects and environmental lighting |
| First frame | The source composition that must open the video |
| Storyboard | Shot order and visual composition, not identity unless explicitly assigned |

Use the fewest non-conflicting references that establish the job. A reference controls only its
declared role. Never inherit the outfit model's identity, the identity image's room, or a source
performer's body when another reference owns that property.

## Preparation modes

### A. Reusable identity lock

- Prefer a clean, well-resolved front view with natural skin texture and unobstructed facial features.
- Add left and right profile views only when the downstream performance needs those angles.
- A neutral, evenly lit background can help prevent scene lighting from becoming part of the reusable
  identity. This is an optional reusable-asset technique, not a rule for copied first frames.
- A compact three-view sheet normally gives each view more usable pixels than a crowded grid.

### B. Copied first-frame replacement

- The source first frame owns pose, composition, camera, lighting and scene.
- Replace the source person with the selected Character Core.
- Change outfit, background or props only when the operator requests those changes.
- Kling exception locked by the operator on 2026-09-22: after the identity/body swap passes QA, the
  background may be changed in a separate stateless edit and does not need to reproduce the source
  background one-to-one. Keep the accepted subject, Source 2 outfit, expression, pose, framing and
  motion-compatible camera relationship stable, then run identity and visual QA again. Use
  `first-frame-background-and-proportion.md` for the background prompt, 2K/9:16 settings, subsequent
  body-proportion correction, and Grok fallback.
- Treat Image 1 as the camera-space lock for a background edit: lens feel, camera height, tilt,
  horizon, perspective, framing, crop, subject scale, and subject position remain fixed. Image 2 is
  an environment design reference rather than a rigid plate; rearrange, extend, simplify, or rebuild
  its layout when necessary to fit Image 1's view, then integrate the subject with coherent depth,
  occlusion, contact shadows, reflected light, ambient color spill, and depth of field.
- Preserve the source frame's aspect ratio and visible coverage unless the downstream recipe requires
  a different crop.
- The current downstream recipe requires 9:16 for Reel assets and 3:4 for carousel slides.

### C. Outfit or setting variant

- Start from an identity-locked image.
- State the requested change precisely.
- Hold identity, body proportions, pose and every unrequested property constant.
- Build the requested outfit directly. Use a garment plate or other repair asset only when the direct
  edit fails to preserve a specific garment property.
- Respect the approved target crop during outfit transfer. Transfer only garment details naturally
  visible inside that crop; never expand a top-only shot or force jeans, trousers, skirts, waistbands,
  or other lower-body clothing into a composition where that region is not visible.

### D. Angle or element preparation

- Derive requested angles from an approved identity lock.
- Keep identity, hair, body, outfit and lighting consistent across views unless the downstream element
  accepts only facial information.
- Do not assume an element carries clothing, hair, makeup or props; follow the selected model preset.

## Editable prompt scaffold

Use this scaffold only when an exact workflow prompt does not already apply:

```text
REFERENCE ROLES
Image 1: [identity role]
Image 2: [outfit/body/scene/pose role]
[Add only attachments actually supplied.]

EDIT
[One precise requested transformation.]

HOLD
Keep [identity traits and unrequested source properties] unchanged. Preserve [pose, composition,
camera, lighting and setting] when the source frame owns them.

OUTPUT
[Intended crop/aspect and whether this is a reusable identity asset or a video first frame.]
```

References carry appearance. Keep the prompt focused on the transformation, ownership of visual
properties, and what must remain unchanged. Add negative instructions only from the selected tested
recipe or to correct an observed failure.

## Acceptance gate

Follow [IMAGE_ASSET_QA.md](IMAGE_ASSET_QA.md) after every generated image. For a face swap, finish and
approve the face-swap QA before applying any outfit, background, prop or pose edit. Each later edit
runs as a separate stateless API request from the last accepted asset. A failed attempt is regenerated
from that accepted input; never chain a rejected result into another edit.

For Qualification first-frame face swaps, apply the locked operator acceptance rule in
`IMAGE_ASSET_QA.md`: identity drift, a back shot, a blocked face, closed eyes, or a non-neutral
expression are the rejection triggers. Gesture, hand, head-angle, pose, crop, garment-geometry, or
composition drift is not a rejection trigger by itself.

Before the asset can enter a video job, check:

- face and permanent traits match the selected identity version;
- body proportions come from the declared identity/body source;
- visible breast/chest proportions match the canonical body references within the limits of the
  approved pose, crop and clothing;
- outfit, coverage and accessories match the requested version;
- source pose, composition, camera, lighting and scene remain intact when they were locked;
- no blended identity, source-person remnants, anatomical damage, illegible text or unrequested props;
- all required angles remain recognizable as the same person.

Run both the existing Stage 0 embedding check and the five-part visual scorecard after every image
edit. Every score must be at least 8/10 and no hard failure may remain. Reject and regenerate a failed
asset before spending video credits.

## Save the result as a reusable lesson

Record the character version, reference-role map, exact prompt, separate negative prompt if present,
settings, output path, verdict, observed failures and the one change to test next. Mark each lesson
`confirmed`, `experiment`, or `rejected`; a saved preference alone is not a confirmed result.
