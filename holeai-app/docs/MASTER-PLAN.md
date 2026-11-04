# HoleAI master plan (2026-10-11)

Chatbot first: it is the product. Then the platforms, so it can launch. Everything below is either **done and tested**, **you** (needs your material or decision), or **next** (my build list, in order).

## Where we are

| Area | State | Evidence |
|---|---|---|
| Model stack | DeepSeek V3.2 as Brain and writer (DeepInfra, AtlasCloud); Grok 4.3 backup writer | `data/eval/substy/MODEL-STACK.md` |
| Rules follow the dashboard | Every setting wired: pacing, ladder, scripts, aggressiveness (0.05 steps), fan lists, CRM notes, customs, voice lines | 346 tests pass; 40/40 rule scenarios |
| Funnel pacing | Offline: 20 conversations (4 presets × 5 fan types), 75 checks, all pass. Live on the production models: 6 conversations, 25/25 checks; every message answered; prices climb $12 → $22 → $40 → $45 | `output/evals/*-funnel*/REPORT.md` |
| vs Substy | Beats it on every hard check (false sends, memory, time, AI honesty, stalled buyers). On how human it sounds, the automated judge called it a tie (4.94 vs 4.89). My blind read of 10 chats went from Substy 9, HoleAI 1 (before the realism fixes) to HoleAI 1 win, 6 ties, Substy 3 (after four realism rounds); two of the three wait on your Spanish and meet-up decisions | `data/eval/substy/PHASE4-RESULTS.md`, blind pack in `output/evals/*-blind-pack/` |
| Stacked | **Stacked Mode** beside OnlyFans and Fanvue: 10 pages, every API endpoint, HoleAI's own pages fed by Stacked, AI chats through Stacked | 10 Stacked Mode tests; read-only check against your real account |
| Voice lines | Tag each line with its moment (small talk, flirty, heated, after a buy, pouting, saying no); the writer uses tagged lines for that moment | 4 tests; checked on the test copy |
| Realism | No question twice in a row, varied openers, rested life topics, his length mirrored, her emoji habit, she leads now and then, no nagging the locked item, attitude instead of counsellor talk | code-checked on every draft; `output/evals/CHANGELOG.md` round 7 |
| New AI features | Voice notes on Stacked (off by default), auto-remember basic facts (on), Her facts on the Persona page, "miss you" check-ins (follow-ups switch), fan photos understood, explicit included (on); minors and non-consent go to a person | 13 tests |
| Her voice (night of 2026-10-11) | Voice lines by moment (19 moments) and Aggressiveness level; **Voice check** (a cheaper model checks each reply sounds like her, rewrites clear misses, ~10% cost); **Learn from her chats** (her best real replies as suggestions, Add / Add all / Skip); Save as voice line from the Playground | 395 tests; live judge 4.3–5.0 on voice |
| Selling (night of 2026-10-11) | **Negotiation** (ask his price, one deal, never under her lowest, cheaper version after a let-go, buyers pay full); **big spenders start higher** on the ladder; a ready buyer is always pointed to the waiting PPV; price and heat climb together; **mass messages** never stop the AI and a mass PPV is tracked | Live: funnel 9/9, aggressiveness 5/5, negotiation 11/11 |
| Vault (night of 2026-10-11) | **Describe new items automatically** after each sync and poll; **Switch on described** in one click (she still saves) | 4 tests; mock vault |
| Playground | Funnel tracker, test settings for one chat, her moment and lines in Why, Save as voice line | checked on QA |

### Fixed today (found by the new tests)

