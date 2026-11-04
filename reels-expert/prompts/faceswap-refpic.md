# Faceswap reference-pic prompt (CROWN JEWEL — used verbatim)

The single faceswap prompt for building a Kling Motion Control **reference picture** — the model's
identity dropped into a source talking-head frame. The default lane is the configured GPT image-edit
API; `prompts/gpt-web-refs.md` remains an explicit fallback. Do NOT paraphrase.

## Convention (which image is which)
- **Source 1 = OUR MODEL** — the identity to bring IN (face, hair, body, skin tone, body proportions).
- **Source 2 = THE SOURCE FRAME** — the competitor talking-head we're recreating (setting, lighting, pose).

## The prompt (verbatim)
```
Swap the face, hair, body and skin tone of source 1 into source 2, and keep the setting, lighting, pose and lighting of source 2. Keep body proportions of 1 the same. keep the image 2's outfit without classic, using identities of image 1, keep  skincolour of image 1. Neutral expressions please.
```

The operator updated and locked the complete wording on 2026-09-22. Preserve it exactly, including
capitalization, spacing, repeated terms, and the final `Neutral expressions please.` Do not silently
grammar-correct or paraphrase it. This supersedes the earlier source-expression preservation rule.

## Kling first-frame background rule (operator-locked 2026-09-22)

1. Run the identity/body swap above first: Source 1 is the model reference set and Source 2 is the
   selected source Reel first frame.
2. Accept and identity-QA that swap before any background edit.
3. For a Kling job, the background may then be changed in a separate stateless image-edit request
   using `first-frame-background-and-proportion.md`. The replacement background does not need to copy
   Source 2 one-to-one.
4. Keep the accepted subject identity, hair, skin tone, body proportions, Source 2 outfit, neutral
   expression, pose, framing, and motion-compatible camera relationship stable through that edit.
5. Re-run identity and visual QA after the background edit.
6. Run the separate breast/body-proportion correction from the accepted background edit, then compare
   it with Scarlett's canonical body references before locking the Kling first frame.

## Where this sits in the ref-pic factory (the bulletproof recipe)
1. **Faceswap** with the prompt above in an isolated API request → candidate ref image.
2. **QC #1 — identity + visual scorecard** (`core/identity_qc.py` and `IMAGE_ASSET_QA.md`).
   - identity fail → regen the faceswap (retry, then escalate).
3. **Optional requested outfit edit** → separate API request from the accepted face swap, then QC again.
4. **Background edit** → use the accepted face swap (or accepted outfit edit) plus the selected
   environment reference and the exact background prompt in `first-frame-background-and-proportion.md`.
   Use GPT Image at 2K, 9:16, opaque; then QC again.
5. **Breast/body-proportion correction** → from the accepted background edit, use GPT Image at 2K,
   9:16, opaque with the operator prompt documented in `first-frame-background-and-proportion.md`.
6. **Repeated GPT correction errors → Grok fallback** → after two consecutive GPT errors or unusable
   correction outputs, send the accepted background-edited frame to WaveSpeed
   `x-ai/grok-imagine-image-quality/edit` at 2k, 9:16, one JPEG, using exactly
   `increase her breast size`.
7. **QC again** on the corrected output. Compare breast/chest proportions with Scarlett's canonical
   body references; any identity, anatomy, outfit, pose, framing, lighting or background drift fails.
8. **MULTI-ANGLE REF SHEET (operator, 2026-07-11 — REQUIRED for story reels / any reel with turns or profiles).**
   From the enhanced FRONT ref, generate a **LEFT-profile** and a **RIGHT-profile** via the image API
   ("the exact same person, same identity/outfit, turned to show her left side / right side of face").
   QC each for identity. → you now have **3 refs: front + left + right**. Pass ALL THREE as
   `reference_images` to Seedance AND reference them in the prompt, so her face stays consistent through
   head-turns, profile views, and the walk-away shots (Gemini's `watch` reports how many angles a reel needs).
9. **Ref locked** → (Seedance: use the multi-angle sheet as `reference_images`) · (Kling MC: use the
   operator-selected saved Character Element through the current authenticated Kling route).

## Optional variations (goal-dependent — the pipeline must stay flexible)
- Skip the fresh faceswap and **reuse an existing avatar** ref.
- **Change outfit** on the accepted face swap in a separate image-API request before final locking.
- **N avatars × M outfits** → a matrix of refs, each getting its own element + queue entry.

## Hard rules
- Prompt is verbatim; do not rewrite or normalize it.
- Grok edit is breast-enhancement ONLY (never a general editor), maxImages 1, resolution 2k, 9:16.
- Every ref passes identity QC before it becomes a Kling element (video credits are 10× image credits).
