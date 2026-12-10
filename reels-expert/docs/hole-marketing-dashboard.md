---



name: hole-marketing-dashboard



description: Operate the hole.fm Marketing dashboard (reels-expert repo, live on the VPS at dashboard.holeacquisition.com) — read where the business is and the one thing to do next, run and record Reel tests (qualification, Stage A, USR/PVR repairs, production), set up Stage A, read ICP / Position status and the rules for changing them, Polaris, bridge pages and accounts, and change dashboard code safely. Use whenever the owner asks about the Marketing dashboard or any of its pages (Today, Tests, Reels, Accounts, Funnel, Bridge links, Market, ICP & Position, My Reels, Seedance, Settings), what to do next, a test's status or decision, Stage A setup, ICP or Position changes, Polaris numbers, bio/bridge links, or when you edit dashboard code. For assigning scheduled Reels to tests and saving Insights readings, use the test-reels-tracking skill.



---







> **Current test design (owner decision 2026-10-18).** Qualification and Stage A are **3 distinct source ECs x 2 RVs =



> 6 Normal Reels** per test (a Marketing dashboard setting: Settings -> Test design; each test keeps the design it was



> created with). One approved master per EC, two controlled RV edits on one declared axis, story/payoff preserved.



> This supersedes every 9 x 1 Qualification, 3 x 3 Stage A, nine-Reel and "2 of 3 RVs" statement below for new tests;



> launched tests and historical nine-post baselines keep their original rules. Qualification: 30% reach-weighted USR



> + account health/tracking, no attention/PVR gates, no reach floor (each Reel needs 100+ views; under 100 = LOW_VIEWS, not counted;
> owner 2026-10-26). Stage A: attention, USR >= 30%, 3,000 combined reach, 1+ of 3 ECs qualifies (owner 2026-10-26 18:03 ICT; was 2) (PVR = evidence only, a
> KPI from Stage B; owner 2026-10-26);



> an EC is strong when at least 1 of its 2 RVs passes (owner 2026-10-18). V2 retests, repairs,



> Stage B and C2 use the same 3 x 2 design (repair cap 12 Reels: Stage A 6 + one US repair 6, R-REPAIR; was 18); the attention baseline is the 6 Qualification Reels. Production: 1 Normal Reel per fresh EC;



> optional Trial Reels up to 3 variants per selected EC, results separate, no duplicate-detection claims.



> Insufficient evidence is inconclusive: never demand more sources or retire accounts automatically.











# hole.fm Marketing dashboard







The owner runs Marketing from this dashboard and through you. It follows the A.I OFM Marketing playbook (Google Doc,



tab "20K - NEW") with the owner's overrides below. **Read the record first; never guess a number, never make the



owner's calls.**







## Where it lives







| What | Where |



|---|---|



| Code (PC) | `C:\Users\Administrator\Documents\reels-expert` |



| Code (VPS) | `/home/admin/reels-expert`, service `reels-dash` (127.0.0.1, behind Caddy + the HoleAI login) |



| Live URL | https://dashboard.holeacquisition.com (Marketing has its own password as a second lock) |



| Logic | `core/*.py` — `core/operating_state.py` is the single record behind Today, Tests and the Codex brief |



| UI | `dashboard/assets/hole/hf-shell.js`, `hf-views.js`, `hf-v4.css`, `hf-views.css` (linked from `dashboard/index.html`) |



| Data | `state/` on the VPS (accounts in `state/accounts.json`); deploys never touch it |



| Codex rules | `AGENTS.md` → "Operating state" in the repo |







Run anything on the VPS from the PC repo:







```bash



python -c "import sys; sys.path.insert(0,'core'); import vps; r=vps.run('cd /home/admin/reels-expert && .venv/bin/python -m core.operating_state --live'); print(r.stdout or r.stderr)"



```







## Start here: read the record







- `python -m core.operating_state --live` (on the VPS) = the brief the dashboard's "Copy for Codex" buttons copy:



  the current Macro, the one thing to fix, accounts by stage, tests by stage, tasks, reads.



- `--review` adds the ICP × Position evidence; `GET /api/operating-state?format=md[&test=ID][&review=1]` is the same over HTTP.



- `python -m core.test_reels find --account @handle` / `status --test ID` = one account's tests / one test's Reels.







## Pages







| Page | What is on it | Owner-only actions |



|---|---|---|



| **Today** | Business stage (Macro 1–12 journey with partial ticks: accounts reached / active accounts, never under 3), Accounts by stage (Qualifying → Qualified M3.5 → Stage A M4 → Production M5 → Failed), **the one thing to fix**, stage blocks per test, Tasks (fill stats, assign Reels, reach, ids, decide, Stage A setup, bio pages), What we're testing (by stage), ICP × Position short card, Polaris (14 / 30 days / all time), qualification clocks, reads and decisions | — |



