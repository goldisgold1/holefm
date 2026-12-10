# hole.fm launch brief: read this first

Every Claude session and every helper reads this before deciding or building anything for hole.fm. It holds Vincent's goal and newest definitions, in his words, and how work is done here. When this file and an older note, SOP, Google Doc or PDF disagree, this file and the rules of record win. Last updated: Dec 2 2026, about 05:30 ICT (PC Claude).

## 1. The goal (his words)
- **Mission:** "we are finding product market fit" (Nov 14). In two steps: "1) find views market fit 2) find product market fit" (Nov 22). Views prove a position first; money proves it after. One whale is not proof, several whales are (Nov 22).
- **Money:** scale Scarlett, then 4 models at $5K/month each = **$20K/month** (Nov 26). $200K/month stays the ultimate goal; a new vehicle (YouTube) is added once this is stable. Chatting goes to an outside agency later (15-20% of profit), after the funnel brings subscribers.
- **Revenue comes from Instagram whales;** Facebook is repurposed content and nice-to-have (Nov 14).
- **The machine (his vision, Nov 28-29):** an autopilot marketing machine that sources, makes, tests, judges and scales by itself under the rules. "we only review positioning, make models, approve results." The machine passes and rejects Reels on its own once its checks are proven; Vincent and Elle look at outputs weekly, or daily if they like, and flip what's wrong. Account and phone work that needs a human goes to a human. The Bird's-eye and HUD show the whole machine at a glance: macro (each model's path to PMF) over micro (subsystems as lights, the one bottleneck). Few words, pictures first.
- **Launch (Dec 2):** "finish the audit and all system in place so we could launch"; "Get the list to 0"; "i dont want to launch a half ass systems".

## 2. What launch means: the finish line
1. **All 29 parts of the Nov 30 audit pass.** The 15 chain steps: 1 Sourcing, 2 Label reader, 3 US fit of sources, 4 Vertical sort, 5 Stage A pick, 6 Reel making, 7 Captions and 1080p, 8 Check before posting, 9 Posting, 10 Reading results, 11 Test verdicts, 12 PMF ladder, 13 Profile and link, 14 Chatbot, 15 Money tracing. The 14 side systems: A Market map, B Carousels and Stories, C Analyst judgments, D Lights and control, E Wake loop, F Market bot, G Connector, H Phone posting, I Burner pool, J Bonus poster and posting switch, K Look reader, L Persona reads and profile setup, M Face and body lock, N Telegram selling.
   - A part passes only when: a real item went through it end to end; if it judges, it scores at least 80% against Vincent's or Elle's answers (90% target); its light tells the truth; its rules match its code; it has 0 open items.
   - Scores: `docs/gemini-review-1130/finish1202/subsystems.json` (Dec 2: 0 of 29 pass).
2. **The finish list is at 0:** every item proven working, decided, or replaced by a later word of his. File: `docs/gemini-review-1130/finish1202/finish_list.json`; part per item in `item_parts.json`.
3. **Then the machine runs itself.** Work order is the money line first: Making, Captions and 1080p, Check before posting, Posting, Reading, then Stage A and verdicts, Sourcing and labels, Positioning, Chat, Money, Carousels and Stories, Lights and server, Bots, Board and screens, then the second model (Vivian). The list still goes to 0; the order decides what comes first.

## 3. His newest definitions (don't drift; newest wins)
- **Positioning** = face/body (including look family: "latina, asian, white etc, waysian" (Vincent Dec 2: "Waysian is White Asian mix"); adult age bands only) × persona (Reel half: outfit + hair; profile half: bio + call to action, avatar, highlights, grid, pinned posts, Stories) × content (verticals). Source: his Nov 26 market-space plan, which he called "The latest one i set tecently", not the old SOP.
- **Readers that name things** (personas, positions, formats, verticals) look at the whole market at once, name what they see like a human, and merge when a group already exists. Never a pre-written list (Dec 2).
- **Verticals** replace clusters (format + desire); the target is 80+ source Reels each. A pile that passes the birth gate becomes a vertical by itself; Vincent can Undo (delegation, Dec 2).
- **Stage A:** 6 Reels, read 48 h after the last one, against the Dec 1 bar. An attention fail swaps the vertical. US share under 30% with attention passed gets a USR repair sized to the miss, never a swap (his correction, Dec 2: "didnt we under 30% us share we need to run usr repair ??"). Production is volume, not a test.
- **Making:** Higgsfield, Wan up to 30 s. The smart prompter (Gemini) watches the source VIDEO ("we only use gemini cause it can watch video", Nov 30). The job starter switches on at launch and gets proven ("when we launch seitch it on and check if it work").
- **Review:** the machine decides only through checks proven on the answer key. Until then Elle approves every Reel and flips verdicts; face and hair stay her call. Gemini is on behind a $5-a-day cap (Dec 2).
- **Chat:** judged on Stacked chats only; Telegram stays out of her learning by default.
- **Screens:** Board only, no new pages; picture-first, few words, no codes. Mockup first for anything visual. "Port" means full redesign, never simplify. A step on autopilot is never his heist or task.

## 4. Who decides
- **Claude decides** everything else by his goals and records the reason with his words (Dec 2: "decide the rest yourself all of it base on our goals visions"). The machine approves itself where the rules allow (verticals, remakes inside the cap).
- **Still Vincent's:**
  - payments and top-ups;
  - phone and live account actions;
  - messages in his name;
  - his own holds and buttons;
  - the face/body of a live model;
  - secrets and sign-ins;
  - chatbot prices;
  - creative POS and profile text he reserved;
  - answer-key labels;
  - spending outside the caps;
  - any permanent delete.
- **Caps:** Gemini $5 per UTC day (`clients/gemini_route.py`); Higgsfield 150 credits a day and 4,000 a month (job starter); R-SPEND $50 a day, $200 a month, $30 a job.

## 5. How work is done here (the anti-drift contract)
1. **Done means a real item went through and was checked.** Otherwise say "built, not proven". Evidence words: works / built, not proven / reads as / reported, not checked / not verified.
2. **Before building or deciding, pull his newest words on the topic and quote them in the brief.** Index of all his messages: `docs/gemini-review-1130/finish1202/vincent_messages.jsonl` (refresh with `extract_vincent_messages.js`). Rules of record on the server (`state/rules_of_record.json`) are the source of truth. No quote means ask; don't guess.
3. **Build nothing he didn't ask for.** A missing piece is a one-line suggestion, never built quietly. Never change a design he likes.
4. **Builders work on separate parts that share no files.** The number running at once is set by server load and the deadline (during the Dec 2 /goal push, up to 6). Every builder follows `docs/BUILDER_RULES.md`. PC Claude checks each build on the server before it counts. A helper's report is a claim.
5. **Engineer skill on every step.** Tests first (watched red, then green). Back up before every edit. Check pins (`grep -l <path> /opt/hole-mcp/private/active-config.json /etc/hole-mcp/*-worker.json`). Restarts only at a quiet moment. Releases for pinned files.
6. **Never:**
   - print secrets, tokens, .env values, keys or cookies;
   - run `tests/test_dashboard_accounts.py`;
   - use `pkill -f` or `pgrep -f`;
   - open `/opt/holeai/data` or Self's database;
   - raise age checks or write "under 18";
   - show Elle money or positioning numbers;
   - copy the Imperium PDF texts to servers or bots.
7. **Messages to Vincent are short,** in three parts: works, needs you, problems. Details live on the tracker, https://claude.ai/artifact/DyJ865KcMMsALiBNBf5gWd. Numbers carry MEASURED / TARGET / GUESS.
8. **Every helper brief** starts with "Read docs/LAUNCH_BRIEF.md, then docs/BUILDER_RULES.md" and runs on Opus.

## 6. Where things are
- **Launch switch sheet:** `docs/LAUNCH_SWITCHES.md`. Every hold, its old value and the launch order.
- **Tracker** (his view): https://claude.ai/artifact/DyJ865KcMMsALiBNBf5gWd. Its sections are the 29 parts, the finish list and the decisions.
- **Audit and decisions log:** `docs/gemini-review-1130/AUDIT-vincent.md`.
- **Server:** `ssh -i ~/.ssh/<YOUR_SSH_KEY> root@<YOUR_VPS_IP>`, repo `/home/admin/reels-expert`; backups under `/root/ap1129/AUDIT_ENG/`.
- **Memory index:** `C:\Users\Administrator\.claude\projects\...\memory\MEMORY.md` (the launch-brief note points here).

## 8. Money stays off until the upgrades are finished (Vincent Dec 2 ~05:30 ICT)
"i dont top up on purpose so we can finish upgrading so i dont waste money on unfinished and half ass thing"

- **Order:** finish and prove everything that can be proven without spending (tests, dry runs, replays on stored real items, shadow reads). Then he tops up (Zernio, WaveSpeed, phone, the speech reader if needed). Then the first real batch proves each part, and the switches go on (job starter, production batches).
- **What is held now:**
  - production batches and auto-release (`state/production_autorelease.json` on=false, batch_mode=false since Dec 1 23:20 CET; the old values are kept in `held_before`);
  - the job starter (`state/job_starter.json` on=false);
  - Stage A opening (blocked until release F02, which stays out of the first release round).
- **Gemini stays on** behind the $5 cap for the reviewer shadow reads that build its answer-key score (measured 3 calls, about 2 cents, in the first 18 minutes). Say "pause Gemini" to stop it.
- **Do not** start a render, a job or any paid call except a capped proof read that a build needs.
- **Remaining small path:** a remake waiting in Review → Remakes can start one render if the Producer picks it up (1 of 5 would, per the Dec 2 dry run). Watch it; never approve one for him.

## 7. State at the last update (Dec 2, about 05:30 ICT; update this block as things change)
- **Machine off:** Zernio unpaid since Dec 1, WaveSpeed at $0.04, phone offline since Nov 28 (all Vincent's). Gemini back on since Dec 1 22:57 CET behind the $5 cap.
- **Thursday batch is HELD** (his words, section 8). A pre-flight helper is making a readiness sheet for the first real batch after he tops up.
- **Finish list:** 251 open for launch (72 on the launch path) plus 24 on the own list. 29 parts: 0 pass, 11 blocked by the outages.
- **His answers (Dec 2 ~05:15 ICT):** launch = Scarlett's line (Vivian and YouTube after); EC36 scrapped (reversible); the 24 items that fit no part are on their own list; overnight he allowed one dashboard restart and the first protected-file release (backups and rollback).
