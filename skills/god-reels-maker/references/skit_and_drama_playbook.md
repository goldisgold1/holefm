# Skit, POV Conversation & Vertical 9:16 Directing Playbook (v5.2 — 1:1 Competitor Script, Zero Motion Control)

> Synthesized from our `n=150` ground-truth watched outliers (`83/150` skits, `28` `wan3_0`-ready up to `14.8M` / `310x`), Higgsfield `/short-drama/references/clips`, `/shorts/references/takes`, and `/sfx` (`video-sound-design`).
> **CEO Lock (2026-12-06):** **DO NOT invent original scripts by default.** Watch the competitor `.mp4` natively with audio (`read_file`), extract the **1:1 competitor script + real energy/acting beats**, re-perform it through **ElevenLabs `v4` (`Scarlett Master Voice 02390918...`)**, and execute it in our own fresh US scenes on **`wan3_0` (`@Audio1`)** — **100% original pixels + 100% original waveform = ZERO Motion Control & ZERO `V-JEPA` penalty**.

---

## 1. The Locked Audio-First Pipeline (`Watch Source → 1:1 ElevenLabs v4 → wan3_0 @Audio1`)

1. **Watch the Competitor Outlier First (`read_file` on `.mp4` WITH audio — MANDATORY):**
   - Transcribe the **exact 1:1 spoken lines** (including laughs, scoffs, whispers, pauses, off-camera replies).
   - Map exact **energy (`1–5`)**, **acting/body beats**, **shot count** (`1` continuous take vs `2–4` shot storyboard), and **on-screen text** (if any).
2. **Generate the Performance Audio FIRST on Higgsfield `elevenlabs_v4` (`generate_audio`):**
   - **Solo Talking / Rant:** 1 turn in Creator Profile's locked voice element (Scarlett: `voice_type: "element"`, `voice_id: "02390918-962c-4912-a349-ba5be7e8207c"`).
   - **Solo Girl + Off-Camera POV Guy Skit (`59.5x` median lift, `3.4M–14.8M`!):** Multi-turn `dialogue` array inside ONE `elevenlabs_v4` call — Turn 1 = Scarlett (`element`), Turn 2 = natural young US male preset voice (`preset`), Turn 3 = Scarlett (`element`), etc.
   - Use **sparse inline emotion tags** matching what you actually heard in the source (`[amused, brisk]`, `[scoffs]`, `[laughs softly]`, `[whispers]`, `[incredulous]`).
3. **Listen & Measure Exact Duration (`read_file` + `ffprobe`):**
   - Verify emotion matches the competitor video and zero tags were spoken aloud.
   - Set `wan3_0` `duration = ceil(audio_duration)` (exact whole second `2–30` — zero dead-air stretching!).
4. **Pass as `audio_references` (`@Audio1`) into `wan3_0` (`480p`, `generate_audio: true`, `enable_thinking: true`):**
   - Always include verbatim contract:
     ```text
     @Audio1 is this take's spoken performance reference: voice, exact words, delivery, pace, laughs, and pauses. Generate the presenter's audible speech and synchronized mouth movements following @Audio1. Speak the line once, without rewriting or repeating words.
     ```
   - For **Solo Girl + Off-Camera Guy**, add:
     ```text
     Only the young woman from @Image1 is visible on screen. When the off-camera male voice in @Audio1 speaks, her mouth stays closed while she reacts silently with her eyes, brows, and expression toward him off-frame; she lip-syncs ONLY her own female lines.
     ```

---

## 2. The 4 Zero-Motion-Control Skit Lanes (From `n=150` Ground Truth)

