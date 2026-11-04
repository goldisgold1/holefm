# One HoleAI: four modes, one sign-in (proposal, 2026-10-12)

The owner wants one HoleAI with four modes, real accounts with team roles, and apps (desktop and phone) that open several modes at once, each in its own window with its own icon.

| Mode | What it is today | Where it runs |
|---|---|---|
| **Chatting** | This app (creator-chatbot): AI chatting, Stacked, Telegram, Playground | PC now; VPS (`holeai.service`, off until move day) |
| **Marketing** | The reels-expert dashboard (Python), with OopsieBio and the other scans | VPS, `reels-dash.service`, port 8765 |
| **Generate** | The HoleA.I desktop app (Electron, `Documents/Hole AI` v1.4.30): image generation, inpaint lab, Vertex models, prompt writer, metadata sanitizer. A cloud sanitizer exists (`Codex/2026-10-02/holeai-sanitizer-cloud`). | This PC (desktop app) |
| **Self Transcendence** | Transcendence OS v1.6.90. It already has a server version (built 2026-10-11 in another session; see its `SERVER.md`): email accounts, organizations, invites, roles, a private workspace per account, PWA, and a desktop-to-server mode. | This PC (desktop; live database `%APPDATA%\transcendence-os\transcendence-os.sqlite`, 100 MB) |

## Decision 1: one account system for all four modes
There are now two account systems, both built in the last day:
- **HoleAI accounts** (this repo, `server/accounts.ts`): owner + members, modes per account, phone/desktop device tokens. Tested.
- **Transcendence OS accounts** (its `src/server`): email accounts, organizations with owner/admin/member, invites, server admin. Richer.

**Recommendation:** make HoleAI the single sign-in at `ai.holeacquisition.com`. Caddy then checks each request to another mode with HoleAI first (forward auth), and passes the signed-in user on:
- Marketing: Caddy lets in only accounts with the Marketing mode (its own basic login becomes unnecessary behind it).
- Self Transcendence: its server gets a small "trusted sign-in" adapter. It maps the HoleAI user to its account and auto-creates it on first visit, so each person keeps a private workspace. Its organizations become the team's shared Company space.
- Generate: its web/server version signs in the same way.

Why HoleAI: it is the hub (the business, the team, the chatting employees). Roles like COO, Manager and Chatter belong there. Transcendence keeps what it is good at: the personal workspace.

The alternative: Transcendence's accounts become the sign-in and HoleAI trusts them. Its organizations and invites are already built; HoleAI's roles would move into it.

## Decision 2: addresses
One domain, a path per mode: `ai.holeacquisition.com/` (Chatting), `/marketing`, `/generate`, `/self`. One sign-in cookie covers all four. The alternative is subdomains (`self.holeacquisition.com`, ...), which need a shared cookie domain.

## Roles (Employee Management made real)
A role is a set of modes plus what it may do in Chatting.

| Role | Modes | In Chatting |
|---|---|---|
| Owner | all | everything |
| COO | all | everything except accounts |
| Manager | Chatting, Generate, Self | inbox, take over, settings |
| Chatter | Chatting, Self | inbox, take over |
| Personal | Self | — |

Self Transcendence data stays private to each person whatever their role.

## Apps
- **Desktop (Electron):** one app. Each mode opens in its own window with its own window icon, its own taskbar icon (a Windows app id per window), and its own tray icon with quick actions and notifications. Several are open at once. It signs in with a device token (`/api/auth/devices`).
- **Phone:** each mode as its own home-screen app (its own manifest and icon), with push notifications. This needs HTTPS (the VPS).

## Theme
Every mode moves to the HoleAI chatting theme, page by page, built from the dashboard's own components and tokens (`public/reference`), with no new design language. Each backend keeps running during the move.

## Order (after the owner decides 1 and 2)
1. HoleAI sign-in check for Caddy (`/api/auth/verify`: who is signed in and which modes), roles.
2. The mode switcher (HoleAI ▾) in the shell.
3. Self Transcendence on the VPS behind the shared sign-in. The owner's data is ported from the live database (with the app closed, a consistent copy).
4. Marketing behind the shared sign-in, then restyled.
5. Generate: the web/server version, then restyled.
6. The desktop app (multi-window, tray icons), then the phone apps.
