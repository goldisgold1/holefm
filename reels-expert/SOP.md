> Rules of record (versioned, wins over this file): state/rules_of_record.md, version 2026.11.06+.
# Reels Expert — Master SOP (living document)

> **Current test design (owner decision 2026-10-18; supersedes the sizes below).** Qualification and Stage A are
> **3 distinct source ECs x 2 RVs = 6 Normal Reels** per test: one approved master per EC, then two controlled RV edits
> on one declared edit axis, story and payoff preserved. The numbers are a dashboard setting (Settings -> Test design,
> `core/test_design.py`); each new test copies them when it is created, and launched or historical tests keep their
> original rules (9 x 1 Qualification, 3 x 3 Stage A) and historical nine-post baselines.
> Qualification: 30% reach-weighted USR + account health/tracking checks; no attention or PVR gates; >= 3,000 combined
> reach; actual-publication clock; predeclared equal read ages; missing geography UNSCORED; insufficient evidence is
> inconclusive (never demand more sources or retire an account automatically).
> Stage A: attention criteria, USR >= 30%, PVR >= 2.5%, 2 of the 3 ECs must qualify; an EC is strong when at least
> **1 of its 2 RVs** passes Attention (owner 2026-10-18; a Test design setting). The Stage A attention
> baseline is the Qualification Reels (6). V2 retests, USR repairs, Stage B and C2 use the same 3 x 2 design
> (one matched V2; repair cap 12 Reels: Stage A 6 + USR repair 6; no PVR repair, a PVR miss = a lesson + the next source).
> Production: 1 Normal Reel per fresh EC; selected ECs may expand to 3 total variants with Trial Reels (optional, never a
> quota; Trial and Normal results kept separate; no claim that Trials avoid duplicate detection).
> Source analysis: Codex Sol 6.1 with WaveSpeed Nemotron speech/music/SFX evidence; Claude is the production executor.

> Captured from operator interviews, 2026-07-06. ❓ marks unconfirmed/missing knowledge.
> Red-pen anything wrong — this file is the source of truth the skills get built from.

C5 is a selected Strategy Cluster, not the name or version of this workflow.
The per-EC review, approval, attempt, ledger, concurrency, and QA rules below
apply to whichever Strategy Cluster the operator selects. Scripts named `c5_*`
are adapters for the current C5 batch and do not by themselves implement a
cluster-independent executor for other clusters.

## Operating model and roles (owner 2026-10-20)

Team Operating Plan (2026-10-18), confirmed 2026-10-20: **Vincent = CEO** (direction, money targets, budgets, every
Test call); **Elle = COO** (account setup and readiness, qualification content preparation, manual readings, Stories
and carousels); **Dot (Scarlett in Self) = Chief of Staff** (watches the goals, routes work, checks evidence, brings
the next decision to Vincent, posts approved Reels); **Claude / Codex = executors** of approved jobs (artifact, checks,
cost and blockers returned with every job).
- **One to-do:** the dashboard's Next steps -> "What to do" (Dot: `marketing_test_next_steps` +
  `marketing_owner_board`). It lists each live test's move with its owner (a decision -> CEO, account setup ->
  COO, production and posting -> Dot, the 72 h clock -> waiting), every other decision with its own buttons, and the
  Weekly planner tasks. A takeover (`state/assignments.json`) changes who does the work, never the test.
- **Posting:** Dot posts approved, QA-passed Reels through Zernio from the server (`core/reel_post.py`,
  `marketing_reel_post`; the reels-reel-post timer sends within a minute and links the post to its Test). Agents inside
  a job never publish or schedule.
- **Weekly tasks and Self:** every Weekly task has one owner and a day; Self copies days, done states and assigned
  work into each person's War Map / Calendar every 5 minutes. A saved date is not proof of placement: check the War Map.
- **Test timeline:** plans, including phase lengths (prep / posting / read), are pencil (`state/test_timeline.json`);
  real clocks win once a Test posts.
- **Media:** a video is kept only while analysis needs it. After 14 days with its analysis done it appears on the
  dashboard Storage list (`core/media_cleanup.py`, preview only); the owner presses Delete, and the dashboard then
  plays the Instagram embed. Frames, transcripts, screenshots, records and numbers stay.
- **Portfolio modes:** Ramp-up / Steady / Scale (`core/portfolio_engine.py`), each with its own goals limited to that
  mode's metrics (`core/mode_goals.py`); qualification and Stage A test cards are created automatically
  (`core/auto_tests.py`), planned until the account's launch checklist is done.

## Reel entry: stage and mode first — verified live Doc 2026-09-30

Before choosing ECs, check saved Business State/account/Test, first unfinished Macro, latest valid
result and allowed next action. State the intended stage and creative mode. Qualification/initial A
use 100% direct copy; B/Production also use direct copies only (R-MIX in state/rules_of_record.json: every
Reel is a direct copy of a source Reel; originals only after positioning is validated); C1 changes one same-story Hook/treatment and C2 translates the existing ECs to a Format.
Matched retests/repairs follow their declared parent stories and permitted packages. Keep account
operating mode (Build/Healthy/Repair/Scale), role, Normal/Trial delivery and engine separate.
An explicitly requested pre-account qualification pack may use planned slots while live Test IDs,
baselines and read dates remain PENDING; this is preparation, not proof of qualification or A PASS.
Only then resolve Cluster x Format, prepare any needed ~15-candidate EC shortlist, ask for approval
and wait before the next steps. C1/C2 do not authorize replacing existing stories with a fresh slate.
Detailed authority: `C:/Users/Administrator/.codex/skills/reels-expert/references/workflow-authority.md`.

## Qualification USR variable record — operator request 2026-09-30

For qualification and a low-USR diagnosis, read
`C:/Users/Administrator/.codex/skills/reels-expert/references/qualification-usr-thesis.md`.
Save the versioned source, outfit, background, language/audio, CTA, RV and visible-cue record
per EC/account; freeze produced V1 mappings. Check sample/setup before the single matched V2.
Prefer one eligible variable family when useful; declare all changes in a combined package.
Keep identity, Cluster, Format, stories and jobs fixed under the existing approvals/deadline.

## Current operator override: provider MCP transport

Use the official Kling MCP, official WaveSpeed MCP, and local `reels_production`
MCP bridge for Codex-facing production. The Python WaveSpeed lane uses one
persistent MCP session (`wavespeed.transport=mcp`). Kie remains the provider for
WAN and Seedance. Kling's official CLI is MCP-backed and may continue to run
already approved jobs while the remaining project executor is migrated.
These transport choices never bypass EC acceptance, exact immutable-plan
approval, provider concurrency, task-ID reconciliation, or output QA. Later
historical CLI/web transport descriptions do not override this section.

## Current operator override: parallel image candidates

After the source-linked EC and replacement outfit/background are approved, a
new exact production plan may budget three first-frame candidates and three
storyboard-image candidates per applicable EC. Dispatch each set concurrently
when provider slots permit, without exceeding shared caps. Finish the earliest
ready EC's triplet first so its video can start while the next EC's images run.
Candidate requests have distinct fingerprints and task IDs, even
when their creative inputs are identical. QA each return immediately and pick
the best candidate that passes every hard source-fidelity, identity, wardrobe,
setting, and storyboard continuity check. One further candidate is permitted
only if all three fail and its exact request and maximum charge were included
in the approved plan. Retire the EC/stage after that failure. Do not repeat an
identical request after a terminal content-review rejection; revise the
request compliantly and reapprove it. Older one-image/one-retry instructions
apply only to already approved legacy plans. The selected image feeds one
video master, followed by three offline RV edits. No prior approval for a
single image call authorizes the additional candidates.
For four or more approved ECs, start the three reusable QA/prep workers at
production approval and keep the provider queue running. Record source review
once by digest; later passes read one short EC status row and reopen evidence
only for a changed digest or a named QA exception.
For the current local C5 adapter, `scripts/c5_rolling_production.py` keeps the
approved WaveSpeed image queue and video dispatcher active together. Run its
read-only preview first; `--execute` requires the approved video-plan digest
and each image request's existing paid approval. Its events release QA work to
Codex workers as results arrive. A blocked EC is skipped without delaying
ready ECs; an approved fourth image runs only after three recorded hard fails.
The fourth can start while other ECs' initial candidates are still running;
first-frame and storyboard candidate processes share the same three WaveSpeed
provider slots across local batches.
Upload distinct references in parallel before occupying those generation
slots. Reuse recent hash-matched WaveSpeed uploads across a triplet and its
conditional fourth candidate. For locally executed Kie jobs, use the MCP
upload's public asset URL; a dashboard URL on the VPS does not publish this
PC's local files.
The rolling coordinator starts approved storyboard triplets alongside first
frames, publishes one incremental first-frame comparison sheet per EC, and
releases each reviewed storyboard to its already prepared video request.
Prepare offline RV caption text and edit presets during video generation;
align captions to the generated audio and render three variants immediately
after hash-bound master and caption QA. Independent WAN segments may submit
together only when their exact approved plan contains a reviewed independence
decision; dependent segments retain their QA-accepted A-to-B order.
For source-based storyboards, watch the ordered video and select a frame that
actually shows every action-critical object. Store the object, holder, frame
ID, and affected panels in `source_object_locks`; pass the frame as a separate
image reference and hard-check object continuity in storyboard QA. A hand-only
frame cannot serve as evidence of an object in that hand.
Provider task IDs remain in per-EC ledgers. Visual QA and offline variant
edits remain explicit worker tasks; neither is inferred from provider success.
The C5 WAN/Seedance dispatcher calls the local approval-gated Reels production
MCP bridge; Kie remains the provider, and the exact claimed EC is checked again
inside the bridge before submission.
For Codex-led Kling batches, use the runner's `--kling-direct-mcp` mode. The
commander claims each ready Kling row through the approved video dispatcher,
uses the official Kling MCP `file_upload` and `motion_control` tools with the
claimed inputs and settings, then records its generation ID before polling.
Poll that ID through official MCP `query_tasks`; pass its completed result URL
to the dispatcher's `--complete-kling-mcp` local validator. The runner skips
Kling CLI submission and polling for those rows. A claim without an ID must
be investigated before retrying.
Present the proposed outfit/background and exact paid candidate plan together
so one operator response can approve both. That plan must show the model,
input hashes, candidate count, conditional final attempt, provider cap, and
maximum spend. Record that exact approval, then start the rolling queue.
For a newly selected outfit/background, stage a per-EC JSON asset candidate
(`c5-ec-asset-candidate.v1`) containing the separately approved source-selection
file and SHA256, outfit file and SHA256, background file and SHA256, background
lock, and person-free QA file and SHA256. QA must pass person-free and
source-distinct checks and bind the background output hash. Prepare a zero-spend packet with
`python -m scripts.c5_ec_production_approval --bundle <runtime> --ec <EC> --video-manifest <file> --asset-candidate <file> --packet <file> --video-max-usd <cap>`
(use `--video-max-credits` for Kling). The packet displays the exact assets,
three image requests, conditional fourth, video request, and spend ceiling.
After the operator approves that packet digest, record it with the same command
using `--packet <file> --approve-digest <digest>`. This activates only that EC's
hash-bound asset overlay in `approved-assets.json` and its paid plans. A failed
approval rolls back the asset and paid records; other EC approvals remain intact.

