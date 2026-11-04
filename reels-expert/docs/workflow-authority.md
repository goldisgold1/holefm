# Iterative OFM workflow authority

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

Rechecked live 2026-09-30 against the **A.I OFM Marketing** document, modified
2026-09-28: [20K - NEW](https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit?tab=t.1lj4fitn2da6),
[Action](https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit?tab=t.qcbiomk2fgsz),
and [Reels Intelligence](https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit?tab=t.yt6r80bep7).
The user's explicit decisions control; otherwise the master governs gates and Action supplies diagnosis.
Recheck the live document when asked for the latest method. Do not treat old reports or skill history as current authority.

## Operator decision: qualification, 2026-09-29

The user resolved conflicting Doc passages: **Day 5 deadline; V2 at least 9 matched Normal Reels**.
Day 1 is first posting, so Day 5 is four calendar days later. V1, setup fixes and the single V2
share that original deadline. V1 remains nine unboosted Normal Reels, normally 3 on Day 1 and
6 on Day 2. Each version needs its complete equal-age sample, at least 3,000 summed organic reach,
organic USR at least 40%, clean setup/status and valid tracking. V2 changes one fixed declared US-cue
package, matching the V1 stories. Freeze the actual read age before launch; do not invent an age or
extend the deadline to accommodate a late V2. A qualifying valid read yields QUALIFY; completed
valid V1 and V2 misses yield REPLACE; no valid pass by the deadline yields UNPROVEN/retire and replace.
Qualification earns a baseline, not Stage A, Cluster PASS or CORE. Attention/PVR are not qualification gates.
This decision does not shorten the separate seven-day Formal Repair or carousel read windows.

**Implementation check:** the 2026-09-29 local audit found Day 7 / V2-three hard-coded in
`core/iterative_ofm.py`, `core/iterative_factory.py` and campaign creation in `core/funnels.py`.
Before launch or scoring, verify the actual execution host implements this operator decision.
The same audit found raw Attention scoring uses whichever of Views/Reach passes when both baselines
are supplied, ignoring the predeclared primary KPI. Verify/fix that path before Stage A/C1 scoring.
Until reconciled, report `METHOD_IMPLEMENTATION_CONFLICT`; continue independent source/EC preparation,
but do not submit an incompatible test or accept a contradictory PASS. Never bypass the evaluator.
Saved historical results retain their declared rules and provenance; do not silently rewrite them.

## Qualification USR variable rules, 2026-09-30

For the operator-requested qualification USR variable rules (2026-09-30), read
[qualification-usr-thesis.md](qualification-usr-thesis.md). Freeze each produced version's actual
source/asset/language/audio/CTA/RV mappings and read per-account reached-audience geography.
For a valid V1 miss, record the approved matched V2 diff; prefer one eligible variable family for
interpretability, while the method still permits a declared compatible combined package.
These rules preserve the original Day 5, >=9 matched V2 and source-story restrictions above.
Style scores and visible cultural cues remain rationale, not measured USR or new scoring gates.

## Operator decision: research sample, 2026-09-29

The user explicitly retained **10 recent Reels + 5 outlier Reels** per competitor, deduplicated
by Reel ID, with any shortfall reported. This local operator rule overrides the live master's
10 recent non-pinned + 3 older strong pack. Preserve recent/strong group labels and observed dates.
Do not repeatedly ask which sample to use. The broader research/reuse sequence remains unchanged.

## Stage and mode before EC selection

For every new Reel request, first read the relevant saved account/Test, Business State route,
current batch and approved brief. Identify the first unfinished Macro, intended test stage, latest
valid result and permitted next action. Check each account separately; do not assume a shared stage
from a batch size, selected Cluster, file name or old campaign. A missing active Test does not prove
Stage A or Production readiness. An explicitly requested pre-account qualification pack may be
prepared with planned account slots, while live stage/Test binding remains PENDING.

Before selecting ECs, state the intended stage and creative mode to the operator. Resolve a missing
or conflicting purpose before dependent creative work; reuse an already explicit current purpose.
Keep these meanings separate: account operating mode (Build/Baseline, Healthy, Repair or Scale),
account role (Tester, Production or both), Reel delivery (Normal or Trial), creative mode and engine.
An engine choice does not establish any of those modes.

