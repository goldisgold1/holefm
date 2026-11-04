# Method 02 — Kling 3.0 (non-MC) + girl-with-captions (browser lane, SERIAL)

**Engine:** Kling 3.0 web (text/image-to-video). Optionally Kie API if we wire it (`KIE_API_KEY`).
**Access:** web UI — we write the prompt, Playwright types it into the box.
**Use when:** single-scene, aesthetic-driven, subtle motion. Also the "girl + captions/hook" format.

## Inputs
- Identity reference pic (Stage 0) as the start frame / subject.
- A written prompt (we author it; not a crown-jewel template — describe scene + subtle motion + vibe).

## Flow
1. Stage 0 ref pic ready.
2. Open Kling web (logged-in session), Playwright fills prompt + attaches start frame.
3. Generate, download.
4. For "girl + captions": the caption/hook TEXT is the actual content. ❓ confirm who burns text on
   (CapCut / ffmpeg / IG native overlay at post time).

## Open questions
- Real winning Kling-web prompt example for girl+captions (add to `prompts/` once captured).
- Kie vs WaveSpeed vs pure-web for Kling 3.0 — decide the supply based on available credits/keys.
