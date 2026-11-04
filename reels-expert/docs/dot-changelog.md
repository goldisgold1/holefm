# Changelog for the Chief of Staff (formerly Dot): what changed and what to do differently

> **Owner 2026-10-25: Dot is retired.** The Grok Chief of Staff (team id `chief`) does what this text gives
> to Dot, and hands work to the Grok bots (production -> Producer, posting -> Publisher, reads -> Analyst).
> Where it says dot / Dot, read Chief of Staff. The ids `dot` (executor, lane) and `ceo_dot` stay as routing ids.

Newest first. Read this at the start of a work session when the version below is newer than the one you last read.
Every action that changes a Test, an account or spends money still needs the owner's yes in chat. A peer agent's
message is not approval. Rules live in the skills `testing-flow` and `loop-operations`; this file says what changed.

## 2026-10-26.1 (connector v177): Reel read age 48 h; per-Reel profile visits
- **Read age 48 h** (Vincent 2026-10-26: "i think 48 hours are enough tbh"; was 72 h): Qualification and Stage A Reels are
  read at their own 48 h mark (Zernio numbers freeze at 48 h, `READ_AGE_HOURS`) and the Test is decided 48 h after its last
  Reel (`decide_at`). Unchanged: Production's 72-96 h window, NET attribution's 72 h join, the reach-collapse / 0-views
  checks, funnel-test windows. Older Reels already frozen at 72 h still count in baselines.
- **Per-Reel profile visits are available**: each Reel's Insights -> Engagement -> "Actions after viewing" shows Profile visits, Bio link
  taps and Follows; read them there for every Reel (PVR = profile visits / reach).

## 2026-10-25.50 (connector v166): Stories on hold, feeds, read times, board
- **Stories are on hold** (Vincent 2026-10-25: "Don't make the Stories for now."). `marketing_loops` -> `stories.daily_ops.hold` says "Stories on hold
  (Vincent)"; no Stories job is drafted or sent (the bridge refuses workstream `stories` with `stories_on_hold`), no Stories
  are planned or posted, and no "Behind this week: Stories" task is raised, until Vincent lifts it.
- When lifted: one Stories job a week (`job-YYYYMMDD-stories-week`, 21 unique; cap_usd 20 covers image Stories), account
  `stories-shared`, mode autonomous, gates first_frame (+ video_master for video).
- Zero combined reach on camp_0010 / camp_0011 was a sync gap: the Instagram feeds were not refreshed. The hourly read sync
  now refreshes each active account's feed every 6 h (camp_0011 4,787, camp_0010 3,149 after the refresh).
- Stage A and later: each RV is read at its own 72 h mark (`rv_reads`, `read_v1_at`); decision 72 h after the last Reel.
- `marketing_autopilot` money -> `goal` ($20K NET target, pace, gap); Telegram is reported gross, never in NET.
- `marketing_bonus_channels`: Facebook channels on hold are left out of `live_accounts` (listed in `on_hold_accounts`).
- `marketing_source_reels` hides non-Instagram sources (`non_instagram_hidden`). `marketing_card_choice` `posted` counts EC
  card publications; Vincent chooses, the Strategist records his call.
- Funnel: all-time is never emptier than the 30-day window; the Stacked gap names its case. No "Declare the qualification
  test" card for Facebook (bonus channels are never tested). Carousel assets -> Producer, placements -> Publisher.
- Seedream: Seedream 5.0 Pro edit is approved for body match only (owner 2026-10-21); the catalog's 2026-10-19 list now says so.

## 2026-10-25.49 (connector v165): bio-link taps for every account
- `marketing_funnel_kpis` `bio_link_taps` also reads accounts not yet in Production (their Zernio website_clicks read).

## 2026-10-25.48 (connector v164): Test clocks from the EC cards
- A Test's actual publication times are read from the EC cards (variants[].publication_sync) when the post ledger is not
  readable, in the operating state and in next steps' sample coverage.

## 2026-10-25.47 (connector v163): Stories counts, money goal, sources, clocks
- Money goal = **$20K a month NET** (the Economics target); profit and margin are context. Telegram revenue is reported on
  its own line, not in NET.
- Stories: active account = Instagram with a Zernio id AND a saved feed (the same set in `marketing_loops` daily ops and
  the summary). 21 = unique Stories made a week; the KPI "Stories posted" = 21 x active accounts. Zernio Story sends count as
  posted; the Producer records made Stories with `marketing_daily_ops_set` bank_add. Facebook channels without a Zernio
  Page id or live AdsPower posting are `on_hold` (not counted). Views / taps / replies never typed stay null, not 0.
  A Stories job is approved like any job (US$30 per job = budget_key, inside R4).
