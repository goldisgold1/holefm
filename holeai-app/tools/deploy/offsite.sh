#!/bin/bash
# Nightly off-server copy (owner 2026-10-13: "back up the server onto Google Drive"). Runs on the VPS as root at 3:45, after the
# 3:30 database snapshot (/opt/holeai/backup.mjs): packs the newest snapshot, the key that unlocks the API keys stored in it
# (keys.secret), the generated files, client workspaces' snapshots and the server's config (service unit, Caddy), and uploads it
# ENCRYPTED to the owner's Google Drive ("HoleAI backups", rclone crypt over a drive.file remote: rclone sees only what it made).
# 30 days are kept on Drive, 3 packs here. Set up once with tools/deploy/gdrive-setup.sh (the owner's Google sign-in).
# Installed as /opt/holeai/offsite.sh; restore with tools/deploy/gdrive-restore.sh.
set -euo pipefail
B=/opt/holeai/backups CONF=/opt/holeai/rclone.conf DAY=$(date -u +%F)
[ -f "$CONF" ] || { echo "$(date -Is) offsite skipped: Google Drive is not connected yet (run tools/deploy/gdrive-setup.sh)"; exit 0; }
latest=$(ls -1t "$B"/workspace-*.sqlite 2>/dev/null | head -1)
[ -n "$latest" ] || { echo "$(date -Is) offsite skipped: no database snapshot yet"; exit 1; }
out="$B/offsite-$DAY.tar.gz"
items=("${latest#/}" opt/holeai/data/keys.secret opt/holeai/data/generate etc/systemd/system/holeai.service etc/caddy)
[ -d /etc/systemd/system/holeai.service.d ] && items+=(etc/systemd/system/holeai.service.d)
[ -d "$B/tenants" ] && items+=("${B#/}/tenants")
# Creator accounts: their keys and generated files (their databases come from the snapshots above, never the live files).
[ -d /opt/holeai/data/tenants ] && items+=(opt/holeai/data/tenants)
umask 077
tar -czf "$out.part" --exclude='workspace.sqlite*' -C / "${items[@]}"
mv "$out.part" "$out"
rclone --config "$CONF" copy "$out" gcrypt: --retries 5 --low-level-retries 10
rclone --config "$CONF" delete gcrypt: --min-age 30d --include 'offsite-*.tar.gz' || true
ls -1t "$B"/offsite-*.tar.gz | tail -n +4 | xargs -r rm -f
echo "$(date -Is) offsite ok: $(basename "$out") $(stat -c%s "$out") bytes to Google Drive (encrypted)"
