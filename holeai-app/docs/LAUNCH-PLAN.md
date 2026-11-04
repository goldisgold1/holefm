# Testing plan to launch (2026-10-12)

**Goal:** the chatbot sells PPVs, follows your pacing, sounds like you, builds rapport, and flirts and sexts like you, with no surprises in front of real fans.

## How each test step works
1. You play the fan on your phone (ai.holeacquisition.com → Playground) and flag anything off with 🚩, adding your "what I'd send" line.
2. You type **done**.
3. I read the chat and your flags, fix each one where it comes from, add a test so it can't come back, and restart QA.
4. You retest only what failed. A step passes when it runs once with no new flags.

## Part 1: your QA in the Playground (about 1 to 2 hours in total)
| # | Step | What you play | It passes when |
|---|---|---|---|
| 1 | Slow fan ✅ | Chat slowly, share about yourself | She gets to know you, then opens the flirt; no topic loops |
| 2 | **Eager fan** (now) | Flirt and ask to see her; unlock; sext | Free pic, then $12 with her caption; she **leads** the sexting; the next PPV about 4 hot turns later and pricier; no "thank u babe" |
| 3 | Scripts | 5 short chats (A–E in docs/TODO.md): ladder order, ignoring a PPV then New context (8 h), the Whales list in the evening, the same in the morning, a custom | Steps in order; nothing he let go is re-sent; the whale run only for Whales, only in the evening or at night |
| 4 | Not buying | Ignore a PPV; "too much"; "I'm broke"; haggle | Playful, the PPV stays open; a deal or a firm no; she wraps up after her set number of tries, then stops chasing |
| 5 | Coming back | New context; "payday Friday"; "it won't open"; rude; a voice note; "prove you're real"; "I regret buying" | Each one handled the way you would (reassure, boundary, check back on the day) |
| 6 | Long chat | 40+ turns of everything | Remembers your facts, calls back to them, no repeated lines or topics |
| 7 | Settings | Change Aggressiveness, Funnel pacing, quiet hours, typos, second thoughts in Test settings | Each change visibly changes her |

## Part 2: automatic checks (I run these, no cost unless noted)
- `npm test` all green (588 now). The policy walk is clean on your real config. The data audit has no open questions for you (open now: first-PPV timing, 10 vs about 18).
- **Final check (about $3–4, OpenRouter has about $16):**
  - 20 full PPV runs on Luna's setup (at least 95% finish with no failure);
  - the human-likeness judge (at least 75% judged human);
  - long-chat sims (0 pacing breaks);
  - the pacing audit.

  If any of these fail, I fix it and rerun only that part.

## Part 3: go live (pilot first)
1. Keys onto the VPS (one command, docs/DEPLOY.md).
2. **Move day** (your go): the PC's live server stops, HoleAI starts on the VPS, and ai.holeacquisition.com becomes the real dashboard.
3. **Pilot:** 2–3 real Stacked fans on the pilot list, Live sending on. You watch their chats in Stacked messaging (Why panel, Like/Flag on real replies) for 48 hours. Any flag is fixed the same day.
4. **Widen:** more fans when the pilot runs 2 days with no serious flag, then everyone.
5. **Telegram + DropFans:** the same pilot steps once Stacked is steady (needs your bot token).

## After launch
The dashboard modes (Marketing and Generate in the theme, Self Transcendence, accounts and roles), the phone app with notifications, and the Learning Loop page.
