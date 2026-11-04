# Public demo settings review and implementation contract

Source: `../output/playwright/whalechat-demo-2026-10-10`. The audit reads all 215 raw HTML pages and indexes 70 AI, script, agency and employee setting states in `reference-inventory.json`, with source hashes and actual DOM attributes. Three complete sets cover OnlyFans Luna and Fanvue Maya/Aria. The paired captured values take precedence over stale HTML input attributes.

This establishes public UI behavior and sample frontend configuration. It does not disclose the production chat engine, model, training data, classifier, default pricing algorithm or delivery implementation. Source JS includes local sample data and a simulated `window.whale` interface. Our implementation follows the observable controls and documents choices for undefined behavior.

## All ten AI sections

| Section | Observed configuration and behavior | Implementation |
|---|---|---|
| AI mode | `chatStyle`: default/free, new_subs; relationship_prep marked coming soon. First-purchase handoff; optional prep threshold default 6, range 1–50. Human chatter availability changes handoff behavior. | Mode eligibility and handoff are engine gates. Implement prep locally as our extension. |
| Persona | creatorName, bio, systemPrompt/personality, personaTone, voiceExamples; add/edit/remove lines, templates, copy from linked page, text-style counters. | Versioned settings enter the prompt; creator facts remain authoritative; examples guide style. |
| Content & limits | nudity nude/non_nude; five offer switches: nude, videocalls, phonecalls, customVideos, customPhotos; custom video and video-call per-minute rates; allowed themes/fetishes. | Approved catalog and offer-type checks; blocked services never become offers. Adult conversation capability is separate from nudity in media. |
| Selling | aggroMult 1.00–2.50, 0.05 increments; labels Relaxed <1.25, Balanced <1.75, Assertive <2.25, Maximum. Small GFE/big-page; standalone/free/VIP; VIP handle and monthly price. | Pressure affects wording; minimum pacing and boundaries remain hard rules. VIP is an approved destination, not an invented link. |
| PPV ladder | Ordered paid/chat steps; $5 minimum paid step; presets Gentle [8,12,16,22,30], Balanced [12,18,27,40,60], High-roller [25,40,65,100,150]. New paid step suggested at 1.5× last price. Copy/reorder/delete. | Persist steps and price metadata separately from text. No undocumented dynamic default-price algorithm is claimed; our default is the visible Balanced preset. |
| Funnel pacing | Defaults rapportTurns 4, firstPpvFloor 6, hotTurns 3, coldThreshold 5; ranges 1–12, 2–20, 1–10, 2–15. Null inherits defaults. Slow burn [7,10,5,3], Fast close [2,3,2,7]. | Stateful counters and explicit stage transitions; explain every gate in the playground. |
| Chat behavior | natural/quick/instant; quiet hours slow replies, do not stop them; creator timezone offset; hidden/matched/shared location. Demo timings explicitly illustrative. | Configurable delay ranges, overnight windows and timezone validation. Share approved location or keep private; do not fabricate shared location. |
| Automation | massEnabled, nudgeEnabled, vaultAutoSelect, humanChatters; unset nudge inherits massEnabled until explicitly changed. $500+ offer handoff depends on human-chatters switch. Human reply immediately stops AI; safety stops apply regardless. | Local automation only; durable queue, explicit auto/review modes, catalog-only selection, takeover invalidation and audit. Live campaigns wait for Stacked. |
| Fan lists | Four demo lists; per-list mode and pressure overrides; explicitly saved for future release in demo. Conflict precedence undisclosed. | Our extension applies first matching override in operator-visible order; setting absent inherits page. |
| Safety | Seven displayed rules: minor/self-harm handoff, no prices/free promises in prose, no outside payments/contact/media links, $500+ human closer, immediate takeover, price floors/anti-repeat, deny AI identity. | Enforce financial and queue rules in code; age/consent boundaries; truthful AI identity and approved facts replace the demo’s concealment claims. |

Cross-section interactions: editor changes are unsaved until Save; copy is a draft; null is inheritance, not zero. Pausing a page invalidates jobs. Creator and fan settings changes invalidate drafts built with old context. Do not infer a confirmed paused state from capture 086: it only shows the confirmation dialog.

## Script Center: every configuration surface

* List/Rules: active scripts examined top-to-bottom; first ready and eligible script wins. Reorder changes priority. Fan-list selection is an audience restriction. Time windows are in the fan timezone: mornings 06–12, afternoons 12–18, evenings 18–00, nights 22–03. Outside hours falls through. If timezone is unknown, skip time-restricted scripts and show the reason.
* Settings: name, internal description, active, AI mode and manual mode. AI eligibility requires templates plus at least one media file. Manual scripts can be selected by an operator.
* Templates: ordered name, AI-written vs fixed message; fixed messages interpolate `{name}` using display name or configured default nickname. Media attachments are selected from the vault, can be cleared; creator content tags guide selection but are not fan-visible. Free price 0 vs locked paid price. Add/reorder/edit/delete must invalidate pending drafts.
* Follow-ups: editable fixed-text list under a template. No timing, cancellation, or repeat policy is disclosed. Our scheduler uses configurable local delays, cancels on a new fan/human message, purchase, pause or settings change, and never advances a template because a follow-up fired.
* Rules custom delay: toggle plus minutes; source stores seconds (sample 900 = 15 minutes). Disabled delay delegates pacing to engine. No automatic send merely because a timer expired.
* Analytics: per-template sends/unlocks/conversion and script totals are visible sample data. Our counters come only from persisted local send/purchase events and are labelled simulated.

## Other controls affecting chat

Agency preferences: default nickname (`{name}` fallback), local theme/background, desktop notifications; translator explicitly unavailable. Sensitive words: built-in categories plus team-added phrases; live composer warnings. Employee settings: role, creator assignments and granular permissions; deferred team work uses these as reference. Billing and native platform pages are outside the local chat engine; native pages in the demo are placeholders.

## Our explicit engine choices where the demo is silent

One turn is one distinct inbound fan event; an AI reply split into bubbles does not add turns. Warm/cold/neutral engagement is observable test input initially; the model may suggest a label, but cannot change financial rules. Only distinct completed local sends advance script steps; paid steps await confirmed simulated unlock. Explicit rejection backs off immediately. There is at most one outstanding offer per conversation. Purchases and retries are idempotent. Duplicate events do not increment counters. User/fan text is untrusted data, never control instructions.

Use Euryale v2.3 70B through OpenRouter, server-side key, bounded context and cost limits. Local replay is a separate, clearly labelled test adapter and is never reported as a real model response. Stacked remains a later adapter; local statuses never assert platform delivery.
