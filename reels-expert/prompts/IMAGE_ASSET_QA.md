# Image Asset QA and Retry Gate

Use this gate after every image-API face swap or edit and before the asset enters a video job.
It does not authorize a paid video generation.

## Required order

1. **Submit an isolated face-swap API request.** Send the original identity reference and original
   target frame with their declared roles. Use the tested face-swap prompt.
2. **Download and inspect the result.** Compare it with every role-mapped reference and record the
   scorecard below.
3. **Reject or accept.** If it fails, submit another isolated request from the original identity reference
   and original target frame. Never use a rejected face swap as the next attempt's input.
4. **Lock the accepted face swap.** This becomes the immutable base for optional downstream edits.
5. **If an outfit change was requested, submit a separate image-edit API request.** Send the accepted
   face-swapped image as the subject and the outfit reference when one exists. Send only the outfit
   instruction and preservation constraints. Do not include the face-swap request history.
6. **Run the same QA gate on the outfit result.** A failed outfit attempt restarts from the accepted
   face swap, not from another outfit attempt. The same rule applies to later background or prop edits:
   each edit gets an isolated request and starts from the last accepted asset.
7. **For a first-frame background replacement,** use the accepted face swap or accepted outfit edit as
   the immutable subject input and the selected environment as setting-only input. Run QA before any
   body-proportion correction.
8. **For the operator-requested breast/body-proportion correction,** start from the accepted background
   edit and follow `first-frame-background-and-proportion.md`. Compare breast/chest proportions against
   the canonical body references. After two consecutive GPT errors or unusable correction outputs,
   use the documented WaveSpeed Grok Imagine Quality fallback. Never route any other edit to Grok.

## Scorecard

Rate every dimension from 1 to 10. The default pass mark is **8/10 on every dimension**, with no hard
failure. Also retain the objective face-embedding score from `core/identity_qc.py` when available.

| Dimension | What to compare |
|---|---|
| Identity match | Face, hair, skin, body proportions, including visible breast/chest proportions, and distinguishing traits match the Character Core and canonical body references |
| Instruction match | The requested face swap or edit was completed precisely |
| Source preservation | All locked pose, framing, camera, lighting, setting and unrequested properties remain intact |
| Anatomy and realism | Face, eyes, teeth, hands, limbs, clothing boundaries and skin look physically coherent |
| Technical quality | Usable resolution and crop; no blur, seams, compression damage, unexpected text or watermark |

## Operator face-swap acceptance rule (locked 2026-09-22)

For Qualification first-frame face swaps, regenerate only when at least one of these failures is
visible:

- the replacement identity drifts too far from the approved model;
- the selected/output frame is a back shot instead of a usable face-forward view;
- an object, hand, hair or crop blocks the face;
- the subject's eyes are closed;
- the subject has a noticeable expression instead of the requested neutral expression.

Minor differences in hand position, gesture, head angle, pose, crop, garment geometry or source
composition are review notes only. They do not cause rejection by themselves. A reviewer must not
replace the operator's acceptance with a stricter source-fidelity preference.

Any of these is an automatic failure regardless of the numeric average:

- original/source identity remains or two identities are blended;
- wrong person, body, outfit or reference role controls the output;
- malformed anatomy or a visibly broken face;
- missing requested garment coverage or an unrequested wardrobe/scene change;
- unexpected text, logos, watermarks or unusable crop/resolution.

## Retry record

For each attempt, save:

```yaml
stage: faceswap | outfit | background | other
attempt: 1
provider_job_id: ""
input_asset_paths: []
prompt_version: ""
embedding_score: null
scores:
  identity_match: 0
  instruction_match: 0
  source_preservation: 0
  anatomy_realism: 0
  technical_quality: 0
hard_failures: []
verdict: accept | regenerate
retry_instruction: "one observed defect to correct, or blank for an unchanged rerun"
output_path: ""
```

Keep all attempts for comparison. Promote only the highest-scoring passing result. Stop at the
configured maximum attempts and ask the operator to review if nothing passes.
