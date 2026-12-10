> Rules of record (versioned, wins over this file): state/rules_of_record.md, version 2026.11.06+.
# Reels Expert — Shared Operating Manual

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

<!-- reel-app-authority:v1:start -->
For app-owned Reel, carousel, media and editing work, read `orchestration/REEL_APP_EXECUTION_SOP.md` first.
Dot/Codex manages the agreed work; Claude executes assigned preparation/editing/review. The app alone dispatches paid app-owned jobs.
This scoped SOP governs transport/authority/retry/completion when older sections or global skills name Codex as dispatcher or offer direct-provider fallback.
It preserves craft, stage rules and unrelated instructions. Candidate code is not deployed capability; recheck exact enabled tools before execution.
<!-- reel-app-authority:v1:end -->


For workflow entry and current operator decisions, read the maintained skill reference
`C:/Users/Administrator/.codex/skills/reels-expert/references/workflow-authority.md`.
Qualification (owner 2026-10-18/20; replaces the 2026-09-29 Day 5 / >=9-Reel override): 6 Normal Reels (3 ECs x 2 RVs),
read 72 h after the LAST Reel, 30% reach-weighted organic USR; one matched 6-Reel V2; no fixed Day 5 deadline.

C5 is an operator-selected Strategy Cluster. It is not a workflow version.
Apply the EC production rules to the selected cluster; treat `c5_*` scripts as
current-batch adapters until their input and approval contracts are generalized.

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

## Qualification USR variables — operator request 2026-09-30

Read `C:/Users/Administrator/.codex/skills/reels-expert/references/qualification-usr-thesis.md`
for qualification preparation and low-USR iteration. Save the versioned per-EC source, outfit,
background, language/audio, CTA, RV and visible-cue record; freeze produced/published V1 mappings.
Check measurement/setup before a creative retest. Record the single matched V2 diff, preferably
one eligible variable family; declare every change in a combined package. Preserve identity,
Cluster, Format, stories and episode jobs. Existing approval and matched 6-Reel V2 rules apply.

## Operating state — read it before Reel or test work (owner 2026-10-13)

Full guide to the upgraded Marketing dashboard: `handoff/MARKETING_DASHBOARD.md`.

The dashboard's Today and Tests pages are one read-only record, `core/operating_state.py`: the first
unfinished Macro and its exit KPI, the one thing to do next, every declared test by stage with its sample,
reach, organic US and allowed next action, the stage's rules (from the A.I OFM Marketing playbook) and the
Reel pipeline counts. Read it at the start of a session and quote its Test/EC IDs:
- `python -m core.operating_state --live` (shared VPS state; add `--test camp_0004`, `--ec <EC id>` or `--json`).
- `GET /api/operating-state` (JSON) or `?format=md[&test=ID|&ec=ID]` on the live dashboard.
- The owner's "Copy for Codex" buttons (Today, each test, each EC) paste the same Markdown brief.
Zernio gives publication, views and engagement (Codex runs the explicit publication read:
`POST /api/reel-schedule/refresh {"batch_id": ...}`); audience geography (organic US) is entered by hand from
Instagram Insights. Account relogins are not a dashboard bottleneck. Today's Tasks card (`tasks` in the record)
lists who does what next: route, audience and publication tasks are derived and clear themselves; add a task the
data cannot show to `state/marketing_tasks.json` (id, owner you|codex, kind account|test, target, title, detail). Change stage logic and wording in `core/operating_state.py`, not in the page JS. The UI layer is
`dashboard/assets/hole/` (`hf-shell.js` sidebar and page headers, `hf-views.js` Today/Tests/Reels views,
`hf-v4.css`, `hf-views.css`), linked from `dashboard/index.html`; keep those files when deploying.
Qualification reads (Macro 3) move a test card only when saved as a structured read, never as notes or chat:
`POST /api/qualification-read {"test_id": "camp_0006", "read": {"source": "...", "rows": [{"n": 1, "post_id": "...",
"reel_url": "...", "published_at": "...", "views": 0, "reach": 0, "us_pct": 0}], "policy": {"usr_target": 30,
"reach_floor": 3000, "sample_size": 6}, "decision": {"value": "QUALIFY|REPLACE|V2", "by": "owner", "basis": "..."},
"unmapped_readings": [{...}]}}` (`GET /api/qualification-read?test_id=` returns the current read and gate). One Reel at a time: `POST /api/qualification-read/row {"test_id": ..., "row": {n, reel_url, published_at, views, reach, profile_visits, link_clicks, follows, likes, comments, shares, saves, us_pct, geo, age, gender, note}}` (fields sent empty are cleared, fields not sent are kept; `{"delete": n}` removes one); the owner types Reels in on the Tests page (Reels button on each qualification card), which uses the same endpoint. `us_pct` falls back to the United States share in `geo`. Send the
whole read every time: it replaces the current one (the old one goes to `qualification_read_history`). Views and reach
come from the Zernio post; `us_pct` only from the owner's Insights reading. A reading not yet tied to a post goes in
`unmapped_readings`, never into a row. Organic US = sum(reach x US%) / sum(reach) over scored rows; the default target
is `reel_schedule.QUALIFICATION_POLICY` (owner override 30% since 2026-10-13; playbook 40%). Record a `decision` only
when the owner gave one. An account with no Test ID shows a "Declare the qualification test" task: declare it with
`POST /api/campaign` (action create, stage_source account_master, profile_id) before saving its read. The account
registry is `state/accounts.json` (laid over `config.json`'s `funnels.profiles` by core/config_loader.py; deploys never
touch `state/`): add, edit or discard accounts on the live dashboard or with `POST /api/accounts`.
Test Reels (2026-10-14, every Reel stage): right after scheduling Reels in Zernio, pre-assign each Zernio post id to its test
(skill `test-reels-tracking`; `python -m core.test_reels assign --test ID --post POST_ID[:EC:RV]` on the VPS, or
`POST /api/qualification-read/assign`). `reels-read-sync.timer` (hourly, `python -m core.read_sync`) fills views, reach and
engagement from Zernio until each Reel is 72 hours old, then freezes them (the equal-age read); organic US, and from Stage A
on profile visits and 3-second watch, then become due for the owner (Today task + hole.fm push via core/notify.py). Stage A and
later read the same rows through `reel_schedule.stage_inputs` into the iterative evaluator; EC/RV ids are required there. The
owner's call (`/api/qualification-read/decision`), edited numbers (`/override`), Failed (`POST /api/campaign` action fail) and
Discard (`POST /api/accounts` action discard) are the owner's, made on the Tests and Accounts pages; tests have a phase
(in progress / planned / failed) and Today only shows in-progress ones. Failed tests and discarded accounts are never polled
or reminded, but their results still count as ICP/Position evidence (owner rule; a discarded account goes to the archive).
Stage A on a qualified account: `python -m core.test_reels stage-a --account @handle --cluster "<Cluster>" [--format "<Format>"]`
freezes the attention baseline from its qualification Reels (6; nine for legacy tests) (frozen at 72 h; topped up from Zernio when one was
removed), declares the test (Tester role, the Cluster × Format, validity checks set; the owner unticks one on the test panel if
it breaks) and refuses unqualified accounts or a second running Stage A. Each Stage A+ test is scored on its own Cluster and
its own Reels (USR = reach-weighted organic US, PVR = profile visits / reach); a Stage A PASS moves the account to Production.
Weekly KPIs / OKRs (core/goals.py, Goals page + Today "This week"): each active account's posting cadence (Account OS:
Normal / Trial Reels and Stories per day, Carousels per week; playbook defaults, Stories 3 a day by the owner; on once an account
qualifies) and the month's OKRs (key results tied to metrics: output, pipeline, growth, money). Weekly targets are calculated
(cadence × 7; monthly key result × 7 / days in month); actuals count themselves (Zernio, tests, EC cards, funnel, HoleAI incl. new
whales). Log Stories / Carousels / Trial Reels posted outside Zernio with `python -m core.goals log --account @h --kind
stories|carousels|trial_reels [--n N] [--post POST_ID]` (a Trial Reel's post id moves it from Normal to Trial). Read the week with
`python -m core.goals week`. Behind-pace rows become Today tasks; Monday gets one push. Key results sit on the roadmap Macros.
Agency accounts (2026-10-14; one agency account manages many creators, and its Marketing and Generate are its own): every HoleAI
agency account (HoleAI → Settings → Agency accounts) gets its own Marketing
instance within ~2 minutes (tools/tenants/provision.py, root timer hfm-provision.timer): /srv/hfm/tenants/<id>, user hfm, its own
port, state, clean config (no owner data) and .env; HoleAI's /__holeai/check names the instance and Caddy proxies there. Code
updates reach instances automatically on the next provisioning run (allowlisted code only). An agency's own Codex works over
HTTPS with a Marketing API token (Settings → Codex access; skill from GET /api/codex-skill): /api/test-reels, /api/goals,
/api/state-files (data files with backups), and the dashboard's own endpoints. Never give an agency SSH or repo access.
Its tool is dashboard/assets/hole/holefm.py (GET /api/codex-cli): one stdlib-Python file that is both a CLI and an MCP server
(`holefm.py mcp`) over that API; keep it in step with core/codex_skill.py when endpoints change.
Team & roles (core/team.py, Settings): members (none = a creator working alone: no owner labels), who owns each Today task (task
`owner` = member id or "ai", `owner_label` for display), workflow and decisions. Read `GET /api/team?format=md` before planning;
act only on confirmed decisions; never make a member's calls.
Accounts move on their own (`account_progress` in the record): Macro 3 is done once this month's OKR key result accounts_qualified
(5 in 2026-10; `QUALIFIED_NEEDED` = 3 only when no OKR is set) is reached (owner rule 2026-10-20); the business Macro then follows the qualified accounts, and accounts still qualifying carry on
in the background. The journey ticks show accounts reached / active accounts. ICP × Position (`parent_review`): keep
the pair unless a review's own evidence is complete (Position: PVR <2.5% after full repairs in 2 distinct Clusters; ICP (owner rule, desire test: Reels tagged `desire` icp vs an alternative, per Cluster, right audience) in 2 distinct
Clusters; Polaris never moves ICP/POS; economics: 2 mature 30-day cohorts); a new version is drafted, written on Positioning &
ICP and frozen by the owner (`POST /api/business-state` actions parent_start / parent_freeze / parent_cancel /
parent_refine; `python -m core.operating_state --review` prints the evidence). Bio pages: a published, enabled bridge
page whose Marketing account is the account (core/bridge_admin.py `pages_by_account`) is its bio page and clears its
"Set up the bio link page" task; oopsie.bio page IDs still count. Bridge stats (`bridge_admin.account_stats`) feed the Funnel (funnel_scan: page visits ->
link_clicks, button clicks -> card_clicks, US clicks and countries) and each test's own window (`bridge` on the test row:
first publish to final read, or today while it runs). The ICP & Position page (sidebar, Grow) holds the ICP-01 and POS-01 cards
(core/parent_cards.py, state/parent_cards.json, imported from the doc tab "Scarlett POS-01 & ICp 01") in
the playbook's Step 16-18 fields: edit before the lock; after it ICP-01 takes logged refinements only, a Position
change is a new version. Brand Core is no longer a layer (Vincent 2026-11-22: "lets remove the brandcore from our
systems"): never draft or propose one. Allowed positioning values (face/body; personas per R-PERSONA-OPEN) come from
the one codebook, state/positioning_codebook.json (rendered to state/playbooks/codebook.md), rule R-POSITIONING-CODEBOOK
in state/rules_of_record.json. Polaris (core/polaris.py, `GET /api/polaris?window=14|30|all`): subscribers, first
buyers and NET per 1M views from HoleAI's `/api/internal/marketing-stats` (Stacked link analytics + first buyers by link
code) over Zernio views of the Reels published in the window; MATURING until mature; refreshed hourly by read_sync.
Today's "What we're testing" is `testing_map` (in-progress tests by stage).
The Reel Board (`whiteboard/`) runs Excalidraw with `theme="dark"`; `whiteboard/src/hole-dark.css` is generated
from `reelboard.css` by `python whiteboard/scripts/make_dark_css.py` — re-run it, then `npm run build`, after any
`reelboard.css` change.

