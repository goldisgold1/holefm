# Multimodal Prompt & Execution Bibles (Higgsfield MCP + WaveSpeed MCP)

MCP-first tool workflows (`call_mcp_tool` primary, CLI fallback), media-role flags, and prompt engineering rules for every engine in the God Reels Maker stack.

---

## 1. Keyframe Still Generation (`frame_a.png` & `frame_b.png`)

### Universal Smartphone Realism Formula (Anti-Slop Framing)
Structure every image prompt in 5 concrete blocks:
1. **Camera & Framing (`~2.5 ft` waist-up):** `Raw candid vertical 9:16 smartphone frame, iPhone 15 front camera propped ~2.5 feet away (waist-to-head framing showing shoulders, loose arms, and real car/room space — NOT a tight mugshot), 24mm equivalent, natural uneven daylight exposure, slight sensor grain.`
2. **Identity & Fresh Outfit:** Anchor to `@image 1` / `--image character_ref.jpg` + explicit signature traits (`Exact same 21-year-old woman from reference image with her natural relaxed eye size, full wispy forehead bangs, long straight hair, silver cross pendant necklace, natural skin pores — wearing a fresh everyday [fitted tank / zip hoodie / cropped tee] instead of cloning the reference top`).
3. **Natural 0.0s Expression & Loose Pose:** Relaxed natural posture (`one arm resting casually on console/door, shoulders slightly angled, natural unposed candid glance with relaxed eyelids — NEVER wide bug eyes, NEVER parted doll lips, NEVER lip biting`).
4. **US Environment & Lighting:** Specific American location (`parked American SUV tan leather interior, late-afternoon sun through windshield casting natural shadow, Target parking lot faintly visible through window`).
5. **Exclusions:** `No wide stunned eyes, no porcelain doll skin, no studio bokeh, no airbrushed plastic skin, no extra fingers, no text or watermarks.`

### Tier A — Safe / Everyday Stills (Higgsfield MCP `nano_banana_2_1` — Nano Banana 2.1 ONLY)
> **HARD RULE:** Never use Seedream on Higgsfield for Tier A keyframes. Always use `nano_banana_2_1` (`Nano Banana 2.1`).
```python
# 1. Local Upload Helper (Higgsfield MCP — ALWAYS use curl.exe -X PUT; urllib gets Cloudflare 403):
# Call media_upload({"filename": "character_ref.jpg"})
# -> curl.exe -s -X PUT -T "$JOB\character_ref.jpg" -H "Content-Type: image/jpeg" "<upload_url>"
# -> call media_confirm({"media_id": media_id, "type": "image"})
# 2. Call generate_image:
{
  "context": "Generate 9:16 candid smartphone keyframe for Scarlett Reel",
  "params": {
    "model": "nano_banana_2_1",
    "aspect_ratio": "9:16",
    "resolution": "2k",
    "medias": [{"role": "image_references", "value": "<confirmed_media_id>"}],
    "prompt": "<5-block smartphone realism prompt>"
  }
}
# Fast Pose-to-Pose Edit (Frame A -> Frame B): reuse Frame A's job_id or confirmed media_id in image_references.
# CLI Fallback: higgsfield generate create nano_banana_2_1 --prompt "..." --image "$JOB\character_ref.jpg" --aspect_ratio 9:16 --resolution 2k --wait --json
```

### Tier B — IG-Legal Suggestive / Bikini / Bra-Prop Stills (WaveSpeed MCP `seedream-5-5`)
Use whenever the vertical features bikini/lingerie-aisle props/cleavage/bedsheet tease OR if Higgsfield refuses:
```python
# 1. Call wavespeed_wavespeed/create_upload({"filename": "character_ref.jpg", "size": os.path.getsize(path)})
# 2. HTTP PUT bytes to upload_url -> get download_url
# 3. Call wavespeed_wavespeed/generate_image:
{
  "model": "seedream-5-5",
  "aspect_ratio": "9:16",
  "reference_images": ["<download_url>"],
  "prompt": "<5-block smartphone realism prompt preserving exact face, wispy bangs, and cross necklace of @image 1>",
  "wait_seconds": 60
}
# Pose-to-Pose Edit: call wavespeed_wavespeed/edit_image or generate_image with frame_a's download_url as @image 1.
# CLI Fallback: wavespeed edit image "..." --image "@$JOB\character_ref.jpg" -m seedream-5-5 --aspect-ratio 9:16 --download "$JOB\frame_a.png" --json
```

