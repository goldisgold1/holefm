"""Self-heal for competitor scrapes (PC-Claude 2026-11-06, Vincent: make it run by itself).

The dashboard keeps scrape jobs in memory. When it restarts mid-scrape the job disappears but the creator stays
'queued'/'running' in state/research_workspace.json, and the scheduler never picks it again (Nov 5 restart left 13
creators stuck for days). Every 30 min: any creator queued/running with no update for STUCK_H hours is marked
'error' (job lost) and re-scheduled, staggered GAP_MIN apart, so the dashboard's own scheduler re-queues it.
Never starts a browser itself. --dry shows what it would do."""
import json, sys, os
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/home/admin/reels-expert/core"); os.chdir("/home/admin/reels-expert")
import research_workspace as RW
STUCK_H, GAP_MIN = 3, 6
dry = "--dry" in sys.argv
now = datetime.now(timezone.utc)
healed = []
with RW._LOCK:
    st = RW._load()
    i = 0
    for key, rec in st["creators"].items():
        if rec.get("status") not in ("queued", "running"):
            continue
        upd = RW._parse_iso(rec.get("updated_at"))
        if upd and now - upd < timedelta(hours=STUCK_H):
            continue
        when = now + timedelta(minutes=GAP_MIN * i); i += 1
        healed.append((key, rec.get("status"), rec.get("updated_at"), when.isoformat(timespec="seconds")))
        if not dry:
            rec["status"] = "error"
            rec["last_error"] = f"scrape job lost or hung (no update since {rec.get('updated_at')}); re-scheduled by research_heal"
            if rec.get("schedule_mode") == "scheduled":
                rec["scheduled_for"] = RW._iso(when)
            rec["updated_at"] = RW._iso()
    if healed and not dry:
        RW._save(st)
print(json.dumps({"dry": dry, "healed": healed}, indent=1))
