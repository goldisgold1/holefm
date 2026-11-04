# Reels Expert — Master Feature / Workflow Checklist

The full macro to-do list. Overlay the operator's "general flow" on this and refine.

Status: ✅ built & proven · 🟩 code/client ready (unproven) · 🟡 designed only (not coded) · ⬜ not started

> **BUILD UPDATE (this session) — core is now real code (all import-verified in `core/`):**
> - `config_loader.py` (merges config+local+env) · `cost.py` (estimator+BudgetGuard, live balance)
> - `state.py` (competitors/formats/history) · `router.py` (lane routing) · `identity_qc.py`
>   (embedding gate + vision fallback) · `finish.py` (upscale/stitch/repurpose/export)
> - `stage0.py` (ref-pic factory + QC) · `scrape.py` (outlier math + report) · `pipeline.py`
>   (the recreate executor) · `browser_bridge.py` (+ `bridge/HOLE_AI_ADDITIONS.md`)
> - **Onboarding:** `onboard/onboard.py`, `/onboard` command, `setup.ps1`, `local.config.json.example`
> So most A–N items below moved from 🟡/⬜ to 🟩. Still genuinely blocked: browser lanes need the
> Hole AI bridge additions applied + live sessions (K); carousels (G) and posting feedback (L)
> not built; SOP ❓ knowledge (N6) still owed by operator.

---

## A. Discovery & Research
- 🟡 A1. Competitor monitor `/scan @handle` — scrape IG competitor reels
- ⬜ A2. IG per-reel plays/likes capture (scraper not wired)
- 🟡 A3. Outlier detection — baseline (per-account median) × multiplier × recency
- 🟡 A4. Two-tier funnel — metadata pass → download only outliers (~50→~6)
- ✅ A5. Format study `/study` — structured Gemini analysis + 8-frame extract (`core/study.py`)
- ✅ A6. Format clustering — skeleton-signature match, cross-competitor, persistent (tested)
- ✅ A7. Format taxonomy memory `formats.json`
- ✅ A8. Report generation — ranked-by-format, peak multiplier, lane rec, pickable ids
- ✅ A9. Selection gate — `selection_to_jobs()` turns picks into recreate jobs (carries gemini_json)

## B. Analysis (the eyes)
- ✅ B1. Gemini reel analysis — scene-by-scene, beats, hook, outfit, camera (PROVEN)
- 🟡 B2. Precision slot + DESCRIBE CONTEXT fills (need real examples ⏳)
- 🟡 B3. Shot decomposition → routing signal

## C. Routing brain
- 🟡 C1. Method router — motion/scene/beats → lane
- 🟡 C2. Per-format rubric (talking head, dancing, captions, skits, carousel)

## D. Stage 0 — Reference picture factory
- ✅ D1. GPT web image gen (logged-in ChatGPT) — PROVEN LIVE, BOTH modes:
  (a) text-to-image (promptcraft → on-brand candid pic); (b) **image-to-image with reference pics via
  CLIPBOARD PASTE** (`clients/clipboard_image.py` + extension Ctrl+V) — beats the file_upload wall,
  NO separate login, NO API. Single + multi-image (paste-per-image, they stack) work. Flow:
  [prompts/gpt-web-refs.md](prompts/gpt-web-refs.md). This REMOVES the "GPT-web login" blocker entirely.
- 🟩 D2. GPT image API `openai/gpt-image-2/edit` (headless fallback)
- 🟡 D3. Premade avatar library select
- 🟩 D4. Wan 2.7 outfit edit `alibaba/wan-2.7/image-edit-pro`
- 🟩 D5. Grok breast enhancement `x-ai/grok-imagine-image-quality/edit`
- 🟩 D6. Nano Banana (available, unused)
- ⬜ D7. **Identity QC gate** — face-embedding + Codex vision, after EVERY edit (designed)
- ⬜ D8. Identity set (her canonical images) — folder TBD ⏳