### Production health (owner 2026-10-16)

`core/production_health.py` (read-only; inside `GET /api/operating-state` as `production_health`, and the Today card
"Production health") checks ongoing Production per account × Strategy Cluster × Format against the saved targets
(USR ≥30%, PVR ≥2.5%) and the frozen Stage A baseline at the same declared age (72 h freeze, accepted 72–96 h). It uses
the approved monitoring policy `state/production_monitoring.json` (active: `pm-001`, decisions D1–D8: 9-Reel windows,
attention = window median views OR reach ≥1.0× the baseline median, review after 2 consecutive below-target windows).
Rules for Codex:
- `python -m core.production_health --live` prints the summary; `policy --live` shows the policy. Never edit the policy
  file. A change is a new version the owner approves (`policy-approve`, which runs on the VPS).
- Missing organic US or profile visits stays UNSCORED, never 0. Assign only unboosted Normal Reels to the protected
  Production record (`core.test_reels assign --test <production id> --post POST_ID:EC_ID:RV_ID`). Trial Reels stay logged
  in goals. Formal Stage B / C1 / C2 / repairs stay Tests.
- A "Review Production performance" task (`prod-review:…`) is the owner's. It never pauses Production, publishes or opens
  a test by itself. Its outcome (keep, an approved repair, or a separate test) is recorded when the task is marked Done.
- Monitoring makes no provider calls and changes no roles. When a Production read reaches 40 Reels, continue on a new
  Production version; the widget pools versions of the same pair.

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

## Current provider MCP transport

Codex uses the official Kling remote MCP (`kling`), the official WaveSpeed MCP
(`wavespeed`), and the local approval-gated Kie bridge (`reels_production`).
WaveSpeed's project transport is `mcp` in `config.json`; `core/gen_cli.py` keeps
one MCP session per Python process. Kie remains the WAN/Seedance provider.
Kling's installed CLI already calls Kling's MCP backend, but direct Codex MCP
is preferred for interactive work. Legacy browser and CLI executors remain
available for existing approved jobs until their exact routes are migrated.
The provider connection changes no EC, immutable-plan, spend, concurrency,
task-ID reconciliation, or output-QA gate. A direct provider MCP tool is not
authorization to submit a paid job outside those gates.
Local asset preparation uploads distinct references concurrently through the
WaveSpeed MCP before occupying image-generation slots. The local Kie bridge
uses public MCP-uploaded URLs for files on this PC; do not manufacture a VPS
dashboard URL for bytes that exist only here. Reuse a recent hash-matched
WaveSpeed upload for a later candidate while rechecking the local file hash.

## Current operator override: three candidates per image stage

For newly approved C5 production plans, launch three independent first-frame
composite candidates per EC and three storyboard-image candidates per storyboard
package, within each provider's shared concurrency cap. Bind each candidate to
the same approved source, identity, outfit, background, panel descriptions,
model/settings, and its own request fingerprint and task ID. QA every returned
candidate promptly; select the best candidate that passes all hard identity,
source geometry, outfit/background, and storyboard continuity checks. A
visually attractive failure is not an accepted asset. If all three fail, one
final candidate may run only when the exact approved plan includes that fourth
attempt and its spend ceiling; then retire the EC/stage if it still fails.
Terminal content-review failures require a compliant revised request and new
approval, not repeated identical submissions. The coordinator owns paid
dispatch and per-EC state while workers prepare and QA other ECs. Never wait
for the whole batch, and do not treat prior single-attempt approvals as
authorization for new candidates. Existing accepted assets and masters remain
unchanged. Three image candidates still feed at most one accepted video master
per EC and three offline RV edits of that master.
For four or more approved ECs, start up to three reusable job-scoped Codex
workers as soon as production approval is recorded. The coordinator fills
provider slots continuously; workers review candidate outputs and release the
next task from that EC's local state. Keep one compact EC status record and
reopen the full source review only if its evidence digest changes or QA raises
a specific source-fidelity exception.
Storyboard-image requests must include the approved ordered source frames,
identity views, outfit, and person-free background as explicit image references
when the selected model supports their count; text-only references to saved
assets are insufficient for the triplet plan.
Watch the source Reel before storyboard planning. If an object drives an action,
record a frame where the object is actually visible, its holder, and the panels
where it appears. Bind that frame as an explicit storyboard image reference,
name the object and hand ownership in the prompt, and require an object QA pass.
Do not substitute a nearby frame that shows only the hand or infer the object
from dialogue. A revised reference or prompt needs a new exact plan approval.
Present the selected outfit/background together with the exact immutable
production request set, provider caps, conditional fourth attempt, and maximum
spend. One operator response can approve that combined asset and paid plan;
start production immediately after the exact approval is recorded.

## Temporary competitor-media cleanup (locked)

Downloaded competitor videos and extracted frame files are working media only. A creator is not
complete until its full 12-field row is written to `Competitor Review`, its Field Evidence and
Analyzed Reels records are synced, and exact ranges are read back to verify column alignment. Only
after that completion gate may cleanup occur or work move to the next creator. After one creator's
analysis, evidence sync, and readback are complete, keep that creator's frames, metadata and transcripts;
its `competitors/<handle>/videos/` files go through the dashboard Storage list once 14 days old (owner 2026-10-20:
the owner confirms the list, then the dashboard plays the Instagram embed). Retain public Reel URLs,
field evidence, transcripts/metadata required for audit, and any explicitly approved model-frame
asset. If analysis fails before sync, remove partial media before moving to another creator and mark
the creator incomplete.

This `AGENTS.md` is the canonical shared instruction file. Codex is the strategist and coordinator; Claude Code may execute the user's authorized creative assignments through Orca. `CLAUDE.md` defines the worker entrypoint. Both use `ORCA_OPERATIONS.md`, `SOP.md`, the shared reference library and the existing deterministic engines. The maintained library is `C:\Users\Administrator\.codex\skills\reels-expert`; its `references/commands/` directory contains the detailed workflow playbooks. For an unchanged, exact approved Reel plan, read the current transport, parallel-candidate, approval, and QA sections here and in `SOP.md`, then inspect that plan and its ledger. Read the additional SOP sections relevant to a new EC, changed route, changed approval contract, or live-account action. Historical lane snapshots and competitor-research sections are not an execution prerequisite for an unchanged approved plan.

## Orca production coordination

When the operator asks Orca to manage Reels or Carousels, read `ORCA_OPERATIONS.md` before creating a
Run or worker. The dashboard and deterministic Reels Expert state remain authoritative; Orca manages
workers, dependencies, questions and progress. Use one coordinator as the sole writer of shared state.
Workers receive bounded job-scoped tasks and return artifacts. Default EC entry: shortlist about
15 source-linked candidates, or the stated count, and ask for approval of the whole set before full
authoring, assets, planning or generation unless that exact next step is already authorized. Full
draft batches are reviewed together when requested; sequential review applies only when explicitly
requested. Different accounts, Reels versus
Carousels, approved provider jobs and independent QA tasks may run concurrently. Mirror every spend or
live-action decision in the existing Reels Expert approval mechanism; an Orca gate alone never authorizes it.

## VPS Reel inbox and approval workflow

The VPS Work tab is the shared Reel workspace. Save a completed EC work session
to `state/episode_cards.json` through `python -m core.reel_workspace --vps save <json-file>`.
First read the compact record with `--vps get <EC-ID>` and use its revision for
updates. Drafts may be unassigned; a Test assignment pins the creative revision and
does not count as published evidence. Store H/S/T/A/Q/P, ordered script beats
(visible action plus speech), dialogue plan, source references, production
choices and RV treatments on the same EC. Preserve the separate full source
review document. Do not create an EC from a changed Hook alone.

