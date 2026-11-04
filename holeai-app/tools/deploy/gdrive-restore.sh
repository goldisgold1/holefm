#!/bin/bash
# Gets a HoleAI backup back from Google Drive, decrypted, into data/backups/gdrive/ on this PC (set up by gdrive-setup.sh).
#   bash tools/deploy/gdrive-restore.sh            # lists the backups on Drive
#   bash tools/deploy/gdrive-restore.sh latest     # downloads the newest one
#   bash tools/deploy/gdrive-restore.sh 2026-10-13 # downloads that day's
# The pack holds the database snapshot (opt/holeai/backups/workspace-DAY.sqlite), keys.secret, generated files, creator accounts
# and the server config; docs/DEPLOY.md → "Restore" says where each goes.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; top="$(cd "$here/../../.." && pwd)"; conf="$top/.rclone-holeai.conf"
[ -f "$conf" ] || { echo "Not connected yet: run bash tools/deploy/gdrive-setup.sh first."; exit 1; }
RCLONE="$(command -v rclone 2>/dev/null || ls "$LOCALAPPDATA"/Microsoft/WinGet/Links/rclone.exe 2>/dev/null || true)"
[ -n "$RCLONE" ] || { echo "rclone is not installed on this PC (run gdrive-setup.sh)."; exit 1; }
if [ $# -eq 0 ]; then "$RCLONE" --config "$conf" lsl gcrypt:; exit 0; fi
name="$("$RCLONE" --config "$conf" lsf gcrypt: --include 'offsite-*.tar.gz' | sort | { [ "$1" = latest ] && tail -1 || grep -F "offsite-$1" | tail -1; })"
[ -n "$name" ] || { echo "No backup for $1 on Drive."; exit 1; }
dest="$here/../../data/backups/gdrive"; mkdir -p "$dest"
"$RCLONE" --config "$conf" copy "gcrypt:$name" "$dest"
echo "Downloaded and decrypted: data/backups/gdrive/$name"
echo "Unpack it with: tar -xzf data/backups/gdrive/$name -C data/backups/gdrive/"