| Lane | Real Market Proof | Shot Structure | How We Execute It |
|---|---|---|---|
| **Skit 1: Solo Girl + Off-Camera POV Guy** *(HIGHEST ROI!)* | `C1H7-1rvv0S` (`14.8M`, `310x`), `C3k-sCLxxFc` (`3.41M`, `72x`), `DgBD1TEkY9v` (`559K`, `35x` car seatbelt) | `1` continuous take (`8–12s`) OR `2` shots (`5s + 5s`) | Multi-turn `elevenlabs_v4` (`HER` + `GUY`) → `@Audio1` into `wan3_0`. Only Scarlett is on camera; guy is strictly off-camera POV voice! |
| **Skit 2: 2-Shot Hypocrisy / Bait-and-Switch Cut** | `Dfc7G8RvqJu` (`656K` gas station rant → immediately heading over) | `2` contrasting shots (`5–6s` + `4–5s`) | Shot 1: indignant/principled rant (`BG-01` car). Hard cut → Shot 2: different framing/pose immediately folding (grabbing keys/lip gloss). |
| **Skit 3: Solo Prop Double-Meaning / 3-Beat Escalation** | `DgNxUKSv-dc` (`1.82M` pot = "you"), `DeyDuzJsFY-` (`374K`, `43x` 3-cut doorway), `DeXfa6Wu8Ms` (`280K`, `32x`) | `1` shot OR `3` fast `3s` cuts | Crisp 1–3 keyframes (`Stage 3A+3B`) → `wan3_0` → optional free Epidemic SFX or trending music + native IG text labels. |
| **Skit 4: 2-Person Shot / Reverse-Shot Conversation** | `couple_skit` (`2.54x` lift in 4,580-reel DB, up to `5.0M`) | `3` alternating cuts (`Shot 1` Her → `Shot 2` Him → `Shot 3` Her reaction) | NEVER cram 2 talking faces side-by-side in 9:16! Shoot alternating `close` shots (cut at collarbones) with opposite off-lens eyelines. |

---

## 3. Vertical `9:16` Filmmaking & Directing Laws (Harvested From `/short-drama/references/clips`)

1. **Vertical Depth Staging (Never Side-by-Side):** In `9:16`, separate two figures in **depth** (foreground blurred shoulder + background sharp face), NEVER side-by-side. Keep decisive faces centered.
2. **Collarbones Close-Up Rule:** Dialogue/reaction faces are framed `close` (bottom edge at collarbones/chest) — close enough to read every micro-expression on a phone screen.
3. **2-Step Size Jump Across Cuts:** Consecutive shots of the same person MUST change angle AND jump 2+ framing steps (`medium` → `close` or `three-quarter` → `front`), or cuts feel like accidental jump-glitches.
4. **Off-Lens Eyelines for Conversations:** When talking to an off-camera person (POV guy or 2-person reverse-shot), specify which edge of the lens her eyes pass (`eyes glancing just past the right edge of the lens`), holding that side consistently across cuts.
5. **No-Invented-People Rule:** Always state what is behind her (`only the dark empty car seats and empty night street behind her`), or video models hallucinate random background extras.
6. **Mouth-Free Law:** No eating, drinking, or hand covering mouth while speaking.
7. **Tight Timing (`words / 3` to `3.5 w/s`):** Never leave empty spare seconds inside a dialogue window (video models fill spare seconds by repeating words). End on `0.5–1.0s` silent reaction/smirk tail.

---

## 4. Free Epidemic Sound SFX & Ambience Mix Laws (Harvested From `/sfx`)

We have **FREE 320kbps Epidemic Sound SFX (`0` credits)** directly via `higgsfield_higgsfield/search_sound_effects` + `download_sound_effect`:
- **Only Where the Picture Asks:** Real physical cues (car door latch, seatbelt click, phone text chime, door knock, glass clink) — NEVER cheesy whooshes on plain hard cuts!
- **Phone-Speaker Rule (`>250 Hz`):** Always pair low thumps with a mid/bright click or snap so phone speakers actually reproduce it.
- **Speech Clearance:** Keep SFX **`17–23 dB` under voice**; NEVER place crowd/bar/chatter ambience under spoken dialogue.
- **Platform Loudness:** Master to **`-14.2 LUFS / -1 dBTP`** for Instagram Reels (`-12 LUFS` for TikTok), zero AI metadata (`-map_metadata -1`).
