"""speed-1203: capacity_check turns views needed into Reels needed with the MEAN views per Reel (total views = Reels x mean).
The median (149 on Dec 2) under-counts a skewed views spread and asked for ~3.6x too many Reels. R-CAPACITY names no statistic.
Temp state only. Run: .venv/bin/python tests/test_capacity_mean_1203.py [path/to/capacity_check.py]"""
import importlib.util, json, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "capacity_check.py"
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
spec = importlib.util.spec_from_file_location("cc_mean_under_test", CS)
CC = importlib.util.module_from_spec(spec); spec.loader.exec_module(CC)

now = datetime.now(timezone.utc)
T = Path(tempfile.mkdtemp())
views = [100, 100, 100, 1000]                      # median 100, mean 325, total 1,300
pub = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
(T / "zernio_reel_reads.json").write_text(json.dumps(
    {"acc": {f"r{i}": {"published_at": pub, "latest": {"views": v}} for i, v in enumerate(views)}}))
(T / "goals_banner_cache.json").write_text(json.dumps({"data": {"money": [{"id": "net30", "value": 13}]}}))   # $10,000 per 1M
(T / "stacked_net.json").write_text(json.dumps({"by_account": [{"account_id": "ig_x", "net": 13}]}))
(T / "goals_plan.json").write_text(json.dumps({"goals": [{"id": "net-2026-12", "period": {"kind": "month"}, "target": 1000}]}))
CC.STATE = T

c = CC.compute(now, plan={"models": [{"accounts_needed": 1, "accounts_in_work": 1, "clusters_in_work": 3}]}, goals=[])
dec = next(m for m in c["months"] if m["month"] == "2026-12")
pace = CC.PACE_PER_ACCOUNT_DAY
bad = 0
for name, ok, got in [
    ("views needed: $1,000 at $10,000 per 1M = 100,000", dec["views_needed"] == 100000, dec["views_needed"]),
    ("Reels needed = views needed / MEAN views per Reel (100,000 / 325 = 308, not / median 100 = 1,000)",
     dec["reels_needed"] == round(100000 / 325), dec["reels_needed"]),
    ("accounts needed follow the mean", dec["accounts_needed"] == round(100000 / 325 / (pace * 30), 1), dec["accounts_needed"]),
    ("traced accounts needed follow the mean",
     dec["accounts_needed_traced"] == round(100000 / 325 / (pace * 30), 1), dec["accounts_needed_traced"]),
    ("output says which number it divided by", c.get("mean_views_per_reel") == 325, c.get("mean_views_per_reel")),
    ("median is still reported for the cards", c.get("median_views_per_reel") == 100, c.get("median_views_per_reel")),
]:
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"got {got}")
sys.exit(1 if bad else 0)