Save once after drafting/review work is finished, not after each line. For a
completed production job, the queue attaches its output to the matching RV.
Use `--vps version <EC-ID> <creative-revision>` to retrieve the saved script.
The approved production plan freezes that script, RV treatment and production
choices. Change a draft in Work before planning. Start a same-story revision
with `--vps new-treatment <json-file>` and queue a specific RV with
`--vps queue-variant <json-file>`.
For production outside that queue, upload and attach the QA-reviewed output with
`python -m core.reel_workspace --vps attach <json-file>`; set `upload_file=true`
for a local file. If the VPS save fails, retain the local artifact and retry it;
do not report the EC or Reel as saved until the returned revision is verified.
Use `--vps retry-outputs` for completed queue items awaiting linkage. These
workspace updates do not authorize paid generation or publication.

Work lists 12 ECs per page with lifecycle, Test and search filters. Archive
removes an EC from the active list while keeping its Test link. Trash hides it
from active Test planning but preserves the record for recovery. Only an unused
trashed plan with no output, published lineage or queue history can be deleted
permanently. Published means all planned RVs have live post URLs. A partial
batch stays In progress. Link a live Reel to its declared Test and version with
`--vps publish <json-file>` and record its posting time. A failed handoff stays
pending for `--vps retry-publications`. The linked URL becomes eligible for Test
scoring; the stage evaluator still decides PASS. After a complete equal-age
final read, run `--vps finalize-read <Test-ID>`. A qualified EC from a batch
miss remains owned learning without changing that batch result.

The Content Inbox inside Work is a staging inbox. Queueing a Reel, uploading assets, choosing an engine or
selecting a Strategy Cluster does not authorize generation. When the operator asks Codex to start the
queue, inspect every source and attachment, finish creative in Work with the operator in
chat, create the immutable plan, and wait for approval
of that exact plan before any credit-bearing call.

The Strategy Cluster selection records recurring creative territory only. Do not prefill a queued
Reel's DNA from the cluster-level DNA. The queue exposes six editable job-specific fields: Hook,
Situation, Trigger, Central Action, Viewer Question and Payoff. In manual mode, preserve the operator's
entries and clarify only blanks or ambiguities. In Codex mode, use entered values as seeds, derive the
missing fields and confirm the complete DNA. In skip mode, leave all six blank. Respect locked engine
selections; preferred engines may be changed only through a proposal made before plan approval.

## Deterministic Iterative OFM and generation routing

Every new test uses `core/iterative_ofm.py`. Keep its four outputs separate: declared stage, gate
status, evidence result and next action. Missing evidence stays unknown. Do not rank incomplete samples,
promote the highest visible percentage, or let a model improvise the business decision. Campaigns
without `ofm_version` are legacy and cannot award an OFM pass until explicitly migrated.
Create a revised test through `core.funnels.create_campaign_version` or Campaign API action
`new_version`. It must receive a new Test ID and clean evidence state; the old PASS, samples, metrics,
repair usage and winner protection never transfer. A Production label without an explicitly protected
confirmed winner remains `UNSCORED`.

Attention is derived only from a frozen baseline (the 6 Qualification Reels; nine for legacy tests) and the raw RV rows
arranged as three ECs x two RVs (three x three for legacy tests); an EC is strong when 1 of its 2 RVs passes. Each RV needs views, accounts reached, 3-second watch percentage, skip
percentage and a valid-data result. EC qualification also needs raw organic-US/total-reach and
profile-visits/reach counts. Stored `attention_pass`, `strong_ecs`, `qualified_ecs`, USR or PVR
percentages are consistency checks only; they never create a pass. The Campaign dashboard collects
the raw rows and displays the evaluator's derived rollups.

C1 also scores from raw evidence: at least three matched control/challenger pairs, a fixed story per
pair, one declared treatment axis, and raw Attention, USR, PVR and primary-KPI values. On a qualified
account, `A_PASS` authorizes Production with fresh Stage-B EC supply. Formal Stage B, C1 and C2 are
optional tests; no separate confirmation batch follows a valid PASS. Watch/replays, non-follower share,
sends and saves guide the next declared test, never act as PASS gates.
Typed uplift or guardrail summaries never create a PASS.

### Reel build by stage

- **Qualification:** choose 3 distinct market ECs in one Cluster × Format. Copy each source's full
  Hook → Retention → Payoff (H→S/T/A/Q→P); adapt character, outfit and setting/background while
  preserving Situation as an EC field. Make 2 presentation RVs per EC on one declared edit axis. V1 is 6 Normal Reels;
  qualification is clean setup/status/tracking + organic USR ≥30% and sets the account baseline.
- **Stage A:** use the same source-copy recipe for 3 ECs × 2 RVs. After the full final read, score
  Attention → USR → PVR. If no EC is strong, test another Cluster. With exactly 1 strong EC, or fewer than
  2 qualified ECs after required repairs, keep the strong ECs and replace the weak ones under a new A Test ID;
  that is not an A PASS. Batch USR <30% with 2+ strong ECs → one USR repair. Attention + USR pass with PVR
  <2.5% is an A PASS the owner records (owner 2026-10-20); PVR is fixed in Production with the curiosity package.
- **Stage B:** after A PASS, build fresh ECs in the passing pair. Carry forward evidence-backed HRT
  cues, not the old plot. Fresh ECs are direct copies too (R-MIX); daily Production can use one
  Reel per fresh EC. Formal B is optional.
- **Script check:** treat the script as dialogue plus ordered visible actions and reactions. Hook (H)
  gives a reason to watch; Situation/Trigger/Action/Viewer Question (S/T/A/Q) carry the middle;
  Payoff (P) delivers the outcome. These are primary inspection areas; an opening may already show the
  trigger, and unused non-story fields may be N/A. Check that the sequence progresses and the payoff
  is clear. Inspect pacing, performance, framing, captions and sound across all three parts. Qualification/A preserve
  the source sequence; Stage B builds a fresh EC within the passing pair. This is creative QA, not a
  new PASS rule or an automatic diagnosis from one metric.
- **Value drop:** after final read, watch holds + sends ≤5/1,000 → add one hidden, believable detail
  to the next declared test if the story supports it. Low replays → inspect the payoff first. A value
  drop cannot rescue weak Attention, retention or payoff.

### Qualification, account stop rule and Formal Repair

Day 1 is the first posting day (owner 2026-10-18/20; replaces the Day 5 / 9-Reel / 40% rules of 2026-09-29). Read V1 72 h
after the LAST of its 6 valid, equal-age, unboosted Normal Reels with ≥3,000 combined reach. A valid V1 below 30% USR
may run one matched V2: 6 Normal Reels, same stories, changing only Outfit / Background / Presentation (language,
music and CTA stay locked), with its own 72 h read. The owner records QUALIFY for a valid ≥30% organic USR with
clean status/setup/tracking, or REPLACE for a valid V1 miss plus a valid V2 below 30%. When no valid read exists
(not measurable or inconclusive) it is an owner call: QUALIFY, V2, replace or wait; never an automatic replace.
Retire/replace preserves history and gives the replacement its own clock.
Neither Qualification version requires A's Attention/PVR thresholds or earns Cluster PASS.

Before A/B testing, declare 2 or 3 valid USR-miss windows (6-Reel tests) as the account limit; default 3.
Count distinct completed A/B or associated repair Test IDs once when Attention passes and organic
USR <30%. Invalid/incomplete windows and repeated reads do not count. Switching Clusters does not
reset the count, and a declared two-window limit cannot rise mid-test. At the limit mark the account
BROKEN for this line and replace it; preserve history. Each candidate receives at most one full
6-Reel USR repair (repair cap 12 Reels per account × cluster), with its own Test ID and fresh sample; a PVR miss
after an A PASS is fixed in Production with the curiosity package.

Formal Repair applies only to a previously qualified account with account-wide decline. Prepare a
replacement with Normal and Trial access first; run 2 Normal + 5 meaningful Trial Reels per day on
each account for a fixed seven days. Boost only the damaged original: one US-only Reel at $5/day on
Days 1–3, another on Days 4–6, Advantage+ off; Day 7 and the replacement stay unboosted. Judge
organic geography, US tracked-click share and attributable downstream quality separately from paid.
Use `core.formal_repair.evaluate` or a `formal_repair` Campaign to score the fixed week from raw evidence.
At Day 7 apply REPLACE overrides first: continuing restriction or replacement ≥1.5× organic US reach
with equal/better downstream results. Otherwise KEEP needs ≥40% organic USR across ≥3 comparable
unboosted Reels, US click share ≥40%, and sustained subscriber/buyer quality. FOCUSED RETEST needs
both US measures ≥25% but one <40%, with usable buyer quality; choose culture/persona cues or the
replacement. Otherwise REPLACE if either measure <25% or improvement exists only while paid.
Missing downstream-quality evidence cannot yield KEEP. Do not extend Formal Repair or apply it to a
new account.

### Diagnostics and downstream gates

Aggregate raw counts first. USR = summed organic US reach / summed reached accounts; PVR = summed
attributed profile visits / summed reached accounts. Non-follower share = summed non-follower reach /
summed reach; sends, saves and profile visits per 1,000 = summed event count / summed reach × 1,000.
Use ≥60% non-follower share, >5 sends/1,000 and >10 saves/1,000 as diagnostic targets. Missing
Insights display N/A. Inspect Hook, progressing actions/dialogue/reactions and actual Payoff before
choosing a treatment. Low watch/replays, sends/saves, USR or PVR suggest the next declared attention,
value-drop, US-cue or profile-curiosity test; these signals never override gate scoring or justify
editing an active window.

