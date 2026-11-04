# Morning brief (2026-10-13): Scarlett's launch

## Where it stands
- **HoleAI runs on the VPS.** https://ai.holeacquisition.com is the real dashboard now. Sign in with your usual password.
- **Live Scarlett = QA Scarlett:**
  - aggro 1.8, Luna's pacing (rapport 6 · first PPV by 10 · 4 heated turns);
  - scripts only: Free → $20 → $40 → $60 → $80 → $120;
  - deals up to 40% off;
  - 74 voice lines, and all 193 of your flags and likes.
- **Safe by default:** Live sending is off and there are no pilot fans, so no real fan gets an AI message until you switch it on.
- **Backups:** nightly at 3:30 on the VPS (14 days kept); a copy from before the move is on this PC in data/backups/.
- **Rollback:** about 5 minutes (docs/DEPLOY.md). The PC live server is stopped, so the two never both run.
- **QA** stays on this PC, local only: http://127.0.0.1:8790.

## ⚠️ The one risk to watch: AI speed at US prime time
At US evening (your morning), the AI hosts slow down: a Brain read took 24–70 s on DeepInfra, 17 s on Venice. When a read times out the AI is "uncertain", and **an uncertain read never sells**. That's why some test chats waited long for their free pic. Done so far:
- Venice added as the first host;
- the Brain limit raised to 40 s;
- a reply never fails on a slow or empty answer.