## Current operator override: VPS Reel inbox

The Work tab now holds a shared EC page with script beats, H/S/T/A/Q/P,
production choices, variants and Test links. Keep the standalone source review
for full evidence. Codex saves the finished EC session through
`python -m core.reel_workspace --vps save <json-file>` with the current revision;
the VPS is the authority and stale revisions are rejected. In the page, a Test
shows planned EC/RV slots separately from published scoring evidence. A queue
output attaches to its RV after completion; external/local outputs use the
workspace attach command after QA. Preserve approval and production gates.
Use Work's lifecycle and Test filters, search, and pages as the EC list grows.
Archive finished work to hide it from the active list; use Trash for recovery.
Permanent deletion is limited to unused plans with no output, live post or queue
history. A linked post URL organizes Work; Test scoring still uses its own evidence.

- The Content Inbox inside Work is for queueing rough briefs and uploading playable source/reference assets in
  advance. Creative development, instruction confirmation and approval happen with Codex in chat.
- A queued brief may store intent, method, character, batch, preferred or locked engine, Strategy
  Cluster, attachment roles and freeform instructions. These fields are inputs to planning, not an
  automatic generation command.
- Each new dashboard brief selects an existing Strategy Cluster or names a proposed new one. Selecting
  the cluster does not prefill job-level Reel DNA. The operator may fill the six Reel-specific fields
  directly: Hook, Situation, Trigger, Central Action, Viewer Question and Payoff. In manual mode,
  preserve those entries and clarify blanks or ambiguities during planning. In Codex mode, use any
  entries as seeds, build the missing fields and confirm the complete DNA in chat. In skip mode, leave
  all six fields blank.
- After confirmation, write the production fields back to the queue and create an immutable plan.
  Any later edit invalidates approval. Make paid calls only after the operator approves the exact plan.

## Current operator override: deterministic Iterative OFM

- `core/iterative_ofm.py` is the decision authority for new tests. The output always separates the
  declared stage, gate status, evidence result and next permitted action. Missing metrics remain
  unknown; incomplete/equal-age samples remain `WAIT`; invalid tracking or fixed conditions cannot be
  scored. Older campaigns remain `LEGACY` until explicitly migrated.
- A new test version must be created through `create_campaign_version` / Campaign action `new_version`.
  It receives a new Test ID, increments `test_version`, records the superseded test, and resets raw
  evidence, sample, repairs and winner state. Never copy an old PASS into the new version.
- Load `core/business_state.py` before creating test-bound content. Treat ICP, Position, Brand Core,
  account/role, Strategy Cluster, Format, Test ID, baseline, sample, current KPI, repair budget and
  protected Production winner as explicit state. Parent changes require operator approval.
- Enforce that boundary in both Business State and Campaign storage. A Campaign API request cannot
  replace ICP, Position, Brand Core, Face or relationship role without `owner_approved=true`; selecting
  a test with different active parent pointers must present the exact owner-confirmation step first.
- Before creating an EC from a source Reel, convert the local frame/transcript inspection into
  `reel-intelligence.v1` with `core/reel_intelligence.py`, then complete it using
  `prompts/REEL_INTELLIGENCE_ANALYZER.md`. Every observed field cites frame or transcript IDs;
  unknowns remain unknown; proposed adaptations stay separate. Only complete records feed the
  evidence-preserving Strategy Cluster ingredient bank.
- A queued/local source video enters that flow with `python -m core.reel_intelligence inspect-video`.
  The command hashes the source, extracts timed frames, runs local Whisper when speech exists, and
  returns an evidence-only draft. It never invents H/S/T/A/Q/P or performs the multimodal semantic
  review by itself.
- Create source-linked Execution Concept cards through `core/episode_cards.py`; fill H/S/T/A/Q/P and
  reject Hook rewrites disguised as new stories. Validate the complete stage batch with
  `core/iterative_factory.py` before queueing.
- For every spoken EC, attach a `dialogue_plan` with the fresh script, cadence/vocabulary notes and the
  analyzed market Reel IDs that inspired the language. At least one cited dialogue ingredient must
  carry real `transcript:*` evidence. Preserve the source market's sentence length, casual vocabulary,
  looseness and escalation rhythm. Generic polished dialogue or invented lineage is `MISSING_EVIDENCE`.
- Before dialogue drafting, complete a `source_scene_review` for every cited dialogue Reel: watch the
  full ordered sequence; list visible and implied characters; attribute every usable transcript turn;
  describe each character's actions and camera relationship; and flag uncertain attribution. A
  deleted/unavailable Reel, missing audio, or unresolved attribution for the cited line cannot supply
  dialogue lineage. Keep observed source dialogue separate from proposed adaptation dialogue. Read the
  proposed conversation aloud and reject explanatory premise lines, generic commands, advertising
  language, or unnatural multi-step instructions that are not supported by the source cadence.
- After checking stage and creative mode, fresh-EC selection uses about 15 source-linked candidates,
  or the stated count, within the
  chosen Cluster and Format. Show the entire shortlist and ask for approval. Wait for that approval
  before full authoring, assets, production planning or generation unless that exact next step is
  already authorized. Show distinct source-story count and any cross-account reuse; record per-EC
  decisions and advance only approved choices. Review full draft batches together when requested;
  sequential review applies only when explicitly requested. Store each authored EC in its own
  directory and standalone document with every playable source, complete transcript, character map,
  timed action/camera review, evidence-linked H/S/T/A/Q/P, proposed adaptation, final dialogue,
  production route and approval state. The batch board summarizes and links those documents;
  acceptance or changes are recorded per EC, and paid-plan approval remains a later gate. A
  multi-source EC requires full review of every contributing Reel and an explicit source-to-DNA map.
- Qualification V1 and initial Stage A use 100% direct-copy market ECs. Select three distinct source
  Reels inside one locked Cluster × Format. Copy each full Hook → Retention → Reward
  (H→S/T/A/Q→P), story, roles, beats, dialogue function and payoff. For the initial package, change
  only model identity, outfit and setting/background; bind approved or QA-passed replacement assets.
  Use the same three declared presentation RV jobs across ECs; keep each source HRT and payoff fixed.
  Qualification V2 preserves matched stories. Separate USR repairs may change a declared
  compatible package; changed story/payoff means a new EC ID. For initial source copies, exclude
  sources that require a role reversal, new premise or different payoff.
- Script check: the script combines dialogue with visible actions and reactions in order. H opens;
  S/T/A/Q develop the middle; P delivers the outcome. These are primary inspection areas; the
  opening may contain S or T, and unused non-story fields may be N/A. Check sequence and delivery
  before EC approval. Qualification/initial A preserve the source sequence; Stage B writes a fresh EC. Pacing, acting,
  framing, captions and sound can affect every part. This adds no field, KPI or PASS rule.
- Stage recipe: Qualification V1 uses 3 EC × 3 RV as nine Normal Reels to set the baseline; qualify
  on clean setup/status/tracking + organic USR ≥40%. Stage A uses that same source-copy recipe; score Attention → USR → PVR after the
  full final read. If no EC is strong and most/all miss Attention, test a new Cluster. If fewer than
  two ECs qualify after required repairs, keep useful evidence and test fresh ECs in the same pair under
  a new full-sample A Test ID; no A PASS. Stage B starts after A PASS and supplies fresh ECs using
  evidence-backed HRT cues. Watch holds + sends ≤5/1,000 → one hidden value drop in the next declared
  test, if the story fits; low replays → inspect the payoff first. These signals guide tests, not PASS.
- Approve the source-linked EC before selecting production assets. Then ask the operator for the new
  outfit and background, unless the operator explicitly says to choose them. The normal direct-copy
  path is storyboard-first: WAN for ordinary 1:1 copies, Seedance for complex/multi-character/long
  stories, Kling Motion Control for bounded-motion talking heads (using a supplied saved Element), and
  SCAIL for dancing or movement-only copies. Review full-body walk-ins/complex action for WAN/Seedance. Once the ECs and production plan are approved, independent
  jobs may be prepared concurrently under the batch coordinator; only the coordinator dispatches paid
  calls.
- Author new ECs as `execution-concept.v2` and complete `source_fidelity` before storyboard work.
  Review the complete source with at least twelve distributed frames, denser sampling for longer or
  fast-action Reels, a complete timestamped transcript or explicit `no_speech`, and burned-in
  captions/on-screen text. Record source observations, planned adaptations and frame/transcript
  evidence for setting, camera, action sequence, dialogue rhythm and payoff structure.
  From Stage B onward, `source_mechanic_remix` preserves at least four of five dimensions. Dialogue cadence alone cannot
  justify a source-faithful remix when the setting, camera, action and payoff have been replaced;
  validation must fail that plan before storyboard or provider spend.