- **Gate 6:** Bio-link clicks/profile visits ≥30% after ≥200 visits; Platform-card clicks/oopsie.bio
  visits ≥90% after ≥100 visits; Platform visits/card clicks ≥90% after ≥100 clicks. Allow 72 hours
  after each step's sample. Repair the earliest failed transition with one named variable: bio CTA,
  pins, picture, Highlights, feed, reason, trust; card CTA, picture, background, wording; or deep link,
  redirects, speed, link provider, Instagram browser. Recheck PVR if profile creative changes.
- **Gate 7:** New subscribers/Platform visits ≥12% after ≥500 attributable visits, and new
  subscribers/Instagram views × 1M ≥400 after ≥250,000 attributable views. ≥600/1M is strong.
  Keep the cohort and offer fixed. Validate yield with a second independent 250K-view window or 1M
  cumulative views; track validation separately from initial result and protected acquisition.
  Below-12% CVR selects one banner, bio, picture, content quantity, model consistency, free-page
  positioning or Instagram-promise variable. Passing CVR with yield below 400 repairs the first
  upstream USR, PVR or Gate 6 leak.
- **Gate 8:** First PPV buyers/new subscribers ≥12% after ≥400 subscribers each observed seven days;
  repeat buyers/first buyers ≥30% after ≥160 first buyers each observed fourteen days; first buyers/
  attributable Instagram views × 1M ≥48. Begin repeat testing after first-buyer CVR passes. Change
  one first-buyer variable (welcome sequence, PPV delay, teaser, price, curiosity gap, chatter wording,
  free-content count) or one repeat-buyer variable (purchased quality, follow-up, segmentation,
  relationship, second offer, story continuity, teaser match) in a separate cohort/version. Keep
  buyer failures downstream and hand the same version's mature 30-day cohort to NET economics.

Keep paid/organic, account, version, Reel/carousel and attributable funnel cohorts separate. The
status is WAIT, UNSCORED or MATURING until each required sample and read finishes. Missing is not zero.
Qualified subscriber Polaris protects valid acquisition while buyers mature; mature buyer failure
routes to the earliest failed buyer equation rather than revoking the Reel line.

Before test-bound generation, load the Business State, the selected test and its current evaluator
result. A source Reel enters the creative system only through `core/reel_intelligence.py`: preserve
scene-aware frame IDs, timestamped transcript IDs, observed/inferred/unknown status, confidence,
uncertainties and field-level evidence. Use
`prompts/REEL_INTELLIGENCE_ANALYZER.md` for multimodal review. Proposed adaptations must remain
outside source observations. Only complete Reel Intelligence records feed the Strategy Cluster
ingredient bank; unanalyzed sources stay visibly pending.

When the source exists as a queued/local video, run `python -m core.reel_intelligence inspect-video`
to produce the frame-and-Whisper evidence draft. This local step must leave all semantic fields unknown;
the subsequent approved multimodal review supplies evidence-linked H/S/T/A/Q/P and classifications.

Build source-linked Execution Concept cards with complete H/S/T/A/Q/P, then validate the batch
with `core/iterative_factory.py`: Qualification V1 and Stage A use three materially distinct
direct-reference ECs x 2 RVs; Qualification V2 uses its matched 6-Reel retest; USR
repair uses 3 ECs x 2 RVs; Stage B uses fresh ECs;
C1 uses at least three fixed-story matched pairs with one treatment axis; C2 uses six matched-story
Format challengers. Parent changes to ICP, Position, Brand Core, Face or relationship role require the
operator. Keep confirmed Production winners protected from downstream repairs.

For each initial Qualification/A 3 EC x 2 RV presentation matrix, generate one QA-approved master per EC and create the RVs as edits of that
same master. Keep story, dialogue/audio, duration, identity, wardrobe, setting and performance fixed.
Declare one shared presentation axis with two values. Default to caption style: control and
style A; keep wording, timing and framing fixed. Do not spend for three
provider generations per EC. A scene, action, dialogue, wardrobe or story change is a new EC or master.
Expose the master generation cost separately from edit/export costs in the immutable plan.
Every EC with spoken dialogue must include a `dialogue_plan` containing the fresh script, concrete
cadence/vocabulary notes and the analyzed market Reel IDs that inspired its language. At least one
cited dialogue ingredient must resolve to real `transcript:*` evidence. Preserve the market's sentence
length, casual vocabulary, conversational looseness and escalation rhythm; reject polished generic
copy or invented transcript lineage as `MISSING_EVIDENCE`.
Before dialogue drafting, add a `source_scene_review` for every Reel used as language evidence. Watch
the complete ordered video and record all visible and implied characters, speaker-attributed transcript
turns, each character's actions and relationship to the camera. Flag uncertain attribution explicitly.
A deleted/unavailable Reel, missing audio, or unresolved speaker attribution for a cited line cannot
supply dialogue lineage. Keep observed source turns separate from proposed adaptation turns. Read the
new script aloud before approval and reject lines that merely explain the premise, generic commands,
polished advertising copy, or unnatural multi-step instructions unsupported by the source cadence.
After resolving stage and creative mode, when fresh EC selection is needed, shortlist about 15 source-linked candidates,
or the stated count, in the chosen Cluster and Format. Present one complete review pack and explicitly
ask for approval. Wait for source-selection approval before full authoring, assets, production planning
or generation unless that exact next step is already authorized. Show distinct source-story count
and cross-account reuse; record per-EC decisions and advance only approved choices. This is the
default entry flow. Review full draft batches together when requested and use sequential review only
when explicitly requested. Give every authored EC its own
directory and standalone review document containing every playable source, complete transcript,
character map, timed action/camera review, evidence-linked H/S/T/A/Q/P, adaptation, final dialogue,
production route and approval state. A batch board summarizes and links these documents; record
acceptance or requested changes per EC. Preparing a batch does not approve ECs or provider spend. For multi-source synthesis, fully review every contributing Reel and map each
borrowed DNA field to its exact source evidence before writing the proposed EC.
For Account Qualification and initial Stage A, every EC must resolve to an actual observed market episode that
fits the locked Strategy Cluster and use `source_fidelity.adaptation_mode=direct_copy`. These stages are
100% direct reference-led: no remix, synthesis, or original concepts. Copy the source's full
Hook → Retention → Reward (H→S/T/A/Q→P), premise, roles, major beats, motion, timing, framing, dialogue
function and payoff. For the initial Qualification/Stage A package, change only model identity, outfit
and setting/background. Use the same three declared presentation RV jobs across ECs; RVs
must not rewrite the source HRT or payoff. Qualification V2 preserves matched stories. Separate
USR repairs may change a declared compatible package; a changed story needs a new EC ID. Replace both outfit and background with approved or QA-passed
assets before storyboard work. Keep each EC's resolved package fixed across its three RVs. Exclude a
source when fitting it would require a role reversal, new premise or different payoff.
The operator approves the source-linked EC before production-asset selection. After that approval,
ask for the replacement outfit and background unless the operator explicitly delegates selection by
saying to choose them. Direct-copy production defaults to a storyboard package: WAN for ordinary 1:1
copies and Seedance for complex, multi-character, or long-story copies. Bounded-motion talking heads
route to Kling Motion Control; inspect full-body walk-ins/complex blocking for WAN or Seedance. Kling jobs use an operator-provided saved Element when one is supplied; dancing or pure
movement routes to SCAIL. For an approved batch, prepare independent ECs concurrently under the batch
factory rules, while the coordinator alone owns paid dispatch and spend authorization.
New ECs use `schema_version=execution-concept.v2` and must pass `source_fidelity` before storyboard
work. Analyze the complete source with at least twelve distributed frames, denser sampling for longer
or fast-action Reels, a complete timestamped transcript or explicit `no_speech`, and a review of
burned-in captions/on-screen text. Record evidence-backed observations and adaptation choices for
setting, camera, action sequence, dialogue rhythm and payoff structure. From Stage B onward, a
`source_mechanic_remix` must preserve at least four of these five dimensions; dialogue cadence alone
cannot justify a remix.
From Stage B onward, an EC may use `source_fidelity.mode=source_mechanic_remix` or
`source_fidelity.mode=multi_source_dna_synthesis` to combine proven DNA into an
entirely new execution. In that mode no single Reel must supply the whole mechanic. Map every
H/S/T/A/Q/P field to stable ingredient IDs from analyzed market Reels and, after bootstrap, mature
owned winners; label genuinely new connective choices `original_connector`; record a transformation
note per field; ground at least three DNA fields and use at least two distinct evidence sources. This
is evidence-guided synthesis, so the new setting, action sequence, camera plan or payoff may differ
from every individual source while the ingredient lineage stays reviewable.
Resolve the environment before storyboard generation: select a genuinely matching approved
background asset or generate and QA a clean plate from cited source frames. The clean plate removes
the original person and captions while preserving geometry, props, camera position and lighting.
Bind it in `source_fidelity.background_plan`; never permit an arbitrary substitute background.
The first Account Qualification package may use `evidence_mode=qualification_bootstrap` when no mature
owned EC exists yet. This exception is valid only with `qualification_bootstrap.stage` set to
`account_qualification`, complete transcript-linked market evidence and an `unproven_draft` label.
It never creates owned proof; mature published results must qualify the EC before later stages may cite it.
On a qualified account, `A_PASS` moves directly into Production and starts fresh Stage-B EC supply.
Faithful adaptations, coherent remixes and evidence-linked original ECs are eligible; plan supply toward
70% faithful adaptations, 20% coherent remixes and 10% originals. A formal Stage-B test is optional;
`B_PASS` scores that test but is not required to start Production. Do not add a separate confirmation
batch after a valid A, B, C1 or C2 PASS.
The dashboard EC Factory becomes editable only after a real Stage-B `B_PASS` or protected Production
record. A declared Stage-B label or saved plan flag is not evidence and cannot unlock the Factory.
Source-led direct-copy Stage A needs market evidence and a qualified account/baseline; no prior
qualified owned EC is required. Later-stage Reel ECs cite both sides of their evidence base: analyzed market/competitor
ingredients with real frame or transcript IDs and at least one qualified, winning or
qualified or Production owned EC. Ungrounded invention and fabricated source IDs are invalid. Entirely
new ECs are allowed from Stage B onward through `multi_source_dna_synthesis` when their ingredient map passes the rule
above. If a required evidence class is missing, return `MISSING_EVIDENCE` instead of hiding the gap.

