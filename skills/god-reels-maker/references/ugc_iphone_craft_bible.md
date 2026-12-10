# UGC iPhone Craft & Realism Prompt Bible (Ported from Higgsfield StudioForge `/ugc-video` References)

> Distilled from Higgsfield's internal `/ugc-video/references/` (`boards`, `monologue-craft`, `ugc-clip`, `soul-v2-ugc-character`) and adapted cleanly for **God Reels Maker v4.1** (`market-backgrounds` → `Seedream 5.5` → `Higgsfield wan3_0 480p → 1080p`). Apply these exact prompt-engineering laws to EVERY Stage 2 script, Stage 3A/3B still, and Stage 4 `wan3_0` clip so outputs look 100% indistinguishable from real iPhone UGC.

---

## 1. Stage 2 Monologue Craft Laws (From `monologue-craft` + `ugc-clip`)

### A. Positional First-Word Ban (Hard Gate — Literal Word 1 Only)
The literal FIRST WORD of any Reel must be **hook content**, NEVER recording-warmup filler:
- **BANNED as Word 1:** `OK`, `Okay`, `Okay so`, `Okay wait`, `Alright`, `Alright so`, `So`, `Yeah so`, `Right so`, `Um`, `Well`, `Like`, `Wait`, `Wait what`, `Hold on`, `OMG`, `Oh my god`, `Hey guys`, `Guys`, `So basically`, `Story time`, `Stop scrolling`, `Let me tell you about`.
- *(Allowed mid-sentence — e.g. `"my AC is SO dead"` — banned strictly as literal Word 1!)*

### B. Performed Dialogue & Register Lock
Video models under-render flat lowercase prose. Bake energy into the exact script & prompt:
- **CAPS Spikes:** Max `1–2` capitalized emphasis words per clip (e.g. `"My AC just DIED again..."`) — never respell words phonetically (breaks lip sync).
- **Register & Energy Match Lock (NEVER Make It Dull!):** Always match the **source outlier's real delivery energy (`1–5` scale)** — video models under-render flat prompts into wooden presenters!
  - **`NATURAL` (Default — Lively, Playful, Animated `3–4/5`):** Warm, genuinely engaged, expressive brows/eyes, playful micro-laughs, vocal inflection & cadence shifts, ONE clear human-scale peak — NEVER flat or monotone, and never staged screaming.
  - **`CALM` (Only when the source itself is calm/whispered `1–2/5`):** Soft late-night whisperer or dry deadpan contrast with micro-smirk.
  - **`HYPED` (Match high-energy / excited sources `4.5–5/5`):** High vocal punch, big animated brow/head reactions, quick bursts, cheeky energy.
- **Protect the Mouth:** Include **at least `1` closed-mouth silent beat** per clip (`~1.0–1.5s`, lips together, no voice, between phrases or as the ending smirk tail) — lip sync is the weakest AI zone.
- **K=1 Non-Verbal Openers (Optional on `NATURAL` register, skip on `CALM`):** `[*soft gasp*]`, `[*small bright laugh*]`, `[*open-mouthed exhale*]`, `[*incredulous scoff*]`.

### C. Hook-Pattern Staging Menu (Pick 1 Per Reel)
- **`H1` Impact Action:** Frame 1 is physical mid-motion (reaching, tossing hair, leaning in); Word 1 lands DURING the motion.
- **`H2` Mid-Sentence Confession:** Opens mid-thought as if viewer walked in on sentence #2; confessional volume.
- **`H3` Pattern Interrupt:** Normal setting with one visual absurdity; voice completely ignores it.
- **`H4` Freeze-Reaction:** Frame 1 already in full reaction; `<= 0.7s` held beat, THEN Word 1.
- **`H5` Hostile / Dare Open:** Direct challenge or playful accusation at the viewer; slight lean-in.

---

## 2. Stage 3A Still Anti-Editorial Laws (From `soul-v2-ugc-character`)

### A. Hard-Banned Lighting & Editorial Slop Words
- **HARD BAN ON GOLDEN HOUR / WARM CAST:** Default light tone is **neutral cool daylight or flat overcast diffusion** (or dim shadowed night indoor). **NEVER** write `golden hour`, `warm sunset`, `orange/amber cast`, `magic hour`, `late-afternoon warm wash` — those instantly scream stock-photo ad!
- **HARD BAN ON GLITTER:** NEVER write `glitter`, `shimmer`, `sparkle`, or `inner-corner highlight` (confirmed `5/5` render-slop signature).
- **HARD BAN ON EDITORIAL/STUDIO WORDS:** NEVER write `centered composition`, `straight-on`, `portrait`, `editorial`, `minimal depth of field`, `bokeh`, `glowing skin`, `flawless skin`, `poised`, `warm smile at the camera`, `poses`, `is posing`, `ring light`, `studio`.

