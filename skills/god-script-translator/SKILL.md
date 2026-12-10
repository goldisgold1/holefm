---
name: god-script-translator
description: >-
  God-Tier 5-Format Script Translator (v1.2 — Mode 2: Post-PVR 30% Original Concepts Engine). Locked behind Gate 2 PVR
  PASS (R-MIX Rule #0; skipped on copy_only formats). Reverse-engineers the winning vertical's own top 500K+ viral outliers
  (matching their real duration, beat pacing, setting, and payoff — zero artificial 6-8s cutoffs) while translating real
  human confessions (Stream 1), proven viral physical skit skeletons (Stream 2), and CEO-only buyer triggers (Stream 3)
  into IG-safe original Reels with Anti-Bot Realism (Remove Doubt), zero AI slop, zero robotic sign-offs, and --production-mode original_30.
---

# God-Tier 5-Format Script Translator (`god-script-translator` v1.2 — Mode 2: Post-PVR `30%` Original Engine)

> **Purpose:** Reverse-engineer the **winning vertical's own top `500K+` viral outliers** (matching *their* real duration, real beat rhythm, real setting, and real punchline/payoff) and translate real human confessions (Stream 1), proven viral physical skit skeletons (Stream 2), and real whale/buyer triggers (Stream 3) into authentic, IG-safe, high-converting original Reels across all **5 Format Blueprints** — following the **Anti-Bot Realism (`Remove Doubt`) Ban List** ([ofm_lollapalooza_heuristics.md](../god-reels-maker/references/ofm_lollapalooza_heuristics.md)), zero AI slop, zero robotic sign-offs, and Scarlett's locked `Wan 3.0` prompted voice DNA.

---

## Rule #0 — `R-MIX` Lock (HARD GATE)

- **Post-PVR `30%` Original Slots ONLY.**
- **NEVER** run this translator during **Stage A** or any **pre-PVR** account/vertical slot.
- Stage A (`6` distinct ECs × `1`, ZERO `RV2`) and pre-PVR production remain **`100%` Proven Market Copies** (`100%` verbatim source scripts, ZERO invented lines — use [copy-reel-god](../copy-reel-god/SKILL.md)).
- Only **after Gate 2 PVR passes** on live data may Production Fortresses (`LANE_VOLUME` Mon + Thu batches) unlock the **`70/30` split** (`70%` Proven Market Sources / `30%` Originals inside the SAME winning vertical). This skill governs **only** that unlocked `30%` original lane (or explicit owner-requested original tests).

---

## Compiler & Live VPS Slot Wiring (`original_30`)

- **Live VPS `core/slot_plan.py` (`R-SLOT-SPLIT` + `R-MIX`):**
  - Maps directly to `purpose="original"` slots inside the post-PVR `extra` (`milking + originals = 20%`, starting `~10–20%` and scaling toward `30%` while `70%` proven copies stay the control).
  - Automatically **skipped on `copy_only` formats** (`R-FORMAT-LEVEL`: dance, lip-sync, mirror selfie, poses, outfit reveal — where `extra` is `100%` Winner Milking).
  - `slot_plan.py` keeps `inp["skill"] = False` until Vincent explicitly approves turning originals on for a model.
- **Upstream Premise Sources:**
  - `premise_harvester.py` (Stream 1 confessions + Stream 2 proven blocking skeletons + Stream 3 CEO-only `buyer_triggers`) + [cross_niche_format_adapter.md](../god-reels-maker/references/cross_niche_format_adapter.md) (Cody Type 3 cross-niche beat structure adaptation).
- **Deterministic Compiler & Gate Enforcement:**
  ```bash
  python scripts/compile_reel_spec.py <specs.json> --out <dir> \
    --production-mode original_30 --blueprints <blueprints.json> \
    --camera-preset <direct_cam|meta_glasses_pov|third_person_pov|snapchat_bar|mic_interview>
  ```
  - `--production-mode original_30` hard-enforces: `0` 4-gram clones, `0` AI slop, `0` banned Word-1 openers, `0` Miami spoken landmarks, Anti-Bot Realism (`Remove Doubt`), and zero robotic AI sign-offs (ending cleanly right after the winning vertical's real payoff lands).

---

## Mandatory Dual-Input Rule (ZERO Cold Inventing!)

Every translation run **MUST** load **BOTH** inputs before writing a single word:

1. **Input A — 1 Angle-Sorted Premise from `premise_bank.json`**
   - Local path: `god-reels-maker/references/premise_bank.json` (Reels VPS: `/home/admin/reels-expert/state/premise_bank.json`).
   - Strictly filtered to **ONLY the 4 Proven Angles**:
     - `personal_invite`
     - `sweet_gf_warmth`
     - `spicy_candour`
     - `double_meaning_tease`
   - **Stream Routing:**
     - **Stream 1 (Human Confessions — `r/AskMen`, `r/AskMenAdvice`, `r/dating_advice`)** → feeds **Blueprint A (`talking`)**, **Blueprint D (`mic_interview`)**, and **Blueprint E (`snapchat_toc`)**.
     - **Stream 2 (Real VPS Viral Skit Skeletons — `state/reel_labels.json` + `state/sourcing.json`)** → feeds **Blueprint B (`meta_glasses_pov`)** and **Blueprint C (`skit_2p_3p`)** with real proven 3-beat physical blocking (`situation` → `turn` → `payoff`).
     - **Stream 3 (`buyer_triggers` — `state/buyer_triggers.json` loaded into `premise_bank.json` `stream3_buyer_triggers`)** → real high-intent buyer/whale desire triggers (`{id, angle, text, whale_usd?, note?}`); splices directly into **Blueprint A (`talking`)**, **Blueprint D (`mic_interview`)**, and **Blueprint E (`snapchat_toc`)** in post-PVR `30%` original slots.
2. **Input B — Top 5 Real `500K+` Verbatim Anchors for that Exact `(Format × Angle)`**
   - Pulled from Stream 2 in `premise_bank.json` for the exact matching `(Format × Angle)`.
   - Used strictly to lock **real human rhythm, word length, casual syntax, and IG-safe explicit-intent heat parity** — NEVER copy any 4-gram from an anchor!

---

## The 5 Dedicated Format Blueprints

> **Mandatory Reverse-Engineered Vertical Pacing & Anti-Bot Realism Law ([ofm_lollapalooza_heuristics.md](../god-reels-maker/references/ofm_lollapalooza_heuristics.md)):**
> - **Match the Winning Vertical's Real Viral Duration & Payoff:** Reverse-engineer the exact length (`5s`, `8s`, `10s`, or `15s`), beat rhythm, setting, and punchline structure from **Input B (the vertical's Top 5 `500K+` outliers)**. **NEVER** force an artificial `6–8s` cutoff onto a `10–15s` vertical — end cleanly right when the real payoff/reaction lands, and strictly ban robotic AI sign-offs (`"anyway bye"`, `"hope that helps"`, `"have a good night"`, `"thanks for listening"`, `"thanks for watching"`, `"that's all for today"`, `"goodnight guys"`, `"see you tomorrow"`).

### Blueprint A — Talking (`talking`)
- **Engine Lock:** `Wan 3.0` (`model: "wan3_0"`, `generate_audio: true`, native iPhone-mic room audio + Locked Voice DNA).
- **Length / Word Budget:** Match the vertical's real outlier length (`8–15s`; `12–22 words` for short 8s hooks, up to `24–37 words` for 10–15s rants — `script_translator_gate.py` short-hook cap `<=24w`).
- **Premise Input:** Stream 1 human confession + Top 5 `500K+` Talking anchors in the same Angle.
- **3-Beat Timeline (Scaled to Vertical's Real Outlier Length):**
  - **Opening beat:** Mirror his hidden thought (immediate conversational opener — zero preamble, zero greeting).
  - **Middle beat:** Blunt Angle flip / punchline matching the Top 5 anchors' exact cadence.
  - **Ending beat:** Clean natural reaction / smirk right after the payoff lands (zero robotic sign-offs).
- **Sample Line (`personal_invite`, `18w`):**
  > `"you're really gonna stay up scrolling past midnight again when you could just come over and ruin my sleep?"`

### Blueprint B — Meta Glasses 1st-Person POV (`meta_glasses_pov`)
- **Engine Lock:** `Wan 3.0` (`model: "wan3_0"`, uncut 1-shot moving POV, native iPhone-mic room audio).
- **Length / Word Budget:** `6–10s`; off-camera guy trigger **`4–8 words`** (`<=8w` gate cap) + Scarlett reply **`<=12 words`** (`<=14w` gate cap).
- **Premise Input:** Stream 2 real POV walk-up skeleton + Top 5 `500K+` POV anchors in the same Angle.
- **3-Beat Timeline:**
  - `0–2s`: **Physical walk-up POV** (1st-person handheld approach toward Scarlett in real everyday setting).
  - `2–5s`: **Innocent `4–8w` trigger from off-camera guy** (casual mundane question or observation).
  - `5–8s`: **Eye-lock step-in + blunt `<=12w` invite** (she closes distance, locks eyes with lens, drops quiet direct line).
- **Sample Exchange (`personal_invite`, Guy `6w` / Scarlett `9w`):**
  > **Guy (off-camera):** `"you heading back to your place right now?"`
  > **Scarlett:** `"yeah, and my roommate's gone till monday, you coming?"`

### Blueprint C — 2-Person / 3rd-Person Skit (`skit_2p_3p`)
- **Engine Lock:** `Wan 3.0` (`model: "wan3_0"`, Hybrid Neutral First Frame + 8-Panel Storyboard Guide + second-by-second timeline).
- **Length / Word Budget:** `8–12s`; spoken twist **`<=20 words`** (`<=20w` gate cap).
- **Premise Input:** Stream 2 real proven 3-beat physical blocking (`situation`, `turn`, `payoff`) + Top 5 `500K+` Skit anchors in the same Angle.
- **Swap Rule:** Steal the **exact 3-beat physical blocking** (`0s` mundane task → `3s` double-meaning twist → `6s` deadpan reaction). Swap **ONLY** the everyday object, location, and spoken line inside the **exact same Angle** — never invent a new comedic structure from scratch.
- **3-Beat Timeline:**
  - `0–3s` (`situation`): Mundane everyday task in frame (folding laundry, pouring iced coffee, stretching on couch).
  - `3–6s` (`turn`): Innocent-sounding double-meaning line (`<=20w`) delivered completely straight-faced.
  - `6–10s` (`payoff`): Deadpan reaction / beat of silence / subtle smirk or partner freeze.
- **Sample Skit (`double_meaning_tease`, `14w`):**
  > *(0s: Scarlett holding two pillows on bed → 3s: turns to camera deadpan)* `"my doctor said i need better cardio, so how long do you actually last?"` *(6s: flat stare, tiny eyebrow raise)*

### Blueprint D — 1-on-1 Mic-in-Frame Interview (`mic_interview`)
- **Engine Lock:** `Wan 3.0` (`model: "wan3_0"`, `--camera-preset mic_interview`, off-camera interviewer holding black foam mini-mic in lower frame).
- **Length / Word Budget:** `8–12s`; Interviewer Q **`<=10 words`** + Scarlett answer **`12–18 words`** (`<=18w` gate cap).
- **Premise Input:** Stream 1 blunt Reddit Q + Top 5 `500K+` Mic-Interview anchors in the same Angle.
- **3-Beat Timeline:**
  - `0–3s`: **Off-camera black foam mic asks blunt `<=10w` Reddit Q** (direct, no fluff).
  - `3–9s`: **Immediate unfiltered `12–18w` answer** (zero hesitation, speaks like she's answering a friend).
  - `9–11s`: **Tiny laugh / shrug** (looks slightly off-lens or back to interviewer, natural breath).
- **Sample Exchange (`spicy_candour`, Q `7w` / A `15w`):**
  > **Mic Q:** `"be honest, does height actually matter to you?"`
  > **Scarlett A:** `"not really, if you know what you're doing at 2am i'm not measuring you."` *(tiny laugh + shoulder shrug)*

### Blueprint E — Snapchat Bar / TOC (`snapchat_toc`)
- **Engine Lock:** Silent `5–7s` visual clip (`Wan 3.0` / silent iPhone capture) + deterministic FFmpeg Snapchat caption bar (`ugc_realism_and_overlays.py --skin snapchat-bar --bar-y-frac 0.55`).
- **Length / Word Budget:** `5–7s`; **ZERO spoken dialogue**; on-screen caption **`<=14 words`**, all **lowercase**, reads like a real 1am Snap sent to one guy.
- **Premise Input:** Stream 1 raw late-night confession + Top 5 `500K+` Snap/TOC anchors in the same Angle.
- **2-Beat Timeline:**
  - `0–5s`: **Natural micro-expression** (lazy bedroom/car eye-contact, hair tuck, soft half-smirk, zero acting or pointing).
  - Overlay: **`<=14w` lowercase 1am Snap caption** burned cleanly at mid-frame (`0.55` y-frac).
- **Sample Caption (`sweet_gf_warmth`, `12w`):**
  > `"still awake if you wanna facetime till one of us falls asleep"`

---

## 4-Step Translation Workflow (Strict Order)

1. **Generate 3 Candidates:**
   - Load **Input A** (1 angle-sorted premise from `premise_bank.json`) + **Input B** (Top 5 `500K+` verbatim anchors for that exact `Format × Angle`).
   - Draft **3 distinct candidates** locked to the chosen Blueprint's exact beat structure and word window.
2. **Ruthless Slop Autopsy (Kill 2, Rewrite 1):**
   - Immediately **kill the 2 weakest candidates** (anything wordy, clever-sounding, podcast-y, or multi-idea).
   - Rewrite the **1 survivor** so it sounds like **a tired 20yo Florida college girl talking to her phone at 11pm**:
     - **ZERO fake slang / AI slop** (`my guy`, `plot twist`, `fried as hell`, `let's be real`, `unpopular opinion`, `hot take`, `hear me out`, `no cap`, `literally obsessed`, `main character`).
     - **ZERO em-dashes (`—`)**, **ZERO prop-stuffing** (`starbucks`, `lanyard`, forced brand name-drops), **ZERO `>1` idea per clip**.
     - **National-US Spoken Hook Rule:** Keep FIU/Florida visual-only (wardrobe/background); NEVER narrow spoken hooks to hyper-local Miami landmarks (`PG5`, `I-95`, `Calle Ocho`).
     - **IG-Safe Heat Parity:** Never sanitize desire into chores/traffic; ban only raw explicit anatomy nouns (`cock`, `dick`, `pussy`, `cum`, `blowjob`, `fuck`) and CTA begging (`link in bio`, `comment below`).
3. **`script_translator_gate.py` + `reel_spec_gate.py --production-mode original_30` Hard Gate (Programmatic PASS Required):**
   - Run `scripts/script_translator_gate.py --draft-json "<draft>"` (Reels VPS: `core/script_translator_gate.py`) against the rewritten survivor.
   - Must **PASS** every deterministic check:
     - Exact Blueprint word caps (`talking <=24w`, `meta_glasses_pov Q<=8w / A<=14w`, `skit_2p_3p <=20w + 3-beat blocking`, `mic_interview Q<=10w / A<=18w`, `snapchat_toc <=14w lowercase + zero dialogue`).
     - **No Robotic Sign-Offs:** Zero tension-killing AI outros (`"anyway bye"`, `"hope that helps"`, `"have a good night"`, `"thanks for listening"`, `"thanks for watching"`, `"that's all for today"`, `"goodnight guys"`, `"see you tomorrow"`). End cleanly right after the vertical's real payoff lands.
     - Zero AI-slop / fake-slang hits (`ig_slop_lexicon.json` + built-in blocklist).
     - Zero em-dashes, zero prop-stuffing, single-idea lock, and **zero 4-gram clones** against source transcripts.
   - If `FAIL`, fix the exact flagged violation and re-run until `PASS`.
4. **Vincent 30-Second Swipe Approval:**
   - Present only `PASS`-gated candidates in a compact swipe block (`Format | Angle | Premise ID | Exact Script/Beats | Word Count`) so Vincent can approve or kill in <30 seconds before any render credits are spent.

---

## Scarlett's Locked `Wan 3.0` Prompted Voice DNA

Paste this exact vocal direction block into **every** `Wan 3.0` spoken prompt (Blueprints A, B, C, D) so Scarlett's native iPhone-mic voice stays consistent with zero studio TTS polish:

```text
AUDIO / VOICE DNA (LOCKED): Natural native iPhone-mic room acoustics matching the scene (close-mic quiet bedroom, parked car cabin, or casual street air). Scarlett speaks in the voice of a relaxed 20-year-old American Florida college girl — soft warm midrange tone, unhurried conversational cadence with slight natural pauses and soft playful breathiness. Zero studio booth polish, zero announcer resonance, zero TTS cadence, zero podcast compression. She never yells, never over-enunciates, and lets the end of her sentence drop naturally into quiet room tone.
```

- **Default:** `100%` native `wan3_0` audio (`generate_audio: true`). ElevenLabs (`elevenlabs_v4`) remains strictly opt-in only.
- **Multi-person skits (Blueprints B–C):** When passing Scarlett's voice sample (`e6328bd2-ddd3-407d-b7d1-0be2fe2a6d14`) as `@Audio1`, specify *"female voice timbre ONLY — DO NOT copy @Audio1's words, timing, or delivery"*, and keep the Locked Voice DNA block above active.
