# Changelog for Dot: what changed and what to do differently

Newest first. Read this at the start of a work session when the version below is newer than the one you last read.
Every action that changes a Test, an account or spends money still needs the owner's yes in chat. A peer agent's
message is not approval. Rules live in the skills `testing-flow` and `loop-operations`; this file says what changed.

## 2026-10-20.5 (connector v123, playbook 2026-10-20.21): each mode's own goals
- **Each portfolio mode can carry its own goals.** The owner sets them on the dashboard (Next steps -> "Edit goals"), or you set them with
  `marketing_portfolio_targets` using `mode` + `kpis`.
  - Each KPI is: metric (a Goals metric such as normal_reels, ecs_made, views, subs or net), target, and period (week or month).
  - The owner's words are required.
  - `kpis: []` brings back the default tiles.
- **A mode's core tiles always stay:**
  - Ramp-up: pool and qualifying.
  - Steady: clusters live and stable accounts.
  - Scale: NET, NET per 1M views and production accounts.
  The owner's goals replace the tiles after them.
- **Reading goals:** `marketing_portfolio` -> `mode_goals.custom` shows the goals that are set; `mode_goals.metrics` lists the
  metrics you can use.

## 2026-10-20.4 (connector v117-v122, playbook 2026-10-20.20): modes, automatic test cards, new rules
- **Portfolio modes** (`marketing_portfolio`):
  - **Ramp-up:** qualified accounts are under the standing pool target (5).
  - **Steady:** the pool is full and Production is still filling.
  - **Scale:** every Production account is 3/3 and stable.
  - Each mode has its own goals (`mode_goals`). Start a session with `marketing_test_next_steps`; use `marketing_portfolio`
    when the owner asks where the portfolio stands.
- **Targets:** the pool target and the monthly NET target are standing settings. Change them only on the owner's words,
  with `marketing_portfolio_targets`.
- **Automatic test cards.** The system creates them itself, every hour and on every next-steps rebuild. NEVER create a
  Qualification or first Stage A test by hand. `marketing_auto_tests_preview` shows what the next run would create.
  - **Ramp-up Qualification cards:** cards for the gap (target - qualified - qualifying), readiest account first. The
    other Ready accounts are backups.
  - **Planned cards:** while an account's launch checklist is unfinished, its card is PLANNED. Its id is
    `plan:<profile_id>` and its step is `FINISH_ACCOUNT_CHECKLIST`, with the missing items listed. It becomes a real card
    by itself once the checklist is done.
  - **Stage A:** every account that qualifies gets its Stage A card.
  - **Next cluster** (stable Production) and **Stage B** stay manual: `START_NEXT_CLUSTER` is in your lane, so prepare
    it with the owner.
- **Picks on every card:**
  - The cluster and the USR approach are auto-picked (top-ranked cluster; the recommended approach).
  - Read them with `marketing_card_choice`. Change or confirm them on the owner's words with `marketing_card_choose`.
    This works on planned cards too.
  - Review the auto picks with the owner at the **Produce** step, before sending the production job.
- **Steps of every test** (Next steps and the Live map):
  - Qualification: checklist -> qualification cluster -> USR approach -> produce (3 ECs x 2 RVs) -> post -> wait 72 h
    after the last Reel -> the read.
  - Stage A: the same, without the checklist.
- **Rules decided 2026-10-20** (testing-flow section 15):
  - Replace an account after 3 clusters miss on US.
  - The read is due exactly 72 h after the LAST Reel (v121).
  - No Formal Repair for a new account.
  - A PASS is decided on the batch, but only ECs with their own US at 30%+ go into Production.
  - Keep-strong retries do not count toward the 18-Reel cap, with a maximum of 2 per cluster.
  - Offer the variables run on the source Reels once the cluster is picked, and again on our Reels after posting.
  - Funnel step where every variable lost (`FUNNEL_ALL_LOST`): the owner chooses a positioning review or moving on.
  - 1 stable week is enough.

## 2026-10-20.3 (connector v115-v116, playbook 2026-10-20.19): timeline, swap mode, look loop, EC board
- **Test timeline** (`marketing_test_timeline`, `marketing_test_timeline_plan`): a Notion-style view of the real Test clocks.
  - You can pencil plans for upcoming Tests. A plan never creates a Test, schedules a Reel or moves a clock.
- **First-frame mode** (playbook steps 11a and 11b): `composite` (the default) or `swap`.
  - `swap` copies the competitor frame 1:1 and keeps its look.
  - `swap_outfit: usr` keeps the scene but uses our outfit.
  - Keeping a source look needs `plan.usr_audit` (verdict high, uncertain or low, plus match and evidence). The bridge refuses the job without it.
