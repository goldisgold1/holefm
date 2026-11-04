"""Freeze reviewed source/evidence only. No install, source refresh or activation."""
import hashlib
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent;WORK=HERE.parent
sys.path.insert(0,str(WORK/'oauth_discovery_candidate/payload'))
from .sources import WorkflowPins,NAMES

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n',encoding='utf-8')
evidence=json.loads((HERE/'verification-result.json').read_text())
if not evidence['success'] or evidence['errors'] or evidence['failures']:raise SystemExit('Successful verification required')
pins=WorkflowPins(WORK/'production_combined_runtime_candidate/native_payload',{name:'0'*64 for name in NAMES})
reviewed={name:sha(path) for name,path in pins.paths().items()}
save(HERE/'runtime-pins.json',reviewed)
save(HERE/'integration-contract.json',{'schema':'owned-workflow-original-transfer.v1','activation':False,
    'default_flags':{'enabled':False,'credential_reuse_enabled':False},
    'runtime':'WorkflowOriginalRuntime','pins':'WorkflowPins','originals':'WorkflowOriginals(native_wrapper,accepted_output_reader)',
    'internal_entrypoints':{'execute':['original_authorization_header','closed_target'],
        'read_upload_receipt':['original-bound-principal','native_asset_id','sha256'],
        'record_input_provenance':['original-bound-principal','native_asset_id','sha256']},
    'targets':[{'studio_plan_id':'saved Studio ID'},{'native_plan_id':'saved owned native plan ID'},
        {'batch_id':'saved batch ID','job_id':'saved accepted output job ID'}],
    'original_fields':['native_asset_id','sha256','bytes','mime','kind','metadata_revision'],
    'maximum_originals':32,'maximum_original_bytes':512*1024*1024,'maximum_total_bytes':1024*1024*1024,
    'source_baseline':'reviewed prototype native source, not a current host claim',
    'source_union_file_count':len(reviewed),'runtime_pins_sha256':sha(HERE/'runtime-pins.json'),
    'browser_review_manifest_sha256':sha(WORK/'production_workflow_review_candidate/frozen-manifest.json'),
    'native_authoring_frozen_manifest_sha256':sha(WORK/'production_plan_authoring_candidate/file-manifest.json'),
    'required_activation_gates':['review current actually imported host source union','actual Linux shared writer/admission/sandbox integration',
        'existing owner key reuse explicit approval','existing scope/tool allowlist and original-client grants already approved by user','Root catalog/factory/current-main registration'],
    'new_grants_credentials_routes_or_schema':False})
files={path.relative_to(HERE).as_posix():sha(path) for path in sorted(HERE.iterdir()) if path.is_file() and path.name!='file-manifest.json'}
save(HERE/'file-manifest.json',{'schema':'workflow-upload-source-freeze.v1','files':files,'activation':False})
print(json.dumps({'files':len(files),'manifest_sha256':sha(HERE/'file-manifest.json'),'runtime_pins_sha256':sha(HERE/'runtime-pins.json')}))
