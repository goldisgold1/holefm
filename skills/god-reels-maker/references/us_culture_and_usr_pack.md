# US-Culture Fit, USR Look Package & Established Production Gates

Consolidated from your existing `/home/admin/reels-expert` system (`prompts/us-culture-rubric.md`, `prompts/NANO_BANANA_GUIDE.md`, `prompts/MASTER_PROMPTING.md`, `prompts/IMAGE_ASSET_QA.md`, `prompts/wan-single-shot.txt`, `state/look_library.json`, and `state/brand_cores.json`).

---

## 1. Scarlett `BC-01` Persona & Locked Reference Assets
- **Target Persona (`BC-01`):** `20yo FIU | Miami, Florida`, soft everyday American girl (`long honey-brown hair with bangs`, slim + busty, silver cross necklace).
- **Local Look Library Root:**
  `C:\Users\Administrator\.gemini\antigravity\brain\c0fb9e11-b930-48d4-a8b7-1c05f0909550\scratch\reels_studio\look_library\`
- **Canonical Identity Refs:**
  - Face/Front: `C:\Users\Administrator\.gemini\antigravity\brain\c0fb9e11-b930-48d4-a8b7-1c05f0909550\scratch\scarlett_ref.jpg`
  - Teeth: `scarlett_teeth.jpg` (in `look_library\`)

---

## 2. Crown-Jewel `us_fit` 0–100 Gate (Target `>= 80`)

Content controls audience geography — primitive/wordless clips travel globally (~20% US); **non-primitive English + US specificity concentrates USA/Western men**.

| Axis | Weight | What Earns Points |
|---|---:|---|
| **1. Language Gate** | **30** | Spoken English and/or on-screen English text viewers must read/understand; natural American voice. *(Foreign speech/text/Latin music = ~0.)* |
| **2. Cultural Specificity** | **25** | Recognizable US place, brand, habit, or idiom (Miami/FIU, Target run, Starbucks cup, Chick-fil-A, `"y'all"`, college, tipping, DoorDash/UPS). |
| **3. Non-Primitive Hook** | **20** | First `3s` require English language or US context to "get it" (spoken/text claim, POV setup, double-meaning), NOT a pure wordless gimmick. |
| **4. Western Amateur Aesthetic** | **15** | Authentic US iPhone snapshot in believable US setting (left-hand-drive car, US apartment/suburb/kitchen). **Foreign-Tell Penalty (`-10`):** right-hand-drive steering wheel, foreign plates, non-US 2-pin sockets, foreign signage! |
| **5. Persona Congruence** | **10** | Accent, slang, and vibe fit a believable 20yo Miami college girl (`FIU`). |

- **Bands:** `80–100` Strong US Filter (ship!) · `55–79` Leans US (pull US levers first) · `< 55` Global-Slop Risk (adapt before spending).
- **American != Patriotic:** Localize via American English + everyday US brands/habits (`Target`, `Starbucks`, `DoorDash`), never forced kitschy flag costumes.

### Mandatory Left-Hand-Drive (LHD) US Car Geometry Lock
When shooting ANY US car Reel (passenger seat POV):
- Driver side (**steering wheel, driver seat, rearview mirror center**) is on **HER LEFT (`viewer's RIGHT`)**.
- Passenger door/window (looking out to **American parking lot / Target / pickup truck / US street**) is on **HER RIGHT (`viewer's LEFT`)**.
- NEVER let the AI invent a right-hand-drive steering wheel, two steering wheels, or two center consoles! Explicitly state: `"Left-hand-drive American SUV: passenger window on the left side of the frame showing a sunny US Target/strip-mall parking lot; center console and driver-side steering wheel edge on the right side of the frame."`

---

## 3. Synced Active `look_library.json` Catalog (Copy Chosen Refs to `$JOB`)

### Approved Outfits (`outfit`)
- **`LK-217fdb356c`** (`LK-217fdb356c.jpg`): **Gray `84` off-shoulder jersey + white shorts** — Oversized gray off-shoulder jersey-style T-shirt with burgundy `84`, white fitted shorts. *(Strong US collegiate cue!)*
- **`LK-5e9fc561c2`** (`LK-5e9fc561c2.jpg`): **Cream ribbed camisole + drawstring shorts** — Cream ribbed spaghetti-strap crop top with matching drawstring shorts *(validated 36.8% USR performer)*.
- **`LK-7d169c606d`** (`LK-7d169c606d.jpg`): **White folded off-shoulder ribbed long-sleeve knit top** — Clean fitted white off-shoulder knit top *(validated EC04 fit)*.