### B. Mandatory iPhone Still Replacements
- **Deep Phone Focus:** `"subject in clear focus with the background naturally falling out as in any phone photo"` (NEVER `"shallow depth of field"`).
- **Imperfect Candid Framing:** `"casual handheld iPhone framing — slightly off-center, slight natural tilt, slightly imperfect, captured mid-moment, NOT a formal pose"`.
- **Wardrobe-Palette Agreement:** Wardrobe shares at least one neutral/accent tone with the room/car palette (prevents Photoshop-cutout contrast).
- **Approved Mid-Action Expressions (for non-neutral stills):**
  - `mid-thought, slight half-smile, eyes glancing slightly off-lens`
  - `casually glancing toward the lens with a relaxed, unguarded face`
  - `natural unguarded face, soft neutral expression, not smiling at the camera`
  - `mid-react squint — one eye scrunching, half-grin pulling sideways`
  - `eyebrows lifted mid-thought, lips pressed in a "wait, no" line, head tilted slightly`

### C. Optional Seedream 5.5 Micro-Realism Cleanup Pass (From `boards`)
Whenever a raw Stage 3A/3B still looks slightly waxy, HDR-glossy, or oversharpened, run one **`$0.028` WaveSpeed `bytedance/seedream-v5.5/edit`** pass (`1k`, `9:16`) with this exact cleanup prompt:
```text
KEEP EXACTLY the framing, composition, camera distance, pose, identity, face proportions, body, outfit, and background details. Change only micro-realism: natural skin and fabric texture with visible pores, muted gentle natural light and fine smartphone sensor noise, authentic unedited phone photo, deep focus. Avoid waxy skin, beauty filters, oversaturation, HDR glow, oversharpening, and cinematic bokeh. No added watermark or text.
```

---

## 3. Stage 4 Video Camera, Motion & Anti-Artifact Laws (From `ugc-clip`)

### A. The `0.1-Second` Hook Law
- Frame 1 opens **ALREADY MID-MOTION** (head turning, breath starting, shoulder shifting) — NEVER a frozen settled pose waiting to start talking.
- First spoken word (or opening non-verbal breath/sound) lands at **`0.0–0.4s`**.

### B. Strict `STATIC` vs. `SELFIE` Word Isolation (Kills Camera Swimming & Stray Phones!)
1. **If `STATIC` (propped on dash / nightstand / counter):**
   - Write: `locked-off static camera, absolutely static, zero camera movement of any kind, no shake, no drift, no breathing wobble`
   - **FORBIDDEN words inside STATIC prompts:** `handheld`, `shake`, `drift`, `wobble`, `sway`, `slight movement`, `micro-shake`, `subtle movement`.
