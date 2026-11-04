# HoleAI chatbot behaviour (V1)

The full settings-by-settings contract is `output/opus-audit/opus-review-2026-10-10/HOLEAI_ARCHITECTURE_V3.md`. This page summarises what the code does. It reimplements the observable dashboard controls; it does not claim to reproduce any vendor's private model or algorithm.

## One turn

1. **Ingest.** A fan message (Playground, or Stacked polling) counts one turn. Session rule: after 6 hours of silence, the next fan message starts a new session, and any locked offer from the old session becomes *unpurchased*.
   **She waits for him to finish** (owner QA 2026-10-12). She starts writing only once he has been quiet a moment, so a burst of his messages gets one reply that answers all of it. Each new message of his starts the wait again; a message he sends while she waits costs nothing. The wait is about 4 s after a message that reads finished (a question, a goodbye, asking to see something, 12+ words), about 10 s after an open one, and about 25 s after one that reads cut off ("heyy", "omg", trailing "and" / comma / "...", a photo with no words). A fan who texts in bursts gets his own pace (his usual gap ×1.1, ×1.5 when cut off; up to 45/60 s). It never waits past 75 s after his first message of the run. Quick replies halve the waits; Instant never waits. The wait counts toward her reply time, so a finished message is answered as fast as before. Her data: 42% of his turns are 2+ messages, a median 24 s apart; she answers a median 18 s after his last. Why panel: "Waited N s for him to finish". Code: rules.ts `settleDelay`; tests/settle.test.ts.
2. **Brain (advisory).** Reads intent, heat (0 normal, 1 flirty, 2 suggestive, 3 explicit), purchase request, decline, requested items (negations removed), service type, vulnerability and hard limits, with quotes from the fan's message. A failed or uncertain reading never sells. A quote that does not match the fan's words makes the reading uncertain (no selling) but the fan still gets a reply.
3. **Policy (code + saved settings).** Decides the stage, the beat, the heat ceiling, whether to send a PPV, which media and at what price. Everything is explained in the inspector's reasons.
4. **Writer.** Performs the plan in her voice as 1–3 bubbles, or the fixed script text is used as saved.
5. **Guards.** Run before anything is queued. A repeated, copied or greeting bubble is dropped from the draft, unless that would drop the answering first bubble or leave only a stub ("u?", "haha"). Any other failure regenerates the draft once with the reason; a draft that only needs rewording (repeats, the same slang, too many questions, a pasted caption) gets one more try; a malformed reply is regenerated once. Otherwise it stops. Rate limits and provider hiccups are retried up to three times with backoff.
6. **Approval and delivery.** Review mode needs approval. Delivery adds typing time per bubble. Stacked sends go through the outbox, which is a dry run until Live sending is on.

## Selling rules (from the dashboard)

- **First PPV** (D2′): *Messages before first PPV* is how long she warms a fan up. Once it is reached, the first PPV goes out on a warm moment: the latest message flirts or shows interest, and the fan has warmed up this session. A fan who never warms up is offered later: at twice the setting at 1.00× *Aggressiveness*, at the setting itself at 2.50× (no waiting for a warm moment).
  - Never on a turn that needs an answer first ("are you real?", a direct question, a correction, a complaint) and never as the fan says goodnight or leaves.
  - Before the setting is reached, only a clear request for a **specific approved item** can be sold (decision D1).
- **Build-up.** From the Tease stage (*Rapport turns*), the writer is told which item the policy will drop next (same script order, ladder, approval, audience and heat rules) and steers the scene toward it without naming, pricing or sending it. Nothing is teased when nothing is lined up.
- **Next PPV** comes after *Turns to raise the price* heated turns (fan heat ≥ 1) following the last resolved offer.
  - A buyer who stays calm (no heat) is offered the next step after twice that many messages since his purchase at 1.00×, down to that many at 2.50×: the same rule as a first PPV for a fan who never warms up (2026-10-11).
  - Purchase interest alone never counts; friendliness is never treated as intent.
