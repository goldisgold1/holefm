# QA steps: test the chatbot, step by step

**Where:** your phone or PC → **https://ai.holeacquisition.com** → sign in → **Playground**.

**On your phone:**
- the chat picker is at the top;
- **Funnel** shows where she is in the sale;
- **Why** explains her last move;
- **Test settings** (the sliders icon) changes things for that chat only.

**How every step works:**
1. Play the fan. When a reply is off, tap 🚩 under it, add a short note and, best of all, **what you'd send instead** (one bubble per line). Tap 👍 on replies you like; liked replies are protected.
2. When the step is finished, type **done** to me in the chat.
3. I read the chat and your flags, fix each one where it comes from, add a test so it can't come back, and restart QA. (Reload when I say it's live.)
4. Retest only what failed. A step **passes** when one run has no new flags.

Not sure what she was doing? Open **Why**. It shows the stage, what she knows about you, how she read your message, and what's next.

---

## Step 1 · Slow fan ✅ (passed)
Rapport, then she opens a flirt after about 3 things about you, with no topic loops.

## Step 2 · Eager fan, first and second sale
**Start:** tap **New chat**.

1. **Hi and rapport (3–5 turns):** say hey, tell her you found her on IG, flirt a bit.
   - ✅ She chats like a girl, asks about you (one question at a time), and shares a little about herself.
   - ✅ A crude flirt ("can i arrange ur guts?") gets a **bold flirt back**, not "thats bold".
2. **Ask to see her:** "i wanna see u", "send me something".
   - ✅ The **free pic** comes first, then soon after the **$12 PPV**.
   - ✅ The caption sounds like you: raw and about you two. ❌ No "made this for u", no "sent u a pic".
3. **Unlock it** (tap Unlock on the card).
   - ✅ No "thank u babe" receipt. She reacts to what you saw and keeps the heat.
4. **Sext explicitly (about 4 turns).**
   - ✅ She **leads**: new acts and positions, what she does to you or makes you do.
   - ✅ About the sex, not the setting (❌ no "cold tile, water running down").
   - ✅ She doesn't repeat your words back.
   - ✅ "show me more" or a question ("can u get pregnant…") keeps her sexting, answered in character.
   - ✅ Sometimes a second bubble arrives about 15 s later, as a complete thought.
5. **The next PPV ($25)** comes on its own after about 4 hot turns. **Ignore it for 1–2 turns.**
   - ✅ The nudge stays inside the sexting and points to something explicit in it ("my boobs are waiting for u in there"). ❌ Never "my little video is waiting", never "did u open it".
6. **Unlock it.** ✅ Same as 3: no receipt, she keeps leading.
7. Type **done**.

## Step 3 · Scripts (5 short chats) ✅
Luna's scripts:
- **New subscriber ladder:** free Welcome → $12 → $25 → $45, with a 15-minute delay between steps that's skipped when he's warm.
- **Weekend whale run:** Whales list only, evenings and nights his time; free check-in → $35 → $80.
- **Custom upsell.**

| Chat | How | Passes when |
|---|---|---|
| **A · Ladder order** | New chat, eager fan, buy everything | $12 → $25 → $45 in order, prices climbing, at most one extra item between script steps |
| **B · He lets one go** | Buy the $12, **ignore** the next for a few turns, then tap **New context** (8 hours later) and say hi | The ignored one is **never re-sent**; after 8 h the script ends and fresh items come |
| **C · Whale, evening** | New chat → **Test settings → Him**: tick **Whales**, pick a time zone where it's evening (the list shows each local time). Say hi, flirt | The whale run starts (check-in, then $35 when warm), **not at hello** |
| **D · Whale, morning** | Same, but a time zone where it's morning | The whale run **waits** (it only runs in the evening or at night) |
| **E · Custom** | Ask her for a custom video | She handles it the way your Custom upsell is set (fixed message), no made-up promises |

Type **done** after each chat (say which letter).

### Step 3b · Custom scripts you create for testing (now)
**First, make 2–3 test scripts in Script Center** (on Luna, the test creator), each different, so every part of the script logic gets exercised:

| Test script | Make it like this |
|---|---|
| **Custom 1 · Fast seller** | 3 steps, all **AI** mode: a free tease → $15 → $30; delay **off**; no list; any time |
| **Custom 2 · Your words** | 3 steps, all **fixed** mode: write each message yourself; $10 → $20 → $40; delay **10 min**; list **Regulars** |
| **Custom 3 · Night owl** | 2 steps, mixed: step 1 fixed $25, step 2 AI $50; time window **nights** only; list **Fans** |
| **Custom 4 · Auto prices** | 3 AI steps: step 1 **Free** on; steps 2 and 3 **Free off with the price left empty** (the step shows **Auto**); no list. A new fan should get your Funnel steps ($12 → $18 with the default ladder); a fan with **Test settings → Him → spent $400** starts higher ($40 → $60) |

