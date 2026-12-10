---
name: hole-steer
description: Live visual steering cockpit for hole.fm (CEO-only). Use whenever Vincent wants to inspect Bird's-Eye 15-station funnel maps, Open Desire Truth Boards & Market Desire Stacks, browse 145-model deduplicated outfits/hair/US cues, preview and shape live IG 3x3 profile grids, highlights, bios, and draft carousels, edit scarlettroses.com bridge link pages live, direct Model Birth Face/Body/Hair studios & compatible Starting Desires, or steer Stage A 2-Round Compatible Stack routing & A/B campaigns inside Antigravity.
---

# Hole.fm Live Steerer (`hole-steer`)

Use the `hole-steer` MCP App (`hole-steer_steer`) whenever Vincent wants to visually inspect, compare, or steer Scarlett Rose (M1) or Draft models (M2+) inside Antigravity's Side Pane or Global view.

## When to Open Each MCP App Tool

All 6 tools open the interactive **Hole.fm Live Steerer** cockpit (`ui://hole-steer/cockpit.html`) directly on the requested workspace:

1. **`steer_birdseye(model="M1", tab="map")`** (`aux_pane`)
   - **Use when:** Checking the 15-station Bird's-Eye funnel map (`tab="map"`), unified Reels/Carousels/A/B tests (`tab="tests"`), **Open Desire Truth Board** (`tab="desires"` — Auto-Discovered Market Desire Stacks `STK-*` filterable cards, 2-Sided Truth Ladder with CEO money, and Self-Born Emerging Desires), 14-day Stories rotation (`tab="stories"`), or open CEO decisions & archive queue (`tab="decisions"`).

2. **`steer_persona_visits(model="M1", tab="outfits", scope="all", creator="", q="")`** (`aux_pane` + `global`)
   - **Use when:** Picking outfits from the 145-model deduplicated market catalog (`tab="outfits"`), experimenting with hair crops & generations (`tab="hair"`), or checking empirical US audience lift / negative cues (`tab="cues"`).
   - **Supports:** All-145-models searchable creator filter, visual outfit deduplication (`dedup=true`), all-models spread (`diverse=true`), and 1-click **Save to Wardrobe**.

3. **`steer_profile_grid(model="M1", account="", tab="grid")`** (`aux_pane`)
   - **Use when:** Shaping `@scarlett.isz.rose`, `@scarlett.rose.i`, or `@scarlett_2_rosie`'s live IG 3×3 profile grid, simulating where a draft or market carousel lands in slot `#1`, `#2`, or `#3`, editing Highlight titles/covers/order, or updating Bio & Link CTA.

4. **`steer_bridge_page(page_id="scarlett-isz-rose")`** (`aux_pane`)
   - **Use when:** Previewing or editing any of the 10 live `scarlettroses.com` bridge pages (`scarlett-isz-rose`, `example`, `fb1`, etc.), toggling `enabled` / `18+` / `Human Check` / `Anti-Bot` protections, or checking 7d Telegram Funnel KPIs (`Bio Visits -> Card Clicks -> TG Joins -> DMs`).

5. **`steer_model_birth(model="M2", slot="face")`** (`aux_pane`)
   - **Use when:** Directing Face, Body, or Hair concepts for a new Draft model (`M2+`) or Hair-only variations for live `M1`, AND picking 2–3 **Starting Test Desires** using **1-Click Load Proven Market Stack** (`STK-*` from the 54-creator co-occurrence matrix), live per-card **Compatibility Pills** (`✓ Stacks well`, `⚠ Thin`, `✕ Clash/Unproven`), and **Stack Coherence Warning** checks.
   - **Note:** `Face` and `Body` are hard-locked on live `M1` (Scarlett); switch to `slot="hair"` or a Draft model (`M2+`) for Face/Body work.

6. **`steer_stage_a(model="M1", tab="stage_a")`** (`aux_pane`)
   - **Use when:** Reviewing Stage A vertical outlier lanes & the **2-Round Desire → Format Compatible Stack Router** (`tab="stage_a"` — highlights **Stacked Winning Desires** when 2+ starting desires pass Round 1, enforces strictly market-proven distinct Round 2 formats `>=14` usable / `>=5` creators with zero invented formats, and surfaces `compatible_next_desires` fallback hints) or comparing A/B Campaign arms (`tab="ab"` — Median/Avg Views, Skip %, Watch, US %, PVR %, Mature 48h, pasting IG Reel URLs, locking winners, archiving).