## E. Generation lanes
- ✅ E1. Seedance faceswap KEEP-scene (API) — PROVEN ($2.30/5s/720p)
- 🟩 E2. Seedance faceswap REPLACE-scene (API, client ready)
- 🟡 E3. Seedance storyboard method (Gemini→GPT storyboard→Seedance)
- ✅ E4. GPT autonomous art-director loop (`core/gpt_loop.py`) — generate→identity-QC+vision judge→re-prompt→escalate; refusal-softening built
- 🟩 E5. Kling Motion Control 3.0 (web) — LOGIN DONE (Codex-controlled browser connected, Kling authed,
  Ultra sub + credits live). UI mapped + drive flow in rubric. Chrome extension CAN'T upload our
  local files (session-share + 10MB cap) → Hole AI automation is the driver for pipeline-fed jobs.
- ✅ E5b. **Element creation/reuse** — decoded from Hole AI `createFreshKlingFacialElement`
  (identity + Teeth/Smile ref → multi-shot → judge best → name → Create → bind). Registry in
  `state.element_for/register_element` (create-once, reuse-forever per avatar). Flow in rubric.
- ⬜ E6. AIO Motion Control (`aio-mc-3-0`)
- ✅ E7. Kling 3.0 web text-to-video (girl+captions lane) — PROVEN LIVE via Chrome extension:
  navigate → set 720p/3s/9:16 → type prompt → Generate (27 credits) → renders. Prompt-only, no upload.
- 🟩 E8. Seedance fast/turbo variants (cost lever)
- 🟡 E9. Multi-segment chaining (last-frame→first-frame anti-drift)

## F. Finish chain — wired into both lanes (`_finish_chain`)
- 🟩 F1. Video upscale `bytedance/video-upscaler` 720p→1080p/2k/4k
- ✅ F2. Multi-clip stitch (ffmpeg) — tested
- ✅ F3. **Caption burn** — ASS at chest anchor, TikTok Sans font, faithful to Hole AI; VERIFIED on real video
- ✅ F4. Trending audio attach (`finish.attach_audio`, optional original bed) + `finish.jumpcut` (silence removal)
- ✅ F5. **Repurposer** — Hole AI `buildVideoRepurposeFilter` (crop/rotate/zoom/eq/unsharp/noise/hflip) + exiftool + map_metadata; VERIFIED. `repurpose_copies(n)` for per-platform variants
- ✅ F6. Per-platform export specs (IG / X / Threads)
- ✅ F7. **Post FX** — authentic-look grade + optional ElevenLabs voice-change (`elevenlabs/voice-changer`); VERIFIED
- Order: upscale → post_fx → captions(if provided) → repurpose → export. All reuse Hole AI's exact filters/font.

## G. Carousels (separate feature)
- ⬜ G1. Carousel scrape + per-slide recreate
- ⬜ G2. Per-slide identity QC
- ⬜ G3. Carousel assembly + caption

## H. Orchestration & execution
- ✅ H1. `/recreate` execution glue (`core/pipeline.py`, built + dry-run tested)
- 🟡 H2. `/batch` fan-out — agent-orchestrated (pipeline supports it; fan-out is Codex-driven)
- 🟡 H3. Subagent orchestration — agent-orchestrated
- ✅ H4. Lane concurrency limits (config)
- ✅ H5. Retry + reroute-on-failure (`agent.execute` — retries_per_reel + mode reroute)
- ✅ H6. Gates (spend gate in pipeline dry-run + agent; pre-spend QC in `core/qc.py`)

## I. Cost & controls
- ✅ I1. Balance read (works)
- ⬜ I2. Pre-run cost estimator
- ⬜ I3. Per-run budget cap
- ⬜ I4. Draft/final quality toggle (fast vs full Seedance)

