# Human-like architecture (design, 2026-10-11)

Source: the owner's own chats as Scarlett (green bubbles) with a long-term fan, shared as screenshots. They show how a real
chatter converses; the benchmark bot (Substy) only showed how a bot keeps a fan talking. This replaces the per-turn reply
template (react, share, ask) with a character that has a life, a Director that picks an intent each turn, and a writer that
learns conversational moves from real chats. Funnel pacing stays the gatekeeper: it decides when; everything here decides how.

## What the real chats show

| She does | Example | Owner |
|---|---|---|
| Lives a life that carries over days | clients not paying an invoice; editing content ("filmed like 45 pieces of me yapping"); an online class in 5 minutes; mom asking about a trip home; her birthday in 2 days | Her life |
| Gives updates on an ongoing thread | period day by day ("I see less blood today, so thats a good sign") | Her life (storyline beats) |
| Has a mood | "pretty sad actually", "so tired", "my sleep been shit" | Her life (daily mood) |
| Shares small moments of now | "a storm comin", "just cooked some pork", a photo of her food, a selfie | Her life (today) + life pics |
| Answers point by point | one short bubble per thing he said | Director |
| Reacts to his most specific detail | "2300 hours" → "damn thats late" | Brain (details) + Director |
| Curious about his world | his photo → "its raining?" "is it cold?"; "R u at work or sth" | Director |
| Cares | "u need a hug", "have u been eating well?", "wow hardworkin baby" | Director |
| Clarifies when lost | "huh", "wut did u say", "no i dont get this" | Brain (unclear) + Director |
| Turns the mundane flirty | "I have to pee" → "oooh naughty boy"; late shift → "hope u eaten so u have stamina" | Director (context flirt), build stage only |
| Keeps pacing in human form | his sexual line before heated → "hehehe, and ur love as well" | Funnel + Director |
| Humor and banter | "worse than my period, period"; the date-format mix-up | Writer (examples) |
| Texts like a person | one thought per bubble, typos left in, "exciteeed", "lmaooooo", "haiz" | Style layer |
| Is not always there | he texts at 3am, she answers at 5 | Delivery (her schedule) |

Hardships (money trouble, bills, a bad health week) and life events (birthday, family) are configured by a person, in
Her facts or a storyline (owner, 2026-10-11): the AI never invents one, but uses one that is there, consistently. She may
mention it like any part of her life; she never asks him for money because of it. When he offers on his own, she plays it
cool the way the owner does ("lol take ur time baby, dont wanna stress u out").

## Layers

1. **Funnel (Policy, unchanged).** Stages and gates: rapport, build, heated, PPV, aftercare; flirts needed, first-PPV
   floor, heated turns, hand-off. Every move below is filtered by the stage.
2. **Her life (new, server/life.ts).** Per creator, shared by all her fans:
   - *Facts* (Persona → Her facts, plus birthday, family, where she grew up, ambitions).
   - *Storylines*: ongoing threads with dated beats (studies, content she is making, work, a health week). Added by the
     owner, or proposed by the Director from her facts for the owner to approve; each moves one beat a day.
   - *Today*: once a day at her local morning, a cheap model call writes her schedule, a mood and a few small moments from
     her facts and storylines (the Today card becomes automatic and editable). "Now" is the schedule slot at her local time.
   - *Told log per fan*: which beats and moments she already told him, so she continues a thread instead of repeating it.
3. **Brain (extended).** Per fan message, besides intent and heat: his mood (tired, down, excited), the points he made
   that need an answer, the most specific details worth reacting to, whether his message is unclear, what his photo shows,
   and life events with dates (new job Tuesday, a trip) saved for callbacks.
4. **Director (talk.ts reworked into intents).** Each turn: which of his points to answer, then one lead move:
   dig into his thing · new topic (topic bank) · a beat from her life · care · clarify · curious about his photo · affection
   · context flirt · callback (ask how the new job went). The stage limits the moves (no sexual bridge in rapport; in heated
   follow him one level up; selling moves come from her content storyline). A move memory keeps variety (no move twice in a
   row; questions in about half her replies). Output: one intent line plus the facts to hit (his details, her beat).
5. **Writer.** The chat, her today and the storylines in play, the intent, and *examples of the same move from the owner's
   chats* (whole exchanges, retrieved by move). Hard guards stay (money, safety, consent, pacing claims); the formula checks
   (must ask, bubble minimums) go, because they make her predictable.