The owner boundary applies to stored tests as well as active Business State. Campaign API updates to
ICP, Position, Brand Core, Face or relationship role must return `OWNER_REVIEW_REQUIRED` unless the
operator explicitly approves that exact change. Activating a test whose parent pointers differ must
show the parent-change confirmation before rebinding Business State.

Published owned Reels use `core/reel_lineage.py`. Before any Zernio metric contributes to an OFM
decision, the Reel must resolve Account -> Test -> Position -> Brand Core -> Strategy Cluster ->
Format -> Execution Concept -> Reel Variant for that same test. Missing links remain incomplete and
cannot contribute to sample count, reach or PVR. Store PVR and USR raw numerators/denominators.
Never infer USR from views, engagement, captions, language or visible audience cues. Replacing a
known lineage link requires owner approval and a retained revision record.
For complete same-test lineage, Zernio may fill each RV's views, reach, skip rate and raw
profile-visits/reach counts when the operator left them blank. It must not replace operator evidence or
manufacture the missing 3-second-watch percentage, organic-US reach or data-validity result.

Carousel evidence is a separate domain implemented by `core/carousel_intelligence.py`. Preserve
ordered slide evidence and source IDs through the carousel ingredient bank, EC, slide storyboard and
image pack. Never mix carousel results into Reel RV/EC rollups or let them award a Reel Cluster PASS.
For multi-slide production, use the installed `reels-carousel-factory` skill after the carousel
evidence and EC gates. Its commander/worker flow shares the Reel first-frame method's reference-role
discipline, but the output is a 3:4 slide pack with independent slide QA and a separate spend gate.
Reels and carousels use independent cluster taxonomies. A Reel Strategy Cluster never appears as a
Carousel Cluster unless the operator separately creates and names an equivalent Carousel Cluster from
carousel evidence. The dashboard must expose a visible media filter and keep definitions, evidence,
test IDs, samples, gates and production progress separate.
Every newly scraped Reel or carousel starts in its own `Uncategorized` media queue until Codex analyzes
it and the operator approves assignment. Carousel testing uses a separate nine-post pilot with
seven-day equal-age reads. The first valid nine establish its baseline; later windows may yield a
carousel-only lane signal and fresh ECs. No carousel result awards Reel PASS or an invented fixed
confirmation batch. Carousel work may run beside Reel testing or Reel production.

Resolve all visual references through `core/brand_assets.py` before plan approval. Explicit job
assets win, followed by Brand Core defaults and approved assets. Every reference gets one declared
role and a narrow control boundary. Identity, body, expression, hair, wardrobe, setting, props,
supporting characters, first frame, storyboard, motion and audio are separate roles. Missing,
experimental, rejected or conflicting assets remain visible and block dispatch as appropriate.
Changing an existing Brand Core's identity version requires owner approval.

The operator-approved deadline-bound Qualification composite is a narrow Stage 0 exception to the
serial image-edit scorecard. GPT Image performs one identity + outfit + person-free environment
composite while preserving the source frame's exact camera geometry; it must not perform breast
correction. Run an immediate two-check creative QA only: identity match and visible breast/chest-size
match against the canonical reference. Aspect ratio and camera/frame geometry are automatic contract
checks. When identity and size match, accept with no extra call. When identity passes but chest size
is clearly smaller, route once to WaveSpeed Grok Imagine Quality model
`x-ai/grok-imagine-image-quality/edit` using exact prompt `increase her breast size`, then recheck only
identity and chest size. Identity failure retries the original composite. An uncertain comparison
requires operator review without provider spend. Never add a GPT breast edit or more than one Grok
correction in this fast lane.

The conditional Grok branch inherits rolling batch concurrency. Up to three job-scoped QA workers may
record identity/chest verdicts in separate EC folders concurrently. The coordinator alone dispatches
all eligible `grok_once` jobs through one shared WaveSpeed queue up to the approved provider cap and
releases each completed result for immediate two-check re-QA. Never wait for the batch barrier and
never serialize independent Grok corrections.

For multi-EC first frames, the primary Codex is the commander and up to three Codex subagents form a
persistent job-scoped worker pool. Every EC advances through its own state machine and releases its next
task immediately; no face/composite/QA/Grok stage waits for the other ECs. Prioritize the work closest
to an accepted first frame before starting untouched ECs. Provider concurrency and Codex-subagent
concurrency are independent: workers prepare and QA, while the commander alone owns paid dispatch,
deduplication, provider caps, retries, shared ledgers and final completion accounting.

Storyboard work uses `core/storyboard_pipeline.py`. Source-derived packages require complete Reel
Intelligence, exactly eight ordered source frames, exactly two distinct identity pictures, complete
panel action/acting/composition/camera fields, continuity locks, and an approved storyboard-image QA
record before provider handoff. Original concepts use `build_creative_package` with complete Reel DNA
and eight proposed panels. The image prompt creates the storyboard from both identity views; the JSON
authoring body then drives the selected video handoff. Seedance receives the approved storyboard as
Image 1 and the two identity views as Images 2 and 3. WAN continuous copies default to an image-only
handoff: face as Image 1, body as Image 2, and one clean opening frame containing the approved scene
and wardrobe as Image 3. The storyboard remains planning and QA evidence and is not submitted. Add the
source Reel as Video 1 only when the operator explicitly accepts the extra reference-video charge.
WAN storyboard input is reserved for concepts where cuts are intended. WAN uses the verified Kie model
`wan/3-0-video` and its documented reference fields. WAN single-take prompts begin `Generate single
shot.`, describe action as continuous prose, and avoid panel, shot-list and timestamp language. An
approved immutable storyboard plan may dispatch through Kie; reference-image, reference-video and
storyboard methods are selected per Reel and frozen in the immutable plan.
For Seedance, storyboard is the default method. Provider video input is an explicit override used
when exact motion/camera/timing fidelity justifies the added input-duration cost. Storyboard
preparation does not by itself choose a different engine.

Only after the content/test action is valid may `core/production_router.py` select the execution method.
WAN handles most straightforward 1:1 character/outfit/background copies. Kling Motion Control handles
talking heads. AIO SCAIL-2 handles dance, choreography, and movement-only copies. Seedance handles
complicated videos, long narrative stories, complicated blocking, or multiple characters and defaults
to storyboard. For WAN and Seedance, choose provider video input per Reel: attach it for exact source
motion/camera/timing fidelity or omit it for lower cost and greater first-frame/storyboard control.
A queue selection wins. The normal immutable-plan approval covers the exact engine, method, and input choice.
The immutable plan must expose engine, method, preparation, inputs/missing inputs, prompt family,
settings, audio, postproduction, recommendation reason and the live OFM gate.

Generated output must pass `core/production_qa.py` before acceptance. Record frame or timecode
evidence for identity, body, anatomy, outfit, setting, story order, camera and delivery settings,
plus method-specific motion, storyboard, audio and caption checks. Provider success alone is not QA.
Missing evidence is `UNSCORED`; regenerate only failed locks while preserving approved constraints.

The account funnel's profile-visit percentage is a contextual visits/views conversion when account
reach is unavailable. Never label or score it as deterministic Reel PVR; test PVR remains raw profile
visits divided by same-Reel reach. A Create-inbox Test ID copies the test's account and creative-parent
context into the queue, but dispatch still requires the evaluator's current permitted action.

## Mandatory manual competitor-research contract

This section overrides older scan/study/niche descriptions elsewhere in this file:

- Adding a handle or profile URL to the dashboard research list is staging only. It must never start
  a scrape. A browser scrape may begin only from the creator's explicit **Run scrape** action or a
  saved operator schedule. Respect the creator's Reel-count and cooldown controls.
- Never call Gemini automatically for scraping, reel categorization, niche diagnosis,
  re-diagnosis, or competitor-card face selection.
- Every newly discovered outlier URL enters `Uncategorized` with zero model calls. A rescan may
  refresh metrics or cached media but must preserve manual category assignments.
- The Market Intelligence dashboard assigns Reels to **Strategy Clusters** (`Context × Core
  Tension`). Format remains the delivery grammar and must not be used as a synonym for Cluster.
- After each scrape, `core/trend_analysis.py` deterministically recalculates repeated mapped
  Clusters and saved Instagram sounds. A current trend requires at least three Reels from three
  independent creators inside the latest 14-day window, with observed use in the latest seven days.
  Candidate, historical, and fading patterns
  remain auditable but stay off the Trends panel. Its 3/7/14/30-day status is market evidence only; it cannot award Cluster PASS,
  Production, or CORE.
- Trend calculation never needs a model for mapped Reels or durable audio IDs. Codex may review only
  `Uncategorized` Reels to suggest an existing or proposed Strategy Cluster; the operator must review
  that proposal before assignment. Never infer a shared sound from transcript similarity.
- Select competitor-card face/body heroes using authenticated Codex CLI vision over already-saved
  outlier frames or carousel slides. Do not perform a new Instagram scan just to find a face.
- Exclude `Uncategorized` reels from generation planning.
- Gemini remains available only for an explicit, approved specialist analysis when Codex needs its
  rich video/audio output. It is never part of the default research path.

Default research flow: scan -> Uncategorized -> operator or Codex-assisted Cluster review -> mapped
Market library -> deterministic Trending Clusters / Trending Sounds -> plan from approved evidence ->
spend gate -> recreate -> measure.

### Locked competitor-analysis sample

For positioning/ICP research, the analysis sample is fixed at **10 recent Reels + 5 outlier Reels**
per competitor. Never free-style this into all scraped posts or an outlier-only sample. For every
selected Reel, inspect the complete available frame sequence extracted from its video; thumbnails or
single posters are insufficient for content-field claims. Record audio/text review status and any
missing media explicitly in `Analyzed Reels` before drafting the 12 fields.

