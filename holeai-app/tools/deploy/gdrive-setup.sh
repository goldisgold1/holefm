#!/bin/bash
# One-time: connects the server's nightly backup to YOUR Google Drive, encrypted (owner 2026-10-13). Run it yourself:
#   bash tools/deploy/gdrive-setup.sh
# What happens:
#   1. rclone is installed on this PC if needed (winget, Rclone.Rclone).
#   2. Google opens in your browser: sign in and click Allow. rclone asks only for "files it creates" (drive.file): it cannot see
#      anything else in your Drive.
#   3. A long random passphrase encrypts every backup before it leaves the server (Google only ever stores scrambled files). It is
#      saved in ../.env.vps.local and the connection in ../.rclone-holeai.conf (both stay off git); save the passphrase in your
#      password manager too: without it the backups cannot be opened.
#   4. The connection is written to the server and a first backup is uploaded to "HoleAI backups" in your Drive.
# The token and the passphrase are shown only in your own terminal.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; top="$(cd "$here/../../.." && pwd)"
envf="$top/.env.vps.local"; localconf="$top/.rclone-holeai.conf"
[ -f "$envf" ] || { echo "Missing $envf (the VPS settings): run this on the PC that deploys HoleAI."; exit 1; }

find_rclone(){ command -v rclone 2>/dev/null || ls "$LOCALAPPDATA"/Microsoft/WinGet/Links/rclone.exe 2>/dev/null || ls "$LOCALAPPDATA"/Microsoft/WinGet/Packages/Rclone.Rclone_*/rclone-*/rclone.exe 2>/dev/null | head -1; }
RCLONE="$(find_rclone || true)"
if [ -z "$RCLONE" ]; then
  echo "Installing rclone on this PC (winget, Rclone.Rclone)…"
  winget.exe install --id Rclone.Rclone -e --silent --accept-source-agreements --accept-package-agreements >/dev/null
  RCLONE="$(find_rclone || true)"
fi
[ -n "$RCLONE" ] || { echo "rclone did not install. Install it from https://rclone.org/downloads/ and run this again."; exit 1; }
echo "rclone: $("$RCLONE" version | head -1)"

echo
echo "Step 1 of 2: Google opens in your browser. Sign in and click Allow (rclone can only see files it creates)."
# {"scope":"drive.file"}
out="$("$RCLONE" authorize drive "eyJzY29wZSI6ImRyaXZlLmZpbGUifQ")"
raw="$(printf '%s\n' "$out" | sed -n '/--->/,/<---End paste/p' | sed '1d;$d' | tr -d '\r\n')"
# Older rclone prints the token itself ({"access_token":…}); newer rclone (1.7x) prints it wrapped: base64 of {"token":"{…}"}.
if [ "${raw:0:1}" = "{" ]; then token="$raw"
else token="$(node -e 'const j=JSON.parse(Buffer.from(process.argv[1],"base64url").toString());const t=j.token??j;process.stdout.write(typeof t==="string"?t:JSON.stringify(t))' "$raw" 2>/dev/null || true)"; fi
[ -n "$token" ] && [ "${token:0:1}" = "{" ] || { echo "Google did not hand back a token. Run this again and click Allow."; exit 1; }

echo
echo "Step 2 of 2: encrypting and connecting the server…"
if grep -q '^GDRIVE_BACKUP_PASSPHRASE=' "$envf"; then
  pass="$(grep '^GDRIVE_BACKUP_PASSPHRASE=' "$envf" | head -1 | cut -d= -f2-)"; salt="$(grep '^GDRIVE_BACKUP_SALT=' "$envf" | head -1 | cut -d= -f2-)"
  echo "(keeping the passphrase you already have, so older backups still open)"
else
  pass="$(openssl rand -base64 48 | tr -d '=+/\n' | cut -c1-40)"; salt="$(openssl rand -base64 48 | tr -d '=+/\n' | cut -c1-40)"
  printf '\n# Google Drive backups (tools/deploy/gdrive-setup.sh): without these the backups cannot be decrypted.\nGDRIVE_BACKUP_PASSPHRASE=%s\nGDRIVE_BACKUP_SALT=%s\n' "$pass" "$salt" >> "$envf"
fi
p1="$(printf '%s' "$pass" | "$RCLONE" obscure -)"; p2="$(printf '%s' "$salt" | "$RCLONE" obscure -)"
conf="$(printf '[gdrive]\ntype = drive\nscope = drive.file\ntoken = %s\n\n[gcrypt]\ntype = crypt\nremote = gdrive:HoleAI backups\npassword = %s\npassword2 = %s\n' "$token" "$p1" "$p2")"
printf '%s\n' "$conf" > "$localconf"; chmod 600 "$localconf" 2>/dev/null || true
printf '%s\n' "$conf" | bash "$here/vps.sh" 'umask 077; cat > /opt/holeai/rclone.conf'
echo "Uploading the first backup…"
bash "$here/vps.sh" '/opt/holeai/offsite.sh | tee -a /opt/holeai/backups/offsite.log'
echo
bash "$here/vps.sh" 'rclone --config /opt/holeai/rclone.conf lsl gcrypt: | tail -3'
echo
echo "Done. Every night at 3:45 (server time) an encrypted backup goes to \"HoleAI backups\" in your Google Drive; 30 days are kept."
echo "Your backup passphrase (also saved in .env.vps.local): put it in your password manager now:"
echo "  $pass"
