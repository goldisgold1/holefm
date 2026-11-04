"""Explicit source/evidence freeze; does not deploy or provision anything."""
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'oauth_discovery_candidate/payload'))
from .native import SOURCE_FILES

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n',encoding='utf-8')
receipt=json.loads((HERE/'verification-result.json').read_text())
if not receipt['success'] or receipt['errors'] or receipt['failures']:raise SystemExit('Successful verification required')
save(HERE/'native-source-pins.json',{name:sha(ROOT/'_inspect/marketing-write-current'/name) for name in sorted(SOURCE_FILES)})
save(HERE/'native-asset-source-pins.json',{name:sha(ROOT/'_inspect/holeai'/name) for name in ['server/generate.ts','server/store.ts']})
dependencies=['production_access_candidate/access.py','production_approval_candidate/contracts.py',
    'oauth_discovery_candidate/payload/hole_mcp/backend.py','oauth_discovery_candidate/payload/hole_mcp/security.py',
    'oauth_discovery_candidate/payload/hole_mcp/oauth.py','oauth_discovery_candidate/payload/hole_mcp/grant_reader.py']
save(HERE/'dependency-contract.json',{'schema':'native-authoring-reviewed-dependencies.v1','activation':False,
    'source_pins':{name:sha(ROOT/name) for name in dependencies},
    'external_runtime_inputs':['current original-owner access and native source facade','existing shared native/grant/media admission',
        'preprovisioned immutable origins SQLite','existing own native asset SQLite/media'],
    'tool_registration_or_new_grant':False})
save(HERE/'tool-definitions.json',__import__('production_plan_authoring_candidate.contracts',fromlist=['definitions']).definitions())
files={p.relative_to(HERE).as_posix():sha(p) for p in sorted(HERE.iterdir()) if p.is_file() and p.name!='file-manifest.json'}
save(HERE/'file-manifest.json',{'schema':'native-plan-authoring-source-freeze.v1','files':files,'activation':False})
print(json.dumps({'files':len(files),'manifest_sha256':sha(HERE/'file-manifest.json')}))
