# TranscendenceOS

TranscendenceOS is a single-user, local-first workspace for goals, projects, tasks, habits, floors, identity evidence, recovery, and reviews.

## Core Workspace

- Renameable pages backed by a nested workspace model
- Draggable and resizable dashboard blocks
- Custom databases, properties, relations, saved views, formulas, and automations
- Reciprocal Project and Task relations
- Editable Robot Mode workflow with clickable statuses
- Native week, month, and agenda calendar projected from source records
- Record editing in a resizable center peek
- Revision history and archive semantics
- Secure generic web embeds using isolated Electron browser views
- Persistent global and embedded-browser zoom controls

SQLite is authoritative and stored under Electron's user-data directory. The app creates numbered migrations and a pre-migration backup before changing an existing database.

## Self-Transcendence Engines

The deterministic engines cover metrics, floors, Oscillation Maps, levels, missions, resistance, recovery, rewards, day close, and weekly review. Visible structures and thresholds are customizable while evidence integrity, audit history, and recovery safety remain protected.

OpenAI coaching and Notion synchronization are optional. The offline coach and complete local workspace operate without credentials or network access. Notion sync uses explicit outgoing pushes and a reviewed incoming-change queue; the dashboard can also host a persistent Notion Calendar web session.

## Desktop HUD

The built-in always-on-top HUD opens with TranscendenceOS and can switch between a compact focus strip and an expanded command panel. It uses the same local tasks, KPI observations, floors, and goal evidence as the main workspace, so edits remain consistent across both views. The HUD supports focus timing, daily and weekly KPI entry, pinned KPI summaries, goal progress, and Today, Inbox, and This Week task queues.

Google Calendar is an optional read-only connection. In the HUD, import a Google Cloud Desktop OAuth credentials JSON file, choose **Connect Google**, then select the calendars to show. OAuth opens in the system browser; credentials and the refresh token are encrypted with the operating system credential store, while the renderer receives only normalized event data. Cached event titles remain available while offline and are cleared on disconnect.

Use the **Transcendence Timer Widget** desktop shortcut to open the thin timer. `Ctrl+Alt+C` toggles click-through, and `Ctrl+Alt+X` hides the HUD.

## Local Time Tracking

The Windows activity watcher records the foreground app, window title, and—when browser accessibility exposes it—the current domain and full URL. Tracking rules map that evidence to editable labels. Automatic Focus Detection starts a count-up Work Hours entry after a configured work category remains active, backdates the entry to the start of that continuous activity, and stops only after the configured non-work grace period. Calendar events remain plans until a manual or automatic timer actually runs.

Focus Score uses classified foreground evidence: Focus versus Non-Focus time, with neutral categories and raw unmatched activity excluded instead of reported as a fake zero. The HUD shows actual Work Hours in compact mode and adds Focus Score in expanded mode.

The distraction blocker can raise a Windows notification or pop-up when selected categories persist during a work session. An explicitly confirmed GOD MODE session immediately covers mapped Non-Focus apps and sites with an always-on-top block screen and disables in-app pause, category, and rule escape routes until Stop or Complete. Windows administrators can still terminate or reboot any desktop application, so GOD MODE is strict enforcement inside TranscendenceOS rather than an OS security boundary.

## Development

```powershell
npm.cmd install
npm.cmd run dev
```

Verification:

```powershell
npm.cmd run verify
npm.cmd run test:e2e
```

Windows installer:

```powershell
npm.cmd run build:win
```

## Server, web and organizations

TranscendenceOS also runs as a self-hosted server with accounts and organizations, usable from any browser, as an installed web app, or from the desktop app (Settings → Server connection). Organizations replace Wi-Fi pairing for the shared Company space.

```powershell
npm.cmd run build:server
npm.cmd run start:server
```

See [SERVER.md](SERVER.md) for configuration, Docker with HTTPS, invites, moving desktop data to the server, and what stays desktop-only.

## Architecture

- Electron with a sandboxed renderer and narrow typed preload API
- React, TypeScript, TanStack Query, and Zustand
- Main-process `node:sqlite`
- Zod-validated contracts and rule/formula ASTs
- `WebContentsView` for isolated provider-neutral web content
- Vitest unit/integration tests and Playwright Electron E2E
- One IPC handler set served by Electron `ipcMain` or by the server's HTTP bridge (`src/server`), with a shared typed client for both
- HoleAI design system in `src/renderer/src/holeai.css`; older page styles sit in a lower `@layer legacy` and read the same tokens
- TikTok Sans (SIL Open Font License) bundled for offline use
