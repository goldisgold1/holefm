# GPT — Storyboard Creation (the "hands")

**Lane:** GPT image API through the configured provider (parallel batch lane)
**Use when:** Step 2 of the storyboard method (skits / max-control Seedance recreations).
**Inputs (operator's real flow):**
- **2 pictures of our model** (identity)
- the **8 frames Gemini extracted** from the reference reel
- a GPT image prompt (auto-drafted, but editable before sending)
**Output:** the storyboard, matching our girl's face/body, in the amateur-snapshot aesthetic.
Generate the complete storyboard sheet at 16:9. Each panel represents a vertical 9:16 Reel frame.
Run the scored QA/retry loop until the storyboard is right. The storyboard image becomes `image_1` for the Seedance
storyboard call ([seedance-storyboard.md](seedance-storyboard.md)); no video is uploaded.

---

## PROMPT (verbatim — prepend the full Gemini response)

--GEMINI RESPONSE FROM LAST PROMPT-- + Recreate a Story Board in "X" scenes, with 1 picture by scene. Use the references pictures to create the storyboard with the same facial features body shape of this girl. The pictures looks amateurish, casual snapshot with smartphone, low contrast and raw look

---

## Notes

- `"X"` = scene count from Gemini Variant B (= number of shots in the reference edit).
- Storyboard sheet = 16:9; the visual composition inside each panel = vertical 9:16.
- **The style line is the anti-AI-gloss filter and is non-negotiable:**
  "amateurish, casual snapshot with smartphone, low contrast and raw look"
  Applied at the storyboard layer where it's cheap, it propagates into the Seedance render.
- Storyboard images then feed the Seedance lane along with the (modified) Gemini analysis as the prompt. Operator: "I only use that prompt."