## Interactive Co-Steer Workflow (Side Pane + Selection Tray)

1. Open the relevant `steer_*` tool so the cockpit renders in the Side Pane alongside chat.
2. Let Vincent browse, filter, preview grid slots, or compare takes directly in the UI.
3. Ask Vincent to click **Pin** / multi-select items into the bottom **Co-Steer Selection Tray** and press **Send Selection to Agent** when ready.
4. When his tray payload arrives in chat/context, summarize the pinned picks concisely, confirm any live mutation before executing (unless he already clicked a live-save button in the UI), and chain the next step (e.g., queueing a wardrobe pack, locking a carousel, or updating a bridge page).

## When to Use `generative_ui` Instead

- For **quick 2-item side-by-side comparisons**, a compact KPI delta card, or a simple 1-turn decision matrix where full 145-model browsing or live form editing is unnecessary, use a lightweight `generative_ui` `<agent-embed>` widget inline in chat instead of opening the full cockpit.
- For **multi-asset browsing, live 3×3 grid simulation, image generation, or live bridge/profile writes**, always open the `hole-steer` MCP App.

## Model Birth & Launch SOP (`model-launch-god`)

- **Always follow `model-launch-god` (`C:\Users\Administrator\.gemini\config\skills\model-launch-god\SKILL.md`)** end-to-end whenever birthing, prepping, or launching any new model (`M2+`): Phase 1 Positioning/Desire Stack + Pinterest-first scrape → Phase 2 Higgsfield-only neutral Feminine Face lock → Phase 3 `gpt_image_2_6` 5-panel body sheet + waist-up selfie `identity.jpg` + `BC-0N` → Phase 4 Pre-made 6-carousel Try-Stack via `carousel-god` (`R-CAROUSEL-BG-SWAP`, stored in `state/premade_carousels.json`) → Phase 5 Bio/CTA, 4 Cover Highlights, 6 `look_library.json` outfits + `persona_versions`, Staged Bridge Page (`rev #`) → Phase 6 Urgent Elle/Rosie handoff (transfer spare US IG account OR create new one) + 60-second Go-Live queueing.
- **Always scrape Pinterest + view-ranked market creators FIRST** before generating any new Draft model (`M2+`) face, hair, styling, or body concepts from scratch — audit candidates coldly against Vincent's `Niching Theories` / `02_model_face.md` feminine-face rules (heart/oval thirds, tiny rounded chin, tall forehead, soft cheeks, slim cute nose, big dark almond eyes, flat/neutral-to-downward passive brows with clear eye–brow gap, full lips) and strip out Snapchat/TikTok smoothing filters in favor of raw unedited iPhone skin pores.
- **Always generate strictly on Higgsfield (`higgsfield_higgsfield` MCP using ONLY `gpt_image_2_6` or `nano_banana_2_1`, NEVER WaveSpeed and NEVER `soul_2`)** with 100% calm neutral closed-mouth resting expressions for canonical identity refs (`face_close.jpg` -> `identity.jpg` + 5-panel `body_sheet.png`), then sync into `M2+` Model Birth Studio.

## Strict Safety Locks

- **CEO-only:** Every gateway route requires Vincent's CEO token (`cos.token`). Never expose or proxy `hole-steer` data or actions for Elle/COO or non-CEO contexts.
- **No silent IG posting:** Never silently publish, post, or schedule live Instagram Reels/Carousels/Stories without explicit confirmation from Vincent.
- **Live `M1` Face & Body hard lock:** Never attempt to mutate or overwrite live `M1` (Scarlett) `face` or `body` slots — only `hair` is mutable on `M1`; full `face`/`body`/`hair` birth is for Draft models (`M2+`) only.
- **Always confirm revision # on live bridge saves:** After any `scarlettroses.com` bridge page save, explicitly report the returned live revision number (e.g., `Saved live · rev 39`) and which page was updated.
