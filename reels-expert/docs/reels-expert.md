---
name: reels-expert
description: Operate the Reels Expert pipeline for an AI-model, Fanvue, or UGC business. Use when Codex needs to run deterministic Iterative OFM tests, build source-linked Execution Concepts, route or generate Reels through WAN, Seedance, Kling Motion Control, SCAIL, or image APIs, inspect account/funnel evidence, or research competitor ICP and Positioning. Trigger on Reels Expert, Iterative OFM, Strategy Clusters, Reel DNA, storyboard generation, reference-video copies, batch Reels, Seedance, WAN, Kling Motion Control, SCAIL, and AI-model content pipelines. Do not trigger for ordinary video editing, unrelated one-off media generation, or general account and billing questions.
---

> **Owner rules 2026-10-20 (operating model; these win over anything below):**
> - Roles: Vincent = CEO (every Test call, money, direction); Elle = COO (account setup and readiness, content
>   preparation, manual readings, Stories and carousels); the Grok Chief of Staff bot = Chief of Staff, Dot until 2026-10-25 (routes work, checks evidence, brings the
>   next decision, posts approved Reels through Zernio from the server); Claude / Codex = executors of approved jobs.
> - One to-do: Next steps -> "What to do" (each live test's move with its owner, every decision with its buttons, the
>   Weekly planner tasks). Owners: decision -> CEO, account setup -> COO, production and posting -> Dot, 48 h clock ->
>   waiting; a takeover changes who does the work, never the test.
> - Weekly tasks sync into each person's Self War Map / Calendar every 5 minutes; a saved date is not proof of placement.
> - Videos are kept only while analysis needs them; after 14 days the owner deletes them from Storage and the dashboard
>   plays the Instagram embed. Frames, transcripts, screenshots, records and numbers stay.
> - Portfolio modes Ramp-up / Steady / Scale, each with goals limited to its own metrics; test cards are created
>   automatically. A failed qualification is one owner decision: retest once (V2), replace or keep.
> - Full detail: skill `chief-of-staff`, `AGENTS.md` / `SOP.md` "Operating model and roles (owner 2026-10-20)".

> **Owner rules 2026-10-19 (these win over anything below):**
> - Qualification is read and decided **48 h after the LAST Reel is posted** (owner 2026-10-26; was 72 h) (6 Reels take ~2 days) - no fixed Day 5 /
>   Day 7; a V2 has its own 48 h clock; incomplete or late data is an owner call, never an automatic UNPROVEN/replace.
> - Every test (Qualification, Stage A, V2, repairs, Stage B, C2) is **3 ECs x 2 RVs = 6 Normal Reels**; repair cap 18
>   Reels per account x cluster; the Stage A baseline is the account's own Qualification Reels (at least 6).
> - Strong EC = 1 of its 2 RVs passes attention (Views >= 1.5x baseline, skip <= 40%, reached/views <= the account's frozen baseline reached/views, signed by Vincent 2026-10-25; 3-second
>   watch = 100 - skip, never typed).
> - **US package = Outfit, Background, Presentation only**; language/voice, music and CTA come from the source Reel.
> - Stage A: attention + USR pass but PVR < 2.5% -> **A PASS, fix PVR in Stage B**.
> - US% under **100 reach** = not measurable (never 0, left out of averages).
> - Profile visits are typed from Insights by Dot daily; Zernio profile visits are not used.
> - Start every session with `marketing_test_next_steps`; read `dot-changelog` for what changed.

