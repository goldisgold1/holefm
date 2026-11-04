# Lessons mined from external skill packs (ecom/content/UGC — not our niche)

6 packs analyzed (ugc-decoder, ugc-builder, gpt-image-prompt, script-writer, content-visual,
claudekit). Kept only what's stealable for reels-expert. ✅ = implemented · ⬜ = captured for later.

## Convergent — appeared in 3–4 packs (high confidence, implemented)
- ✅ **Realism markers block** in every image/video prompt: *visible skin texture, natural
  imperfections, no AI smoothing, authentic environment, real lighting* + camera mandate
  *"candid iPhone photo, slightly handheld, natural light, not staged, not studio lit."*
  → `core/promptcraft.py` (stronger, systematic version of our one "amateur snapshot" line).
- ✅ **Identity ↔ styling separation** — physical features first (visual markers only, NO
  demographics/names/brands), then outfit/accessories as a separate block. → `promptcraft.build_image_prompt`.
- ✅ **Hook analysis upgrade** — capture *why it stops the scroll* + hook TYPE
  (pattern_interrupt / bold_claim / relatable) + CTA + pacing. → added to `study.py` analysis schema.
- ✅ **Multi-hook generation** — generate 5 hooks (<10 words; open-loop / emotion / reaction),
  pick strongest before building. We had no scripting layer. → `core/hooks.py`.
- ⬜ **Pre-spend confidence QC** — rate prompts 1–10 on clarity / match-to-reference / realism;
  <8 → refine before spending. A *quality* gate before our *spend* gate. → add to agent plan.

## Worth stealing (captured, not yet implemented)
- ⬜ **Platform-native language / anti-filler** (script-writer): one idea per sentence, sound like
  a real person on camera, no corporate filler. Good caption/hook QC rule.
- ⬜ **Specific CTA + saves/shares angle** — every reel gives an explicit reason to save/send.
- ⬜ **One reel → carousel auto-variant** — rewrite the narrative as a 5–8 slide set (slide 1 =
  hook, last = CTA). Free repurpose. Extends `carousels.py`.
- ⬜ **Jump-cut editing** (content-visual): remove silence (-35dB, 0.5s min) + filler words →
  punchier talking reels. Finish-chain addition.
- ⬜ **Narrative prompting > keyword lists** (claudekit) + photography anchors (85mm lens, soft
  bokeh) — phrase gen prompts as narrative, not tag soup.
- ⬜ **Environment-only fallback** (gpt-image) — reels/frames with no clear person → generate
  environment-only prompts (often stronger than forcing a person in).

## Meta / agent-authoring (claudekit — optional polish)
- ⬜ Skill metadata contract + a **skill-domain routing map** (group commands by intent).
- ⬜ Prompt-optimization loop (generate → critique score → refine ≥8).
- ⬜ Memory-driven improvement: a short lessons/conventions file the agent updates on discovery.

## Explicitly skipped (their-tool / niche specific)
- MaxFusion Flows node-graph assembly (their tool; our pipeline is the equivalent).
- Ecom product/brand framing, thumbnail/YouTube specifics, engineering test-mapping.