---

## 2. Draft Multimodal Video Generation (`Kling 4.0` #1 Default)

> **Golden Video Prompt Law:** Never re-describe static clothing/hair for 100 words in a video prompt — `Kling 4.0` already sees `frame_a.png` (`start_image`)! Keep prompts **`60–85` words** focused on **loose physical motion, hand-to-object anchor, 2 gaze breaks (`1.0s` silent pause), quoted dialogue, and negatives (`no background music, no captions, avoid jitter, avoid identity drift, avoid wide eyes`)**.

### Mode 1 & Mode 2 — Higgsfield MCP `kling4_0` (`Kling 4.0`, `720p` draft `15 credits` / `kling_4_0_flash` `9 credits`)
> **HARD VIDEO RULE (7-Model Bake-Off Winner):** ALWAYS use **`kling4_0` (`Kling 4.0`)** on Higgsfield for Tier A (`mode: "image-to-video"`, `resolution: "720p"` draft / `"1080p"` final, `duration: 3–30s`).
> - **Benched / Banned:** **`Seedance 2.5` is benched** (weird/uncanny face), **`Veo 3.1` is banned for talking heads** (bug eyes + frozen smile), and **NEVER feed competitor `.mp4` videos into `video_references`** (morphs face + bleeds mirrored captions).
> - **Video-First → Optional `voice_change` (Speech-to-Speech):** Generate `Kling 4.0` native spoken video FIRST (`3–30s`) so long `15–25s` rants and skits pace naturally. To enforce one locked Scarlett voice across every Reel, clone Scarlett's `15s` ElevenLabs `Bianca` sample once via `create_voice_from_confirmed_audio` (`voice_type: "element"`), then run `higgsfield_higgsfield/voice_change(video_id, voice_id, voice_type="element")` *after* video generation (preserves 100% of `Kling 4.0`'s lip-sync!).

```json
// Mode 1: Winning ~75-Word Kling 4.0 Talking-Head Prompt (Works from 5s hooks to 30s stories)
{
  "context": "Render Kling 4.0 talking-head Reel from locked Nano Banana 2.1 start_image",
  "params": {
    "model": "kling4_0",
    "mode": "image-to-video",
    "resolution": "720p",
    "dynamic_range": "sdr",
    "duration": 6,
    "aspect_ratio": "9:16",
    "medias": [{"role": "start_image", "value": "<frame_a_media_or_job_id>"}],
    "prompt": "She looks into the dashboard phone camera with relaxed sleepy eyelids, her fingers resting lightly beside the iced coffee cup on the console, tilts her head slightly, and says casually in a natural young American woman's voice, \"<LINE_1>\" One-second silent pause as her eyes glance briefly sideways with a subtle playful half-smile, then snap back to the lens as she says, \"<LINE_2>\" Camera: fixed smartphone with subtle handheld breathing. Candid amateur smartphone video, quiet car cabin room tone, no background music, no captions, avoid jitter, avoid identity drift, avoid wide eyes."
  }
}

// Mode 2: Keyframe Bridge / Multi-Pose Control (optional end_image + up to 10 ordered middle image_references + kling_element_ids)
// "medias": [{"role": "start_image", "value": "<frame_a_id>"}, {"role": "image_references", "value": "<mid_pose_id>"}, {"role": "end_image", "value": "<frame_b_id>"}]
```

### Multi-Cut Skits (No Blurry `16:9` Storyboards)
Generate 1 full-`2K` `9:16` `Nano Banana 2.1` photo per cut in the shared `LK-*` US room plate (`180°` eyeline rule), render each `3–5s` cut separately in `kling4_0` (`720p` `image-to-video`, quoted dialogue), optionally normalize character voices via `voice_change`, and hard-cut together in `ffmpeg` over a continuous `-34 dB` room-tone bed.

### Tier B Video — WaveSpeed MCP (`wan-3.0` at `480p`)
```json
{
  "model": "wan-3.0",
  "first_frame": "<frame_a_download_url>",
  "last_frame": "<optional_frame_b_download_url>",
  "resolution": "480p",
  "aspect_ratio": "9:16",
  "duration": 8,
  "prompt": "0.0s-2.5s: Woman in @image 1 holds eye contact with subtle handheld smartphone sway... 4.0s-7.5s: Transitions smoothly to pose in @image 2 with a soft natural smile. Natural skin & fabric physics. No background music.",
  "wait_seconds": 90
}
```
*(If `get_prediction` returns `done: false`, poll `wavespeed_wavespeed/get_prediction` with `wait_seconds: 90` until complete; use `estimate_only: true` first to check price before big runs.)*

