"""salefeed-memo-1128: the state _load memo gives fresh copies, re-reads a changed file, falls back on missing/broken files."""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, "/home/admin/reels-expert/core"); sys.path.insert(0, "/home/admin/reels-expert")
from core import game_events as G
import state as S
orig = S._load
G._memo_state_loads()
assert S._load is not orig and S._load._memo
G._memo_state_loads(); assert S._load._memo   # idempotent
d = Path(tempfile.mkdtemp()); f = d / "c.json"
f.write_text(json.dumps({"campaigns": [{"id": "a", "n": 1}]}))
a = S._load(f, {}); a["campaigns"][0]["n"] = 99
b = S._load(f, {}); assert b["campaigns"][0]["n"] == 1, b          # caller mutation never reaches the cache
c = S._load(f, {}); assert c == b and c is not b
time.sleep(0.01); f.write_text(json.dumps({"campaigns": [{"id": "a", "n": 2}, {"id": "b"}]}))
assert len(S._load(f, {})["campaigns"]) == 2                         # changed file is read again
assert S._load(d / "missing.json", {"x": 1}) == {"x": 1}             # missing -> default
(d / "bad.json").write_text("{not json"); assert S._load(d / "bad.json", {"y": 2}) == {"y": 2}
assert S.get_campaigns() == orig(S.CAMPAIGNS, {"campaigns": []}).get("campaigns", [])   # live file same as unmemoized
print("ALL OK")
