# HoleAI local creator chatbot

Run from this folder:

```powershell
npm install
npm run build
npm start
```

Open **http://127.0.0.1:8787/**. Create your own operator password at first launch. In **Connection**, save the OpenRouter key locally, enable model requests and choose spending limits. The model stack (chosen by the 2026-10-11 bake-off, see `data/eval/substy/MODEL-STACK.md`) is DeepSeek V3.2 for both the Brain and the writer, on DeepInfra and AtlasCloud, with Grok 4.3 (xAI) as a backup writer used only when the writer is unavailable. Models, routes and the backup are editable in **Connection**. The key is never returned by the API, included in frontend builds or printed to logs.

## Using the workspace

* The captured interface fills the window, with its original sidebar, header, all ten AI settings sections, Script Center and other reference screens, branded HoleAI. AI settings, script templates/rules/order, agency nickname preferences and sensitive-word settings save to SQLite. Other CRM/native-platform screens retain public sample data until their modules and Stacked are implemented.
* **Playground** creates fictional adult test conversations for the selected creator. Choose the saved models (OpenRouter) or an explicitly labelled replay fixture. Human approval is the default; automatic mode only replies inside this local simulator.
* The last selected conversation is remembered per creator. Accepted messages stay in history; canceled/rejected drafts remain under **Not sent drafts**. A queued draft is visibly waiting to send and is canceled when newer input makes it stale.
* Playground, Model connection, Engine activity and Saved HTMLs appear in the original sidebar. Their styles are scoped to the added tool area; original settings and script pages keep the captured CSS and markup. Model cost and the global Stop AI control sit in the original header.
* Model requests specify a strict reply schema. Missing fields, malformed JSON, token-limit truncation and reported refusals have separate errors. Only structural diagnostics are retained in audit events; private failed response bodies are not logged. A reported refusal is never transformed into a reply.
* The rule inspector explains template selection, list and fan-timezone restrictions, pacing thresholds, cold/warm counters and pending unlocks. A model can suggest engagement; code enforces financial and eligibility gates. You can override engagement for repeatable tests.
* Memory is editable, accepted explicitly and linked to source message IDs. Suggestions remain unaccepted until reviewed. Corrections change subsequent context; deleting a note does not delete its original conversation message.
* Catalog permissions apply to script attachments and automatic selection. Approval is explicit: new library items stay unapproved until you tick them, and you can rate each item's heat (0–3). Paid offers use metadata; conversation text cannot set prices. Switched-on calls and customs are acknowledged by the AI and then handed to a person; switched-off ones are declined politely.
* **Pause**, **Take over**, human replies and **Stop engine** invalidate pending work. Returning to AI never resurrects old drafts. Model requests already in flight may still be billed after cancellation.
* **+15 min** advances only the local simulation clock. It does not change the real accounting day. Script follow-ups have a local default delay of 30 minutes; new fan/human messages, purchases, pauses and setting edits cancel them.
* Local Playground conversations never leave this computer. Stacked conversations show their send status (dry run, sent, failed, cancelled); "sent" means Stacked accepted the request, not that the fan read it. Purchases come only from Stacked's transaction ledger or the local simulator, never from chat text.

## Storage and development

`data/workspace.sqlite` contains account-scoped settings, scripts, conversations, memory, queue jobs, audit metadata and protected server credentials. `data/`, `.env`, dependencies, builds and QA output are ignored by Git. Back up the database together with its WAL safely or while the server is stopped. This is a single-computer internal prototype, not a tested public deployment.

`npm test` runs engine/API checks. `npm run review` recreates the complete HTML/settings inventory. `python tools/prepare_frontend.py` recreates branded local copies without modifying the original evidence. Public frontend provenance and source hashes are recorded in `docs/frontend-provenance.json`; the full review is in `docs/REFERENCE-REVIEW.md`.

For a development preview, set `CHATBOT_DEV=1` and run `npm run dev`; this also enables the authenticated restart endpoint used during development (or set `HOLEAI_DEV_TOOLS=1`). In normal runs it is unavailable. Alternate test instances use `CHATBOT_PORT` and `CHATBOT_DATA_DIR`; never point two instances at the same database. Node 24 currently marks its built-in SQLite module experimental; use the lockfile and validate upgrades.

The local copies preserve all 431 HTML files from the capture package, plus the interactive demo assets. Public UI evidence does not disclose the vendor’s private engine. Relationship-prep is a local implementation of a reference "coming soon" mode. Fan-list overrides are stored but not applied, as the retained UI says ("Saved now, used later"). AI identity is truthful. Provider permission and data handling must be evaluated independently of model capability before live adult fan traffic.

## Chatbot V1 behaviour

The full contract is `output/opus-audit/opus-review-2026-10-10/HOLEAI_ARCHITECTURE_V3.md` (settings-by-settings) and `docs/CHATBOT-BEHAVIOR.md` (summary). In short: a Brain model reads each fan message (intent, heat 0–3, requests, safety), code applies the saved dashboard settings to decide the stage, beat and any PPV (price, media), and the writer performs that plan in the creator's voice as 1–3 chat bubbles. Fixed script steps keep their saved wording.

## Stacked (V1)

1. Create `.env` in this folder (never commit it) with `STACKED_API_KEY=stk_live_...` from Stacked → External API settings, then restart the server. The key stays on the server; no API returns it.
2. Model connection → Stacked: check the key's account and scopes, link each local creator to a Stacked creator, then **Sync** (library → catalog, member lists, chats with recent history). Approve the library items the AI may sell in the Catalog tab.
3. **Poll now** (or set a poll interval) reads new chat messages and PPV payments. New fan messages create drafts for approval when a model is configured; a creator message HoleAI did not send counts as a human reply and takes over that thread.
4. **Live sending is off by default**: accepted replies are recorded as a dry run and nothing reaches fans. Turn it on only when you are ready; every stop control (pause, takeover, Stop AI) still cancels unsent replies.
5. Payment matching is exact when Stacked links a payment to its PPV message; until then (gap G4) a single unambiguous match by fan, amount and time unlocks the offer, and ambiguous cases are left for review.

Webhooks are implemented in `server/stacked/` but not exposed yet (the server only answers on 127.0.0.1); V1 uses polling.