| **Conquer (Next steps)** | Mode track (Ramp-up / Steady / Scale) with each mode's goal tiles (pace: Done / On pace / Behind by N; Edit goals limited to the mode's metrics); one row per live test with its flowchart and a role tag (CEO / COO / Dot / Claude: click to reassign); **What to do** below: every test move, every decision with its buttons and every Weekly task, grouped by owner, Set day inline; Live map; Weekly work; Test timeline | Decide (failed qualification), targets, takeovers |



| **Tests** | Board by stage with an In progress / Planned / Failed filter, and the Test timeline (drag a phase edge or right-click a bar: prep days / posting days / read hours, pencil only). A Reel test opens a popup (no separate test page): Status (gate + reason), Organic US vs target, profile visits (PVR) vs 2.5%, combined reach vs 3,000, Read at 48 h, every Reel's numbers, cluster / USR picks, EC board | Edit numbers, decisions |



| **Reels** | Library first: one row of Search / Account / Sort / Cards-Table; the counts (Drafts & review, Approved, Produced, Published) are tabs; other filters under More filters. Reel Workspace, Content Inbox and Storage fold below (Storage: analysed videos older than 14 days, Keep, Delete after the owner sees the list; deleted Reels play the Instagram embed) | Approvals, Storage delete |



| **USR** | Each USR thesis (shared USR package): its outfits, backgrounds and presentation RV jobs (status candidate / approved / QA-passed / excluded, US cues, locale conflicts), each EC's own USR (outfit + background) per version, frozen once produced, and the V1 → V2 diff. Language, music and CTA come from the source Reel. A USR theses card sits on Conquer | — |



| **Accounts** | One card per account: state (Testing / Setting up / Ready / Failed) + one sentence, active test (opens the popup), mode / job / clusters / route chips, one main button (Open test / Setup checklist / New test), Edit, More (Setup checklist, Account Status, New test, Fail qualification, Discard) | Discard, Fail qualification |



| **Funnel** | Profile visits → bio/bridge visits → link clicks → card clicks → subscribers per account and window | — |



| **Bridge links** | Bio-link (bridge) pages per account: assign accounts, publish, stats | Publishing |



| **Market** | Competitor creators, their Reels and formats | — |



| **ICP & Position** | ICP-01 / POS-01 / BC-01 cards with their one-liners (from the playbook doc), the pair lock, Brand Core lock checks, the requirements to change ICP or Position with progress, signals so far, drafts and versions | Locks, new versions, edits |



| **Strategy Clusters ↗ / Reel Board ↗** | Separate pages: the Cluster library and the visual Reel board | — |



| **Goals** | This month's OKRs (objectives → key results tied to metrics, each on a roadmap Macro, "Suggest key results for this Macro"), each account's posting cadence (Account OS), and the log for posts made outside Zernio | OKRs, cadence |



| **My Reels / Seedance** | Published Reels from Zernio, Seedance generation | — |



| **Settings** | **Team & roles** first (members, who owns each Today task, how we work, decisions); everything technical (Kling references, element creation, Autopilot, A/B defaults, source routing) under a closed Advanced section | Team, keys |







## The flow the record follows (owner rules override the playbook where noted)







1. **Qualification** (Macro 3) per new account: 9 Normal Reels (now 6; each needs ≥100 views to count, no reach floor since 2026-10-26), organic US ≥30% (**owner



   override**; playbook 40%). `python -m core.test_reels declare --account @handle [--day1 YYYY-MM-DD]`. The owner calls



   Qualify / One V2 / Replace. **Macro 3 is done at 3 qualified accounts** (owner rule); accounts keep moving on their own.



2. **Stage A** (Macro 3.5 → 4) on a qualified account:



   `python -m core.test_reels stage-a --account @handle --cluster "<Strategy Cluster>" [--format "<Format>"] [--day1 YYYY-MM-DD]`



   freezes the preceding-nine attention baseline from the qualification Reels (their 48-hour numbers, 72-hour before 2026-10-26; a removed Reel is



   topped up from Zernio), declares the test (Tester role, checks set) and refuses an unqualified account or a second



   running Stage A. Then 3 ECs × 3 RVs, assigned with `POST_ID:EC_ID:RV_ID` (test-reels-tracking).



   Scoring per RV: views or reach ≥1.5× the baseline median, 3-second watch ≥60%, skip ≤40%, reach/views ≤ the account's frozen baseline reach/views (signed by Vincent 2026-10-25);



   ≥2 strong ECs; batch USR (reach-weighted organic US) ≥30%; PVR (profile visits / reach) ≥2.5%.



   Fails → one 9-Reel USR repair, then one 9-Reel PVR repair, per Cluster. **A Stage A PASS moves the account to



   Production** (Macro 5) on the same account. The owner can PASS or FAIL any test as an exception.



