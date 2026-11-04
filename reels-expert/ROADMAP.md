# Reels Expert — Build Roadmap (what's left to finish)

Status legend: ✅ done · 🔨 build next · ⏳ needs operator input

## Already done ✅
- Folder structure, AGENTS.md brain, SOP.md, verbatim prompts, method rubrics.
- Slash commands (~15 in the native skill's `references/commands/`): `/agent`, `/batch`, `/carousel`, `/collect`, `/dashboard`, `/home`, `/insights`, `/landscape`, `/market`, `/measure`, `/niche`, `/onboard`, `/recreate`, `/scan`, `/study`.
- WaveSpeed + Gemini clients (import-verified).
- Keys retrieved + validated (Gemini `gemini-3.1-pro-preview`; WaveSpeed live).
- **Proven live:** Gemini reel analysis; Seedance 720p faceswap → output saved.
- Model catalog + 720p→upscale policy (`bytedance/video-upscaler`) wired.
- Cost reality: Seedance t2v-refs = **$2.30 / 5s / 720p**.

---

## The finish-it-up list (priority order)

### 1. 🔨 Recreate/batch execution glue  — CRITICAL PATH
Make the documented `/recreate` + `/batch` actually RUN the chain, not by hand:
route → Stage 0 pic → build per-lane payload → gen → chain segments → upscale → save.
The clients exist; this is the connective `pipeline.py` that reads config, picks the model
per lane, fills `seedance_payload_defaults`, and writes `outputs/<job>/`.
→ Turns "Codex ran a script manually" into a real command. **Do first.**

### 2. 🔨 Instagram scraping wiring  — CRITICAL PATH (front of funnel)
`/scan` describes scraping but isn't wired to a working IG source that returns per-reel
plays/likes. Connect one: Hole AI IG Cloner profile scrape, gallery-dl, or an apify-style
pull, through an AdsPower burner. Output: `competitors/@handle/` + metadata json.
Without this, `/scan` and `/study` can't run on real competitors.

### 3. 🔨 Finish chain
upscale (✅ helper done) → multi-segment stitch (ffmpeg, last-frame→first-frame) →
caption burn (⏳ tool TBD) → repurposer (hash-bust/EXIF/mirror — reuse Hole AI) →
per-platform export (IG/X/Threads specs). Makes outputs post-ready.

### 4. 🔨 Cost controls  — cheap to add, high value given $2.30/gen
Pre-run cost estimate + per-run budget cap + draft/final toggle
(`seedance-2.0-fast` for drafts, full for finals). Never silently burn balance.

### 5. ✅ Generation moved to official CLIs — DONE (browser bridge no longer the gen path)
Generation now runs through official CLIs via `core/gen_cli.py`, not an Electron/Hole AI relay:
- **WaveSpeed CLI** (`wavespeed run <model> --json`) drives Seedance video (keep/replace/storyboard,
  i2v + t2v-refs), image edits (grok/wan/nano faceswap), and upscale. Live path = `gen_cli.wavespeed()`
  = `CliWaveSpeed`, a drop-in `WaveSpeedClient` subclass (`wavespeed.transport='cli'`; `'http'` reverts to
  `clients/wavespeed_client.py`). Dollar-capped by `BudgetGuard` + live balance.
- **Kling CLI** (`kling image_to_video --omni --poll`, membership credits) drives Kling creative/talking-head
  video-gen (`kling.dispatch='cli'`). Flat membership, no dollar cap — the CHEAP volume lane, proven live.
- **GPT faceswap stays WEB** (AdsPower `ChatGPT-gen` profile + Playwright) — cheaper + less filtered than the API.
- **Kling Motion Control is the ONLY remaining browser lane** (`core/kling_mc.py` / Hole AI relay), because the
  Kling CLI has no video-driven motion-control command.
Lanes run in PARALLEL up to per-lane concurrency caps in `core/genpool.py` (seedance 5, gpt_web 3, kling_web 3,
kling_mc 2) — no serial browser queue.

### 6. 🔨 Stage 0 full automation + Identity QC gate
Ref-pic factory: avatar-library select + Wan outfit edit + Grok enhance (API, works) and
the GPT-web path (needs #5). Wire it so `/recreate` auto-produces the identity pic.
**Includes the Identity QC gate (hard stop):** every generated/edited ref pic is scored against
her identity set (face-embedding similarity + Codex vision) before it proceeds; fail → regen,
stuck → escalate. Needs: her canonical image collection (`config.assets.model_identity_set`) +
a face-embedding checker (reuse Hole AI face tooling if available). QC after EVERY edit, since
an outfit/enhance pass can drift the face.

### 7. 🔨 Portability packaging  — "give it to the other PC"  (DO LAST)
- `setup.ps1` bootstrap: venv, pip install, ffmpeg check, `.env` from example.
- Move machine-specific paths out of `config.json` into a gitignored `local.config.json`
  (asset dirs, Hole AI automation root) so the shared config is clean.
- `PORTABILITY.md` checklist: what to redo on a new machine =
  (a) paste keys into `.env`, (b) set asset paths in `local.config.json`,
  (c) re-login browser sessions (Kling/GPT/AdsPower — NOT portable),
  (d) install Python + ffmpeg.
- Then it's clone-and-go: copy folder (minus `.env`/`outputs`/`.venv`), run setup, launch.

---

## Needs operator input ⏳ (not code — your knowledge)
Fill the ❓ in SOP §7: girl+captions Kling prompt, caption-burn tool, avatar definition,
talking-head routing tell (MC vs Seedance), QC reject list, `XXXX`/`DESCRIBE CONTEXT` examples.

---

## Milestones
- **v1 (API-only autopilot):** items 1 + 2 + 3 → scan IG → study → Seedance recreate → upscale → post-ready. No browser lanes.
- **v2 (cheap volume):** + item 5 (CLI migration) → Kling CLI lane online (flat membership), costs drop.
- **v3 (portable + hands-off):** + items 4, 6, 7 → cost-safe, full Stage 0, ships to other PC.