- From Stage B onward, use `source_fidelity.mode=multi_source_dna_synthesis` when building an entirely new EC from several
  proven inputs. Map each H/S/T/A/Q/P field to stable ingredient IDs or mark it as an
  `original_connector`, add a transformation note for every field, ground at least three DNA fields,
  and cite at least two distinct evidence sources. A synthesis may create a new location, camera plan,
  action sequence and payoff; its evidence lineage must remain explicit and reviewable.
- On a qualified account, `A_PASS` authorizes Production and starts fresh Stage-B EC supply. Faithful
  adaptations, coherent remixes and evidence-linked original concepts are eligible; plan continuing
  supply toward 70% faithful adaptations, 20% coherent remixes and 10% originals. A formal Stage-B test,
  C1 and C2 are optional; `B_PASS` scores Stage B but is not required to start Production. Do not add a
  separate confirmation batch after a valid A, B, C1 or C2 PASS.
- Resolve the environment before storyboard generation. Select a genuinely matching asset from the
  character's approved background folder or generate and QA a clean location plate from cited source
  frames. Generated plates remove the original subject and captions while preserving room geometry,
  props, camera position, lighting and exposure. Save the chosen asset in `background_plan`; do not
  allow the storyboard model to invent a substitute room.
- If Account Qualification has no mature owned EC, a draft may use
  `evidence_mode=qualification_bootstrap` with `qualification_bootstrap.stage=account_qualification`,
  transcript-linked market evidence and an `unproven_draft` label. This exception cannot be used in
  later stages and never promotes the draft without mature published results.
- Unlock the dashboard EC Factory only after a scored Stage-B `B_PASS` or protected Production record.
  Declaring the Stage-B label or retaining an old plan toggle never substitutes for the gate result.
- Initial direct-copy Stage A needs analyzed market evidence and a qualified account/baseline;
  it does not require a previously qualified owned EC. Later supply uses market and mature owned evidence. From
  Stage B onward, entirely new ECs are valid through `multi_source_dna_synthesis`; ungrounded ECs and fabricated source
  references are invalid. If a required source class is unavailable, return `MISSING_EVIDENCE`.
- Resolve the approved EC's references with `core/brand_assets.py`. Explicit job attachments override
  the selected Brand Core. Keep identity, body, expression, hair, wardrobe, setting, prop, supporting
  character, first-frame, storyboard, motion and audio roles distinct. Missing or conflicting roles
  block dispatch; experimental assets require review. An identity-version change requires owner approval.
- For storyboard work, build a `storyboard-package.v1` through `core/storyboard_pipeline.py`.
  Source copies require complete Reel Intelligence, eight ordered source frames and two distinct
  identity pictures. Original concepts require complete Reel DNA and eight proposed panels. Complete
  and review all eight panel descriptions, generate the storyboard image, and approve its image QA
  before compiling a provider handoff. Seedance receives the storyboard as Image 1 and both identity
  views as Images 2 and 3 with no reference video. WAN must declare its method. The cost-controlled
  continuous-copy default uses face as Image 1, body as Image 2, and one clean opening frame containing
  the approved scene and wardrobe as Image 3; the storyboard stays offline for planning and QA. Add
  the original Reel as Video 1 only after explicit approval of the extra reference-video charge. Only
  a WAN concept with intended cuts may submit the storyboard as an image reference. WAN uses Kie's
  verified `wan/3-0-video` model.
  The storyboard package does not decide the generator or method.
- Diagnose Attention, then USR, then PVR. Repair only the first failed KPI and respect the one-package
  budget for USR and PVR. Watch/replays, non-follower share, sends and saves guide the next declared test;
  they never change PASS. A downstream failure cannot mutate a protected Production winner.
- Score Attention from a frozen preceding-nine baseline plus the complete 3 EC x 3 RV matrix. For
  every RV retain raw views, accounts reached, 3-second watch percentage, skip percentage and valid-data
  status. Derive Strong EC and Qualified EC results from those rows, including raw USR and PVR counts;
  a manually entered aggregate flag or percentage cannot award a pass. Missing raw facts remain
  `UNSCORED`, while an invalid baseline, matrix or RV invalidates that attention window.
- Produce the initial Qualification/A presentation matrix as three paid EC masters and three postproduction exports per master. RVs are
  edits of the same QA-approved master, not separate WAN/Seedance/Kling/SCAIL generations. Lock the
  generated story, performance, dialogue/audio, duration, identity, wardrobe and location. By default,
  use one shared caption-style axis: RV-A control, RV-B style A, RV-C style B. Keep wording, timing
  and framing fixed. Daily Stage-B supply can use one Reel per fresh EC; C1 may need a separately
  approved master/audio for its declared treatment. Any change to story, dialogue, action sequence, outfit or setting creates a new EC or
  requires a newly approved master. Cost plans count one provider render per EC plus edit/export costs.
- Score C1 from at least three complete raw control/challenger pairs with the story fixed inside each
  pair and one treatment axis across the batch. Derive matched uplift and every guardrail; do not accept
  typed uplift or pass flags. A qualified-account `A_PASS` authorizes Production and fresh Stage-B EC
  supply. Formal Stage B, C1 and C2 are optional tests; no separate confirmation batch follows a valid
  test PASS.
- Route each approved EC through `core/production_router.py`. WAN handles most straightforward 1:1
  character/outfit/background copies. Kling Motion Control handles talking heads. AIO SCAIL-2 handles
  dance, choreography, and movement-only copies. Seedance handles complicated videos, long narrative
  stories, complicated blocking, or multiple characters and defaults to storyboard. WAN/Seedance
  provider video input is chosen per Reel for motion fidelity versus cost. A saved queue choice wins,
  and the operator approves the exact engine, method, and input choice. Missing inputs stay visible.

### Current production routing table

| Reel requirement | Default recommendation | Provider / method |
|---|---|---|
| Dance, choreography, or movement-only copy | AIO SCAIL-2 | Accepted GPT identity/first frame + required driving video |
| Talking head | Kling 3.0 Pro Motion Control | 1080p, source aspect ratio, no prompt by default; driving video required |
| Most straightforward 1:1 character/outfit/background copies | WAN 3.0 | Kie; face + body + clean opening frame by default; add Video 1 when exact motion fidelity justifies its cost; 720p 9:16 |
| Complicated video, long narrative story, blocking, or multiple characters | Seedance 2.0 | Kie; storyboard by default; add provider video input only when exact motion fidelity justifies its cost; 720p 9:16 |
| Static carousel | Image/carousel lane | GPT Image 2.5 Sunburst; 3:4 |

This table and `core/production_router.py` are the current authority. A saved per-Reel selection may
override a recommendation, but it must be frozen in the immutable plan and approved before spending.
- WAN one-take prompts start with `Generate single shot.` and use separate image/video numbering in
  upload order. State each reference's control boundary, then describe the continuous performance in
  prose, the exact spoken line, audio intent, and the fixed or moving camera. Do not include panel
  numbers, shot lists, timestamped beats, montage language, or the eight-panel contact sheet when the
  requested output is one uninterrupted take. Use `No background music.` when music is unwanted.
- The immutable queue plan is the review surface. It must include the OFM gate, engine/method,
  preproduction, prompt family, required and missing inputs, settings, audio handling, postproduction,
  dispatch availability, cost and digest before approval.
- After generation, run `core/production_qa.py`. Accept only `PASS / ACCEPT_OUTPUT` with frame or
  timecode evidence for every required lock. Missing evidence remains `UNSCORED`; failed checks create
  a scoped regeneration brief that preserves the approved EC, storyboard, Brand Core locks and all
  checks that already passed.
- Every published test Reel must carry `reel-lineage.v1`: Account, Test, Position, Brand Core,
  Strategy Cluster, Format, Execution Concept and Reel Variant. Zernio metrics count toward OFM only
  when that chain is complete for the same test. Keep raw profile-visit/reach and organic-US/total
  reach numerators and denominators; never manufacture a missing USR value. Changing a known lineage
  parent requires owner approval and a revision record.
- Work saves an immutable creative revision with script beats and production choices. Test assignment
  and the approved production plan pin that revision. A new same-story RV is reviewed as a new
  treatment revision; an altered story/payoff is a new EC. Do not run an old queue item with a newer script.
- Link each published RV to the declared Test/version and posting time in Work. If the Test write
  fails, retry the pending link; do not count it as Test-linked until lineage and sample both agree.
  At the valid equal-age final read, promote only qualified, fully linked ECs into the owned EC bank.
  Keep the EC result separate from the batch PASS or miss.
- Zernio may fill blank per-RV views, accounts reached, skip rate and profile-visits/reach counts when
  the same-test lineage is complete. Preserve non-null operator entries. Leave 3-second-watch percentage,
  organic-US reach and data-validity missing unless they were separately measured or confirmed.
- Treat the account-wide profile-visits/views percentage as funnel context only. It is not the Reel PVR
  gate, which always uses raw profile visits divided by same-Reel reach. Binding a Test ID in the Create
  inbox carries its account, stage, Cluster, Format, Position and Brand Core into the immutable plan;
  it does not authorize generation unless the current evaluator action permits that exact content.
- Carousel Intelligence remains separate from Reel Intelligence: ordered slides -> Hook/sequence/
  Payoff/Format/Strategy Cluster -> carousel ingredient bank -> carousel EC -> slide storyboard ->
  Brand Core asset plan -> image pack. Carousel performance may never award a Reel RV, Reel EC or
  Reel Cluster PASS.
- Carousel Clusters have their own taxonomy and `CC*` namespace. They never inherit Reel Strategy
  Clusters. If a similar Context x Core Tension exists in both media types, create and test it
  independently in each system.
