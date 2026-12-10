# OFM operating logic: every stage, every outcome (implementation map)

> **OWNER OVERRIDE (Dec 7, 2026 — Direct Stage A Standard; wins over ALL standalone Qualification / `R-QUAL` / `qual_bank` / `3 ECs x 2 RVs` / `RV2` rules below):**
> 1. **Standalone Qualification is RETIRED.** Setup complete goes straight into **Direct Stage A (`6` distinct ECs × `1`, ZERO `RV2` repeat variants)** using a known high-US setting/pillar.
> 2. **Stage A Pass Bar:** `2+` strong ECs (`>=1.5x` baseline) + `3,000+` reach + `>=30%` US (read 48 h after the last Reel).
> 3. **US Bands & Cross-Account Check:** `>=30%` US pass · `<18%` US instant fail (cross-account US check: same pillar passes on Account A + `<18%` on Account B -> auto-replace Account B) · `18-29.9%` borderline extends Stage A to `12` distinct ECs (`× 1`, still zero `RV2`).
> 4. **100% Originality & Scripts:** Footage & audio = `100%` original from Day 1 (`prompt_only` + native `wan3_0` voice + metadata strip + zero `RV2` repeats); Scripts = `100%` proven market copies until Gate 2 PVR passes, then unlock `30%` mined originals.
> 5. **Fixed 6-Pillar `(Format x Angle)` Split-Test Menu** (stops waiting on 1,568 micro-buckets):
>    (1) `Talking x Spicy Candour` (`wan3_0`) · (2) `Talking x Sweet Girlfriend Warmth` (`wan3_0`) · (3) `Talking x Playful Double-Meaning Tease` *(car / Snapchat bar, `wan3_0`)* · (4) `Meta Glasses 1st-Person POV x Personal Invitation` (`Seedance 2.5` / `Wan 3.0`) · (5) `3rd-Person / 2-Beat Skit x Double-Meaning Tease` *(incl. 1-on-1 Mic-in-Frame Interview)* · (6) `TOC (Text on Screen) / Visual x Tease or Warmth` *(5-7s + English hook + US cues)*.
> 6. **8 Carousel Pillars:** `Photo Dump`, `Real Locations`, `Real Events`, `Pet Animals`, `Photo Shoot`, `Collabs`, `Shock Factor`, `Fake News`.
> Any older text below referencing standalone Qualification, `R-QUAL`, `qual_bank`, `3 ECs x 2 RVs`, or `RV2` is historical archive only.

Sources: 20K guide (Macros 2–12, Gates 1–9), OFM Doctor, Fast Viral Reel Strategy Extraction SOP, Production Health
policy pm-001, and the owner's decisions. **Owner decisions win over the documents** (marked OWNER). Status column:
CODED = exists and runs · PARTIAL = exists but misses part of this logic · MISSING = to build.
Every action that changes a Test, a cluster, an account or spends money needs the owner's yes (or a signed rule); the Grok bots raise it (v169 audit; Dot is retired).