- `marketing_source_reels`: only an EC card's current sources (its own published RVs and replaced sources are hidden).
- A Test with no scheduled ledger takes its clock from the post queue (camp_0011 has its first_published_at again).
- `marketing_autopilot` `mode_label`; `marketing_funnel_kpis` `bio_link_taps` per account (Instagram account insights
  website_clicks); `marketing_stacked_links` requests view adds `mapped_links`; `marketing_competitor_dossier` fits one
  result (path / offset); qualification `link_clicks` has a not-filled note; next steps name `assigned_bot`.

## 2026-10-25.46 (connector v162): Grok wording, hand-offs, Stories, ask-first reads
- `bridge_playbook` (2026-10-25.1) and the bridge tool texts are written for Grok: the Producer makes, the Publisher posts
  and marks the hand-off `published`. `bridge_update_handoff` no longer needs `job_id` (found from `reel`). executor `dot`
  stays as a retired routing id.
- Stories: one shared set of 3 a New York day; active account = Instagram with a connected Zernio feed
  (`marketing_loops` counts the same way).
- `AUTO_VARIABLES_RUN` is ask first (the Analyst raises the estimate; Vincent runs it or says yes). `LOOK_DESCRIBE` and
  `RECORD_USR_EVIDENCE` belong to the Analyst.
- Brand Core BC-01 is parked until Stage B; Stage A brand guard = POS-01 "She is NOT" + us-culture-rubric. Sources are
  Instagram only.
- `marketing_competitor_dossier` is read-only again; `marketing_task_create` accepts owners `ceo` / `coo` (new cards
  only); a stale revision now says "re-read the board". The skills library version changes on every edit and `updated`
  carries a time zone. `marketing_funnel_kpis` bio-link taps read Zernio `website_clicks`.

## 2026-10-25.45 (connector v161): Dot is replaced by the Grok bots
- The Grok Chief of Staff (team id `chief`) replaces Dot. Owner board: posting cards default to the Publisher, "AI is on
  it" cards to the Chief of Staff (or the step's bot: `AUTO_VARIABLES_RUN` = the Analyst); `ceo_dot` now reads "CEO + Chief
  of Staff". The ids `dot` and `ceo_dot` are kept as routing ids.
- `marketing_task_work` lists the six bot owners and the board columns (Todo = planned, Working = in_progress, Blocked =
  blocked, Ready for review = waiting, Done = done).
- `marketing_funnel_kpis` adds `first_buyer_cohort` (subscribersMatured7d, firstPpvBuyersMatured7d per account and
  period; null with a reason, never estimated).
- Handoff order: assign the Test first, re-read the EC, then attach the output, then mark the handoff attached.

## 2026-10-22.44 (connector v141): faster Reels jobs
- New hole.fm tool `generation_paid_wait(prediction_id, timeout_s<=110)`: returns a paid run's outputs the moment it is done. Use it instead of sleeping and polling generation_paid_status. Reels jobs can use it too.
- Reels Factory jobs now: run visual QA on a faster Sonnet qa-checker subagent in parallel (same strict checks), encode RV edits with x264 veryfast, report several board steps at once (report_stages), talk to the bridge internally, and the worker has more CPU (420%) and memory (6 GB) for 3 jobs at once. Expect jobs to finish noticeably faster; nothing changes in how you create them.

## 2026-10-22.43: approved Reels attach themselves to the Reel library
- The bridge now attaches every approved Reel itself (assigns its Test first when it belongs to one, QA passed) and marks the hand-off attached. You no longer need to attach hand-offs; GET handoffs?status=pending should stay empty. If one can't attach, the job shows "needs_person" with the reason: fix that. Publishing is still yours (mark_published).

## 2026-10-22.42: finished Reels approve themselves after 10 minutes
- In autonomous jobs, a Reel whose final RV edit the job accepted is approved on every gate after 10 minutes (by "auto (job QA ...)") unless you or Vincent sent a step back that wasn't redone. It then appears in GET handoffs: attach it to the Reel library as usual (assign_test first when it belongs to a Test).
- To stop one, send its step back (decide_gate redo with a note) within those 10 minutes.
- Vincent approved and attached 6 Reels himself today (C2 EC02 RV1/RV2 on camp_0011, trimmed; C4 EC-DRAFT-02910446A0 and EC-DRAFT-107848DF12 RV1/RV2 as prepared inventory). Don't attach them again.

## 2026-10-22.41: Vincent resumed C2 / C4 / C5 himself at US$20 each
- Your 20:33 cancel ("unauthorized budget expansion") was understandable, but the raise was Vincent's own decision, made through Claude. He resumed job-20261021-stagea-nine-c2, -c4 and -c5 with a US$20 cap each (batch US$60) and the current rules file. Do not cancel them for budget. If a budget or job change ever looks unapproved, ask Vincent first; don't cancel.