- Market Intelligence and Strategy Clusters use explicit `Video Reels` and `Carousels` filters. They
  share Cluster labels only; their cards, source counts, tests, samples and results never mix.
- Every new scrape enters the matching media type's `Uncategorized` queue. Codex may propose a Cluster
  after reviewing the full video or ordered slides, but assignment requires operator review.
- Carousel tests run a separate nine-post, seven-day equal-age pilot. The first valid nine establish
  the carousel baseline; later windows test the carousel lane. A useful pilot yields a carousel-only
  signal and fresh-EC next action, never Reel PASS or an invented confirmation batch. Carousel work
  can run alongside Reel tests and production.

### Iterative OFM decision details

Use the live **20K - NEW** master for thresholds and decision order; use **Iterative OFM to 20k
(Action)** for diagnosis. The 2026-10-18/20 owner design overrides qualification (replaces Day 5 / 9 Reels / 40%).
Read the maintained `reels-expert/references/workflow-authority.md` for entry order and runtime gaps. If code and master differ, report the mismatch before awarding a result.
Qualification Day 1 is the first posting day. V1 = 3 source ECs × 2 RVs = 6 valid, equal-age, unboosted Normal
Reels with ≥3,000 combined reach, read 72 h after the LAST Reel. A valid V1 below 30% weighted organic USR may run one
matched V2 (6 Normal Reels, same stories, changing only Outfit / Background / Presentation; language, music and CTA
stay locked) with its own 72 h read. The owner records QUALIFY for a valid ≥30% organic USR with clean
setup/status/tracking, or REPLACE for a valid V1 miss plus a valid V2 below 30%. Missing US% under 100 reach is not
measurable (never 0): with no valid read it is the owner's call (QUALIFY, V2, replace or wait), never an automatic
replace. A failed qualification shows on Next steps as one decision: retest once (V2), replace (archive; a Ready
account takes the slot) or keep. Preserve the old account's history; neither version uses A's Attention or PVR
thresholds.

Declare an account USR limit of two or three valid six-Reel misses before testing; default three.
Count each distinct, completed A/B or associated repair Test ID only when Attention passes and USR
<30%. Show contributing IDs. Do not count invalid/incomplete windows twice, reset on a Cluster change
or raise a two-window limit mid-test. At the limit, return BROKEN and replace the account. Keep the
one-USR/one-PVR full-sample repair budget per candidate. A strong EC cannot extend an old A window;
fewer than two qualified ECs require a fresh full-sample A Test ID in the same pair.

Formal Repair is separate from candidate USR repair. For a previously qualified account with
account-wide decline, prepare a replacement with Trials access, then compare both for seven fixed
days at 2 Normal + 5 meaningful Trials daily per account. Boost only the original at $5/day, US-only,
Advantage+ off: Reel A Days 1–3 and Reel B Days 4–6. Keep replacement and Day 7 unboosted. At Day 7
score the raw packet with `core.formal_repair.evaluate` or a `formal_repair` Campaign; then
apply replacement overrides first (restriction, or replacement ≥1.5× organic US reach with equal or
better downstream results). Otherwise KEEP needs organic USR ≥40% on ≥3 comparable unboosted Reels,
US click share ≥40% and sustained subscriber/buyer quality. FOCUSED RETEST needs both US measures
≥25%, one <40%, and usable buyer quality; select either culture/persona cues or replacement.
Otherwise REPLACE for either measure <25% or paid-only improvement. Record evidence for qualitative
buyer quality; missing evidence cannot produce KEEP. Do not give a new account a Repair week.

For diagnosis, sum raw counts before dividing: USR = organic US reach/reach; PVR = profile visits/
reach; non-follower share = non-follower reach/reach; sends, saves and profile visits per 1,000 use
their count/reach × 1,000. Diagnostic targets are ≥60% non-follower share, >5 sends/1,000 and >10
saves/1,000. Watch/replay evidence has no universal pass threshold. Missing Insights = N/A.
Inspect Hook, progressing action/dialogue/reaction and actual Payoff, then choose a next test for
opening, retention, value drop, US cues or profile curiosity. Diagnostics never change PASS or an
active window.

Gate 6 uses three separately attributed transitions: bio-link clicks/profile visits ≥30% after
≥200 profile visits; Platform-card clicks/oopsie.bio visits ≥90% after ≥100 visits; Platform visits/
card clicks ≥90% after ≥100 clicks. Allow 72 hours after each step's sample. Repair the first miss
with one variable from the applicable menu: bio CTA/pins/picture/Highlights/feed/reason/trust; card
CTA/picture/background/wording; or deep link/redirect/speed/link provider/Instagram browser.
Profile creative changes require a PVR recheck.

Gate 7 requires new subscribers/Platform visits ≥12% after ≥500 attributable visits and new
subscribers/attributable Instagram views × 1M ≥400 after ≥250,000 views. ≥600/1M is strong. Validate
subscriber yield with another independent 250K-view window or 1M cumulative views; keep validation
status distinct from initial PASS and acquisition protection. With low Platform CVR, test one banner,
bio, picture, content quantity, model consistency, free-page position or promise-match variable.
With passing CVR but low yield, preserve the page and repair the first upstream leak.

Gate 8 requires first PPV buyers/new subscribers ≥12% after ≥400 attributable subscribers observed
seven days each; repeat buyers/first buyers ≥30% after ≥160 first buyers observed fourteen days each;
and first buyers/attributable Instagram views × 1M ≥48. Test repeat only after first-buyer CVR
passes. Change one first-buyer variable (welcome, PPV delay, teaser, price, curiosity, chatter,
free-content count) or one repeat-buyer variable (quality, follow-up, segmentation, relationship,
second offer, continuity, teaser match) per version. A buyer miss repairs the buyer system or first
upstream leak while preserving a valid subscriber Polaris. Pass the same-version mature 30-day cohort
to economics; do not pool versions or double-credit shared-link conversions.

---

## Current operator override: manual market classification

This override supersedes older automatic Gemini research instructions:

- The Positioning & ICP competitor list is a staging queue. Adding creators performs no network or
  browser work. Scrape only after the operator clicks **Run scrape** or saves an explicit schedule;
  apply that creator's Reel-count limit and minimum days-between-scrapes setting.
- New scraped outlier URLs go to `Uncategorized` with zero model calls.
- The operator assigns Strategy Clusters in Market Intelligence; rescans never replace those
  assignments. Strategy Cluster means recurring `Context × Core Tension`; Format remains delivery
  grammar such as talking head, POV skit, two-person dialogue, or carousel.
- `core/trend_analysis.py` reads the existing Market library after a scrape. It counts mapped Cluster
  repetition and durable Instagram audio identifiers across creators and 3/7/14/30-day windows.
  The Trends panel shows a pattern only when at least three Reels from three independent creators
  occur inside the latest 14-day window and at least one use is observed in the latest seven days.
  Candidate, historical, and fading patterns remain audit
  evidence and must not be displayed as current trends.
- Mapped Cluster and sound calculations are deterministic. Codex is reserved for suggesting a
  Cluster for `Uncategorized` Reels, and the operator reviews the suggestion before assignment.
  Similar transcripts never prove that two Reels use the same sound.
- A rising Cluster or sound is market permission to test only. It never supplies an owned PASS,
  Stage A PASS, or CORE designation, and it never changes a locked OFM test window.
- Codex CLI selects a clear face/body hero from already-saved outlier frames or carousel slides.
  Do not rescan Instagram or call Gemini solely to obtain a card face.
- Automatic niche re-diagnosis is disabled.
- Gemini may be used only when Codex explicitly needs rich video/audio analysis and the operator
  approves that credit-bearing call. It is not part of scraping or default categorization.

### Positioning / ICP research contract

- Use exactly **10 recent Reels + 5 outlier Reels** per competitor (deduplicated by Reel ID), and
  inspect the complete available frame sequence for every selected Reel. Record speech/music-only
  review and missing-media states before writing conclusions.
- Fill all **12 canonical fields**: Face archetype, Broad Persona, Position, Relationship role,
  Recurring Strategy Clusters, Dominant Format, Proof signals, Market proof, Saturation, Novelty
  dependence, Buyer compatibility, and Hypothesized ICP.
- Every field requires its own evidence item and a status (`observed`, `inferred`, `unknown`, or
  `pending_batch_comparison`) plus confidence. Unknown market facts stay unknown.
- Evidence must resolve to the full clickable public Reel URL, not only a Reel ID, internal row ID,
  screenshot name, or account URL. Keep the selected-Reel URLs in `Analyzed Reels`; do not repeat the
  same links under every canonical field.
- Use the dedicated `Positioning proof signals` column for the Reel combinations supporting recurring
  experience + relationship role + payoff, and `ICP proofs` for the Reel links and explanation behind
  each Hypothesized ICP variable.
- Position and Relationship role must explicitly tie recurring experience + role + payoff to named
  Reel URLs. Hypothesized ICP must place 2–3 named Reel URLs after its repeated-signal sentence.
  Strategy Clusters, Proof signals, Market proof, and Dominant Format must list the URLs used for
  each pattern or count.
- Keep METHOD, REAL COMPETITOR EVIDENCE, OWNED RESULTS, and PROPOSED CREATIVE CHOICES separate.
  Never use the fictional Beginner Bridge as market evidence or invent demographics, sales,
  motivations, buyer status, or offer capabilities. Do not lock ICP-01/POS-01 until the operator
  approves a candidate after the required checks.

- **Audio rule:** Run Whisper on every selected Reel and use the resulting transcript when it is
  intelligible. Record speech/music/laugh-only status. Ask the operator only when Whisper is genuinely
  ambiguous, contradictory, or unavailable; operator confirmation is not required for a clear Whisper
  result.
