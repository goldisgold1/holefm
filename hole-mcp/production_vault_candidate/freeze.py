"""Freeze only the two isolated Vault candidates after passing offline fixtures."""
from pathlib import Path
import datetime,hashlib,json,re
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
TRANSPORT=ROOT/'production_vault_transport_candidate'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
rel=lambda p:str(p.relative_to(ROOT)).replace('\\','/')
node=(HERE/'test-output.txt').read_text(encoding='utf-8-sig')
python=(TRANSPORT/'test-output.txt').read_text(encoding='utf-8-sig')
for key,count in [('tests',22),('pass',20),('fail',0),('skipped',2)]:
    if not re.search(r'^[^\r\n]*\b'+key+' '+str(count)+r'\s*$',node,re.M):raise SystemExit('Require final native 22/20/0/2 Windows result: '+key)
match=re.search(r'Ran 17 tests in ([\d.]+)s',python)
if not match or not re.search(r'^OK \(skipped=1\)',python,re.M):raise SystemExit('Require final 17-case transport result with only actual Linux death skip')
contract=json.loads((HERE/'tool-contract.json').read_text())
if len(contract['tools'])!=23 or len(contract['native_handler_sha256'])!=17:raise SystemExit('Closed contract not current')
snapshot={f'_inspect/holeai/{p}':h for p,h in contract['native_source_pins'].items()}
parity=json.loads((HERE/'desktop-parity.json').read_text())
snapshot.update({f'_inspect/holeai/{p}':v['snapshot_sha256']for p,v in parity['sources'].items()})
peer=[ROOT/'creator_native_authority_candidate'/p for p in ['resolver.mjs','common.mjs','self_saved.mjs']]+[ROOT/'creator_profile_candidate/policy.mjs']
runtime=[HERE/p for p in ['contracts.mjs','native.mjs','common.mjs','vault.mjs','originals.mjs','authority.mjs']]
all_runtime={rel(p):sha(p)for p in runtime}
manifest={'schema':'native-vault-source.v1','activation':False,'runtime_files':all_runtime,'native_source_files':snapshot,'authorizer_only_dependencies':{rel(p):sha(p)for p in peer},
          'runtime_deps':'Existing Node24 + Zod + TypeScript with AST API; no installs. Default fixture parser is installed Self TypeScript5.9.',
          'desktop_parity_observed_at':parity['observed_at_utc'],'vps_parity_verified':False,'tool_contract_sha256':sha(HERE/'tool-contract.json')}
for p,h in snapshot.items():
    if sha(ROOT/p)!=h:raise SystemExit('Pinned source drift: '+p)
(HERE/'source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
receipt={'schema':'native-vault-verification.v1','verified_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'discovered':22,'passed':20,'skipped_linux_links':2,'failures':0,
         'duration_ms':float(re.search(r'^[^\r\n]*\bduration_ms ([\d.]+)',node,re.M).group(1)),'two_real_sqlite_writer_processes':True,'signed_owner_and_coo':True,
         'desktop_equal_source_files':len(parity['sources']),'native_coverage_entries':len(json.loads((HERE/'coverage.json').read_text())['native_routes_and_helpers']),
         'source_manifest_sha256':sha(HERE/'source-manifest.json'),'test_output_sha256':sha(HERE/'test-output.txt'),'live_actions':0,'network_or_provider_calls':0,'grant_changes':0}
(HERE/'verification-results.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
def freeze(directory,schema):
    own=[p for p in directory.rglob('*')if p.is_file()and '_test_tmp'not in p.parts and '__pycache__'not in p.parts and p.name not in {'frozen-manifest.json','targeted-output.txt'}]
    value={'schema':schema,'files':{str(p.relative_to(directory)).replace('\\','/'):sha(p)for p in sorted(own)}}
    (directory/'frozen-manifest.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    return {'files':len(own),'manifest_sha256':sha(directory/'frozen-manifest.json')}
vault=freeze(HERE,'native-vault-frozen.v1')
transport_runtime=[TRANSPORT/p for p in ['port.py','proof.py','node_stdio.mjs','child_exec.py','tool-schemas.json']]
external=[ROOT/p for p in ['production_workflow_gateway_candidate/access.py','production_access_candidate/access.py','production_approval_candidate/contracts.py','full_shared_patch/connector/hole_mcp/security.py','full_shared_patch/connector/hole_mcp/oauth.py']]
tm={'schema':'native-vault-transport-source.v1','activation':False,'runtime_files':{rel(p):sha(p)for p in transport_runtime},
    'runtime_dependencies':{**all_runtime,**snapshot},'integration_source_evidence':{rel(p):sha(p)for p in external},
    'linux_guard_template':{'source':'production_runtime_candidate/child_exec.py','sha256':sha(ROOT/'production_runtime_candidate/child_exec.py'),'derivative':'production_vault_transport_candidate/child_exec.py'},
    'frozen_vault_manifest_sha256':vault['manifest_sha256'],'guard_policy':'Pin exact used runtime/native files; external callback source must be included in Root integration guard. No manifest container is live authority.'}
(TRANSPORT/'source-manifest.json').write_text(json.dumps(tm,indent=2)+'\n',encoding='utf-8')
tr={'schema':'native-vault-transport-verification.v1','verified_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'discovered':17,'passed':16,'skipped_linux_death':1,'failures':0,'duration_seconds':float(match.group(1)),
    'signed_workflow_access_to_native_node':True,'original_transport_sha_verified':True,'bearer_in_child':False,'kernel_parent_death_executed':False,
    'source_manifest_sha256':sha(TRANSPORT/'source-manifest.json'),'test_output_sha256':sha(TRANSPORT/'test-output.txt'),'live_actions':0,'network_or_provider_calls':0,'grant_changes':0}
(TRANSPORT/'verification-results.json').write_text(json.dumps(tr,indent=2)+'\n',encoding='utf-8')
transport=freeze(TRANSPORT,'native-vault-transport-frozen.v1')
print(json.dumps({'vault':vault,'transport':transport,'native_passed':20,'transport_passed':16,'linux_skipped':3}))
