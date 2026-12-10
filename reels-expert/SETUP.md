# Reels Expert — Setup & Status (the "how to finish it" doc)

An autonomous AI-model (Fanvue) reel factory: scan competitors → recreate winners with our model →
measure the funnel → iterate. Audience = USA/Western men. Everything lives on the VPS = one shared brain.

---

## 🔗 ACCESS (how you + your GF use it — no VPS login needed)
- **Dashboard:** use the configured URL and credentials from local configuration; never hard-code them in documentation.
- **VPS (operator only):** `python -m core.vps test` / `ssh "<cmd>"` / `tunnel` / `deploy`. Portable — copy the
  folder to any PC and it just works (config `vps` block + key in `secrets/`).
- **The factory runs on the VPS** (`<YOUR_VPS_IP>`, Ubuntu, AdsPower + Xvfb), auto-starts (systemd `reels-dash`).

---

## ✅ FEATURES BUILT

### Research / Market Intelligence
- Competitor scan via AdsPower (outlier = views ÷ that account's own baseline).
- Gemini per-reel analysis; **Codex clusters into canonical formats** (Talking Head / Captioned Movement /
  Dancing / Thirst Trap / Viral) — no label explosion.
- **US-culture-fit** score (0–100) per reel; **Niche analyzer** (Face × Persona × Format).
- **Market Insights** dashboard tab: format landscape, US-fit donut, hover-play reel previews, niche cards.
- 90-day cap (stale content ignored). Our own reels excluded from Market (they live in Funnel).

### Funnel Insights
- Per-social-profile **acquisition funnel**: Views → Profile Visits → Link Clicks → Card Clicks → Fanvue
  Clicks → Subs, with a **conversion % per step** + the **bottleneck** flagged.
- Universal stats (Revenue / Profit / Subs), **All-Instagram** totals, **7/14/30-day filters**.
- Data sources: IG insights (AdsPower) + oopsie.bio + Fanvue tracking-links.

### Campaigns (A/B, Iterative-Darwinian)
- 4-stage lifecycle, **per-variant reels + date window**, Primary + Polaris vs **editable KPI**,
  SCALE/ITERATE verdict + Slight/Moderate/Complete recommendation, sample guard, **archive/delete**,
  scrollable reel-picker.

### Data + Scraping
- **Daily-snapshot database** + windowed delta math (Mar 3–6 counts the increment, not the lifetime total).
- **Scrape cadence engine**: campaign reels **daily**, everything else **weekly**, weekly wide sweep,
  **90-day freeze**. ✅ **SCHEDULED** — systemd `reels-scrape.timer` fires the daily scrape at 08:00 on the VPS.
- Live scrapers: **Fanvue ✅** (AdsPower `k1dspl5h`), **IG insights ✅** (`k1dsq78p`), **oopsie** (works
  in-session; needs an AdsPower login for headless).

### Create / Generation
- **Ref-pic factory** (`refpic.py`): faceswap → QC identity+breast → grok "make bigger" @2k → re-QC → lock;
  N avatars × M outfits.
- **Lanes:** Seedance (**WaveSpeed CLI**, works now) · Kling creative/talking-head video-gen (**Kling CLI**,
  membership credits, proven end-to-end 2026-07-10) · GPT faceswap (**web** — AdsPower `ChatGPT-gen` + Playwright,
  cheaper/less filtered than the API) · Kling **Motion Control** (the ONLY browser/Hole-AI relay lane, `kling_mc.py`).
- **Concurrency pool** (`genpool.py`): **5 Seedance + 3 GPT web + 3 Kling web + 2 Kling MC at once**, capped per
  lane — lanes fan out in **parallel** up to the cap (no serial browser queue).
- **Executors** (`gen_cli.py`): Seedance + Kling run through official CLIs (`CliWaveSpeed` shells `wavespeed run …`;
  Kling shells `kling image_to_video --omni --poll`); GPT faceswap web + Kling MC relay wired to AdsPower profiles.
- **Prompting bible** (`prompts/MASTER_PROMPTING.md`): GPT web + Kling + Seedance, copy-paste templates,
  operator-validated realism suffix.

### Infra
- Deployed to the VPS; **shared password-protected dashboard**; portable VPS connector; memory + docs.

---

## 📊 STATUS: LIVE vs NEEDS SETUP
| Thing | State |
|---|---|
| Shared dashboard (URL + password, always-on) | ✅ live |
| Funnel / Campaigns / Market engines + UI | ✅ live |
| Fanvue + IG scrapers | ✅ work (unattended) |
| Concurrency pool + executor wiring | ✅ built (dry-run verified) |
| Seedance + Kling CLI generation | ✅ works (WaveSpeed CLI $-capped 5.0/3.0; Kling CLI membership, reel proven 2026-07-10) |
| Prompting bible | ✅ done |
| **Daily scrape SCHEDULE** | ✅ live (`reels-scrape.timer`, 08:00 VPS) |
| **GPT faceswap web + Kling MC relay** | ⏳ needs AdsPower logins + a tuning run |
| **oopsie headless scrape** | ⏳ needs an AdsPower login + tuning |
| **Identity QC hard-gate** | ✅ 17-image `model_identity_set` folder is set |
| Auto-posting | ❌ not built (by design — post-ready file only) |

---

## ✅ SETUP CHECKLIST TO FINISH ([YOU] = one-time, [ME] = I do it)

**Phase 1 — Logins (unblocks everything) · [YOU] · ~10 min**
- [ ] AdsPower `ChatGPT-gen` (`k1ehk1kn`) → log into ChatGPT
- [ ] AdsPower `Kling-gen` (`k1ehk1ks`) → log into Kling
- [ ] An AdsPower profile → log into **oopsie.bio** (I'll create the shell)

**Phase 2 — Wire to the logins · [ME]**
- [ ] Tune GPT-web faceswap executor · Kling MC (Hole-AI relay) executor · oopsie scraper
- [x] Point `assets.model_identity_set` at her photos — **done** (17-image folder is set)

**Phase 3 — Schedule daily · [ME]**
- [x] systemd timer → daily cadence — **done** (`reels-scrape.timer`, 08:00; Fanvue + IG + campaign reels; weekly wide; 90-day cap)
- [ ] (optional) daily autopilot generation under a budget cap

**Phase 4 — Decisions · [YOU]**
- [x] Spend cap for auto-gen — **set** (BudgetGuard: run cap $5.0 / agent auto-cap $3.0; Kling on flat membership, KPI-gated)
- [ ] Change dashboard password if wanted

**Phase 5 — Go live · [ME+YOU]**
- [ ] End-to-end test: open link → pick a reel → Make it → post-ready file
- [ ] GF starts

**Later (optional):** auto-poster (Zernio) · Telegram approval · HTTPS lockdown · character LoRA (needs GPU).

---

## 🔑 KEY IDS / MAPPINGS
- AdsPower: Fanvue `k1dspl5h` · IG/Threads `k1dsq78p` · ChatGPT-gen `k1ehk1kn` · Kling-gen `k1ehk1ks`.
- IG funnel `ig_main` = `@scarlett.i.rose` ↔ oopsie `scarlettrose` ↔ Fanvue `Insta*` links.
- Concurrency caps: Seedance 5 · GPT web 3 · Kling web 3 · Kling MC 2.
- Secrets in gitignored `.env` (WaveSpeed/Gemini) + `secrets/` (VPS key). Never posts without approval.
