# Google Sheets Research Sync

The canonical research history remains in `core/state/research`. The native Google Sheet configured in `core/state/research/google_sheets.json` is the operator-facing review projection.

## When to sync

After every successful `competitor_row_save`, consume `data.sheet_sync.projection` immediately. Sync DRAFT, NEEDS_CORRECTION, and APPROVED rows. Do not add another public MCP tool.

If a connector write fails, leave the projection JSON in `core/state/research/sheet_outbox/` and tell the operator which revision is pending. Retry pending files before the next competitor. After a verified write, move the file to `core/state/research/sheet_synced/`.

## Tabs and keys

- `Competitor Review`: upsert the single projection row by `Row ID`. It shows the latest revision only. The first column is the model frame; `Likely Demographics`, `Positioning proof signals`, and `ICP proofs` are summary/proof columns.
- `Field Evidence`: delete/replace existing rows for the same `Row ID`, then insert all current-revision projection rows. Each chosen field can have multiple evidence rows. Keep `Insufficient evidence` rows visible; the optional `Likely Demographics` cue may be repeated per evidence item.
- `Analyzed Reels`: delete/replace existing rows for the same `Row ID`, then insert every current sampled Reel. A Reel may remain here even when it supports no chosen field; include its `Likely Demographics` cue.

Before writing, select a saved frame with a clear, recognizable face and populate the `Model frame`
column in `Competitor Review`, `Field Evidence`, and `Analyzed Reels` whenever one exists. Reuse that
verified anchor image for the row references if the connector requires a local-image sidecar; never
leave model-frame cells blank merely because a Reel evidence link is present.

Never key an update only by Creator because separate research rows may intentionally exist for the same account.

## Images and links

Projection image values are project-relative local paths. Resolve them against the Reels Expert project root only at connector-call time. Insert them as in-cell images using the Google Sheets connector's local-image sidecar support. Do not write the machine path as visible text.

Write Instagram URLs as clickable links. In `Field Evidence`, a Reel/source link must correspond to that row's Evidence ID. In `Analyzed Reels`, use the original canonical Instagram URL.

For positioning/ICP review, keep the full clickable URLs in `Analyzed Reels` and centralize
interpretation links in the `Positioning proof signals` and `ICP proofs` columns. Bare IDs, account
URLs, screenshot filenames, or internal evidence IDs do not count as visible citations. The
Positioning proof signals cell maps recurring experience + role + payoff to Reel combinations; the ICP
proofs cell explains the repeated signals behind each ICP variable and lists 2–3 supporting Reel URLs.
Do not repeat the same URLs under every canonical field.

Store US-culture fit as URL-linked supporting evidence (one record per selected Reel or a clearly
 grouped set): `us_fit` 0–100, band, five axis scores/reasons, penalties, and adaptation levers. This
 score describes how strongly the content filters for a US audience; it is not adult-market geography,
 follower location, buyer proof, or sales evidence. Do not replace the canonical 12 fields with this
 auxiliary metric.

The optional `Likely Demographics` column is a content-market cue. Populate it per Reel/account as a
named country only when the frames/audio/captions clearly indicate that country; otherwise use
`US-coded content — US fit X/100` or `Global/unclear — US fit X/100`. Do not present it as follower
demographics or infer age, gender, income, nationality, or buyer location.

If an image cannot be uploaded, leave the image cell blank and keep the clickable Reel/source link. Never replace evidence with a guessed frame.

## Evidence requirement

For every non-unknown field:

1. The canonical field block contains one or more evidence reference IDs.
2. `Why` states the concrete repeated observation, not merely `supported by Reel`.
3. At least one resolved source link or extracted frame appears when the source system captured one.
4. Contradictory analyzed Reels remain visible in `Analyzed Reels` and should be mentioned in the field note.

If these requirements cannot be met, change the field to `unknown` and write `Insufficient evidence`.
Every one of the 12 canonical fields still receives a `Field Evidence` row: for `unknown` or
`pending_batch_comparison`, the `Why` cell records the exact missing check and the Reel/source link
is left blank when no public Reel can prove it.

## Verification

After writing, read back the affected `Row ID` from all three tabs. Confirm the revision ID, creator,
field count, analyzed-Reel count, clickable URLs, and model-frame image formulas/cells. Only then mark
the outbox item synced.