With a 2–3 fan pilot there's about one call at a time, so it should hold. Watch the first replies: if they take more than about a minute, the next step is your call. Options:
1. a slimmer Brain read (fewer words out, faster, free);
2. a faster model for the Brain (I'd price it on OpenRouter first).

**Update 2026-10-13 midday: fixed.**
- **Cause:** Venice and DeepInfra were rate-limiting (HTTP 429), and every reply waited on them first. First replies in the test round took 8–15 min.
- **Fix (your OK, "Test + switch hosts"):** same model on a new route: Friendli → AtlasCloud → SiliconFlow.
- **Measured:** Brain read 6.4 s (was about 50 s). Writer 1.7 s alone, 5.6 s with 8 at once. No refusals on a sexting prompt.
- **Cost:** about $0.003 more per reply (Friendli lists $0.50/$1.50 per M on OpenRouter).
- **Also fixed:**
  - a slow writer retries on the next host instead of redoing the whole reply;
  - the clean-up never cuts her only question when the plan says ask.
- **Re-measure anytime:** `npx tsx tools/eval/host-speed.ts --parallel 4` and `npx tsx tools/eval/brain-bench.ts --limit 10 --models "deepseek/deepseek-v3.2@friendli"`.
- **The wait that's left is pacing:** Luna's settings hold her first reply 4–8 min on purpose. Lower it in the pacing settings if you want faster first replies.

## What changed in the bot overnight
Built from the audit of your 75 flags and 118 likes. Each fix sits where the problem starts, not on one phrase.

| Your flags | Fix |
|---|---|
| Made things up: "scrolling", random gaming, "missed ur message" (21) | She only sees what the turn needs. One "invented something?" check rewrites it. The quoted bad lines in my own instructions are gone. |
| Second thoughts off-topic or answering herself (17) | Only while sexting; one bubble; never after her question |
| Rapport questions (13) | Every rapport reply reacts and asks one real question; questions without "?" are recognized |
| Captions (13) | A free pic counts as a drop; no question on a drop; the caption teases a real detail of the item |
| Sexting (13) | **Scene tracker:** she knows where you two are (kissing → hands → clothes → oral → sex), leads one step further, never skips, and never narrates the room |
| Hoodie and classes while selling lingerie (3) | Near a drop she's home and wears what the item shows |
| **The free pic never came** (found by my auto fans) | Her vault file names ("RQbxiMe4uW") made every caption fail its check, and a failed drop was then recorded as sent. Both fixed. |

Also new:
- **Auto fans** in Playground → Auto fans:
  - "Ready for selling" chats that start at the free pic, the PPV or the unlock;
  - rapport and PPV selling runs with 7 kinds of fans, built from real fan lines and your own test lines.
- **She waits for him to finish typing** before writing.

## Test rounds overnight
**Round 1** (00:29, 14 auto fans, about $1, several fixes landed mid-round). Selling worked:
- free pic → $20 → $40 for the buyer;
- "can u do $10?" → "i don't usually do discounts but for you… special just for my cali boy" at $15, bought;
- "im broke" → no new price, "we can keep flirting til then".

Found and fixed during the round, each at its source:
- a vault file name leaked into her text ("HGlyGy4EJv: …"); a last-step guard now strips them;
- "can't unlock anything" with no PPV was read as a broken PPV ("lemme check it for u"); money talk is an objection now;
- "that's bold lol" instead of flirting back when he asked for a kiss;
- "just scrolling or what?" guesses;
- "what's ur cod gamer tag?";
- "check this pic from earlier…";
- "u begging is so cute";
- "ready for round 2" before anything happened;
- a fan got no reply when his greeting matched another fan's.

**Round 2** (01:09, all fixes, 14 fresh fans). It stopped at about message 10 when QA hit **its $5 daily AI limit**: your QA plus tonight's rounds, $5.38 in total. I did not raise your limit.

What it showed on the final code:
- **Rapport:** warm, one real question, remembers his details, no "scrolling" unless he said it.
- **Drops and sexting:** the fast sexter got the free pic, then "ok since u asked so nice... i pulled my top down for u in this one" ($20, bought), then "that white crop top never stood a chance", which is the item's real outfit. The slow sexter's payoff was "that little peek at my cleavage got u huh / babe how did i look".

Fixed from it:
- The Brain read "i'm throbbing thinking about u" as small talk; it now rates the hottest part of a message.
- Two questions in one reply, one of them without a "?", slipped past the check.
- A free-pic caption offered a custom ("i can wear something u like") while your customs are off.

Also fixed after reading every round 2 chat in full:
- **His reaction to the free pic** ("damn") was ignored ("you say that a lot, maybe we should game together sometime?"). The Director now knows it's his answer to her pic: she takes his reaction, flirty and a little proud, and hints there's more.

Still open, small:
- ~~Guitar story retold~~ **fixed:** something from her day she already told him isn't brought up again unless he picks it up.
- Concrete gaming plans ("i'm usually on after class") can still slip through after he invites her.

**Round 3, the confirmation round:** QA's daily limit raised to $8 (your OK). Started 10:04 on the final code with 14 fresh fans. It runs slowly because the AI hosts are slow at US peak (see Reply speed below).

So far:
- Rapport and flirting read right ("lol u don't waste any time do u / whats ur name handsome / tell me something fun about u first 😏").
- Free pics land at his moment.

Fixed from it:
- "Scrolling" in 6 of 8 chats (her own habit from her chats, and your most-flagged word): now only after he says it.
- She thanked a tip he only claimed ("u weren't lying about that tip"): only a tip the platform recorded is acknowledged now.
- Two causes of fans getting no reply: an empty or garbled AI answer twice in a row, and a greeting matching another fan's.

**Your spot check:** QA is local now, so use this PC at http://127.0.0.1:8790 → Playground → Scarlett. 👍 or 🚩 as usual.
1. **Tyler · 🤖 Asks a lot:** rapport with a fan who asks her lots.
2. **Cody · 🤖 Fast sexter:** free pic, $20 PPV bought, sexting.
3. **Luis · 🤖 Names his price** (the older Luis): "can u do $10?" → her $15 deal.

## Your steps
Open https://ai.holeacquisition.com → Settings → AI connection: the **Launch checklist** at the top shows each step in green when it's done (it updates itself).

1. **Keys: done 2026-10-13.** You pasted the Stacked and WaveSpeed keys in Settings → AI connection → **Connections**. They're encrypted on the server, and only the last 4 characters ever show. No .env copy is needed anymore. Tap **Test** next to Stacked once: it should name your Stacked account.
   - Telegram, DropFans and Fanvue keys go in the same place when you need them.
   - Members only see their own Stacked and WaveSpeed keys. Telegram, Fanvue and OnlyFans show as "coming soon" for them.
   - **Prompts** (same page, admin only): every engine prompt, with Edit and Reset to default, plus the full prompt of the last reply.
2. **Spot check (10 min):** the 3 chats I list below. 👍 or 🚩 them.
3. **Settings → AI connection → Stacked card:**
   - add 2–3 pilot fans;
   - set **polling to 15 seconds** (it's off on live, so the bot wouldn't see their messages);
   - then switch **Live sending** on.
   - Limits are $10 a day and $5 lifetime ($0.04 used). Raise the lifetime limit before more fans.
4. **Phone alerts (30 s):** on your phone, open https://ai.holeacquisition.com → Settings → Phone app → turn notifications on. You then get "PPV sold", "a reply failed" and the team alerts during the pilot.
5. **Firewall:** kept open (your answer: you use AdsPower from outside). `tools/deploy/firewall.sh` stays ready if you change your mind.
6. **Daily backup copy to this PC:** the copy works (tonight's 3:30 backup is already here). Windows needs admin rights to schedule it, so run this **once** in an admin PowerShell:
   ```powershell
   schtasks /Create /TN "HoleAI backup copy" /SC DAILY /ST 04:00 /TR "\"C:\Users\Administrator\Documents\New project\creator-chatbot\tools\deploy\pull-backup.cmd\"" /F
   ```

## Decided for you (say if you want otherwise)
- **Reply speed / AI hosts (fixed with your OK):** this morning about 62% of AI calls hung. AtlasCloud, one of our only 2 allowed hosts, was at 0% uptime during US evening (fan prime time). **Venice added** as a third host on QA and live (same model, $0.27/$0.39 vs $0.26/$0.38 per M tokens, keeps no data). Baidu was skipped: a Chinese host may refuse explicit chats. Venice was rate-limited at first, and the bigger cause was our own **25 s Brain limit**: at US peak a read takes 24–37 s, so half were cut off and paid again on the 5×-pricier backup. The limit is now **40 s** (the voice check's 25 s), on QA and live.
- **Whale pricing:** a whale skips script steps priced under what he already paid.
- **Brain speed:** kept for the pilot.
- **First PPV:** Luna's 10, though your own chats average 18. You chose "Luna's settings are the sweet spot".
