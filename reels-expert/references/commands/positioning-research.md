# Positioning Research — Six-Tool Operator Playbook

Use this workflow to turn public competitor evidence into approved 12-field rows, then synthesize the market and construct `ICP-01 + POS-01`. The tools collect and store evidence; Codex performs interpretation; the operator approves every row and the final linked pair.

## Before a batch

1. Read `AGENTS.md`, this playbook, and the relevant current sections of the live **A.I OFM Marketing** Google Doc.
2. Record the document ID, revision/version marker when available, retrieval time, and content hash in the batch doctrine manifest. If only a cached copy is available, label it stale. A fresh live read is required before final selection or a Google Doc write.
3. Do not call Gemini, generate paid media, post content, or alter existing `/scan` classifications.

## Research one competitor

### Mandatory run order

Use this order every time; do not skip ahead to positioning or ICP:

1. Confirm the accessible method references, live-test rules, competitor handle/URL, burner profile,
   media/screenshot availability, target Sheet, locked decisions, and missing essentials.
2. Read the method documents before interpreting the competitor. Treat them as METHOD, never as
   market evidence; keep REAL COMPETITOR EVIDENCE, OWNED RESULTS, and PROPOSED CREATIVE CHOICES in
   separate lanes.
3. Capture the profile/bio/follower/grid evidence, with unsupported demographic, buyer, sales,
   motivation, and offer claims explicitly marked unknown.
4. Lock the sample to 10 recent + 5 outlier Reels, deduplicate overlap, and list every selected URL.
5. Inspect every available frame in every selected video, then record speech/music-only/missing
   status. Resolve ambiguous speech with the operator before using dialogue as evidence.
6. Transcribe confirmed speech Reels only; analyze non-speech Reels from their complete visual frame
   sequence and any visible captions.
7. Fill the 12 fields, attach field-level URL evidence, and mark status/confidence/unknowns.
8. Sync all three Sheet tabs and read them back before showing the DRAFT row.
9. Stop for operator review. No ICP-01/POS-01 selection or lock occurs in this pass.

The tool calls below implement this order; they are not a license to skip the gates above.

### US-culture fit step

After frame/audio review and before drafting the 12 fields, score every selected Reel with the
verbatim `prompts/us-culture-rubric.md` axes: Language 0–30, Cultural specificity 0–25,
Non-primitive hook 0–20, Western amateur aesthetic 0–15, Persona congruence 0–10, less applicable
penalties. Inspect the Reel background and props (US apartments, streets, shops/restaurants,
parking lots, cars, signage/brands), English captions/scripts, music fit, and visual presentation.
Record `us_fit`, band, axis reasons, and levers with the full Reel URL. Wordless/global sexual content
is primitive/global-risk. Treat the result as a content-localization signal only: it cannot prove
adult-market geography, follower demographics, buyers, or offer capability. Keep “English + US-coded
settings” as an ICP cultural-code hypothesis and leave adult-market geography unknown without direct
evidence.