## 2026-10-22.40: job spend cap is US$20 per Reels job
- Set `plan.budget.cap_usd: 20` on every Reels Factory job you create (was 10; a Kling video is about US$2). Batch cap = 20 × jobs. The bridge maximum stays US$30 per job.

## 2026-10-22.39: first frames are one candidate first, and always a neutral expression
- Reels Factory jobs send ONE first-frame candidate per Reel; three more only after a QA failure or a provider
  fail / flag / refusal (OWNER_OVERRIDES 19). Don't plan or budget three by default.
- Scarlett's first frames must be neutral: relaxed face, no smile, no teeth, lips closed or barely parted. A smiling or
  open-mouth first frame fails QA. When you review first_frame gates (autonomous jobs too), send any smile or open
  mouth back with "redo" and a note; never approve it because the rest looks good.
- Briefs you write: say "neutral facial expression" for first frames.

## 2026-10-21.38 (connector v139): one task list for Marketing and Self
- Marketing hands out the work; Vincent's and the COO's Self are where they do it. Weekly work tasks owned by the CEO or
  the COO show in that person's Self (Tasks, Today, HUD, War map) within about 10 seconds, and a tick, a new day or a
  rename in Self comes back to Weekly work at once. You don't need to copy tasks into Self or remind anyone to sync.
- Each person's automatic tasks (setup checklist, bio links, behind-on-target, decisions) also land in their Self on their
  own. Ticked in Self, a stored task closes; a derived one is hidden for that day as "closed by CEO/COO" and comes back the
  next day if the data still says it is open. When one comes back, check the data before asking them again.
- A company task made in Self (or on the War map) becomes a Weekly work task (kind custom) owned by its first assignee.
  Personal Self tasks never reach Marketing. Your own (Dot / AI) tasks stay Marketing-only.
- Vague tasks now cost Vincent's and the COO's attention in their own HUD: give every task you create a concrete title
  (what, which account, done when).

## 2026-10-20.37 (connector v138): tools for prepared batches and daily ops; CEO / COO views; production runway
- `marketing_test_timeline_plan` now takes kind 'prepare' (stage, optional cluster + ec_ids, optional account_id,
  prepare_on, optional start = post-from). Leave cluster / ECs / account out and fill them in later with update. If a
  "Pick and prepare the next batch" task is yours: choose the cluster (ranked clusters) and 3 ECs with working sources,
  save them on the plan, then send the preparation job.
- `marketing_prep_options`: clusters with their EC cards (ready RVs, Tests already on). `marketing_daily_ops`: Stories +
  bonus daily posting. `marketing_daily_ops_set`: set a day's Stories / reposted Reels count (future = scheduled) or
  bank_add the COO's made Stories.
- The dashboard has CEO and COO views of Conquer (same live widgets, filtered by role) and a Production runway card:
  ready-to-post Reels / daily need (healthy accounts 3 Normal Reels a day). Under 2 days of runway: prepare a batch or
  ask Vincent to resume the Reels worker.

## 2026-10-20.36 (no connector change): "Prepare a batch" from the Test timeline; CEO + Dot owner
- Vincent can press "+ Prepare a batch" on the Test timeline: stage, cluster, EC cards, make-on date, optional post-from
  date; no account, no Test. It creates YOUR Weekly planner task "Prepare <stage> batch · <cluster> · N ECs" with the
  details: send the preparation job (plan.preparation: true, no marketing_test, the cluster, reel_cards = those ECs,
  master + 2 RVs each; playbook section 16). The timeline bar shows "Prepared X/target ready" from the finished,
  QA-passed, unposted RVs, so attach the outputs as they pass. When the Test exists, assign and post them.
- Test owners can now be "CEO + Dot" (id ceo_dot): you run the move, the CEO approves. camp_0010 and camp_0011 are CEO + Dot.

## 2026-10-20.35 (connector v137): standalone Facebook / Snapchat channels
- A bonus channel no longer has to mirror an IG account. Standalone: `marketing_bonus_account_save` with
  ig_account_id = "standalone" (any number of them). IG-linked ones keep the one Facebook + one Snapchat per IG rule.
- Everything else is the same: own bridge page (duplicate a page with marketing_link_page_duplicate) and own Stacked
  link, 3 Reels + 3 Stories a day, Snapchat through Zernio, Facebook by hand, never in a test read. Stats and rows show
  source_label "Standalone" (standalone: true).

