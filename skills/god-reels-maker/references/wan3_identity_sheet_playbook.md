# Unified Higgsfield `wan3_0` Production Playbook (v4.1 — Zero Driving Video)

> **One clean, proven engine** for both **1-Shot Reels** (`66%` of winners) and **2–4 Shot Mini-Storyboard Reels** across ANY vertical and ANY Creator Profile (`profiles/<creator>.md`). Zero competitor driving video = **0% `V-JEPA` / Content Protection / Motion-Control crackdown risk**.

---

## 1. Prerequisite — Creator 6-Panel Master Sheet (`Image 1`)

Every creator plugged into `god-reels-maker` gets **one reusable 6-Panel Character Reference Sheet** stored in `profiles/<creator>.md` (`nano_banana_2_1`, `2k`, `3:2`, `thinking_level: "high"`):
```text
Create a six-panel character reference sheet featuring the exact person from Image 1.
Top row: full-body FRONT, SIDE, and BACK views in a plain fitted top, straight jeans, and simple sneakers.
Bottom row: shoulder-up portrait close-ups showing FRONT, THREE-QUARTER, and PROFILE angles.
Maintain identical facial structure, hairstyle, clear open awake eyes from Image 1, realistic skin texture/pores, and exact body proportions across every angle. Calm neutral closed-lip expression. Neutral warm off-white seamless background and soft even natural daylight with zero beauty filter. Clean small labels underneath: FRONT, SIDE, BACK / FRONT, THREE-QUARTER, PROFILE.
```

---

## 2. Stage 3A + Stage 3B — Dynamic First-Frame / Keyframe Pipeline (`Image 2`)

For a **1-Shot Reel**, build `1` keyframe (`frame_1.png`). For a **Multi-Shot Skit / Reveal**, build a lightweight **2–4 frame Storyboard** (`frame_1.png` … `frame_N.png`) BEFORE spending video credits.

### Stage 3A — `1k` Raw UGC Scene Ref + Subtle Target-Geo Cues (`nano_banana_2_1`, `1k`, `thinking_level: "high"`)
1. **Anchor Framing on a Real Text-Free Vertical Outlier Frame (`<=180` words):** Borrow ONLY candid camera distance, angle, slouch, and natural phone exposure from a real text-free frame inside that vertical — swap **100%** of person (`Creator Face Ref`), outfit, and lived-in background.
2. **Propped vs. Handheld Exclusivity (`@traqscales` Rule):** Pick **EITHER** propped phone (car dash, shelf, desk — hands relaxed below frame) **OR** handheld arm's-length selfie. Never mix cues for both.
3. **"Real-Market Visual & Lighting Law (Audited on Top 24 Talking Outliers, `338K–4.34M`)"**
   - **BANNED SLOP #1 (Staged Hotel/Logo Wall):** NEVER put a symmetrical bedside lamp + logo-forward Starbucks cup + Amazon box behind her shoulders.
   - **BANNED SLOP #2 (Bright White Airbnb Mugshot):** NEVER generate bright blown-out white walls + white popcorn ceiling + white blinds + white headboard + white bedding + centered upright passport framing. Real 1M–4.34M winners are **DIM, MUTED, DARK-SHADOWED, AND TIGHT**!
   - **THE 3 VERIFIED 1M–4.34M MARKET LOOKS:**
     1. **Dark Night Car Cabin (`#1` `4.34M`, `#4` `2.20M`):** Pitch-dark LHD car interior at night, soft dim phone-screen/dashboard illumination on her face, tight close-up off-axis framing, natural iPhone night grain.
     2. **Overcast Dark-Interior US SUV/Truck (`#3` `2.27M`, `#6` `1.13M`, `#8` `1.06M`, `#12` `865K`, `#16` `761K`):** Dark leather seats/headliner, muted overcast/gray daylight through side window (NEVER bright sunny blowout), tight candid headroom, US visor warning label / LHD geometry.
     3. **Dim Shadowed Bedroom Close-Up (`#2` `4.06M`, `#2-pose` `2.39M`, `#4-pose` `1.50M`, `#7` `1.11M`, `#6-pose` `940K`):** Low exposure / shadowed dark background (dark wood tray ceiling, shadowed dim bedroom corner, drawn gray shade, subtle dim ambient/LED glow — NEVER bright white walls!), **tight off-axis close-up** filling 65–75% of the frame, casual moody smartphone low-light grain.
4. **Mandatory Subtle Geo-Cue Embed (Setting-Native, Zero Staged Logos):** Keep geo cues natural to the dark/muted setting (`LHD US car geometry + visor label / overcast US lot` in cars; `US ceiling fan / dark wood tray ceiling / US college tee or hoodie` in dim rooms — NEVER symmetrical corporate-logo props).
5. **Neutral Closed-Lip Start + Exact Image 1 Open Awake Eyes:** Verify every frame via `read_file` before Step 3B.