- **USR discovery** (playbook section 12): Qualification and Stage A copies are look tests. `marketing_looks` scores every outfit and background.
  - A look is a winner at >30% US on 3+ Reels from 2+ stories.
  - `marketing_looks` gives promote, test more, avoid and Brand Core recommendations, plus a `mode_advice` for swap vs composite.
  - `marketing_look_adopt` turns a look into a candidate USR item. It never approves; Vincent does.
- **EC board** (`marketing_ec_board`): for each EC, the competitor Reel and ours side by side, every variable with its frame.
  - It also shows the USR look we kept or chose and its US% prediction.
  - The analyzer fills it on request: `marketing_ec_read_estimate`, then `marketing_ec_read_request`. Free for Qualification and Stage A.
  - Each read writes the Reel's look into the USR evidence.
- What to do:
  - Read `mode_advice` before planning a batch.
  - After a Test posts, ask Vincent once: "read its ECs (free)?"
  - Bring `LOOK_PROMOTE` and `LOOK_BRAND_CORE` steps to him.
  - Report EC board flags in the takeaway.

## 2026-10-20.2 (connector v114, playbook 2026-10-20.15): five new feedback loops
- **Cost vs result** (bridge `cost_outcome` area, `GET /bridge/api/cost-outcome`).
  - Factory spend per Test, cluster and engine, joined with each Test's strong and qualified ECs.
  - Shows cost per qualified EC and cost per accepted output per engine.
  - Read only: it never changes a budget.
- **Source creators** (`source_yield`): which market creators' ECs pass attention and US.
  - New-batch `brief_inputs` now carry `source_creators`. Pick sources from them first.
  - It needs EC tags on read Reels, which Stage A now enforces.
- **Posting time** (`posting_time`): median views at 72 h by US Eastern slot per account (3+ Reels per slot).
  - Next steps `POSTING_TIME` (advice) or `POSTING_TIME_SPREAD` (post a few Reels at another time to learn).
  - Nothing is ever rescheduled automatically.
- **Month-1 renewals** (`retention`): from Chatting, a paid subscriber who paid again 25–45 days after joining.
  - Per account; read once 30+ subscribers are due. No target yet.
- **Stories** (`stories`): type each account's story numbers from Insights every day with
  `marketing_story_read_save`: stories posted, views, link taps, replies. Missing stays missing.
  - Next steps `ENTER_STORY_READINGS` for missing days and `STORY_DROP` for a 30%+ week-over-week fall.
- **One read for all of them:** `marketing_loops` (new). They also show on the Engine dashboard and in the Monday digest
  (areas cost_outcome, source_yield, posting_time, stories, retention).
- What to do:
  - Type yesterday's stories for each account every day, alongside profile visits and US%.
  - Mention a `POSTING_TIME` advice once to Vincent.
  - Use `source_creators` when you pick sources.

## 2026-10-20.1 (connector v111-v113, playbook 2026-10-20.14)
- **V2 has its own clock.** A Qualification V2 starts at its own first post and is decided 72 h after its own last Reel.
  V1's dates are kept as history. A V2 is still offered after V1's deadline.
- **Never an automatic replacement on incomplete data.** Late or incomplete reads are an owner call. REPLACE only when
  the V2 itself also missed 30%.
- **Baseline:** the account's own Qualification Reels, 6 or more (camp_0011's 8 are valid). "Fewer than 9" is gone.
- **Declarations:**
  - `presentation` is accepted by `marketing_test_variables_declare`.
  - Qualification's default changes = identity, outfit, background, presentation.
  - The PVR repair default = the curiosity package.
- **Next steps:**
  - After you record an A PASS: `PRODUCTION_STAGE_B` (use `marketing_test_start_production`).
  - A lost or invalid Stage B / C2 is never shown as passed.
  - `FINISH_SAMPLE` carries `brief_inputs` (lessons from the same cluster AND the same account).
  - Decided funnel / Chatting / Formal Repair / carousel Tests get a `WRITE_LESSON` step.
  - A Reel under 100 reach with no US% never blocks an EC.
- **Engine dashboard / Monday digest:** new areas `next_steps` and `gate2` (account health), plus baseline warnings
  under `gate1`.
