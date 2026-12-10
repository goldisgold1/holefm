"""Coder 2026-11-15: a label-only pack change re-opens a competitor card at most once a day; any change waits 6 h after a card."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
from datetime import datetime, timedelta, timezone
import market_bot as MB, market_pack as MP
now = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
src = {"handles": {"amy": {"followers": 100}}, "reels": {str(i): {"code": f"c{i}", "creator": "amy", "posted_at": f"2026-11-{i+1:02d}", "metrics_at": iso(now), "x": 1.0} for i in range(12)}}
lab4 = {f"c{i}": {"format": "f"} for i in range(5)}
lab5 = {f"c{i}": {"format": "f"} for i in range(6)}
p4, p5 = MP.pack_pure("amy", src, lab4, now.timestamp()), MP.pack_pure("amy", src, lab5, now.timestamp())
src2 = {**src, "reels": {**src["reels"], "99": {"code": "new", "creator": "amy", "posted_at": "2026-11-30", "metrics_at": iso(now), "x": 1.0}}}
pn = MP.pack_pure("amy", src2, lab5, now.timestamp())
assert p4["fingerprint"] != p5["fingerprint"] and p4["content_fp"] == p5["content_fp"] and pn["content_fp"] != p5["content_fp"]
card = lambda hrs, cfp=p4["content_fp"]: {"amy": {"fingerprint": p4["fingerprint"], "content_fp": cfp, "at": iso(now - timedelta(hours=hrs)), "v": 2}}  # poscards-1122: v2 card (a v1 card on the same pack is due for its v2 re-read)
due = lambda pk, c: [x for x in MB.due_pure([pk], c, {"2026-W46": 1, MB.week_of(now): 1}, set(), {}, now) if x["kind"] == "competitor"]
checks = {
 "no card -> due": len(due(p5, {})) == 1,
 "same pack -> not due": not due(p4, card(48)),
 "label only, 23 min -> not due": not due(p5, card(0.4)),
 "label only, 23 h -> not due": not due(p5, card(23)),
 "label only, 25 h -> due": len(due(p5, card(25))) == 1,
 "new Reel, 15 min -> not due": not due(pn, card(0.25)),
 "new Reel, 7 h -> due": len(due(pn, card(7))) == 1,
 "old card w/o content_fp, 1 h -> not due": not due(p5, card(1, None)),
 "old card w/o content_fp, 7 h -> due": len(due(p5, card(7, None))) == 1,
}
bad = [k for k, v in checks.items() if not v]
print("ALL PASS" if not bad else "FAIL " + "; ".join(bad)); sys.exit(1 if bad else 0)
