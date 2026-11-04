# Sources for the image prompting guides

Researched 2026-10-20. "Date" = page date or last-updated date where shown; otherwise the date checked.

## Internal (read only, VPS `/home/reels/Documents/reels-expert/prompts/`)

- `NANO_BANANA_GUIDE.md` (source checked 2026-10-19) — base structure, model policy, reel gates; upgraded here.
- `GPT_IMAGE_2_5_GUIDE.md` (source checked 2026-09-19) — seven-part contract, carousel/storyboard rules; its Kie route and "no quality field" note are corrected.
- `MASTER_PROMPTING.md`, `faceswap-refpic.md`, `first-frame-background-and-proportion.md` — locked crown-jewel swap, background and proportion prompts, realism suffix, WaveSpeed as GPT route.

## Nano Banana (Google, official)

- https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-2.1 — 2.1 model ID, 1K/2K/4K, 14 refs (4 character / 10 object), thinking levels, improvements over NB2. Last updated 2026-10-06.
- https://ai.google.dev/gemini-api/docs/image-generation (and `.md.txt`) — family lineup, per-model reference limits, uppercase `image_size`, 9:16 pixel table, editing/inpainting templates, best practices, limitations (people not used from search grounding, image count not guaranteed), thinking always on. Checked 2026-10-20 (no date shown).
- https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-nano-banana — prompt formulas, strong-verb rule, positive framing, camera/lighting/material vocabulary, text tips, SynthID + C2PA, aspect ratio list (NB2/Pro). 2026-03-06.
- https://developers.googleblog.com/en/how-to-prompt-gemini-2-5-flash-image-generation-for-the-best-results/ — original templates (inpainting "keep everything else exactly the same", combining images, style transfer), drift fix by restarting with a detailed description. 2025-08-28.
- https://policies.google.com/terms/generative-ai/use-policy — impersonation, biometrics/likeness consent, NCII, sexual content rules. Last modified 2024-12-17.

## GPT Image (OpenAI, official)

- https://developers.openai.com/api/docs/guides/image-prompting (`.md` version fetched) — Flare vs Sunburst, quality/size table, edit preserve lists, try-on identity lock, compositing labels, photorealism, limitations, cost-per-accepted-image advice. Checked 2026-10-20 (no date shown).
- https://developers.openai.com/api/docs/guides/image-generation — endpoints, size constraints, quality levels, mask rules (first image only), `moderation` auto/low, `moderation_blocked` stages, token pricing, up to ~2 min latency, limitations. Checked 2026-10-20.
- https://developers.openai.com/api/docs/models/gpt-image-2.5-sunburst — snapshot 2026-09-08, endpoints, pricing, rate limits. Checked 2026-10-20.
- https://developers.openai.com/cookbook/examples/multimodal/image-gen-1.5-prompting_guide — gpt-image-1.5 cookbook (archived): try-on wording, character anchor, real-photo realism, `input_fidelity=high` (older models only). Undated; archived.
- https://openai.com/policies/usage-policies/ — likeness without consent rule (via search snippet; direct fetch returned 403). Effective 2025-10-29.
- https://openai.com/index/introducing-chatgpt-images-2-5/ — launch post; fetch returned 403, claims taken from Grida/fal summaries that cite it. 2026-09-08.

## Provider / community

- https://wavespeed.ai/models/google/nano-banana-2.1/edit — hole.fm backend schema (images 1-14, aspect list, `resolution` 1k/2k/4k, search flags, png/jpeg), prices, order tip. Checked 2026-10-20.
- https://wavespeed.ai/models/google/nano-banana-2.1/text-to-image — t2i schema and prices. Checked 2026-10-20.
- https://wavespeed.ai/models/openai/gpt-image-2.5-sunburst/edit — schema (16 images, aspect list, default ratio from first image, quality low..max default medium), price grid, sexual-content pre-rejection. Checked 2026-10-20.
- https://wavespeed.ai/models/openai/gpt-image-2.5-flare/edit — Flare schema and (same) price grid, quality tier descriptions. Checked 2026-10-20.
- https://wavespeed.ai/models/openai/gpt-image-2.5-sunburst/text-to-image — t2i schema and prices. Checked 2026-10-20.
- https://grida.co/docs/models/gpt-image-2.5 — release date, "variant and quality are separate choices", claimed improvements, token pricing. Checked 2026-09-09 by Grida.
- https://fal.ai/gpt-image-2.5 — Flare vs Sunburst positioning, 16 refs, size constraints, per-image costs. 2026-09-08 (updated 2026-09-10).
- https://fal.ai/learn/tools/prompting-gpt-image-2 — labelled-section template, role labels, drift fixes, realism cues (GPT Image 2). 2026-04-21.
- https://blog.laozhang.ai/en/posts/nano-banana-pro-person-swap-prompt — person-swap roles, face-only vs full-person, failure modes and fixes, consent/refusal stance (NB Pro/NB2). Last updated 2026-10-05.
- https://docs.apiyi.com/en/live/2026-09/gpt-image-2-5-flare-sunburst-launch and https://datanorth.ai/news/openai-launches-chatgpt-images-2-5 — launch coverage (search snippets only: 2026-09-08 release, ~50% lower latency claim). 2026-09.

Not found / not documented anywhere checked: an official face-swap or person-replacement template for
either model; Nano Banana 2.1 latency figures; GPT Image 2.5 max input-image count from OpenAI (16 is the
provider limit); `input_fidelity` for GPT Image 2.5.
