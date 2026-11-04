# Method 01 — Motion Control (browser lane, SERIAL)

**Engines:** Kling Motion Control 3.0 (primary) · AIO Motion Control (`aio-mc-3-0`, `wan-animate-uni3c`) · Seedance faceswap prompts are the *technique* cousin (see method 03).
**Access:** web UI via Hole AI's legacy automation. NOT an API. One generation at a time.
**Use when:** exact motion IS the content — dancing, transitions, choreography, most talking heads.

## Inputs
- Identity reference pic (Stage 0).
- Driving video = the scraped reference reel. ❓ prep rules (trim/crop/length caps) TODO.
- Avatar **element** — reusable per avatar; automation selects the existing one (do not recreate per reel).

## Element creation (create-once, reuse-forever) — from Hole AI `createFreshKlingFacialElement`
A Kling **Element** is a reusable facial identity. Create it ONCE per avatar, then select it for every
future motion-control job. Our registry: `state.element_for(avatar_id)` → if None, create; else reuse.

**Required inputs to create an element:**
- Identity/face reference image (the approved Stage-0 pic).
- **Teeth/Smile reference (MANDATORY)** — Hole AI throws if missing. Keep a teeth ref per avatar.

**Creation flow (Hole AI automation drives Kling web):**
1. Upload motion inputs (identity + driving video), with 3-attempt recovery.
2. Open the **Create Element** dialog (has `Enter Name` + `Select Tag`).
3. Upload the primary reference image.
4. **Multi-shot**: Kling generates facial variations → **judge & pick the best row** → confirm.
5. Delete the rear reference; upload the additional angle (teeth reference).
6. Generate a **unique element name** (`holeai-<time>-<rand>`, ≤20 chars) → configure fields → **Create Facial Element** → **bind/verify** it.
7. On success → `state.register_element(avatar_id, element_name, ...)` so we never recreate it.
8. Then proceed to motion-control Generate (or stop if dryRun/prepare-only).

**Why it's Hole AI, not the Chrome extension:** element creation needs local-file uploads (identity
+ teeth), which the extension's `file_upload` blocks (session-share + 10MB cap). Hole AI uploads
local paths natively → it's the correct driver for both element creation AND motion-control gen.

## Flow A — drive Kling WEB via Codex-controlled browser extension (CONFIRMED live 2026-07)
Session confirmed logged in (Ultra sub, credits visible). Codex (the agent) drives this UI via
the `mcp__Codex-controlled browser__*` tools when a recreate job routes to motion_control. Observed UI at
`https://kling.ai/app/video-motion-control/new`:
1. Model selector: **Video 3.0** ("Upgraded Motion Capture, High Facial Consistency").
2. **Slot 1 "Add video of character actions to mimic"** ← driving video (the scraped reel). Has
   `History` + `Motion Library` shortcuts.
3. **Slot 2 "Add character image"** ← our identity pic. Has `History` (reuse a prior avatar).
4. **Character Orientation** radio: "Matches Video" (default; best for complex motion) vs
   "Matches Image" (better camera moves). Pick per SOP.
5. Settings dropdown (bottom-left): resolution/count, e.g. **720p · 1**. Then upscale in finish.
6. Green **Generate** button. Then let it render → download the result (top-right of each result
   card: download icon; also `Extract Frame`, `Lip Sync`, `Create in Omni`).
- Uploading files to the slots uses `mcp__Codex-controlled browser__file_upload`.
- Element reuse: results show an **"Element"** badge — reusable per-avatar element (select from
  History instead of re-uploading identity every time).

## Flow B — drive Hole AI automation (alternative, needs bridge additions)
1. Ensure/select the avatar's element (Hole AI `kling-element-references`).
2. Load driving video + identity pic.
3. Verify settings: 1080p · 9:16 · single output (Hole AI asserts this before paid generate).
4. Generate once (generate-once guard prevents double-spend), then download.

## Known-good config (from Hole AI settings.json)
- `klingUrl = https://kling.ai/app/video-motion-control/new`
- `klingConcurrency = 3` (browser sessions), `klingRamSaver = true`
- AIO: `resolution 1080p`, `aspectRatio 9:16`, `keepOriginalSound true`

## Open questions
- Audio/lip-sync: does MC carry lip movement from the driving video for talking heads, or avoid close-talking framing?
- The tell that routes a talking head to MC vs Seedance (cost? driving-video availability? quality ceiling?).