1. **Auto mode never sent anything.** The reply was approved, then saved back as "ready", so in auto mode every reply waited for a click (and a new fan message cancelled it). Found by the Stacked end-to-end run.
2. **Prices dropped after a script.** After the $40 script step the ladder restarted at $15. Now the ladder never goes below the last price he paid.
3. **Calm buyers got one offer, ever.** Repeat offers needed "heated" messages. Now a calm buyer is offered again after twice *Turns to raise the price*.
4. **Aggressiveness barely changed nudging.** A locked offer expired after *Turns to raise the price* (3) heated messages, before the dial's window (up to 9). Now it stays open for the longer of the two: 2 nudges at 1.00, 8 at 2.50.
5. **A fan was left with no reply.** "Watching a *film*" tripped the wrong-item check (her *Film portraits* set) three times. The check now reads only bubbles about content. If a drop's caption still fails, she replies normally and the drop moves to the next message.
6. **Stacked system events would have been answered.** "X joined the chat" events have no sender and were imported as fan messages. Now skipped. Paid messages and tip requests sent by your team are imported as "[paid message $18] …".

## Part 1: the chatbot (priority)

### A. Before any real fan (blockers)

| # | What | Who | Why |
|---|---|---|---|
| 1 | Her real voice lines (30–50), tagged by moment on Persona → Voice lines | **you** | The writer copies her rhythm from these; untagged lines are picked by heat only |
| 2 | Her real scripts: steps, prices and a one-line context per step | **you** | Placeholder scripts are only for tests (`data/eval/funnel/placeholder-scripts.json`) |
| 3 | Stacked → Vault → **AI selling**: switch on what the AI may sell, set Soft/Spicy/Explicit, one line on what each item is | **you** | Synced vault items start off; the AI teases from that line |
| 4 | Rotate the Stacked API key (it was pasted in chat), keep it in `.env` only | **you** | Security |
| 5 | Pilot on Stacked with your test fan: pilot ID, Live sending on, review mode first, then auto | **you + me** | First real path through Stacked (`docs/PILOT-CHECKLIST.md`) |
| 6 | Blind read: 10 transcripts, ours vs Substy, on the DeepSeek stack | **you** (I rebuild the pack) | The judge model is saturated; your read is the real test |
| 7 | Confirm with Stacked: payments carry no PPV id (G4), no author on `message.created` (G5), every member is 18+ verified (G7) | **you** | Payment matching and age gating rely on these |

### B. Still to test

| What | How | Status |
|---|---|---|
| Cold, one-word fan (*Cold turns before backing off*) | Live run with a dry-fan persona; the offline Brain cannot produce "cold" | next |
| A fan coming back days later | Live benchmark s06 (big spender returns) and s12 (back after ignoring) | live, 2026-10-11 |
| Your team replying from the Stacked app | A message she types stops the AI for that chat; her mass messages do not (tested on the fake Stacked API) | pilot |
| 3 fan messages in a burst | Live audit: one reply that picks up the earlier messages, 3/3 | done |
| Fan sends a photo or voice note | Pilot; today it is read as "[sent media]" | next |
| 50+ message chats | Live run: repetition, memory, no re-selling | next |
| Natural reply speed, quiet hours | Pilot with *Natural* speed | pilot |
| Real vault upload and a mass message to a 1-fan test list | Dashboard actions on, your test fan only | **you** say when |

### C. Build next (order = expected revenue)

1. **Re-engagement.** Done: AI check-ins after silence (follow-ups switch). Next: win-back mass messages to expired subscribers.
2. **Vault auto-descriptions.** Done: new items are described automatically after each sync and poll (switch on the Vault page), and "Switch on described" approves them in one click. Check a few on her real vault before relying on them.
3. **Fan media understanding.** Done for Stacked photos and video thumbnails. Next: try it on real fan photos in the pilot and check both vision models accept explicit images.
4. **Haggling.** Done as Selling → Negotiation (defaults: 25% biggest discount, $8 lowest price, cheaper version on, no deals for buyers).
5. **Per-fan lists from spend.** Partly done: big spenders start higher on the PPV ladder (Selling, on). Next: auto-add fans to Stacked lists (Whales, Regulars) by spend, so list overrides and mass messages target them.
6. **AI voice notes.** Done (Stacked Settings → AI on this page; off by default). Needs her AI voice set up on Stacked; without it the same words go out as text.
7. **Webhooks instead of polling.** Replies in seconds instead of on the poll cycle; needs the server reachable from the internet (see Part 2).
8. **Results loop.** Per creator and fan list: unlock rate per step, revenue per chat, messages to first sale, your edit rate in review mode, complaints. Tune pacing from real numbers, not judges.
9. **Creator info.** Done as *Her facts* on the Persona page. Fill it in (you).

