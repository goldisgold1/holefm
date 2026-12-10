# Nano Banana 2.1 & GPT Image 2.6 — Realistic UGC Lighting, Dirt & Competitor-Frame Swap Bible (v3.2)

> Empirically built from our 2026 Nano Banana 2.1 + GPT Image 2.6 community UGC research, Higgsfield model schemas (`1k` raw UGC rule, `thinking_level: "high"`, `<200`-token ceiling), and Vincent's hard anti-slop law: **NEVER invent mannequin scenes from text + spotless Unsplash plates — ALWAYS anchor camera angle, slouch, lens distance, and raw phone exposure on a real competitor outlier frame, then swap 100% of person + outfit + background.**

---

## 1. Why AI Stills Look Like Slop (And the 5 Exact Fixes)

| What Causes Instant AI Slop | The v3.2 Fix |
|---|---|
| **Inventing framing from text** ("standing 3.5 ft back dead-center") → Sims mannequin | Pass real **competitor outlier frame (`comp_pose_ref.jpg`) as `Image 2`** to lock genuine handheld tilt, slouch, crop, and arm's-length lens distance. |
| **Spotless HGTV / Unsplash interior plates** (`LK-6ae7c19147` loft, `LK-fbd7374fa2` kitchen) | **RETIRED.** Always swap into mundane, lived-in, slightly boring US spaces (plain beige drywall, white closet door, messy bedsheets, gray SUV door panel, stucco porch). |
| **Generating at `2K`/`4K` DSLR crispness** | Generate raw UGC stills at **`resolution: "1k"`**! Community tests confirm `1k` retains native compressed phone-screenshot texture instead of commercial glossy sheen. |
| **300-word essays fighting the refs** | Keep multi-image fusion prompts **strictly `120–180` words** (`<200` tokens per Higgsfield prompt engineering rules). Describe ONLY what preserves vs what changes. |
| **Balanced "pretty" AI lighting & matte plastic skin** | Explicitly specify **single-source flawed lighting physics** + raw skin dirt (**oily nose-bridge sheen, peach fuzz, visible pores, uneven redness, flyaway hairs, slight front-cam motion softness, muddy shadows**). |

---

## 2. Exact Model Settings (Higgsfield MCP)

### Primary — `nano_banana_2_1` (Best Face Identity Lock + Pose/Lighting Transfer)
```json
{
  "model": "nano_banana_2_1",
  "aspect_ratio": "9:16",
  "resolution": "1k",
  "thinking_level": "high",
  "medias": [
    {"role": "image_references", "value": "<scarlett_ref_media_id>"},
    {"role": "image_references", "value": "<comp_pose_ref_media_id>"}
  ],
  "prompt": "<Structured Preserve-100% / Change-Only Prompt <= 180 words>"
}
```

### Secondary / A-B — `gpt_image_2_6` (Strongest Causal Imperfect Lighting & Messy Phone Dirt)
```json
{
  "model": "gpt_image_2_6",
  "aspect_ratio": "9:16",
  "resolution": "1k",
  "quality": "high",
  "medias": [
    {"role": "image_references", "value": "<scarlett_ref_media_id>"},
    {"role": "image_references", "value": "<comp_pose_ref_media_id>"}
  ],
  "prompt": "<Plain-physics explanation of WHY the lighting is imperfect + exact Preserve/Change locks <= 180 words>"
}
```
- **`nano_banana_2_1` (`1k`, `thinking_level: "high"`):** #1 for exact Scarlett face identity + messy lived-in rooms/medium close-ups (nails drywall cracks, laundry piles, dim bedrooms).
- **`gpt_image_2_6` (`1k`, `quality: "high"`):** #1 for ultra-tight handheld close-ups (`DaQ_HiRt1E5`-style), exact crop adherence, and extreme raw skin/pore/lip texture.

### Hard Neutral-Start Expression Law (Vincent's Rule)
- **`frame_a.png` (`start_image`) MUST ALWAYS have a relaxed NEUTRAL expression with softly closed lips** (`"relaxed neutral candid expression, softly closed lips — ignore any open mouth, wink, or exaggerated expression in Image 2"`).
- Never freeze a starting video frame mid-syllable with open teeth! Put specific expressions ONLY in **`frame_b.png`** (when doing a 2-keyframe bridge) or let **`Kling 4.0`** animate into the expression naturally from neutral!

---

## 3. The 5 Dirty Phone Lighting & Texture Recipes (Match Image 2's Lighting Type!)

