"""Review-time source/evidence freeze, no state/config/provider operation."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
EXTERNAL_FILES=[
    'generation_candidate/contract.json',
    *['generation_candidate/batch_mcp/'+name+'.py' for name in ['assets','contracts','engine','validation','tools']],
    'production_media_candidate/media_pipeline/download.py','production_media_candidate/media_pipeline/policy.py',
    *['production_approval_candidate/'+name+'.py' for name in ['access','contracts','service','store','http_component']],
    'production_access_candidate/access.py','production_access_candidate/test_access.py',
    'production_bootstrap_candidate/browser.py','production_authoring_candidate/review.py','production_authoring_candidate/authoring.py',
    'production_delivery_candidate/delivery.py','production_gateway_candidate/gateway.py',
    'full_shared_patch/connector/hole_mcp/security.py',
    *['production_workflow_gateway_candidate/'+name+'.py' for name in ['inspection','originals','projector','storage','validation']],
    'production_workflow_review_candidate/review.py','production_workflow_upload_candidate/receipts.py',
    'production_plan_authoring_candidate/service.py',
]

def info(path):
    raw=path.read_bytes();return {'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}

def main():
    result=json.loads((HERE/'verification-result.json').read_text(encoding='utf-8'))
    assert result['ok'] and result['actual_paid_calls']==result['real_network_attempts']==result['real_child_process_attempts']==0
    amendments=json.loads((HERE/'verification-amendments.json').read_text(encoding='utf-8'))
    assert amendments['ok'] and amendments['attempts']=={'network':0,'process':0}
    for name,expected in amendments['files'].items():assert info(HERE/name)['sha256']==expected,name
    dependencies={'schema':'reels-native-workflow-dependencies.v1','files':{},
        'peer_status':'observed explicit reviewed source bytes at freeze; peer change requires composition re-verification, never blind live hash refresh',
        'native_runtime_source':'native-source-manifest.json, currently held older desktop four-Marketing-file baseline',
        'activation':False}
    for relative in EXTERNAL_FILES:
        path=ROOT/relative
        assert path.is_file() and not path.is_symlink(),relative
        dependencies['files'][relative]=info(path)
    (HERE/'integration-dependencies.json').write_text(json.dumps(dependencies,indent=2)+'\n',encoding='utf-8',newline='\n')
    files={}
    for path in sorted(HERE.rglob('*')):
        if not path.is_file():continue
        relative=path.relative_to(HERE).as_posix()
        if any(part in {'test_tmp','__pycache__','output','.pytest_cache'} for part in path.relative_to(HERE).parts):continue
        if relative=='frozen-manifest.json':continue
        assert path.suffix in {'.py','.json','.md','.txt'},relative
        files[relative]=info(path)
    manifest={'schema':'reels-native-workflow-freeze.v1','enabled':False,'registered':False,'files':files,
        'verification':{'full_baseline_tests':result['tests'],'final_targeted_amendment_tests':amendments['tests'],
                        'failures':result['failures'],'errors':result['errors'],'skipped':result['skipped'],
                        'scope':'65full baseline then18targeted for reviewed source gate/browser header changes; not summed as83unique tests'},
        'source_only':True,'no_frozen_peer_edits':True,'no_live_or_paid_operations':True,
        'excluded':['test_tmp/**','__pycache__/**','output/**','frozen-manifest.json (self)']}
    frozen=HERE/'frozen-manifest.json'
    frozen.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'members':len(files),'sha256':info(frozen)['sha256'],'contract_sha256':info(HERE/'contract.json')['sha256']}))

if __name__=='__main__':main()