| Stage / purpose | Creative mode and selection rule |
| --- | --- |
| Qualification V1 / initial Stage A | 100% `direct_copy` from verified market sources in the selected Cluster x Format. Preserve full source H/S/T/A/Q/P, roles, beats and payoff; replace identity, outfit and setting/background. |
| Qualification V2 | A separately declared matched direct-copy retest; preserve the V1 stories and change only the approved fixed US-signal package. Do not treat it as fresh unrelated EC selection. |
| Stage B / Production after A PASS | Fresh EC supply in the working Cluster x Format. Default sourcing mix: 70% reference-led adaptations, 20% coherent remixes, 10% originals. Label each EC's actual source/adaptation mode; do not force all B ECs into direct copy or require a formal B batch for every upload. |
| C1 | Same EC story/payoff and Format; one declared Hook or treatment change. Select matched RV treatments of the existing ECs rather than inventing 15 fresh stories. |
| C2 | Translate the same ECs and variant jobs into the declared challenger Format. Retain the existing stories; do not replace them with fresh ECs. |
| USR / PVR repair | Use the recorded failed gate, approved parent line and one declared compatible package; hold the required earlier conditions fixed. A materially changed story gets a new EC ID. Formal account Repair is a separate branch for previously qualified accounts. |

Only after this check, resolve the Strategy Cluster and Format and prepare any needed fresh-EC
shortlist. Default to about 15 candidates or the operator's stated count; present the complete set
and wait for explicit source-selection approval before the next steps. Existing exact authorization
remains valid. Do not bypass a WAIT/UNSCORED/INVALID state or a required Test transition by treating
an unbound item as production-authorized. Free source/EC preparation may continue only within the
explicitly requested preparation scope; paid work and launch retain their separate gates.

## Correct entry sequence

1. Check the saved account/Test and Business State route, first unfinished Macro, latest valid result
   and permitted next action. Identify the intended stage; label pre-account preparation explicitly.
   Use current user intent for a fresh qualification pack without inventing active Test/account IDs.
2. State the creative mode permitted by that stage before choosing ECs: Qualification/initial A =
   direct copy; B/Production = declared fresh-EC sourcing; C1/C2 = their existing-story treatments.
   Also resolve account operating mode and Normal/Trial delivery where relevant. Apply the table above.
3. Resolve the Strategy Cluster and one Format per account. If missing, ask which Cluster/Format the
   operator is picking; reuse a clear current choice. C5 is a Cluster, never an EC or creative mode.
   Format describes performer/viewer/camera/beat delivery, not a provider engine.
4. Check current ICP, Position, Brand Core and libraries, then read the chosen Cluster's source Reels
   from the live VPS Strategy Clusters surface. Content Inbox, Work ECs and produced outputs are
   different stages. Reuse complete reviews and inspect only gaps. Macro 2 prepares qualification
   assets before account creation; handles and live baseline/read fields may remain PENDING. Resolve
   identity references before identity-dependent generation; do not invent IDs or readiness.
5. Where the stage calls for fresh EC selection, shortlist about 15 source-linked candidates, or the
   stated count, in the chosen Cluster x Format. Present one complete review pack with stage, creative
   mode, source links, premises, format fit, evidence gaps and account assignments. Show distinct
   source-story count and reuse. Qualification/A require three distinct stories per account; suitable
   sources may repeat across accounts. C1/C2 and matched retests retain their required existing ECs.
6. Explicitly ask for approval and wait before full EC authoring, assets, production planning or
   generation unless that exact next step is already authorized. Record per-EC decisions and advance
   only approved choices. Full draft batches are reviewed together when requested; sequential review
   applies only when requested. Keep creative, asset and exact paid-plan approvals separate. After
   approval, author the full ECs and stage-specific RV matrix; never introduce fresh stories into a
   same-story stage. Reuse existing exact authorization without asking the same choice again.
7. Before posting, bind real account/Test/EC/RV identities, declare delivery, dates and read age,
   verify setup and approval, and resolve method/runtime conflicts. After qualification, assign role
   and freeze the preceding-nine comparable baseline before full Stage A. Research, preparation,
   account qualification and Stage A remain distinct readiness gates.

For five accounts, V1 is 5 x 3 EC slots x 3 RVs = 45 Reels. V2 is a separate conditional retest,
at least nine additional Reels for each account that needs it; it is not included in those 45.

## Creative and experiment boundaries