1. `competitor_profile_get(handle_or_url)` — capture bio, follower count, public route, profile evidence, and grid evidence.
2. **Locked sample scope: exactly 10 recent Reels plus 5 outlier Reels.** Do not substitute all scraped Reels, a top-5-only set, or an improvised count. The 10 recent set is for ordinary current patterns; the 5 outlier set is for overperformance comparison. Deduplicate overlap by Reel ID and record the final selected IDs in `Analyzed Reels`.
3. `competitor_reels_get(creator_id, recent_count=10, older_strong_count=0, include_carousels=true)` plus the scan's ranked outliers — capture the locked 10+5 set.
4. For **each selected Reel**, extract and review the complete available frame sequence from the downloaded video element (not just a thumbnail or poster). If the video cannot be downloaded or frames are incomplete, mark that Reel's evidence as missing and do not infer its content.
5. `reel_inspect(content_id, transcribe=false)` — return frames and `audio_present` first. Identify likely talking-head or voice-led Reels from the visual/audio evidence and show the shortlist to the operator.
6. Run local Whisper for **every selected Reel** (`reel_inspect(content_id, transcribe=true)`), regardless of whether it appears to be talking-head, skit, music, or laugh-only. Record the result as intelligible speech, music/laugh-only, or unavailable/ambiguous. Use every intelligible transcript as evidence; ask the operator only for genuinely ambiguous, contradictory, or unavailable audio. No Reel may be excluded from audio review because it appears silent or non-verbal at first glance.
7. `comment_sample_get(...)` — use public comments only when they materially support an ICP hypothesis. Comments are clues, never buyer proof.
8. Draft all 12 canonical fields. Each field must be `observed`, `inferred`, `unknown`, or `pending_batch_comparison`, with confidence, evidence references, and a note.
9. Show the compact row to the operator, then save it with `competitor_row_save(..., state="DRAFT")`.
10. After every successful save, follow `references/commands/google-sheets-research-sync.md`: immediately consume `data.sheet_sync.projection` and upsert it into the configured native Google Sheet. Do not wait for approval: DRAFT, NEEDS_CORRECTION, and APPROVED revisions must all refresh the review board. Upsert `Competitor Review` by `Row ID`; replace that row's current-revision records in `Field Evidence` and `Analyzed Reels` rather than duplicating them. After a successful connector write, move the outbox JSON from `core/state/research/sheet_outbox/` to `core/state/research/sheet_synced/`. If the connector is unavailable, keep it pending and report the unsynced revision.
11. The Sheet uses three tabs. `Competitor Review` has one current row per creator and begins with the model frame, plus `Likely Demographics`, `Positioning proof signals`, and `ICP proofs` columns. `Field Evidence` has one row per field/evidence item: model frame, creator, field, chosen value, status, confidence, why, evidence frame, clickable Reel/source link, evidence ID, and the optional `Likely Demographics` cue. `Analyzed Reels` lists every Reel in the locked 10+5 sample—including contradictory or unused evidence—with its clickable URL, extracted frame, and `Likely Demographics` cue.
12. Every chosen field value must have concrete reasoning and an evidence reference. Keep the field's `note` focused on the observation and inference; do not repeat full URLs under every field. Selected-Reel URLs remain canonical in `Analyzed Reels` and source links are centralized in the proof columns. If support is missing, write `unknown` / `Insufficient evidence`; never manufacture a justification. Local image paths in the projection are connector sidecars for in-cell images, not text to expose in the Sheet.
13. The `Positioning proof signals` column must map recurring experience + relationship role + payoff to named Reel URLs or Reel combinations (for example, `Sexually forward initiator: <Reel URL>, <Reel URL> -> she repeatedly makes the first move`). The `ICP proofs` column must explain how the repeated Reel signals support each Hypothesized ICP variable and list 2–3 named Reel URLs. Strategy Clusters, Proof signals, Market proof, and Dominant Format still require concrete observations and counts; link back to the centralized proof columns rather than duplicating URLs in every field note.

### Strategy Cluster construction rule

For this field, write a reusable idea family as **Context × Core Tension**. `Context` means **what is happening** in the recurring show: the situation or world such as a date, public question, family/social interaction, recreation activity, or direct-address moment. `Core Tension` means **what makes that situation interesting**: the conflict, contrast, pressure, unresolved question, or reversal that keeps attention (for example hidden competition, sexual misunderstanding, feminine-versus-masculine contrast, awkward social pressure, taboo, curiosity, spectacle, or norm reversal). A valid cluster must let the operator generate multiple related episodes; `viral`, `public`, a prop, a location, a topic, or a delivery format alone is not a cluster. Keep literal Hook, open loop, Payoff, and Format separate. At the individual-Reel level label the result `Candidate Strategy Cluster`; merge/promote it only when the same Context × Core Tension recurs across multiple selected Reels. Use concrete examples such as `Dating × Hidden Competition` or `Flirty Conversation × Sexual Misunderstanding`, not abstract lists of settings or formats.
14. Create one `Field Evidence` row (or a clearly grouped set of rows) for **each of the 12 fields**. Keep field status and confidence separate from the link: `observed`, `inferred`, `unknown`, or `pending_batch_comparison`. Preserve contradictions and do not turn a repeated Reel pattern into buyer, demographic, sales, or offer-capability evidence.
15. Corrections append a new revision using the latest `parent_revision_id`. Never overwrite history.
16. Only after explicit operator approval, append an `APPROVED` revision. Unknown fields remain explicitly unknown.

