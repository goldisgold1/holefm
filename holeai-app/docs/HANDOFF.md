# Handoff (2026-10-12): where things stand

## Running on this PC
| What | Where | Notes |
|---|---|---|
| QA (the owner's test server, Playground) | http://127.0.0.1:8790 | Latest code; accepts `ai.holeacquisition.com` and `194-233-80-34.sslip.io` through the VPS (Caddy → the tunnel). Restart only when no reply is in flight: `npx tsx tools/eval/flags.ts`, and check for pending jobs. |
| Main (live dashboard, Stacked) | http://127.0.0.1:8787 | Server code from yesterday; UI shares `dist/`. Do not restart without the owner's go. |
| Marketing restyle preview | http://127.0.0.1:8794 | Static preview server started from Claude's scratchpad; safe to stop. |

## To do now (the owner asked)
1. **Tunnel**, so the owner can QA from the phone: in Git Bash in this folder run `bash tools/deploy/tunnel.sh` and keep it running. Then https://194-233-80-34.sslip.io serves QA (Caddy on the VPS is ready).
2. ~~DNS~~ done: ai. and dashboard.holeacquisition.com are live with HTTPS (ai. → QA through the tunnel; dashboard. → the marketing dashboard).
3. **Keys on the VPS** (for move day): `bash tools/deploy/vps.sh 'install -m 600 -o holeai -g holeai /dev/stdin /opt/holeai/app/.env' < .env`.

## Chatbot QA (the owner's first priority)
- **Step 2** (sexting → second PPV) is in progress in the Ryan chat. Fixed today from the owner's flags:
  - sexting: no scenes from her day while he is explicit, plain words, dirty questions;
  - the drop build-up: from his fantasy to what is in the set (`server/talk.ts`, `server/writer.ts` captionBrief).
- Luna's script items v1–v12 have no descriptions in QA, so the drop build-up can only use the set's name. Add descriptions to test it fully.
- **Next:** Step 3 (scripts, chats A–E in docs/TODO.md), the first-PPV timing decision (Luna 10 vs her chats about 18), and the final check (about $3–4; OpenRouter has about $16).
- 586/586 tests pass (`npm test`). Read flags: `npx tsx tools/eval/flags.ts --since 2`.

## Docs
- `docs/MORNING.md`: the owner's list.
- `docs/TODO.md`: everything.
- `docs/DEPLOY.md`: the VPS and move day.
- `docs/ONE-HOLEAI.md`: four modes, accounts, decisions.
- `docs/GENERATE-THEME.md`: Generate restyle patch.

## Rules the owner set
- Never print keys or secrets.
- Never print or read the owner's chats or voice lines (counts only).
- Nothing reaches real fans without the owner's go.
- Never run the PC live server and the VPS HoleAI at once (double replies).
- Fix problems at the owning layer (Brain / Director / policy / writer / checks), not with prompt patches.
