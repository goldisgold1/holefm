# A copy of the VPS's latest nightly HoleAI backup on this PC (data/backups/vps/), so a lost server never loses the data.
# Keeps the newest 14 here. Safe to run any time (it only reads the backup the nightly job already made).
#   bash tools/deploy/pull-backup.sh
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p data/backups/vps
latest=$(bash tools/deploy/vps.sh 'ls -1t /opt/holeai/backups/workspace-*.sqlite 2>/dev/null | head -1') || exit 1
[ -n "$latest" ] || { echo "No backup on the VPS yet"; exit 1; }
name=$(basename "$latest")
bash tools/deploy/vps.sh "cat '$latest'" > "data/backups/vps/$name.part" && mv "data/backups/vps/$name.part" "data/backups/vps/$name" || { rm -f "data/backups/vps/$name.part"; echo "Copy failed"; exit 1; }
ls -1t data/backups/vps/workspace-*.sqlite | tail -n +15 | xargs -r rm -f
echo "Copied $name ($(wc -c < "data/backups/vps/$name") bytes) to data/backups/vps/"
