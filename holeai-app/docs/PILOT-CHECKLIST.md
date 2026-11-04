# Stacked pilot checklist (master plan step 4)

The code side is ready. Live sending stays **off** until you turn it on yourself. Every step marked **you** needs you; nothing here sends to a real fan without your explicit go.

## Before the first send

1. **Restart the server (you)** so it runs today's code: nothing-left handling, the nudge cap, what a returning fan owns and left unopened, and pouting allowed.
   - The server on 127.0.0.1:8787 was started at 18:23 from older code.
   - Stop it, then run `npm start` in `creator-chatbot/`.
2. **Key hygiene (you).** The Stacked key was pasted in chat earlier. Rotate it in Stacked → External API, then update `.env`.
3. **Pilot fan (you).** Platform → **Stacked Mode** → **Stacked Settings**: add your test fan's Stacked user ID as a pilot fan.
   - Your Stacked creator appears as its own page (Luna on Stacked) and is linked automatically the first time Stacked Mode lists it.
   - API: `PUT /api/stacked/config {"pilotFanUserIds":["<fan user id>"]}`.
   - HoleAI imports, replies to and sends to pilot fans only. Live sending is refused while the list is empty.
4. **What the AI may sell (you).** Stacked Mode → **Vault** → **Sync to HoleAI**, then **AI selling**.
   - Switch on 2–3 items, set Soft / Spicy / Explicit and write one line on what each is.
   - Put her persona, voice lines (tagged by moment), scripts and PPV ladder on the Stacked page's Creator AI Settings and Script Center.
   - **Dashboard actions** (Stacked Settings) is separate from Live sending: it covers what you do on the Stacked pages (messages, mass messages, posts, uploads, lists). Leave it off until you want those for real.
   - For auto mode (no approval click), set the pilot chat to auto in the Playground. Fixed 2026-10-11: auto mode used to leave every reply waiting for approval.
5. **Model spend.** The OpenRouter key is set. Eval spend so far is about $1.05 of the $5 cap; see `output/evals/spend.json`.
6. **Model stack (done).**
   - **Brain and writer:** DeepSeek V3.2 on DeepInfra and AtlasCloud.
   - **Backup writer:** Grok 4.3 on xAI. It is used only when DeepSeek is unavailable after retries; refusals and guard failures never switch.
   - **Your workspace:** already switched on 2026-10-11, keeping your key and limits. Backup at `data/backups/20261010T175936Z/`.
   - **Why:** see `data/eval/substy/MODEL-STACK.md`.
7. **Contract gaps to confirm with Stacked (you):**
   - **G4:** payment events don't carry the PPV message id. Payments are matched by fan, amount and time; ambiguous ones go to review.
   - **G5:** `message.created` has no author attribution.
   - **G7:** every member is platform-verified 18+. HoleAI currently assumes it.

## Live test script (in order, with the test fan only)

1. The test fan sends "hi". Click **Poll now**: the message is ingested and a draft appears for approval.
2. Approve it. A **dry run** is recorded and nothing is sent.
3. **Your go:** switch on **Live sending** (with confirmation) and approve one draft. It arrives in the test fan's chat.
4. Chat up to the first-PPV floor. A PPV goes out at the script or ladder price. The test fan unlocks it; Poll; the offer is marked unlocked.
5. Reply by hand from the creator's phone. Poll: HoleAI sees a human reply, takes over, and stops.
6. Check that pause, global **Stop AI** and a human reply each cancel a queued send.
7. Switch Live sending off again. Review the outbox at `GET /api/stacked/outbox`.

## After the pilot

- **Operator review:** you read 10 conversations, and we track how often you edit her drafts in review mode.
- **Webhooks** instead of polling: built in `server/stacked/`, but not exposed yet.
- **Remaining audit P2:** a per-attempt cost ledger, and the day boundary for the daily limit (OPUS-025).
