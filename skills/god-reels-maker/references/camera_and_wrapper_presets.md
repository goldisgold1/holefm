# Camera, Wrapper & 6-Pillar Split-Test Presets (v1.0)

> **Purpose:** Concise, razor-sharp recipe cards for `--camera-preset` in `compile_reel_spec.py`, `--skin snapchat-bar` in `ugc_realism_and_overlays.py`, US Sports backgrounds (`BG-10`–`BG-12`), and the Fixed 6-Pillar Direct Stage A split-test menu (`6` distinct ECs per pillar, **ZERO `RV2`**).
> **Engine Split Law (Hard-Enforced in `reel_spec_gate.py`):**
> - **`Wan 3.0` (`wan3_0`) LOCKED** for Talking / `direct_cam` / `snapchat_bar` / `mic_interview` (and `third_person_pov` talking heads).
> - **`Seedance 2.5` (`seedance_2_5`) ALLOWED ONLY** for `meta_glasses_pov` / uncut 1-shot moving POV / multi-beat trend recreation (`B_offcam_pov`).

---

## 1. The 5 Camera & Wrapper Presets (`--camera-preset`)

### 1.1 `direct_cam` — Direct Front-Cam Talking Head (Default Baseline)
- **Engine Lock:** `wan3_0` ONLY (`720p` prod -> WaveSpeed `1080p`; `480p` draft-only).
- **Framing & Physics:** Tight chest-up slightly off-center casual iPhone front-cam (`24mm` deep focus), sitting or leaning casually (`BG-03`/`BG-04` dim bedroom or `BG-01` night car). Strict `STATIC` vs `SELFIE` isolation; zero stray phone objects, zero white-wall mugshots.
- **Audio:** `100%` native `wan3_0` iPhone-mic room audio (`generate_audio=true`).

### 1.2 `meta_glasses_pov` — Meta Glasses 1st-Person POV
- **Engine Lock:** `seedance_2_5` (`480p` draft `mode=omni_reference`, `draft=true` -> `720p` finalize) for 1-shot uncut moving POV; `wan3_0` optional for short stationary POV reactions.
- **Camera Physics:** Subtle wide-angle (`22-24mm`) eye-level smart-glasses wearers' head-bob, gentle walking/approach drift from a bystander or boyfriend's 1st-person perspective, natural micro-sway, single uninterrupted uncut take (`NO cuts`).
- **Performance:** Subject notices the wearer approaching, breaks into candid natural eye-contact reaction (slight laugh, brow lift, casual double-take), chest-up end framing (never extreme face macro).
- **Audio:** `100%` native room/street acoustics (`generate_audio=true`), zero background music; off-camera wearer lines obey Off-Camera Lip Lock (her mouth stays closed while wearer speaks).

### 1.3 `third_person_pov` — 3rd-Person Candid POV (Tripod-Mugshot Killer)
- **Engine Lock:** `wan3_0` for talking heads / 1-shot candid monologues (`seedance_2_5` ONLY if multi-beat moving walk-and-talk `B_offcam_pov`).
- **Camera Physics:** Friend or bystander filming handheld on rear iPhone (`24-26mm` deep focus) from medium distance (`5-8 ft`, waist-up or 3/4 candid angle, slight off-axis observer perspective with organic handheld breath). **Instantly kills the stiff tripod/passport mugshot look.**
- **Performance:** Natural caught-in-the-moment energy — she glances between her activity/environment and her friend behind the lens, relaxed body posture, zero stiff centered standing.
- **Audio:** Native slightly-distant iPhone rear-mic room/outdoor acoustics.

### 1.4 `snapchat_bar` — Snapchat-Style Raw Front-Cam + Translucent Caption Bar
- **Engine Lock:** `wan3_0` ONLY (`100%` native iPhone-mic room/car audio).
- **Camera Physics:** Raw unpolished low-light front-cam in dim bedroom (`BG-03`/`BG-04`) or dark parked night car (`BG-01`), tight casual angle, high-ISO smartphone grain, zero studio gloss, **ZERO baked-in text from the video model**.
- **Wrapper Overlay (FFmpeg Post — `$0` Deterministic):**
  - Rendered via `ugc_realism_and_overlays.py --skin snapchat-bar --hook-text "<1-line natural caption>" --bar-y-frac 0.55`.
  - Full-width edge-to-edge translucent dark bar (`rgba(0,0,0,0.58)`), crisp white centered regular sans-serif text, default vertical anchor `0.55` (adjustable via `--bar-y-frac`). Supports both still images (`.png`/`.jpg`) and videos (`.mp4`).

### 1.5 `mic_interview` — 1-on-1 Mic-in-Frame Interview (No Crowds)
- **Engine Lock:** `wan3_0` ONLY (`100%` native voice + real outdoor/indoor mic acoustics; NO studio TTS).
- **Camera Physics:** Medium-close candid rear-iPhone framing (`24-26mm` deep focus), an **off-camera hand holding a compact black foam handheld microphone** entering cleanly from the lower-left or lower-right edge of frame.
- **Performance:** Subject looks slightly **off-lens** toward the off-camera interviewer (natural 10–15° eye-line, NOT staring dead-center into the lens), relaxed candid laugh/answer, **1-on-1 setting ONLY — strictly skip noisy crowds/sidewalk mobs** (zero extra background faces or crowd artifacts).

