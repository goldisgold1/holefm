"""Existing private ledger only; construction and saved reads provision nothing."""
from contextlib import contextmanager
from pathlib import Path
import json
import re
import sqlite3
import stat

from generation_candidate.batch_mcp.engine import BatchError


def existing_file(path):
    path=Path(path).absolute()
    if path!=path.resolve() or any(p.is_symlink() for p in [path,*path.parents]):raise BatchError('workflow_ledger_path_unsafe')
    row=path.stat()
    if not stat.S_ISREG(row.st_mode) or row.st_nlink!=1 or not 0<row.st_size<=512*1024*1024:raise BatchError('preprovisioned_workflow_ledger_required')
    return path


def readonly(path):
    db=sqlite3.connect(existing_file(path).as_uri()+'?mode=ro',uri=True,timeout=1.5,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA query_only=ON');db.execute('PRAGMA busy_timeout=1500')
    return db


def validate_existing_schema(path,schema,pools,canonical):
    expected=sqlite3.connect(':memory:')
    actual=readonly(path)
    try:
        expected.executescript(schema)
        query="SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
        normalize=lambda rows:[(r[0],r[1],r[2],re.sub(r'\s+','',r[3] or '').lower()) for r in rows]
        if normalize(expected.execute(query))!=normalize(actual.execute(query)):
            raise BatchError('preprovisioned_workflow_schema_required')
        row=actual.execute("SELECT value FROM settings WHERE key='pool_config'").fetchone()
        if row is None or row[0]!=canonical(pools):raise BatchError('pool_configuration_conflict')
    finally:actual.close();expected.close()