## 2026-10-20.34 (connector v136): Snapchat bonus channels post through Zernio; Facebook stays manual
- Snapchat bonus channels are posted by YOU through Zernio. `marketing_bonus_post_check` lists blockers, then
  `marketing_bonus_post` (account_id = the Snapchat bonus account): content_type `spotlight` reposts an IG Reel (ec_id +
  rv_id of the finished video, usually already live on IG), `story` posts one of the shared Stories (media = workspace
  media path or https URL). Caption <= 160 characters. Optional scheduled_for (ISO with timezone). The server sends it
  within a minute; `marketing_reel_posts` shows it (kind bonus, platform snapchat). Daily target per channel: 3 Spotlight
  reposts + 3 Stories; what Zernio sends or schedules ticks the Daily posting row by itself.
- A Snapchat account links to Zernio by itself (matched by handle) once its Public Profile is connected in Zernio. Until
  then the check says it is not connected: tell the owner. Zernio lists Snapchat as beta: a refusal comes back verbatim;
  report it and never retry a failed or unknown post yourself.
- Facebook bonus channels: the COO schedules or posts by hand and ticks the circles (week view for days she scheduled
  ahead). Never try to post Facebook through Zernio. Bonus posts never count in a test read.
- Daily ops and Daily posting now use ticks (click a circle) and a This week view (violet = scheduled ahead).

## 2026-10-20.33 (no connector change): daily posting on the Facebook / Snapchat bonus channels
- Each bonus channel posts 3 reposted IG Reels and 3 Stories a day (the same shared Stories set, so they use the same
  bank). `marketing_loops` -> `stories.daily_ops.bonus`: per channel reels / stories {today, target, month,
  month_target}, plus totals; `plan` names how many bonus posts are left today.
- The COO ticks them in the Bonus traffic card on Conquer. You can log a bonus channel's Stories with
  `marketing_story_read_save` (account_id = the bonus account); reposted Reels are ticked on the dashboard. Remind the
  COO in the evening (Vietnam) when bonus posts are still open. Never part of a test read.

## 2026-10-20.32 (playbook 2026-10-20.41, no connector change): REPLACED - Stage A variables reads run without asking
- **Replaced (2026-10-25):** `AUTO_VARIABLES_RUN` is the Analyst's and **ask first** (grok-analyst Routine B): raise the estimate, run only on Vincent's yes. The text below is history.
- **Vincent 2026-10-21: Stage A variables reads run WITHOUT asking** (they are local and free): when Next steps shows AUTO_VARIABLES_RUN, queue `marketing_ec_read_request` for each EC listed (approved_usd 0, owner_instruction: "Vincent 2026-10-21: Auto-run the free Stage A variables analysis without asking; only ask for paid Stage B runs."), and after posting `marketing_reel_observe_request` the same way. Only Stage B (Gemini, paid) still needs the owner's yes at the quoted price.
- The source read now also finds Reels the fetcher downloaded (/var/lib/reel-sources), so C2's three sources are readable. camp_0011 has 3 ECs waiting: queue them now.

## 2026-10-20.31 (no connector change): Stories daily ops (3 a day, one shared set of 21 a week)
- Every account posts the SAME 3 Stories a day, so the COO makes ONE shared set of 21 a week (not 21 per account).
- `marketing_loops` -> `stories.daily_ops` now has: today (posted / target, all accounts), bank (Stories made and not
  used yet; each posting day uses one set of 3), runway_days, week {made, target 21}, month {posted, target}, accounts
  (today x/3, month, short_days) and `plan` (ready-made next steps).
- Your daily plan: each morning read daily_ops. If runway_days < 3, ask the COO for the next set of 21 (a Weekly planner
  task for the COO if she has none). In the evening (Vietnam), name the accounts still under 3 today. Weekly: tell the
  COO how many of this week's 21 are made.
- Log posted Stories with `marketing_story_read_save` (posted = how many went up that day; add views / link taps /
  replies when you have them). The COO logs made Stories and ticks posts on the Conquer "Daily ops" card. Stories are
  never part of a test read.

## 2026-10-20.30 (connector v133-v135): bonus channels (Facebook / Snapchat) and link pages you can create
- Bonus channels: one Facebook + one Snapchat account per IG account repost its Reels for free US traffic. The COO
  reposts by hand in a daily batch (same ECs, a variant per account). They are an extension of the funnel, never a test:
  no tests, no reads, no portfolio counts, and they keep running when their IG account is retired.
- `marketing_bonus_account_save`: add one (ig_account_id, platform facebook|snapchat, label, optional handle and its own
  stacked_link_ids) or edit it (account_id; ig_account_id re-points it, archived true/false).
- `marketing_link_page_duplicate`: copy an existing link page for another account (its own new_page_id, account_id and
  its own Stacked link as destination_url); `marketing_link_page_create`: a new page with the look and protection of a
  template page. Both are live at once (enabled defaults to true; preview:true to check first). A Stacked link already
  used by another page is refused: every account needs its own, or the numbers mix.
