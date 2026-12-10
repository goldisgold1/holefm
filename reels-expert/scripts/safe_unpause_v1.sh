#!/usr/bin/env bash
# Safe Stage A Unpause Script (DEV-08 / v1-post-preflight)
# Explicitly asserts all 5 retired timers remain disabled + inactive.
#
# Usage:
#   /home/admin/reels-expert/scripts/safe_unpause_v1.sh --status
#   /home/admin/reels-expert/scripts/safe_unpause_v1.sh --apply

set -euo pipefail

REPO="/home/admin/reels-expert"
JOB_STARTER="$REPO/state/job_starter.json"
PY="$REPO/.venv/bin/python"
BACKUP_DIR="/root/ap1129/AUDIT_ENG/v1-post-preflight-1207"

STAGE_A_WORKERS=(
  dot-reels-worker.service
  dot-reels-worker-b.service
  dot-reels-worker-c.service
  dot-reels-worker-d.service
)

STAGE_A_TIMERS=(
  reels-job-starter.timer
  reels-test-picker.timer
)

RETIRED_TIMERS=(
  reels-qual-bank-fill.timer
  reels-qual-bank.timer
  reels-qual-copy.timer
  reels-qual-flow.timer
  reels-reel-labels.timer
)

unit_enabled() {
  systemctl is-enabled "$1" 2>/dev/null || true
}

unit_active() {
  systemctl is-active "$1" 2>/dev/null || true
}

check_retired_timers() {
  local bad=0
  echo "=== Retired Timers Guard (MUST be disabled + inactive) ==="
  for t in "${RETIRED_TIMERS[@]}"; do
    local en ac
    en="$(unit_enabled "$t")"
    ac="$(unit_active "$t")"
    if [[ "$en" != "disabled" || "$ac" != "inactive" ]]; then
      printf "  [FAIL] %-30s enabled=%-12s active=%s\n" "$t" "$en" "$ac"
      bad=1
    else
      printf "  [OK]   %-30s enabled=%-12s active=%s\n" "$t" "$en" "$ac"
    fi
  done
  return "$bad"
}

show_status() {
  echo "=== state/job_starter.json ==="
  if [[ -f "$JOB_STARTER" ]]; then
    "$PY" - "$JOB_STARTER" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for k in ("on", "stage_a", "max_running", "daily_credit_limit", "monthly_credit_limit", "make_while_posting_paused", "set_by", "set_at", "why"):
    if k in d:
        print(f"  {k}: {d[k]!r}")
PYEOF
  else
    echo "  [MISSING] $JOB_STARTER"
  fi

  echo "=== Stage A Workers ==="
  for w in "${STAGE_A_WORKERS[@]}"; do
    printf "  %-30s enabled=%-12s active=%s\n" "$w" "$(unit_enabled "$w")" "$(unit_active "$w")"
  done

  echo "=== Stage A Timers ==="
  for t in "${STAGE_A_TIMERS[@]}"; do
    printf "  %-30s enabled=%-12s active=%s\n" "$t" "$(unit_enabled "$t")" "$(unit_active "$t")"
  done

  check_retired_timers
}

apply_unpause() {
  echo "[safe_unpause_v1] Pre-flight check: verifying 5 retired timers stay disabled + inactive..."
  if ! check_retired_timers; then
    echo "ABORT: One or more retired timers is enabled or active. Refusing to unpause Stage A." >&2
    exit 1
  fi

  mkdir -p "$BACKUP_DIR"
  local ts
  ts="$(date -u +%Y%m%dT%H%M%SZ)"
  cp -a "$JOB_STARTER" "$BACKUP_DIR/job_starter.json.bak-$ts"
  echo "[safe_unpause_v1] Backed up job_starter.json -> $BACKUP_DIR/job_starter.json.bak-$ts"

  "$PY" - "$JOB_STARTER" <<'PYEOF'
import json, os, sys, tempfile
from datetime import datetime, timezone

path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    d = json.load(fh)
d["on"] = True
d["stage_a"] = True
d["max_running"] = 4
d["set_by"] = "Vincent (safe_unpause_v1.sh)"
d["set_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
d["why"] = "Stage A safe unpause via safe_unpause_v1.sh --apply"

fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".job_starter.", suffix=".tmp")
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    json.dump(d, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PYEOF

  echo "[safe_unpause_v1] Starting Stage A workers and timers..."
  systemctl start "${STAGE_A_WORKERS[@]}" "${STAGE_A_TIMERS[@]}"

  echo "[safe_unpause_v1] Post-start check: hard-asserting 5 retired timers remain disabled + inactive..."
  if ! check_retired_timers; then
    echo "CRITICAL: A retired timer became active/enabled after unpause! Stopping and disabling retired timers immediately." >&2
    systemctl stop "${RETIRED_TIMERS[@]}" || true
    systemctl disable "${RETIRED_TIMERS[@]}" || true
    exit 2
  fi

  echo "[safe_unpause_v1] Stage A unpause complete. Current status:"
  show_status
}

case "${1:-}" in
  --status)
    show_status
    ;;
  --apply)
    apply_unpause
    ;;
  *)
    echo "Usage: $0 {--status|--apply}" >&2
    exit 2
    ;;
esac
