# hole.fm backups and alerts (set up 2026-10-20)

## Backups
- **Server:** `/usr/local/sbin/holefm-backup`, systemd timers:
  - `holefm-backup-nightly.timer`: 03:15 server time, business data without the research media;
  - `holefm-backup-weekly.timer`: Sunday 03:45, everything including Marketing research.
- **What's included:**
  - Marketing state, configs and docs, plus the linkpage analytics;
  - bridge queue and state, connector private data, the ledger and published skills;
  - Self/HoleOS workspaces (`/opt/transcendence/data`), HoleAI data, tenant data;
  - `/etc` configs (hole-mcp, dot-bridge, hole-marketing, caddy) and the factory OWNER_OVERRIDES/AGENTS.
  - Databases are copied with SQLite's online backup, so the copies are consistent while services run.
- **Encryption:** each archive is `tar` → `zstd` → `gpg`, encrypted to the key `14C027E5…5E487F4AB264D4B4`.
  - The **private key exists only on this PC** (`key/holefm-backups-PRIVATE-keep-safe.asc`, also in this PC's gpg keyring).
  - The server cannot read its own backups.
  - **Put a copy of that private key somewhere safe** (USB stick or password manager). Without it, no backup can be opened.
- **Kept:** 8 nightly and 5 weekly on the server (`/var/backups/holefm`); 14 nightly and 8 weekly on this PC.
- **Copy to this PC:** the Startup entry `holefm-backup-pull.cmd` starts `pull-loop.sh` at log-in.
  - It copies new backups every 6 hours and checks each file's sha256 against its manifest.
  - It tells the server when it last copied. Log: `pull.log`. Run `pull.cmd` any time.

## Restore (tested 2026-10-20)
```bash
gpg --decrypt nightly/holefm-nightly-<stamp>.tar.zst.gpg > restore.tar.zst
mkdir restore && C:/Windows/System32/tar.exe -xf restore.tar.zst -C restore
```
Paths inside are the server paths without the leading `/`. Copy back only what you need: stop the service first, keep the
current file, then restart.

## Alerts
- **Checker:** `/usr/local/sbin/holefm-health` runs every 5 minutes (`holefm-health.timer`). Settings: `/etc/holefm-health.json`.
- **What it checks:**
  - 13 services and 4 ports; a service alert fires after 10 minutes down;
  - Zernio feeds (stale over 30 h, or an error);
  - the server factory worker offline over 30 minutes;
  - factory jobs blocked by a sign-in or usage limit (server worker only; the PCs are ignored, owner 2026-10-20);
  - factory spend over the daily limit ($60 by default);
  - a failed or missing nightly or weekly backup, the PC copy over 48 h old, and the disk over 85% full.
- **Where alerts show:**
  - the top of Marketing → Today → Next steps (`SYSTEM_ALERT`);
  - the Engine dashboard / Monday digest (`system_health`);
  - `/var/lib/holefm-health/status.json`.
- **Phone push:** off until you choose a channel (`notify` in `/etc/holefm-health.json`: Telegram bot or ntfy).
