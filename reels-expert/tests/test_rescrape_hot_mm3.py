"""Market Machine Plan 3: re-scrape by value. A creator with an outlier (x >= 3) posted in the last 7 days is re-read every 24 h, so
first-day speed and fresh outliers are caught; the others keep the R-HANDLE-HEALTH cadence. Held behind R-RESCRAPE-HOT (Monday window).
The burner's daily creator cap (creator_life.day_cap) still applies, so this re-orders scrapes, it never adds burner load past the cap.
Usage: python tests/test_rescrape_hot_mm3.py"""
import json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="rh-"))
os.environ["SOURCING_STATE_DIR"] = str(TMP)
os.environ["UPBANK_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import sourcing as SO  # noqa: E402
import upstream_switches as US  # noqa: E402
US.RULES = TMP / "rules_of_record.json"
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")
d = SO._empty()
for h in ("hot", "warm", "cold"):
    d["handles"][h] = {"handle": h, "added_by": "Vincent", "added_at": iso(NOW - timedelta(days=60)), "status": "ok",
                       "last_scrape": iso(NOW - timedelta(hours=30))}
d["reels"] = {"h1": {"creator": "hot", "x": 6.0, "posted_at": iso(NOW - timedelta(days=2))},
              "w1": {"creator": "warm", "x": 4.0, "posted_at": iso(NOW - timedelta(days=20))},
              "c1": {"creator": "cold", "x": 1.0, "posted_at": iso(NOW - timedelta(days=3))}}
(TMP / "upstream.json").write_text(json.dumps({"switches": {"creator_life": True}}))
(TMP / "rules_of_record.json").write_text(json.dumps({"rules": []}))
US.forget()
check("H1 rule not live: nobody is due 30 h after a scrape (72 h cadence)", SO.due_handles(d, NOW) == [], SO.due_handles(d, NOW))
(TMP / "rules_of_record.json").write_text(json.dumps({"rules": [{"id": "R-RESCRAPE-HOT", "value": {"hot_days": 7, "every_h": 24}}]}))
US.forget()
due = SO.due_handles(d, NOW)
check("H2 rule live: a creator with an outlier in the last 7 days is due after 24 h", due == ["hot"], due)
check("H3 an outlier 20 days ago keeps the normal cadence", "warm" not in due)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