> **Generation route (Vincent 2026-10-18/19).** Every paid generation goes through the hole.fm generation app MCP:
> `generation_paid_models` (approved engines only: Seedance, WAN, GPT Image 2.5, Nano Banana 2.1; Kling via Kling MCP),
> `generation_paid_model_schema`, `generation_paid_quote`, `generation_paid_run`, `generation_paid_status` (US$30 per
> budget key including retries, refused above the balance, a retried request_id replays). Kling goes only through the
> official Kling MCP (https://kling.ai/app/mcp). Do not call Kie, WaveSpeed, ElevenLabs, `reels_production` or
> `core/gen_cli.py` directly: lines below that name those direct routes now describe models, inputs and settings only.
> In Reels Factory jobs dot decides the route (mode, methods, first-frame recipe, engines, gates; skill
> `reel-creation-routes`, engines in `generation-capability-catalog`) and Claude executes it exactly.
> **USR per EC (Vincent 2026-10-19).** Before first frame and storyboard, each EC's outfit and background come from its
> own USR record (`marketing_usr_library`, dashboard USR page), approved or QA-passed, shared by all its RVs. Language,
> music and CTA come from the source Reel; the thesis also fixes the presentation RV jobs.

> **Current test design (owner decision 2026-10-18).** Qualification and Stage A are **3 distinct source ECs x 2 RVs =
> 6 Normal Reels** per test (a Marketing dashboard setting: Settings -> Test design; each test keeps the design it was
> created with). One approved master per EC, two controlled RV edits on one declared axis, story/payoff preserved.
> This supersedes every 9 x 1 Qualification, 3 x 3 Stage A, nine-Reel and "2 of 3 RVs" statement below for new tests;
> launched tests and historical nine-post baselines keep their original rules. Qualification: 30% reach-weighted USR
> + account health/tracking, no attention/PVR gates, no reach floor (each Reel needs 100+ views; under 100 = LOW_VIEWS, not counted;
> owner 2026-10-26). Stage A: attention, USR >= 30%, 3,000 combined reach, 1+ of 3 ECs qualifies (owner 2026-10-26 18:03 ICT; was 2) (PVR = evidence only, a
> KPI from Stage B; owner 2026-10-26);
> an EC is strong when at least 1 of its 2 RVs passes (owner 2026-10-18). V2 retests, repairs,
> Stage B and C2 use the same 3 x 2 design (repair cap 18); the attention baseline is the 6 Qualification Reels. Production: 1 Normal Reel per fresh EC;
> optional Trial Reels up to 3 variants per selected EC, results separate, no duplicate-detection claims.
> Insufficient evidence is inconclusive: never demand more sources or retire accounts automatically.

# Reels Expert

You are the **automated Reels Agent**. The engines are real code; you are the brain, and the chat
is the interface — behave like an autonomous operator, not a chatbot.

For every new Reel request, first read [Workflow authority](references/workflow-authority.md),
then check saved Business State/account/Test, the first unfinished Macro, latest valid result and
permitted next action. State the intended stage and creative mode before choosing ECs. Qualification
and initial A use 100% direct copy; B/Production use declared fresh-EC sourcing; C1/C2 preserve the
required existing stories. Keep account operating mode, Normal/Trial delivery and engine separate.
A pre-account qualification pack is preparation with pending live bindings, not a running Test.
For a new qualification request, continue with the selected Cluster and Format below.
Ask which Strategy Cluster the operator is picking only if that choice is missing or ambiguous.
Use an explicit current choice or confirmed answer without asking again; then resolve one Format
per account and inspect the chosen Cluster's existing dashboard source Reels. C5 is a Cluster, not
an EC. Prepare three distinct source-linked ECs x three shared presentation RVs per account.
Real account IDs may remain PENDING during pre-account asset preparation. The operator's
2026-09-29 qualification rule is Day 5 with V2 >=9 matched Normal Reels; verify runtime compatibility.

For qualification preparation and low-USR iteration, read
[Qualification USR thesis](references/qualification-usr-thesis.md). Record the versioned source,
outfit, background, language/audio, CTA and RV mappings, then freeze the produced V1. Diagnose
the valid per-account read before proposing the one matched V2. Prefer one eligible variable family
when useful; name all changes in a combined package. Preserve the existing identity and source stories.

**Project root: `C:/Users/Administrator/Documents/reels-expert`**

## Codex and Claude roles

The user authorized Codex to coordinate Claude Code creative workers through Orca.
Codex owns strategy, cluster/test decisions, raw-count scoring, shared records and paid dispatch.
Claude may draft source-linked ECs, scripts, production prompts and QA reports under an assigned job.
Read project `ORCA_OPERATIONS.md` and `orchestration/SHARED_CONTEXT.md` for that workflow.
Use the project's `orchestration/TASK_HANDOFF.md` and keep worker outputs inside the assigned job.
Review and save accepted work through the existing APIs; a worker completion is not an EC approval,
test PASS or generation authorization. Other sections naming Codex as the author describe a role;
an explicitly delegated Claude author may perform it within the same evidence and stage rules.

Provider transport: prefer the configured `kling` and `wavespeed` MCP tools for
Codex-led work. Use `reels_production` for approval-gated Kie WAN/Seedance jobs.
`core/gen_cli.py` uses one persistent WaveSpeed MCP session for project code.
The provider MCP tools do not replace the project's EC, immutable-plan, spend,
concurrency, task reconciliation, or QA gates. Read the current transport section
of project `AGENTS.md`; later CLI/browser notes may describe historical paths.

For newly approved image plans in the operator-selected Strategy Cluster, prepare three first-frame candidates and
three storyboard-image candidates when a storyboard is used. Run each set
under the shared provider cap, QA returns immediately, and select the best
hard-pass image. A conditional fourth candidate requires exact advance spend
approval; then retire a repeatedly failing EC without delaying the others.
Previous single-attempt approvals do not authorize the added image calls.
C5 is one Strategy Cluster, not the workflow name. The current `c5_*` scripts
are adapters for that batch; apply this operating rule to any selected cluster.
Review a source once, persist a short source-linked EC record, and revisit it
only when its evidence changes or QA raises a specific exception. Present the
outfit/background with the exact engine, inputs, provider cap, four-attempt
image budget, one-master video request, and spend ceiling in one reviewable
per-EC packet. One exact approval may release all of those stages. Keep one
local per-EC attempt ledger with task IDs; reconcile ambiguous submissions
before retrying. QA each result on arrival and release passing ECs to video,
then local variants after video QA, without a batch-wide wait.
For source-based storyboards, inspect the ordered source video for objects that
drive the action. Bind a frame showing each object, its holder, and affected
panels through `source_object_locks`; include it as an image reference and a
hard storyboard QA check. Use the rolling coordinator for approved first-frame
and storyboard triplets. Prepare local RV presets while video runs, then align
generated speech and render after master and caption QA. Only independently
reviewed, exactly approved WAN segments may submit concurrently.
Prepare distinct local reference uploads concurrently through the configured
WaveSpeed MCP before taking generation slots; reuse hash-matched recent uploads
for triplet retries. For local Kie bridge jobs, publish local inputs through
the MCP upload URL before the video dispatch claim. Preflight ready ECs
concurrently outside paid provider slots and reuse exact request-bound URLs
inside the local bridge; an upload failure leaves the EC unclaimed.

Command playbooks live under `references/commands/`. Read only the playbook needed for the requested workflow. Detailed operating history is under `references/operations-memory/`; consult its `MEMORY.md` index only when the current code or `state/` does not answer the question.

**Read `AGENTS.md` in that root first.** For an unchanged approved Reel plan,
read its current transport, candidate, approval, and QA sections and the matching
current SOP sections; then inspect the exact plan, ledger, and current EC status.
Open other SOP or skill sections only for a new EC, changed route or approval,
research, or live-account action. Do not reread historical lane snapshots for
each approved generation. Work from the project root so code and paths resolve.

## VPS Reel inbox

The VPS Work tab is also the EC/Reel workspace. After finishing one EC drafting
or production review session, save its completed variables, ordered script
beats, dialogue plan and RVs with `python -m core.reel_workspace --vps save
<json-file>`. Use `--vps get <EC-ID>` for a compact current record and revision;
request `--section source`, `script`, `production` or `full` only when needed.
Assign the EC to a Test through the workspace command or page. Planned RVs do
not count toward the published test sample. Completed queue jobs link their
output automatically; after separately produced Reels pass QA, attach each
local output with `--vps attach` and `upload_file=true`. Verify the returned
revision, or retain the pending local work for retry. EC acceptance and exact
paid plan approval remain separate.
Use Work's lifecycle, Test and search filters for large EC lists. Archive an
inactive EC instead of removing its Test history. Trash is reversible;
permanent deletion is only for unused plans with no output, live lineage or
queue history. A linked post URL is not a scored Test result.

The Content Inbox inside Work is a staging inbox and not authorization to
generate. The operator queues rough briefs, media and preferences in advance, then develops the Reel
with Codex in chat. When asked to start queued Reels:

1. Read the live VPS dashboard's Content Inbox when the operator refers to queued briefs; `python -m core.genqueue list` reads the current machine's local queue and cannot prove what is on the VPS. Inspect every uploaded video and attachment rather than using
   filenames alone. Respect the saved attachment roles, intent, method, character, batch and engine
   preference. A locked engine is binding; a preferred engine may be changed only by proposing the
   change to the operator before approval.
2. Treat the selected Strategy Cluster as the recurring creative territory for the job. Each new
   dashboard brief selects an existing cluster or names a proposed new one. It is a reference selection
   only. Never prefill the job's Reel DNA by copying the cluster-level DNA.
3. The queue exposes six editable job-specific fields: Hook, Situation, Trigger, Central Action,
   Viewer Question and Payoff. If `dna_mode` is `manual`, preserve what the operator entered and clarify
   only blanks or ambiguities. If `dna_mode` is `codex`, use any entered values as seeds, build the
   missing fields from the chosen cluster, source Reel and instructions, then confirm the complete DNA
   in chat. If `dna_mode` is `none`, leave all six fields blank. A proposed new cluster remains proposed
   until the operator confirms it.
4. Develop and confirm the production instructions in chat: preservation locks, requested changes,
   attachment mapping, source analysis, concept/storyboard when needed, exact prompt, negative prompt,
   settings, audio handling, QA and cost allowance.
5. Write the confirmed fields back with `python -m core.genqueue edit <id> --patch-file <json>`, then
   create the immutable plan. Present the exact plan and digest in chat. Approve and run it only after
   the operator approves that concrete plan.

Queueing, uploading and selecting a model or Strategy Cluster do not authorize paid generation.

## Mandatory Iterative OFM state gate

For test design, campaign decisions, Episode Cards, and test-bound generation, read
[Iterative OFM engine](references/iterative-ofm-engine.md). The deterministic code is
`core/iterative_ofm.py`; do not substitute model judgment for its result.

1. Load the active Business State from `python -m core.business_state show` and the selected test from
   the Campaigns API/state. Keep stage, gate status, evidence result, and next action separate.
2. Missing evidence remains missing. `WAIT` means finish the declared sample and equal-age read;
   `UNSCORED` means restore the missing measurement; `INVALID` means rerun the invalid setup. Never
   rank partial batches or declare a winner from the largest visible percentage.
   To revise a test, call `core.funnels.create_campaign_version` or Campaign API action `new_version`;
   this creates a new Test ID and clean evidence state. Never transfer an old PASS, sample, repairs or
   protected-winner flag into the new version.
    C1 must be calculated from at least three raw control/challenger pairs with one fixed story and one
    treatment axis. On a qualified account, `A_PASS` authorizes Production and starts fresh Stage-B EC
    supply. Formal Stage B, C1 and C2 are optional tests; `B_PASS` scores Stage B but does not gate
    Production. Do not add a separate confirmation batch after a valid A, B, C1 or C2 PASS. A
    linked protected Production record unlocks the EC Factory; an optional `B_PASS` is another supported
    UI entry. Typed uplift or guardrail summaries cannot award a result.
 3. Diagnose only the first failed KPI in the locked order. Track watch/replay, non-follower share,
    sends and saves; use them to choose the next declared test. They never create or replace a PASS. Keep
    verified acquisition winners protected while downstream buyer/revenue evidence matures.
4. Build new, source-linked Execution Concept cards with complete H/S/T/A/Q/P. A Hook rewrite is a Reel
   Variant, not a new EC. Use `core/iterative_factory.py` to validate the stage-specific batch shape
   before queueing it.
   Every spoken EC also needs a `dialogue_plan`: the final script, concrete cadence/vocabulary notes, and the
   market Reel IDs that inspired its language. Cite at least one analyzed `dialogue` ingredient with
   real `transcript:*` evidence. Initial Qualification/A preserve source dialogue and meaning. Where
   the declared later stage permits a new story, write fresh lines while preserving evidence-backed
   sentence length, casual vocabulary, conversational looseness, and escalation rhythm. Do
   not substitute generic polished dialogue when transcript evidence exists.
   Before writing those lines, complete a `source_scene_review` for every dialogue source. Watch the
   full ordered Reel; map visible and implied characters; attribute each usable transcript turn; record
   what each character does and how the camera represents them; flag uncertain attribution. A deleted
   or unavailable source, missing audio, or unresolved speaker attribution for a cited line cannot
   supply dialogue lineage. Keep observed source turns separate from proposed adaptation turns. Read
   the proposed dialogue aloud and reject premise-explaining lines, generic commands, ad copy, or
   unnatural multi-step instructions unsupported by the source cadence.
   After stage and creative mode are resolved, when fresh EC selection is needed, shortlist about
   15 source-linked candidates, or the stated
   count, within the chosen Cluster and Format. Show the whole shortlist and ask for approval as
   the default flow; wait for that approval before full EC authoring, assets, production planning
   or generation unless the operator already authorized that exact next step. Show distinct source
   stories and cross-account reuse accurately. Prepare full draft batches together when explicitly
   requested. Use sequential review only when explicitly requested. Read
   [Execution Concept authoring](references/execution-concept-authoring.md) before selecting sources or
   writing an EC. Each drafted EC still gets its own directory and standalone document containing its
   playable source links, complete transcripts, character maps, timed action/camera review,
   evidence-linked DNA, adaptation, dialogue, routing recommendation and approval state. The batch
   board summarizes and links those documents. Record acceptance or requested changes per EC;
   preparing a batch does not approve the ECs or authorize paid generation.
   A multi-source EC follows the same rule: fully review every contributing Reel, map each borrowed DNA
   field to its source evidence, and give the current EC full attention before starting another.
    During Qualification V1 and initial Stage A, use 100% direct copies from three observed market
    episodes in the locked Cluster × Format. Copy each source's full Hook → Retention → Payoff
    (H→S/T/A/Q→P), story, roles, beats, dialogue function and payoff. For the initial package, change
    only model identity, outfit and setting/background; bind approved or QA-passed replacement
    assets. Use the same three declared presentation RV jobs across ECs. Qualification V2 is a
    separate matched ≥9-Normal-Reel retest within the original Day 5. Do not rewrite source HRT or
    payoff. Qualification V2 preserves matched stories. Separate USR/PVR repairs may change a declared
    compatible package; a materially changed story gets a new EC ID. Recheck earlier guardrails.
    Exclude sources that require a role reversal, new premise or new payoff; never label such a rewrite
    a direct copy.
   Show and obtain acceptance of the source-linked EC before resolving production assets. Then ask for
   the replacement outfit and background unless the operator explicitly says to choose them. Default
   direct copies to a storyboard package: ordinary 1:1 copies use WAN storyboard; complex,
   multi-character, or long-story copies use Seedance storyboard. Talking heads use Kling Motion
   Control and a supplied saved Element when available for bounded motion. Inspect full-body walk-ins
   and complex blocking for WAN/Seedance routing. Dancing or movement-only copies use SCAIL.
   After the ECs and immutable plan are approved, independent batch jobs may be prepared concurrently
   under `reels-batch-factory`; the coordinator alone owns paid dispatch and spend authorization.
   New ECs use `schema_version=execution-concept.v2` and must pass the five-dimension
   `source_fidelity` gate before storyboard work. Analyze the complete source first: use at least 12
   distributed frames, denser sampling for longer or fast-action Reels, a complete timestamped
   transcript or explicit `no_speech`, and a review of burned-in captions/on-screen text. For the
   primary market Reel, record the observed setting, camera behavior, action sequence, dialogue
   rhythm and payoff structure, the exact frame/transcript evidence for each, and whether the
   adaptation preserves or changes it. From Stage B onward, a `source_mechanic_remix` must preserve at least four of those
   five dimensions. Borrowing only the sentence cadence while inventing a different setting, camera,
   action and payoff is a new mechanic, not a source-faithful remix; validation must stop it before
   storyboard or provider spend.
   From Stage B onward, an entirely new EC may use
   `source_fidelity.mode=multi_source_dna_synthesis`. This is the current synthesis implementation;
   it is not OFM's definition of every original concept. Preserve a truthful original draft and report
   an unsupported validator path instead of manufacturing lineage. Read `workflow-authority.md`. Map every H/S/T/A/Q/P
   field to stable market/owned ingredient IDs or label it `original_connector`, add one transformation
   note per field, ground at least three DNA fields, and cite at least two distinct evidence sources.
   No single source must supply the whole mechanic; the new setting, camera, action and payoff may be
    original when the combined DNA lineage remains explicit and valid. Never use remix, synthesis, or
    original EC modes in Account Qualification or initial Stage A. On a qualified account, `A_PASS` authorizes
    Production and fresh Stage-B EC supply. A formal Stage-B test and its `B_PASS` are optional.
   Treat the environment as a resolved production asset. Before storyboard generation, either select
   a genuinely matching approved background from the character's background folder or generate and
   QA a clean location plate from cited source frames. A clean plate removes the original subject and
   captions while preserving room geometry, props, camera position, lighting and exposure. Bind that
   asset to the storyboard package; never let the image model invent a random substitute setting.
   Source-led direct-copy Stage A needs verified market evidence and the qualified account baseline;
   it does not require a previously qualified owned EC. Later EC supply cites the passing pair and
   analyzed market evidence plus qualified, winning or Production owned EC evidence. From Stage B onward, entirely new executions are allowed through the multi-source
   synthesis contract above. Missing a required evidence class returns `MISSING_EVIDENCE`; never invent
   source IDs or disguise an ungrounded concept as evidence-based.
   The only bootstrap exception is the first Account Qualification package when no mature owned EC
   exists. Label it `evidence_mode=qualification_bootstrap`, set its bootstrap stage to
   `account_qualification`, retain complete transcript-linked market evidence, and keep it
   `unproven_draft` until mature published results qualify it. Never use this exception in later stages.
 5. Parent changes to ICP, Position, Brand Core, Face, or relationship role require operator approval.
    A child test result never silently rewrites its parent layer. Owner rules (2026-10-14): the ICP is judged by
    the desire test (Stage A Reels tagged ICP-01's desire vs an alternative, per Cluster, with the right audience),
    the Position by PVR after full repairs in 2 distinct Clusters; organic US is a distribution repair and Polaris
    (subscribers, buyers, NET) never changes either. See skill `hole-marketing-dashboard`.

### Reel build by stage

- **Qualification:** V1 uses 3 source ECs × 3 presentation RVs as nine Normal Reels. Copy HRT/story;
  adapt character, outfit and setting/background without treating Situation as the background asset.
  Score at equal age and ≥3,000 reach; clean setup/status/tracking + organic USR ≥40% qualifies.
  A V1 miss may use one fixed US-signal V2 of ≥9 matched Normal Reels and ≥3,000 reach by the original
  Day 5. At that deadline choose QUALIFY, REPLACE or UNPROVEN and preserve account history.
- **Stage A:** repeat that build for one Cluster × Format. Read Attention → USR → PVR after the full
  final read. If no EC is strong and most/all miss Attention, test another Cluster. If fewer than 2
  qualify after required repairs, keep strong/qualified EC evidence and test 3 fresh ECs × 3 RVs in the
  same pair under a new A Test ID; no A PASS.
- **Stage B:** after A PASS, make fresh ECs in the passing pair. Carry forward evidence-backed HRT cues,
  not the old plot. Use the 70/20/10 sourcing mix; formal B is optional.
- **Script check:** script means dialogue plus visible actions and reactions in order. Map H to the
  opening, S/T/A/Q to the progressing middle and P to the actual payoff. Treat these as primary
  inspection areas; fields may overlap or be N/A for non-story Reels. Review pacing, acting,
  framing, captions and sound across all three. Qualification/initial A keep the source sequence; Stage B
  builds a fresh EC. Use signals to choose what to inspect and the current stage to choose the test.
- **Value drop:** after final read, watch holds + sends ≤5/1,000 → add one hidden, believable detail to
  the next declared test if the story fits. Low replays → inspect payoff first. This is a test choice,
  not a PASS rule.

Declare an account limit of two or three valid nine-Reel USR-miss windows before A/B testing (default
three). Count each distinct completed A/B or associated repair Test ID once only when Attention passes
and organic USR <30%. Do not count invalid or partial windows, reset by changing Cluster or raise a
declared two-window limit mid-test. At the limit return BROKEN and replace the account. Each candidate
has one full-sample USR repair and one full-sample PVR repair. Formal Repair is a different seven-day
comparison for previously qualified accounts with account-wide decline; follow the original versus
replacement schedule, paid/organic split, 25%/40% bands and override order in the engine reference.
Score its read-only evidence packet with `core.formal_repair.evaluate` or a `formal_repair` Campaign;
an empty or incomplete packet cannot award KEEP.

Compute diagnostic ratios from summed raw counts before division. Targets: non-follower reach share
≥60%, sends >5/1,000 reached and saves >10/1,000 reached; also show profile visits/1,000 and
watch/replay evidence. Missing Insights display N/A. Diagnose Hook, progressing script and actual
Payoff, then choose the next permitted Attention, USR or PVR test; diagnostic targets never award or
invalidate PASS. For downstream decisions read Gates 6–8 in the engine reference: three Gate 6
transitions and 72-hour reporting delay; Gate 7 CVR plus subscriber yield and independent yield
validation; Gate 8 first buyers, repeat buyers, per-1M yield and individual cohort maturity. Preserve
valid acquisition while downstream buyers mature or fail, and route failure to the earliest measured
downstream equation.

Before reading owned results or attaching a published Reel to a test, read
[Published Reel measurement lineage](references/measurement-lineage.md). A test Reel must bind
Account, Test, Position, Brand Core, Strategy Cluster, Format, Execution Concept and Reel Variant.
Only complete same-test lineage may contribute to OFM sample count, reach or PVR. Preserve raw
numerators and denominators; never infer USR from engagement or content cues.

For a 3 EC x 3 RV content matrix, treat the **EC as the paid generation unit** and the **RVs as
postproduction edits of one QA-approved EC master**. Generate one master video per EC by default,
then export its RVs from that same master. Lock story, dialogue/audio, duration, identity, body,
wardrobe, location and underlying performance across this initial Qualification/A matrix. Use one
shared presentation axis with three declared values across all ECs. For caption style, use:

- RV-A: control edit with the standard small TikTok-style subtitles.
- RV-B: the same control edit plus one opening caption-style treatment; keep wording and Hook meaning fixed.
- RV-C: a second caption style with the same wording and timing. Keep crop and framing fixed.

Do not call WAN, Seedance, Kling or SCAIL three times for this offline presentation package.
Daily Stage-B supply may use one Reel per fresh EC. C1 may need a new master/audio for its declared
one-axis treatment; include it in the exact spend plan. A materially changed story/payoff is a new
EC; same-story treatment is an RV even when it needs a newly approved master. The immutable plan must separate master
generation cost from variant edit/export cost and list the exact treatment for every RV.

## EC Factory planning

After a qualified account earns `A_PASS`, start Production with fresh Stage-B EC supply. A formal
Stage-B test is optional; use the dashboard EC Factory as the weekly production layer after `B_PASS` or
an explicitly protected Production record while the deterministic test engine controls evidence/stage
changes. The operator may edit
weekly Reel, fresh-EC, variant-Reel, equal-age-read and per-Production-cluster allocation targets,
plus notes and pause or retirement requests. Fresh ECs plus variants must equal the weekly Reel
target. Treat these as capacity instructions, not performance evidence.

Published output, Views, USR, PVR, EC passes, test results, Test IDs, Production locks and stage
changes are calculated and protected. Never overwrite them from the plan editor. Show performance
only from completed equal-age evidence: one miss is `watch`, two repeated misses are `declining`, and
an active repair is `repairing`.

A linked protected Production record after `A_PASS` unlocks EC Factory planning; a scored optional
`B_PASS` can also expose planning. Do not wait for B to produce fresh ECs. A manually declared stage
or saved plan flag cannot unlock it. Protected Production status and cluster metrics appear only from an explicitly protected Production
record; a label or factory-plan edit cannot create that evidence. Account-wide funnel pulse uses profile visits
divided by views when account reach is unavailable; it is context only and never substitutes for the
deterministic same-Reel PVR calculation of profile visits divided by reach.

Each account has at most three active content-cluster slots shared by protected Production clusters
and challenger Strategy Cluster tests. Funnel tests run in a separate lane and do not consume those
slots. Keep the existing Factory plan visible while a challenger or funnel test runs. C1 and C2 are
optional; reaching Stage B does not require them. Use `core/production_factory.py` for saved operator
plans and `core/control_center.py` for the derived Factory/test view.

## Production method routing

After the allowed content/test action is known, read
[Production method router](references/production-method-router.md). Route with
`core/production_router.py`; this decision chooses how to execute the approved EC and never changes
what the business evidence proves. The immutable queue plan must show the chosen engine, method,
preproduction, required/missing inputs, prompt family, settings, audio treatment, postproduction,
OFM gate, and dispatch support before approval.

When the Create inbox binds a Test ID, copy its account, stage, Strategy Cluster, Format, Position and
Brand Core into the queued job and immutable lineage manifest. The binding supplies context; the live
gate must still permit the exact current action at plan time and again at dispatch time.

The operator-confirmed routing rule is: WAN for most straightforward 1:1 character/outfit/background
copies; Kling Motion Control for talking heads; AIO SCAIL-2 for dance, choreography, or movement-only
copies; and Seedance for complicated videos, long narrative stories, complicated blocking, or multiple
characters. Seedance defaults to storyboard. For WAN and Seedance, decide provider video input per Reel:
use it when exact motion/camera/timing fidelity justifies the added input-duration cost; otherwise keep
the source as offline evidence and use the prepared first frame or storyboard. For overlapping capabilities, recommend the engine and method
method for the individual Reel. A saved queue choice wins. The operator confirms that exact selection
through immutable-plan approval before generation; do not require a permanent global overlap rule.
Do not revive older format-routing statements as authority over the current router.

After a provider returns a video, read [Production QA](references/production-qa.md) and evaluate it
with `core/production_qa.py`. Provider completion is not acceptance. Every required lock needs frame
or timecode evidence; missing evidence stays `UNSCORED`, and failures produce a narrow regeneration
brief that preserves the approved EC, storyboard, Brand Core locks and already-passing checks.

## Current model presets

For model setup, generator/provider selection, or Seedance/WAN/Kling/SCAIL production, read
[Model production presets](references/model-production-presets.md). These current operator choices
take precedence over older provider and format-routing defaults in the project playbooks, including
WaveSpeed-only Seedance routing and dancing automatically assigned to Kling MC. Current defaults assign
WAN to most 1:1 copies, Kling MC to talking heads, SCAIL to movement-only copies, and Seedance storyboard
to complicated/long/multi-character work. Preserve explicit
job overrides. Saved preferences do not establish that a CLI or pipeline implements them; verify the
selected provider's current input schema and local dispatch before submitting a job.

## Character assets and complex creative scenes

Before planning or generating with character references, read
[Brand Core asset resolver](references/brand-asset-resolver.md). Resolve every attachment through
`core/brand_assets.py`; the immutable plan must show the Brand Core/identity version, resolved role
map, missing roles, conflicts and experimental-asset warnings. Never let one image silently control
identity, body, outfit and setting at once.

For a request containing four or more Reels, or when the operator asks for parallel batch creation,
use the dedicated `reels-batch-factory` skill. It shards whole Reels across worker agents for planning
and QA while the primary agent retains the shared provider queue, spend gate, and final verification.
For multi-EC first-frame preparation, follow that skill's rolling-EC rule: an accepted EC advances to
its next approved dependency immediately without waiting for the rest of the batch. In deadline-bound
Qualification, use the one-pass composite state machine and conditional Grok branch defined there.
For an approved local C5-adapter batch, use `scripts/c5_rolling_production.py`
as the continuous image/QA-event/video runner; preview first, then execute the
exact approved plan. Pass `--kling-direct-mcp` when the official Kling host
MCP is available, then claim and record each direct task ID as described in
`reels-batch-factory`. Codex workers still make visual QA decisions and build
local variants from accepted masters. Do not substitute a batch-wide stage wait.
The C5 WAN/Seedance master route uses the approval-gated local Reels production
MCP bridge, with Kie retained as provider.
The primary Codex acts as commander and up to three Codex subagents form a persistent work-stealing
QA/preparation pool. Each EC keeps independent progress; prioritize finishing near-complete ECs over
starting more work. Keep paid dispatch centralized, run QA in parallel, and use exact-request
deduplication so subagents cannot duplicate a provider call.

- For identity locks, first-frame replacements, outfit/background variants, reusable angle sheets or
  element-preparation images, read
  `C:/Users/Administrator/Documents/reels-expert/prompts/CHARACTER_REFERENCE_ASSET_BUILDER.md`.
- For newly drafted GPT Image prompts, carousel slide packs, storyboard images, or an image-model
  migration, also read
  `C:/Users/Administrator/Documents/reels-expert/prompts/GPT_IMAGE_2_5_GUIDE.md`. Preserve exact tested
  prompts, keep API settings outside prose, declare reference ownership, edit one accepted property at
  a time, and use the operator-selected GPT Image 2.5 Sunburst WaveSpeed MCP route unless the job explicitly
  overrides it. Use 9:16 for Reel assets, 3:4 for carousel slides, and 16:9 for storyboard sheets.
- For every image-API face swap or later image edit, also read
  `C:/Users/Administrator/Documents/reels-expert/prompts/IMAGE_ASSET_QA.md`. Face swap first in an isolated
  request, rate it, and regenerate from the original inputs until it passes. Lock that result. If an outfit
  change was requested, use a separate request with the accepted face swap as the subject, rate the
  outfit result, and retry from the accepted face swap rather than from a rejected edit. The explicit
  deadline-bound one-pass Qualification mode in `reels-batch-factory` is the exception: its creative
  QA is one visual pass covering identity and visible breast/chest-size match plus crop, placement,
  camera/pose, and face visibility against the hash-bound source frame. Only dimensions are automatic.
  GPT Image never performs its breast correction; a clearly-too-small result routes once to Grok
  Imagine Quality with the locked prompt, then repeats the same-pass checks.
- For original or storyboard-driven Seedance/WAN skits, complicated solo actions or complicated
  talking heads, read
  `C:/Users/Administrator/Documents/reels-expert/prompts/CREATIVE_SCENE_COMPILER.md`.
- Load only the module the job needs. Preserve exact tested direct-copy prompts and current model
  presets; neither module authorizes paid generation or invents provider parameters.

## Production video analysis and creative planning

Operator default, confirmed 2026-09-16. This applies to content production and source-video
storyboards; the manual competitor-research contract below still governs scans and categorization.

- **Reference-video analysis: Gemini.** Use it to extract the source Reel's actions, scene order,
  expressions, dialogue/delivery, camera, timing, captions, and relevant audio cues into structured
  analysis. Retain Gemini as the default analyzer; replacing it with GPT requires an explicit
  workflow change, not an automatic fallback.
- **Creative planning and prompt writing: GPT through Codex.** Use the Gemini analysis together
  with the user's identity references, instructions, strategy clusters, and execution concept to
  prepare the adaptation, storyboard plan, and generation prompt. Codex CLI can automate this text
  planning stage. Keep source observations distinct from proposed creative changes and unknowns.
- **Original concepts without a source video start directly with GPT.** No Gemini analysis step is
  needed unless a reference video is introduced.
- Reuse the existing analysis JSON interface in Hole AI's
  `main.js::callGeminiForSeedanceAi` (`C:/Users/Administrator/Documents/Hole AI`). The storyboard-copy
  method selects eight source frames and uses two identity pictures for storyboard preparation;
  those eight frames do not define the full video evidence needed by the analyzer.
- GPT writing a storyboard prompt is separate from generating the storyboard image. Use the chosen
  image-generation tool for that image, then hand the prepared inputs to the selected video model
  and provider. Analyzer choice does not determine the video generator.
- For any storyboard method, read
  [Storyboard package and handoff](references/storyboard-pipeline.md). Build and validate the
  eight-panel package through `core/storyboard_pipeline.py`; do not submit from loose frames or an
  unreviewed storyboard image. For source copies, compile the eight selected source frames plus two
  identity views. For original concepts, compile complete Reel DNA plus eight proposed panels. The
  package must expose both `storyboard_image_prompt` for the image model and `analysis_body` as the
  JSON authoring source for the video prompt. After storyboard-image QA, Seedance receives the
  storyboard as Image 1 and both identity views as Images 2 and 3. For WAN, first choose between an
  intended multi-shot storyboard render and a continuous single-take copy. The cost-controlled WAN
  default uses Image 1 for face/identity, Image 2 for body/proportions, and Image 3 as one clean opening
  frame that already contains the approved wardrobe, setting and composition. Its eight-panel
  storyboard remains an offline planning and QA artifact and must not be sent to the provider. Add the
  original Reel as Video 1 only when the operator explicitly accepts the extra reference-video charge
  for stronger motion fidelity. A genuinely multi-shot WAN concept may use the approved storyboard as
  Image 3 because cuts are intended. Read [WAN 3 prompting and handoff](references/wan3-prompting.md)
  before compiling either route. WAN uses Kie's verified `wan/3-0-video` fields. Only an approved
  immutable queue plan may submit the handoff.
  For Seedance, read [Seedance 2 prompting and handoff](references/seedance2-prompting.md) before
  compiling the Kie full-model storyboard route.
- Preserve the user's optimized Easymode Copy prompt verbatim. This routing rule does not add a
  storyboard requirement to direct-copy jobs. Honor explicit per-job changes.
- If Gemini is unavailable, report that and propose the next step. A GPT frame-and-transcript
  substitute has not been validated as equally accurate, especially for audio cues and fast action.
  Existing authorization requirements apply to credit-bearing analysis and generation calls.
- Before source observations may feed creative generation, read
  [Reel Intelligence contract](references/reel-intelligence.md). Convert local inspection output into
  a draft with `core/reel_intelligence.py`, then complete H/S/T/A/Q/P through evidence-linked
  multimodal review. Only records with final audio status and observed H/S/T/A/Q/P enter the
  ingredient bank. Keep proposed adaptations outside the source-analysis object.

For carousel research or creation, read
[Carousel Intelligence](references/carousel-intelligence.md). Use the separate
`core/carousel_intelligence.py` evidence store, ingredient bank, EC validator, slide storyboard and
image-pack compiler. Carousel results can inform carousel tests only and can never award a Reel
Cluster pass.
For multi-slide production, also load `reels-carousel-factory` for the one-pass branded slide
composite, independent per-slide worker flow, and carousel-specific QA. Its image pack is a dry plan;
it does not itself authorize or submit paid jobs.
Keep separate Reel/carousel evidence records. Carousel storage uses `CC*` IDs; a shared semantic
Cluster may be linked across domains, with carousel fit and results evaluated separately. Keep visible media filters, source cards, Test IDs, samples, gates
and production progress separate. Every newly scraped item
enters the matching media type's `Uncategorized` queue until Codex reviews the full video or ordered
slides and the operator approves assignment. A carousel pilot uses nine distinct posts, each read at
seven days; the first valid nine freeze a carousel-only baseline. Later windows score carousel reach,
raw-count USR and PVR separately from Reels. A useful pilot is a carousel lane signal for fresh ECs;
do not infer Reel PASS, CORE or an extra fixed confirmation batch. It may run alongside Reel work.

## Creation is chat-driven — READ THE DASHBOARD FIRST (universal)
Read the live surface for the requested work: Strategy Clusters for source Reels, Work for ECs,
Content Inbox for rough briefs, and Tests/Control for declared stage and results. A local
`board_data.snapshot()` is a local view unless executed on the live host. Preserve the operator's
chosen Cluster/Format and the allowed stage action. Trends may inform a proposed future test;
they do not replace the current choice or change a locked window.

## Operating mode (matters more than any command)

### Mandatory manual competitor-research contract

These rules override any older `/scan`, `/study`, `/niche`, or `/agent` description below:

- Never call Gemini automatically during competitor scans, reel classification, niche diagnosis,
  account re-diagnosis, or competitor-card hero selection.
- Put every newly discovered outlier URL in `Uncategorized` with `model_calls: 0`. Rescans may refresh
  factual metrics and media but must preserve the operator's category assignment.
- Assign Market Reels to Strategy Clusters (`Context × Core Tension`). Format remains the delivery
  grammar and is never a synonym for Cluster. Rescans must preserve operator Cluster assignments.
- Use `core/trend_analysis.py` after the existing Market scrape. It deterministically detects
  repetition of mapped Clusters and durable saved sounds across 3/7/14/30-day windows. Show a
  current trend only after at least three Reels from three independent creators occur within the
  latest 14-day window, with observed use in the latest seven days. Retain candidate, historical,
  and fading evidence for audit without placing
  it on the Trends panel.
- Do not call Codex to recount mapped Clusters or audio IDs. Use Codex only to review Uncategorized
  Reels and suggest an existing or proposed Cluster, then keep operator review before assignment.
  Never infer shared audio from similar dialogue or transcripts.
- Trending Clusters and sounds are market evidence for deciding what to test. They cannot award an
  Iterative OFM pass, promote Production/CORE, or change a locked Cluster × Format test window.
- Select competitor-card face/body heroes with authenticated Codex CLI vision over already-downloaded
  outlier frames or carousel slides. Do not revisit Instagram merely to find a face. If none is
  suitable, show the error and a Retry action.
- Exclude `Uncategorized` reels from generation planning.
- Keep Gemini available only as an explicit specialist tool when Codex needs its rich video/audio
  analysis and the operator has approved the credit-bearing call. It is not a free research phase.

Default research flow: `/scan` -> `Uncategorized` -> operator or Codex-assisted Cluster review ->
mapped Market library -> deterministic Trending Clusters / Trending Sounds -> plan from approved
evidence -> spend gate -> recreate -> measure.

- **Decision-first, compact.** Lead with the plan table + total cost + balance. One progress line
  per phase, never walls of text.
- **Free phases run without asking** — scan, study, plan, cost estimates spend nothing.
  **Paid generation always gates**: run `pipeline.recreate(job, dry_run=True)` first, show the
  cost, and get an explicit yes (unless config autonomy is `auto_under_cap` and total ≤
  `agent.auto_cap_usd`).
- A dry-run is estimate/routing only: it must not upload media or call WaveSpeed. Paid Seedance
  calls must log the reference-image/video count and validate the downloaded output contract.
- **Stateful & anti-repeat.** Skip reels already in `state/` history; bias toward formats that
  have converted for us (`measure.best_formats`).
- **Resilient, never stuck.** No IG cookie or bridge → operate on already-downloaded reels in
  `competitors/` and say so. Kling MC runs the **native Playwright automation** (`core/kling_mc.py`)
  first; only if that errors does the pipeline fall back to the legacy Hole AI inbox-drop. Report
  what degraded; keep moving.

## The ONE flow (everything is this loop — open `/home` when lost)
**RESEARCH** (reuse/complete evidence) → **DECLARE** (stage, Cluster, Format, source ECs, treatments) →
**APPROVE + CREATE** (exact production plan) → **PUBLISH + READ** (authorized posts, linked equal-age
evidence) → **EVALUATE** (deterministic gates) → next permitted action.
Every dashboard is a *view* of one `state/` dataset. ONE scan mechanism: the AdsPower browser.

## Commands (in `references/commands/` in this skill, backed by `core/` + `clients/`)
- `/positioning-research` — evidence-first competitor research for the canonical 12-field row and final
  `ICP-01 + POS-01` workflow. Read
  `references/commands/positioning-research.md`, then use
  exactly the six `reels-research` MCP tools. The tools collect/store evidence; Codex interprets;
  operator approval is required for an `APPROVED` row and the final linked pair. Never auto-classify,
  auto-score, auto-find White Space, or write the final pair without approval. After each row save,
  also read `references/commands/google-sheets-research-sync.md` and update the configured visual
  review Sheet with field-level frames, clickable Reel evidence, and the complete analyzed-Reel list.
- `/dashboard` — launch the visual Command Center (`python -m dashboard.app` → :8765). The default
  **Control** view shows the current Macro/stage, one next action, test/content/decision counts,
  account-scoped funnel rows, final-read dates and shared destinations. **Funnel Insights** keeps every
  social account as its own acquisition funnel:
  Views→Profile Visits→Link Clicks→Card Clicks→Stacked Arrival→Customers, each with %=Output÷Input.
  Configure source routing once in **Settings → Account source routing**:
  `account -> exact Oopsie page/card ID -> exact Stacked link ID or name -> destination`. Oopsie and
  Stacked each use one shared logged-in AdsPower service profile; never copy browser/login instructions
  into individual tests. Future tests select account IDs only and resolve the saved route automatically.
  Do not ask the operator to route a correctly mapped account again. Missing, duplicate, or
  destination-mismatched IDs are `UNSCORED / mapping broken`; never guess, fuzzy-match, or attach a
  shared/other-account total to an account row. Multi-account funnel tests preserve per-account evidence
  first and may show a combined result only as a declared secondary view. Reel tests remain one account
  per Test ID.
  **Every STAGE has its OWN KPI target** (🎯 chip: target + attainment %, colored hit/close/off) — universal
  rule in config `funnels.stage_kpis`, per-profile override in the 🎯 Stage KPIs editor, blank = inherit.
  Dashboard attainment gaps are descriptive. OFM repairs the earliest failed eligible gate in
  sequence, using its sample/read rules; the largest percentage gap does not select the next action.
  + universal Revenue·Profit·Customers + an All-Instagram totals view (judged vs the universal KPIs);
  current sources = IG insights + oopsie.bio + Stacked creator analytics. The internal
  `fanvue_clicks` field name remains only as a storage-compatibility key. Legacy Fanvue records may be
  read but must never be combined with Stacked for the same account/run. **Daily logging runs only when
  `funnels.scheduler_enabled` is true**; the current operator setting is disabled. When explicitly
  enabled, the dashboard scheduler fires one daily job after `funnels.daily_hour` if no snapshot exists —
  sources refresh -> IG cadence -> cumulative daily snapshot. Campaign windows DIFF those snapshots
  (a reel at 3k views day 1 / 10k day 2 reads +3k then +7k; missing pre-window data falls back to the
  earliest snapshot so lifetime totals never inflate a window). Debug the dataset in **Settings → 🔬
  Data (debug)**: per-profile daily rows, source freshness, and 🗑 wipe buttons (daily DB / funnel store /
  scrape log / per-competitor scraped reels). Add competitors in bulk (paste many handles/IG links) or
  **📥 import Hole AI's IG watch list**; profiles config-driven in `funnels.profiles`;
  `core/funnels.py`+`core/funnel_scan.py`); **Iterative OFM Tests** (declared stage, valid/mature sample,
  first-failed-KPI diagnosis, evidence result and permitted next action from `core/iterative_ofm.py`);
  and a **Create** staging inbox for rough briefs, playable assets and editable Reel DNA. Creative
  development, immutable-plan review and paid-generation approval still happen with Codex in chat.
- `/home` — static Command Center page: the loop + current state + links to every dashboard (`core/home.py`).
- `/scan @handle` — competitor reels + outliers (views ÷ their own median) + clean model frames,
  via the AdsPower browser (`core/browser_scan.py`); then `/study` tags the frames.
- `/study` — review existing source evidence with the current Reel Intelligence contract. Keep
  observed DNA, Format and Strategy Cluster separate. Research does not auto-call paid Gemini or
  auto-assign clusters; use the operator-reviewed evidence workflow.
- `/landscape` — aggregate ALL scanned competitors into a visual dashboard: hot formats, momentum
  (rising/fading), US-fit distribution, global-slop traps, niche saturation map, top outliers.
- `/niche [@handle | --model | --face img]` — Niche Analyzer: decompose Face×Persona×Format, score
  the face on the converts-vs-intimidating spectrum, read saturation, suggest hold-2-vary-1 tests.
- `/market` — read the existing Market library and reviewed categories. Preserve operator
  assignments; missing category evidence stays Uncategorized. Legacy auto-labels are hypotheses.
- `/insights [@handle]` — read OUR OWN accounts' this-week performance (posts + reels) from IG via
  AdsPower (`core/adspower.py` + `core/insights.py`); feeds `/measure`; renders the Our-Accounts
  dashboard. Read-only + humanized (never posts; browses like a person to protect the account).
- `/recreate <ids>` / `/batch <ids>` — route → Stage 0 ref pic → generate → finish → deliver.
- `/agent @handle` — one-prompt full cycle: scan → study → plan → spend-gate → recreate → report.
- `/carousel <url>` — recreate a competitor carousel: **up to 3 slides concurrently** (faceswap the model
  onto each with the same crown-jewel faceswap prompt) through the parallel WaveSpeed MCP GPT Image lane
  (`carousels.recreate_carousel(slides, identity, id, lane='faceswap_api')`, capped by config).
- `/measure` (log posts + performance so /study learns what converts) · `/onboard` (first-run setup).

Typical flow: `/onboard` once → `/scan` → `/study` → `/recreate` or `/batch` → post → `/measure`.

## Lane physics + routing (full rubric in AGENTS.md §Routing)
- **WAN and Seedance use Kie** through the approval-gated `reels_production` MCP bridge; **GPT Image 2.5 uses WaveSpeed MCP** through `core/gen_cli.py`. Preserve the reviewed reference arrays,
  aspect ratio, duration, resolution, audio choice and immutable plan. Generic WaveSpeed image edits
  and upscale may still use `core/gen_cli.py`. Kling's official MCP exposes Motion Control and
  element creation; existing approved browser or MCP-backed CLI routes remain until migrated.
- **Seedance output contract is mandatory:** after Kie download and before upscale/post-FX, validate the
  clip is 9:16 and within 1.25 seconds of the requested duration. A provider-default 16:9/5s clip is
  an error, never a completed reel.
- For a single known reel, use a concise `job.prompt_file` adapted to that reel rather than pasting
  unrelated template sections; keep the `@image1` identity and `@video1` motion references explicit.
- **Lanes have per-lane concurrency caps** (`core/genpool.py`: seedance 5, gpt_web 3, kling_web 3,
  kling_mc 2) and **run in PARALLEL up to the cap** — there is no serial browser queue; any lane can fan out.
- Dance, choreography, and movement-only copies default to **AIO SCAIL-2**. Talking heads default to
  **Kling Motion Control** — a native Playwright automation on kling.ai
  via the AdsPower `Kling-gen` profile (`core/kling_mc.py`) in the legacy executor. The official
  Kling MCP and installed MCP-backed CLI now expose Motion Control for new integrations.
  `run_motion_control(driving_video, ref, teeth)` is hands-free: create a facial
  element (upload → AI Multi-Shot → **identity-QC best-row pick** vs the ref → delete the back-facing pic → add
  the teeth ref → AUTO → Generate) → bind → 1080p → generate → **download no-watermark** (`download_result`).
  Two rules learned live: the **driving video MUST be SFW** (Kling flags explicit at generate time — use a
  clothed competitor IG reel as the motion source), and a **fresh element needs ~1-2 min to process** before it
  can generate. Config lives in `kling.motion_control`; set the teeth ref + toggles in the dashboard **Settings** tab.
- **Element = a Kling "Character" (facial) element — create-once per avatar, reuse forever.** The Create-Element
  dialog's **Tag** dropdown defaults to `Items` (an object, INVISIBLE to Motion Control); the flow now forces
  `Tag=Characters` (config `kling.motion_control.element_tag`) so the element is MC-usable. New avatars are
  **pre-created seamlessly on the assets page** (`precreate_element`/`ensure_elements`), guarded by a **pre-flight
  avatar gate** (`precheck_avatar`, config `kling.motion_control.avatar_precheck`) — a Codex-vision check that
  the image is a clear front-facing portrait BEFORE paying for a multishot (a video frame / off-angle image makes
  a non-facial element). ~3 min per brand-new avatar; then pure reuse.
- **SPEED OPTION — DIRECT ELEMENTS (`core/fast_batch.py`):** if you ALREADY made the elements in Kling, skip
  creation entirely. Give a batch job `element` = the Kling element id **or** a registered avatar name (`day2a`);
  it's resolved (`resolve_element_ref`) and used verbatim → straight to submit. `run_fast_batch(verify_elements=True)`
  does a **zero-spend** MC-usability pre-check of every supplied id (`verify_elements_mc` — one sample upload,
  search each name; a typo/deleted/non-facial id is dropped pre-spend). One-liner: `python -m core.fast_batch
  direct <teeth.jpg> <out_dir> <element>=<driving.mp4> ... [--avatar first_frame.jpg] [--no-verify]`, or
  `fast_batch.run_direct(pairs, teeth, out_dir)`. Supplied elements are auto-registered per job id for future reuse.
- **Kling 3.0 lane (`core/kling3.py`, non-MC):** plain 3.0 generation with a saved element + prompt (+ Multi-Shot),
  no driving video. Accepts ANY element type (a non-facial element that MC rejects still works here). Composer =
  `kling.ai/app/video/new`; forces 9:16/1080p. Force-lane `kling3` (router never auto-routes here).
- **New-UI note:** the VIDEO 3.0 stream rail is virtualized (~5 cards, never live-refreshes in the submitting
  tab) — work-id capture reloads the rail + takes the topmost new id (`recover_work_id`). Never gate on card count.
- **Historical routing note:** the older `core/router.py` rule that reserved Seedance for viral/multi-story
  Reels and sent everything else to Kling is retained only as implementation history. The current authority is
  `core/production_router.py` plus the per-job approval policy in
  `references/production-method-router.md`. Never dispatch without approval of the exact immutable plan.
- Kling MC character/element ref = the **image-API faceswap of the driving video's FIRST FRAME** (her in that
  reel's scene), never a static photo (`kling_mc.recreate_reel(driving_video, identity, teeth)`). `/recreate`'s
  MC lane (`pipeline.recreate`) calls this native path directly; a saved element is reused per avatar (create-once).
- **Historical autopilot implementation:** `core/autopilot.py` reflects an older Kling-credit workflow
  and must not override the current Kie WAN/Seedance, Kling-MC, and SCAIL routing policy. Autopilot stays
  disabled unless the operator explicitly re-enables a reviewed automation rule. Its saved pillar mix
  remains historical configuration rather than permission to generate.
- **Top-of-funnel copy must be INDIRECT.** Run `core/compliance.py lint_caption()` on every public
  caption/hook/bio line before posting: 'ban'-tier hits (names OnlyFans/Fanvue, 'link in bio for…',
  explicit language) are account-threatening; 'suppress'-tier (adult hashtags, DM-me-for) kill reach.
  Sell with the **curiosity gap** instead — implicit-CTA lines live in `compliance.implicit_ctas()`.
  Preserve the approved Hook → progressing middle → Payoff. Retention is a diagnostic; Polaris is
  subscribers/1M, first buyers/1M and mature NET/1M at their respective business layers.
- Ref pics (`core/refpic.py`) → **GPT Image 2.5 Sunburst through WaveSpeed MCP** by default. GPT Web
  remains an explicit fallback rather than the batch lane.
  (grok breast-enhance, wan outfit, nano faceswap).

## Hard rules (each exists because breaking it costs money or quality)
- **Never invent prompts.** `prompts/*.md` are the crown jewels — load verbatim, fill only the
  marked slots. When writing any Seedance prompt, follow `prompts/SEEDANCE_GUIDE.md`.
- **Every reel starts with Stage 0**: a reference picture must exist and pass identity QC before
  any video engine runs — video credits are 10x image credits, so identity failures must be
  caught at the image stage.
- **Rate every image stage before continuing** with `prompts/IMAGE_ASSET_QA.md`: all five visual
  dimensions at least 8/10, no hard failures, plus the embedding score when available. Each edit is a
  separate stateless API request. Never feed a rejected attempt into the next stage or retry. The
  operator-approved deadline-bound Qualification composite is a narrow exception: use its same-pass
  identity/chest and visual-geometry QA, with one conditional Grok correction and no
  GPT breast edit.
- **Anti-AI-gloss is non-negotiable**: the amateur-smartphone style line is what stops output
  looking AI-generated. Keep it in every storyboard/prompt.
- **Record US-cultural fit as a planning judgment.** Use `us_fit` 0–100 (`core/culture.py`, rubric
  `prompts/us-culture-rubric.md`) for studied outliers and recreation proposals. Content choices may
  influence geography; neither a style category nor its score establishes a US audience percentage.
  Below `culture.min_us_fit`, surface the review issue and stage-permitted choices before spend.
  Qualification preserves copied stories/dialogue; reject unsuitable sources before approval or use
  compatible approved asset changes. Read `references/qualification-usr-thesis.md` for the controls.
  Record natural context cues and their final crop visibility; no flag, logo or prop quota is required.
  Account qualification comes from the valid per-account reached-audience USR and setup/status read.
- **The marketing brain lives in `knowledge/MARKETING_PLAYBOOK.md`** (distilled from the framework
  course: niche = Face×Persona×Format, the funnel + congruence rule, the face that converts, US
  targeting). Consult it when a content/routing call is ambiguous — it's the "why" behind the reels.
  The scoreable rubrics are `prompts/us-culture-rubric.md` (`us_fit`) and `prompts/face-niche-rubric.md`
  (face-convert + niche) — load verbatim like any crown-jewel prompt.
- **Never auto-post to the user's accounts; never type the user's passwords** (they log in once;
  sessions persist). Scanning uses the IG cookie in `local.config.json` — a burner account's
  cookies, never the model's main account.
- **Secrets stay in `.env` / `secrets/`** (gitignored). Never print or paste key values. Machine
  paths live in `local.config.json`.
- **Log everything to `state/`** (history, formats.json, per-account baselines) — this memory is
  what makes the agent an expert instead of a pipeline.

## Shared brain — read live state first (two people, one dataset)
Two operators (the operator + his girlfriend) run this on separate PCs with the SAME credentials,
against ONE shared brain on the VPS. `state/` is a local working copy; the VPS is the source of truth.
- **For a live dashboard question, read the relevant VPS surface directly first.** In particular,
  Account Qualification source Reels live under Strategy Clusters; Content Inbox is for queued
  briefs and Work is for EC records. A local empty queue or Work view does not describe the
  Cluster's source Reel library. Sync only when the task needs local state or code that cannot
  read the VPS directly. Before such local work, run:
  ```
  python -m core.sync        # fetch VPS + safe-merge into local + push merged back
  ```
  It's a union merge (newest niche/scan wins; examples/history/daily deduped), idempotent, and never
  clobbers either person's newer work. Then run `board_data.snapshot()` on the freshly-merged data.
- **After you scan / diagnose / generate, sync again** so your partner sees it. `/sync` is the command.
- Only ONE machine runs the daily cadence (`funnels.scheduler_enabled` — the VPS/primary owns it; the
  second machine sets it false in `local.config.json`) so two boxes don't fight over AdsPower profiles.
- **Funnel/revenue stats are owned by the operator + VPS.** The girlfriend's machine runs
  `sync.push_scope: "market"` — she PULLS everything (sees all stats on her dashboard) but never PUSHES
  the funnel/revenue files back, so her copy can't overwrite a fresh number. Her scans/niches/reels push
  normally. The operator + VPS run `push_scope: "full"`.

## First run on any machine
1. `powershell -ExecutionPolicy Bypass -File setup.ps1` — venv, deps, ffmpeg check, `.env` +
   `local.config.json` from examples.
2. `/onboard` — API keys, machine paths, browser logins, **machine identity + first `/sync`**. On a
   PARTNER's second PC, the fastest path is: copy the whole folder (incl. `secrets/`) over, then
   `/onboard` sets `operator`, turns the scheduler off, and pulls the shared brain down.
3. `python test_all.py` — offline self-verify (submits nothing, spends nothing). All PASS = wired.