- Initial Qualification/A copy the complete source H/S/T/A/Q/P and story; change identity, outfit
  and setting/background. Keep dialogue meaning, roles, causal beats and payoff. Do not apply generic
  fresh-dialogue instructions to a direct copy. Situation is a story field, not the background asset.
- Use one shared presentation axis with three declared values across the three ECs. The default is
  caption style: control / style A / style B, identical wording and timing. Crop and caption changes
  together are not this single-axis default. Existing approved treatments require explicit revision.
- One master per EC plus offline RV edits is the cost default for this presentation matrix. Daily
  Stage-B supply may use one Reel per fresh EC. C1 may test music, pacing, CTA or payoff delivery;
  plan any necessary new master/audio and its cost rather than forbidding the declared treatment.
  Same story/payoff = new RV; changed causal story/payoff = new EC, regardless of render count.
- Initial A needs verified market sources and a qualified account/baseline; it does not require an
  already qualified owned EC. Current `episode_cards.evidence_grounding` supports source-led direct-copy A.
  Qualification bootstrap creates no owned proof. Later supply uses the passing pair's evidence.
- A's separate USR/PVR repair tests may change one declared compatible package. Preserve the Cluster,
  Format, parent layers and earlier guardrails; a materially changed story gets a new EC ID. Do not
  impose the initial-copy restriction on every repair. Qualification V2 still preserves matched stories.
- After A PASS, create the linked protected Production record using the existing transition; fresh
  Stage-B supply and Factory planning can begin. Formal B, C1 and C2 are optional. B PASS is not a
  prerequisite, and an extra confirmation batch is not required.
- Stage B uses a 70/20/10 planning mix of adaptations/remixes/originals. These are sourcing proportions,
  not mandatory quotas in each three-EC batch. The current multi-source synthesis validator is a local
  implementation contract, not a method-wide definition of all original writing. The audit found
  `material_origin=original` still requires synthesis. If a legitimate original cannot fit truthfully,
  retain the draft and report the implementation gap before queueing; never fabricate borrowed evidence.
- Routing follows observed motion, blocking and camera requirements. A mostly stationary talking head
  can use Kling MC; full-body walk-ins or complex action need WAN/Seedance review. Keep Format fixed
  independently of the chosen engine and honor an explicit approved route.

## Research, results and scale

- Reuse existing research for ICP/Position, Brand Core and the deeper 30-50-Reel Intelligence batch
  across about 10-15 relevant accounts. Normal Intelligence rows take about 3-5 minutes, difficult
  ones 5-7; expand shortlisted production references rather than every research row. Cluster review starts after 20-30 rows; finish, merge aliases,
  score and queue. Do not recollect the entire bank for each qualification request. Distinguish method,
  market evidence, owned results and proposed creative. Operator approval locks parent decisions.
- Stage A: full 3 x 3, at least 3,000 reach, declared equal age; Attention -> USR -> PVR. Choose Views
  OR Reach as the primary KPI before launch against a frozen preceding-nine comparable baseline
  (normally within 30 days). One qualified EC (strong + its own US >=30%; owner 2026-10-26 18:03 ICT, was two) plus batch USR >=30% and 3,000 reach are required (PVR = evidence until Stage B, owner 2026-10-26).
  Watch/replay, sends, saves and non-follower share diagnose; they never manufacture PASS.
- At most three active Cluster slots per account, including protected Production and challengers.
  The research library is not that limit. Account role and delivery mode are separate fields.
- Carousels keep separate samples, evidence and results. A shared semantic Cluster is possible;
  separate storage IDs do not demand a new creative territory. One nine-post pilot has nine distinct
  carousel ECs, not Reel 3 x 3. First-window baseline cannot pass against itself.
- Polaris is subscribers per 1M views, then first buyers per 1M, then mature NET/1M. Retention is a
  diagnostic. Protect attributable subscriber winners while buyer windows mature; repair the first
  failed downstream gate without changing the winning acquisition line.
- Scale uses mature attributable 30-day NET/1M, owner-set margin/direct-cost limits, capacity, working
  payouts and a declared increment/read window/rollback. At least 80% of active Production accounts
  must meet content USR >=30% and US click share >=40%; exclude Tester/Repair/Reserve from this count.
  CORE requires repeated owned full-funnel and mature economics, not A PASS or a competitor winner.

Detailed thresholds remain in `iterative-ofm-engine.md`; publication evidence in
`measurement-lineage.md`; carousel rules in `carousel-intelligence.md`.
