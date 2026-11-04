# VPS firewall: only SSH, HTTP and HTTPS from the internet (proposed at launch 2026-10-13; run only on the owner's "close it").
# Closes AdsPower's ports (20408, 20409, 20725, 50325) and the marketing dashboard's direct port 8765 to the outside; both keep
# working on the server itself, and the dashboard stays reachable at https://dashboard.holeacquisition.com through Caddy.
# Undo: bash tools/deploy/vps.sh 'ufw disable'
#   bash tools/deploy/firewall.sh
set -u
cd "$(dirname "$0")/../.." || exit 1
SSH_PORT=$(grep -E '^VPS_PORT=' "../.env.vps.local" | head -1 | cut -d= -f2- | tr -d '"'"'"' ')
[ -n "$SSH_PORT" ] || SSH_PORT=22
bash tools/deploy/vps.sh "set -e; ufw --force reset >/dev/null; ufw default deny incoming; ufw default allow outgoing; \
  ufw allow ${SSH_PORT}/tcp comment 'ssh'; ufw allow 80/tcp comment 'http'; ufw allow 443/tcp comment 'https'; \
  ufw --force enable; ufw status verbose | head -20"