- **One locked offer at a time.**
  - While it is locked, the bot teases the fan to open it and sends no new paid step or attachment.
  - After *Turns to raise the price* heated turns or the *Aggressiveness* nudge window, whichever is longer (3 messages at 1.00 up to 9 at 2.50), or a new session, it becomes *unpurchased*. It stays unlockable and selling waits for the next session; from 2.00× *Aggressiveness* she gets one more try in the same session after *Turns to raise the price* heated messages (a different item at the same price). With *Negotiation* on (the default), that try is its cheaper version instead (below).
  - The ladder climbs only on a confirmed unlock (D4). A purchase (even of an unpurchased offer, or after a decline) lets selling resume this session.
  - How hard the locked item is nudged follows *Aggressiveness*; never invented deadlines or scarcity; playful pouting when the fan ignores it is in character (owner rule); haggling is *Negotiation* (below).
- **Mass messages** (Stacked, 2026-10-11). Her mass messages reach each fan's chat as creator-side messages HoleAI did not send. The poll matches each one to her recent mass messages: same kind, same words, sent while that mass went out.
  - A match is part of the chat, never a person taking over (before this, one mass message stopped the AI for every fan on the list). The AI does not reply to it; his reply to it is answered as usual.
  - A mass PPV is recorded as a waiting PPV: she nudges it for the *Aggressiveness* window and sells nothing on top of it. Its payment matches by its PPV id (or amount and fan), and his purchase gets her thank-you. It never moves her ladder; anchoring still reads its price.
  - A message she types herself in the Stacked app is still a takeover.
