"""Fresh isolated interpreter proof for assembled source only, no service start."""
import json
from pathlib import Path
import sys

release,marketing,expected,mode=sys.argv[1:]
sys.path.insert(0,str(Path(release).resolve()))
import production_workflow_gateway_candidate.factory
import production_workflow_gateway_candidate.worker
import production_workflow_gateway_candidate.catalog as actual_catalog
from production_workflow_gateway_candidate.source_guard import RuntimeSourceGuard,WorkflowSourceError

if mode=='shadow':actual_catalog.__file__=str(Path(release)/'untouched-reference.py')
try:
    result=RuntimeSourceGuard(expected,native_marketing_root=marketing)()
except WorkflowSourceError as error:
    if mode not in {'tamper','shadow'}:
        # Fixture-only diagnostics are code module names, never identities,
        # paths, original headers or service exception payloads.
        doc=json.loads((Path(release)/'production_workflow_gateway_candidate/source-union.json').read_bytes())
        prefixes={name.split('.')[0] for name in [*doc['modules'],*doc['namespaces']]}
        unknown=sorted(name for name in sys.modules if name.split('.')[0] in prefixes and name not in doc['modules'] and name not in doc['namespaces'])
        if unknown:raise RuntimeError('Unreviewed imported code modules: '+','.join(unknown)) from error
        raise
    print(json.dumps({'rejected':True,'code':error.code}))
else:
    if mode!='clean':raise AssertionError('Changed source/import must never be accepted')
    print(json.dumps({'success':True,'actual_imported_source_guard':True,**result}))
