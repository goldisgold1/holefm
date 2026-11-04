"""Prepare one reviewed derivative, never modify frozen native/core files."""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'generation_candidate/batch_mcp/engine.py'


def prepare():
    source=SOURCE.read_text(encoding='utf-8')
    changes={
        'from .assets import AssetStore, BoundAssetReader':'from generation_candidate.batch_mcp.assets import AssetStore, BoundAssetReader',
        'from .contracts import NativeAuthority, Principal, Provider':'from generation_candidate.batch_mcp.contracts import NativeAuthority, Principal, Provider',
        'from .validation import ID, approval_digest, canonical, digest, fields, integer, text, validate_snapshot':
            'from .validation import ID, approval_digest, canonical, digest, fields, integer, text, validate_snapshot\nfrom .storage import existing_file, readonly, validate_existing_schema',
        'class BatchError(Exception):\n    def __init__(self, code: str):\n        self.code = code\n        super().__init__(code)':
            'from generation_candidate.batch_mcp.engine import BatchError',
        'self.database = Path(database).resolve()\n        self.database.parent.mkdir(parents=True, exist_ok=True)':
            'self.database = existing_file(database)',
        '        with self._read() as db:\n            db.executescript(SCHEMA)\n        with self._transaction() as db:\n            existing = db.execute("SELECT value FROM settings WHERE key=\'pool_config\'").fetchone()\n            if existing and existing[0] != canonical(self.pools):\n                raise BatchError("pool_configuration_conflict")\n            db.execute("INSERT OR IGNORE INTO settings VALUES(\'pool_config\',?)", (canonical(self.pools),))':
            '        validate_existing_schema(self.database, SCHEMA, self.pools, canonical)',
        'db = sqlite3.connect(self.database, timeout=10, isolation_level=None)':
            'db = sqlite3.connect(existing_file(self.database).as_uri()+"?mode=rw", uri=True, timeout=10, isolation_level=None)',
        '    def _read(self):\n        db = self._connect()':'    def _read(self):\n        db = readonly(self.database)',
    }
    for old,new in changes.items():
        if source.count(old)!=1:raise ValueError('Frozen source anchor drift')
        source=source.replace(old,new)
    destination=ROOT/'engine_v2.py'
    destination.write_text(source,encoding='utf-8',newline='\n')
    record={'schema':'whole-workflow-engine-derivative.v1','frozen_core_source':'generation_candidate/batch_mcp/engine.py',
            'frozen_core_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            'prepared_engine_sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),
            'changes':['absolute frozen dependencies','same BatchError identity','versioned Studio validator',
                       'existing-schema-only constructor','read-only saved queries','mode=rw never creates ledger'],
            'frozen_core_modified':False,'activation':False}
    (ROOT/'engine-source-overlay.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    return record

if __name__=='__main__':print(json.dumps(prepare()))