2. **If `SELFIE` (handheld at arm's length):**
   - Write: `slight natural handheld micro-shake from her grip, 23mm-wide phone look, deep focus, mild edge distortion (never fisheye), one subtle AE/AF adjustment mid-clip`
   - **FORBIDDEN words inside SELFIE prompts:** `mirror selfie`, `looking at her phone`, `phone in her hand`, `holding phone up to face`, `drops her phone`, `grabs the phone`, `over-the-shoulder`, `phone screen visible`, `reflection`, `mirror`. *(Video models read those literally and spawn a stray phone object or duplicate limbs!)*

### C. `H9` Frame-Physics Camera Hooks + One-Take `Set-Down / Pick-Up` (ZERO Phone-Object Words!)
Always describe camera movement purely as **FRAME PHYSICS** + its **Audio Twin** in the audio description:
- **`H9a` Drop-Catch:** `"the frame tumbles, swings, and rights itself"` (Audio twin: muffled hand-tap)
- **`H9b` Lens Wipe:** `"smeared half-blurred frame; a sleeve wipes across the lens clearing straight onto her mid-sentence"` (Audio twin: `"fabric scraping the lens at the start"`)
- **`H9c` Pocket Start:** `"darkness and muffled fabric, then the frame pulls free into light onto her mid-thought"` (Audio twin: `"muffled room tone opening into clear"`)
- **`H9d` Walk-and-Slam:** `"brief walking handheld motion as she drops into her seat and the frame settles"`
- **`H9g` Light Switch:** `"near-black room, a lamp clicks on and illuminates her already mid-moment"` (Audio twin: `"a crisp lamp click"`)
- **`H9h` Focus Hunt:** `"autofocus breathes briefly and snaps sharp on her face as the key word lands"`
- **`Set-Down` / `Pick-Up`:** `"the frame swings down, tilts slightly crooked, and settles static"` / `"she reaches past the lens; the frame lifts, shakes for a beat, and becomes handheld"` — voice runs continuously straight through the move!

### D. The Hand-Count Law (Kills 3rd-Arm & Mutated-Hand Slop)
- Explicitly name the role of **EACH** hand (`<= 2` simultaneous hand roles TOTAL).
- In **SELFIE**, 1 hand is parked off-frame gripping the camera → **MAX `1` free hand** in frame!
- In **STATIC**, both hands are free → name both roles explicitly (`left hand rests on knee, right hand brushes hair back`).

### E. Concrete Micro-Behaviors + Unguarded Beat + Optional Sound Intrusion
- **BANNED lazy AI clichés:** NEVER write `"smiles at the camera"`, `"looks at the camera"`, `"sits in front of the camera"`.
- **Weave `2–3` concrete micro-beats per clip:**
  - *Natural menu:* `raised brows with a genuine grin`, `half-laugh through the nose`, `breaking grin she doesn't fight`, `delighted eyebrow flash`, `weight rock back with pleased exhale`, `quiet appreciative head shake`.
  - *Calm / Scarlett menu:* `weight shift`, `hair touch`, `glance break`, `chin tuck`, `soft audible exhale/sigh`, `micro-grin`, `half-blink`, `brow furrow`.
- **At least `1` unguarded micro-beat:** recovered eye-flick, mid-thought pause/self-correction, post-laugh settle, or re-found composure (kills wooden AI presenter feel).
- **Optional `1` Sound Intrusion (AUDIO-ONLY — NEVER Swing Camera Outside!):** On single-take `wan3_0` clips anchored to a hero still, **NEVER prompt passing cars, people outside windows, or sideways camera pans** (causes `wan3_0` to hallucinate an external vehicle/scene then warp-snap back to the hero frame!). Keep any sound intrusion **purely subtle cabin/room audio** (`"faint AC vent click"`, `"quiet distant street hum"`) with her eyes flicking subtly off-lens for `0.5s` while the framing and background stay rock-steady.
- **Optional `1` Playful Improv beat:** tongue-press inside cheek, mock-disappointment head shake, eyebrow waggle, cheek puff (skip on serious/deadpan clips).

### F. Mandatory Verbatim Quality & Negative Tail (Append to Every Stage 4 Video Prompt)
```text
Facial features clear and undistorted, consistent clothing throughout. Shot on iPhone front camera, natural lighting, deep focus, 23mm-wide phone look, pore-level skin with no smoothing, real contact shadows and hair/fabric physics. No on-screen text, no subtitles, no captions, no watermarks, no cinematic grade, no film grain, no bokeh, no lens flare, no fisheye lens, no ultra-wide distortion, no slow motion, no beauty filter, no third arm, no extra hands, no duplicated limbs, no deformed hands, no mirrors or reflections, no phone object visible in frame.
```

---

## 4. Multi-Cut `21:9` Crisp-Cut Rule (For Fast-Cut Storyboards / Skits)
When building multi-cut skits (`frame_chain_and_stitch.py` or `seedance_2_5` `omni_reference`):
- Adjacent cuts MUST differ sharply in **both POV and framing distance** (`MEDIUM CLOSE-UP SELFIE` → `TIGHT CLOSE-UP STATIC` → `MEDIUM WIDER`) or video models morph instead of snapping a crisp cut.
- Use literal `Hard cut to.` markers between cuts when prompting multi-cut models; never put two state changes in one cut.


---

## Locked Audio Mix Prompt (REAL iPHONE MIC — Mandatory for Raw Phone / POV Reels)

Paste verbatim into every raw iPhone / Meta Ray-Ban POV `wan3_0` prompt (automatically injected by `compile_reel_spec.py` for `Family A` native mode and `Family B` POV; do NOT apply to studio/broadcast multi-cam shows with Shure SM7B mics or live laugh tracks):

```text
AUDIO MIX (REAL iPHONE MIC)
Audio must sound like one raw iPhone recording made in [LOCATION], with the built-in phone mic, no external mic, no studio processing.

VOICE
- Close to the mic (25-40 cm), with a slight proximity bass boost and a mildly boxy, compressed tone typical of a phone mic in [SPACE TYPE: small cabin / bedroom / garage / street].
- Short natural room reflections only (0.1-0.2 s), no long reverb tail. Gentle high-frequency roll-off.
- Audible auto-gain pumping: the voice swells slightly on louder words and the background noise floor rises in the gaps between phrases.
- Occasional mild clipping on the loudest words, soft mic puffs on plosives (p, b), small natural breaths and lip clicks between phrases.
- The voice sits clearly on top of the mix but is never studio-clean, never normalized, never denoised.

AMBIENCE (continuous, clearly audible, 20-25 dB below the voice)
- [BASE TONE: engine idle / room tone / HVAC hum / street noise]
- [DISTANT LAYER: muffled traffic / neighbors / wind / distant voices, unintelligible]
- 1-2 distant one-off events (a car whoosh, a faraway door, a distant horn), soft and short, never masking words.

HANDLING AND BODY SFX (subtle but audible, synced to what is visible)
- Fabric rustle when arms and hands move, soft swishes when a hand passes near the phone, small handling bumps and thuds when the phone shifts, brief muffled "blocked mic" dips when a hand covers the phone.
- Surface sounds from the scene: seat or chair creak, cable or jewelry clinks, hair or clothing brushing, as the visible movement requires.

LEVELS AND DON'TS
- Levels like real phone-recorded social media audio: narrow stereo, ambience slightly louder than in a studio recording.
- No music, no added sound design, no laugh track, no studio reverb, no voice-over polish, no clean noise-free audio.
```