## J. State & memory
- ✅ J1. `competitors.json` baselines (scaffold)
- ✅ J2. `formats.json` taxonomy (scaffold)
- ⬜ J3. `history` of what we made
- 🟡 J4. `outputs/` versioning (never overwrite)

## K. Browser bridge (Layer 2) — UPLOAD WALL SOLVED (3 routes)
- ✅ K1. Hole AI bridge APPLIED — additive env-gated HTTP relay in `main.js` (backed up, syntax-valid,
  inert unless `HOLEAI_BRIDGE_PORT` set) → scrape / AIO / kling-job-status. Full MC pipeline via
  inbox folder-drop (`browser_bridge.drop_to_holeai_inbox`).
- ✅ K2. **Playwright driver** (`clients/playwright_driver.py`) — `set_input_files()` uploads ANY
  local file (beats the extension limit); persistent profile (login once), drives system Chrome.
  Kling MC + GPT-web-with-refs.
- ✅ K3. Reference image gen via WaveSpeed API (no browser upload at all) — already in `stage0`.
- ✅ K4. Refusal handler + human escalation (in browser_bridge).
- Extension stays for prompt-only lanes (Kling 3.0 t2v, GPT t2i — both proven live).

## L. Feedback loop
- ⬜ L1. Posting (manual/assisted)
- ⬜ L2. Performance capture (our posted reels)
- ⬜ L3. Feed performance back into `formats.json`

## M. Portability & packaging
- ✅ M1. Setup bootstrap script (`setup.ps1`)
- ✅ M2. `local.config.json` (machine-specific paths out of shared config)
- ✅ M3. Portability checklist (`PORTABILITY.md`)
- ✅ M4. Browser session re-login guide (in PORTABILITY.md + /onboard)

## O. Dashboard — SET ASIDE (pivoted to chat-native agent)
- Built + working (`dashboard/`, Tabler UI) but scrapped in favor of the chat agent below.
  Files remain; safe to delete. Not the interface anymore.

## P. Automated Reels Agent (chat-native) — NEW ✅
- ✅ P1. `core/agent.py` — one-prompt cycle: research (scan+study) → plan → gate → execute → report
- ✅ P2. `/agent @handle` command + agent operating mode in AGENTS.md (autonomous, decision-first)
- ✅ P3. Budget gate — plans within cap, skips over-budget reels, one spend approval per cycle
- ✅ P4. Anti-repeat (skips history) + resilient (falls back to downloaded reels w/o IG cookie)
- ⚠️ P5. Economics blocker — full direct-copy ≈ $0.44/sec; a 13s reel ≈ $5.57 > current balance

## Q. Learnings from external skill packs (mined 6 UGC/content packs) — NEW
- ✅ Q1. `core/promptcraft.py` — realism markers + identity/styling separation + platform camera
  (systematic anti-AI-gloss; distilled from ugc-decoder/ugc-builder/gpt-image-prompt/content-visual)
- ✅ Q2. `core/hooks.py` — multi-hook generator (make 5, pick strongest) — the scripting layer we lacked
- ✅ Q3. `/study` analysis schema upgraded — hook_style, scroll_stop_reason, cta, pacing
- ✅ Q4. Carousel slide prompt upgraded with realism markers
- ✅ Q5. Built: pre-spend confidence QC (`core/qc.py`), jump-cut editing (`finish.jumpcut`),
  one-reel→carousel auto-variant (`carousels.carousel_from_reel`). (narrative prompting/skill-routing = minor, in prompts)
- Full synthesis: [LESSONS.md](LESSONS.md)

## N. Config & knowledge (foundation)
- ✅ N1. AGENTS.md brain
- ✅ N2. SOP.md (with ❓ open items)
- ✅ N3. Prompt bank (verbatim crown jewels)
- ✅ N4. Method rubrics
- ✅ N5. config.json (models, gates, orchestration, identity QC, finish chain)
- ⏳ N6. SOP ❓ fills (girl+captions prompt, caption tool, avatar def, routing tells, QC reject list)