- **Personal review gate:** The primary agent must personally review the profile/grid and every selected
  Reel one by one. For each Reel, inspect the complete available frame sequence (minimum 12 dense
  frames where available), captions/on-screen text, and Whisper result before filling any field. A
  contact sheet, montage, cached summary, or automated label can help locate evidence but cannot replace
  individual review. Any item not personally reviewed remains provisional and must not be presented as
  complete.
- **Field-by-field deep-review gate:** This evidence requirement applies separately to every one of the
  12 fields. Before writing a field, synthesize the entire creator evidence stack—not one Reel or a
  sample—including profile/grid screenshots, all selected Reels, all available frames, all Whisper
  transcripts/audio statuses, captions/on-screen text, public metrics, and visible setting/prop/
  language/US-culture cues. Then write the complete field prose, status, confidence, unknowns, and
  specific Reel evidence. If that full stack has not been reviewed, leave the field provisional rather
  than filling it from a shortcut.
- **Recurring-experience description:** Before naming the Position, explain the recurring scene in full:
  ordinary context; creator action or initiation; other-person/group/viewer response; escalation or
  reversal; and recurring emotional/social payoff. A short category label or compressed phrase is not
  an acceptable derivation. The final Position cell is the method's short 3–7-word mental association
  / owned meaning; keep the full scene explanation in Positioning proof signals and field-evidence notes.
  Relationship role and proof signals remain separate and must include named
  Reel evidence links.

#### Position reading procedure (locked, expressive but evidence-bounded)

1. **Watch the sample broadly.** Review 5–10 representative Reels spanning ordinary posts and
   high-performing/outlier posts, plus the profile bio and pinned posts. For the locked competitor
   sample, use the full selected Reel set and its complete frame/audio evidence; do not choose only the
   most viral examples.
2. **Write three observations before naming a Position:**
   - **What repeatedly happens?** Describe the recurring situations, actions, settings, and interaction
     sequence.
   - **What role does she play?** Describe what she consistently does inside those situations, without
     turning a single action into a personality claim.
   - **What payoff keeps returning?** Describe the recurring joke, reveal, reaction, reversal, or
     outcome that closes the interaction.
3. **Describe the follower experience.** Complete: `People following this account can repeatedly
   expect ____.` Describe the observable content experience. Do not automatically convert sexual or
   suggestive material into “girlfriend,” “crush,” or another relationship label unless the repeated
   evidence supports it.
4. **Run the consistency check.** Ask: `Does this happen consistently, or am I basing it on one Reel?`
  A claim such as “she makes the first move” requires several selected Reels in which she actually
  initiates. Remove invented traits and unsupported viewer motivations. This check is about whether
  the description fits this account, not whether other accounts use the same pattern.
5. **State the core desire it may satisfy in men.** Add a separate, clearly labeled hypothesis about
   the male audience desire suggested by the repeated experience (for example, being actively wanted,
   chosen, entertained, challenged, or included). Tie it to observed scene mechanics and Reel evidence.
   This is an inferred content hypothesis—not verified follower motivation, buyer intent, or sales proof.
6. **Write the Position in two levels.** First write a readable, contextual derivation note explaining the
   account’s repeated content experience without over-specifying or turning it into a slogan. Then write
   the canonical Position value as a plain 3–7-word mental association / owned meaning. The derivation
   follows `Kind of girl she presents as + Recurring
   experience for the audience + Relationship role + Recurring payoff + Proof signals.` The formula line
   must be stored in Positioning proof signals and evidence notes rather than pasted into the Position
   cell. Use “girl-next-door” only when the broader Persona
   supports that presentation; otherwise describe the supported behavior directly. The Position is an
   evidence-grounded summary, not a uniqueness claim. The required review scope is exactly 15 selected
   Reels when available (10 recent plus 5 outlier, deduplicated); if fewer exist, state the shortfall.
- **Context-compaction recovery gate:** After any context compaction, interruption, or restart, reload
  this SOP, `AGENTS.md`, and the positioning-research playbook. Rebuild the active creator checklist
  from persisted `state/` and Sheet readback. Verify selected-Reel count, complete-frame review,
  Whisper coverage, all-field coverage, and exact column alignment before continuing. Never use a
  chat summary as a substitute for persisted evidence; unresolved gaps stay provisional and trigger
  re-audit.

#### Non-compressible Position and ICP formulas

These formulas are locked from the positioning method. They are required output structures, not
optional shorthand. Never collapse them into a label, semicolon list, or generic summary. Write each
component as a complete, readable sentence and preserve the unknowns.

- **Position derivation:** `Kind of girl she presents as + Recurring experience for the audience +
  Relationship role + Recurring payoff + Proof signals.` Use this complete derivation in Positioning
  proof signals and evidence notes. The canonical Position value is the resulting plain 3–7-word
  mental association / owned meaning. Do not make a bold slogan or confuse it with Persona or a
  proposed creative idea.
- **ICP hypothesis formula:** `Adult market; Language / cultural code; within Audience context.
  Core desire. Relationship role. Top triggers. Profile continuation. Paid continuation.` Every ICP
  cell must explicitly include all seven components in that order, using full prose. Example shape:
  `ICP hypothesis: Adult market US; English dialogue with US-coded ordinary settings as a cultural-code
  hypothesis, within adult dating/sexual-humor viewing context. Core desire: feel actively wanted and
  chosen without initiating first. Relationship role: initiator / pursuer. Top triggers: she makes the
  first move; ordinary interaction flips into a suggestive advance; the man reacts with surprise.
  Profile continuation: more episodes with the same initiator character. Paid continuation: hypothesis
  only — more direct/private/exclusive/personalized continuation.`
- If a value is unknown, write `unknown` explicitly in that component; do not delete or compress the
  component. Put Reel links and the explanation of repeated signals in `Positioning proof signals` and
  `ICP proofs`, not in place of the formula's prose.

#### All 12 fields are non-compressible

The same no-compression rule applies to every canonical field, not only Position and ICP. Each of the
12 fields must contain a complete, specific conclusion (or an explicit `unknown`), its own status and
confidence, and concrete reasoning grounded in the selected evidence. Do not replace a field with a
single tag, a score without explanation, or a shorthand that drops the requested dimensions. The 12
fields are: Face archetype; Broad Persona; Position; Relationship role; Recurring Strategy Clusters;
Dominant Format; Proof signals; Market proof; Saturation; Novelty dependence; Buyer compatibility; and
Hypothesized ICP.

#### Complete Sheet column contract

The operational columns created around the 12 fields are mandatory and must never be skipped, merged,
or shifted. `Competitor Review` order is: Model frame; Creator; Profile URL; Workflow state; Reviewed
at; Row ID; Revision ID; Face archetype; Face archetype status; Face archetype confidence; Broad
Persona; Broad Persona status; Broad Persona confidence; Position; Why This ICP Loves This Position;
Proof signals; Position status; Position confidence; Positioning proof signals; Relationship role;
Relationship role status; Relationship
role confidence; Recurring Strategy Clusters; Recurring Strategy Clusters status; Recurring Strategy
Clusters confidence; Dominant Format; Dominant Format status; Dominant Format confidence; Proof signals
status; Proof signals confidence; Market proof; Market proof status; Market proof confidence; Saturation;
Saturation status; Saturation confidence; Novelty dependence; Novelty dependence status; Novelty
dependence confidence; Buyer compatibility; Buyer compatibility status; Buyer compatibility confidence;
Hypothesized ICP; Hypothesized ICP status; Hypothesized ICP confidence; ICP proofs; Likely Demographics.
`Field Evidence` and `Analyzed Reels` must retain their model-frame, field/reel, status, confidence,
reasoning, clickable-link, evidence-ID, revision, and demographics columns. Validate header/value counts
and read back all three tabs after every sync.

#### Locked field-by-field fill rules (do not compress)

Use these definitions for every competitor row. Each value must be complete prose, followed by its
status, confidence, and evidence reasoning. Do not substitute a vibe, demographic assumption, or a
single adjective for the defined field.

1. **Face archetype:** Describe only the visible, repeatable presentation of the creator's face,
   hair, makeup, styling, and recognizable visual identity. Do not infer ethnicity, age, or identity.
2. **Broad Persona:** Use a short category-level archetype, normally 1–4 words, such as `Girl-next-door`,
   `College girl`, `Goth girl`, `Glamorous girl`, `Sports girl`, `Gamer`, `Cosplay girl`, `Fitness girl`,
   `Domestic girl`, or another evidence-supported lifestyle, occupation, hobby, or subculture label.
   This field is a label—not a paragraph and not a compressed Position. Do not append settings, actions,
   humor, relationship role, or format. Put those details in Position, Strategy Clusters, Dominant Format,
   and Proof signals. If two labels are genuinely necessary, join only the category names with `/` (for
   example `Goth / alternative girl`) and keep the result readable at a glance.
3. **Position:** Write the method formula: recurring experience + relationship role + recurring payoff,
   then connect it to named Reel evidence. Position is the market meaning she repeatedly occupies, not a
   proposed creative idea.
