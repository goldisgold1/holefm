# Ship this PC's code to the VPS HoleAI (plan A5): pack (no keys, no data), build next to the running app, swap, restart, check.
# The previous build stays in /opt/holeai/app-prev (roll back: swap the folders and restart). Run between replies.
#   bash tools/deploy/ship.sh            (from the creator-chatbot folder)
#   bash tools/deploy/ship.sh --npm-ci   (when package-lock.json changed)
set -u
cd "$(dirname "$0")/../.." || exit 1
NPM=""; [ "${1:-}" = "--npm-ci" ] && NPM=1
OUT="$(mktemp -u -t holeai-ship-XXXXXX).tgz"
tar --force-local -czf "$OUT" --exclude=./node_modules --exclude=./data --exclude=./output --exclude='./dist*' --exclude='./.env*' \
  --exclude=./.git --exclude=./apps --exclude=./audit-probes --exclude='*.sqlite*' --exclude='./*.tmp.ts' . || exit 1
bash tools/deploy/vps.sh "set -u; cd /opt/holeai && rm -rf app-next && mkdir app-next && tar xzf - -C app-next \
  && cp -a app/node_modules app-next/ \
  && { [ -d app/apps ] && cp -a app/apps app-next/; [ -d app/dist-tools ] && cp -a app/dist-tools app-next/; true; } \
  && chown -R holeai:holeai app-next \
  && sudo -u holeai -H bash -c 'cd /opt/holeai/app-next && ${NPM:+npm ci --no-audit --no-fund >/opt/holeai/npm-ci.log 2>&1 &&} npx vite build >/opt/holeai/build.log 2>&1' \
  || { echo 'BUILD FAILED, nothing swapped (see /opt/holeai/build.log)'; exit 1; }
  rm -rf app-prev && mv app app-prev && mv app-next app && { [ -f app-prev/.env ] && cp -p app-prev/.env app/.env; true; }
  systemctl restart holeai
  for i in \$(seq 1 60); do sleep 1; c=\$(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8787/api/auth/status || true); [ \"\$c\" = 200 ] && { echo \"holeai up after \${i}s\"; exit 0; }; done
  echo 'HOLEAI DID NOT COME UP: rolling back'; rm -rf app-bad && mv app app-bad && mv app-prev app && systemctl restart holeai; exit 1" < "$OUT"
status=$?; rm -f "$OUT"
code=$(curl -s -o /dev/null -w %{http_code} https://ai.holeacquisition.com/api/auth/status || true); echo "https://ai.holeacquisition.com → $code"
exit $status