### Stage 3B — WaveSpeed Bust Calibration Pass (Vincent's Exact `200%` Prompt)
Whenever the vertical/outfit benefits from fuller bust proportions (`mode: always | if_small | off` per Creator Profile / Vertical — **NEVER ask Nano Banana or GPT Image to do this inside Stage 3A, and NEVER write a watered-down prose essay on Higgsfield!**):
* **Primary Engine (WaveSpeed — Ported from VPS `core/stage0.py` & `core/model_maker.py`):**
  * `x-ai/grok-imagine-image-quality/edit` (`$0.07`, `resolution: "1k"`, `aspect_ratio: "9:16"`) — OR `bytedance/seedream-v5.5/edit` (`$0.028`, `resolution: "1k"`, `aspect_ratio: "9:16"`) on **WaveSpeed**.
* **Exact Literal Prompt (Vincent's Locked Production Prompt):**
  ```text
  increase breast size by 200%
  ```
* **Mandatory Re-QC Gate (`read_file`):** Confirm intact identity, clean clothing physics (strictly IG-safe), and intact geo cues before uploading the Stage 3B output to Higgsfield for Stage 4 video spend.

---

## 3. Stage 4 — Higgsfield `wan3_0` Execution (1-Shot OR Mini-Storyboard)

### Verified Higgsfield Ultra Parameters (`480p` Default → WaveSpeed `1080p` Upscale!)
* **`model`:** `"wan3_0"`
* **`aspect_ratio`:** `"9:16"`
* **`resolution`:** **`"480p"` (MANDATORY DEFAULT: `7.5 cr / 10s`, `~3.75 cr / 5s`, `~11.25 cr / 15s` — 50% cheaper & 2× faster!)** → Only approved Watch-Gate winners get auto-upscaled to crisp **`1080p`** via **WaveSpeed `bytedance/video-upscaler`** (`$0.015` / clip) with untouched original audio muxed back (exact VPS `core/rv_upscale.py` economics)! Never burn `15 cr` on `720p` unless explicitly requested.
* **`enable_thinking`:** `true`
* **`generate_audio`:** `true` *(or `false` only if the vertical concept is a pure music/text clip)*
* **`medias`:**
  1. `{ "role": "image_references", "value": "<creator_6panel_sheet_id>" }` (`Image 1` — from `profiles/<creator>.md`)
  2. `{ "role": "image_references", "value": "<stage3_approved_scene_ref_id>" }` (`Image 2` — current shot's Scene Ref)
  3. *(Optional multi-character / prop shots)* Additional `image_references` (up to `10` total) with explicit role & exclusion mapping.
* *(Optional Cross-Reel Voice Lock)* Keep `wan3_0`'s ultra-natural native cabin/room audio OR run Higgsfield `voice_change` with the Creator Profile's locked `voice_id` (`voice_type: "element"`).

### Lane A — Single-Shot Reel (`10s` or `15s` — Default for `~66%` of Winners)
Use one `wan3_0` call with the 11-block weight-ordered prompt template below.

### Lane B — Lightweight `2–4` Shot Mini-Storyboard (Multi-Shot Skits / Outfit Reveals / Room Changes)
Instead of risking a `30 cr` single prompt where Shot 3 drifts rooms or hands:
1. Build `2–4` keyframes (`frame_1`..`frame_N`) via Stage 3A+3B.
2. Render each shot cleanly as its own `4–6s` `wan3_0` clip (`~7.5 cr` each), ALWAYS passing the same **Creator 6-Panel Sheet as `Image 1`** + that shot's keyframe as `Image 2`!
3. If Shot 3 glitches, re-roll **ONLY Shot 3** (`~7.5 cr`).
4. Stitch deterministically in Stage 5 via `frame_chain_and_stitch.py` (`concat-hard --room-tone-db -34`, `occlusion-cut`, or `whip-pan-cut`).

### Master Copy-Paste `wan3_0` Prompt Template (11-Block Priority Order)
```text
Create a hyper-realistic [5/10/15]-second vertical iPhone front-camera video featuring the person from Image 1.
Use Image 1 as the exclusive identity reference and preserve their exact face, hairstyle, clear open eyes, skin tone, and body proportions throughout the entire video, including when turning their head or changing expressions. Do not use Image 1's studio background or outfit.
Use Image 2 as the scene, wardrobe, framing, and lighting reference.

SCENE & ENVIRONMENT:
[Describe this vertical's exact lived-in space, wardrobe, lighting direction, and 2 mundane everyday details + subtle target-geo cues.]

PERFORMANCE:
[Describe creator's vertical-native persona & chill understated energy — NEVER theatrical or over-acted. Include natural blinking, subtle eyebrow movement, casual head tilts, one brief off-camera glance mid-thought, and at most ONE natural casual physical beat (e.g. brushing hair off cheek, holding wired Apple EarPod mic near chin, or relaxed hands below frame). Natural breathing and loose torso posture; avoid stiff cutout shoulders or repetitive gestures.]

CAMERA & STYLE:
Authentic iPhone front-camera aesthetic. Vertical 9:16. Medium-close framing slightly below eye level with natural headroom and subtle organic smartphone micro-movement. Realistic skin texture, visible pores, muted natural lighting, slight low-light grain, subtle phone compression, and believable motion blur. No beauty filter, no over-smoothing, no ring light, no studio lighting, no plastic skin.

VOICE & DELIVERY:
Generate a realistic [target accent/age] voice with relaxed conversational pacing, natural breath pause before the closing phrase, and imperfect human rhythm inside authentic [car cabin / quiet room / outdoor] acoustics. Spontaneous, never reading an ad. Facial expressions, eye movement, and timing match the casual rhythm of the script.

EXACT SCRIPT:
"[Exact line from Stage 2 — strictly 10-13w for 5s, 19-24w for 10s, or 30-37w for 15s]"

STRICT REQUIREMENTS:
- exactly [5/10/15] seconds
- speak only the provided script word for word
- start speaking immediately
- accurate lip sync
- no added or skipped words
- no subtitles, captions, or on-screen text
- no cuts, transitions, graphics, or b-roll
- no background music
- no identity drift
- no distorted hands
- no exaggerated acting

The final result should feel like a real creator recording a casual iPhone Reel. Prioritize realism, natural whole-body movement, believable casual timing, and authentic smartphone video quality.
```

---

### 6 Advanced iPhone-Physics Realism Mechanics (Harvested for `wan3_0` v4.1)
Apply whichever fit the active vertical — these instantly separate real-phone footage from AI renders:
1. **The `0.0–0.8s` Phone-Settle Wobble:** Start with the phone briefly wobbling/tilting as the creator finishes propping it down, then settling into a stationary slightly imperfect low-angle composition. Instantly kills static-start AI vibes.
2. **Self-Proximity Close-Ups + Phone Autofocus/Exposure Shift:** Keep the propped camera stationary — close-ups happen ONLY because the creator leans in or brings an object near the wide-angle lens (*"objects near lens appear noticeably larger; include gentle iPhone autofocus and auto-exposure shifts as distance changes"*). Never use fake cinematic zooms.
3. **Motivated Micro-Task Hands (Kills Stiff Avatars):** Give her hands 1 natural vertical-native micro-task while speaking (stirring/sipping iced coffee, lip gloss, wired Apple EarPod mic, unpacking a bag, pouring/tasting snack) so her gaze naturally alternates between the object and the lens.
4. **Silent Physical Payoff Tail (Last `2–3s`):** Finish all spoken words BEFORE the final physical action (sip, bite, smirk, reaching to tap stop) — zero speaking while sipping/chewing, zero clipped final syllables.
5. **Surface-Accurate Phone-Mic Acoustics + Real Handling Foley:** Explicitly describe mic placement (*"slightly roomy quality of an iPhone mic resting on a kitchen counter / parked-car dash / nightstand"*) + quiet room tone + real physical handling sounds (*ice clink, wrapper rustle, cup set-down, crust crunch*) with **no background music**.
6. **Causal Object Physics:** Whenever interacting with a prop/liquid/food, state exact cause-and-effect (*"liquid flows when tilted and stops when upright; bite visibly removes a small piece; consistent object geometry throughout"*).

---

## 4. Seven-Class One-Variable Failure-Repair Table

When a render misses, **NEVER rewrite the whole prompt** — diagnose ONLY the #1 defect and patch **ONE variable**:

| Defect Observed | Root Cause | Single-Variable Fix |
|---|---|---|
| **Face drift on head turn** | Weak binding or missing multi-angle reference | Ensure 6-Panel Sheet is `Image 1` + explicitly exclude Image 1's background/outfit. |
| **Over-acted / theater-kid face** | Too many emotion verbs or melodramatic tags | Dial prompt back to *"chill, unbothered, understated, minimal facial movement"* + drop extra gestures. |
| **Rushed / clipped final word** | Script too long for clip duration | Trim strictly into `19–22w` (`10s`) or `30–34w` (`15s`). |
| **Plastic / beauty-filter skin** | Glossy / studio lighting words | Switch to flat overcast / dirty phone lighting + `no beauty filter, no skin smoothing, visible pores`. |
| **Warped hand / weird fingers** | Stacked gestures or tricky finger counts | Reduce to `1` simple beat OR park *"both hands resting relaxed below the frame."* |
| **Camera vs arm physics glitch** | Arm stretched toward lens while camera stays locked | Use a propped-phone `Image 2` (arms down) OR allow natural handheld movement. |
| **Voice drift across Reels** | Native voice shifted timbre | Apply Higgsfield `voice_change` using the Creator Profile's permanent `voice_id`. |

---

## 5. Retired / Banned Stack (Verified Live)
* **`bytedance/omni-human-2.0`:** Retired — stiff cardboard-cutout torso & weird expressions on live 30fps playback.
* **`sync_so`:** Banned — blurry deepfake mouth halo & warped teeth/hands.
* **`veo3_1` talking heads:** Banned — robotic cadence & commercial polish.
* **Scraped Competitor 1:1 `video_references`:** Banned by default (`V-JEPA` / Content Protection / cluster-collision risk). Use zero driving video (`wan3_0` 6-Panel Sheet) or exclusively self-owned human driving clips.