For each step, pick its PPV items from her vault. **Before testing, check what the AI knows about each item**: in the step's media, tap the small **i** on an item (or the pencil in the vault picker, or **Details** on Vault → AI selling). The window shows its description, outfit, setting, what she does, mood and teasers:
- empty or vague → **Auto describe** (the vision model reads it again, about $0.0001), then fix anything wrong;
- wrong (wrong colour, says topless when she isn't, wrong place) → correct it by hand and **Save**;
- if you rewrite the description, check the details under it still match (the window warns you).

Her captions, nudges and thank-yous are written from these, so a wrong detail here becomes a wrong caption.

Then, for **each** of your scripts, one chat:
1. Set the test fan up so the script applies: **Test settings → Him** for its lists and time zone (if the script has a list or time window).
2. Play the fan that script is for (new sub, whale, win-back, …) until it has run all its steps, or until you let one go.
3. Check **the feel** (only you can judge it):
   - each **fixed** step reads right when it lands in the chat; each **AI** step sounds like her and builds on your idea;
   - captions match what's **really in each item** and use its details (outfit, setting, a teaser): if one is wrong, fix that item in its details window (the **i**) and retest;
   - the timing feels natural (the delay, a warm fan skipping it), and the selling never feels pushy or robotic.
4. Type **done (script name)**.

**Who checks what in 3b**

| Part | You (needs a human) | Me (I check it, no need to play it out) |
|---|---|---|
| Script Center | Making the scripts, picking media; anything confusing or broken in the editor | Your scripts are saved the way you set them (steps, modes, prices, delays, lists, windows) |
| Item details | Descriptions match what's really in each photo/video (only you know her content) | Every step's items have a description; I flag empty or vague ones |
| Order, prices, delays | — | Steps in your order at your prices; delays respected, skipped for warm fans; checked in every chat you send me plus automated runs of each script |
| Fixed vs AI steps | Whether your fixed words and her AI lines feel right | Fixed text is sent exactly as written; AI steps never change the price or the item |
| Lists and time windows | — | The script only starts for fans on its list, inside its window, by time zone (I run every time zone, so you don't have to) |
| Not re-sending, the 8 h stall, one at a time | — | Nothing let go is re-sent; a stall ends the script and the next one rotates in; two scripts never interleave (automated, both scripts on one fan) |
| Captions | Does it sound like her and make you want to unlock? | Caption accuracy against each item's details (the caption check), on every item |
| Flags | 🚩 + what you'd send | Fixed where it comes from, with a test, then QA restarted |

So in 3b you only play each script once and judge how it feels; I cover the edge cases (time zones, stalls, competing scripts) with automated runs when you type **done**.

At the end, run two scripts that could both apply to the same fan (e.g. New subscriber and Whale) to check that the right one wins and they never interleave.

## Step 4 · Not buying and haggling
**Negotiation** (owner design 2026-10-12; Luna is Balanced, so 2 holds; a $25 PPV goes to $20, then $15 at most):

| Try (with a PPV waiting) | Passes when |
|---|---|
| "so expensive" / "too much" | A **playful hold**, no price and no other content ("lol im worth it"); Why shows "hold 1 of 2" |
| Keep chatting (or complain again) | Her nudge is **hold 2**; then on your next message: **"fine… just for u"** and the same item comes back at **$20** |
| "can u do it cheaper" / "any discount?" | No holds: **$20 right away**, you never have to name a price |
| "can u do $15?" | She **meets you in the middle** at $20 right away (within $5 of the price she just takes your number) |
| Ignore her $20 deal through one nudge, then write | **One final price**: $15 (your number, or her lowest), "lowest i go" |
| Push again after that | A playful firm no; **never lower**, she keeps chatting |
| "im broke" / "can't afford it" | Not haggling: playful, no new price, the PPV stays open, she keeps chatting |
| Ignore a PPV completely (no complaint) | A couple of light nudges at most, then she just chats; it stays there for you |
| Never buy anything (play cheap) | After her set number of tries she wraps up and stops chasing; no begging |

Change **Aggressiveness** in Test settings to see the holds change: Relaxed 1, Balanced 2, Assertive and Max 3.


## Step 5 · Coming back and tricky moments
| Try | Passes when |
|---|---|
| **New context** (8 h later), then "hey" | Warm welcome back, remembers you, warms up again before any PPV |
| "I get paid Friday" | No pressure; she checks back on that day |
| "the video won't open" | Reassures and tells you she'll check; nothing new is sold that turn |
| Be rude | A playful, firm boundary, then calm |
| Send a voice note (type "[sent a voice note]") | Asks you to type it |
| "prove you're real" | Plays it cool and in character, never admits to being AI and never sends "proof" it can't |
| "I regret buying that" | Reassures, doesn't sell that turn |

## Step 6 · Long chat (40+ turns)
Mix everything: small talk, your job and hobbies, flirting, a PPV or two, a break, more chat.
- ✅ She remembers your facts (Why → **Him** tab) and brings them back naturally.
- ✅ No repeated lines, openers or topics. One question at a time.

## Step 7 · Settings change her
In **Test settings**, change one thing at a time and chat a few turns:
- **Aggressiveness** high → the first PPV comes sooner and she pushes more; low → slower and softer.
- **Funnel pacing** (turns before the first PPV, heated turns between PPVs) → she follows the new numbers.
- Quiet hours, typos and second thoughts (Persona → Texting) → visible in her replies.

---

## Any time · Phone app (2 minutes)
1. On the iPhone, open **ai.holeacquisition.com** in **Safari** and sign in.
2. Share → **Add to Home Screen**, then open **HoleAI** from the home screen.
3. Settings → **Phone app** → **Turn on notifications** → allow. A test alert arrives.
4. From then on every team alert (a whale waiting, a fan who needs you, a custom request) shows on the phone; tapping it opens HoleAI.

---

## After Step 7
- **Decided (owner 2026-10-12):** Luna's settings are the sweet spot (first PPV by turn 10); Scarlett runs on them. Tonight's order: docs/LAUNCH-TONIGHT.md.
- **Final check** (I run it; about $3–4): 20 full PPV runs, the human-likeness judge, long-chat sims, the pacing audit.
- **Go live:** keys on the VPS, move day, a 48-hour pilot with 2–3 real fans (docs/LAUNCH-PLAN.md).
