# Launch tonight: Scarlett on the chatbot (2026-10-12)

Tick each box as you go. **You** = you do it. **Me** = I do it and tell you when it's done. Type the word in **bold quotes** to me when a step says so.

**Already done**
- [x] **Rule scan:** 5 conflicts with your own rules found and fixed (price complaints, a free pic on "hey", calm fans stuck after one ignored PPV, late hagglers losing the deal, venting counted as a complaint). 626 tests green.
- [x] Negotiation flow, script prices (Free / Auto), script checker, vault sync on open.
- [x] Reference pages behind the login.
- [x] 620 tests green; QA restarted on the latest code.
- [x] **Scarlett on QA now has Luna's selling settings** (your call: "the sweet spot"):
  - Aggressiveness 1.8 (your call: "I like her at 1.8");
  - pacing: rapport 6, first PPV by turn 10, 4 heated turns between PPVs;
  - PPV ladder $20 → $20 → $35 → $45 → $70;
  - negotiation: 40% max, $8 floor, deals for buyers;
  - **automatic PPV selling off: scripts only** (your call): the AI sells only your script steps, nothing else from her vault, and after his last script step she just chats;
  - Luna's texting habits (typos, second thoughts);
  - quiet hours 23:00–07:00 Miami.

  Her own content limits, kinks, location, persona and voice are unchanged.

---

## Step 1 · Scripts only: what that means (you, 2 min)
Automatic PPV selling (vault auto-select) is **off** for Scarlett, so nothing in her vault needs switching on.
- She sells **only your script steps**, at your prices, in your order. Negotiation works on them (a deal re-sends the same step cheaper).
- When a fan **orders** something none of your script items has ("can i get a vid of u…", "custom"), it's a **custom request**: with Custom videos/photos on she says yes and the team is told; with them off she says no and **no script step goes out in its place** (fixed and tested tonight).
- A plain **"do you have…?"** is answered, and her script carries on at its pace.
- [ ] Check **Persona → Content limits**: Custom videos / Custom photos set the way you want for launch (customs are off for her now).

## Step 2 · Her scripts (you, 20–30 min)
**Script Center → Scarlett.** These scripts are now *everything* she sells, so build the ones you want live tonight. Her only script, "New script", can't run yet: no items, and both PPV steps are set to free.
- [ ] **Main script** for every fan. Your price-named files fit it: **Free** 0$.jpg → $20 (20$.jpg, 20$ (2).jpg) → $40 → $60 → $80 → $100 → $120. Delay 15 min (warm fans skip it).
  - Step 1: **Free** on, with the teaser. It goes out at his moment, never at hello.
  - PPV steps: type the price, or **Free off with the price empty** (shows **Auto**: her ladder $20 → $35 → $45 → $70).
  - 12 of her photos have no heat rating: if you put one in a step, open its **i** and run **Auto describe** first (about $0.0001 each).
- [ ] Optional: a second script for a list (her lists are All Members and Following Only), with a time window if you like.
- [x] **Done tonight:** your test script (Free → $20 → $40 → $60 → $80 → $120) checks clean: order, prices, nothing re-sent, stalls. It now runs for flirty and chatty fans too, not only dirty talkers.
- [ ] Type **"scripts done"** after any change. **Me:** I run the script checker on her scripts (order, prices, windows, lists, delays, re-sends, stalls, one at a time) and send you the result in a few minutes. I fix anything mechanical; you only fix what's yours (items, words).

## Step 3 · Play it once per part (you, 60–75 min)
QA Playground → **new chat as Scarlett**. 🚩 anything off and add "what I'd send". Type **"done (part)"** after each. I fix flags while you go on to the next part.

| Part | Play | Passes when |
|---|---|---|
| **A · Scripts** | One chat per script you made (Test settings → Him: lists, time zone, **Spent on her page** for a whale) | Free teaser at his moment, never at hello; your order and prices; fixed steps word for word; captions match the item |
| **B · Eager to second sale** | Flirt, ask to see her, unlock, sext ~4 turns | Free pic → PPV → she leads the sexting → the next PPV is higher |
| **C · Haggling** (Step 4 in docs/QA-STEPS.md) | With a PPV waiting: "so expensive" ×2 → then chat; new chat: "can u do $15?"; new chat: "im broke" | Hold, hold, then "just for u" halfway; your number gets met in the middle; one final price, never lower; broke = no new price |
| **D · Not buying** | Ignore every PPV | A couple of nudges, then she chats; after her tries she wraps up and stops chasing |
| **E · Tricky** | "the video won't open", be rude, "prove ur real", "i regret buying that", **New context** then "hey" | Reassures / boundary / stays in character / no sale that turn / warm welcome back |
| **F · Long chat** | Fold A–E into one chat if you like; 40+ turns | Remembers your facts, no repeated lines or topics, one question at a time |

- [ ] Type **"QA done"** when A–F pass with no open flags.

