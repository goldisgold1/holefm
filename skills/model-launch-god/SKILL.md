---
name: model-launch-god
description: >-
  End-to-End New AI Model Birth & Pre-Made Launch Skill (v1.1 — forged on M2 Vivian, Dec 9–10 2026).
  Use whenever Vincent asks to birth, create, prep, or launch a new model (M2, M3+), pre-make her
  6-carousel IG grid + Persona Visits outfits/backgrounds/US cues + locked voice ref + Reel worker
  profile + city Daily Stories + Bio/Highlights/Bridge + HoleAI/PPV/TG monetization + Pixel 9 user
  profile before or as her IG account opens up.
---

# Model Launch God (`v1.1` — Birth-to-Live Multi-Model Playbook)

This is the canonical 6-Phase SOP for birthing, pre-making, and launching every new AI model (`M2+`) on **hole.fm**, forged live during `M2` Vivian's launch (Dec 9–10 2026) and updated with the full pre-launch completeness gate so zero assets or backend pieces are missed.

---

## Hard Bans (Permanent — Never Violate)
1. **NEVER generate faces or carousels from scratch:** Always scrape real Pinterest aesthetic boards + view-ranked market creators first for faces; carousels strictly copy proven real-market Try-Stack poses via `carousel-god` (`R-CAROUSEL-BG-SWAP`).
2. **Higgsfield MCP ONLY for Model Birth & Carousels:** Use `gpt_image_2_6`, `nano_banana_3`, `nano_banana_2_1`, and `seedream_v5_pro` (`is_inpaint: true`, `count: 1`). **NEVER** use WaveSpeed, **NEVER** `soul_2`, **NEVER** `seedream_5_5`.
3. **NEVER write `"sleepy"` in eye prompts** (violates Big Almond Eyes feminine rubric) and **NEVER** over-correct to startled wide bug-eyes.
4. **NEVER mutate live `M1` (Scarlett) `face` or `body` slots:** Only `hair` is mutable on `M1`; full Face/Body birth is strictly for Draft models (`M2+`).
5. **NEVER put raw Stacked links in IG Bio/CTA:** Bridge link only (`scarlettroses.com/<slug>` or model domain).
6. **ALWAYS confirm `page_id` + returned `revision` # (`rev N`)** after any live `bridge_admin.save_config` save.
7. **NEVER silently post to Instagram or flip `slot_plan.json` ON for a new model** without Vincent's explicit OK and credit check.

---