3. **Tracking** is Zernio's job: pre-assign post ids, the hourly `reels-read-sync.timer` polls until each Reel is 48 hours



   old and freezes it, then organic US (+ profile visits and 3-second watch from Stage A) are due for the owner (Today



   task + hole.fm push). Failed tests and discarded accounts are never polled or reminded. Details: test-reels-tracking.



4. **Funnel** (Macros 7–9) and **economics** (10–12) follow; Polaris below.







## ICP and Position — when they change (owner rules, 2026-10-14)







- **Position = PVR.** Change it (POS-02 × ICP-01) only when 2 distinct Strategy Clusters, each with passing attention



  and organic US ≥30%, still have PVR <2.5% after their own full 9-Reel PVR repair (equal age, ≥3,000 reach), tracking



  and account checks pass, and no Cluster passed Stage A. A Position failure changes the Position, never the ICP.



- **ICP = the desire test.** Each Stage A Cluster carries ≥3 Reels on ICP-01's desire and ≥3 on one alternative from the



  ICP-01 card (tag each Reel `desire=icp|fumble|joke|beauty|choose_me|other`). A Cluster counts against ICP-01 when the



  right audience is reached (organic US ≥30%) and the alternative wins: ≥1.5× the reach per Reel and at least the same



  PVR. 2 distinct Clusters → consider ICP-02 (POS-01 × ICP-02). Both → POS-02 × ICP-02.



- Low organic US is a distribution repair (setting, language, music, US cues), never an ICP vote. Failed Reels, low



  reach, subscribers, buyers and NET (Polaris) never change the ICP or the Position.



- Tests marked Failed and tests of discarded accounts **still count** as evidence.



- Only the owner starts, freezes or cancels a new version, on the ICP & Position page. Never rewrite ICP, Position or



  Brand Core cards; propose, with the evidence from `--review`.



- When the owner is confused, explain with a concrete example (Cluster, numbers, which side won), not with rules.







## Team, owners and decisions







- `GET /api/team?format=md` (or Settings → Team & roles → Copy for Codex): the team, who owns each kind of Today task and



  the confirmed decisions / work in progress / open questions. Read it before planning. Act on **confirmed** decisions only;



  open questions are the owner's.



- Today tasks carry `owner` (a member id such as `ceo` / `coo`, or `ai`) and `owner_label` when the account has a team.



  A creator working alone has no members: no labels. Your tasks are the `ai` ones (assign, ids, declare, batch, reach, match,



  Normal / Trial Reels cadence). Never do a member's task for them (calls, Insights numbers, account setup).







## Weekly KPIs and OKRs (Goals)







- `python -m core.goals week [--fresh]`: this week's targets vs actuals (Account OS cadence per account, this month's key



  results), what is behind pace. Weekly targets are calculated; never type them.



