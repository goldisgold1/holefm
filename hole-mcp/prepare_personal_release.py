"""Prepare the four-tool PERSONAL overlay and rollback basis, locally only."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parent
TOOLS=('marketing_task_link_context','marketing_task_add_to_self','self_linked_task_context','self_linked_task_plan')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(name):return json.loads((ROOT/name).read_text(encoding='utf-8'))
def main():
    task=read('task_bridge_candidate/source-manifest.json');transport=read('task_bridge_transport_candidate/source-manifest.json')
    root_runtime={'__init__.py','access.py','contracts.py','marketing_source.py','node_port.py','node_stdio.mjs','service.py'}
    selected={p:h for p,h in task['runtime_files'].items() if p.startswith('task_bridge_candidate/self/') or Path(p).name in root_runtime}
    selected.update(transport['runtime_files']);selected.update(task['native_definition_pins'])
    physical={name:ROOT/name for name in selected}
    runtime=read('personal_runtime_candidate/file-manifest.json')
    binding=read('personal_release_binding_candidate/file-manifest.json')
    overlay=read('personal_release_binding_candidate/source-overlay.json')
    for folder,manifest in [('personal_runtime_candidate',runtime),('personal_release_binding_candidate',binding)]:
        for name,expected in manifest.items():
            full=folder+'/'+name;selected[full]=expected;physical[full]=ROOT/full
        for name in ('file-manifest.json','verification-result.json','verification-results.json'):
            full=folder+'/'+name
            if (ROOT/full).is_file():selected[full]=sha((ROOT/full).read_bytes());physical[full]=ROOT/full
    # Runtime pins must point to the ACTUALLY imported release-root package.
    # Reference copies cannot authorize a changed executable module.
    current=ROOT/'oauth_discovery_candidate/payload/hole_mcp'
    mapped=overlay['source_install_mapping']
    reverse={target:source for source,target in mapped.items()}
    for name,expected in read('personal_release_binding_candidate/reviewed-runtime-pins.json').items():
        path=(ROOT/reverse[name] if name in reverse else current/name[len('hole_mcp/'):] if name.startswith('hole_mcp/') else ROOT/name)
        selected[name]=expected;physical[name]=path
    extra=('task_bridge_candidate/README.md','task_bridge_candidate/tools.json','task_bridge_candidate/runtime-code-pins.json',
        'task_bridge_candidate/source-manifest.json','task_bridge_candidate/verification-result.json','task_bridge_candidate/latency-result.json',
        'task_bridge_candidate/self/native-source-pins.json','task_bridge_candidate/self/verification-results.json',
        'task_bridge_transport_candidate/README.md','task_bridge_transport_candidate/DEPLOYMENT.md','task_bridge_transport_candidate/overlap-audit.json',
        'task_bridge_transport_candidate/overlay-source-manifest.json','task_bridge_transport_candidate/source-manifest.json',
        'task_bridge_transport_candidate/verification-results.json','task_bridge_transport_candidate/personal-registry-readonly.patch',
        'PARITY-DEPLOY-RUNBOOK.md','prepare_personal_release.py','assemble_personal_release.py','test_personal_assembly.py',
        'verify_personal_release_archive.py')
    for name in extra:
        path=ROOT/name
        if path.is_file():selected[name]=sha(path.read_bytes());physical[name]=path
    files={}
    for name,expected in sorted(selected.items()):
        path=physical[name]
        if (Path(name).is_absolute() or '..' in Path(name).parts or not path.is_file() or
            any(p.is_symlink() for p in [path,*path.parents])):raise RuntimeError('Rejected personal source path: '+name)
        raw=path.read_bytes()
        if sha(raw)!=expected:raise RuntimeError('Personal source changed since verification: '+name)
        files[name]={'sha256':expected,'bytes':len(raw)}
    current_names=('__main__.py','http_server.py','scope_discovery.py','v8_discovery_ceiling.json','oauth_discovery_sources.json','write_worker.py','write_transport.py')
    baseline={name:sha((current/name).read_bytes()) for name in current_names}
    baseline_package={p.relative_to(current.parent).as_posix():sha(p.read_bytes()) for p in current.parent.rglob('*')
        if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py','.mjs','.json','.txt'}}
    plan={'schema':'personal-task-minimal-release-overlay.v1','built_at':datetime.now(timezone.utc).isoformat(),
        'baseline_release':'20261017-v8-oauth-discovery-r1','baseline_source_basis':'Last verified release source snapshot; actual host drift must be checked before composition',
        'baseline_files':baseline,'baseline_package_files':baseline_package,'source_install_mapping':mapped,
        'actual_imported_package_bound':True,'actual_runtime_pins_file':'personal_release_binding_candidate/reviewed-runtime-pins.json',
        'tools':list(TOOLS),'existing_required_scopes':['marketing.read','self.read','self.tasks.write'],
        'new_oauth_scopes':[],'company_activation':False,'production_or_chat_activation':False,
        'new_service_account_credential_acl_network_or_registry_write':False,'default_enabled':False,
        'permission_review':'Match exact four-tool existing-profile expansion and ordinary release composition to user03:06 approval; no other grant expansion',
        'entrypoint_composition':[
            'Install the bound main and its paired discovery manifest exactly; preserve actual loaded-package pin guard',
            'After existing build_discovery, compose only the four-tool personal outer gateway catalog',
            'Existing authorize/self build_worker and inherited descriptor launcher retain additive dispatch wrappers',
            'Route exact four task names to Self before legacy marketing_* prefix router',
            'Existing private worker commands use personal_release_binding_candidate.worker for both authorize and self',
            'Use actual release-path reviewed-runtime-pins; preserve v8 ceiling/HTTP/auth policies'],
        'preactivation_checks':['Current host source/config/UID/descriptor parity','Actual Linux kernel/sandbox/RO registry WAL verification',
            'Existing v8 OAuth plus personal full-pipe regression tests','No unrelated source/tenant/native service change'],
        'rollback':{'code':'Restore exact prior connector/private-worker release and configuration retained by operator before activation',
            'baseline_evidence':'production_validation/oauth-discovery-apply.json','restore_business_records_or_grants':False,
            'native_app_restart_required':False,'new_network_rule_to_remove':False},
        'activation_performed':False,'linux_verified':False,'current_host_preflight_performed':False,'files':files}
    target=ROOT/'output/mcp-personal-release-20261017';target.mkdir(parents=True,exist_ok=True)
    archive=target/('personal-task-overlay-'+datetime.now(timezone.utc).strftime('%H%M%S')+'.zip')
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as stream:
        for name,row in files.items():
            raw=physical[name].read_bytes()
            if sha(raw)!=row['sha256']:raise RuntimeError('Source changed during personal packing')
            stream.writestr(name,raw)
        stream.writestr('PERSONAL-RELEASE-PLAN.json',json.dumps(plan,indent=2).encode())
    with zipfile.ZipFile(archive) as stream:
        if stream.testzip() is not None or set(stream.namelist())!=set(files)|{'PERSONAL-RELEASE-PLAN.json'}:raise RuntimeError('Personal archive verification failed')
        for name,row in files.items():
            if sha(stream.read(name))!=row['sha256']:raise RuntimeError('Personal archive source hash mismatch')
    receipt={'archive':archive.relative_to(ROOT).as_posix(),'sha256':sha(archive.read_bytes()),'files':len(files),'bytes':archive.stat().st_size,
        'zip_crc_and_source_hashes_verified':True,'personal_tools':list(TOOLS),'new_scopes':[],
        'linux_verified':False,'current_host_preflight':False,'uploaded':False,'activated':False,'roll_back_grants_or_business_data':False}
    (target/'latest.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt))
if __name__=='__main__':main()