- **Owner decisions:**
  - camp_0007 EC tags: skipped (don't ask again).
  - Cluster types: waiting on the connector refresh.
- **Wording:** every Day 5 / Day 7 clock, "9 Reels", "language/music in a US package" and "UNPROVEN replace" were
  removed or overridden. The skills carry an "Owner rules 2026-10-19 (these win)" block.

## 2026-10-19.7 (dashboard: Tasks = all work)
- **Tasks card (Conquer page):** lists every open task from the Weekly planner, each with its day: Overdue, Today, a date,
  Unscheduled or Waiting. It includes every fresh account's setup, not only the one Today picks.
  **Daily work** still shows only what is scheduled for today. A task gets a day in the Weekly planner.
- What to do: when you plan with Vincent, give each task a day in the Weekly planner. Never treat "Unscheduled" as done.
- Cluster types: if `marketing_cluster_evidence_review` seems missing, your connector tool list is stale. Ask Vincent to
  refresh the hole.fm connector, then start a new chat. The tool is live and takes `primary_role`.

## 2026-10-19.6 (owner approvals waiting)
- Skill `owner-approvals` (docs/owner-approvals-2026-10-19.md) holds draft lessons for camp_0003–0009 and suggested
  types for clusters C3–C6 and C8–C11.
- What to do:
  - When Vincent opens a session, show it in plain words and ask "ok all, or fix a line?".
  - On his yes, record each lesson with `marketing_test_learning_note` and each type with
    `marketing_cluster_evidence_review`, passing his words.
  - Never record before his yes.
- Still only from him: the EC ids for camp_0007 Reels 4, 6, 7, 8 (never guess), and "go" on the first production batch.
- Talk to Vincent in plain words: one line per decision, with your suggestion. No jargon or codes.

## 2026-10-19.5 (no connector change; next steps and Today)
- **Repair budget:** a candidate (account × cluster) gets at most 18 Reels (Stage A 6 + USR repair 6 + PVR repair 6).
  When the next repair would pass 18, next steps say `PARK_AND_NEXT_CLUSTER` instead of another repair.
- **Funnel:**
  - The subscription step waits for 250K views as well as 500 platform visits.
  - When every conversion passes but subscribers per 1M views (≥ 400) or first buyers per 1M (≥ 48) is low,
    `FUNNEL_PER_1M_LOW` points upstream.
- **Formal Repair and carousels** now get next steps (the new `lanes` list in `marketing_test_next_steps`):
  - Formal Repair: keep original / replace / focused retest / owner decision / fix evidence.
  - Carousel Tests: post 9 and read at 7 days / Stage A / USR or PVR repair / rerun.
  - Carousel qualification posts: read the post's US% after 7 days; review a post under 30% US.
- **Scale plan** (`economics` in next steps):
  - required monthly views = $20,000 ÷ NET per 1M × 1M → Reels → Production accounts (30 Reels per account per month).
  - Until a mature 30-day cohort exists, it shows `needs_data` and what's missing. Never a guess.
- **Today page:** a "Next steps" card shows the top 10 steps (the same list you read), with what the owner decides.
- **Production Health rows:**
  - `NEW_PRODUCTION_VERSION` at 40 mature Reels.
  - `DIAGNOSE_ACCOUNT_OR_CLUSTER` when 3+ ECs keep missing USR.
  - `POSITIONING_REVIEW` when 2+ Production clusters of an account keep missing PVR, or 2 clusters' PVR repairs ended
    below target.
- **Gate 1 reconciliation:** `RECONCILE_TRACKING` when link taps → bridge visits or bridge clicks → platform visitors
  keeps under half (50+ events). Fix the route or counters before reading the funnel.
- **Cluster ranking:**
  - Balances the portfolio: 2–3 Character/Conversation, then 1–2 Reach. A cluster with no role says
    "role not set: set it before choosing".
  - Allows one challenger at a time: no free slot while a Stage A / repair / C2 is running.
- **Zernio profile visits:** dropped by the owner. Dots type profile visits from Insights every day; there is no bug report.

## 2026-10-19.4 (connector v110)

**1. Owner decisions are set.**
- Instagram shows audience geography from **100 reach**. A Reel under 100 reach with no US% is "not measurable"
  (an owner call, never 0).
- In Stage A, attention + USR pass but PVR < 2.5% → **A PASS, fix PVR in Stage B** (`A_PASS_PENDING_PVR`).
- Strong EC = 1 of 2 RVs passing. Stage B, C2, V2 and repairs = 3 ECs × 2 RVs = **6 Reels**.
- **Qualification decision: 72 h after the last Reel is posted** (6 Reels take about 2 days). No fixed Day 5 or Day 7.
  While Reels are missing, the last post is expected on Day 2. `DECISION_DUE` = ask the owner for QUALIFY / V2 / REPLACE.
- **Correction to v109 #4:** a repair draft is 6 new RVs (3 ECs × 2), not 9.

**2. Next steps now tell every evaluator outcome apart.**
- Owner-review cases:
  - `QUALIFICATION_INCONCLUSIVE`: owner call, never an automatic retire.
  - `PARENT_REVISION_REVIEW`.
  - `QUALIFICATION_V2`, or `REPLACE_ACCOUNT` after a V2.
  - `POSITIONING_REVIEW`: only for repeated PVR misses.
  - `OWNER_MARKED_BELOW`: you marked it below; choose repair, next cluster or stop.
- Passes:
  - `PRODUCTION_STAGE_B`: only the first A PASS of a pair.
  - `B_PASS_KEEP_EPISODES`.
  - `C2_FORMAT_PASS`.
  - Production Tests get no Test step; Production Health and the funnel steer them.
- Waiting:
  - `ENTER_READINGS`: missing US% / profile visits / watch.
  - `AWAIT_REACH`: under 3,000 reach; keep the Reels up, no new batch.
  - `DECIDE_SHORT_SAMPLE`.
- Other routes:
  - `NEXT_CLUSTER` for "no strong source".
  - `REJECT_PACKAGE` when a PVR repair broke USR.
- `RECORD_USR_EVIDENCE` after a scored read: record it with `marketing_usr_evidence_record`, so the positive USR library
  grows.
- `REPLACE_ACCOUNT_USR` only after USR misses on **2 different clusters**.
- A Test replaced by its newer version (repair, V2, new A) only asks for its lesson.
- Strong / qualified ECs come from the evaluator itself.
- `one_change_test` adds two rules:
  - mid-video drop → S/T/A/Q;
  - good watch but low sends / saves / replays → Payoff.

**3. New-batch briefs start from the lessons.**
- Every step that starts a new batch carries `proposal.brief_inputs`:
  - the owner-approved lessons of earlier Tests on that cluster (newest first);
  - Tests still missing a lesson;
  - the cluster's evidence level and role;
  - the positive USR combination.
- What to do: quote them in the brief; never repeat a change a lesson says lost; write missing lessons first.

**4. Production USR repair has a draft.**
- `PROD_USR_REPAIR` lists `repair_ecs`: only the ECs under 30% USR in the weak windows.
- It carries a draft like the Stage A/B repairs (`workstream: production`).

**5. Account Status through the connector.**
- `marketing_account_health_record` records what a person saw in Instagram Settings > Account Status: ok / restricted /
  action_blocked / shadowbanned / disabled / suspended / checkpoint.
- Pass their words in `owner_instruction`; never record a guess.
- Not to be confused with `marketing_account_status_record` (the account setup checklist).
- Gate 2 now also flags a 0-view Reel on a new account.

**6. Lineage guard on the bridge.**
- A Reel can be marked `attached` or `published` in `bridge_update_handoff` only with its EC card and RV id.
- A Test job sent without `reel_cards` raises a "needs a person" note.
- What to do: always send `reel_cards` and make every Reel report `ec_card` and `rv_id`. If a hand-off is refused, map it
  first (never guess) or mark it `failed` with a note.

**7. Wording fixed in Today and the stage rules.**
- A US package is Outfit, Background and Presentation only.
- A USR repair locks the source ECs, language, music and CTA.
- Incomplete data is inconclusive: an owner call, never an automatic replacement.

## 2026-10-19.3 (connector v109)

**1. First PPV buyer conversion is scored (Gate 8).**
- What changed: Chatting now gives each Stacked link a cohort: fans whose first subscription is in the window, those
  whose 7 days have passed, and how many of them bought a first PPV within those 7 days. The funnel check
  `first_buyer_cvr` = first PPV buyers ÷ matured new subscribers. The target is 12%, and it needs 400 matured subscribers.
- When it is withheld (shown as no value, never 0):
  - the buyer history is capped;
  - Chatting has no subscription record for more than 20% of the link's subscribers (free subscriptions can leave no
    transaction).