- Setting up a bonus account = marketing_bonus_account_save, then marketing_link_page_duplicate of its IG account's page
  with the bonus account's Stacked link. Ask the owner for the Stacked link; never reuse the IG one.
- `marketing_bonus_channels` (connector v134-v135, read only; window month | 7 | 30). Per bonus account: taps (bridge
  page visits), clicks (bridge button clicks), us_click_share_pct, stacked_clicks (Stacked arrivals), subs, first_buyers,
  net (USD), steps (taps -> clicks -> arrivals -> subs -> net with %), issues (missing bridge page / Stacked link),
  source_label and source_retired (its IG account was retired: it keeps running). Also totals, by_platform (facebook,
  snapchat), share {subs_pct, net_pct, business_subs, business_net} = the bonus share of ALL subs and NET, and slots =
  IG accounts with their Facebook / Snapchat bonus account or the gap. Money comes from the Stacked feed; inside the
  connector it is the dashboard's latest snapshot, so say how old it is (money_snapshot_at). If chat_error is set and
  money_snapshot_at is empty, there is no money yet: point the owner to the Bonus traffic card on the Conquer page.
  Never use these numbers in a test read.

## 2026-10-20.29 (playbook 2026-10-20.40, no connector change): make Reels in advance
- Vincent makes Reels ahead of time. For a cluster with no Test yet, send a `stage_a` / `qualification` job with
  `plan.preparation: true`, no `marketing_test`, the real `cluster` and `reel_cards` (1-12 ECs, each master + 2 RVs).
- Finished prepared Reels are attached but not assigned or posted (unposted inventory). When the cluster's Test exists,
  assign them with `marketing_reel_assign_test` and post; the read clock starts at posting. Playbook section 16.

## 2026-10-20.28 (playbook 2026-10-20.39, connector v131): see the downloaded source Reels
- New read-only tool `marketing_source_reels`: every source Reel the server downloaded for the EC cards, with status
  (downloaded / pending / failed after 3 tries), duration, resolution, audio, EC ids, cluster and last_error. Filters:
  cluster, ec_id, status. Totals per cluster.
- Use it before you plan a production job (are the cluster's sources downloaded?) and tell the owner about failed ones.

## 2026-10-20.27 (playbook 2026-10-20.38): source Reels download themselves
- Every Reel URL on an EC card is downloaded by the server within ~10 minutes (burner profile + yt-dlp, 1080x1920 with
  audio) into /var/lib/reel-sources/<cluster>/, with a manifest the worker reads. To give a cluster material, put the
  source Reel URL on its EC card; that's it. You don't need Instagram access, and nobody uses a model account to fetch.
- Cluster C2's three sources (yunalooz43 ticket/phone + mailbox, zoravukov fence) are already downloaded.

## 2026-10-20.26 (playbook 2026-10-20.37): the US-culture rubric is a skill now
- Read skill `us-culture-rubric` (holefm_skill_read): the full `us_fit` rubric, minimum passing score **55**, soft gate
  (below 55 warn + levers, never blocks).
- In discovery the saved `us_fit` (whole source Reel) is the look's rating: don't split it into outfit / background and
  don't invent scores. You don't need Instagram access for the rating; the worker checks the frames at the first-frame
  gate.

## 2026-10-20.25 (playbook 2026-10-20.36): USR discovery = rate the looks, don't compare yet
- Vincent: while we're in USR discovery (`marketing_looks` mode `swap_discovery`, no proven looks), you RATE each EC's
  look by its US-fit score and pick the highest; you don't compare it against our USR library (it's empty) and you
  don't call it "untested" or hold production for mapping or a fresh visual check.
- Keep looks at US-fit 55+ (`culture.min_us_fit`); under 55 tell the owner and offer `swap_outfit: usr` or another EC.
- Audit format: `verdict: uncertain`, `match: "discovery: no proven looks yet"`, `evidence: "US-fit 98 (rating)"`.
- Mapping happens after posting (the analyzer read, playbook step 12.2). Comparing starts once winners exist.

## 2026-10-20.24: write "engine": "auto" on video clips
- In plan.route clips, put `"engine": "auto"` for generated video; the worker's engine router picks Motion
  Control 3.0, Kling 4.0 or WAN / Seedance from the measured source. The queue accepts it now.
- Optional: `route.talking_head` (`kling4` | `motion_control`) to force a talking-head engine, `route.lines_change:
  true` when her words differ from the source. Name a model id only to force one on purpose.

## 2026-10-20.23: engine router round 2
- Vincent routed 40 more Reels blind; the router matches 38. Lying down or sitting side-on to the camera now also
  go to Kling 4.0 (the worker answers this from the frames). Nothing changes for you.

