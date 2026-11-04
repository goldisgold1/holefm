# First-frame background and body-proportion edits

Use this only after the crown-jewel face swap in `faceswap-refpic.md` uses an operator-approved,
identity-visible source-Reel frame and passes identity and visual QA.
Each edit is isolated and starts from the last accepted asset. Never feed a rejected attempt into the
next stage.

## Request settings

- GPT Image edit model: `gpt-image-2-5-sunburst-image-to-image`
- Resolution: `2K`
- Aspect ratio: `9:16`
- Background: `opaque`
- One output image

Keep these as request settings, not prose inside the prompt.

## Stage 1: replace the background

Inputs:

- Image 1: accepted face-swapped first frame. It owns the subject, identity, hair, skin tone, body
  proportions, outfit, neutral expression, pose, hands, framing, camera relationship and subject lighting.
- Image 2: selected background reference. It owns the environment only.

Prompt:

```text
Replace only the background in Image 1 with the environment from Image 2. Keep the woman from Image 1 exactly unchanged: same identity, face, hair, skin tone, body proportions, breast and chest proportions, outfit, neutral expression, pose, hand placement, framing, camera angle, crop, and subject lighting. Use Image 2 only for the setting, background geometry, props, environmental lighting, and color context. Integrate the unchanged subject naturally into the new environment with coherent perspective, contact shadows, and color. Do not add or remove people, change the subject, change clothing, change anatomy, change the neutral expression, change the pose, change the camera relationship, or add text, logos, captions, or watermarks. Output one photorealistic amateur smartphone first frame.
```

Run the complete image QA gate. A failed attempt retries from the accepted face swap, not from the
failed background edit.

## Stage 2: fast breast-size decision and conditional Grok correction

Run a fast visual comparison against Scarlett's canonical reference. Check only identity match and
whether the visible breast/chest size matches within the limits of pose, crop, and clothing. Do not
send a breast correction to GPT Image. If identity and size both match, accept immediately with no
extra provider call. If identity matches but size is clearly smaller, submit the accepted composite
once to WaveSpeed model `x-ai/grok-imagine-image-quality/edit`.

Use exactly:

```text
increase her breast size
```

WaveSpeed settings:

- `aspect_ratio: "9:16"`
- `resolution: "2k"`
- `num_images: 1`
- `output_format: "jpeg"`

After Grok, recheck only identity and visible breast/chest-size match. Geometry and aspect ratio remain
automatic output-contract checks. Do not run another GPT image edit. If identity drifts or size still
does not match, stop and surface the EC as an exception; do not add another serial repair stage.

## Final first-frame lock

For the deadline-bound composite lane, lock when identity and visible breast/chest proportions match
and the deterministic geometry/output contract passes. Other legacy Stage 0 lanes retain their normal
scorecard. This asset may then enter an approved video plan; it does not authorize video generation.
