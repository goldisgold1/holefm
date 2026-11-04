"""Systemd tick (reels-dash-history.timer, every 60 s): Live tab v2. Builds the heavy read-only sources once into
state/dash_cache.json and appends one compact line to state/dash_history.jsonl (kept 7 days). Writes nothing else."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dash_v2 as D2
print(D2.tick())