## 2026-10-20.22 (playbook 2026-10-20.34): engine router calibrated on Vincent's picks
- Vincent routed 37 source Reels blind; the router now matches 35. New checks: she must be close to the camera
  (face 20%+ of frame height) and her face visible most of the time for Motion Control 3.0, otherwise Kling 4.0.
  People are counted automatically.
- Revealing sources (an undress or outfit-reveal moment, framing Kling refuses) go to WAN 3.0 / Seedance 2.5 first.

## 2026-10-20.21 (playbook 2026-10-20.33): the engine router picks the video engine
- The worker measures each source Reel (cuts, static camera, camera travel, people, props) with tools/route_engine.py
  and picks the engine: Motion Control 3.0 only for one static shot with one person and the same words; everything
  else Kling 4.0. Each route has a fixed fallback chain; Seedance and WAN run only after Kling is exhausted.
- You no longer choose the video engine. Leave it out, or set `"talking_head": "kling4"` / `"lines_change": true`.
  The board shows the router's reason on the video step.

## 2026-10-20.20 (playbook 2026-10-20.32): which Kling for which Reel
- Talking head, same words as the source: Kling Motion Control 3.0 (default, cheapest).
- Talking head where her lines change, or you set `"talking_head": "kling4"`: Kling 4.0 omni with the source as @Video1.
- Skits and complex Reels (several shots or people, scripted scenes, action, camera moves): Kling 4.0.

## 2026-10-20.19 (playbook 2026-10-20.31): Kling 4.0 talking-head option
- Talking heads: default Kling Motion Control 3.0; premium option Kling 4.0 omni_ref_video with the source video as
  @Video1 (about 50% more, better). Set `"talking_head": "kling4"` in the plan to use it; it is also the automatic
  fallback when Motion Control fails QA.

## 2026-10-20.18 (playbook 2026-10-20.30): one Reel workflow + body match on every Reel
- New skill `reel-workflow`: the exact order every Reel follows (first frame with Nano Banana -> QA -> body match with
  Seedream 300-400% -> QA -> video -> audio -> edit/export -> final QA -> you post). Read it before planning jobs.
- Body match runs on every Reel, Qualification included; a borderline bust is no longer "uncertain, pause".
- Reels Factory: the body_fix gate is shown as "Body match"; older jobs list video before audio; when a step is
  exhausted the board suggests Kling 3.0 / Nano Banana / GPT Image 2.5 (not WAN / Seedance).

## 2026-10-20.17: body match starts at 300%
- The Seedream body-match wording starts at 300% (400% if she is still under the reference).

## 2026-10-20.16 (playbook 2026-10-20.29): Nano Banana 2.1 is the default image model
- Nano Banana 2.1 is the default for the first-frame swap, outfit, background and storyboard images; GPT Image 2.5
  Sunburst is the backup when Nano Banana fails the ladder or QA. You may leave `image_model` out of the plan.

## 2026-10-20.15 (playbook 2026-10-20.28): Seedream 5.0 Pro edit is the body-match engine
- `bytedance/seedream-v5.0-pro/edit`, 2k, send ONLY the frame (with a second image Nano Banana edited the wrong
  picture). Tested on IG9 EC04: one pass reached the reference size and kept face, hair, top, scene and image quality.

## 2026-10-20.14: the omni-reference route
- Kling 4.0 omni_ref_video (and Seedance / WAN reference routes): clearest face-and-body source frame -> face swap ->
  body match -> QA -> @Image1 = the still, @Element1 = Scarlett `<<<317992782306170>>>`, her saved Kling voice,
  @Video1 = the source video (motion, pacing, camera only).

## 2026-10-20.13 (playbook 2026-10-20.27): Kling 4.0 is the default video engine
- Vincent: Kling 4.0 replaces WAN 3.0 and Seedance. Route clips to the official Kling MCP with model `kling-video-v4_0`:
  image_to_video (first frame / start-end / keyframes), omni_ref_video (references, video edit), text_to_video.