### Approved US Backgrounds (`background`)
- **`LK-3f39acc559`** (`LK-3f39acc559.jpg`): **US suburban driveway + blue Ford pickup + American flag** *(EMPIRICAL WINNER: `61.0%` US audience, `+35.55%` lift above `25.45%` baseline in `usr_lessons.json`!)*
- **`LK-59f5734268`** (`LK-59f5734268.jpg`): **Miami Beach Ocean Drive street (day)** *(Matches Scarlett's FIU/Florida bio!)*
- **`LK-6ae7c19147`**: **RETIRED** *(too spotless / HGTV AI-slop)*
- **`LK-820a72ab79`** (`LK-820a72ab79.jpg`): **Gym locker room, gray metal lockers**
- **`LK-f218d0c64e`** (`LK-f218d0c64e.jpg`): **Boho loft living room, brick wall + plants**
- **`LK-fbd7374fa2`**: **RETIRED** *(too spotless / HGTV AI-slop)*

### Mandatory Subtle US-Cue Embed Workflow (Every `1k` Scene Ref `Image 2`)
**NEVER generate a generic globally ambiguous room/car!** Embed **`1–2` subtle background US cues** (never forced focus, never kitschy flag costumes) matched to the setting:
- **Parked US Car:** `LHD US car geometry` (steering wheel on HER LEFT / viewer's RIGHT) + `Starbucks / iced coffee cup in console cupholder` + `Target / CVS / suburban US strip-mall parking lot & SUVs/pickups blurred through windows` (optional `red Target shopping bag` on backseat).
- **Indoor Bedroom (REAL-MARKET RULE — Dim, Tight, Zero Slop):** NEVER build a bright blown-out white Airbnb room (white wall + white ceiling + white headboard + white blinds) OR a symmetrical hotel lamp + Starbucks/Amazon logo wall. Real `770K–4.06M` bedroom winners (`DZp07h3hnno`, `DT6dIGGEZyO`, `DZVY3R8h9dt`, `DcByC9ZhNc3`, `DRDH3SoETnj`) are **DIM / LOW-EXPOSURE / SHADOWED**, tight off-axis close-ups (subject fills 65–75% of frame) with dark wood ceiling / shadowy room depth / dim ambient or subtle room LED glow and casual US loungewear (grey hoodie, vintage US tee, dark cami).
- **Kitchen / Living Counter (Only where delivery props are natural):** Casual cluttered fridge magnets, white American cabinets + over-range microwave, or a single natural cup/bag off to the side — never symmetrically staged logo-forward.
- **Outdoor / Porch / Street:** `detached American suburban houses + lawns + overhead power lines`, `American pickup truck in driveway`, `blurred FL/TX/CA license plate`, `green US street sign`, or subtle `small porch US flag`.

### 13 Active Subtle `us_item` Cues (`usr_lessons.json` / `look_library.json`)
Pick `1–2` subtle background props/cues per Reel (never forced focus):
- `LK-c7cf83edc8`: **Starbucks iced coffee cup** (in cupholder or on counter, small and natural)
- `LK-f9b73c29c7`: **Red Target shopping bag** (bullseye logo on backseat/chair, small and natural)
- `LK-df0f65a033`: **DoorDash delivery bag** (on counter/by door)
- `LK-d97bf16282`: **Amazon or UPS cardboard package**
- `LK-99e9be0594`: **US storefronts** (`Target`, `CVS`, `Starbucks` slightly out of focus in background)
- `LK-2136e72ae6`: **Parked car with US license plate** (`FL`, `TX`, `CA` — slightly blurred distance)
- `LK-041e3f3cf9`: **Green US street-name sign / US stop sign**
- `LK-01f8408de5`: **American pickup truck** parked on driveway or lot
- `LK-abdf5c3dbc`: **Small US flag** on porch, pole, or shelf (subtle)
- `LK-ba177f1b5d`: **US residential block** (detached houses, lawns, sidewalks, oak trees)
- `LK-6acdd7f5c0`: **US street lamps and overhead power lines**

---

## 4. USR Multi-Reference Prompting & QA Contracts

### Nano Banana 2.1 Composite Mode (`NANO_BANANA_GUIDE.md` §7)
Assign EVERY attached image one strict role in order (`max 4` images):
- **Image 1 (Scarlett Identity):** Exact face, exact natural clear open awake hazel eyes matching Image 1 (NEVER droopy/squinting), full wispy honey-blonde bangs, skin tone, and body proportions from `character_ref.jpg` — *do NOT transfer Image 1's grey cardigan or bedroom background!*
- **Image 2 (`LK-*` Outfit Ref, when used → copy to `$JOB\outfit_ref.jpg`):** Dress Scarlett in the exact garment, color, and fabric from Image 2.
- **Image 3 (`LK-*` US Background Plate, when used → copy to `$JOB\bg_ref.jpg`):** Place her naturally into this US setting and lighting.
- Include `1–2` subtle `us_item` cues (`Starbucks iced latte in cupholder`, `red Target bag on backseat`, `left-hand-drive SUV interior`).

### Verbatim Operator-Validated Realism Suffix (`MASTER_PROMPTING.md`)
Always end every image generation/edit prompt with:
```text
Realistic skin: visible skin pores, natural skin texture, fine lines, slight skin shine (not matte), light freckles, natural color variation. Amateur candid smartphone photo, low contrast, raw look. No smooth or plastic or waxy or airbrushed or porcelain skin, no beauty filter, no 8k, no flawless, no cgi. Clean frame with no text, captions, logos or watermarks.
```

### `IMAGE_ASSET_QA.md` Isolated Retry Law
Score every generated `frame_a.png` (`1–10`) on 5 axes (**pass bar: `>= 8/10` on ALL 5 + zero foreign tells**):
1. `Identity & Relaxed Eye Shape Match` (`Scarlett BC-01`)
2. `Outfit & Body Proportion Match` (`slim + busty`, requested `LK-*` top)
3. `US Aesthetic & Left-Hand-Drive Geometry` (`0` right-hand-drive steering wheels / foreign tells!)
4. `Anatomy & Loose Hands` (`5` clean fingers, zero statue hands)
5. `Amateur iPhone Photo Look` (`0` waxy/doll gloss)
*CRITICAL:* Never edit a failed `attempt_1.png` to "fix" it — discard failed renders and re-roll cleanly from `character_ref.jpg` + `outfit_ref.jpg` + `bg_ref.jpg`!