### Your decisions

1. Price anchoring as built (never below his last purchase, and big spenders start higher): keep?
2. ~~Haggling~~: Negotiation is built (2026-10-11); check its defaults on the Selling page.
3. ~~Spanish speakers~~: English only; she only speaks English (2026-10-11).
4. ~~Meet-up asks~~: she plays along without a yes or a no, "u gotta earn my trust first" (2026-10-11). Stacked Settings can switch it back to a handoff.
5. ~~Auto-remember basic facts~~: built, on (switch on Stacked Settings).
6. AI voice notes: built, off until you pick a mode. AI tip requests: not built; say if you want them.

### QA routine (no need to run scenarios all the time)

| When | Run | Cost |
|---|---|---|
| Every change | `npm test`: 395 tests, including every selling rule and guard | free, about 2 minutes |
| After a change to prompts, rules or models | `npm run qa:live`: funnel, aggressiveness, bursts, undescribed vault, negotiation, on the production models | about $0.25 |
| Same, when the change is about how she sounds | `npm run qa:bench`: 6 benchmark fans with the judge | about $0.10 |
| Once live | The Playground (you), Engine activity for failed replies, and a weekly look at a few real chats | free |

Scenario runs catch regressions; they do not find new problems on their own. Real chats do, so after the pilot starts, real chats replace most scenario runs.

## Part 2: platforms, from done to launch

### Stacked (done, piloting next)

- **Done:**
  - Stacked Mode with Messages, Fans, Lists, Vault (with AI selling), Posts, Mass Messages, Earnings, Links, Memberships and Settings.
  - HoleAI's Fan Center, Mass Messages, vault pickers and Creator Analytics read Stacked for Stacked pages.
  - Every write goes through *Dashboard actions*: off by default, so actions are previewed and logged and nothing changes on Stacked.
  - AI sending is separately gated by *Live sending* and the pilot list.
  - A Stacked mock (`tools/stacked-mock.ts`) runs the whole flow in tests.
  - End to end: `tools/eval/stacked-e2e.ts`.
- **Left:**
  - the pilot (A5)
  - webhooks (C7)
  - one real upload and one real mass message to a test list
  - an agency key with two or more creators

### Fanvue (next platform)

Fanvue has an official API with sign-in by OAuth. Same plan as Stacked:
- a client and a mock
- the Fanvue pages in the dashboard
- the AI path through the same outbox, pilot list and Live sending gates

### OnlyFans (decide later)

There is no official API. The options are a third-party API service or automating the creator's own browser session. Both carry account and terms-of-service risk. The Fanvue/Stacked path is safer to launch on first.

### Launch checklist (any platform)

- **Hosting.** Off this computer: a small server with HTTPS, so webhooks work and replies never stop when the laptop sleeps.
- **Backups and recovery.** Nightly database backup; restore tested once.
- **Monitoring.** Alerts when replies fail, the model provider is down, the spend cap is near or Stacked returns errors.
- **Spend caps.** Per creator, as well as the global daily and total limits.
- **Team logins.** Employee accounts with page permissions (the dashboard has them; not yet wired to HoleAI sign-in).
- **Privacy.** Message retention period; no fan text in logs or audit (already true); data export and delete on request.
- **Platform rules.** Each platform's rules on AI-assisted chat and disclosure, checked before launch.

## Order of work

1. **Now:**
   - restart your server on today's code
   - rebuild the blind pack on DeepSeek
   - live runs for the untested cases in B
2. **When your material is in (A1–A3):**
   - pilot on Stacked with the test fan: review mode for a day, then auto
   - fix what the pilot shows
3. **Then:**
   - C1 re-engagement
   - C2 vault auto-descriptions
   - C3 fan media
   - C5 lists from spend
4. **Before real fans at volume:**
   - hosting and webhooks (C7 + launch checklist)
   - the results loop (C8)
5. **Then:**
   - Fanvue
   - agency features