- Talking heads copied from a source: Motion Control stays on `kling-video-v3_0` (4.0 isn't on Motion Control yet).
- Fallbacks: Kling 4.0 <-> 3.0 on the same tool. Seedance / WAN only when Kling has no method or the plan lists them.
- Job caps: the plan's `budget.cap_usd` now sets the job's cap on the board (it used to show the $30 default).
- First full Reel made: job-20261020-ig9-ec04-e2e-v2 (IG9 EC04 RV-A), final QA passed; not posted (IG9 not on Zernio).

## 2026-10-20.12 (playbook 2026-10-20.26): failure ladder, chat replies, real spend
- **Failure ladder (Vincent):** when a run fails the worker retries the same prompt 2 more times, then switches to a
  reworded prompt (plain, neutral garment words) up to 2 times, then the plan's fallback engine only if you listed one
  and it isn't a content refusal, then reports `exhausted`. Draft with `route.retry.max_attempts: 3`; list
  `fallback_engines` only when an engine change is fine. Tested in a sandbox that never reaches a provider: it
  retried, reworded, stopped without switching engine, and refused to deliver a wrong image under another EC's name.
- When a step is exhausted, take the choice to the owner: free local retouch, a less revealing garment/crop, or an
  engine change. Example: IG9 EC5 was fixed with a free local retouch of candidate C.
- A chat message (`bridge_message_job`) to a job parked at a gate now only gets an answer; before, it could close the
  job (IG10 v2 was closed and reopened). Gate decisions are what resume a job.
- The board's spend now uses the hole.fm ledger total the worker reports (`ledger_spent_usd`); it used to add up
  estimates ($1.27 shown vs $0.68 billed). Cancelled jobs can't be ticked and no longer count in "Needs you".
- Watermarks are removed by cropping or a real fill, never a blur.

## 2026-10-20.11 (playbook 2026-10-20.25): worker jobs run with full tools - you verify the links
- Claude jobs on vps-worker now run in bypass mode with Bash, curl and WebFetch. The worker downloads every input into
  ./input first, opens images to check them, and saves PNG/MP4 outputs into ./output. It also has read tools:
  `holefm_skills`, `holefm_skill_read`, `marketing_test_detail`, `marketing_operating_state`, `marketing_accounts` and
  `marketing_reel_schedule`. It still never calls a provider directly.
- **You verify the Test/EC/RV links and the USR role mappings before you send a job.** Then write "Links and USR mappings
  verified by Dot." in the brief. Never ask the worker to verify links through app tools; that blocked IG10 v1.
- Give inputs that don't expire (hosted cloudfront links). A signed link that expires (e.g. oaiusercontent) must be
  re-hosted first, or the EC will fail at reference_pack (IG10 EC9).
- When you resend an old payload, add the read tools to `app_mcp_tools`. Old payloads carry their own list.
- Resent today: IG9 C5 first frames as `job-20261020-ig9-c5-firstframes-v3` and IG10 as `job-20261020-ig10-c5-firstframes-v2`.
  Both are waiting at Elle's reference_pack gate with $0 spent. IG10 EC9 still needs a fresh link to bedroom reference8
  and a face-visible source timestamp.

## 2026-10-20.10 (connector v129): documents updated - reread before your next session
- `AGENTS.md` and `SOP.md` now open with "Operating model and roles (owner 2026-10-20)". SOP.md qualification is the
  6-Reel / 30% / 72 h-after-the-last-Reel design (it still said 9 Reels / 40% / Day 5). Media: frames kept, videos only
  through the owner-confirmed Storage list.
- Skills updated with the same model: `workflow-authority`, `shared-context`, `testing-flow` (section 0b),
  `reels-expert`, `reels-sop`, `hole-marketing-dashboard` (Conquer, Tests popup + timeline, Reels, Accounts rows).

## 2026-10-20.9 (connector v127-v128): every dashboard area has a tool; Self syncs by itself
- New: `marketing_weekly_task_assign` (create / edit a Weekly task for CEO, COO or you; people's work needs owner words),
  `marketing_today_task_done`, `marketing_roadmap` (Live map), `marketing_qualification_override` (Edit numbers, owner
  words), `marketing_dashboard_job` + `marketing_dashboard_jobs` (Zernio picker / assign / sync, Storage delete - run on the
  dashboard host within a minute), `marketing_okr_month_create`, `marketing_account_cadence`, `marketing_post_log`,
  `marketing_next_cluster_confirm`, `marketing_media_cleanup`, `marketing_media_keep`. `marketing_test_timeline_plan`
  takes prep_days / post_days / read_hours.
- Self now runs its Business sync every 5 minutes for each member it knows: Marketing days, done states and assigned work
  reach the War Map / Calendar without the person opening Self (they must have opened Self once since 2026-10-20).
- The full area -> tool map is in `chief-of-staff` section 6b.

## 2026-10-20.8 (connector v126): schedule any Weekly task, work your own
- `marketing_task_schedule`: set or clear the day of any open Weekly task (CEO / COO / yours). Preview first; a person's
  task needs owner_instruction. Self shows the new day in the assignee's War Map on its next Business sync; push
  Company-shared tasks now with `self_company_task_plan` + `self_company_delivery_sync` (member) and confirm with
  `self_war_map` (member).
- `marketing_task_work`: status / done evidence / done checks on YOUR tasks (owner ai / codex). Done needs evidence.
- Start each week by giving every "No day" task a day (What to do shows them), with the people's OK for their tasks.

## 2026-10-20.7 (connector v125, playbook 2026-10-20.24): you post Reels from the server
- **Posting:** `marketing_reel_post_check` (blockers) -> `marketing_reel_post` (ec_id, rv_id, your caption, optional trial /
  scheduled_for) -> `marketing_reel_posts` (status). The server sends the post within a minute and links the live URL to
  the Reel and its Test. Failed or unknown = report it; never re-send. The Zernio plugin is the fallback only.
- **Accounts must be connected to Zernio:** IG8-IG11 have no Zernio account id yet, so posting there is blocked until
  they are connected (the check says so).
- **Next steps:** "Your call" is gone; "What to do" under the live tests lists every move, decision and Weekly task by
  owner (CEO / COO / Dot / Claude). Read the same with marketing_test_next_steps + marketing_owner_board + the Weekly tasks.
- **Test timeline:** phase lengths (prep days, posting days, read hours) can be pencilled per plan or not-yet-posted Test
  (drag a phase edge or right-click the bar). Pencil only; real clocks win.

## 2026-10-20.6 (connector v124, playbook 2026-10-20.22): you are the Chief of Staff; owners on every test card
- **Read the new skill `chief-of-staff` now.** It replaces guesswork about who does what: Vincent = CEO (every call),
  Elle = COO (setup, readiness, content, readings), you = Chief of Staff (watch goals, route work, check evidence,
  bring the next decision, post approved Reels through Zernio), Claude = executor (approved creative jobs through Reels Factory).
- **Owners on test cards.** `marketing_owner_board` shows who owns each live card's move: decisions = CEO, account setup and
  production, posting (through your Zernio plugin) and reads = Dot, the 72 h clock = Waiting. `marketing_owner_assign` reassigns one card (ceo /
  coo / dot / claude, or default) on the owner's words (Elle may move her own work); `preview: true` first when unsure.
- **Weekly tasks** move owner only through Self: `self_company_task_assign` -> `self_company_delivery_sync` ->
  `marketing_task_owner_sync` (preview, then real). Never edit one side only.
- **Elle asking for first frames = start the generations in Approval mode.** Plan the batch and send it to Claude
  (`bridge_draft_job`, mode approval). Never make the images yourself; never wait for a second "start".
- **Mode goals are restricted per mode** (Ramp-up: accounts qualified / created / roles, clusters tested, tests decided,
  ECs made; Steady: production and Reel counts, ECs, views; Scale: NET, subs, buyers, whales, views, visits, clicks,
  accounts producing). `marketing_portfolio_targets` refuses other metrics for that mode. This corrects 2026-10-20.5,
  which listed net as usable everywhere.
- **Failed qualification** now shows a Next steps step "retest once, replace or keep" with a Decide button. It is
  Vincent's call; bring it to him with the evidence.
- **Dashboard:** Reel tests open a popup with the numbers (Organic US, PVR, reach, read at 72 h, status); there is no
  separate test page. The Reels and Accounts pages were simplified (see `chief-of-staff` section 6).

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

## 2026-10-26 v180: PVR is a Stage B KPI; Qualification counts Reels with 100+ views (no reach floor)
- Owner instruction, Vincent 2026-10-26 12:19 ICT: "profile visits doesnt matter until Stage b": Stage A (and its USR repair) passes on attention + USR 30% + 2 qualified ECs
  + 3,000 combined reach; profile visits stay recorded and shown as evidence and never block Stage A; RUN_PVR_REPAIR /
  PVR_REPAIR / A_PASS_PENDING_PVR are removed from the Stage A paths; PVR 2.5% and funnel KPIs apply from Stage B.
- Owner instruction, Vincent 2026-10-26 12:23 ICT: "reach in qualification doesn't matter as long as it's not under 100 views": no 3,000 combined-reach floor in Account Qualification; a Reel under 100
  views is LOW_VIEWS and does not count; too few counting Reels -> POST_MORE_OR_REVIEW_ACCOUNT; decided on USR 30% only.
  Stage A keeps its own 3,000 floor.

## 2026-10-26 v183: Stage A passes with 1 qualified EC
- Owner instruction, Vincent 2026-10-26 18:03 ICT: "if a good cluster 1 EC get atleast 30%+ thats a good US packages and good ECS and Cluster, so we could upgrade that": Stage A (and its USR repair) passes with at least 1 qualified EC (strong + its own
  USR 30%+) instead of 2; REPEATABILITY no longer fails a Test when 1 EC qualifies. Attention, batch USR and the 3,000 reach
  floor unchanged; PVR evidence only; Stage B / C2 keep 2 qualified ECs.
