"""Consistent local SQLite snapshots, including active WAL data. Never prints records."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = root / "data"
destination = data / "backups" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
databases = [path for path in data.rglob("*.sqlite") if "backups" not in path.relative_to(data).parts]
report = []
for path in databases:
    target = destination / path.relative_to(data)
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as source:
        with sqlite3.connect(target) as snapshot:
            source.backup(snapshot)
            integrity = snapshot.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError("Snapshot integrity check failed")
            counts = dict(snapshot.execute("SELECT kind, count(*) FROM records GROUP BY kind"))
            jobs = dict(snapshot.execute("SELECT json_extract(data, '$.status'), count(*) FROM records WHERE kind='job' GROUP BY 1"))
            report.append({"database": str(path.relative_to(root)), "snapshot": str(target.relative_to(root)), "integrity": integrity, "counts": counts, "job_statuses": jobs})
destination.mkdir(parents=True, exist_ok=True)
(destination / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report))