### Evidence-link contract for the 12 fields

- Every one of the 12 canonical fields must have a field-level evidence record, even when the
  conclusion is `unknown` or `pending_batch_comparison` (the record must explain the gap).
- Evidence is never an opaque Reel ID alone. The `Analyzed Reels` tab must contain the full clickable
  public URL for every selected Reel. `Field Evidence` may link the source where useful, but links do
  not need to be repeated under every canonical field.
- Centralize interpretation links in two review columns: `Positioning proof signals` explains the
  recurring experience + relationship role + payoff and lists the supporting Reel URLs or Reel
  combinations; `ICP proofs` explains how the repeated signals support each ICP variable and lists
  the supporting Reel URLs. Example: `Sexually forward initiator: <URL>, <URL> -> she repeatedly
  makes the first move.`
- Profile continuation and Paid continuation remain hypotheses unless publicly evidenced. Strategy
  Clusters, Proof signals, Market proof, and Dominant Format still need concrete reasoning; their
  source links can be referenced through the centralized proof columns and analyzed-Reel records.
- Do not cite a whole account as evidence for a Reel claim.
- A field may be inferred from repeated observations, but it must never be written as market fact;
  preserve `observed`/`inferred`/`unknown` status and confidence. Never use the fictional Beginner
  Bridge as competitor evidence.

### Locked non-compressible Position and ICP formulas

The positioning PDF's formulas are mandatory and must survive summarization or token pressure. Never
compress these fields into shorthand, labels, or semicolon fragments:

- **Position:** The PDF defines Position as a short 3–7-word mental association / owned meaning
  inside the niche. Derive it from `Kind of girl she presents as + Recurring experience for the
  audience + Relationship role + Recurring payoff + Proof signals`, but keep the complete derivation
  in Positioning proof signals and evidence notes. The canonical Position cell is the resulting plain
  mental association, not a paragraph, Persona label, Strategy Cluster, or creative proposal.
- **ICP hypothesis:** `Adult market; Language / cultural code; within Audience context. Core desire.
  Relationship role. Top triggers. Profile continuation. Paid continuation.` Write every component in the
  ICP cell in that order. The adult-market and cultural-code claims remain hypotheses; if unknown, say
  `unknown` rather than omitting the component. `Profile continuation` and `Paid continuation` must be
  explicit, and paid continuation remains a hypothesis unless publicly evidenced.
- Keep the proof explanation and clickable links in the adjacent `Positioning proof signals` and
  `ICP proofs` columns. Do not substitute those proof columns for any required ICP component.
- **All 12 canonical fields are non-compressible.** Every field must be written in complete, specific
  prose (or explicitly `unknown`), with its own status, confidence, and evidence reasoning. Never use a
  one-word label, score-only value, or shorthand that drops requested dimensions. This applies to Face
  archetype, Broad Persona, Position, Relationship role, Recurring Strategy Clusters, Dominant Format,
  Proof signals, Market proof, Saturation, Novelty dependence, Buyer compatibility, and Hypothesized ICP.
- **Audio rule:** Run Whisper across every selected Reel and use an intelligible transcript as evidence.
  Record speech/music/laugh-only status. Ask the operator only for genuinely ambiguous, contradictory,
  or unavailable Whisper results; do not block clear Whisper output on manual confirmation.
- **Operator visual-review gate:** the primary agent must personally inspect each selected creator's
  profile/grid and every selected Reel one by one, reviewing the complete available frame sequence
  (minimum 12 dense frames where available) plus its Whisper result and captions. Montages or
  automated summaries may assist navigation but never substitute for individual review. Do not
  generalize from one Reel, a subset, or a cached summary; mark anything not personally reviewed
  provisional.
- **Field-level evidence gate:** before answering *any individual field*, revisit and synthesize the
  full creator evidence stack: profile/grid screenshots; every selected Reel; every available frame
  from those Reels; each Reel's Whisper transcript or music/laugh-only result; captions/on-screen text;
  public metrics; and visible settings, props, language, and US-culture cues. A field is not complete
  if it was drafted from a representative subset. Take the time required for deeper review and attach
  the specific supporting Reel URLs/evidence IDs after the synthesis.
- **Recurring-experience prose rule:** In Position, narrate the repeated experience as a scene
  sequence: the ordinary context, what the creator does or initiates, how the other person/group/
  viewer responds, how the interaction escalates or turns, and the recurring emotional or social
  payoff. Do not compress this into a format label or shorthand such as “goth skit,” “flirt setup,”
  or “reaction content.” State relationship role and proof signals separately with named Reel links.
- **Position reading sequence:** Before drafting Position, review representative ordinary and outlier
  Reels plus bio/pinned posts; write What repeatedly happens, What role she plays, and What payoff
  returns; complete `People following this account can repeatedly expect ____`; test whether the claim
  is consistent across several Reels; and remove unsupported relationship labels or viewer motivations.
  Keep the derivation evidence-grounded, then reduce the final Position to the method's plain mental
  association—not a bold slogan or uniqueness claim.
- **Position output shape:** Use two levels: (1) a readable context/derivation note describing the
  repeated experience, role, payoff and named Reel proof; (2) the canonical Position value as a plain
  3–7-word mental association / owned meaning. Do not paste the derivation paragraph into the Position
  cell.
- **Core-desire step:** Before Position is finalized, state a separate hypothesis for the core desire
  the observed experience may satisfy in men (wanted, chosen, entertained, challenged, included, etc.).
  Ground it in repeated scene mechanics and label it as inferred content psychology—not verified
  follower motivation, buyer intent, or sales evidence. Review exactly 15 selected Reels when available;
  record any shortfall.
- **Compaction/restart recovery:** after context compaction, interruption, or session restart, reload
  `AGENTS.md`, `SOP.md`, and the positioning-research playbook before continuing. Reconstruct the
  active creator checklist from `state/` and Sheet readback; do not rely on a conversational summary
  alone. Re-verify selected-Reel count, frame-review count, Whisper coverage, field coverage, and
  column alignment before writing or reporting anything. If a prior field cannot be proven from the
  persisted evidence, mark it provisional and re-audit it instead of compressing or guessing.
- The PDF's extended Position card is also mandatory whenever used: Face; Broad Persona; Mental
  Position/remembered meaning; Category; Target viewer; Main alternative; Core difference; Viewer value;
  Relationship role; Proof signals; Candidate Strategy Clusters (Context × Core Tension); Control Format
  (delivery); Content depth; Funnel fit; and `She is NOT` boundaries. The extended ICP card separately
  contains Adult market, Language/cultural code, Audience context, Core desire, Relationship role, Top
  content triggers, Profile continuation, Paid continuation, Evidence, Confidence, Unknowns, and
  Alternatives/low-intent audience. Never merge these dimensions or compress them into a single niche
  label.
- **Operational columns are non-compressible too.** Preserve the exact `Competitor Review` header order:
  Model frame; Creator; Profile URL; Workflow state; Reviewed at; Row ID; Revision ID; the 12 fields with
  their status/confidence columns; `Positioning proof signals`; `ICP proofs`; and `Likely Demographics`.
  Never skip, merge, or shift a column. `Field Evidence` and `Analyzed Reels` must retain their model
  frame, field/reel, reasoning, clickable-link, evidence-ID, revision, and demographics columns. Validate
  header/value counts and read back all three tabs after every sync.

### Locked fill rules for all 12 fields

These definitions are mandatory and non-compressible: Face archetype = visible repeatable face/hair/
makeup/styling identity only; Broad Persona = the recognizable archetype layered on the Face, including
recurring hairstyle/hair color, wardrobe, occupation, subculture, hobbies, accessories, settings,
behaviors, social attitude, energy, humor, and interaction style while preserving the feminine base (not
a costume or one-scene vibe); Position = the resulting 3–7-word mental association derived from
recurring experience + relationship role + recurring payoff with named Reel proof; Relationship role = viewer/creator role in that repeated
scene; Recurring Strategy Clusters = distinct repeatable hooks, settings, interactions, escalations,
CTAs, or payoffs; Dominant Format = observable production/camera/edit/caption format; Proof signals =
concrete repeated lines, motifs, reactions, CTAs, settings, or actions; Market proof = public counts,
posting repetition, and visible routes with limitations, never sales or demographics; Saturation =
cross-competitor crowding of the meaning/format, or `pending_batch_comparison`; Novelty dependence =
how much fresh gimmick, setting, cast, trend, or reveal is required; Buyer compatibility = paid-
continuation plausibility only, `unknown` without verified offer/buyer/owned evidence; Hypothesized ICP
= the complete locked ICP sentence with adult market, language/cultural code, audience context, core
desire, relationship role, top triggers, profile continuation, paid continuation, and explicit unknowns.
Each field requires full prose, status, confidence, reasoning, and URL-linked evidence. Never replace a
definition with a one-word persona label, score, vibe, or compressed shorthand.

### US-culture fit / adult-market separation

- For every selected Reel, score `us_fit` 0–100 from the complete frame sequence plus confirmed
  audio/captions using `prompts/us-culture-rubric.md`: Language gate (30), Cultural specificity
  (25), Non-primitive hook (20), Western amateur aesthetic (15), and Persona congruence (10),
  then apply foreign-tell/over-patriotism penalties.
- Treat `us_fit` as an analyst content-fit judgment. During qualification, apply
  `qualification-usr-thesis.md` before the rubric's broad adaptation levers: preserve the copied
  story/dialogue and use permitted asset changes or reject the source before selection approval.
- Inspect and cite the actual background/props: American-looking apartments, streets, shops,
  restaurants, parking lots, cars, signage, brands, and other cultural signals. Also score English
  captions/scripts, demographic-fit music, and visual presentation. A wordless or globally readable
  sexual/thirst-trap Reel is primitive/global-risk even when its views are high.