- Log what Zernio can't see: `python -m core.goals log --account @handle --kind stories|carousels|trial_reels|normal_reels



  [--n N] [--post POST_ID]`. Every Trial Reel you schedule through Zernio: log its post id as `trial_reels` (Zernio can't tell



  Trial from Normal). Never log a post that wasn't made.



- `python -m core.goals okrs --month YYYY-MM` prints the month's OKRs; the owner sets them on the Goals page.



- Behind-pace rows become Today tasks with an owner; Monday gets one push with the week's targets.







## Production health







Today → **Production health** card (`core/production_health.py`, in `/api/operating-state` as `production_health`): one



row per account × Cluster × Format of protected Production, or of a Stage A PASS still missing its Production record. Each



row shows mature Reels, Reels awaiting readings, views and reach against the frozen baseline (separately, by median, at the



72 h freeze, accepted 72–96 h), USR/PVR against 30% / 2.5% (reach-weighted), the queue, evidence time, the status and the



next action. A click opens every Reel with its links, IDs, publish and observation times and missing fields. Statuses:



Within target / Below target / Waiting to mature / Missing data (UNSCORED) / Baseline or policy not configured.



Policy `pm-001` (state/production_monitoring.json, versioned): 9-Reel windows; attention floor = median views OR reach



≥1.0× the baseline; 2 consecutive below-target windows → one owner task "Review Production performance". One weak Reel or



window never triggers it. Read it with `python -m core.production_health --live`. Never edit the policy: a change is a new



version the owner approves. Never treat missing readings as 0.







## Polaris







Subscribers, first buyers and NET per 1M views for 14 days / 30 days / all time (`GET /api/polaris?window=14|30|all`),



from Zernio daily views and HoleAI's chatting stats. Every number is **Maturing** until 250K views, 400 new subscribers



aged 7 days and a full 30-day cohort; a Maturing number never moves any status. Business signal only.







## Bridge (bio) pages







A published, enabled bridge page assigned to an account is that account's bio page: it ticks off the account's bio-link



task, and its visits → link clicks and clicks → card clicks feed the Funnel and each test's own date window. Never serve



Instagram's crawler or link checker different content from visitors (cloaking gets every account on the page disabled).







## Agency accounts (other agencies' own Marketing)







- Each HoleAI agency account (one agency, many creators) gets its own Marketing instance automatically (server: `/srv/hfm/tenants/<id>`, provisioned by



  `tools/tenants/provision.py` every 2 minutes; `sudo /srv/hfm/venv/bin/python tools/tenants/provision.py` runs it now).



  Same address, `dashboard.holeacquisition.com`: the HoleAI login decides whose instance a person reaches.



- Its data never mixes with this account's. Never copy this account's data, accounts or settings into an instance.



- Its own Codex uses the API with a token from their Settings → Codex access, the skill from `GET /api/codex-skill` and



  the holefm tool from `GET /api/codex-cli` (CLI + MCP server, `dashboard/assets/hole/holefm.py`).



  Never give them SSH, the repo or this account's tokens. Platform admin (instances, provisioning, the kit): `hole-fm-admin` skill.







## Key endpoints







Read: `/api/operating-state`, `/api/control`, `/api/campaigns`, `/api/accounts`, `/api/business-state`,



`/api/qualification-read?test_id=`, `/api/polaris?window=`, `/api/funnel`, `/api/funnel/mappings`, `/api/bridge/status`,



`/api/zernio/test-reels?profile=&days=`.



Write (dashboard; mostly the owner's): `POST /api/qualification-read` (+ `/row`, `/assign`, `/sync`, `/decision`,



`/override`), `POST /api/campaign` (create; `action: fail|unfail|update`), `POST /api/accounts` (create, edit, discard),



`POST /api/business-state` (ICP/POS/BC cards, pair lock, versions). Prefer the `core.test_reels` CLI on the VPS.







## Changing dashboard code







- Edit the PC repo, then keep the PC and the VPS **identical**: `python -m core.vps deploy` rsyncs the repo up (state/



  excluded), so a VPS-only edit is lost and a stale PC file overwrites a fix. Compare md5s after a copy.



- Restart `reels-dash` after Python changes (modules stay cached). Stage logic and wording go in `core/operating_state.py`,



  not page JS. The base CSS hides plain `<section>` elements: use divs.



- Before deploying a logic change, stress-test it on a copy: copy the app to `/tmp/re-sim` on the VPS (code + `state/*.json`,



  no `.env`), fake Zernio / push / bridge, and check qualification, Stage A, repairs, decisions, Failed / Discard, the



  Macro ticks and the ICP / Position triggers end to end.





## Owner workflow corrections (approved 2026-10-16)





- Require initial bio/bridge and Stacked destination-link setup only after qualification has passed, Stage A is declared, and Account Role is Tester. Missing bio/bridge or Stacked destination links must not block qualification or create automatic create/update/schedule link reminders for qualification-only or failed accounts. Keep missing tracking evidence truthful once required; preserve later-stage and Production link-health monitoring.


- Test/batch FAIL affects that Test only. Strike out or mark the account's qualification failed only after the owner's explicit account-level **Fail qualification** action. Keep qualification status, role, Test results/history and owner exceptions separate. Do not automatically restore historical account failures when their provenance is ambiguous.


- These are approved intended owner rules. Verify the current live code and deployment receipt before claiming implementation or publication; updating this skill is not deployment. Preserve other agencies' behavior when shipping an owner-only correction. Do not infer a new batch count, view threshold or scoring policy.




- Preserve explicit/manual link-setup requests and user edits separately from automatic reminders; do not blanket-delete them or infer a lasting account count from a one-off request.


- When asked to plan the week, first read the current live stage/account counts and actual last-week Tests and outcomes; summarize simply with a few numbers. Then derive tasks with reasons: accounts to set up, approved Reel/Carousel quantities, review timing/KPIs, owners and dependencies. Separate planned from published, Test results from account status, and output goals from performance thresholds. Use supported dates and existing KPIs; reuse canonical tasks and exclude confirmed bug-generated clutter.