- **Negotiation** (Selling → Negotiation; owner flow 2026-10-12; on, 40% biggest discount, $8 lowest price, cheaper version on, deals for buyers on).
  - **His haggle signal** on a waiting PPV (`haggleOf`: keywords first, the Brain's `haggle` reading for messy wording):
    - *names a price* ("$30?", "i'd do 20"), *asks for a deal* ("can u do it cheaper", "any deal?"), *complains* ("so expensive", "too much", "$50 for that?"), or none.
    - A number at or over the price is him buying. Money trouble ("i'm broke") is never haggling: an objection, no new price, the PPV stays open.
  - **He names a price or asks for a deal:** she negotiates at once.
    - His number: she meets him in the middle (within $5 of the price she just takes it).
    - No number: "fine… just for u", resent halfway between the price and her lowest. He never has to name a price.
  - **He only complains:** she holds the price playfully ("lol im worth it"), no number, never something else instead.
    - Her nudges on that PPV count as holds too.
    - After her holds (by *Aggressiveness*: Relaxed 1, Balanced 2, Assertive 3, Max 3) she gives in on his next message: "fine… just for u", halfway to her lowest.
  - **Her final price:** he pushes again on her deal, or lets it sit through one nudge. She resends it once more at his number (never under her lowest) or her lowest, says it is as low as she goes, and then just chats. Never lower.
  - Every deal is the same item re-sent; the one it replaces stays unlockable. Prices are clean ($5 steps from $20, whole dollars below), never under her lowest.
  - **Her lowest price** for an item is its list price minus the biggest discount ($50 → $30), never under the lowest price setting (never under the $5 floor).
  - **He lets a PPV go without haggling** (unpurchased): from *Balanced* up, once a session, a milder item at her lowest price for that step, after the same *Turns to raise the price* heated messages as any next step (Funnel pacing holds). Never after a deal this session.
  - **Everyone** negotiates, buyers and whales too, unless *Deals for buyers* is off (then a playful firm no).
  - **Never:** fake deadlines, "sale", begging, other content offered while she holds the price (writer check "Offers something else instead"). A bare number he is not offering ("i spent $10 on lunch") is not haggling.
  - She may say only the deal price (and, on a deal, the list price it comes down from: anchoring); the money guard allows exactly those. A hold says no price at all.
  - A fan who lets it sit is nudged for the *Aggressiveness* window (3 messages at 1.00, 9 at 2.50); after that she just chats and the offer stays open.
- **Nothing left to sell.** When every script step is used up (and, with *Vault auto-select*, every ladder step or approved item the fan does not have), the writer is told so: no promise, tease or "next part", and the "what she has" preview never lists items the fan already bought or items no step can sell. A free page points to its VIP page when the fan asks for more.
- **Returning fans.** The writer is told what the fan has unlocked and what an earlier session left unopened (still unlockable), so she never re-sells or forgets it; the old locked offer becomes unpurchased at the new session and can be re-offered once the pacing gate opens.
- **Declines.** A decline releases the locked offer and stops proactive selling for the session.
  - A cold reply sets Quiet: no new media.
  - A neutral reply clears Quiet.
- **Backing off.** *Cold turns before backing off* counts turns of silence: consecutive unanswered outbound messages, follow-ups included. No more follow-ups after that (D5).
- **Prices.**
  - **Script Center steps** keep their saved price and are sold first, in saved order, when the script fits the fan (active, AI mode, his fan lists, time window).
  - **Her script steps go out on pacing whatever the chat's heat** (owner 2026-10-12): she picked the items and the order and warms him up toward them herself; the heat rule (never hotter than the chat) only limits what the AI picks itself.
  - **Step prices** (owner 2026-10-12): **Free** on is free; a typed price is that price; **Free off with no price** ("Auto") takes her Funnel steps for this fan: his place on the ladder for the first one (big spenders higher, never under what he paid last), then the next step up from the paid step before it, staying at her top step. A sent step keeps the price it went out at. Older $0 steps stay free (`pricedScripts`, server/rules.ts).
  - **PPV ladder** (Creator AI Settings → PPV ladder) prices everything else. Vault auto-select picks an approved item and charges the current step when no script step is due: no script for this fan, the script is finished, or its next item is spicier than the chat so far.
  - **A specific request** is sold at its script price when the item is on a script step, otherwise at the current ladder step.
  - **Anchoring** (2026-10-11): the ladder never goes below the last price he paid, a script step included. It starts at the first step priced at or above that purchase.
  - **Big spenders start higher** (Selling, on): a fan who has spent a lot on her page (his Stacked total, refreshed daily) starts at the highest step priced at or below a tenth of it, never the top step. $300 spent on the default ladder means a $27 first PPV; a new fan starts at $12. Pacing and heat rules are unchanged.
  - Floor $5; $500+ goes to a person when human chatters are on. The writer never states a price, except the one a negotiation move gives her (Negotiation, above).
- **Never left without a reply.** If every caption for a drop fails an item check (it describes a different item, or copies the step's context), she sends a normal reply and the drop waits for his next message; nothing is recorded as sent.
- **Media.**
  - Approved items only.
  - Never service-typed.
  - Never above the heat ceiling: fan's session heat + 1, so the bot never escalates a fan who hasn't reciprocated.
  - **Heat climbs with the price** (2026-10-11): step k of the ladder aims at an even share of her heat range. When the only item under the ceiling is milder than the one he last bought and a hotter new item is waiting, she warms the chat toward that item instead of selling the milder one for more; a calm buyer, or one past the wait, gets the milder item.
  - Never an item restricted to a fan list the fan isn't in.
  - Never an unrelated item when the fan named something.
- **Script Center.** Saved order, AI or manual mode, fan lists, fan-timezone windows, custom delays, fixed or AI-written templates, follow-ups and content tags (which pick vault media when a template's own attachment was already sent).
  - Progress is tracked by template id, so edits never shift fans.
  - Manual scripts can be sent by a chatter under takeover.
- **Fan-list overrides** are stored, not applied ("Saved now, used later").

## Stops and safety

- **Pause, takeover, a human reply (in the Playground or on Stacked), Pause AI and global Stop** cancel generating, queued and unsent work immediately. Resuming never resurrects old drafts.
- **Hard limits** (minors or age-play, non-consent, incest, bestiality, incapacity, meetups, threats) hand off to a person. **Vulnerability** (money trouble including debt and gambling losses, distress, intoxication) stops selling for the rest of the session.
- **Escalations notify, they do not take over** (owner rule). Complaints get a reassuring reply with no selling that turn; switched-on calls and customs get a yes and a question about details; unclear custom requests get a question about what they have in mind. In each case the team gets a notification (`GET /api/notifications`) and the AI keeps the chat. **Only refunds, chargebacks and payment disputes hand the chat to a person.** Switched-off services are declined politely.
- **Output guards:**
  - no prices, no promise of anything free (a refusal like "nothing free over here" is fine)
  - no "sending it / here it is / check your messages" unless an item is attached
  - no greeting in the middle of a conversation, no reused line of hers, no copied example line
  - no links, contact details or sensitive words
  - nothing above the heat ceiling and no hard limits
  - no assistant phrasing
  - no repeats with this fan or across fans
  - not far longer than she writes
  - no leaning on the same slang ("rn" when two of her last four bubbles had it), at most two questions, no pasted caption idea
  - her location stays private unless *Location* is set to share
- **AI identity:** truthful when asked (unchanged).

## Costs

- Both model calls are reserved against the spend limits before any request.
- Reported usage replaces reservations; unused reservations are released.
- A Brain result that arrives after a cancel is kept and reused, so the same fan message is never billed twice.
- Every HTTP attempt is logged on its model call (OPUS-025). An attempt the provider rejects (429/502/503) is not billed and leaves no reservation; a dropped connection keeps its reservation because it may have been billed.
- The daily limit counts spend since 00:00 UTC; the total limit counts everything.

## How she texts (realism, 2026-10-11)

Each rule is in the prompt and checked on the draft. A draft that breaks one is trimmed, then regenerated once, then let through: a soft rule never costs the fan a reply.

- **Questions.** No question if her last reply asked one (or two of her last three did). Services and drops are exempt.
- **Openers.** Never the same opener ("aww", "hehe", "haha", "omg"…) as one of her last 4 replies.
- **Her life.** Topics she shared about herself in her last 12 bubbles (studying, gaming, music, the gym, food…) are rested unless he asks. What she shares comes from her bio, **Her facts** (Persona) and the Today card.
- **Length.** 1–2 bubbles for anything he wrote in up to 12 words (one short bubble for a few words); up to 3 for longer messages and drops.
- **Emoji.** Capped to her habit, from 5+ voice lines: none if she never uses them, 1 per reply if rarely, up to 3 if often.
- **Leading.** On a short message (4 words or fewer), and every 4th reply, she brings something up herself instead of interviewing him.
- **No nagging.** A locked item comes up only on messages the Aggressiveness dial picks, never two replies in a row, and whenever he asks about it.
- **Aggressiveness vs pacing** (as the dashboard says: "Pacing sets when she sells. How hard she sells is aggressiveness"). The Funnel pacing numbers are never changed by the dial. The dial sets: how long and how often she nudges a waiting PPV (3 messages and 1 in 5 at 1.00×, 9 messages and every one at 2.50×, never two in a row), how bold the nudge is, how long a fan who is not heated waits past the pacing (2× at 1.00×, none at 2.50×), and from 2.00× one more try after an ignored PPV.
- **Undescribed vault items.** An item with no description is sent to the writer as "details unknown": she calls it by its type (my new pics, a little video) and keeps it a mystery, never inventing outfits, colours, places or acts. File names and ids (IMG_4821.MOV, ast_…) are never shown to her. *Describe with AI* fills descriptions: photos from the image, videos from four frames across the clip.
- **Several messages in a row.** Each new fan message cancels the reply in progress; one reply goes out after he pauses, and she is told to answer all of his messages together, not only the last.
- **Attitude.** Playful, a bit sassy, teases and lightly roasts. Never customer service or a counsellor; never catalog wording for her sets.

## Voice notes, memory, check-ins and fan photos (2026-10-11)

- **Voice notes (Stacked; Stacked Settings → AI on this page).**
  - *After a purchase*: a thank-you right after he buys.
  - *Sometimes*: that, plus now and then in a sweet moment (heat ceiling 2 or below).
  - Never with a paid message, a service request or a handoff, and never within 5 messages of the last one.
  - Spoken by Stacked in her active AI voice; without one, the same words go out as text.
- **Auto-remember (on).** Name, age (18+), job, city, pets, hobbies and favourites he states are accepted at once. Health, money, family trouble, sexual details and anything that would change a team fact still wait for approval.
- **Check-ins (Automation → follow-ups).** If he goes quiet after an AI reply, one AI-written check-in after the follow-up delay (at least 4 hours; 6 by default). No selling. His reply cancels it, and a check-in never schedules another.
- **Fan photos (Stacked; on).**
  - A vision model (Mistral Small 3.2, Qwen3 VL as backup) describes what he sent, explicit included, as `[sent a photo: …]` in his message. The Brain and the writer decide the reply from it.
  - A possible minor, non-consent, violence or animals: the chat is paused and handed to a person, with no reply.
  - The look is counted in the spend caps.

## Playground (2026-10-11)

- **Funnel tracker** under the chat header: Rapport → Tease → First PPV → Ladder with this page's pacing, the ladder steps (bought, waiting, let go, next), and what comes next ("2 more messages before the first PPV", "2 of 3 heated messages toward the next PPV ($18)").
- **Test settings:** Aggressiveness, Funnel pacing and Negotiation for this test chat only (`playground.config`); her own settings never change. "Use her settings" clears them.
- **Why:** her moment for the latest reply and the lines of hers the writer was shown (`Job.voiceMoment`, `Job.voiceLines`), plus the decision's reasons.
- **Save as voice line:** the button beside a reply of hers adds it to Persona → Voice lines under that reply's moment (and this chat's Aggressiveness level on a selling moment). `POST /api/creators/:id/voice-lines`; a line already there only changes its moment.

## Her voice (Persona → Voice lines, 2026-10-11)

- **Voice check (on).** After a draft passes every guard, a second, cheaper model (the Brain's) compares how it is written with her lines for that moment.
  - A miss gets one rewrite with the reason; the rewrite is never checked again.
  - If the rewrite fails a guard, the first draft goes out: the check never costs him a reply.
  - It runs only when the moment has at least 3 of her lines. About $0.0001 a reply (roughly 10% of a reply's cost).
  - Switch: Persona → Voice lines → *Voice check*. The Playground's Why shows its result.
- **Learn from her chats (Stacked pages).** Runs on its own the first time the voice editor opens (and again on *Read her chats again*). It reads her latest 30 chats (read-only, no model cost) and keeps only her own good replies:
  - lines she typed herself, never HoleAI's sends, mass messages, PPV captions or tips;
  - short (≤160 characters, ≤28 words), in her casual style, with no links, handles, prices, "free" or his name;
  - answering him within 30 minutes, with him writing back within 6 hours.
  - They are sorted into moments (by her words for nudges, thank-yous, goodnights and no's; otherwise by what he said, a first reply being a greeting), at most 6 per moment.
  - They wait as suggestions in each moment card with what he said. *Add* puts one under its moment, *Add all* takes every suggestion, and *Skip* hides one for good. Nothing is added until she does.
- **Save as voice line** (Playground) adds one of the AI's replies under its moment.
- Up to 500 voice lines (was 50).

## Her vault (Stacked → Vault → AI can sell, 2026-10-11)

- **Describe new items automatically (on).** After each sync and each poll, the vision model describes up to 10 new items a page that have no description, within the model spend limits.
  - Her own descriptions are never touched.
  - An item the models refuse waits a day before another try.
  - *Describe with AI* still does all of them at once.
- **Switch on described.** One click switches on every described item for selling. She checks the heat and saves; nothing sells before that.
