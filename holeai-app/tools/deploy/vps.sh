# Runs one command on the owner's VPS with the key-based settings from .env.vps.local (values are never printed).
F="/c/Users/Administrator/Documents/New project/.env.vps.local"
get(){ grep -E "^$1=" "$F" | head -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"; }
ssh -i "$(get VPS_SSH_KEY_PATH)" -p "$(get VPS_PORT)" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$(get VPS_SSH_KNOWN_HOSTS_PATH)" -o ConnectTimeout=15 "$(get VPS_USER)@$(get VPS_HOST)" "$@"