---

## 2. US Sports / Game-Day Background Presets (`BG-10` – `BG-12`)

> **Anti-Slop Rule:** Max `1` subtle real-world US cue per frame (natural court markings, bleachers, or range flags). **ZERO** staged corporate logo walls, **ZERO** fake team-trademark clutter, **ZERO** golden-hour movie LUTs — use true neutral iPhone Smart HDR daylight/overcast color.

| Preset | Setting | Real-World US Cues (Subtle, Non-Staged) | Best Presets / Pillars |
|---|---|---|---|
| **`BG-10`** | **US Tennis / Pickleball Court** | Painted green/blue acrylic US outdoor court lines, chain-link court fence, blurred suburban trees/houses, white net tape; athletic pleated skirt or fitted US athletic tank. | `third_person_pov`, `meta_glasses_pov`, `mic_interview` |
| **`BG-11`** | **College Bleachers / Game-Day Tailgate** | Aluminum American stadium bleachers, green turf field edge or parking-lot tailgate SUVs/folding chairs in natural blur, overcast/bright US Saturday daylight; `US-ATT-01`/`US-ATT-02` collegiate jersey/tank. | `mic_interview`, `meta_glasses_pov`, `third_person_pov` |
| **`BG-12`** | **US Golf Driving Range** | Green turf hitting mat, white rubber tee, wire range-ball basket at edge, distant yardage flags and netting under flat/bright US daylight; fitted athletic polo/tank + visor or cap. | `third_person_pov`, `meta_glasses_pov`, `direct_cam` |

---

## 3. Fixed 6-Pillar `(Format x Angle)` Split-Test Menu — `2,741`-Reel Validated Order ("3 Pillars Is Enough")

> **Direct Stage A Law:** Run **`6` distinct ECs per pillar** (`rv_id = RV1` ONLY — **ZERO `RV2` duplicate variants**, **ZERO duplicate `source_code`/`source_id`** inside a 6-EC Stage A batch). After live readouts, **pick the top 3 winning pillars per model** and scale — *"3 Pillars Is Enough."*

| Pillar | Format × Angle (`2,741`-Reel Validated Order) | Signal / Proof | Primary Camera Preset | Engine | Stage A Quota |
|---|---|---|---|---|---|
| **P1** | **Talking × Personal Invite** *(incl. Car)* | `73` US-buyer ICP passes across 42 creators (#1 by 3.5x) | `direct_cam` (`BG-01`/`BG-03`/`BG-04`) | `wan3_0` | `6` distinct ECs (`RV1` only) |
| **P2** | **Solo POV (Meta Glasses) × Personal Invite** | `16.0%` >=5x, `20` ICP passes | `meta_glasses_pov` | `Seedance 2.5` / `Wan 3.0` | `6` distinct ECs (`RV1` only) |
| **P3** | **Talking × Spicy Candour** | `V-1`, `16` ICP passes, `59K` med | `direct_cam` (`BG-03`/`BG-04`) | `wan3_0` | `6` distinct ECs (`RV1` only) |
| **P4** | **Talking × Sweet GF Warmth** | `125K` med views, `36%` ICP pass rate, only 11 creators | `direct_cam` (`BG-03`/`BG-04`) | `wan3_0` | `6` distinct ECs (`RV1` only) |
| **P5** | **Talking × Double-Meaning Tease** *(Snap bar / Car)* | `17.2%` >=5x, `9` ICP | `snapchat_bar` / `direct_cam` (`BG-01`/`BG-03`) | `wan3_0` | `6` distinct ECs (`RV1` only) |
| **P6** | **2P/Candid Skit × Double-Meaning Tease** *(incl. 3rd-Person POV & 1-on-1 Mic-in-Frame Interview)* | `29.7%` >=5x, `193K` med | `third_person_pov` / `mic_interview` (`BG-10`/`BG-11`/`BG-12`) | `wan3_0` *(or `Seedance 2.5` if moving POV)* | `6` distinct ECs (`RV1` only) |

- **Bonus Reach-Only Slot (NOT core buyer pillar):** `TOC / Visual × Double-Meaning Tease` *(5-7s, only with strong English hook + US cues; `D_visual_sfx_loop`, `wan3_0` `generate_audio=false`)*.

### Stage A Batch Hygiene (Hard-Enforced in `reel_spec_gate.py`)
1. **`rv_id` Lock:** Every Stage A spec MUST be `RV1` (or omitted). Any `RV2` (or `rv_id != RV1`, or `_rv2` in `reel_id`) is **HARD-REJECTED**.
2. **Unique EC Lock:** Every spec in a Stage A batch MUST have a unique `source_code` / `source_id`. Duplicate sources inside a 6-EC batch are **HARD-REJECTED**.
3. **Top-3 Graduation:** Once a model's 6-pillar Stage A finishes, lock the **top 3 winning pillars** for ongoing scale — drop the bottom 3.
