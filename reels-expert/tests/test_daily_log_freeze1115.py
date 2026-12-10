"""daily_log (R-CHAIN / Imperium step 4.1): one file per ICT day; one row per active Instagram account plus one business row.
Results are credited to the day the Reel was POSTED (its 48 h read lands on the post day), with the Reel's cluster and engine on the row.
Run: python3 tests/test_daily_log_freeze1115.py [path to core/daily_log.py]"""
import importlib.util, json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "daily_log.py"
sys.path.insert(0, str(ROOT / "core"))
bad = 0


def case(name, ok):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name)


try:
    spec = importlib.util.spec_from_file_location("dl_under_test", SRC)
    DL = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(DL)
except Exception as e:  # noqa: BLE001
    print("FAIL module did not load:", e)
    sys.exit(1)

SRCS = {
    "accounts": ["ig_a", "ig_b"],
    "posts": [{"profile_id": "ig_a", "status": "published", "sent_at": "2026-11-10T02:00:00+00:00", "ec_id": "C2-PROD-20261027-EC11",
               "rv_id": "C2-PROD-20261027-EC11-RV1", "post_url": "https://www.instagram.com/reel/AAA/", "test_id": "T-QUAL-7"},
              # ap1128: handed over on Nov 10 ICT (sent_at), but Instagram published it Nov 12 01:00 ICT -> credited to Nov 12
              {"profile_id": "ig_a", "status": "published", "sent_at": "2026-11-09T20:00:00+00:00", "published_at": "2026-11-11T18:00:00.000Z",
               "at": "2026-11-09T19:59:00+00:00", "ec_id": "C3-X-EC2", "rv_id": "C3-X-EC2-RV1", "post_url": "https://www.instagram.com/reel/LATE/"},
              {"profile_id": "ig_a", "status": "published", "kind": "bonus", "content_type": "story", "sent_at": "2026-11-10T03:00:00+00:00",
               "post_url": "https://www.instagram.com/stories/x/1"},
              {"profile_id": "ig_b", "status": "failed", "sent_at": "2026-11-10T04:00:00+00:00", "ec_id": "C5-X-EC1", "rv_id": "C5-X-EC1-RV1"}],
    "reads": {"ig_a": {"p1": {"url": "https://www.instagram.com/reel/AAA/", "published_at": "2026-11-10T02:00:05.000Z",
                              "reads": {"48": {"views": 5919, "reach": 3739, "read_at": "2026-11-12T02:10:00Z"}}}}},
    "revenue_days": [{"date": "2026-11-10", "usd": 45.0, "tx": 1}],
    "changes": [{"key": "chg1", "what": "x", "at": "2026-11-10T05:00:00Z"}, {"key": "chg0", "what": "y", "at": "2026-11-08T05:00:00Z"}],
    "adds": [{"at": "2026-11-10T06:00:00Z", "added": ["@one", "@two"]}],
    "judged": ["2026-11-10T07:00:00Z", "2026-11-10T08:00:00Z", "2026-11-11T08:00:00Z"],
    "reviews": [{"at": "2026-11-10T09:00:00Z", "action": "remake_reject"}, {"at": "2026-11-10T09:30:00Z", "action": "approve"}],
    "jobs_done": [1794279600.0],   # 2026-11-10 03:00 UTC
    "ledger": [{"rv_id": "C2-PROD-20261027-EC11-RV1", "model": "wan3_0", "kind": "attached"}],
}

rows = DL.build_day("2026-11-10", SRCS)
by = {r.get("account") or r.get("row"): r for r in rows}
a = by.get("ig_a") or {}
case("a Reel's 48 h views land on its post day, not its read day", a.get("views_48h") == 5919 and a.get("reach_48h") == 3739)
case("the account row counts Reels and Stories apart, failed posts not counted", a.get("posts") == 1 and a.get("stories") == 1
     and (by.get("ig_b") or {}).get("posts") == 0)
rl = (a.get("reels") or [{}])[0]
case("each Reel carries its cluster and engine", rl.get("cluster") == "C2" and rl.get("engine") == "wan3_0" and rl.get("views_48h") == 5919)
b = by.get("business") or {}
case("business row: NET, changes made that day, inputs", b.get("net_usd") == 45.0 and b.get("changes") == ["chg1"]
     and b.get("creators_added") == 2 and b.get("sources_judged") == 2 and b.get("review_decisions") == 2 and b.get("jobs_done") == 1)
zero = {r.get("account") or r.get("row"): r for r in DL.build_day("2026-11-11", SRCS)}
case("a day with no posts still has a zero row per active account", set(zero) >= {"ig_a", "ig_b", "business"}
     and zero["ig_a"]["posts"] == 0 and zero["ig_a"]["views_48h"] == 0)
S2 = dict(SRCS, posts=[{"profile_id": "ig_a", "status": "published", "sent_at": "2026-11-10T02:00:00+00:00", "ec_id": "EC-DRAFT-1",
                        "rv_id": "RV1", "post_url": "https://www.instagram.com/reel/B1/"},
                       {"profile_id": "ig_b", "status": "published", "sent_at": "2026-11-10T02:00:00+00:00", "ec_id": "EC-DRAFT-2",
                        "rv_id": "RV1", "post_url": "https://www.instagram.com/reel/B2/"}],
          ledger=[{"ec_id": "EC-DRAFT-1", "rv_id": "RV1", "model": "kling4_0"}, {"ec_id": "EC-DRAFT-2", "rv_id": "RV1", "model": "wan3_0"}])
e = {r.get("account"): (r.get("reels") or [{}])[0].get("engine") for r in DL.build_day("2026-11-10", S2) if r.get("account")}
case("two Reels sharing a bare RV1 id keep their own engine", e == {"ig_a": "kling4_0", "ig_b": "wan3_0"})
case("each Reel carries its test id (None when it has none)", rl.get("test_id") == "T-QUAL-7")
pub = {r.get("account"): r for r in DL.build_day("2026-11-12", SRCS) if r.get("account")}
pl = (pub["ig_a"].get("reels") or [{}])[0]
case("a Reel is credited to the ICT day Instagram published it, not the hand-over day",
     pub["ig_a"]["posts"] == 1 and pl.get("code") == "LATE" and "test_id" in pl and pl.get("test_id") is None)
nopub = dict(SRCS, posts=[{"profile_id": "ig_a", "status": "published", "sent_at": "2026-11-09T20:00:00+00:00", "post_url": "https://www.instagram.com/reel/S/"}])
case("no published_at: falls back to sent_at", {r.get("account"): r for r in DL.build_day("2026-11-10", nopub)}["ig_a"]["posts"] == 1)
tmp = Path(tempfile.mkdtemp())
p1 = DL.write_day("2026-11-10", SRCS, out_dir=tmp)
first = p1.read_bytes()
p2 = DL.write_day("2026-11-10", SRCS, out_dir=tmp)
case("rewriting a day gives the same file", p2.read_bytes() == first and len(first.splitlines()) == 3)
sys.exit(1 if bad else 0)
