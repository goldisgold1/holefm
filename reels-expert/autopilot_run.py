import sys
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
import autopilot as AP
print("=== autopilot AUTO run (pick -> Kling gen -> finish -> Telegram) ===", flush=True)
r = AP.run_daily("auto")
print("RESULT:", r, flush=True)
