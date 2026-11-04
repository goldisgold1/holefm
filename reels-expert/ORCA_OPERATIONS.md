# Orca operations for Reels and Carousels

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
> baseline is the Qualification Reels (6). V2 retests, USR/PVR repairs, Stage B and C2 use the same 3 x 2 design
> (one matched V2; repair cap 18 Reels per candidate).
> Production: 1 Normal Reel per fresh EC; selected ECs may expand to 3 total variants with Trial Reels (optional, never a
> quota; Trial and Normal results kept separate; no claim that Trials avoid duplicate detection).
> Source analysis: Codex Sol 6.1 with WaveSpeed Nemotron speech/music/SFX evidence; Claude is the production executor.

Orca is the production control room. The Reels Expert dashboard remains the source of truth for
accounts, tests, stages, queues, assets, immutable plans, approvals, provider jobs, QA, and results.
Orca tracks the temporary work needed to move those records forward: workers, dependencies, questions,
artifacts, and status.

## Workspace model

- Canonical workspace: `C:\Users\Administrator\Documents\reels-expert`
- Orca project: `reels-expert`
- Project kind: folder workspace. Do not create Git worktrees for ordinary content production.
- Use one coordinator in the canonical workspace and supervised Codex workers in the same workspace.
- The coordinator is the only agent allowed to mutate shared `state/`, queue records, tests, Business
  State, immutable plans, approvals, or provider dispatch state.
- Workers receive one bounded job and write only job-scoped review documents, prompts, frames,
  storyboards, media, or QA reports. They return their paths and findings to the coordinator.
- Never let two workers own the same queue item, Test ID, EC document, storyboard package, or output path.

## What may run in parallel

- Different accounts.
- A Reel lane and a Carousel lane.
- Source download, frame extraction, and transcription for different approved source records.
- Asset preparation for already approved concepts.
- Provider jobs after their exact immutable plans are approved, subject to Reels Expert lane caps.
- QA of different completed outputs.
- Carousel slide generation in the existing three-slide concurrency groups.

## What remains sequential

- Account Qualification and Stage A EC authoring within one account. Complete and show EC1 before
  authoring EC2, then EC3.
- Any two tasks that mutate the same Test ID or queue item.
- EC approval before storyboard or first-frame preparation.
- Storyboard or first-frame approval before the paid provider plan.
- Immutable-plan approval before paid generation.
- Production QA before RV edits, export, or delivery.
- A stage decision after the declared sample and equal-age read mature.

## Standard Orca Run

Create one Orca Run for a concrete production batch, for example:

`Scarlett qualification - Account 1 - C5 - 3 EC x 3 RV`

Every task title begins with the dashboard identity that owns it:

`[account] [test-id] [queue-id] [content-type] task`

Recommended task graph:

1. `Load gate and queue`
   - Coordinator reads Business State, the deterministic evaluator, queue assets, and selected Cluster.
   - Result: permitted action and a complete input manifest.
2. `Source evidence`
   - Worker watches the whole source, extracts distributed frames, produces the timestamped transcript,
     character map, on-screen text review, and evidence-linked H/S/T/A/Q/P.
3. `EC review document` or `Carousel EC review document`
   - Worker writes one complete, source-linked concept document.
   - Operator decision gate: approve, revise, or reject the concept.
4. `Prepare production assets`
   - Worker resolves identity/body/outfit/background references, clean plate, first frame, or storyboard
     prompt and produces the free preparation artifacts. In Account Qualification and Stage A, a new
     outfit and a source-distinct background are mandatory; both must be approved or QA-passed before
     storyboard work or generation planning can proceed.
   - This node starts only after the operator accepts the source-linked EC. Ask the operator to choose
     the outfit/background unless they explicitly delegate that choice. Independent approved ECs may
     run in parallel worktrees; workers never dispatch paid calls themselves.
   - Operator decision gate if a paid image call is needed.
5. `Compile immutable plan`
   - Coordinator writes the confirmed dashboard fields and compiles engine, method, exact inputs,
     prompt family, settings, audio, postproduction, QA, estimated cost, and digest.
   - Operator decision gate: approve this exact plan and cost.
6. `Generate master or image pack`
   - Coordinator dispatches the approved dashboard plan. A worker may monitor the provider and collect
     outputs, but may not change the approved inputs or silently spend again.
7. `Production QA`
   - Worker records visual/timecode evidence for every applicable lock and reports PASS, FAIL, or UNSCORED.
   - A failed lock returns to the coordinator. Retry only inside an already approved retry allowance;
     otherwise create a new decision gate.
8. `RVs and delivery`
   - Reel: make RV-A/B/C as edits of the same approved EC master.
   - Carousel: validate ordered slide continuity and package the final ordered set.
   - Coordinator updates the dashboard and marks the Orca tasks complete.

## Worker roles

Use roles as task labels, not permanent autonomous departments:

- `Evidence`: full-source review, frames, transcript, scene and character map.
- `EC Author`: one sequential EC document with source fidelity and dialogue lineage.
- `Storyboard`: background/clean plate, reference manifest, first frame, eight-panel sheet, provider JSON.
- `Carousel`: slide evidence, Carousel Cluster, slide roles, prompt pack, ordered image pack.
- `Provider`: monitor one already approved WAN, Seedance, Kling, SCAIL, or image-plan dispatch.
- `QA/Post`: identity and continuity QA, captions, RV edits, audio, export.

The coordinator may combine roles for a small batch. Do not create workers merely to create activity.

## Approval gates

Orca decision gates mirror the existing Reels Expert boundaries:

- `EC_APPROVAL`: approve the concept and declared changes.
- `PAID_ASSET_APPROVAL`: approve a paid storyboard, first-frame, or image-pack call.
- `GENERATION_APPROVAL`: approve the immutable plan digest and estimated cost.
- `RETRY_APPROVAL`: approve another provider call when the saved retry allowance does not cover it.
- `LIVE_ACTION_APPROVAL`: approve publishing or another live social action.

Resolving an Orca gate records the orchestration decision. The coordinator must also use the matching
Reels Expert API or queue action so the dashboard stays authoritative. An Orca gate alone never grants
provider spend or a live social action.

## Daily operator flow

The operator queues assets and rough instructions in the dashboard, then tells Codex:

`Start an Orca run for the queued Reels and Carousels. Prepare everything through the next approval gate.`

Codex then:

1. Creates the Orca Run and task graph.
2. Starts only the workers whose dependencies are ready.
3. Updates Orca task/status cards as work completes.
4. Presents one compact approval package in the main coordinator chat.
5. Continues after the operator approves.
6. Closes or releases settled worker terminals after their artifacts are recorded.

The operator does not need to type Orca CLI commands during normal production.

## Useful CLI inspection

```powershell
orca status --json
orca worktree show --worktree "path:C:\Users\Administrator\Documents\reels-expert" --json
orca orchestration run-list --json
orca orchestration task-list --json
orca orchestration gate-list --json
orca orchestration worker-list --include-remote --json
```

Use `orca orchestration worker-read --dispatch <dispatch-id> --source auto --json` to inspect a worker.
Use `orca orchestration check --wait --types "worker_done,escalation" --timeout-ms 60000 --json` for the
coordinator loop. Never use an arbitrary terminal send when task state, approval, or reply tracking matters.