## Phase 1 — Positioning, Compatible Desire Stack & Pinterest-First Scrape
1. Define a distinct contrast vs existing models (unique US city/world, ethnicity/archetype, hair color/style, signature jewelry) so models never cannibalize each other.
2. Open `steer_model_birth(model="M<N>", slot="face")` and load **2–3 compatible Starting Desires** (`STK-*` from the Creator Co-Occurrence Matrix — Round 1 tests 1 format per desire; Round 2 expands passing desires into distinct market-proven formats).
3. Scrape real Pinterest aesthetic boards + view-ranked market creators FIRST (or inspect Vincent's uploaded Pinterest refs via `read_file`). Strip out Snapchat/TikTok smoothing filters in favor of raw unedited iPhone skin micro-pores.

---

## Phase 2 — Feminine Face Lock (`face_close.jpg`)
1. Generate ~9 neutral-expression candidates on Higgsfield (`gpt_image_2_6` / `nano_banana_3`), **100% calm neutral closed-mouth resting expression**, raw iPhone realism.
2. Coldly audit candidates against Vincent's `A.I_OFM_Marketing_(21).pdf` / `02_model_face.md` feminine-face rubric:
   - Balanced heart/oval facial thirds, tiny rounded chin, tall forehead, soft cheeks, slim cute nose;
   - **Big horizontally-long dark almond eyes** with subtle upper tightline & curled natural lashes (never `"sleepy"`, never startled bug-eyes);
   - Flat/passive brows with clear eye–brow gap, full soft matte lips, natural visible skin pores.
3. Run 1 master comparison (rubric + market) → pick top winner → generate **no-makeup bare-skin base** → pass bust/upper silhouette through **`seedream_v5_pro` (`is_inpaint: true`, `count: 1`)** → run 1 final realism lock pass through **`nano_banana_3`** → save as `/var/lib/story-images/refs/M<N>/face_close.jpg`.

---

## Phase 3 — 5-Panel Body Sheet (`body_sheet.png`), Waist-Up Selfie (`identity.jpg`) & Brand Core (`BC-0N`)
1. **5-Panel Reference Sheet (`body_sheet.png`):** Generate strictly in **`gpt_image_2_6`** (keep retrying `gpt_image_2_6` until all 5 panels have clean, consistent proportions).
2. **Canonical Identity Selfie (`identity.jpg`):** Generate a natural waist/hip-up **selfie** (zoomed-out casual selfie framing — NOT an awkward studio full-body!) via `gpt_image_2_6` / `nano_banana_3` + `seedream_v5_pro` (`is_inpaint: true`) bust lock so `face_close.jpg` and `identity.jpg` match 1:1.
3. **Register Model & Verify Multi-Model Refs on Main VPS:**
   - Upload `{face_close.jpg, identity.jpg, body_sheet.png}` to `/var/lib/story-images/refs/M<N>/` (`0644`).
   - Register `BC-0N` in `/home/admin/reels-expert/state/brand_cores.json` and `M<N>` (`status: "draft"`, `brand_core: "BC-0N"`, `hair_words`, `hair_avoid`, `offer`, `workshop.starting_desires`) in `/home/admin/reels-expert/state/models.json`.
   - Verify live: `models.identity("M<N>")["ready"] == True` AND `face_gemini.locked_pictures("M<N>")` returns `2` images with `err == ""` (immediately unlocks Gemini Machine Reviewer face & body checks for `M<N>`!).
4. **Locked Home Base & City Plates:** Stage locked Home Base Bedroom (`home_bedroom.jpg`), Home Base LHD Car (`home_car.jpg`), and 4–6 real unedited city plates in `/var/lib/story-images/refs/M<N>/` (Main VPS) AND `/data/OpenBot/Shared/carousel-bg-plates/M<N>/` (Bot VPS container), AND register them as active `family: "background"` entries in `/home/admin/reels-expert/state/look_library.json` (matching `M1`'s 6 active backgrounds).
5. **Locked Voice Reference (`@Audio1` / ElevenLabs / Wan 3.0):**
   - Audition 2–3 natural voice takes via the `elevenlabs` skill (`eleven_v4` / `eleven_v3`) matched to her age, city, and archetype, and get Vincent's pick.
   - Save her locked voice sample to `/var/lib/story-images/refs/M<N>/voice_ref.mp3` (Main VPS) and record `voice_id` + `voice_ref` in `state/models.json` and `state/brand_cores.json` so Wan 3.0 `@Audio1` stays consistent across every Reel.
6. **Dedicated Reel Worker Creator Profile (`<name>_bc0<N>.md`):**
   - Author `/home/admin/reels-expert/scripts/god-reels-v5.2/<name>_bc0<N>.md` (parity with `scarlett_bc01.md`) covering her locked identity refs, hair/jewelry locks, body proportions, voice ID, Home Base scenes, and wardrobe IDs, and sync it to Bot VPS so `reel-worker` / Producer never falls back to `M1`.

---

## Phase 4 — Pre-Made 6-Post IG Grid via `carousel-god` (`state/premade_carousels.json`)
1. Open `steer_profile_grid(model="M<N>", tab="grid")` → browse **Market Carousels** (strictly model-isolated, zero `M1` leaks).
2. Have Vincent click **`+ Try on Grid`** to pick his 6 exact market carousels (`save_try_stack` persists the Try Stack automatically).
3. Produce **ONLY those exact 6 Try-Stack market carousels** following `carousel-god` (`R-CAROUSEL-BG-SWAP`):
   - **Stage 3A:** `nano_banana_3` (`2k`, `thinking_level: "high"`) or `gpt_image_2_6` pose+outfit copy + Human Scene-Aware Continuity (NSFW swimwear fallback → `gpt_image_2_6` / `seedream_v5_pro`, never alter pose/outfit).
   - **Stage 3B:** Mandatory `seedream_v5_pro` (`is_inpaint: true`, `count: 1`, `2k`) bust/silhouette lock on every front-facing slide.
   - **Stage 3C:** **Real-Plate Background Swap** using locked Home Base Bedroom/Car or real unedited city plates + Slide 1 World-Anchor chaining + unified relighting & contact shadows (zero competitor props, zero AI slop).
   - **Cold 3-Way Visual QA:** Inspect `Source | Stage 1 Faceswap | Final Original BG` via `read_file` for every slide.
4. Package slides (`0644`), `source_analysis.md`, and `manifest.json` under `/var/lib/dot-bridge/artifacts/<job_id>/` and register all 6 in `/home/admin/reels-expert/state/premade_carousels.json` (`model: "M<N>"`, `account: ""`, `premade: true`, `bg_swapped: true`, `needs_media_both: true`). They wait safely as account-less premades until her IG account opens up.

---

## Phase 5 — Persona Visits, Profile Shell, Daily Stories & Staged Bridge Page (Before Account Arrives)
Complete all 6 items BEFORE asking Elle for the IG account so launch day takes 60 seconds and nothing is half-baked:
1. **Interactive Persona Visits Sign-Off (`steer_persona_visits`) — NEVER Auto-Stub Without Vincent:**
   - Open `steer_persona_visits(model="M<N>")` so Vincent personally picks her real outfits, hair cues, and US cues from the 145-model market (never silently leave `by: null` auto-seeded outfits as final!).
   - Register **BOTH** her **6 active outfits** (`LK-m<n>...`, `"model": "M<N>"`, `"family": "outfit"`, `"status": "active"`, `"image_status": "ready"`) **AND** her **6 active Home Base / city backgrounds** (`"family": "background"`, `"model": "M<N>"`, `"status": "active"`) in `/home/admin/reels-expert/state/look_library.json`.
   - Register `M<N>` in `/home/admin/reels-expert/state/model_looks.json` (`M1` parity) AND populate `workshop.persona` & `workshop.persona_versions` (`n=1`, `wardrobe`, `hairstyle`, `bio`, `bio_cta`, `highlights`, `avatar`, `look`, `locked`) in `state/models.json` so `reel_factory` (`R-SWAP`) never falls back to `M1`.
2. **Bio & Bio CTA:** Save via `birdseye_cockpit.api_profile_bio_save({"model": "M<N>", "bio": "...", "bio_cta": "..."}, "Vincent")`.
3. **4 Highlights WITH Real Cover Images:** Save 4 ordered highlights via `birdseye_cockpit.api_highlights_save` using base64 `data_url` from her own BG-swapped slides.
4. **City-Specific Daily Stories Scenery & Day-1 Story Masters:**
   - Add city-specific Pinterest scenery sources (e.g. San Diego/SoCal for Vivian, Miami for Scarlett) to `/home/admin/reels-expert/state/story_sources.json` and ensure `core/story_image_feed.py` has city-specific scenes & skin-tone suffix for `M<N>`.
   - Pre-make her initial Story masters (selfies, CTA selfies with face-safe `cta_box`, and city scenery) in `state/repost_pipeline.json` so she launches with active Story runway instead of `0` Stories.
5. **Staged Bridge Page & Domain Choice:**
   - Decide with Vincent whether she launches on a **dedicated model domain** (preferred so fans never see another model's name in her bio URL) or a `/<slug>` route on `scarlettroses.com`.
   - Upload avatar (`face_close.jpg`), banner, and main card photo via `bridge_admin.upload(...)`; clone `scarlett-isz-rose`'s `style`, `deeplink`, and `protection` (crawler blocking, strict IP check, geo blocklist) into `page_id="<slug>"` (`account_id: "m<n>_<slug>_pending"`, `enabled: False`); save via `bridge_admin.save_config(cfg)` and **confirm `page_id` + returned `revision` # (`rev N`)** to Vincent.
   - **Zero Placeholder Self-Loops on Go-Live:** Before flipping `enabled: True`, always replace any placeholder `destination_url` with her real Telegram Group `t.me/+...` invite link and populate `models["M<N>"]["destination"]` with her real Stacked / DropFans URL.
6. **Pre-Launch Completeness Gate (Check Every Box Before Calling a Model "100% Ready"):**
   - [ ] Face (`face_close.jpg`), Identity Selfie (`identity.jpg`), 5-Panel Body Sheet (`body_sheet.png`) + `face_gemini.locked_pictures("M<N>") == 2`
   - [ ] Vincent signed off `steer_persona_visits(model="M<N>")` (real outfits + US cues)
   - [ ] `look_library.json`: 6 active `M<N>` outfits + 6 active `M<N>` backgrounds + `model_looks.json` `M<N>` entry
   - [ ] Locked Voice Ref (`voice_ref.mp3` + ElevenLabs `voice_id`) & `<name>_bc0<N>.md` Reel worker profile
   - [ ] 6 BG-swapped Carousels (`premade_carousels.json`) + Bio/CTA + 4 Highlights with covers
   - [ ] City Pinterest scenery in `story_sources.json` + initial `M<N>` Story masters
   - [ ] Staged Bridge Page (own domain or `/<slug>`, `rev N` confirmed) + real destination URL ready
   - [ ] HoleAI Creator Persona + PPV Media Vault (tease → spicy → explicit) + Stacked/DropFans checkout + TG Premium Business Bot & Group

---

## Phase 5.5 — Monetization Backend: HoleAI Creator, PPV Vault, Stacked/DropFans & Telegram (`tg-accounts-1111`)
HoleAI already supports multiple creator Telegram accounts attached to **our single existing HoleAI Business Bot** (`/opt/holeai/app/server/telegram-sync.ts`, `tg-accounts-1111` — never edit `/opt/holeai` files directly):
1. **HoleAI Creator Persona & PPV Media Vault:**
   - Create her creator profile & chatting persona/prompt inside HoleAI UI (distinct voice/personality from `M1`).
   - Stock her **PPV media vault** (tiered tease → spicy → explicit sets matching her locked identity & world) and wire her **Stacked / DropFans** checkout URL into HoleAI and `state/models.json` (`destination`).
2. **Phone Number Scaling (`1 phone = 1 TG account`, ZERO plastic SIMs):** Use a permanent **`$5/mo` US carrier digital eSIM** (e.g. Tello custom No Data / 100 min + Free Texts; 10–15+ profiles stored on 1 phone — never cheap 1-time SMS burners or VoIP).
3. **Lock Sessions:** Turn on **Telegram 2FA Password** immediately and log her into **Telegram Desktop/Web inside an isolated AdsPower profile** as a 2nd session so future login codes arrive in-app.
4. **Telegram Premium + Business Chatbot (Zero New BotFather Bot Needed):**
   - Buy **Telegram Premium** on the model's personal TG account; set her name, `@handle`, and locked `face_close.jpg` avatar.
   - Go to *Telegram Settings → Telegram Business → Chatbots* → attach **our existing HoleAI Business Bot** with Reply enabled.
   - In HoleAI UI (`PUT /api/telegram/accounts/:userId`), assign her new `business_connection` to her `creatorId` and enable `18+` (`ageGate`) + `Live Send` — the bot immediately answers DMs in her name and sells blurred Stacked/DropFans `Unlock $X` PPVs.
5. **Model Telegram Group:** Create her Telegram Group, make her personal TG account **Admin**, pin 2–3 teaser photos from her premade carousels + *"DM me directly → `@handle`"*, and paste the `t.me/+...` invite link into her Bridge Page.

---

## Phase 6 — Elle/Rosie Account Handoff & 60-Second Go-Live Queueing Sequence

### Step 6A — Immediate Antigravity Cloud Rosie (COO) Handoff (Transfer Spare IG Account OR Create New US IG Account)
As soon as Phases 1–5 are complete (and **immediately** whenever any launch detail affecting Elle changes mid-prep — e.g., Pixel 9 user/VPN added, priority shift over another model, or hold final bio/bridge until Persona/domain is locked):
1. Resolve any superseded handoff note (`coo_handoff_note(op="resolve", note_id=...)`) and immediately add a fresh urgent `coo_handoff_note(op="add", priority="urgent", ...)` (which writes over HTTPS to `ai.holeacquisition.com/assistant-mcp` → `state/assistant_handoffs.json` for **Elle's Antigravity Cloud Rosie** `today_brief()["open_handoffs"]` across any PC/device — do **not** ping retired HoleBot `rosie`) instructing **Elle** to:
   - **EITHER transfer an existing spare US IG account into `<Model>`'s account OR create a brand-new US IG account**;
   - Set her `@handle`, avatar (`face_close.jpg`), Bio & CTA, Bridge link *(or explicitly note HOLD on bio/bridge if Persona/domain is still being finalized)*, and connect the account to Zernio/AdsPower;
   - Create a dedicated **Pixel 9 Android user profile + US VPN (`moe.nb4a`)** logged into her IG and send back the live `profile_id`, `@handle`, and `device_user` number to Vincent/COS.

### Step 6B — 60-Second Go-Live Activation (The Moment the IG Account Opens Up)
Once Elle hands over the live `profile_id`, `@handle`, and Pixel `device_user` (and Vincent gives credit/launch OK):
1. **Bind Account & Flip Model Live (`state/models.json`):**
   - Set `accounts[profile_id] = {"model": "M<N>", "handle": "@handle", "stage": "qualified"}` and flip `models["M<N>"]["status"] = "live"`.
2. **Register Pixel 9 Reader Entry (`C:\Users\Administrator\.holefm\pixel_reader\config.json`):**
   - Add `{account: profile_id, handle, device_user}` so Pixel US% & PVR reads work from Day 1 (required to judge Stage A!).
3. **Enable Bridge Page (`bridge_admin`):**
   - Set `account_id = profile_id`, plug in her live Telegram Group `t.me/+...` destination URL (verify zero self-loop!), set `enabled = True`, save via `bridge_admin.save_config(cfg)`, and **report `page_id` + `rev N`**.
4. **Queue All 6 Pre-Made Carousels onto Her New IG Account:**
   - Update all 6 jobs for `M<N>` in `/home/admin/reels-expert/state/premade_carousels.json` (`account = profile_id`) and register/enqueue them into `state/carousel_ready.json` / `carousel_autoqueue` (`needs_media_both: true`, `R-CAROUSEL-POST-GATE`, Machine Reviewer auto-decides) so all 6 carousels post onto her 3×3 IG Grid cleanly!
5. **Turn ON `slot_plan.json` for `M<N>`:**
   - Flip `models["M<N>"]["on"] = True` in `/home/admin/reels-expert/state/slot_plan.json`.
   - `reels-auto-tests.timer` + `core/peer_positioning.py` + `R-STAGEA-FIRST` automatically open the **Round 1 Desire × Format where similar-positioning high-performing peers crush** (e.g. `V-4` / `C2` POV Skits for `M2` Vivian, soft-prioritizing proven peer sources first while keeping 100% of vertical sources open; `max 1` concurrent Stage A per account, `max 3` total verticals per account, `1` vertical = `1` account, `3` Drop-Account triggers live) and sprint **6/6 Stage A Reels in Day 1**, while `story-image-feed --account all` + `story-zernio-run` automatically start her Stories runway.