---

## 3. Mode 4 — Multi-Character Shot / Reverse-Shot Coverage (`12–25s` Skits)

How to shoot `couple_skit` (`2.54x` lift — e.g. *Starbucks Jealous GF*, *Doorway Flowers Twist*, *"That's Your Mom?!"*) with **100% Hollywood continuity and zero multi-face melting**:

1. **Lock 3 Visual Anchors First:**
   - `character_a_ref.jpg` (Our star model, e.g. Scarlett)
   - `character_b_ref.jpg` (Supporting character generated once via `text2image_soul_v2` or `nano_banana_2_1`)
   - `location_plate.png` (Empty US setting generated once via `soul_location` or `gpt_image_2_6` — e.g., sunny American suburban front porch or outdoor cafe patio)
2. **Enforce the 180-Degree Eyeline Axis:**
   - **Shot 1 (`0.0–3.5s`, Setup / Interrupt):** Medium 2-shot or POV arrival anchored on `location_plate.png` (`frame_shot1.png` → `4s` `480p` clip).
   - **Shot 2 (`3.5–7.5s`, Character B Escalation):** Close-up OTS looking **`15°` left of lens** (`frame_shot2.png` → `4s` `480p` clip synced to `voice_b.mp3`).
   - **Shot 3 (`7.5–11.5s`, Scarlett Reaction + Payoff):** Tight close-up looking **`15°` right of lens**, `1.0s` silent stunned/amused micro-reaction → snaps eyes **directly into camera lens (`0°`)** with lethal smirk or line (`frame_shot3.png` → `4s` `480p` clip synced to `voice_a.mp3`).
3. **Audio Glue (`ffmpeg`):**
   - Generate separate clean voice lines (`voice_a.mp3`, `voice_b.mp3`) with conversational overlap (`0.12s` tight cut on interruptions) and lay a continuous `-34 dB` outdoor/cafe room-tone bed across all cuts so `ffmpeg` hard cuts feel like a single continuous live recording!

---

## 4. Audio & Lip-Sync Integrity + `ffmpeg` Post-Polish Blueprint (`final_480p.mp4`)

1. **Audio & Lip-Sync Integrity Law (NEVER Blindly Overwrite Audio!):**
   - **NEVER** overwrite `raw_480p.mp4`'s audio stream with `voice.mp3` via `ffmpeg -map 0:v -map 1:a` (that creates instant closed-mouth desync).
   - First confirm `raw_480p.mp4` has an audio stream (`ffprobe`) and watch it WITH AUDIO via `read_file`:
     - If `Wan 3.0`'s `@Audio 1`-guided voice sounds natural, human, and lip-locked → **keep `raw_480p.mp4`'s own audio track!**
     - If `Wan 3.0`'s movement is great **but** the voice sounds robotic or mouth sync drifted → upload `raw_480p.mp4` (`input_video`) + `voice.mp3` (`input_audio`) and run Higgsfield **`sync_so` (`Sync Lipsync 3`)** (`sync_mode: "cut_off"`, `active_speaker_detection: true`) so lips & jaw physically match `voice.mp3`.
2. **Trim `0.2s` Tail & Normalize Audio (`-15 LUFS`):**
   Run `ffmpeg -i <synced_or_raw>.mp4 -af "silencedetect=noise=-35dB:d=0.25" -f null -` so ASS captions align tightly to exact speech boundaries, normalize audio with `loudnorm=I=-15:TP=-1.5:LRA=11` + `-ar 48000`, and trim any awkward dead opening air + trailing `0.20s` right at her final expression so the replay snaps cleanly.
3. **Native IG Caption Pill (`9:16` frame, e.g. `480x854` or `540x960`):**
   - Place dynamic word-synced spoken captions centered around **`y = 0.54 * H` to `0.62 * H`** (matching real IG creators like `Db5Uwunj5s8`, with zero sluggish late cueing), highlighting the trigger word with a crisp Pillow RGBA pill (`#EC4899` or `#FFE600`).
   - Place silent POV / Guessing-Game hook pill at **`y = 0.18 * H`** (below IG top Reels header).
   - Keep `2–4` words per caption card so the viewer's eyes stay locked on her face.