The 12 fields are: Face archetype; Broad Persona; Position; Relationship role; Recurring Strategy Clusters; Dominant Format; Proof signals; Market proof; Saturation; Novelty dependence; Buyer compatibility; Hypothesized ICP.

**Broad Persona rule:** Keep this field as a short, category-level archetype, normally 1–4 words (for
example `Girl-next-door`, `College girl`, `Goth girl`, `Glamorous girl`, `Sports girl`, `Gamer`,
`Cosplay girl`, `Fitness girl`, or another evidence-supported lifestyle, occupation, hobby, or
subculture label). It is a label, not a paragraph and not a compressed Position. Do not append settings,
actions, humor, relationship role, or format; those belong in Position, Strategy Clusters, Dominant
Format, and proof fields. If two category labels are genuinely necessary, join only the category names
with `/` and keep the result readable at a glance. The list is illustrative, not closed.

### Evidence-input checklist from the method

The method's evidence stack is: profile/bio/follower count/public route and profile screenshots;
grid screenshot; content from the locked Reel sample; complete frame sequences (including background,
props, styling, actions, and on-screen captions); confirmed audio type and transcripts for speech;
public views, post dates, and comments where available; and cross-competitor comparisons for
saturation and repeated meanings. Comments are audience clues only, not buyer proof. These inputs
support observations and bounded hypotheses; they do not authorize invented demographics, sales,
motivations, or offer capabilities.

## Synthesize a completed batch

1. Call `research_rows_get(approved_only=true, include_evidence=true)`.
2. Check sample coverage and framework-version consistency.
3. Group Broad Persona synonyms, recurring Position meanings, and ICP hypotheses. Group ICPs primarily by Core Desire, then compare Relationship Role, Top Content Triggers, Language / cultural code, and Audience Context.
4. Produce evidence-backed ICP slices, Position territories, Market Proof, crowded meanings, White Space hypotheses, alternatives, contradictions, and unknowns.
5. Do not select the final pair during synthesis.

## Construct and lock our pair

1. Build exactly three coherent Position × ICP candidates using the Google Doc's canonical fields.
2. Score the linked pair—not Position alone—using the unchanged document criteria.
3. Run the unchanged depth, feasibility, and believability checks.
4. Present the candidates to the operator. The software never auto-selects.
5. After the operator chooses, write `ICP-01` first and `POS-01` second.
6. Validate: `ICP-01 Core Desire -> POS-01 meaning -> Triggers / Strategy Clusters -> Profile Continuation -> Paid Continuation`.
7. Lock `ICP-01 + POS-01` once, together, in the authoritative Google Doc.

## Evidence and privacy rules

- Unavailable facts are `null` with a missing reason, never zero.
- Separate observations from inferences and retain contradictory evidence.
- Retain each creator's downloaded selected-Reel MP4s, complete extracted frame sequences,
  profile/grid screenshots, and Whisper transcript/audio audit after Sheet sync so later audits can
  recheck the evidence. Do not delete completed creator media as routine cleanup; delete only private
  credentials, cookies, or captures outside the research package.
- Never infer ethnicity, nationality from appearance, income, occupation, sexual orientation, buying power, or subscriber/buyer status.
- Never expose commenter usernames, profile photos, cookies, credentials, or private paths.
- The six tools do not automatically classify Position/ICP, group the market, score candidates, find White Space, or write to Google Docs.
