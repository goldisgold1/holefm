"""state-memo-1128: memo gives fresh copies, re-reads a changed file, falls back on missing/broken files; same answers as unmemoized."""
import json, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, "/home/admin/reels-expert/core"); sys.path.insert(0, "/home/admin/reels-expert")
import state as S
import state_memo
orig = S._load
before = orig(S.CAMPAIGNS, {"campaigns": []}).get("campaigns", [])
assert state_memo.install() and S._load is not orig and S._load._memo
assert state_memo.install() and S._load._orig is orig      # idempotent
d = Path(tempfile.mkdtemp()); f = d / "c.json"
f.write_text(json.dumps({"campaigns": [{"id": "a", "n": 1}]}))
a = S._load(f, {}); a["campaigns"][0]["n"] = 99
b = S._load(f, {}); assert b["campaigns"][0]["n"] == 1, b
c = S._load(f, {}); assert c == b and c is not b
time.sleep(0.01); f.write_text(json.dumps({"campaigns": [{"id": "a", "n": 2}, {"id": "b"}]}))
assert len(S._load(f, {})["campaigns"]) == 2
assert S._load(d / "missing.json", {"x": 1}) == {"x": 1}
(d / "bad.json").write_text("{not json"); assert S._load(d / "bad.json", {"y": 2}) == {"y": 2}
assert S.get_campaigns() == before
import core.rules_of_record as R
# lights2-1202 C-LH38: run() writes its table, page, stamps and change log: here on temp copies, never the live state
import shutil
tmp = Path(tempfile.mkdtemp(prefix="rules_memo_"))
for name in ("TABLE", "MD", "STAMPS", "CHANGES"):
    src = getattr(R, name)
    if src.exists():
        shutil.copy2(src, tmp / src.name)
    setattr(R, name, tmp / src.name)
assert all(getattr(R, n).parent == tmp for n in ("TABLE", "MD", "STAMPS", "CHANGES"))
assert R.run(live=False)["open_tests"]
assert (tmp / "rules_of_record.json").exists()
print("ALL OK")
