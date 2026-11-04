# 📦 Handing the factory to someone else (girlfriend / second PC)

The whole factory lives on the shared **VPS** (state, scraping, autopilot, dashboard). Handing it over just
means giving the other person a way to reach it — they "pick up where you left off" because it's the **same
server**. Two levels, pick one:

---

## Level 1 — she just DRIVES it (recommended · zero install)
Give her three things:
- **Dashboard:** use the configured URL and credentials from local configuration.
- **Telegram:** have her message the configured approval bot and tap **Start** so daily reel plans reach her phone.
- The guide: `knowledge/GF_GUIDE.md`.

That's it. She sees + approves the same campaigns, numbers, and plans you do — live, in sync, on any device.

---

## Level 2 — she also runs the project folder locally (optional · power-user)
Only needed if she wants to operate the project through Codex on her own PC.

**You (operator) hand off the folder:**
1. Zip the **whole** project folder **including** the gitignored `.env`, `secrets/`, and `local.config.json`
   — those hold the shared keys + the VPS key and must travel with it.
2. Send it to her **privately** (USB / encrypted transfer — never push these to GitHub).

**She unpacks + runs once:**
```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```
That installs Python deps + the WaveSpeed/Kling CLIs, fixes the VPS key permissions, **tests the connection**,
and **pulls the live shared state** so the folder opens exactly where the factory is now. Then open the
folder in Codex. To refresh the state later, anytime:
```
python -m core.vps pull-state
```

---

## What travels vs what's shared
| Thing | Where it lives | Shared? |
|---|---|---|
| **The skill itself** (`~/.codex/skills/reels-expert`) | Codex user skills | copy it once to the same path on the second PC; command references and operations memory are bundled |
| State (scans, campaigns, funnel, autopilot) | **VPS** | ✅ everyone sees the same |
| Her identity photos | **VPS** (`assets/identity`) | ✅ gen works without anyone's Desktop |
| Secrets (API keys, bot token, VPS key) | `.env` + `secrets/` in the folder | travels with the folder copy |
| Machine paths (`local.config.json`) | per-PC | each PC sets its own (or leaves it blank) |

## Keeping in sync after handoff (the VPS is the hub)
Sharing a Codex **account** does NOT sync the folder — the account only syncs Codex's own settings, not
your local files. Keep the two copies in sync through the VPS (your own server, nothing third-party):

- **You (operator):** after code changes, `python -m core.vps deploy` pushes them to the VPS.
  *(When Codex edits code for you, it deploys automatically.)*
- **Her / any 2nd PC:** `python -m core.vps pull` grabs the latest **code + skill + live state** from the
  VPS. It skips her per-machine files (venv, secrets, local paths) so it never breaks her setup. Re-run
  anytime to refresh. (`pull-state` does just the state, faster.)

State (campaigns, funnel, autopilot, plans) is **always live on the VPS**, so the dashboard + Telegram are
in sync instantly regardless. If you'd rather it auto-sync with no commands, drop the folder in a shared
cloud drive instead — but the VPS `pull`/`deploy` keeps everything (including the adult content + keys) in
your own infra.

## Security
- `.env` + `secrets/openclaw_nerve_vps` are **real credentials**. Hand the zip over privately; never commit them.
- To cut access later: rotate the keys (WaveSpeed/Gemini dashboards, `kling login`, BotFather re-issues the
  Telegram token) and re-deploy.

## The guarantee
Because the VPS is the single brain, there's no "syncing" to worry about. Whoever opens the dashboard or the
bot — on any machine — is driving the exact same factory. Hand off the link, and you're done.
