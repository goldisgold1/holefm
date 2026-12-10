"""upbank-1125 Task 0.7 one-off: a cluster row that says live while its id is archived gets live False. Nothing else changes.
Usage: python scripts/upbank_clean_1125.py [--file PATH] [--dry]   (default: state/source_clusters.json; back it up first)"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
a = sys.argv[1:]
path = Path(a[a.index("--file") + 1]) if "--file" in a else ROOT / "state" / "source_clusters.json"
dry = "--dry" in a
d = json.loads(path.read_text(encoding="utf-8"))
arch = {str(k).upper() for k in (d.get("archived") or {})}
fix = sorted(k for k, v in (d.get("discovered") or {}).items() if isinstance(v, dict) and v.get("live") and str(k).upper() in arch)
print(("DRY " if dry else "") + f"rows live AND archived: {fix}")
if fix and not dry:
    for k in fix:
        d["discovered"][k]["live"] = False
    st = path.stat()
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, st.st_mode & 0o777)
    try:
        os.chown(tmp, st.st_uid, st.st_gid)
    except PermissionError:
        pass
    os.replace(tmp, path)
    print(f"set live False on {len(fix)} rows")