- What to do: nothing new. Read it from the funnel views as before. Repeat buyer conversion is unchanged (14-day cohort).

**2. Next steps now propose Chatting Tests for the buyer steps.**
- What changed: in `marketing_test_next_steps`, a Production account whose earlier funnel steps pass gets a
  `PROPOSE_FUNNEL_TEST` step for first buyer or repeat buyer, with `proposal.team = "chatting"`.
- Variable order, first buyer: welcome-message sequence → first-PPV delay → teaser asset → curiosity gap →
  chatter-script wording → price → free-content quantity.
- Variable order, repeat buyer: follow-up timing and frequency → teaser-to-purchase match → PPV quality →
  story continuity → relationship interaction → segmentation rule → second offer.
- Repeat buyer is proposed only after first buyer passes.
- What to do:
  - Present it as a Chatting Test: V1 = current chat, V2 = one chat variable changed, on new subscribers of that link.
  - Reels, profile and links stay as they are.
  - Ask the owner to approve the variable and the V2 wording before the chat team changes anything.

**3. Gate 2: account health.**
- What changed: `marketing_tracking_check` returns `gate2` per live account.
- Signals:
  - reach collapse: the last 3 Reels aged 72 h or more have a median under 20% of the earlier median (needs 5 earlier
    Reels);
  - a Reel with 0 views at 72 h or more;
  - the Account Status recorded on Accounts.
