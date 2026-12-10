# hole.fm

hole.fm is HoleA.I's operating system for a creator agency: the web app, the AI connector the agents
work through, the Reels/Marketing engine, the Self planner, the reusable production skills, and the desktop app.
This repository is a **code-only snapshot** of the live system (updated **2026-12-10**), so someone else can inspect
the architecture or run their own copy.

What's **not** in here: accounts, creator data, clusters, posts, media, logs, backups, `config.json`
files with real accounts, and every key, token and password. You bring your own (see "Your own keys" below).

## The parts

| Folder | What it is | Runs as (on the original server) | Start here |
|---|---|---|---|
| `holeai-app/` | The web app (Chatting, Marketing sign-in, Generate, Team, keys) and its API. Node + Vite. | `/opt/holeai/app`, `node --import tsx server/index.ts` | `holeai-app/README*` |
| `hole-mcp/` | The hole.fm MCP connector: the tools Dot, Claude and the Grok bots use (tasks, Reels jobs, cards, wakes). Python. | `/opt/hole-mcp/current`, service `hole-mcp` on 127.0.0.1:8797 | `hole-mcp/CONNECT-CHATGPT.md`, `hole-mcp/*.md` |
| `reels-expert/` | Marketing: the Reels/carousel/Stories engine, source queue, Analyst reads, test cards, dashboard. Python. | `/home/admin/reels-expert` | `reels-expert/SETUP.md`, `README.md`, `PORTABILITY.md`, `OPERATIONS.md` |
| `self/` | Self (Transcendence): the planner/tasks/calendar server and web app. TypeScript + Vite. | `/opt/transcendence/app`, port 8796 | `self/` (build with `vite build --config vite.server.config.ts`) |
| `dot-bridge/` | The bridge between Dot (the chief-of-staff bot) and Claude workers on a PC: job queue, approvals. | `/opt/dot-bridge` | `dot-bridge/` |
| `apps/desktop/` | The hole.fm desktop app (Electron): HUD, calendar, God Mode focus blocker. | Installed on each PC | `apps/desktop/package.json` |
| `apps/holeai-tools/` | HoleA.I desktop tools (media helpers). | Installed on each PC | `apps/holeai-tools/package.json` |
| `skills/` | Sanitized AI agent production skills & visual steering cockpit (`god-reels-maker` v5.2, `skit-god`, `copy-reel-god`, `carousel-god`, `model-launch-god`, `daily-stories-god`, `hole-steer-plugin`, `hole-cos`). | Antigravity / agent skills & MCP Apps | `skills/README.md` |

## What's New in the 2026-12-10 Snapshot

- **Multi-Model Architecture (`M1`/`M2`/`M3+`):** Per-model Brand Cores, identity refs, starting desires, repeatable home-base locations, and isolated routing across Marketing, Carousels, Stories, and Bridge pages.
- **Vertical-Driven Reels & Desire Engine (`V-1`–`V-8`):** Open Desire Truth Boards, Market Desire Stacks, Stage A 2-Round Compatible Stack routing, real-world guy-bucket Persona Visits comparator, and Trial-Reel 6-variant winner milking (`winner_milk`).
- **Live 15-Station SteerMap & `hole-steer` Visual Cockpit (`skills/hole-steer-plugin/`):** Interactive MCP App UI for Bird's-Eye funnel monitoring, Persona Visits, 3×3 IG Grid & Highlights preview, live Bridge Link editor, Model Birth studio, and Stage A lab.
- **Anti-Slop Production Skills (`skills/`):**
  - `god-reels-maker` v5.2 + `skit-god` v2.1: Pure-3D depth/mesh motion puppets (`wan_genjutsu_prep.py`), pure native `wan3_0` raw iPhone-mic audio law (zero studio TTS `@Audio1` / `loudnorm: false`), mandatory audio-only upstream pass (`upstream_reverse_engineer.py` v2.0), and code-enforced 3-pass skit watch gate with SFX parity & `±25%` pacing checks (`double_watch_gate.py` v2.1).
  - `carousel-god` (`R-CAROUSEL-BG-SWAP`): Pose-only 2-stage craft + Real-Plate Background Swap with World-Anchor chaining and cold 3-way visual QA.
  - `model-launch-god` v1.1: End-to-end New Model Birth & Pre-Made Launch SOP.
- **Ops Hardening:** Legacy Gemini Reel QA replaced by live HoleBot Reviewer (`inspector_live`), Pixel 9 daily-cap alarm fix, and stronger US-cue prompt visibility.

The agent team that works on top of this (Chief of Staff, Producer, Analyst, Rosie, Carousel Maker, …) ships
as HoleBot templates: see `deploy/team/` and `TEAM-TEMPLATES.md` in
[goldisgold1/holebot](https://github.com/goldisgold1/holebot).

## Setting up your own

This is a snapshot of a production system, not a one-click installer. Plan on a few hours and **two VPSs**
(Ubuntu 24.04): this one for hole.fm (4+ vCPU, 8 GB+ memory, 80 GB+ disk) and a separate one for HoleBot
([goldisgold1/holebot](https://github.com/goldisgold1/holebot), FRIEND-SETUP.md). Keep them apart: a build on
one can run the other out of memory.

1. **Domain:** the code names `ai.holeacquisition.com` (the web app + `/mcp`) and
   `self.holeacquisition.com`. Search and replace them with yours:
   `grep -rl holeacquisition.com . | xargs sed -i 's/holeacquisition\.com/yourdomain.com/g'`
2. **Web app:** `cd holeai-app && npm install && npx vite build`, then run
   `node --import tsx server/index.ts` behind HTTPS (Caddy or nginx). Create the owner account on first start.
3. **Marketing:** follow `reels-expert/SETUP.md`. Copy `local.config.json.example` to `local.config.json`
   and fill in your accounts. Python 3.11+.
4. **Connector:** `hole-mcp/` serves MCP on 127.0.0.1:8797. Put it behind the web app's `/mcp` route and
   connect it to ChatGPT/Claude as described in `hole-mcp/CONNECT-CHATGPT.md`.
5. **Self:** build from `self/` and run on port 8796.
6. **Desktop app:** `cd apps/desktop && npm install && npx electron-builder --win nsis`.

## Your own keys

Every outside service needs your own key, entered in the web app's Setup page or the matching config:
Anthropic/Claude, OpenAI, xAI (Grok), Higgsfield, WaveSpeed, Kling, Zernio (posting), Stacked, Google
Calendar, Telegram. None of the original keys are included.

## Note on pinned files

The original server pins some core files by hash (the connector refuses to start if `AGENTS.md`, `SOP.md`,
`operating_state.py`, `work_planning.py` or the Self bundle change without a re-pin). On your own copy, start
fresh: generate your own pins, or turn the pin checks off in `hole-mcp` config.
