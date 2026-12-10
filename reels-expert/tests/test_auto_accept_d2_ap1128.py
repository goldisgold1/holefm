"""ap1128 N, owner decision D2 (Nov 28): the machine may add passed sources, but only from creators already approved. auto_accept takes a
passed Reel only when its creator is on the watched list, not removed, and approved by a person (added by Vincent or Elle, or a bot add
that carries the owner's recorded words, or approved_by Vincent / Elle). Market-machine adds, unknown and removed creators are skipped,
with the reason. Usage: python tests/test_auto_accept_d2_ap1128.py"""
import json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="d2-"))
(TMP / "state").mkdir()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import source_supply as S  # noqa: E402
S.ROOT, S.QUEUE, S.CONFIG = TMP, TMP / "state" / "source_filter_queue.json", TMP / "state" / "production_sources.json"
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
OLD = "2026-11-26T00:00:00Z"
H = {"vin": {"added_by": "Vincent"}, "elle": {"added_by": "Elle"}, "mm": {"added_by": "Market machine"},
     "cos": {"added_by": "Chief of Staff", "owner_words": "Vincent in chat: add them"}, "bot": {"added_by": "PC Claude (verify run)"},
     "gone": {"added_by": "Vincent", "removed_at": "2026-11-20T00:00:00Z"}, "ok2": {"added_by": "Market machine", "approved_by": "Vincent"}}
reels = {c: {"creator": h, "url": f"https://www.instagram.com/reel/{c}/"} for c, h in
         (("V1", "vin"), ("E1", "elle"), ("M1", "mm"), ("C1", "cos"), ("B1", "bot"), ("G1", "gone"), ("A1", "ok2"))}
q = [{"content_id": f"ig:{c}", "status": "recommended", "cluster": "C2", "recommended_at": OLD, "handle": "@" + r["creator"]} for c, r in reels.items()]
q.append({"content_id": "ig:U1", "status": "recommended", "cluster": "C2", "recommended_at": OLD, "handle": "@unknown"})
(TMP / "state" / "source_filter_queue.json").write_text(json.dumps({"items": q}))
(TMP / "state" / "sourcing.json").write_text(json.dumps({"handles": H, "reels": reels}))
(TMP / "state" / "stage_a_hold.json").write_text(json.dumps({"keep": ["C2"]}))
(TMP / "state" / "production_sources.json").write_text(json.dumps({}))

check("D0 approved_creator exists", hasattr(S, "approved_creator"))
sk = []
got = S.auto_accept(now=NOW, dry=True, skipped=sk)
check("D1 only creators a person approved give sources", sorted(got) == ["A1", "C1", "E1", "V1"], got)
why = {x["code"]: x["why"] for x in sk}
check("D2 a market-machine add is skipped with the reason", "M1" in why and "not approved by a person" in why["M1"], why)
check("D3 a bot add without the owner's words is skipped", "B1" in why, why)
check("D4 a removed creator is skipped", "G1" in why and "removed" in why["G1"], why)
check("D5 an unknown creator (not on the watched list) is skipped", "U1" in why and "not a watched creator" in why["U1"], why)
added = []
class CI:
    @staticmethod
    def add_reel(cl, payload):
        added.append(cl)
got2 = S.auto_accept(now=NOW, dry=False, ci=CI)
check("D6 the live path adds exactly the approved ones", sorted(got2) == sorted(got) and len(added) == 4, (got2, added))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