4. **Relationship role:** State how the viewer is positioned relative to her in the recurring scene
   (for example initiator/pursuer, desired crush, teasing partner, observer). Ground it in repeated
   actions and reactions, never in invented buyer psychology.
 5. **Recurring Strategy Clusters:** Write each distinct repeatable pattern as **Context × Core Tension**.
    This follows the positioning method's question: **“What recurring show does she live in?”** `Context`
    names the recurring world or situation; `Core Tension` names the conflict, contrast, or unresolved
    pressure that makes the show meaningful. Add the repeated escalation and payoff after the pair only
    when it clarifies the show. A valid entry is therefore `Context × Core Tension → recurring escalation /
    payoff`, not a list of settings, formats, outfits, or hobbies. Do not substitute Format (delivery
    grammar), Execution Concept (one episode), or Reel Variant (one treatment). Name distinct clusters,
    require recurrence across multiple selected Reels, and attach the exact supporting Reel URLs.
    **Plain-language construction rule:** `Context` answers **“What is happening?”** in the recurring
    show (for example, a date, a public question, a family/social interaction, a recreation activity,
    or a direct-address moment). `Core Tension` answers **“What makes this situation interesting?”**
    (for example, hidden competition, sexual misunderstanding, feminine-versus-masculine contrast,
    awkward social pressure, taboo, curiosity, spectacle, or a norm reversal). The tension must explain
    the viewer's unresolved question or pressure; it must not merely repeat the prop, location, topic,
    or camera format. Use the shortest concrete wording that lets an operator immediately generate a
    family of new episodes. Examples from the method are `Masculine Activity × Feminine Contrast`,
    `Dating × Hidden Competition`, and `Flirty Conversation × Sexual Misunderstanding`. “Viral,”
    “public,” “girl with a gun,” “car Reel,” or “controversy” alone is not a Strategy Cluster.
    At the individual-Reel level call it a **Candidate Strategy Cluster**; promote/merge it into a
    recurring cluster only after the same Context × Core Tension pattern is supported by multiple
    selected Reels. Keep the episode's literal Hook, open loop, Payoff, and delivery Format in their
    own fields.
6. **Dominant Format:** Describe the observable production format—talking head, direct-to-camera,
   two-person skit, group game, public interaction, dance, montage, caption-led clip, etc.—including the
   recurring camera/edit/caption treatment.
7. **Proof signals:** List concrete repeated signals that support the Position and format: exact lines,
   visual motifs, reactions, CTAs, settings, captions, or repeated actions. This is evidence, not a
   performance claim.
8. **Market proof:** Report only observable public indicators such as likes, comments, views when
   reliable, posting repetition, and visible profile routes. Include counts and limitations. Never turn
   engagement into sales, buyer, or demographic proof.
9. **Saturation:** Give a cross-competitor comparison of how crowded the meaning/format is. Explain the
   comparison and use `pending_batch_comparison` when the market sample is insufficient.
10. **Novelty dependence:** Explain whether the format can repeat with the same meaning or needs a new
    gimmick, setting, cast, trend, or reveal each time. Separate reusable structure from one-off novelty.
11. **Buyer compatibility:** Assess only whether the observed public positioning could plausibly support
    a paid continuation. Keep it `unknown` when no verified offer, route, buyer evidence, or owned result
    exists; never invent capability or conversion.
12. **Hypothesized ICP:** Use the full locked ICP sentence: adult market; language/cultural code; within
    audience context; core desire; relationship role; top triggers; profile continuation; paid
   continuation. Label every market/demographic element as hypothesis and state unknowns explicitly.

The positioning method's extended Position card must also be preserved when the review Sheet or a
candidate brief asks for it: Face; Broad Persona; Mental Position / remembered meaning; Category; Target
viewer; Main alternative; Core difference; Viewer value; Relationship role; Proof signals; Candidate
Strategy Clusters (Context × Core Tension); Control Format (delivery); Content depth; Funnel fit; and
`She is NOT` boundaries. The extended ICP card must preserve Adult market; Language / cultural code;
Audience context; Core desire; Relationship role; Top content triggers; Profile continuation; Paid
continuation; Evidence; Confidence; Unknowns; and Alternatives / low-intent audience. These are separate
dimensions: never fold Category into Persona, Target viewer into demographics, Strategy Cluster into
Format, or Viewer value into Core desire.

For every field, distinguish observation from inference, attach the relevant Reel URL(s) in Field
Evidence, and keep centralized interpretation links in Positioning proof signals or ICP proofs. A field
is incomplete if its definition, status, confidence, reasoning, or evidence is missing.

### Repeatable competitor-analysis order

For every competitor, execute: (1) confirm inputs, locked decisions, and missing essentials; (2)
load the positioning method and 20K-NEW live-test rules; (3) capture profile/grid evidence; (4)
select exactly 10 recent plus 5 outlier Reels and deduplicate; (5) inspect every available frame of
each selected video; (6) confirm speech versus music/laugh-only with the operator when ambiguous and
transcribe only confirmed speech; (7) complete all 12 fields with status, confidence, and full Reel
URL evidence; (8) write the complete creator row to Competitor Review before declaring the creator
done; (9) sync and read back Competitor Review, Field Evidence, and Analyzed Reels with exact-range
verification; (10) show the DRAFT row and unknowns for approval. This write/readback gate must occur
before cleanup and before moving to the next creator. Never jump from scraping directly to ICP/POS
locking. **Hard approval gate:** never approve, promote, or lock a creator, ICP candidate, or Position
candidate unless the operator has personally reviewed the complete 15-Reel sample, all 12 extracted
frames for every selected Reel, profile/grid evidence, and the audio/speech-vs-music inspection (with
Whisper transcripts where speech is present). A partial scan, a first-Reel impression, missing frames,
or missing transcript/audio check may remain `INSPECTED` or `PENDING`, but it can never be treated as
approved evidence.

### US-culture fit check (separate from adult-market proof)

For each selected Reel, score `us_fit` 0–100 from the full frames plus confirmed audio/captions:
Language gate 30, Cultural specificity 25, Non-primitive hook 20, Western amateur aesthetic 15,
Persona congruence 10, with the rubric penalties. Explicitly inspect backgrounds and props—apartments,
streets, shops/restaurants, parking lots, cars, signage, brands—alongside English scripts/captions,
music fit, and the creator's visual presentation. Wordless, globally understandable sexual content is
primitive/global-risk. Store URL-linked per-Reel scores and reasons, then a sample roll-up. This
indicates US-filter strength, not follower geography or proof of an adult US market; keep adult-market,
demographic, buyer, and offer claims separate and unknown unless independently evidenced.
In the Sheet, `Likely Demographics` is limited to this visible content-market cue: a named country
only when clearly indicated; otherwise `US-coded content — US fit X/100` or `Global/unclear — US fit
X/100`. The numeric score is mandatory—not a substitute such as `medium`—and Market proof must state
the short reason. Score each selected Reel from full frames and confirmed captions/audio using the
locked 100-point rubric: Language gate 30; cultural specificity 25; non-primitive hook 20; Western
amateur aesthetic 15; persona congruence 10. Apply rubric penalties, average the selected-Reel scores
for the creator roll-up, and retain URL-linked per-Reel scores/reasons in evidence. This rates the
strength of US-targeting signals in the content only; it never claims follower geography, nationality,
age, income, buyer identity, sales, or offer capability.

The method's input stack is profile/bio/follower/public-route evidence, profile and grid screenshots,
the locked Reel sample, every available Reel frame, on-screen captions, confirmed audio and speech
transcripts, public views/post dates/comments, and cross-competitor comparisons. Each layer stays
separate; comments are clues, and none of these layers alone proves buyer demographics, sales, or
offer capability.

---

## Competitor-media retention (locked)

Extracted frames, profile/grid screenshots, the Whisper transcript/audio audit and the explicitly selected
clear face/body model-frame asset are retained analysis inputs for later reference and re-audit. Scraped videos
are working media (owner 2026-10-20): once a creator's analysis is written, synced and read back, its videos reach
the dashboard Storage list after 14 days; the owner confirms the deletion and the dashboard plays the Instagram
embed instead. Nothing is deleted without that confirmation. If
analysis fails before sync, retain the partial package for diagnosis, mark the creator incomplete,
and do not promote it to DRAFT until coverage is repaired. Never expose credentials, cookies, or
private captures in the retained evidence.

## 0. The business

AI OnlyFans (Fanvue) — virtual model sells PPV. Traffic: IG Reels, FB content, X + Threads engagement.
Core content play: **recreating proven viral reels** with our model's identity.

---

## 1. Historical routing snapshot — do not use for current dispatch

> **CURRENT ROUTING OVERRIDE (2026-09-20):** The rules below are historical production notes, not the
> current routing authority. Use `core/production_router.py` and its recorded policy registry.
> SCAIL-2 for dancing and the carousel lane are confirmed. WAN handles cheaper 1:1 character/outfit
> copies; Seedance handles complex stories, blocking, or multiple characters. For overlapping
> capabilities, Codex recommends the engine and method per Reel, a saved queue choice wins, and the
> operator approves the exact immutable plan before any paid generation.

> **RULE 0 — ONE ENGINE PER REEL.** A single reel is generated end-to-end by ONE tool. NEVER split one reel
> across Seedance + Kling (or any mix). "We only use 1 model at a time." (operator, 2026-07-11)
> **RULE 1 — STORY / COMPLEX-SCENE REELS = SEEDANCE, ALWAYS (the PRIORITY format).** Any story-like reel —
> multi-scene, narrative, complex/changing scenes, POV "come with me" / follow-me / walk-and-talk / day-in-life,
> AND any long reel (>15s) that tells a story — is **Seedance, always**. Not Kling. (operator, 2026-07-11)
> **RULE 2 — DECIDE BY FORMAT, NOT LENGTH.** A **static talking head** (girl talking/yapping straight to camera,
> STATIC captions, stationary) is a talking head → Kling OR Seedance talking-head — but we do **NOT prioritize**
> this format. **Length is NOT a constraint and never picks the engine: Kling Motion Control does up to 30s**
> (Kling i2v/Multi-Shot video-gen ~15s/gen). Route by FORMAT only. (operator, 2026-07-11)
> **RULE 3 — WATCH BEFORE YOU RECREATE.** Before planning ANY recreation, run **`python core/watch.py <video>`** —
> Gemini watches the whole clip and returns a second-by-second shot list, the exact transcribed hook, the risky
> beats (hands / close-ups / rotations that morph), and how many FACE ANGLES the ref sheet needs. Never plan a
> recreation off a few frames. (operator, 2026-07-11)
> **RULE 4 — REF-PIC FACTORY, IN ORDER:** isolated image-API faceswap → scored image QA + identity QC →
> lock accepted face swap → if requested, separate image-API outfit request from that accepted base →
> scored image QA + identity QC → fast identity/chest comparison → **Grok breast-enhance only when chest size is clearly too small** → fast identity/chest recheck →
> **multi-angle sheet (front + left + right profile)** → lock. Never skip the side angles for a story reel; never add Grok when chest size already matches. Then Seedance keep-scene faceswap with generate_audio=true + the original audio retained. (updated by operator, 2026-09-23)