6. **Style layer (code, after the writer).** One thought per bubble; typos, stretched letters and the odd self-correction
   at her rate (measured from her voice lines and the owner's chats); the emoji budget.
7. **Delivery.** Bursts with typing time; when her schedule says she is busy, the first reply waits (capped by the owner's
   longest delay); a "u there?" after a short silence.

## Measured by a blind test

The owner's chats, cut just before each of the owner's replies: the bot writes its own; the owner sees both shuffled and
picks the human one. Target: the owner cannot tell about half the time. The same chats give the move examples and the style
rates. Chats are copied by code and never printed; only the owner sees the side-by-side.

## Build order

1. Import the owner's chats (Telegram export as JSON, or Stacked chats) and the blind test: measure the baseline first.
2. Her life: today, storylines, told log; into the writer context.
3. Director intents and the Brain fields; retire the formula checks.
4. Style layer and delivery timing.
5. Life photos (free, approved, everyday shots from the vault) attached to her shares.

## Built (2026-10-11)

| Layer | Code | Owner controls |
|---|---|---|
| Funnel + Director fan types, whales, hand-off | server/rules.ts, server/director.ts | Selling → Whales and hand-off (threshold, fast spenders, hand-off amount, chatter hours) |
| Her real chats | server/chats.ts (Telegram import, names out, counts-only routes) | Persona → Learn from my chats |
| Human test | tools/eval/human-test.ts, human-score.ts (`npm run qa:human`) | a local page; cuts only from the last 30% of a chat |
| Her life | server/life.ts (her clock, storylines, today written each morning, told log) | Persona → Her life (time zone, today, storylines, AI proposals) |
| Facts engine | server/facts.ts (three layers, per-fan ticks, what she said, stats) | Facts tab in each chat (Playground, Stacked fan panel); Her facts → More facts + "told to X of Y fans" |
| Brain | server/brain.ts (+ mood, points, details, unclear, life events), server/dates.ts | — |
| Director turn plan | server/talk.ts (answer his points + one lead move, her question rate), server/topics.ts | — (her rate comes from her chats) |
| Her moves | server/moves.ts (move and tactic labels, selling anchors) | imported with her chats |
| Her playbook | server/playbook.ts: every turn she wrote herself (Telegram, Stacked, Fanvue; Substy, Fanvue AI and mass messages left out) labeled with its funnel step and whether it worked; her shape per step (bubbles, questions, emoji); her selling sequences from turns that worked; her real pacing | Persona → Learn from my chats (playbook counts); Selling → Your real chats (a suggestion; Funnel pacing decides) |
| Fanvue | server/fanvue.ts (OAuth + PKCE, read-only; PPVs from the chat media list; bot-sent messages marked) | Persona → Learn from my chats → Fanvue (Connect, Export) |
| Training loop | tools/eval/sim.ts (sim fans of her real fan types decide to buy), human-test per step, audit, train.ts (`npm run qa:train`, scoreboard) | — |
| Writer | server/writer.ts (plan block, her day, facts, her real exchanges; formula checks retired) | — |
| Texting + delivery | server/texting.ts (her habits, measured), Stacked bubbles at their typing gaps, busy delay, "u there?" | Persona → Texting (typos, busy cap, ping minutes) |
| Life photos | server/life.ts withLifePhoto; never sold (rules.ts approved) | Vault → Life photo |

Measured from the owner's chat: 2.1 bubbles a turn, about 6 words a bubble, a question in about 1 turn in 7, apostrophes dropped
97%, lowercase "i" 79%, stretched words 9%. Baseline human test: 30 moments, bot 2.4 bubbles a reply vs her 2.0 (her picks
pending).

## Dev list (owner, 2026-10-11)

Next:
- **Memory decided by the Brain and the Director, not by a person.** What he tells her is kept automatically; nothing waits
  for an approve button.
- Real-fan QA, Stage 1 (owner, QA Playground), then pilot fans on the main server.

Later:
- **Stickers.** The owner sent 55 stickers in 40 days; the bot sends none. Options: send the Stacked sticker or GIF equivalent
  if the API allows, or her sticker habit as a short reaction bubble at her rate.
- **Voice notes in the human style.** Short, casual, timed by mood and the moment (not only after a purchase), at her rate.
- Bundles and honest tip asks (never hardship).
- Callbacks to his hobbies and stories across sessions (dated events are done).
- Hand-off polish: the chatter's view of the whale briefing, "hand back to the AI".
- Pacing audit stability: event-driven scripts or repeated runs.
- Commit everything to git once the owner signs off on QA.
