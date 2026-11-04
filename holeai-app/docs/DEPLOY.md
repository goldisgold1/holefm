# HoleAI on the VPS (ai.holeacquisition.com)

Set up 2026-10-12. The VPS also runs the marketing dashboard (dashboard.holeacquisition.com), AdsPower and its viewer.

## What is there
| Piece | Where | State |
|---|---|---|
| Caddy (HTTPS for both domains) | /etc/caddy/Caddyfile | running; certificates arrive once DNS points here |
| HoleAI code | /opt/holeai/app (user holeai) | built, boot-tested |
| HoleAI data | /opt/holeai/data | empty until move day |
| HoleAI service | holeai.service (port 8787, this machine only) | installed, **off** |
| Marketing dashboard | reels-dash.service (port 8765) | running, unchanged |

`tools/deploy/vps.sh '<command>'` runs one command on the VPS with the key settings in `../.env.vps.local` (never printed).

## 1. DNS (Namecheap → holeacquisition.com → Advanced DNS)
Three A records, TTL Automatic: `ai`, `dashboard` and `self` (Self Transcendence, added 2026-10-15), all to the VPS address (VPS_HOST in .env.vps.local). Nothing else changes.

## 2. Keys (the owner runs this; Claude Code's safety check blocks Claude from sending secrets off the PC)
From the creator-chatbot folder in Git Bash:
```bash
bash tools/deploy/vps.sh 'install -m 600 -o holeai -g holeai /dev/stdin /opt/holeai/app/.env' < .env
```

## 3. Move day (only with the owner's go; never both servers live at once)
1. Stop the live server on this PC (port 8787). From here on fans wait until step 4 is done (a few minutes).
2. Copy the live database to /opt/holeai/data/workspace.sqlite (a consistent snapshot, owned by holeai).
3. `systemctl enable --now holeai` on the VPS; check `curl http://127.0.0.1:8787/api/auth/status`.
4. In /etc/caddy/Caddyfile, replace the ai site's `respond ...` line with `reverse_proxy 127.0.0.1:8787`; `systemctl reload caddy`.
5. Open https://ai.holeacquisition.com, sign in with the usual operator password, check one pilot fan end to end.

**Roll back:** `systemctl disable --now holeai`, put the `respond` line back, reload Caddy, start the PC server again.

## Updating the code later
Upload the code (no .env, no data), then on the VPS as holeai: `npm ci && npx vite build`, then `systemctl restart holeai`
when no reply is in flight.

## Backups
- **3:30 (server time):** `/opt/holeai/backup.mjs` (source: tools/deploy/backup.mjs) snapshots the live database and every creator account's database into `/opt/holeai/backups/` (14 days kept).
- **3:45:** `/opt/holeai/offsite.sh` (source: tools/deploy/offsite.sh) packs the newest snapshot with `keys.secret`, generated files, creator accounts' keys and the server config (holeai.service, Caddy), and uploads it **encrypted** to "HoleAI backups" in the owner's Google Drive (rclone crypt over a `drive.file` remote; 30 days kept on Drive, 3 packs on the server). Log: `/opt/holeai/backups/offsite.log`.
- **Connect Google Drive once** (the owner, on the deploy PC): `bash tools/deploy/gdrive-setup.sh`. It opens Google to click Allow, makes the encryption passphrase (saved in `../.env.vps.local` as GDRIVE_BACKUP_PASSPHRASE / GDRIVE_BACKUP_SALT; keep a copy in a password manager), writes the connection to the server and to `../.rclone-holeai.conf`, and uploads the first backup.
- **Restore:** `bash tools/deploy/gdrive-restore.sh latest` downloads and decrypts the newest pack into `data/backups/gdrive/`. In it: `opt/holeai/backups/workspace-DAY.sqlite` → `/opt/holeai/data/workspace.sqlite` (service stopped), `opt/holeai/data/keys.secret` → `/opt/holeai/data/keys.secret` (without it the stored API keys cannot be read), `opt/holeai/data/generate` and `tenants` back under `/opt/holeai/data/`, `etc/` files back under `/etc/`; then `chown -R holeai:holeai /opt/holeai/data` and start holeai.
