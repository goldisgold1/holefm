# Gemini — Reel Analysis Prompts (the "eyes")

**Lane:** Gemini (also available in Hole AI as `callGeminiForSeedanceAi` with richer JSON output)
**Use when:** Step 1 of the storyboard method, or any time we need a recreation spec from a reference reel.

`XXXXXXXXXX` = precision slot — what Gemini must be extra precise about. ❓ TODO: capture 1–2 real filled examples from operator.
`------- DESCRIBE CONTEXT --------` = ❓ TODO: confirm what gets pasted here (niche/model context?).

---

## Variant A — One-shot video (single continuous shot)

I want you to describe this video frame by frame. Use an accurate and very detailed description of the story and what happens. Also write the dialogs in the description, but Don't write anything about the music. Be really precise on XXXXXXXXXXXXXXXXXX

------- DESCRIBE CONTEXT --------

---

## Variant B — Edited video (multiple shots/cuts)

I want you to describe this video frame by frame and scene by scene. The number of scènes is the same as the number of different shot in the edited video. Use an accurate and very detailed description of the story and what happens. Also write the dialogs in the description, but Don't write anything about the music. Be really precise on XXXXXXXXXXXXXXXXXX

------- DESCRIBE CONTEXT --------

---

## Rules baked into both

- Dialogs: INCLUDED in the description.
- Music: NEVER described.
- Variant B scene count MUST equal the number of distinct shots in the edit.
