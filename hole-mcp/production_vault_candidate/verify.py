"""Read-only verification of both frozen candidates and their direct sources."""
from pathlib import Path
import hashlib,json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
total=0
for directory in [HERE,ROOT/'production_vault_transport_candidate']:
    manifest=json.loads((directory/'frozen-manifest.json').read_text())
    for p,h in manifest['files'].items():
        if sha(directory/p)!=h:raise SystemExit('Candidate drift: '+str(directory.name)+'/'+p)
        total+=1
    source=json.loads((directory/'source-manifest.json').read_text())
    for group in ['runtime_files','native_source_files','authorizer_only_dependencies','runtime_dependencies','integration_source_evidence']:
        for p,h in source.get(group,{}).items():
            if sha(ROOT/p)!=h:raise SystemExit('Direct source drift: '+p)
print(json.dumps({'frozen_candidate_files_verified':total,'active':False,'linux_kernel_and_links_verified':False,
                  'vault_manifest_sha256':sha(HERE/'frozen-manifest.json'),'transport_manifest_sha256':sha(ROOT/'production_vault_transport_candidate/frozen-manifest.json')}))
