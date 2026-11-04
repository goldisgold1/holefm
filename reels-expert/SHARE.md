# Sharing Reels Expert to another PC

The clean, shareable package is **`dist/reels-expert-share.zip`** — it excludes all secrets, API
keys, this machine's paths, browser logins, and generated content. Nothing personal ships.

## What's IN the share
- All code (`core/`, `clients/`, `onboard/`), the project `AGENTS.md`, and the native Codex
  `reels-expert` skill with its command references.
- Prompts, methods, config (machine-agnostic), docs, `setup.ps1`, `test_all.py`, `verify.py`.
- `.env.example` + `local.config.json.example` (templates to fill in — no real values).
- Empty state scaffolds (no scraped data / history / elements).

## What's NOT shared (stays on your machine)
`.env` (keys) · `secrets/` (IG cookie) · `local.config.json` (your paths) · `.browser-profile/`
(logins) · `outputs/`, `competitors/` (your generated content + scraped reels).

## Prerequisites (install these on her PC FIRST — before unzipping)
reels-expert runs by executing code and driving the browser, so it needs **Codex**:
1. **Codex desktop or CLI** — this runs Python, ffmpeg, file operations, browser control, and
   the native `reels-expert` skill. Copy the skill into `~/.codex/skills/reels-expert`.
2. **Python 3.8+** — the engine (`core/`, `clients/`).
3. **ffmpeg** — captions, upscale, repurpose, post-FX (`winget install Gyan.FFmpeg`).
4. **Hole AI** installed + logged into Kling — required for the Kling Motion Control lane
   (element creation + upload happen inside Hole AI). The Seedance + GPT-web lanes work without it.
5. Her **own** WaveSpeed + Gemini API keys, and her **own** Instagram cookie (for `/scan`).

## Setup on her PC (fresh machine)
1. Unzip `reels-expert-share.zip` anywhere.
2. `powershell -ExecutionPolicy Bypass -File setup.ps1` — venv, deps, ffmpeg check, copies the
   `.example` files to real ones.
3. Open the folder in Codex and ask it to run the **onboard** workflow — it walks her through:
   - her own WaveSpeed + Gemini API keys (live-validated),
   - her machine paths → `local.config.json` (avatar library, Hole AI dirs, identity set),
   - her IG cookie + browser logins.
4. `python test_all.py` — 59-check self-verify (no spend). All PASS = ready.
5. She needs her own: WaveSpeed/Gemini keys, Hole AI install (for Kling), IG cookie.

## Native Codex skill
Install the `reels-expert` folder under `~/.codex/skills/`. Its `references/commands/` directory
contains the former slash-command workflows as native skill references.

## To rebuild the share zip after changes
`python -c "import shutil; ..."` — or ask Codex to rebuild the package.
The zip is regenerated into `dist/` (gitignored).