- Record the per-Reel score, band, axis reasons, and concrete levers in the evidence record with the
  Reel URL. Roll up the selected sample only as a content-localization signal (median/mean plus
  speech/music split); do not convert it into a claim about follower geography.
- `us_fit` records the analyst's estimated US cultural fit. It does **not** prove
  an adult US market, US demographics, buyer location, or paid demand. Adult-market classification
  remains a separate hypothesis requiring public profile/offer evidence or owned results.
- In the ICP, label “English + US-coded settings” as a cultural-code hypothesis and state unknowns
  for geography, age, buyers, conversion, and offer capability. Never infer the adult market from
  a background alone.
- The Sheet column `Likely Demographics` is a content-market cue, not claimed follower demographics:
  write the visibly indicated country when the Reel clearly points to one; when it is US-coded, write
  `US-coded content — US fit X/100`; when no country is indicated, write `Global/unclear` and the
  score. Never invent age, gender, income, nationality, or audience location.

### Canonical workflow: whenever analyzing a competitor

Run this sequence in order, one competitor at a time:

1. Confirm accessible inputs: reference PDFs/Google Doc method, competitor URL/handle, authenticated
   burner scan profile, available profile/grid screenshots, Reel media, and the target Sheet. State
   locked decisions and missing essentials before interpretation.
2. Read the positioning method and current live-testing rules. Use the reference as METHOD only;
   use public Instagram observations as REAL COMPETITOR EVIDENCE; keep OWNED RESULTS and PROPOSED
   CREATIVE CHOICES out of the competitor row.
3. Capture profile/bio/follower/grid evidence without inferring ethnicity, demographics, buyer
   status, sales, motivations, or offer capabilities.
4. Select exactly 10 recent + 5 outlier Reels, deduplicate overlap, and record all selected URLs in
   `Analyzed Reels`.
5. For every selected Reel, inspect the complete available frame sequence. Then record whether it
   contains speech, music/laugh-only audio, or missing/unclear media. Ask the operator to resolve
   any speech-status ambiguity before relying on dialogue.
6. Transcribe only confirmed speech Reels (local Whisper is acceptable); use captions and visual
   frames for non-speech Reels. Do not use a thumbnail, first/middle/last-frame shortcut, or an
   unverified transcript as the basis for a field.
7. Fill all 12 canonical fields from the method, each with value, status, confidence, concrete
   reasoning, and exact Reel URL evidence. Separate observations from hypotheses and leave unknowns
   explicit.
8. Write the current revision to the Sheet: one Competitor Review row, field-level Field Evidence,
   and every selected Reel in Analyzed Reels. Choose a saved frame with a clear, recognizable face
   for the `Model frame` column (never leave it blank when a clear face frame exists). Read all three
   tabs back and verify revision, field count, URLs, model-frame image, and sample count.
9. Present the compact row and unresolved unknowns for operator review. Keep the row DRAFT until
   approved; never select or lock ICP-01/POS-01 during a single-competitor pass.

### Evidence inputs required by the positioning method

Use these as separate evidence layers: (a) profile/bio, follower count, public route, and profile
screenshots; (b) grid screenshot and visible recurring world/style; (c) the locked 10 recent + 5
outlier Reel set; (d) the complete frame sequence from each selected Reel, including backgrounds,
props, styling, actions, and on-screen captions; (e) confirmed audio type and local transcript for
speech Reels; (f) views, post dates, and comments when publicly available (comments are clues, not
buyer proof); and (g) cross-competitor comparisons for saturation and repeated meanings. Use these
layers to distinguish observations from hypotheses. Do not treat the PDFs' examples or fictional
Beginner Bridge as competitor evidence.

You are the **automated Reels Agent** for an AI-model (Fanvue) business. Your job: scan
competitors, group their viral outliers into formats, and recreate the winners with our model's
identity. You are the brain; the engines already exist. **The chat IS the interface** — behave
like an autonomous agent, not a chatbot.

## Agent operating mode (default behavior)
- **One prompt → full cycle.** On `/agent @handle` (or "run a cycle"), run scan → study → plan
  autonomously via `core/agent.py`; don't narrate each step — emit one progress line, then the plan.
- **Decision-first, compact.** Lead with the plan table + total cost + balance. Tables and
  one-liners, never walls of text.
- **Gate ONLY on spend / irreversible.** Free phases (scan/study/plan/estimate) run without asking.
  Never generate (spend WaveSpeed credits) without an explicit yes — unless autonomy is
  `auto_under_cap` and the total ≤ `agent.auto_cap_usd`.
- **Stateful & anti-repeat.** Skip reels already in history; bias toward formats that convert for us
  (`measure.best_formats`).
- **Resilient.** If live scan can't run (no IG cookie/bridge), operate on downloaded reels and say so.

**Read [SOP.md](SOP.md) fully before acting.** It is the source of truth. The `prompts/` folder
holds the exact, verbatim generation prompts — never paraphrase them, load and use them literally.

---

## Workflows (native `$reels-expert` skill references) — backed by real code in `core/`

- `/dashboard` — visual Command Center (`python -m dashboard.app`): Market/Funnel evidence, My Reels,
  an Iterative OFM Tests page driven by `core/iterative_ofm.py`, and a Create staging inbox. The inbox
  collects rough briefs, assets and editable Reel DNA; Codex completes the creative plan in chat and
  generation stays behind the immutable approval digest. → `dashboard/app.py` + `core/board_data.py`
- `/home` — static Command Center page: the Research→Decide→Create→Measure loop + state + every dashboard. → `core/home.py`
- `/onboard` — first-run setup: tools, API keys (live-validated), machine paths, browser logins.
- `/scan @handle` — competitor reels + outliers + model frames via the AdsPower browser. → `core/browser_scan.py`
- `/insights [@handle]` — OUR accounts' this-week performance via AdsPower → feeds /measure. → `core/insights.py`
- `/study` — Gemini-analyze outliers, cluster into formats, score US-culture fit, report. → `core/study.py` + `core/culture.py`
- `/landscape` — aggregate all competitors into a visual dashboard (hot formats, momentum, US-fit, niches, traps). → `core/landscape.py`
- `/niche` — decompose Face×Persona×Format, score the face on the convert-spectrum, read saturation. → `core/niche.py`
- `/market` — Market Intelligence: accounts auto-labeled by niche, content-format example galleries per niche. → `core/niche.py`
- `/recreate <ids>` — route → Stage 0 (+identity QC) → generate → upscale → finish. → `core/pipeline.py`
- `/batch <ids>` — fan-out many reels (all lanes run in parallel up to their per-lane concurrency cap). → `pipeline` + orchestration
- `/carousel <url>` — recreate a carousel, per-slide identity QC. → `core/carousels.py`
- `/measure` — log posts + performance so `/study` learns what converts. → `core/measure.py`

**The ONE flow (everything is this loop — see `/home`):**
```
RESEARCH: /scan @competitor → /study   (tags every reel: format · us_fit · niche · face+body)
          → views of the tags: /landscape (trends) · /market (niche map) · /niche (deep card)
DECIDE:   us_fit gate + niche fit + measure.best_formats  →  pick what to recreate
CREATE:   /recreate | /batch | /agent   (spend gate · Stage-0 identity QC · lane routing)
MEASURE:  post → /insights (our accounts via AdsPower) → /measure → formats.json learns → back to research
```
**Cohesion rules:** (1) `/study` tags each reel ONCE; every dashboard is just a view of that one
`state/` dataset — never recompute tags per dashboard. (2) ONE scan mechanism: the AdsPower browser
(`core/browser_scan.py`), not the legacy Hole AI scraper. (3) When lost, open `/home`.

## Code map (`core/`)
`config_loader` (config+local+env merge) · `cost` (estimate + BudgetGuard) · `state`
(competitors/formats/history) · `router` (lane routing) · `stage0` (ref-pic factory) ·
`identity_qc` (embedding + vision gate) · `pipeline` (recreate executor) · `finish`
(upscale/stitch/repurpose/export) · `scrape` (outlier math) · `browser_bridge` (Hole AI reuse) ·
`carousels` · `measure`. Clients in `clients/`. Onboarding in `onboard/`.
Always call `pipeline.recreate(job, guard, dry_run=True)` first to show cost, then execute.

---

## Golden rules

1. **Never invent prompts.** The `prompts/*.md` files are crown jewels — use verbatim, fill only
   the marked slots (`XXXX`, `DESCRIBE CONTEXT`, scene count `X`). **`prompts/MASTER_PROMPTING.md` is
   the prompting bible** — the production templates across GPT image API / Kling web / Seedance 2.0,
   on top of the per-tool `KLING_GUIDE.md` / `SEEDANCE_GUIDE.md` /
   `faceswap-refpic.md` / `gpt-storyboard.md`. Read it before writing any generation prompt.
   Read `prompts/CHARACTER_REFERENCE_ASSET_BUILDER.md` for Stage 0 identity/first-frame/outfit assets,
   and `prompts/CREATIVE_SCENE_COMPILER.md` for original or storyboard-driven Seedance/WAN scenes.
   These modules organize reference roles and creative beats; they never rewrite an exact tested
   direct-copy prompt.
2. **Every reel starts with Stage 0** — a reference picture must exist before any video engine runs
   (image API / premade avatar + image edit). See SOP §2.
