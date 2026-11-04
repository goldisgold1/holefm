"""One-off: full research pipeline (scan -> video/audio classify -> store) for a fixed set of accounts,
bypassing the dashboard job queue. Run: python core/_rescan_all.py"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_scan, state as S

ACCOUNTS = ["xaaemie", "m.ai_vu", "nyomi.b3be", "hellocathyz", "itseunchae"]


def run():
    for h in ACCOUNTS:
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        print(f"\n=== @{h} ===", flush=True)
        try:
            res = browser_scan.scan(h, top_frames=8, when_iso=now)
        except Exception as e:
            print(f"  scan failed: {e}", flush=True)
            continue
        items = list(res.get("outliers") or [])
        vids = sum(1 for r in items if r.get("video"))
        print(f"  scanned {res.get('sampled')} · {len(res.get('outliers', []))} outliers · "
              f"{len(items)} to study · {vids} real videos", flush=True)
        print(
            f"  {int(res.get('uncategorized_added') or 0)} new items await manual categorization",
            flush=True,
        )
    # report
    from collections import Counter
    c = Counter()
    for f in S.get_formats()["formats"]:
        for e in f.get("outlier_examples", []):
            c[e.get("format_type") or "?"] += 1
    print("\n=== FINAL format distribution ===", dict(c), flush=True)


if __name__ == "__main__":
    run()
