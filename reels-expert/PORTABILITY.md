# Portability — move reels-expert to another PC

The whole folder is self-contained. Copy it, run setup, redo the machine-specific bits below.

## Copy
Copy the `reels-expert/` folder. **Do NOT copy** (gitignored / machine-specific):
`.env`, `local.config.json`, `.browser-profile/`, `outputs/`, `competitors/`, `state/*.json` (unless
you want history), `.venv/`.

## On the new machine
```powershell
cd reels-expert
powershell -ExecutionPolicy Bypass -File setup.ps1   # venv, deps, ffmpeg check, .env/local.config from examples
pip install playwright                                # driver for the GPT web + Kling Motion Control lanes (system Chrome, no download)
# install the official CLIs the generation lanes shell out to (core/gen_cli.py):
npm i -g @wavespeed/cli @kling/cli                    # WaveSpeed (Seedance/edits/upscale) + Kling (creative/talking-head)
```

## Redo these (per-machine, can't travel)
1. **API keys** → `.env` (or run `/onboard`): `WAVESPEED_API_KEY`, `GEMINI_API_KEY`.
2. **Machine paths** → `local.config.json`: `model_identity_set`, `avatar_library`, `holeai_dir`,
   `holeai_automation_root`, `holeai_inbox_folder`, `holeai_review_folder`.
3. **CLI + browser logins** (sessions never transfer):
   - `kling login` — Kling CLI (creative / talking-head video-gen; membership credits).
   - WaveSpeed CLI reads `WAVESPEED_API_KEY` from `.env` (set in step 1) — no separate login.
   - `python clients/playwright_driver.py login gpt` — GPT faceswap stays on the web lane
     (AdsPower 'ChatGPT-gen' + Playwright), then set `browser_lanes.playwright_enabled: true`.
4. **IG cookie** → export a Netscape `.txt`, set `browser_lanes.instagram_cookie_file`.
5. **Hole AI** (if used): install it on the new machine, log into Kling inside it, launch with
   `HOLEAI_BRIDGE_PORT=8791` for the bridge. Add the `main.js` bridge block (see `bridge/HOLE_AI_ADDITIONS.md`)
   or copy the patched `main.js` if same version.
6. **Teeth/Smile reference per avatar** — copy the reference images; Kling element creation needs them.

## Verify
```powershell
python onboard/onboard.py        # readiness report — everything OK/MISSING
```
When it says "v1 ready: YES", run `/scan @handle` → `/study` → `/recreate` (or `/agent`).