- Next steps:
  - `CHECK_ACCOUNT_STATUS` (priority 1): ask the COO or owner to open Instagram Settings > Account Status on that
    account and record what it shows with the Accounts page button "Account Status" (ok / restricted / action blocked /
    shadowbanned / disabled / checkpoint).
  - `ACCOUNT_RESTRICTED`: the Test is INVALID. It is not a creative result, so keep the ECs. Ask the owner for the
    Formal Repair decision (keep or replace the account).
- What to do: never record an Account Status yourself from a guess; only what a person saw in Instagram.

**4. USR and PVR repairs come with a ready draft.**
- What changed: the `USR_REPAIR` and `PVR_REPAIR` steps carry `proposal.draft`:
  - the SAME EC ids;
  - new RVs on the Test design (corrected in v110: 3 ECs × 2 = 6), with the fields that stay locked and the
    fields that change;
  - the `marketing_test_variables_declare` payload;
  - a `bridge_draft_job` argument draft.
- Status: "draft - owner approval required, nothing sent". With no EC ids mapped, the draft is `blocked`.
- What to do:
  1. Show the draft.
  2. Ask the owner to approve the package.
  3. On a yes: create the repair Test (it supersedes the original), declare its variables, then draft the job, filling
     the new Test id where the draft says `<the new repair Test>`.
- Never invent EC or RV bindings. If the draft is blocked, ask for the EC mapping first.

**5. A US package changes Outfit, Background and Presentation only (owner rule).**
- What changed: the repair proposal and declaration no longer list language/voice or music.
- Rule: language/voice, music and CTA come from the source Reel and stay locked. `presentation` is now a declarable
  field in `marketing_test_variables_declare`.
- What to do: never propose a US package that changes language, music or CTA.

## 2026-10-19.2 (connector v108)
- **USR not measurable.**
  - When reach is under the owner's Instagram geography threshold (`next_test.geo_reach_threshold`, 100 since v110), US%
    is "not measurable": never 0, and never a fill-in reminder.
  - The test-learning scorecard averages USR only over Tests whose US% covers at least 60% of their reach
    (`usr_measured`). Owner calls without data are labelled "owner call - USR not measured".
- **Today tasks.**
  - One fresh-account setup task (the account with the fewest missing items; the others are listed).
  - A "write the lesson" task for each decided Test without a takeaway.
  - A reconnect task when an account's Zernio feed is gone.
  - No stale "assign tester role" once a Stage A exists.
- **Gate 1** checks only accounts with a live Test. Discarded or archived accounts are skipped.

## 2026-10-19.1 (connector v107)
- **New tools.**
  - `marketing_test_next_steps`: start here for "what now?". It covers every live Test, plus portfolio, Production
    Health and the funnel.
  - `marketing_attention_baseline` / `marketing_attention_baseline_freeze`: 9 comparable Reels at 72 h within 30 days;
    fewer = provisional.
- **Stage model (owner).**
  - Stage A qualifies the cluster and finds the working source ECs. Variables are iterated in Stage B.
  - USR repair (keep the source ECs, swap the US package, regenerate, repost) is allowed in both A and B.
- **Funnel.**
  - Gates 6–8 count only for accounts in Production. Links are required from Stage A.
  - The funnel comes from the Stacked APIs and our own bridge links.
- **Analysis.**
  - Paid video analysis runs only on request: one Reel per EC.
  - Qualification and Stage A are read locally (free); Stage B uses Gemini.

## Still open (owner)
- Business limits for scaling (later, once 30-day buyer data exists).
- EC mapping for camp_0007 Reels 4, 6, 7, 8.
- Roles for 8 clusters.
- The first production batch.
