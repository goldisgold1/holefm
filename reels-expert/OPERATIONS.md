# Reels Expert — Operations Runbook (turnkey)

The system is built, tested (`python verify.py` → 15/15), and de-risked. This is the single doc to
go from "built" to "running live." Everything below the line needs nothing more from a developer —
only the operator inputs in step 0.

## 0. The only things that gate live operation (operator, one-time)
1. **WaveSpeed CLI login** — authenticate the `wavespeed` CLI. All Seedance video, image edits,
   and upscale run through it (`core/gen_cli.py`, `wavespeed.transport='cli'`), balance-capped by
   BudgetGuard.
2. **Kling CLI login** — authenticate the `kling` CLI (`kling.dispatch='cli'`) for creative +
   talking-head video-gen on membership credits (account = Ultra, ~26k credits; flat, no dollar cap).
3. **GPT-web login** (GPT faceswap STAYS web — cheaper + less filtered than the gpt-image API) —
   sign into the AdsPower `ChatGPT-gen` profile that the Playwright lane drives.
4. **Kling Motion Control login** — MC is the ONLY lane still on the browser/Hole-AI relay
   (`core/kling_mc.py`), since the kling CLI has no video-driven motion-control command; sign into
   the Kling window it drives.
5. **Instagram cookie** — export a Netscape `.txt` (like `X cookie.txt`), set
   `browser_lanes.instagram_cookie_file` in `local.config.json`.
   Then set `browser_lanes.playwright_enabled: true`.

## 1. What runs WITHOUT any of the above (works today)
- **`/scan` outlier math**, **`/study`** Gemini analysis + clustering, **`/agent`** planning.
- **Seedance** faceswap (direct-copy + storyboard), **upscale**, **captions**, **repurposer**,
  **post-fx**, **audio attach**, **jump-cut**, **carousels**.
- **Stage 0 image-to-image** via the WaveSpeed CLI (`wavespeed run <model> --json`: grok
  breast-enhance, wan outfit, nano faceswap, etc.) — upload + edit, identity preserved. PROVEN live.
- **GPT faceswap** via the AdsPower `ChatGPT-gen` profile + Playwright (web, not an API/CLI lane).

## 2. What each operator input unlocks
- Kling CLI login → **creative + talking-head video-gen** (membership credits, flat).
- Kling MC login → **Motion Control**, the only lane still on the browser/Hole-AI relay.
- GPT-web login → **GPT faceswap with uploaded reference pics** (the WaveSpeed CLI covers the rest).
- IG cookie → **live `/scan`** on real competitors.

## 3. Daily loop (once step 0 is done)
```
/agent @competitor1 @competitor2        # scan -> study -> plan -> (approve spend) -> recreate -> report
# or step by step:
/scan @handle    ->   /study   ->   /recreate 3,7   (or /batch)   ->   post (manual)   ->   /measure
```

## 4. Cost reality
- Seedance direct-copy ≈ $0.44/sec (40s reel ≈ $7); image edits ≈ $0.07; upscale ≈ $0.05.
- BudgetGuard blocks any run over `orchestration.run_budget_cap_usd` or the WaveSpeed balance.
- Motion Control runs on your Kling subscription (flat) — cheapest for volume.

## 5. Remote control
- Live: Chrome Remote Desktop / RustDesk into this PC from your phone.
- Hands-off: schedule a daily `/agent` run (ask Codex to wire it) — reviews come to you.
- The browser lanes (GPT-web faceswap, Kling Motion Control) need this PC awake + logged in;
  the CLI/headless lanes (Seedance + Kling video) run anywhere, incl. the VPS.

## 6. Safety / boundaries baked in
- Never auto-posts to your accounts (L1 is manual by design).
- Never types your passwords (you log in; the session persists).
- Spend gate before every paid generation.
- Hole AI `main.js` bridge is additive + env-gated (`HOLEAI_BRIDGE_PORT`) + backed up.

---
**Status:** code + docs complete and test-passing. Live operation begins the moment step 0 is done.