| # | Format | Engine(s) | Notes |
|---|--------|-----------|-------|
| 1 | **Talking head** (TOP format: talking head in car) | Kling Motion Control 3.0 (mostly) / AIO Motion Control / Seedance | Element flow via Hole AI legacy automation |
| 2 | **Dancing** | Kling Motion Control | Driving video = scraped dance reel |
| 3 | **Girl + captions/hook** | Kling web (non-MC) | We write prompt → Playwright types it into Kling web. ❓ TODO: real example prompt + who burns caption text on |
| 4 | **Virals / skits** | Seedance | Simple: faceswap prompts. Max control: storyboard method |
| 5 | **Carousels** (NEW feature) | GPT web or API — our choice | ❓ flow to be designed |
| 6 | **Story reel** (multi-scene / POV "come with me" / follow-me / walk-and-talk / day-in-life) | **Seedance — ALWAYS (one engine, whole reel)** | Direct-copy = keep-scene faceswap (`reference_video` = source reel → carries walk/POV-hand/camera; `reference_image` = her ref). Segment >~10s + stitch. Max control = storyboard method. NEVER Kling. |

---

## 2. Stage 0 — Reference picture factory

**Every reel needs a reference picture first.** Paths:

Before preparing or editing that picture, read
[prompts/CHARACTER_REFERENCE_ASSET_BUILDER.md](prompts/CHARACTER_REFERENCE_ASSET_BUILDER.md). Declare
each attachment's identity/body/outfit/pose/setting/first-frame role, preserve the selected Character
Core version, and run the acceptance gate. Also read
[prompts/IMAGE_ASSET_QA.md](prompts/IMAGE_ASSET_QA.md) for scoring, retries, and fresh-chat boundaries.
Exact tested prompts remain verbatim.

| Engine | Used for | Access |
|--------|----------|--------|
| **GPT image edit** | Face swap, outfit/background edit, ref pic and storyboard assets | **WaveSpeed MCP, parallel with a persistent session** |
| **Premade avatar library** | Established talking-head avatars — pick + restyle | Local files. ❓ location on disk, count, what defines one avatar |
| **Wan 2.7 Image Edit Pro** | Outfit changes / slightly-revealing outfits | WaveSpeed API |
| **Grok Image Edit** | Breast enhancement ONLY | WaveSpeed API |
| Nano Banana 2/pro | UNUSED / outdated | WaveSpeed API |

Typical top-format path: GPT-prompt a new pic **or** premade avatar → Wan 2.7 outfit swap.

### Qualification composite candidates

For newly approved branded Qualification or Stage A first frames, use three
independent WaveSpeed MCP GPT Image composite candidates instead of serial
face, outfit, background, and body edits. Preserve this reference order for
each candidate: (1) canonical identity reference, also used as the
later chest-size comparison reference, (2) the
operator-approved source Reel frame, (3) outfit reference only, and (4) a source-distinct,
person-free in-house environment plate only. Generate at 2K and the source frame's aspect ratio (9:16
for Reels), then run fast visual QA on each return covering identity and visible breast/chest-size match plus
crop, subject placement/scale, camera/pose, and face visibility against the approved source frame.
Only dimensions/aspect ratio are automatic; visual geometry needs an explicit verdict.
Select the best candidate that passes every hard check. If all three fail, one
final candidate may run from the original four references only if its exact
request and maximum charge were approved; then retire the EC on failure.
Do not repair a rejected composite through serial edit stages.

The source frame is the absolute camera-space and frame-geometry authority. Match its camera angle,
camera height, lens/perspective, horizon, headroom, aspect ratio, framing, crop boundaries,
subject-to-frame size ratio, normalized subject position, pose/hands, and visible-body cutoff. Any
zoom, reframe, crop expansion, recentering, or subject resize is a hard failure. Rebuild the approved
outfit and environment into that unchanged geometry. Persist the task id, provider URL, exact prompt
and input/output hashes, elapsed provider time, QA verdict, and operator decision; pull only the
composite folder for review.

GPT Image must not perform breast correction. If identity and visible chest
size match on the selected hard-pass candidate, accept it with no extra call.
If identity passes but chest size is clearly smaller on an otherwise passing
candidate, route that selected candidate once to WaveSpeed Grok Imagine Quality model
`x-ai/grok-imagine-image-quality/edit` with exact prompt `increase her breast size`, then repeat the
same-pass visual QA. If identity fails, return to the original composite. If clothing or crop
makes size comparison genuinely uncertain, ask the operator instead of spending. Never add a GPT
breast edit or more than one Grok correction to this fast lane.

Conditional Grok work inherits rolling batch concurrency. Up to three QA workers may review separate
completed EC folders simultaneously. The primary coordinator places each `grok_once` verdict into the
shared WaveSpeed queue as soon as it is recorded and keeps requests in flight up to the approved
provider cap; never wait for all composites and never process Grok corrections serially. Recheck each
Grok result immediately on completion. QA workers never submit paid calls or write shared state.

For four or more first frames, the primary Codex is the commander and up to three Codex subagents are
reusable workers. Every EC has independent progress: `ready -> three candidates in flight -> candidate QA ->
selected | optional final candidate | Grok in flight -> Grok re-QA -> accepted/exception`. There is no stage
barrier. Workers claim the highest-priority ready job-folder task, with re-QA and QA ahead of new
composites so completed first frames emerge as early as possible. A worker may prepare another EC while
a provider request waits. The commander alone submits paid work and owns shared ledgers/provider caps.

The historical EC09 prototype completed through Kie GPT Image 2.5 in 288.07 seconds on 2026-09-23.
The later ten-job Kie tranche had no accepted first frames, so it did not validate the projected
25-30 minute full-batch SLA. New GPT requests use WaveSpeed MCP and need new exact approvals;
historical Kie task IDs and ledgers are preserved.

### Stage 0 Identity QC gate (MANDATORY — hard stop)
Every generated reference picture MUST pass identity QC before it becomes `@image1`:
- Compare the new pic against her **identity set** (`config.assets.model_identity_set` — a
  collection of her canonical images = ground truth).
- **Two layers:** (1) face-embedding similarity score ≥ `identity_qc.match_threshold` (objective
  hard gate); (2) Codex vision sanity check (face structure/features match, no drift/deformity).
- Fail → reject + regenerate/re-prompt, loop up to `max_regen_attempts`.
- Stuck → escalate to human (don't ship an off-model pic, don't burn attempts forever).
- Applies to ALL Stage 0 paths: GPT web, Wan outfit edit, Grok enhance, premade-avatar restyle.
  (An outfit/enhance edit can still drift the face — QC after every edit, not just at creation.)
- Use `prompts/IMAGE_ASSET_QA.md` for the required 1–10 visual scorecard. Every dimension must score
  at least 8 and no hard failure may remain. New Qualification composite plans
  use three candidates and per-candidate fast QA. Outside that mode, face swap and outfit change remain separate API
  requests: retry face swaps from the original identity + target frame and retry outfits from the
  accepted face swap. Never use a rejected attempt as the next attempt's input.

---

## 3. Historical lane snapshot — do not use for current dispatch

| Lane | Access | Throughput |
|------|--------|-----------|
| Kling Motion Control 3.0 | **Web UI via browser automation** (Hole AI already automates: login recovery, element create/select, 1080p verify, generate-once guard, download recovery) | Serial queue |
| Kling 3.0 (non-MC) | **Web UI via Playwright** — write prompt into the box | Serial queue |
| GPT images / storyboards | **Image API through the configured provider** | Parallel, capped shared queue |
| AIO Motion Control | aio.fm studio (`aio-mc-3-0`) | ❓ browser or API |
| Seedance | WaveSpeed API | **Parallel** — the volume lane |
| Wan 2.7 / Grok / Nano Banana image edits | WaveSpeed API | Parallel |

**Historical design consequence:** the older browser-only Kling lanes were serial. Current
Kling 3.0 Motion Control is available through the installed CLI; use the current router,
live `who_am_i` declaration, approval gate, and shared queue rather than this snapshot.

---

## 4. Historical Kling Motion Control flow

1. Get/prepare identity reference pic (Stage 0).
2. **Elements are REUSABLE per avatar** — the Hole AI legacy automation creates/selects the avatar's element. ❓ confirm: automation selects existing element per avatar rather than creating fresh per reel
3. Driving video = the scraped reference reel. ❓ prep rules (trim/crop/length limits) not yet captured
4. Generate via Kling web (automated), 1080p, download.

❓ Voice/lip-sync: does MC carry lip movement from driving video acceptably? Where does audio come from (original reel audio / TTS / muted+captions)?

---

## 5. Seedance flows (format 4 + any recreation)

### 5a. Simple faceswap recreation — "keep scene"
Reference reel + identity pic → [prompts/seedance-faceswap-keep-scene.md](prompts/seedance-faceswap-keep-scene.md)
→ 1:1 recreation, only identity swapped.

### 5b. Faceswap + scene transplant — "replace scene"
Reference reel (motion only) + scene pic + identity pic → [prompts/seedance-faceswap-replace-scene.md](prompts/seedance-faceswap-replace-scene.md)
→ her motion, our world (bedroom reel becomes car reel).

### 5c. Storyboard method (skits / max control) — the three-model relay
1. **Gemini (eyes):** describe the reel — [prompts/gemini-describe.md](prompts/gemini-describe.md) (Variant B for edited videos; scene count = shot count).
2. **GPT (hands):** Gemini response + model ref pics → storyboard, 1 image/scene, amateur-smartphone aesthetic — [prompts/gpt-storyboard.md](prompts/gpt-storyboard.md).
3. **Seedance (renderer):** storyboard images + the modified Gemini analysis as the prompt. Operator: "I only use that prompt."

