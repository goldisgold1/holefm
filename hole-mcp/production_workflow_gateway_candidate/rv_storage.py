"""Narrow RV store derivative; frozen shared storage source stays unchanged."""
from contextlib import contextmanager
import sqlite3

from production_reel_workflow_candidate.local_rv import RVStore
from .storage import existing_file,readonly


class ExistingRVStore(RVStore):
    """Keep frozen render semantics, with no database creation on a status read."""
    @contextmanager
    def read(self):
        db=readonly(self.database)
        try:yield db
        finally:db.close()

    @contextmanager
    def transaction(self):
        with self.admission():
            db=sqlite3.connect(existing_file(self.database).as_uri()+'?mode=rw',uri=True,timeout=5,isolation_level=None)
            db.row_factory=sqlite3.Row
            try:
                db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
                try:yield db;db.commit()
                except BaseException:db.rollback();raise
            finally:db.close()
