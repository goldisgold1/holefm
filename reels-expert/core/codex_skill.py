"""The Codex skill for an agency account's own Codex (owner 2026-10-14: "get all parts ready for his Codex: he will use it to add stuff
to the market and all sections without modifying anything on the dashboard"). Served at GET /api/codex-skill as SKILL.md and
downloaded from Marketing → Settings → Codex access. It works over HTTPS with a Marketing API token only: no server access,
no repository, no code changes; the token reaches this account's Marketing and nothing else."""
from __future__ import annotations

import os

BASE = os.environ.get("HFM_PUBLIC_URL") or "https://dashboard.holeacquisition.com"


def skill_md() -> str:
    b = BASE.rstrip("/")
    return f"""---
name: hole-fm-marketing
description: Work in this agency's hole.fm Marketing dashboard (one agency account, any number of creators) over its API — read where the business is and what to do next, add and update Market research, Strategy Clusters, Execution Concepts, Brand Core, ICP / Position cards, accounts, tests (qualification, Stage A), Reel stats, posting logs, weekly goals and OKRs. Use whenever the agency owner or team asks about their Marketing dashboard, wants something added to any of its sections, asks what to do next, or after scheduling or publishing Reels. Never edit the dashboard's code: everything goes through the API below.
---

# hole.fm Marketing (API)

This dashboard is the agency's own Marketing workspace on hole.fm (an agency account manages one or more creators). You change its **data**, never its code. Every call
goes to `{b}` with the agency owner's Marketing API token:

```bash
curl -s -H "Authorization: Bearer $HOLEFM_MARKETING_TOKEN" {b}/api/operating-state?format=md
```

- The token lives in the environment variable `HOLEFM_MARKETING_TOKEN` (the agency owner makes it in Marketing → Settings →
  Codex access). Never print it, paste it into files, commit it or send it anywhere else.
- JSON in, JSON out: `-H "Content-Type: application/json" -d '{{...}}'` for POST bodies.
- A `401` means the token is missing, wrong or revoked: ask the agency owner for a new one. Do not retry in a loop.

## The holefm tool (CLI and MCP)

`holefm.py` is one file (Python 3.9+, standard library only) that wraps this API. Use it instead of raw curl when it is installed:

```bash
mkdir -p ~/.holefm && curl -s -H "Authorization: Bearer $HOLEFM_MARKETING_TOKEN" {b}/api/codex-cli -o ~/.holefm/holefm.py
python3 ~/.holefm/holefm.py whoami        # OK · … · Macro … · N accounts
```

- CLI: `holefm.py brief`, `team`, `goals`, `reels find account=@h`, `reels assign test=camp_… posts=POST:EC:RV:1,POST2`,
  `reels set test=camp_… n=3 us_pct=31.5`, `log @handle stories 3`, `files competitors.json`, `get /api/clusters`,
  `post /api/clusters '{{...}}'`. `holefm.py help` lists everything.
- MCP: add to `~/.codex/config.toml`, then restart Codex; the tools are `holefm_brief`, `holefm_team`, `holefm_goals`,
  `holefm_test_reels`, `holefm_log_post`, `holefm_file_read`, `holefm_file_write`, `holefm_get`, `holefm_post`, `holefm_skill`.

```toml
[mcp_servers.holefm]
command = "python3"   # "python" on Windows
args = ["/home/you/.holefm/holefm.py", "mcp"]   # the full path to holefm.py
env_vars = ["HOLEFM_MARKETING_TOKEN"]
```

  The token comes from `HOLEFM_MARKETING_TOKEN` or the file `~/.holefm/token` (one line, readable only by you).

## Start every session here

1. `GET /api/operating-state?format=md` — the brief: current Macro of the 20K playbook, the one thing to fix, accounts by
   stage, tests, tasks (each with its owner when the account has a team), this week's goals.
2. `GET /api/team?format=md` — who does what, confirmed decisions, open questions. Act on **confirmed** decisions only.
3. `GET /api/goals` — this week's targets and actuals (posting cadence, OKR key results).

Recommend work from what these say. Never invent numbers; missing data stays missing (never write 0 for unknown).

## Sections and how to add to them

| Section | Read | Write |
|---|---|---|
| Market: competitor creators | `GET /api/competitors`, `GET /api/market` | `GET/POST /api/state-files` → `competitors.json` (see Data files) |
| Market research workspace | `GET /api/research/workspace` | `POST /api/research/workspace` `{{"action":"stage_creators","handles":["@a","@b"]}}`, `{{"action":"update_creator","handle":"@a","patch":{{...}}}}`, `{{"action":"remove_creator","handle":"@a"}}` |
| Formats | `GET /api/formats/buckets` | `state-files` → `formats.json`, `format_controls.json` |
| Strategy Clusters | `GET /api/clusters` | `POST /api/clusters` `{{"action":"create_cluster","cluster":{{...}}}}`, `update_cluster`, `add_reel`, `update_reel` |
| Execution Concepts (EC cards) | `GET /api/execution-concepts` | `POST /api/execution-concepts` `{{"action":"validate","card":{{...}}}}`, then the same with `"save"` |
| Brand Core | `GET /api/brand-cores` | `POST /api/brand-cores` `{{"action":"save","core":{{...}}}}` (owner approval stays the agency owner's) |
| ICP & Position cards | `GET /api/business-state` | drafts via `POST /api/business-state` (`card_save`, `pair_save`); **locking is the agency owner's** |
| Accounts | `GET /api/accounts` | `POST /api/accounts` `{{"action":"create","label":"…","ig_handle":"…","platform":"instagram","zernio_account_id":"…"}}`, `{{"action":"update","profile_id":"…","patch":{{...}}}}` |
| Tests | `GET /api/campaigns`, `GET /api/qualification-read?test_id=ID` | `POST /api/test-reels` (below), `POST /api/qualification-read/row` |
| Funnel numbers | `GET /api/funnel/mappings` | `POST /api/funnel/manual` `{{"profile_id":"…","link_clicks":N,"subs":N}}` |
| Weekly goals / OKRs | `GET /api/goals` | `POST /api/goals` (below) |
| Team | `GET /api/team` | the agency owner edits it in Settings |

## Tests and Reels (`POST /api/test-reels`)

Same commands as the owner's server CLI, as JSON:

- `{{"action":"find","account":"@handle"}}` → the account's current test.
- `{{"action":"declare","account":"@handle","day1":"YYYY-MM-DD"}}` → a new account's qualification test (Reels per the Test design setting; now 3 ECs × 2 RVs = 6).
- `{{"action":"stage-a","account":"@handle","cluster":"C2 · …"}}` → Stage A on a qualified account (baseline frozen from
  its qualification Reels). Only after the agency owner chose the Cluster.
- `{{"action":"assign","test":"camp_…","posts":["POST_ID:EC_ID:RV_ID:N", ...]}}` → right after scheduling Reels in Zernio,
  pre-assign each post id. The dashboard polls Zernio hourly until each Reel is 72 hours old and freezes its numbers.
- `{{"action":"set","test":"camp_…","n":3,"fields":{{"us_pct":31.5,"profile_visits":12,"desire":"icp"}}}}` → save values the
  creator read from Instagram Insights (organic US %, profile visits, 3-second watch) or a Reel's desire tag.
- `{{"action":"status","test":"camp_…"}}` → each Reel's state and what is missing.

Calls (Qualify / V2 / Replace, Pass / Fail, Failed, Discard) and ICP / Position / Brand Core locks are the agency owner's, on the
dashboard. Do not make them.

### Test workflow status (owner, team, Codex or Dots)

Read `GET /api/test-management?test_id=camp_…`, then POST `/api/test-management` with
`{{"test_id":"camp_…","action":"update","patch":{{"workflow_status":"ready_for_launch"}},"expected_revision":"<revision from the read>","request_id":"<fresh unique id>","reason":"Preparation completed"}}`.
Allowed workflow settings: `auto`, `preparing`, `ready_for_launch`, `in_progress`. `auto` clears the manual override.
Ready for launch automatically displays In progress after the first published Reel. Other manual workflow choices stay in force
until changed. This changes planning status only: never invent readings, reset publication clocks, award a KPI PASS or silently
undo an owner's Failed mark. For a failed/archived test, ask the owner to Undo/Restore first. Every status update keeps its reason
and revision in the Test history. Use `holefm_get` / `holefm_post` or `holefm get` / `holefm post`; no server access is needed.

## Weekly goals (`POST /api/goals`)

- Log posts made outside Zernio: `{{"action":"log","profile_id":"…","kind":"stories"|"carousels"|"trial_reels"|"normal_reels","n":1,"post_id":"…"}}`.
  A Trial Reel scheduled through Zernio: log its post id as `trial_reels` (Zernio can't tell Trial from Normal).
- Posting cadence per account: `{{"action":"account_os","profile_id":"…","values":{{"stories":3}},"enabled":true}}`.
- Monthly OKRs: `{{"action":"okrs","month":"YYYY-MM","objectives":[{{"title":"…","macro":"3","krs":[{{"metric":"accounts_qualified","target":3}}]}}]}}`
  (metrics: `GET /api/goals` → `metrics`). Weekly targets are calculated; never type them.

## Data files (`/api/state-files`)

For sections without a dedicated write endpoint (Market competitors, Formats, research evidence):

- `GET /api/state-files` lists the files and folders this API serves.
- `GET /api/state-files?name=competitors.json` reads one.
- `POST /api/state-files` `{{"name":"competitors.json","data":<the whole file>}}` replaces it. **Read first, change only what
  you mean to, write the whole file back.** Every write keeps a backup (the last 20). JSON only, 5 MB max.

## ICP and Position (how they change)

- The ICP is judged by the desire test: in each Stage A Cluster, Reels on the ICP's desire vs Reels on one alternative desire
  (tag each Reel `desire`). With the right audience (organic US ≥30%), the alternative winning in 2 distinct Clusters opens a
  new ICP. Low organic US is a distribution fix, never an ICP vote.
- The Position is judged by PVR (profile visits ÷ reach): under 2.5% after a full PVR repair in 2 distinct Clusters (a 6-Reel repair under the Test design).
- Subscribers, buyers and NET never change the ICP or the Position. New versions are the agency owner's call.

## Never

- Change the dashboard's code, settings pages or anyone else's data. You only reach this account's Marketing.
- Invent performance numbers, claim a task is done without checking it, or treat a calendar slot as permission to publish
  or spend.
- Print or store the API token anywhere except the environment variable.
"""