For an original concept or a complicated storyboard adaptation, use
[prompts/CREATIVE_SCENE_COMPILER.md](prompts/CREATIVE_SCENE_COMPILER.md) to turn the Strategy Cluster,
execution concept, references and audio intent into timed beats and continuity locks. For storyboard
copy, revise the Gemini JSON through the compiler but keep the final Seedance payload as the documented
header + modified Gemini JSON.

---

## 5d. Two recreation modes
- **Direct Copy** (`mode=direct_copy`, default) — video-driven 1:1 recreation (Seedance keep/replace).
  Preserves story, roles, motion, camera, timing and payoff exactly. It swaps identity and may use the
  declared model-fit outfit/background/USR package while keeping that package fixed across RVs. **Long reels auto-segment**:
  40s → ~3 clips of ~13s (config `modes.direct_copy.max_clip_seconds`=15) → faceswap each → stitch.
  Cost scales per segment (~$2.30/clip): 40s ≈ $7, 63s ≈ $11.50.
- **Creative** (`mode=creative`) — storyboard method (images-only): adopt the format, recreate
  creatively, not frame-exact. For skits / max control / new scenes.

**Seedance motion-control contract (mandatory):**
- Reference-video faceswaps use WaveSpeed's JSON API path, even when generic WaveSpeed transport is
  configured to CLI. This preserves `reference_images[]`, `reference_videos[]`, `aspect_ratio`,
  `duration`, `resolution`, and `generate_audio`.
- The downloaded clip must be validated before any paid finishing step: 9:16 dimensions and duration
  within 1.25 seconds of the requested segment. A provider-default 16:9/5s clip is rejected and never
  marked done.
- Run a dry-run estimate before submission; dry-run does not upload or generate anything.

## 6. Routing rubric (draft — to be refined)

- Exact motion IS the content (dance, transition, choreography) → **Kling MC**
- Talking head → **Kling MC / AIO MC** mostly; Seedance sometimes. ❓ the tell that flips the decision (cost? driving-video availability? quality ceiling?)
- 1:1 recreation, keep her world → **Seedance 5a**
- Keep motion, move to our set → **Seedance 5b**
- Multi-scene skit / max control → **Seedance 5c storyboard**
- Simple girl-clip + caption hook → **Kling web prompt**

---

## 7. Open questions

**RESOLVED (found in Hole AI source, 2026-07-06):**
- ✅ Seedance model paths — see §9. Faceswap prompts use `bytedance/seedance-2.0/text-to-video`
  (only model with `reference_videos`/`reference_images`); chaining uses `image-to-video-turbo`
  (`last_image` field). All WaveSpeed model slugs confirmed from `src/App.tsx`.
- ✅ Outlier signal — **platform is Instagram.** Primary signal = reel PLAYS (shown on the IG
  reels grid + reel page; must be captured on run 1 — ig-downloader pulls media, not plays).
  Robust fallback = LIKES (always visible; run outlier math on likes if plays are flaky).
  TikTok `addTikTokItem` is kept only as a code reference for the scrape shape, not the target.

**Still owed (need operator voice-dump):**
1. `XXXX` precision-slot + `DESCRIBE CONTEXT` — real filled examples for the Gemini prompts.
2. Girl+captions: real Kling prompt example + caption burning tool (CapCut? ffmpeg? IG native?).
3. Voice/talking heads: audio source + MC lip fidelity.
4. Avatar library: confirm `Desktop/AI OFM/Final Avatares` is right, count, definition of an avatar.
5. Talking-head routing tell (MC vs Seedance).
6. Carousel dream flow + current manual pain.
7. QC: reject list, retry limits, cost per attempt per engine.
8. Post-gen chain: upscale? → stitch → audio → repurposer settings → export specs per platform.

## 9. Confirmed model catalog (from Hole AI src/App.tsx)

**Seedance (video, WaveSpeed):**
- `bytedance/seedance-2.0/text-to-video` — has `reference_images/videos/audios` → **faceswap lane**
- `bytedance/seedance-2.0/image-to-video` — storyboard-panel → clip
- `bytedance/seedance-2.0/image-to-video-turbo` — has `last_image` → **anti-drift chaining**
- `bytedance/seedance-2.0-fast/image-to-video` — cheap/fast variant

**Image providers:**
- Wan 2.7 outfit/reveal: `alibaba/wan-2.7/image-edit-pro`
- Grok (breast enhance ONLY): `x-ai/grok-imagine-image-quality/edit`
- Nano Banana (unused): `google/nano-banana-pro/edit`
- GPT image edit default: `openai/gpt-image-2.5-sunburst/edit` through WaveSpeed MCP
- GPT text-to-image default: `openai/gpt-image-2.5-sunburst/text-to-image` through WaveSpeed MCP
- GPT Image WaveSpeed MCP fields: `prompt`, `images` for edit, `aspect_ratio`, `resolution=2k`, `quality=medium`, `output_format=png`
- GPT Image output ratios: 9:16 for Reel assets; 3:4 for carousel slides; 16:9 for storyboard sheets

**Gemini:** `gemini-3.1-pro-preview` · storyboard aspect `16:9`, 8 frames sampled.

---

## 8. Existing infrastructure map (what the system will reuse)

| Capability | Where it lives |
|------------|----------------|
| Gemini reel analysis (rich JSON spec) | Hole AI `main.js` → `callGeminiForSeedanceAi` |
| WaveSpeed generic prediction runner | Hole AI `main.js` → `runWaveSpeedPredictionMain` |
| Kling MC browser automation + elements | Hole AI `main.js` (legacy AI automation) |
| AIO MC | Hole AI (`aio-mc-3-0`, studio playground URL) |
| Serverless ComfyUI/Kling worker | `Hole AI/runpod-comfy-kling-worker/` |
| Content repurposer (hash-bust, EXIF strip, mirror) | Hole AI in-app |
| IG scraping | Hole AI IG Cloner / LocalScraper / gallery-dl |
| X/Threads engagement | `HoleAI-AdsPower-Extensions/` |
| Avatar/content assets | `Desktop/AI OFM/` |

#### Canonical Position / ICP separation

Keep evidence extraction, Competitor Position, and ICP/Core Desire hypothesis separate. Position
means the recurring meaning the creator presents, derived from Broad Persona / kind of girl +
Recurring Experience + Presented Relationship Role, supported by Recurring Payoff + Proof Signals.
The canonical Position cell is a plain 3–7-word mental association; do not put Core Desire or
hypothesized audience motivation in it. Store the full scene reading, follower expectation, payoff,
and named Reel proof in Positioning proof signals and evidence notes.

Infer Core Desire only after Position is established. Keep desired audience role, triggers,
continuation, alternatives, unknowns, and paid hypotheses in the ICP field. Retain a plausible
alternative explanation when relevant, such as viewers enjoying surprise comedy rather than
personally wanting to be pursued.

Broad Persona is the broad recognizable archetype/category, such as Girl-next-door / everyday girl,
College girl, Gamer, Goth / soft goth girl, Gym / fitness girl, Flight attendant, Office worker,
Domestic girl, Cosplay girl, or another evidence-supported lifestyle, occupation, hobby, or
subculture archetype. This list is illustrative, not closed. Keep the canonical Broad Persona value
category-level; place detailed recurring behaviors, settings, humor and interaction mechanics in
Position, Strategy Clusters, and Proof signals. Do not use Broad Persona as a compressed Position.

For sheet readability, the Position cell may show the short Position sentence first, followed by a
line break and a brief audience-facing recurring-experience sentence, presented relationship role,
and recurring payoff. Do not turn that audience sentence into a list of every setting; keep detailed
setting evidence in Positioning proof signals. The Position explanation must not include full Core
Desire, which remains in the ICP hypothesis.

Do not append audit language such as “inferred” to the reader-facing Position sentence. Keep
observed/inferred/unknown classification in the dedicated status and confidence columns. After
Position is written, add Core Desire only inside Hypothesized ICP and explicitly connect it to the
repeated Position mechanics and named Reel evidence. Preserve an alternative explanation when
audience value is uncertain.

The Position explanation may include one brief, clearly labeled “Audience value bridge” sentence
that points to the Hypothesized ICP. Keep the complete Core Desire hypothesis, desired role,
triggers, continuation, alternatives, and unknowns in Hypothesized ICP; never let the brief bridge
replace those components.

**Required Position-cell structure:** after the short Position sentence, include four labeled lines
without compressing them: `Recurring audience experience: ...`; `Presented relationship role: ...`;
`Recurring payoff: ...`; and `Audience value bridge: ... See Hypothesized ICP.` Keep detailed Reel
URLs in `Positioning proof signals`.

#### Refined ICP hypothesis contract

Use this complete formula: **Adult Market + Language/Cultural Code + Audience Context + Core Desire
+ Desired Relationship Role + Top 1–3 Content Triggers + Profile Continuation + Paid Continuation**,
then attach **Evidence + Confidence + Unknowns + Alternative Explanation**. The psychological
grouping key is **Core Desire + Desired Relationship Role + Paid Continuation**.

Core Desire must complete: “He wants to feel or experience ___.” Desired Relationship Role must
complete: “To satisfy that desire, he wants her to act as ___.” Keep this audience-desired role
separate from the competitor's Presented Relationship Role in Position. Audience Context is the
consumption context, not an on-screen Strategy Cluster context. Triggers are observable repeated
cues that plausibly activate the desire, not clusters. Profile Continuation states what more of her
he expects after clicking. Paid Continuation is the deeper version of the same public promise.
Do not infer buyer identity, exact geography, willingness to pay, revenue, or paid motivation from
public engagement. State the strongest plausible alternative explanation whenever motivations are
not distinguishable.
