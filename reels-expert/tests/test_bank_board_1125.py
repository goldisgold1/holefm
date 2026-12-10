"""upbank-1125 Phase 6: what the Board's NEW cards read from ONE call, GET /api/bank/v1 (A4: no fan-out). Temp dirs only.
 BB1 rows carry main (main posting) and flow_low (a week under 4 new usable, the gate's flow number) with 4 weeks of flow
 BB2 Vincent gets the creators card: this week's adds of 20, the niche spread of watched creators (plain codebook names,
     "not sure" for untagged), life counts new / active / quiet / dropped; removed creators never count
 BB3 Elle gets only whether she may add and whether her add is a suggestion: no counts, no gate words, no money
 BB4 creators_card is pure: the same input gives the same card; a dropped creator leaves the spread
 BB5 no code in any text a person reads
 BB6 passed Reels waiting for Add all passed: count + plain names + live pictures, for Vincent and Elle
 BB7 Add all passed answers code + cluster per Reel added (the Board Undo removes exactly those)
Usage: python tests/test_bank_board_1125.py [core_dir]
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="bb-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"bank_gate": True}}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "log"
import cluster_bank as CB  # noqa: E402
import plain_names as PN  # noqa: E402
PN.names = lambda: {"NC40": "Kitchen taste test", "NC41": "Car song", "C5": "Direct everyday address"}
CB.battlefield = lambda person: {"models": [{"id": "M1", "name": "Scarlett"}], "rows": []}
CB.health_live = lambda now=None: {"rows": [], "faults": [], "polaris": 1}
CB.revive_candidates = lambda *a, **k: []
CB.main_posting = lambda hold=None, camps=None: {"C5"}
ST = {"discovered": {"NC40": {"name": "kitchen_taste", "live": False, "bank": {"state": "watch", "have": {"usable": 9, "creators": 3},
                              "weeks": {"2026-W45": 1, "2026-W46": 2, "2026-W47": 5, "2026-W48": 1}, "first_week": "2026-W40"}},
                     "NC41": {"name": "car_song", "live": True, "bank": {"state": "bank", "have": {"usable": 30, "creators": 7},
                              "weeks": {"2026-W44": 5, "2026-W45": 5, "2026-W46": 6, "2026-W47": 7, "2026-W48": 8}, "first_week": "2026-W40"}}},
      "merged": {}, "archived": {}}
SVF.CLUSTERS.write_text(json.dumps(ST))
NOW = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
HANDLES = {
    "a": {"added_by": "Vincent", "added_at": "2026-11-24T03:00:00Z", "niche": "everyday"},
    "b": {"added_by": "Elle", "added_at": "2026-11-24T04:00:00Z", "niche": "not_sure"},
    "c": {"added_by": "Vincent", "added_at": "2026-10-01T03:00:00Z", "niche": "everyday"},
    "d": {"added_by": "Vincent", "added_at": "2026-10-01T03:00:00Z", "niche": "fitness", "life": {"state": "dropped"}},
    "e": {"added_by": "Vincent", "added_at": "2026-10-01T03:00:00Z", "niche": "everyday", "removed_at": "2026-11-01T00:00:00Z"},
}
LIFE = {"a": "new", "b": "new", "c": "quiet", "d": "dropped", "e": "active"}
BOOK = {"everyday": "Everyday / girl next door", "fitness": "Fitness / gym girl"}
CB._creators_live = lambda: CB.creators_card(HANDLES, lambda h, r: LIFE[h], NOW, BOOK)

# BB4 / BB2 pure
c1 = CB.creators_card(HANDLES, lambda h, r: LIFE[h], NOW, BOOK)
c2 = CB.creators_card(HANDLES, lambda h, r: LIFE[h], NOW, BOOK)
check("BB4 pure: same input, same card", c1 == c2, (c1, c2))
check("BB2 week adds of 20 (Vincent + Elle count)", c1.get("added") == 2 and c1.get("target") == 20, c1)
sp = {x["name"]: x["n"] for x in c1.get("spread") or []}
check("BB2 spread of watched creators in plain names; dropped and removed leave it", sp == {"Everyday / girl next door": 2, "not sure yet": 1}, sp)
check("BB2 the + Add box gets the niche picks (codebook names)", c1.get("niches") == [{"key": "everyday", "name": "Everyday / girl next door"}, {"key": "fitness", "name": "Fitness / gym girl"}], c1.get("niches"))
check("BB2 life counts (removed never counts)", c1.get("life") == {"new": 2, "active": 0, "quiet": 1, "dropped": 1}, c1.get("life"))

# BB1
ve, ce = CB.api_get("/api/bank/v1", {}, "Vincent")
rows = {r["cluster"]: r for r in (ve.get("bank") or []) + (ve.get("watch") or [])}
check("BB1 api 200", ce == 200, ve)
check("BB1 main flag", rows.get("NC41", {}).get("main") is False and "main" in rows.get("NC40", {}), rows)
check("BB1 flow_low when a week is under 4 new; not when every week has 4+", rows.get("NC40", {}).get("flow_low") is True
      and rows.get("NC41", {}).get("flow_low") is False, rows)
check("BB1 four weeks of flow", len(rows.get("NC41", {}).get("weeks") or []) == 4, rows.get("NC41"))
check("BB2 Vincent's payload carries the creators card", (ve.get("creators") or {}).get("added") == 2, ve.get("creators"))

# BB3
el, cl = CB.api_get("/api/bank/v1", {}, "Elle")
ec = el.get("creators") or {}
check("BB3 Elle: may add + suggestion flag only", cl == 200 and set(ec) == {"can_add", "suggest"} and ec["can_add"] is True, ec)
txt = json.dumps(el)
check("BB3 Elle: no flow numbers, no gate words", '"weeks"' not in txt and '"why"' not in txt and "flow_low" not in txt and "$" not in txt, txt[:400])


# BB5
def texts(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("id", "cluster", "kind", "at", "by", "key") and isinstance(v, str):
                continue
            texts(v, out)
    elif isinstance(o, list):
        for v in o:
            texts(v, out)
    elif isinstance(o, str):
        out.append(o)
    return out


bad = [t for t in texts(ve, []) + texts(el, []) if re.search(r"\b(NC|C)\d+\b|POS-\d+|camp_\d+|\bR-[A-Z]", t)]
check("BB5 no code in any text a person reads", not bad, bad)

# BB6 passed Reels waiting for Add all passed: count + up to 6 pictures, for both people (no money, no numbers but the count)
PASSED = [("Dp1", "C5", {"recommended_at": "2026-11-24T00:00:00Z"}), ("Dp2", "NC41", {})]
SRC = {"Dp1": {"media": {"thumb": "https://cdn/x.jpg", "expires_ts": 4102444800}}, "Dp2": {"media": {"thumb": "https://cdn/y.jpg", "expires_ts": 1}}}
pc = CB.passed_card(PASSED, SRC, {"C5": "Direct everyday address", "NC41": "Car song"}, now_ts=1795000000)
check("BB6 passed card: count, names, a picture only while its link lives", pc.get("n") == 2
      and [(i["name"], bool(i.get("img"))) for i in pc["items"]] == [("Direct everyday address", True), ("Car song", False)], pc)
CB._passed_live = lambda: pc
el2, _ = CB.api_get("/api/bank/v1", {}, "Elle")
ve2, _ = CB.api_get("/api/bank/v1", {}, "Vincent")
check("BB6 both payloads carry it", (el2.get("passed") or {}).get("n") == 2 and (ve2.get("passed") or {}).get("n") == 2, el2.get("passed"))

# BB7 Add all passed answers which Reel went into which cluster (the Board's Undo removes exactly those, through the bank remove)
import source_supply as SS  # noqa: E402
SS._passed_rows = lambda q, st, main, lib: [("Dp1", "C5", {"url": "https://www.instagram.com/reel/Dp1/"})]
r7 = SS.add_all_passed("Elle", queue=[], src={}, st={}, main=set(), lib=[], ci=object(), dry=True)
check("BB7 add_all_passed returns code + cluster per Reel", r7.get("rows") == [{"code": "Dp1", "cluster": "C5"}], r7)
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
