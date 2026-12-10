"""Coder 2026-11-14: judge_bets must not crash when a Test time has no zone and a bet time has one."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
from datetime import datetime, timezone
import market_bot as MB
bets = [{"at": "2026-11-01T00:00:00Z", "kind": "cluster", "target": "C1"}]
tests = [{"cluster": "C1", "started_at": "2026-11-05T10:00:00", "passed": True}]
try:
    MB.judge_bets_pure(bets, tests, datetime.now(timezone.utc)); MB.judge_bets(); print("ALL PASS"); ok = True
except Exception as e:
    print("FAIL", type(e).__name__, e); ok = False
sys.exit(0 if ok else 1)