1. **Dim Messy Bed / Low-Light Selfie (`DT6dIGGEZyO` `405.9x` vibe):**
   `Single dim warm bedside bulb off to one side, muddy low-light phone grain, slight front-camera motion softness and focus drift, natural soft dark shadow across the far side of the face, subtle nose-bridge sheen, unedited late-night Snapchat/IG video screenshot.` *(NEVER write literal color words like "orange shadow on cheek" — models paint a literal orange smudge!)*
2. **Flat Mundane Indoor Wall / Apartment Daylight (`Deo9L-Gh-Om` Before vibe):**
   `Flat uneven indoor overcast daylight from an off-camera window, slightly soft arm's-length front camera, zero studio fill or rim light, slight wide-angle distortion, messy everyday stray hairs at hairline, raw unretouched camera-roll photo.`
3. **Harsh Porch / Outdoor Shade + Blown-Out Edge (`DaQ_HiRt1E5` `60.9x` vibe):**
   `Uneven outdoor porch shade daylight with a slightly blown-out bright sky/wall edge behind her, visible natural skin pores, oily sheen on nose and forehead, stray flyaway hairs, casual slightly tilted arm's-length front-cam video grab.`
4. **Parked LHD US Car Interior (`bakeoff_kling40` / `Db5Uwunj5s8` vibe):**
   `Flat raw afternoon daylight through the side car window casting uneven natural shadow on the far cheek, harsh exterior parking-lot glare blown out behind the glass, authentic iPhone front-cam compression, real skin pores and slight lip texture.`
5. **Dark Night / Direct Phone Flash or Amber Mood Glow (`Deo9L-Gh-Om` After / Street Shock):**
   `Pitch-dark messy bedroom lit only by a single dim orange-amber wall/ceiling light behind her (or harsh direct smartphone LED flash creating stark specular glare on skin and muddy dark shadows immediately behind her), heavy low-light iPhone sensor noise.`

---

## 4. Copy-Paste Multi-Image Fusion Master Prompt (`<= 180` Words)

```text
Multi-image fusion raw iPhone video screenshot (9:16).
Image 1 is Scarlett (identity ONLY). Image 2 is the pose, framing, and raw smartphone camera-physics reference ONLY.

Preserve 100%:
- Exact face identity, soft oval jawline, exact natural clear hazel eyes and normal open awake eyelids directly from Image 1 (NEVER droopy, stoned, squinting, or widened — ignore any closed or squinting eyes in Image 2), full wispy forehead bangs, straight honey-strawberry blonde hair with flyaways, silver cross necklace, and natural skin pores/freckles from Image 1.
- Exact camera crop, lens distance, slight handheld tilt, body slouch/posture, head angle, hand placement, and raw imperfect phone exposure from Image 2.
- Expression (`frame_a.png` ONLY): Relaxed neutral candid expression with softly closed lips (do NOT copy open mouth or exaggerated facial expression from Image 2; save expressions for `frame_b.png` or video motion).

Change 100% (copy ZERO person, clothes, background pixels, or text from Image 2):
- Outfit: Wearing <BRAND-NEW EVERYDAY TOP — never Image 1's grey cardigan and never Image 2's clothes>.
- Background Swap: Completely replace the background with <DIFFERENT MUNDANE LIVED-IN AMERICAN BACKGROUND matching Image 2's blur and lighting>.
- Lighting & Dirt: Relight Scarlett naturally to match the swapped scene — <PICK 1 OF THE 5 DIRTY LIGHTING RECIPES ABOVE>. Visible pores, subtle oily shine on nose bridge, stray hairs, raw unedited social-media video frame. No visible phone, no text, no emojis, no beauty filter, no cutout edges.
```

---

## 5. Dead Buzzwords vs Working Raw-UGC Words

| NEVER Write (Triggers Glossy AI Slop) | ALWAYS Write Instead |
|---|---|
| `2k`, `4k`, `8k`, `tack sharp`, `photorealistic`, `hyperrealistic`, `cinematic` | `unedited iPhone front-cam video grab`, `camera roll snapshot`, `slight front-cam softness`, `subtle compression grain` |
| `studio lighting`, `soft diffused window key`, `volumetric`, `clean bokeh` | `flat uneven indoor daylight`, `muddy low-light bedroom bulb`, `slightly blown-out doorway edge`, `harsh direct phone flash` |
| `flawless skin`, `warm natural glow`, `aesthetic loft`, `cozy cafe` | `visible pores, oily sheen on nose, peach fuzz, uneven redness, plain beige apartment wall, messy unmade sheets` |