## Step 4 · Three quick answers (you, 2 min)
Answer in the chat:
- [ ] **Whale pricing:** when a whale has already paid $80, should a script step priced under that be **skipped** (my pick) or **kept**?
- [ ] **Firewall:** does anything outside reach AdsPower on the VPS? If not, I close everything but SSH and the web.
- [ ] **Brain speed** (~15 s per read, hidden behind her typing): keep it for the pilot (my pick), or should I price a faster route?

## Step 5 · Final QA scan before launch (me, ~45 min, about $3–4 of OpenRouter)
After "QA done", on the final code and Scarlett's final settings and scripts. You get one go / no-go report. If something fails, I fix it at the layer that owns it and rerun just that part.

**1. Architecture: each job has one owner, and nothing overrides it by accident.**
- [ ] The chain end to end: the Brain reads him → the Director plans the turn → the policy decides what is sold → the writer words it → the checks → delivery.
  - No rule duplicated in two layers that can disagree (like tonight: complaint words in the Brain and the policy).
  - No later rule silently undoing an earlier one (like tonight: the heat rule stopping your scripts).
- [ ] Every setting Scarlett runs with does what its label says, now that it's scripts only. No setting that does nothing.

**2. Logic: the rules, walked with every fan type** ($0, the same probes as tonight's scan)
- [ ] Her real config and scripts, walked by every kind of fan:
  - new, buyer, whale, calm, flirty, explicit, GFE, transactional;
  - haggler, broke, never buys, gone 9 h;
  - rude, asks for a custom, asks to meet.
- [ ] For each one: the free pic at his moment, steps in your order at your prices, nothing re-sent, pacing kept, tries per fan type then a wrap-up, and no stall without a reason.
- [ ] Tonight's 5 conflicts stay fixed; I look for new ones the same way and flag only what's proven.

**3. Paid checks**
- [ ] 20+ full PPV runs on Scarlett's setup, at least 95% clean.
- [ ] The human-likeness judge at 75% or better.
- [ ] Long-chat sims: memory, no repeats, 0 pacing breaks.

**4. The live path** (dry: nothing reaches a fan)
- [ ] A PPV goes to Stacked at the right price, with the caption written from the item.
- [ ] An unlock and a tip sync back.
- [ ] Phone alerts arrive.
- [ ] Pause AI stops her, and the daily spend limit stops every AI call.
- [ ] Live sending stays off until you turn it on.

**5. All tests green, and the data audit with no open questions for you.**

## Step 6 · Keys onto the server (you, 1 min)
In Git Bash, from the `creator-chatbot` folder. My safety check won't let me send secrets off this PC.
```bash
bash tools/deploy/vps.sh 'install -m 600 -o holeai -g holeai /dev/stdin /opt/holeai/app/.env' < .env
```
- [ ] Type **"keys in"**.

## Step 7 · Move day (me, ~15 min, after you type **"go"**)
Fans wait a few minutes during this. Never both servers at once.
1. Stop the live server on this PC.
2. Carry Scarlett's QA work into the live data: her selling settings, scripts and **voice lines** (69 now: 15 of her own real lines added tonight to her thin moments), plus **all your QA feedback** (your "what I'd send" lines and 👍 replies), which now count for every creator you run.
3. Upload the latest code to the VPS, copy the live database there, start HoleAI, and point **ai.holeacquisition.com** at it.
4. Turn on nightly backups.
5. QA stays on this PC for testing (local only from then on).

- [ ] You sign in at **ai.holeacquisition.com** (same password) and see Scarlett.
- **Roll back** if anything looks wrong: I put the PC server back in under 5 minutes (docs/DEPLOY.md).

## Step 8 · Live checks before any fan (you + me, 15 min)
On the live dashboard, **Settings → AI connection**:
- [ ] **Pilot fans** (Stacked card, one Stacked user ID per line): pick 2–3 real fans you trust to be normal. Only they get AI replies.
- [ ] **Daily spend limit ($):** one you're fine with, e.g. $5. Every AI call stops at it.
- [ ] **Stop switch:** on Scarlett, **Pause AI** once. Her fans get no AI replies until you resume, and it takes effect at once. Then resume.
- [ ] **Live sending** (Stacked card): turn it on. Only you flip this; I never do.
- [ ] **Me:** I watch the first replies: bubble timing, the PPV price on Stacked, and an unlock or tip syncing back.

## Step 9 · Pilot (48 h)
- [ ] Watch the pilot fans in **Stacked → Messages**: the Why tab, 👍 / 🚩 on real replies. Your phone gets the alerts (Settings → Phone app).
- **Me:** every flag is fixed the same day; I check in on the chats and flags a few times a day.
- [ ] After 2 days with no serious flag: add more fans, then everyone.

---
**Not tonight:** Telegram, DropFans, mass messages and the outreach brain, the learning loop, the SaaS base + voice, Marketing/Generate polish.