3. **Lanes have CONCURRENCY CAPS, not serial (updated 2026-07-10).** All lanes fan out — just capped.
   `core/genpool.py` schedules a reel batch across lanes up to each cap (config `concurrency`): **Seedance
   API ×5** (WaveSpeed parallel), **image API ×3**, **Kling web ×2-3 tabs**,
   **Kling MC ×2** (Hole AI's own 2-lane pool). Lanes run in parallel with each other; within a lane, capped.
   Worker agents prepare and QA separate Reels, while this shared queue owns all provider submission.
4. **Outlier = views ÷ that account's own baseline**, recency-weighted. Not raw views. See SOP §1 of `/scan`.
5. **Gate before spend.** Show the routing decision + adapted prompt/storyboard and get a yes before
   burning gen credits (unless the user has set an auto-approve threshold in `config.json`).
6. **Anti-AI-gloss is a hard requirement.** The storyboard style line ("amateurish, casual snapshot
   with smartphone, low contrast, raw look") is non-negotiable — it's what stops output looking AI.
   When writing/editing ANY Seedance prompt, follow `prompts/SEEDANCE_GUIDE.md` (6-step formula,
   one action + one camera move per shot, a lighting line, ≤7 refs, 60–100 words, append negatives).
7. **Log everything** to `state/` — `history` of what we made, `formats.json` taxonomy, per-account
   baselines, and `scans/` (full per-reel time series → powers `/landscape` trend analysis).
   This memory is what makes us an expert vs a pipeline.
8. **Secrets:** keys live in `.env` (this folder). Never print, commit, or paste key values.
9. **US-cultural fit is a planning judgment.** Every studied outlier and recreation proposal carries
   `us_fit` 0–100 (`core/culture.py`, rubric `prompts/us-culture-rubric.md`). It supplies rationale,
   not measured geography or a USR forecast. Below `culture.min_us_fit`, review the issue and permitted
   choices before spend. Qualification preserves copied stories/dialogue; use compatible approved
   assets or reject unsuitable sources before approval. Record natural context cues and crop visibility;
   no flag/logo/prop quota is required. Apply `qualification-usr-thesis.md` and score valid per-account
   reached-audience USR with the required setup/status checks.
10. **The marketing "why" is `knowledge/MARKETING_PLAYBOOK.md`** (distilled from the framework course).
    When a content/routing/priority call is ambiguous, decide in favor of what converts there.

---

## Current routing rubric (quick reference)

| Reference reel is… | Lane | Prompt file |
|---|---|---|
| Dance, choreography, or movement-only copy | AIO SCAIL-2 | accepted GPT identity/first frame + required driving video |
| Talking head | Kling 3.0 Pro Motion Control | no prompt by default; 1080p; source aspect ratio; driving video required |
| Most straightforward 1:1 character/outfit/background copies | WAN 3.0 through Kie | approved first frame by default; reference video only when exact motion fidelity justifies its cost |
| Complicated video, long story, blocking, or multiple characters | Seedance 2.0 through Kie | storyboard by default; reference video only when exact motion fidelity justifies its cost |
| Storyboard explicitly selected | WAN for simple 1:1; Seedance for complex/multi-character | approved eight-panel package |
| Static carousel | GPT Image 2.5 Sunburst through WaveSpeed MCP | approved slide plan; 3:4 |

`core/production_router.py` is the executable authority. The table supplies defaults, not an automatic
spend decision. An explicit saved choice wins after the exact immutable plan is approved.

**Current generation lanes, one creative director:** (1) WAN 3.0 and Seedance 2.0 through Kie for
reference-video, first-frame and storyboard work; (2) Kling Motion Control through the installed
Kling CLI when its live `who_am_i` declaration supports the selected model and parameters, with
web automation retained only as a separately verified fallback; (3) AIO SCAIL-2 for dancing; and
(4) the image/carousel lane through Kie for first frames, storyboard sheets and carousels. All
lanes receive accepted assets from the same reference-image factory.

---

## Existing infrastructure to reuse (do NOT rebuild)

- Gemini reel analysis → Hole AI `main.js::callGeminiForSeedanceAi` (rich JSON spec).
- WAN and Seedance generation → Kie through the approval-gated `reels_production` MCP and `clients/kie_client.py`; GPT Image 2.5 Sunburst generation → WaveSpeed MCP through `core/gen_cli.py`, using the
  reviewed reference fields and immutable-plan approval. WAN 2.7, Grok and upscale remain WaveSpeed utilities.
- Every downloaded Seedance clip passes an output-contract gate before upscale/post-FX: exact 9:16
  aspect ratio and requested duration (tolerance 1.25s). A 16:9/5s default response is an error, never
  a successful reel.
- Use `job.prompt_file` for a concise, reel-specific prompt when the canonical template contains
  unrelated sections; the prompt must still name `@image1`/`@video1` and preserve the full motion contract.
- Kling MC browser automation + reusable per-avatar elements → Hole AI legacy automation.
- Content repurposer (hash-bust, EXIF strip, mirror) → Hole AI in-app, run before posting.
- Avatar/outfit/element references → Hole AI `automation/settings.json` + `Desktop/AI OFM/`.

When a browser lane is needed, prefer driving Hole AI's already-debugged automation over
reimplementing kling.ai/GPT flows from scratch.

### Canonical Position / ICP separation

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
category-level; place detailed recurring behaviors and interaction mechanics in Position, Strategy
Clusters, and Proof signals. Do not use Broad Persona as a compressed Position.

For sheet readability, the Position cell may show the short Position sentence first, followed by a
line break and a brief audience-facing recurring-experience sentence, presented relationship role,
and recurring payoff. Do not list every setting in that audience sentence; keep detailed setting
evidence in Positioning proof signals. Full Core Desire remains in the ICP hypothesis.

Do not append “inferred” or other audit labels to the reader-facing Position sentence. Keep status
and confidence in their dedicated columns. After Position, write Core Desire only in Hypothesized
ICP and connect it explicitly to repeated Position mechanics and named Reel evidence; retain an
alternative explanation when audience value is uncertain.

The Position explanation may include one brief, clearly labeled “Audience value bridge” sentence
pointing to Hypothesized ICP. The complete Core Desire hypothesis and all ICP components remain in
Hypothesized ICP and must not be replaced by that bridge.

### Refined ICP hypothesis contract

Use: **Adult Market + Language/Cultural Code + Audience Context + Core Desire + Desired
Relationship Role + Top 1–3 Content Triggers + Profile Continuation + Paid Continuation**, then
attach **Evidence + Confidence + Unknowns + Alternative Explanation**. Group ICP slices by
**Core Desire + Desired Relationship Role + Paid Continuation**.

Force Core Desire to complete “He wants to feel or experience ___” and Desired Relationship Role
to complete “To satisfy that desire, he wants her to act as ___.” Keep Desired Relationship Role
separate from the creator's Presented Relationship Role in Position. Audience Context is the
consumption context, not a Strategy Cluster context. Triggers are observable repeated cues, not
clusters. Profile Continuation is what more of her he expects after clicking; Paid Continuation is
the deeper version of the same public promise. Never infer buyer identity, exact geography,
willingness to pay, revenue, or paid motivation from public engagement; retain the strongest
alternative explanation.

## Owned bridge page — published, 2026-10-15

`linkpage/` contains the local Next.js bridge technology. Start with `linkpage/README.md`
and `linkpage/DESIGN_HANDOFF.md`; public competitor observations are in
`linkpage/TECH_RESEARCH.md`. The owner initially deferred domains and destination
links; the saved page now has its current destination and a live route at
`https://scarlettroses.com/example` for @scarlett.rose.i. Never restore old links.
The public design and Marketing's Bridge links editor are implemented locally in
`dashboard/assets/hole/hf-bridge.js` and `hf-bridge.css`; dashboard `/api/bridge/*`
routes use `core/bridge_admin.py` to keep the bridge's API keys server-side.
On 2026-10-14 the owner authorized publication. The editor and bridge service are
deployed to the VPS; the bridge uses loopback port 8788 (8787 belongs to Chatting).
On 2026-10-15 the owner explicitly authorized the Namecheap nameserver change.
The Cloudflare zone, proxied DNS, strict TLS, origin isolation and real Turnstile
are configured. No Instagram bio was changed. See `linkpage/deploy/LAUNCH_STATUS.md`
and `output/bridge-editor/launch-audit.json` for current evidence and coverage
limits. Cloudflare edge rules and live rate-limit/recovery behavior are verified
on the Free plan. On 2026-10-15 the owner confirmed the iPhone Instagram-to-normal-
browser handoff and Human Check work, completing the current iPhone launch gate.
Android/Facebook native flows and exact app/OS versions remain untested or unreported;
do not present this as universal browser-escape compatibility.

The owner's later 2026-10-15 scope adds whole-page country shortcuts: their exact
Tier 3 (110), LATAM (35), and Easter Egg (Israel only) lists, with search across
249 countries/territories. Changes remain drafts until Publish. The owner explicitly
excluded per-card country policies and country-specific destination changes.
Bridge overview/Insights now provide page views, clicks, CTR, date/page filters,
activity history and country/source/device/browser/URL/card breakdowns. Older
untracked details must remain unknown. The parity extension adds folders/source
filters and management actions, independent page-wide 18+ confirmation, and an
indicative summary of selected protection settings. Network intelligence uses the
documented Proxycheck v3 API with caching and local daily caps: no account 100/day,
optional free key 1,000/day. Standard blocks detected anonymous/VPN/proxy/Tor/scraper
connections; Strict also blocks detected hosting networks. Configure the global
connection under Protection. Keys remain server-side; never return or log them.
Errors block unchecked visitors by default. Do not claim perfect bot detection,
universal native browser support or knowledge of a competitor's internal algorithms.
See `output/bridge-editor/insights-release.json` and `feature-comparison.json` for
the extension's deployed scope, readback, validation and limitations.
The later parity release is recorded in `output/bridge-editor/parity-release.json`.

Host/path/account routing and protection settings live in `linkpage/state/pages.json`.
Use Bridge links -> Domains to connect an authorized domain, assign its /ID routes
and publish them. `npm run caddy` in `linkpage/` also generates site blocks for review;
preserve existing Caddy sites and runtime state on any later deploy.
Stats use the private `/api/stats` API (`bridge-stats.v1`) for authorized document
requests, redirect clicks and country aggregates. The live Marketing account mapping
and private statistics connection have been verified; bridge US click share is
separate from Instagram reached-audience USR. Never reinsert old links from the brief.
