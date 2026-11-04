# Keeps an SSH reverse tunnel open: the VPS's 127.0.0.1:8790 → this PC's QA (127.0.0.1:8790). Caddy serves it over HTTPS.
F="/c/Users/Administrator/Documents/New project/.env.vps.local"
get(){ grep -E "^$1=" "$F" | head -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"; }
while true; do
  ssh -N -i "$(get VPS_SSH_KEY_PATH)" -p "$(get VPS_PORT)" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$(get VPS_SSH_KNOWN_HOSTS_PATH)" \
    -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -R 127.0.0.1:8790:127.0.0.1:8790 "$(get VPS_USER)@$(get VPS_HOST)"
  sleep 5
done