> **Owner rules (v169 audit, Vincent 2026-10-25; win over everything below for new tests):** 6 Reels = 3 ECs x 2 RVs
> for Qualification, V2, Stage A, repairs, Stage B and C2; Qualification and V2 need USR at least 30% (not 40%); an EC is
> strong when 1 of its 2 RVs passes (legacy 3 x 3 tests: 2 of 3); profile visits and organic US % are typed by the Analyst
> from Vincent's Pixel screenshots (Dot is retired); replace an account after 2 distinct clusters miss USR (not 3).
> Who does each step: `grok-team-rules` (The loop and its one owner).
>
> **Owner rules v180 (2026-10-26; win over everything below):** (1) Vincent 2026-10-26 12:19 ICT: "profile visits doesnt matter until Stage b". Stage A and its USR repair are
> judged on attention + USR 30% (qualified EC = strong + EC USR 30%) + 3,000 combined reach; profile visits are recorded
> and shown as evidence, never block Stage A; no `A_PASS_PENDING_PVR` / `PVR_REPAIR` in Stage A; PVR 2.5% and the
> funnel KPIs start at Stage B (Production). (2) Vincent 2026-10-26 12:23 ICT: "reach in qualification doesn't matter as long as it's not under 100 views". Qualification has no reach floor: a Reel
> under 100 views is `LOW_VIEWS` and does not count; too few counting Reels -> `POST_MORE_OR_REVIEW_ACCOUNT`; USR 30% decides.
>
> **Owner rule v183 (Vincent 2026-10-26 18:03 ICT: "if a good cluster 1 EC get atleast 30%+ thats a good US packages and good ECS and Cluster, so we could upgrade that"; wins over everything below):** Stage A (and its USR repair) passes with **1 qualified EC**
> (strong + its own USR ≥ 30%), not 2. `REPEATABILITY` fails only when no EC qualifies. Attention (1 strong EC, v187 setting, Vincent 2026-10-26 20:13 ICT), batch USR 30%
> and the 3,000 reach floor are unchanged; PVR stays evidence; Stage B and C2 still need 2 qualified ECs.
>
> **Owner rule v221 (Vincent 2026-10-28 19:42 ICT: "Nah we dont do PVR repairs actually"; 20:22 ICT: "build all of that ? nah we dont do pvr repair anymore"; wins over everything below):** there is **no PVR repair** at any stage: no `PVR_REPAIR`, `PVR_PENDING` / `pvr_fix_of`, Production PVR package or carousel V4 PVR package, and no `pvr_repair` Test is ever opened. PVR stays a read metric and the **Stage B gate (2.5%+)**. A PVR miss = `PVR_MISS` / `PROD_PVR_MISS` / `CAROUSEL_PVR_MISS` (Strategist): write the lesson, then the next source (fresh ECs) per the existing flow. The USR repair (Stage A, one) is unchanged. Older text below about a PVR repair, a curiosity package or `pvr_fix_of` is history.
>
> **v224 (Vincent 2026-10-28 22:04 ICT "Idk u decide lets close all the loops"; COS decided):** ICP desire = the market desire bank built from per-competitor reads
> (`marketing_competitor_reads` / `marketing_desire_bank`); each cluster carries its `core_desire` tag; the next-cluster
> pick shows desire + bank strength (owner-confirmed, unchanged). Model check minimum data: 30+ days AND 3+ distinct
> clusters tested, each with a 3,000+ reach read; all low -> `MODEL_SUSPECTED` for Vincent only. Tests are shown as
> `account · idea · date` + plain status (camp_00XX = internal id).
>
> **v225 (Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our grokbot systems"; model agreed 22:05-22:32 ICT; AMENDS v224):** the desire bank is a FIXED list of 3-6 core desires
> (Analyst proposes, Vincent approves); each cluster carries a desire tag + a POS tag (Analyst proposes, Strategist
> confirms); POS = a set of clusters judged on PVR from Stage A PASS clusters only; the model check needs POS-01 AND
> POS-02 failed + 30+ days + 3+ clusters at 3,000+ reach. Full rules in the v225 block below; view `marketing_desire_pos`.
>
> **Owner model v222: PVR / ICP / POS (Vincent 2026-10-28 ICT; wins over everything below):**
> - **ICP = the market's core desire.** We find it by grouping competitor Reels into clusters (20:49-21:01: "We ready
>   tracking desire from the market from ICP by analyzing competitors reels group and cluster to figure out the core
>   desires so by testing cluster we are testing the ICP desires and the positioning"). Testing a cluster = testing
>   that ICP desire + the Position (POS) together.
> - **Reel-level traits are set by the cluster, not PVR levers:** gaze to the camera, self-opinion talking heads and
>   similar traits come with the cluster and are never changed to fix PVR ("The reel stuff like gaxin to the camera
>   depends on the cluster so nah no control"; "A self opinion r talking heads").
> - **Low USR / US% = the Reel's USR package (Outfit, Background, Presentation), NEVER an ICP signal** (20:31: "if a
>   USR is low that becaose of the reels USR packages not icp"). A USR miss never counts toward ICP-02, POS-02 or any
>   parent review, and no lesson calls it an ICP miss.
> - **Low PVR across passing clusters -> POS-02 Positioning review** (the v221b trigger: 2 distinct clusters pass
>   attention + organic US 30%+, reach 3,000+ at equal age, both PVR under 2.5%). One cluster's PVR miss = the lesson +
>   the next source (v221).
> - **No separate ICP layer test** ("Nah we dont need layer 1 we fix layer 2"). The model (ICP / POS) is suspected
>   only after **30 days with enough minimum data** when PVR **and** all the other stats are low ("if after 30 days
>   with enough minimum data and we see pvr is low and all the other stst is low its obv the model"). Minimum data:
>   **30+ days AND 3+ distinct clusters tested, each with a 3,000+ reach read** (v224) **AND, since v225, POS-01 failed AND POS-02 failed** (Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our grokbot systems"; model agreed 22:05-22:32 ICT): then Next steps shows
>   `MODEL_SUSPECTED` for Vincent only (`marketing_model_check`). Nothing fires on it automatically: the Strategist drafts, Vincent decides; no bot edits
>   ICP / POS / Brand Core.
> - **v225 desire / POS / model system (Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our grokbot systems"; model agreed 22:05-22:32 ICT; wins over the v224 lines):**
>   1 ICP (ICP-01) -> a FIXED desire bank of 3-6 core desires (the Analyst proposes it from the competitor reads,
>   Vincent approves) -> many clusters. Each cluster carries TWO tags: desire (one from the bank) and POS fit (POS-01 /
>   POS-02). The Analyst proposes (`marketing_cluster_tags_propose`), the Strategist confirms
>   (`marketing_cluster_tags_confirm`); only confirmed tags count. The next-cluster pick shows both; Vincent confirms
>   (`marketing_next_cluster_confirm`, unchanged).
>   - Desire **validated** = 2 distinct clusters tagged with it pass Stage A. Desire **weak** (failed) = 3 distinct
>     clusters tagged with it parked on low attention after a fair test (qualified account, the full 6 Reels, 3,000+
>     reach). Low USR never counts against a desire (USR package -> USR repair). A weak desire stays in the bank marked
>     weak, never deleted.
>   - POS = a chosen SET of clusters that together say who she is (+ bio / grid / Stories to match). Judged on PVR only
>     from clusters that PASSED Stage A: **validated** = 2+ passing clusters at PVR 2.5%+; **failed** = 2 passing
>     clusters both under PVR 2.5% at 3,000+ reach, equal age (the v221b trigger) -> POS-02 review. POS-02 = a new
>     cluster set the Strategist drafts (`marketing_pos02_draft_save`) and Vincent approves; each cluster then runs normal
>     Stage A. Keep the active POS fixed while its clusters test.
>   - **Model suspected** (flag to Vincent only, no automatic action) = POS-01 failed AND POS-02 failed AND 30+ days AND
>     3+ distinct clusters tested, each 3,000+ reach. Early warning: low attention across all clusters and both POS sets.
>     ICP-02 probe unchanged (alternative-desire Reels beat ICP-01 by 1.5x reach at >= PVR, 3+ tagged Reels each side).
>   - One view: `marketing_desire_pos` (dashboard Positioning & ICP -> Desire / POS / Model, `#desire`). Decision cards to
>     Vincent (Weekly work, owner you) for the bank list, a POS-02 draft and the model flag; the Chief of Staff records
>     his own words (`marketing_desire_bank_decide`, `marketing_pos02_decide`, `marketing_model_flag_answer`). No bot
>     edits ICP / POS / Brand Core / the model.
>

## 0b. Owner rules 2026-10-20 (operating model)
| Rule | Logic | Status |
|---|---|---|
| Owners | Each live test card's move has an owner: decision -> CEO, account setup (FINISH_ACCOUNT_CHECKLIST) -> COO, production -> Producer, posting -> Publisher, reads -> Analyst (v169 audit), the 48 h clock -> waiting. A takeover (marketing_owner_assign) changes who does it, never the test | CODED (v124) |
| Failed qualification | No V2 and no owner question (R-QUAL-NO-V2, R-REPLACE-PROPOSAL, Vincent Dec 1): the machine records the fail, retires the account (reversible) and gives Elle one card to replace it. Any US package: no background changes: new rated outfits and obvious US cues added to the background (Vincent Nov 25) | CODED |
| Mode goals | Each portfolio mode's own goals use only that mode's metrics (Ramp-up: accounts qualified / created / roles, clusters tested, tests decided, ECs made; Steady: producing accounts, Normal / Trial Reels, ECs, views; Scale: NET, subs, buyers, whales, views, visits, clicks, producing accounts) | CODED (core/mode_goals.py) |
| Posting | The Publisher posts approved, QA-passed Reels from the server (marketing_reel_post); the live URL links to the Reel and its Test | CODED (v125) |
| Timeline | Plans and phase lengths (prep / posting / read) are pencil; real clocks win | CODED |
| Media | Videos kept while analysis needs them; owner-confirmed Storage delete after 14 days; Instagram embed afterwards | CODED |

## 0. Rules that apply everywhere
| Rule | Logic | Status |
|---|---|---|
| Read order | Attention → USR → PVR; judge a later KPI only after the earlier one passes | CODED (scoring + marketing_test_next_steps) |
| WAIT | Sample or read age incomplete → no verdict | CODED |
| INVALID | Gate 1 FAIL, Gate 2 recorded restriction, upload/production fault, undeclared change (analyzer flag) → fix and rerun the same version; not a creative fail | CODED (next_test verdict) |
| UNSCORED / not measurable | Missing US% because reach is under Instagram's geography threshold (OWNER: 100 reach, next_test.geo_reach_threshold) → owner call; never 0; never a fill-in reminder; excluded from averages (usr_measured = US% on ≥ 60% of reach) | CODED (v108) |
| Versions | Every batch/repair = new Test ID/version; old passes never carry over | CODED |
| Declared variables | "Keep ___; change ___; expect ___" before launch; observed changes outside it = UNDECLARED_CHANGE | CODED |
| Read age | 48 h after actual publication for Qualification / Stage A (owner 2026-10-26: "i think 48 hours are enough tbh", was 72 h; v177 `READ_AGE_HOURS`); 72–96 h accepted in Production | CODED |
| Lessons | Every decided Test gets a takeaway (skill test-lesson-analysis), then the cluster evidence is updated | CODED (skills + Today lesson task, v108) |
| Variables analysis | On request only, one Reel per EC; Qualification/Stage A local Codex, Stage B Gemini | CODED |

## 1. Macro 2 — research and cluster selection
Purpose: find recurring market patterns and pick which Cluster × Format to test.
- Reel Intelligence rows per source Reel (H, S/T/A/Q, P, Format/Persona/mechanism tags, candidate cluster). CODED (116).
- Cluster merge + evidence level (UNPROVEN → PROMISING → MARKET VALIDATED from the market; TESTING → CORE / ARCHIVED from
  our Tests) + primary role + seven criteria. CODED (levels, market proof, brand fit); PARTIAL (roles 3/11, criteria).
- **Choosing the next cluster for Stage A** (CODED — next_test.rank_clusters, shown with the free account slots):
  1. exclude ARCHIVED and clusters parked on this account; 2. prefer higher evidence (MARKET VALIDATED > PROMISING),
  Brand Fit High, ICP Fit; 3. balance the portfolio: 2–3 Character/Conversation + 1–2 Reach clusters; 4. respect the
  account's cap: max 3 active clusters, one challenger at a time; 5. owner-selected clusters (operator_selection) first.

## 2. Macro 3 — account setup and qualification

> Who decides (Vincent 2026-10-25, "Autopilot please"; v170): the autopilot decides QUALIFY / V2 / REPLACE under the
> signed rule R1 (overriding the flowchart's "never automatic"); cases R1 does not cover stay Vincent's call.
**Setup** (fresh account): handle + ID, verified email, 2FA, Professional/Creator, Insights readable (views, reach, skip,
geography, profile visits, follows), Zernio connected, 24–48 h warm-up. Missing → launch blocked. CODED (fresh_accounts);
CODED (v108: one fresh-account task, fewest missing items first, the others listed).

**Qualification V1** — OWNER: 3 source ECs × 2 RVs = 6 Normal Reels (docs 9), direct copy (only identity/outfit/setting
change), posted Day 1–2, read and decided **48 h after the last Reel is posted** (owner 2026-10-26; was 72 h) (OWNER 2026-10-19: 6 Reels take
~2 days to post, so no fixed day; while Reels are missing the last post is expected on Day 2); no reach floor (OWNER v180: each Reel needs ≥ 100 views to count, under 100 = LOW_VIEWS; too few counting → POST_MORE_OR_REVIEW_ACCOUNT).
Still no verdict when it is due → DECISION_DUE (owner call; incomplete data is inconclusive, never an automatic replace).
| Result | Condition | Next |
|---|---|---|
| QUALIFY | USR ≥ 30% (OWNER; docs 40%), clean status, tracking works | Tester role → baseline → Stage A |
| V2 | Retired Dec 1 (R-QUAL-NO-V2) | No second qualification version: a fail swaps the account (R-REPLACE-PROPOSAL). Any US package: no background changes: new rated outfits and obvious US cues added to the background (Vincent Nov 25) |
| REPLACE | V2 also < 30% | Stop posting, archive (keep history), create a replacement account (reuse Position/Brand Core/research) |
| Inconclusive | No complete valid read 48 h after the last Reel (sample/data incomplete) | OWNER call (qualify, V2, replace or wait); never an automatic replacement |
| Not measurable | Reach under IG's geography threshold | Owner call (QUALIFY/FAIL) recorded as "owner call — not measured" |
| WAIT | Sample/age incomplete before the deadline | Finish it |
Owner goal: ≥ 3 qualified accounts (bottleneck until met). CODED (decisions, bottleneck, not-measurable label).

## 3. Macro 3.5 — roles and baseline
- Tester until Stage A PASS; Production after A PASS; Production + Tester while a challenger runs. Max 3 active
  clusters per account; one challenger at a time; allocation frozen during a test window. CODED (roles; cap in rank_clusters).
- Baseline: the Test design's baseline size (OWNER: the 6 Qualification Reels for new Tests; Tests created earlier keep
  their own number) of comparable unboosted Reels at the 48 h read (Reels frozen at 72 h before 2026-10-26 still count) within 30 days; fewer = provisional; stale after 30 days →
  propose a fresh one. CODED (core/attention_baseline; Dot tools marketing_attention_baseline / _freeze, v107).

## 4. Macro 4 — Stage A (OWNER: qualify the cluster and find the working source ECs)
Size OWNER: 3 market-source ECs × 2 RVs = 6 Reels, faithful copies, one declared RV axis; ≥ 3,000 reach; 48 h.
RV attention = Views ≥ 1.5× baseline median (OWNER: Views) + skip ≤ 40% (OWNER) + reached/views ≤ the account's frozen baseline reached/views (baseline reach median ÷ views median; signed by Vincent 2026-10-25; replaces ≤ 60%) + valid.
Strong EC = OWNER ≥ 1 of 2 RVs. Qualified EC = strong + EC USR ≥ 30% (OWNER v180: EC PVR is evidence only).
A PASS = ≥ 1 qualified EC (OWNER v183 2026-10-26 18:03 ICT; was 2) + batch USR ≥ 30% + ≥ 3,000 reach (OWNER v180: no PVR gate in Stage A; PVR from Stage B). Budget per cluster per account: 6 + USR repair 6 =
12 Reels (OWNER v195, Vincent 2026-10-27 01:00 ICT "yes 12 now"; was 18: the PVR repair left Stage A 2026-10-26; keep-strong retries, max 2,
sit outside the cap; repairs, V2, Stage B and C2 use the Stage A design 3 ECs × 2 RVs; 3,000 combined reach).
Attention gate = 1 strong EC (OWNER v187, Vincent 2026-10-26 20:13 ICT; setting `state/test_design.json` stage_a.strong_ecs_for_attention).
Scoring, next action and the 12-Reel cap CODED.

| Attention | USR | PVR | Next action |
|---|---|---|---|
| ✗ most Reels, no strong EC | – | – | **Next cluster** (repairs need attention) |
| Strong EC(s) but 0 qualified (OWNER v183; "1 strong EC with attention ✗" can no longer happen at the 1-strong-EC gate, v195) | – | – | **Keep the strong/qualified sources, replace the weak ones** (same cluster, new A Test ID) |
| ✓ | ✓ | ✓ | **A PASS** → Production + Stage B with the winning sources; cluster → TESTING |
| ✓ | ✗ | any | **USR repair** (section 5) |
| ✓ | ✗ after repair | – | **Park the cluster on this account** → next cluster |
| ✓ | ✓ | any | OWNER v180: **A PASS** (PVR is evidence; it is judged from Stage B; A_PASS_PENDING_PVR retired) |
| ✓ (Stage B) | ✓ | ✗ | OWNER v221: **PVR miss** → write the lesson, next source (no PVR repair); counts toward POS-02 (v221b/v222) |
| ✓ | ✗ | any | **USR repair**; then USR ✓ = PASS · USR ✗ = park (PVR not judged in Stage A) |
| repair broke attention | | | **Reject the package**, keep the original as control; the repair is used |
| not measurable / reach < 3,000 at deadline | | | **UNSCORED / WAIT** → owner call |

## 5. Repairs (Stage A and Stage B)
**USR repair** (OWNER, both stages): keep the source ECs (story, dialogue meaning, timing), Cluster × Format, account,
cadence; change ONE declared US package for the whole batch: **Outfit, Background, Presentation only** (OWNER:
language/voice, music and CTA come from the source Reel and stay locked); from the positive USR library when one exists;
declare it under a new Test ID; regenerate as new RVs of the same ECs; repost; read at 48 h. USR ✓ with attention intact → PVR; USR ✗ → park; attention broke → reject the package.
**PVR repair: none** (OWNER v221, Vincent 2026-10-28): a PVR miss in Stage B is `PVR_MISS` = the lesson + the next
source; PVR ✓ = the Stage B gate passes.
One USR repair per candidate. Status: CODED. The USR_REPAIR step carries `proposal.draft`
(next_test.repair_draft): the SAME EC ids, 6 new RVs (3 ECs × 2, the Test design), what stays locked and what changes, the
marketing_test_variables_declare payload and a bridge_draft_job draft. Nothing is sent until the owner approves the
package; with no EC ids mapped the draft is `blocked` (lineage is never guessed).

## 6. Cross-cluster and cross-account rules
| Pattern | Meaning | Next |
|---|---|---|
| Same account: 2–3 valid batches pass attention, miss USR (different clusters) | Account problem | **Replace the account** |
| Same cluster parked on 2 accounts | Cluster problem | **Propose ARCHIVE** |
| Two distinct clusters pass attention + USR 30%+, 3,000+ reach at equal age, both stay PVR < 2.5% (no PVR repair, v221b) | Expression/Position problem | **Positioning review → POS-02** (all conditions true; Polaris never decides it); PVR 1.5–2.5% = below target, not rejection |
| All clusters on a previously qualified account decline / status restricted | Account health | **Formal Repair** (7-day mode, original vs replacement) |
CODED (next_test.portfolio_steps, formal_repair, positioning review data).
**Gate 2 — account health** (CODED, tracking_check.account_health): Instagram exposes no restriction flag, so the
signals are a reach collapse (last 3 Reels aged 72 h+ have a median under 20% of the earlier median, needs 5 earlier
Reels), a 0-view Reel, and the Account Status the COO records on Accounts → "Account Status". A signal = Today step
CHECK_ACCOUNT_STATUS; a recorded restriction (restricted / action_blocked / shadowbanned / disabled / suspended /
checkpoint) = ACCOUNT_RESTRICTED: the Test is INVALID and Formal Repair decides keep or replace.

## 6b. Parent pivot check: ICP, Position, Brand Core (pivot-check 2026-10-25; Vincent: "add that to the feedback loops")
Source: Drive "A.I OFM Marketing" (https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU),
modified 2026-10-21: **20K - NEW** = live test and pivot rules (POSITIONING REVIEW, ICP VERSIONING / REVIEW, STEP 25-28,
Gate 9); "Build ICP & Positioning" and "AI OFM Positioning - Theory + SOP" (STEP 13, Position Kill Contract) = method and
background. Where they differ (older Gate 5: under 1.5% PVR, 2,000 reach), 20K - NEW applies (2.5%, 3,000 reach).
A parent change is **never automatic**: the Strategist drafts, Vincent decides and freezes, no bot edits ICP / POS / BC.

| Trigger | Rule (doc) | Read in | Who |
|---|---|---|---|
| POS-02 Positioning review | 2 distinct clusters pass attention + organic US 30%+, reach 3,000+ at equal age, and both stay PVR under 2.5% (no repair step; OWNER v221b, Vincent 2026-10-28 20:32 ICT; CODED next_test.pos02_clusters: latest PVR-gated read per cluster); tracking / health pass; no repeatable winner or qualified Polaris contradicts. "Escalation trigger, not proof of cause" | `parent_review` position, `POSITIONING_REVIEW` | Strategist drafts, Vincent |
| Position suspect (STEP 27) | 3 distinct evidence-backed clusters all fail valid Stage A attention under the same Position (INVALID / account-distribution windows excluded). Review shared execution first | `POSITION_SUSPECT` (CODED 2026-10-25, next_test.parent_check_steps) | Strategist, Vincent |
| ICP-02 | owner rule 2026-10-14 desire test: 2 clusters, organic US 30%+, alternative-desire Reels beat ICP-01 Reels by 1.5x reach per Reel with at least the same PVR, 3+ tagged Reels each side | `parent_review` icp | Strategist drafts, Vincent |
| Economic retirement (Gate 9) | 2+ mature 30-day cohorts (or one large cohort + a clean controlled POS-02 comparison) below the owner's NET per 1M / margin minimum, same funnel, offer, chat, pricing and delivery, challenger materially better, repeated | `parent_review` economics (minimum **not set**: Vincent) | Analyst, Vincent |
| Creative scale (review signal) | cannot supply 3+ coherent clusters / 15-20 different episodes without identity drift; every Reel says the same thing; one gimmick; not enough Production volume | Strategist Routine D | Strategist raises |
| Market reality (review signal) | a competitor firmly owns the territory first; the position became generic because everyone copied it; segment too small; buyers now compare her with something new; she repeatedly attracts a different valuable audience. Novelty, saturation, decay = review only; one viral competitor month never | weekly watchlist comparison (Strategist Routine D; fresh scrapes wait for the AdsPower OK) | Strategist raises |
| Brand Core V2 | linked to POS-02 when the meaning changes, or a Persona / world reopen (STEP 26) after repeated valid evidence: qualified reach with weak profile curiosity, buyer mismatch across valid clusters, offer / audience change, production limit on identity continuity. Parked until Stage B | `LOOK_BRAND_CORE`, `parent_review` | Vincent |

**Protect:** one repeatable cluster at PVR 2.5%+ protects the Position; 400+ subscribers per 1M views protects it (repair
downstream); PVR 1.5 to under 2.5% = below target (run a challenger, not a reset). **Never** pivot on one Reel, one 6 / 9-Reel
test, one cluster, one Format, one account, wrong-country distribution, a weak bio / link / first PPV, one low week, a
competitor's viral Reel, a trend or operator boredom. Competitor evidence may earn a challenger a test; only owned results
validate or reject the Position. **Which field:** expression -> another recipe (keep POS-01); Persona / world -> Brand Core
version; remembered meaning -> POS-02 + linked BC V2; desire -> ICP-02; Face last. **After a yes:** restart Gate 3 / Stage A
under the new version; keep accounts, Face, old evidence and winners; an old PASS does not transfer.
**Cadence:** at every completed read; weekly before Friday planning (Strategist card `Parent check <date>: KEEP / REPAIR /
REVIEW`, read by the Chief of Staff at 15:00 New York); monthly review (25th-27th) "Review the niche and funnel" = a review of
evidence, never an automatic monthly pivot. **Pending Vincent:** the NET per 1M / margin minimum; any count of market copies
that should open a review (none set).

## 7. Macro 5–6 — Production and its health (Stage B supply)
Production = the A-passing pair on that account; unboosted Normal Reels; fresh ECs 70% reference-led / 20% remix / 10%
original; Trial reposts are labelled and never count as proof.
Production Health pm-001 (CODED): windows of 9 Reels; read 72–96 h; attention floor = window median Views or Reach
≥ 1.0× the frozen baseline (1.5× is only for qualifying a challenger); USR ≥ 30%; PVR ≥ 2.5%; one weak Reel = nothing,
one weak window = Watch, **2 consecutive weak windows on attention/USR/PVR = review**; at 40 Reels a new Production version.
| Review finding | Next |
|---|---|
| Attention floor missed twice | C1 on the weakest stories (hook/first frame/pacing) or replace those ECs |
| USR missed twice (some ECs) | USR repair on those ECs (same sources, new US package) |
| USR missed on every cluster of the account | Account health → Formal Repair |
| PVR missed twice | OWNER v221: `PROD_PVR_MISS` = lesson + fresh sources (no PVR package); low PVR on 2 passing clusters → POS-02 review (v221b/v222; reel traits are the cluster's, not levers) |
| USR and PVR both | USR first, then PVR |
| 3–4 completed ECs repeatedly miss USR/PVR | Diagnose account-wide vs cluster-only before repairing |
CODED: next_test.production_steps maps each review to its next action.

## 8. Stage B and C tests (OWNER: variables are iterated here, on the winning sources)
One declared change per test, against the saved control; keep individually qualified ECs even if a batch fails.
| Test | Size | Pass | Use when |
|---|---|---|---|
| Formal B (new episodes) | 3 new ECs × 2 RVs (OWNER sizing) | ≥ 2 qualified ECs + batch USR ≥ 30% + PVR ≥ 2.5% | Validate a new episode family |
| C1 (one hook/treatment axis) | ≥ 3 matched pairs (6 Reels) | ≥ 20% matched primary-KPI uplift; USR/PVR hold | Skip high / attention weak on a good story |
| USR package | as section 5 | USR ≥ 30%, attention intact | USR weak |
| C2 (new Format) | 3 ECs × same RV jobs in F2 | ≥ 2 qualified ECs; F2 median KPI ≥ F1 | A delivery/production opportunity |
Which variable to test next = the weakest signal: high skip → Hook/first frame; mid-video drop → S/T/A/Q; good watch +
low replays/sends/saves → Payoff (and one hidden value drop); USR → US package; PVR → no package (OWNER v221: lesson + next source).
Scoring CODED; the next one-change test CODED (next_test.one_change_test).

## 9. Gates 6–8 — funnel (only accounts in Production; links required from Stage A)
| Gate | KPI | Sample per version | Variables (change one) | Source |
|---|---|---|---|---|
| 6 Bio-link | bio link taps ÷ profile visits ≥ 30% | 200 profile visits + 72 h | reason to click, bio CTA, link trust, pinned Reels, highlights, picture, feed | taps = Instagram account insights `website_clicks` via Zernio (never bridge clicks); profile visits typed from Insights · CODED |
| 6 Card | bridge clicks ÷ bridge visits ≥ 90% | 100 visits + 72 h | card wording, card CTA, picture, background | Bridge · CODED |
| 6 Arrival | platform visitors ÷ bridge clicks ≥ 90% | 100 clicks + 72 h | deep link, redirect, IG browser, speed, provider | Stacked API · CODED |
| 7 Subscription | subs ÷ platform visits ≥ 12%; subs/1M views ≥ 400 | 500 visits + 250K views | promise match, banner, bio, picture, free page, model consistency, quantity | Stacked/Chatting API · CODED |
| 8 First buyer | first PPV buyers ÷ new subs ≥ 12% (subs observed 7 days); ≥ 48 per 1M views | 400 new subs | welcome sequence, first-PPV delay, teaser, curiosity gap, script wording, price, free content | Chatting API · CODED (v109: subscribers whose first subscription is in the window and whose 7 days passed; first PPV within those 7 days; withheld when Chatting lacks a subscription record for > 20% of the link's subs) |
| 8 Repeat buyer | repeat ÷ first buyers ≥ 30% (each observed 14 days) | 160 first buyers | PPV quality, continuity, teaser match, follow-up, segmentation, relationship, second offer | Chatting API · CODED (v106) |
Rules: repair the first failing transition only; never change winning Reels for a downstream problem; FBR before RBR.
Variables are listed in the order the server proposes them (`core/next_test.FUNNEL_VARS`). The 72 h clock starts when the
version's sample is complete. Funnel Tests are proposed only for accounts in Production; before that, Growth watches and
collects the sample. Bio-link taps (`marketing_funnel_kpis` -> `bio_link_taps`) are an account number: Instagram has no
per-Reel link clicks, so a qualification read's `link_clicks` stays empty unless the Reel's Insights shows it.

**Funnel loop (coded in core/next_test.funnel_steps, per Production account):**
1. A funnel Test is running → wait for its sample + reporting delay (or finish its setup / fix its tracking).
2. The last funnel Test lost (V2 below target) → revert to the control and propose the **next untested variable** of
   that step (variables tried in the order listed above; already-tested ones are skipped).
3. Otherwise walk the steps in order bio-link → card → arrival → subscription → first buyer → repeat buyer:
   passing steps are skipped; the first step below target **with its sample met** → propose a funnel Test (V1 = current,
   V2 = one variable changed, its sample); sample not met → collect more data (no test yet); a step that **passed
   before and dropped** → check the last passing route (links, redirect, page) before any copy edit.
4. A funnel Test that passes → lock that version; the next gate starts (Gate 6 → 7 → 8 → 30-day economics).
5. **Buyer steps are Chatting Tests** (`proposal.team = "chatting"`): first buyer tries welcome sequence → first-PPV
   delay → teaser → curiosity gap → script wording → price → free content; repeat buyer tries follow-up timing →
   teaser match → PPV quality → continuity → relationship → segmentation → second offer. Reels, profile and links stay
   as they are. Repeat buyers are judged only after the first-buyer step passes.

## 10. Macro 10–12 — economics and scale
Owned 30-day NET per 1M views (mature cohort) → required monthly views = $20,000 ÷ NET/1M × 1M → required Reels and
production accounts → check capacity, direct cost, contribution margin (owner-set limits) → one scale lever with a
rollback point; stop adding input to any account/pair whose gate falls below target. Polaris CODED; capacity
calculator and owner business limits MISSING (needs mature buyer cohorts first).

## 11. Carousels (separate lane)
Qualification carousels from the first post (profile coherence + early US evidence; one post = one observation;
not part of the Reel sample). Later pilot: 9 distinct EC posts, read at 7 days, Reach ≥ 1.5× carousel baseline →
USR ≥ 30% → PVR ≥ 2.5%; never pooled with Reels. CODED (carousel modules).

## 12. What is built (status 2026-10-25, connector v163)
Answered by the owner 2026-10-19: geography from 100 reach; PVR miss in Stage A → A PASS (v221: no PVR fix step; PVR is the Stage B gate); strong EC =
1 of 2 RVs; Stage B / C2 / repairs = 6 Reels; decision 48 h after the last Reel. Profile visits (per Reel in Insights -> Engagement -> "Actions after viewing", with bio link taps and follows) and organic US % have no
API: the Analyst types them from Vincent's Pixel screenshots (v169 audit). Bio-link taps are read automatically (Instagram account
insights `website_clicks` via Zernio, hourly). The team is the six Grok bots (Dot is retired; `grok-team-rules`).
Done: next-test recommender with every evaluator outcome routed, verdict wiring (INVALID / UNSCORED), USR/PVR and
Production USR repair drafts, 12-Reel repair cap (v195; was 18), task-engine fixes, FBR cohort, Chatting Tests for buyer steps, funnel
per-1M checks, Formal Repair / carousel lane steps, scale plan (needs a mature cohort), baseline tools, Gate 2 + Account
Status tool (marketing_account_health_record), lessons in new-batch briefs, bridge lineage guard, Today "Next steps" card.
Also done: Production Health review rows (new version at 40, account vs cluster diagnosis, PVR across clusters →
positioning), POS-02 trigger from PVR-gated reads (v221b; PVR repairs removed in v221), portfolio balance and one challenger at a time, Gate 1
reconciliation (RECONCILE_TRACKING). Still open: owner business limits for scaling (later, once 30-day buyer data exists).
See `dot-changelog` for what changed and what the bots must do differently.

## 13. Open questions for the owner
- **Q5** Business limits for scaling (minimum contribution margin, maximum cost per $1 NET, monthly capacity).

## 14. Feedback loops added 2026-10-20 (owner: "build all of it")
| Loop | Data | Check | Next step / use | Shown |
|---|---|---|---|---|
| Cost vs result | factory stage reports (cost_usd) + Test outcomes | cost per qualified / strong EC, per engine | budget and engine choices (owner) | Engine dashboard, digest, `/bridge/api/cost-outcome` |
| Source creators | EC source Reel → creator, read rows | attention pass rate, US% per creator | `brief_inputs.source_creators` | loops, digest |
| Posting time | Zernio feed (views at 72 h) | median by US Eastern slot vs account (3+ Reels) | `POSTING_TIME` / `POSTING_TIME_SPREAD` (advice) | next steps, digest |
| Month-1 renewal | Chatting (subscription payments) | renewed 25–45 days after joining (30+ due) | feeds NET / scale plan | loops, digest |
| Stories | typed daily from Insights (`marketing_story_read_save`) | week over week, missing days | `ENTER_STORY_READINGS`, `STORY_DROP` | next steps, digest |
All read-only except the stories save (owner tool). Modules: core/cost (bridge), source_yield.py, posting_time.py,
retention.py, stories.py; one read: `marketing_loops`.

## 15. Portfolio modes, automatic test cards and the rules of 2026-10-20 (OWNER)
- **Modes** (core/portfolio_engine.py):
  - **Ramp-up:** qualified accounts are below the standing pool target (goals.json `modes.ramp_up.pool_target`, 5).
    - The system gives Qualification cards to the gap = target - qualified - qualifying, readiest first (fewest
      missing launch-checklist items). Other Ready accounts wait as backups.
    - Every account that qualifies gets its first Stage A card.
  - **Steady:** the pool is full and Production is still filling.
    - An account stable for 1 week (every live cluster within target) gets START_NEXT_CLUSTER for the Strategist (recommends) and the owner (decides),
      up to 3 clusters. This is manual, like Stage B.
    - A failed or archived account lowers the qualified count, so ramp-up resumes by itself.
  - **Scale:** every Production account is 3/3 and stable. ONE new Qualification card at a time, toward the
    production accounts the $20K capacity calculation needs (Macro 11).
- **Goals by mode:**
  - Ramp-up: pool, qualifying, cluster tests, ECs made.
  - Steady: Production clusters live x/(accounts x 3), stable accounts, Reels a day (about 3 Normal + 1-2 Trial),
    fresh ECs a week.
  - Scale: NET against the monthly target, NET per 1M views, production accounts needed, funnel steps passing.
- **Automatic test cards** (core/auto_tests.py):
  - **When:** every hour and on every next-steps rebuild.
  - **Never** two cards for one account and stage, and never on archived accounts.
  - **Planned cards:** a real Qualification card needs the launch checklist (fresh_accounts). Until then the card is
    PLANNED (`plan:<profile_id>`). Its first step is "finish the account checklist" and it turns real by itself.
  - **Auto picks:** each card gets the top-ranked cluster (cards made in one run spread over the top 3) and the
    recommended USR approach as AUTO picks. The owner and the Strategist review them at the Produce step.
- **Step order:**
  - Qualification: checklist -> cluster -> USR approach -> produce 3 ECs x 2 RVs -> post -> wait 48 h after the
    LAST Reel -> read (pass: QUALIFY -> Stage A card; miss: one V2 -> replace; no valid read: owner call).
  - Stage A: cluster -> USR approach -> produce -> post -> wait -> read. **Read timing (owner 2026-10-25):** each RV is
    read at its own 48 h mark (`marketing_test_detail` -> `rv_reads`; `read_v1_at` = the first RV's read); the Test is
    decided 48 h after its last Reel (`decide_at`; provisional until every Reel is up). Stage B, C2 and repairs read the
    same way.
- **Rules (owner 2026-10-20):**
  - Replace an account after **2** distinct clusters pass attention but stay under 30% US (owner v151, code; confirmed by Vincent 2026-10-25 "yes 2", overriding the flowchart's 3; v170).
  - The Qualification read is due exactly **48 h after the LAST Reel** (72 h before 2026-10-26), with no Day 1 + N floor (release v121).
  - **No Formal Repair for a new account.** A restricted new account is an owner call: keep or replace.
  - **A PASS is decided on the batch.** Only ECs with their own US at 30%+ go into Production; the others stay as
    evidence.
  - **Keep-strong retries** (strong ECs but none qualified) do not count toward the 12-Reel repair cap. At most 2 per
    account x cluster, then the next cluster.
  - **Variables run:** offered on the competitor source Reels once the cluster and USR approach are chosen (before
    producing), and on our Reels after posting.
  - **Funnel:** when every variable on a step has lost (FUNNEL_ALL_LOST), the owner chooses a positioning review, or
    accepts the step and moves on.
  - **STABLE** = 1 week within target.
