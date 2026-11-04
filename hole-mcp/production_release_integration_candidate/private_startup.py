"""Concrete config-to-native graph for the existing private owner role.

All schema, source, binary and effective-path prerequisites are checked before
native access. No file, wallet, key, grant, lock, service or listener is created.
"""
from dataclasses import replace
import hashlib
import importlib
import inspect
import json
import os
from pathlib import Path
import sys

from .config import options,runtime_closure
from .clients import WorkflowRPC
from .access import RemoteWorkflowAccess
from .startup import ExistingRolePolicy,PrivateCatalogBase,compose_marketing
from .authorize import build_authorizer
from .public_startup import prepare_sso
from .policy import declared_graph_paths

STORAGE=Path('/var/lib/hole-mcp/production-workflow')
NATIVE=Path('/opt/holeai/app')
DATA=Path('/opt/holeai/data')
HERE=Path(__file__).resolve().parent


def pinned(path,want,maximum=512*1024*1024):
    path=Path(path).absolute()
    if path.resolve()!=path or any(p.is_symlink() for p in [path,*path.parents]) or not path.is_file() or path.stat().st_size>maximum:raise ValueError('reviewed_production_file_changed')
    with path.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=want:raise ValueError('reviewed_production_file_changed')
    return path


def packaged(name):
    # Name is a source constant in this module, never configuration/tool data.
    return json.loads((HERE.parent/name).read_text(encoding='utf-8'))


def authorizer(base,config,*,sso,guard):
    value=options(config)
    if value is None:return base
    sso=prepare_sso(sso,config,check_sources=guard)
    from production_operator_binding_candidate import orchestration
    return orchestration.bind_authorizer(build_authorizer(base,config['auth'],sso,config['grant_store_path'],
        approved_clients=(config['personal_task_runtime']['client_id'],*sorted((config.get('auth',{}).get('client_tool_limits') or {}))),guard=guard,enabled=True),config)


class NativeSources:
    """Actual saved Marketing source with Generate identity remotely verified."""
    def __new__(cls,backend,access):
        from production_context_candidate.context import NativeSources as Base
        class Bound(Base):
            def generate_identity(self,p):return access.sources.generate_identity(p)
        return Bound(backend)


def build(base,backend,config,*,identities,guard,check_actual_role):
    value=options(config)
    if value is None:return base
    runtime_closure(config,value,'personal_date_sync_runtime')
    if sys.platform!='linux':raise ValueError('production_native_role_requires_linux')
    # Config captures desired scope only. Independent live OS observation must
    # still verify current UID, inherited FD and merged unit at each startup.
    policy=value['effective_policy']
    if not isinstance(policy,dict) or set(policy)!={'path','sha256','read_paths','write_paths'}:raise ValueError('closed_effective_production_policy_required')
    reads,writes=declared_graph_paths(policy,value,backend.marketing_root,HERE.parent)
    unit=pinned(policy['path'],policy['sha256'],128000).read_bytes()
    role=ExistingRolePolicy(unit,policy['sha256'],reads,writes,check_actual_role)
    role.verify();guard()
    from .native_compat import binding as native_binding
    native_binding.check(NATIVE)
    binaries=value['binaries']
    if set(binaries)!={'node','node_sha256','ffprobe','ffprobe_sha256','ffmpeg','ffmpeg_sha256'}:raise ValueError('closed_production_binaries_required')
    node=pinned(binaries['node'],binaries['node_sha256'])
    ffprobe=pinned(binaries['ffprobe'],binaries['ffprobe_sha256'])
    from personal_runtime_candidate.leases import code_check
    original_guard=guard
    def guard():
        original_guard()
        # Cache only immutable code verification within one R5 IPC request.
        # Native identity, grants, browser consent and business state stay fresh.
        code_check(('production-native-node',str(node),binaries['node_sha256']),lambda:pinned(node,binaries['node_sha256']))
    from personal_date_sync_release_candidate.clients import PinnedEndpoint
    endpoint=PinnedEndpoint('authorize',gateway_uid=identities['hole_mcp_uid'],gateway_gid=identities['hole_mcp_gid'],self_uid=identities['tos_uid'],
        authorize_uid=identities['hole_mcp_uid'],check_sources=guard)
    access=RemoteWorkflowAccess(WorkflowRPC(endpoint,check_sources=guard),audience=config['auth']['audience'],native_database=DATA/'workspace.sqlite',principals=config['auth']['principals'],enabled=True)
    from production_admission_candidate.native_admission import writer_admission
    admission=writer_admission(backend.marketing_root)
    from production_plan_authoring_candidate.native import NativeQueuePort
    from production_plan_authoring_candidate.journal import OriginJournal
    from production_plan_authoring_candidate.assets import SavedNativeAssets
    from production_plan_authoring_candidate.service import NativePlanService
    from production_context_candidate.context import ProductionContexts
    sources=NativeSources(backend,access)
    port=NativeQueuePort(backend,packaged('production_plan_authoring_candidate/native-source-pins.json'),enabled=True)
    port.check()
    journal=OriginJournal(STORAGE/'native-origins.sqlite',admission=admission)
    asset_source=SavedNativeAssets(DATA/'workspace.sqlite',DATA/'generate/media',NATIVE,
        {name:want for name,want in native_binding.native_pins().items() if name in {'server/generate.ts','server/store.ts'}},enabled=True)
    plans=NativePlanService(access,sources,port,journal,asset_source,admission=admission,enabled=True)
    contexts=ProductionContexts(backend,sources=sources)
    from .native_compat.binding import FixedNativeVaultPort
    from production_vault_transport_candidate.proof import NativeRequestProof
    schemas=packaged('production_vault_transport_candidate/tool-schemas.json')
    vaults={}
    runtime_pins=config['personal_date_sync_runtime']['runtime_pins']
    for subject,profile in config['auth']['principals'].items():
        if (profile.get('tenant'),profile.get('owner'),profile.get('role'),profile.get('task_owner_id')) not in {('main','Vincent','owner','ceo'),('main','Eleanor','member','coo')}:continue
        if not any(name.startswith('generation_vault_') for name in profile.get('allowed_tools',[])):continue
        proof=NativeRequestProof(access,principal=lambda:access._fresh()[0],native_public_user=access.sources.generate_identity,tools=schemas,check_sources=guard)
        vault=FixedNativeVaultPort(node=node,workspace_root=HERE.parent,native_source_root=NATIVE,dependency_root=value['native']['dependency_root'],parser_root=value['native']['parser_root'],
            native_database=DATA/'workspace.sqlite',media_root=DATA/'generate',binding={'tenant':'main','subject':subject,'user_id':subject[5:]},current=proof,check_sources=guard,
            runtime_pins=runtime_pins,with_admission=admission,enabled=True,write_enabled=value['vault_write_enabled'],originals_enabled=value['originals_enabled'],timeout=20,original_timeout=12)
        vault._check();vaults[profile['owner']]=(proof,vault)
    if 'Vincent' not in vaults:raise ValueError('fixed_owner_original_vault_binding_required')
    proof,vault=vaults['Vincent']
    from production_studio_native_context_candidate.context import NativeVaultAssets
    originals=NativeVaultAssets(vault,proof)
    studio_bundle=studio=None
    if value['studio_enabled']:
        from production_workflow_gateway_candidate.studio import StudioSnapshotSource,VerifiedStudioCeilings
        studio_bundle=native_binding.build_context(access=access,plans=plans,vault=vault,proof=proof,node=node,native_root=NATIVE,native_data=DATA,
            draft_database=STORAGE/'studio.sqlite',context_database=STORAGE/'studio-context.sqlite',admission_root=backend.marketing_root,
            compiler_manifest_sha256=hashlib.sha256((HERE.parent/'production_studio_recipe_candidate/source-manifest.json').read_bytes()).hexdigest(),
            admission=admission,capture_enabled=value['catalog_capture_enabled'],credential_reuse_enabled=value['credential_reuse_enabled'])
        # Keep the exact one native originals object required by composition.
        originals=studio_bundle.originals
        studio=StudioSnapshotSource(access,studio_bundle.planner,plans,studio_bundle.sources,originals,
            VerifiedStudioCeilings(STORAGE/'studio-ceilings.json',value['studio_ceiling_sha256']),value['pools'],admission,enabled=True)
    from production_workflow_gateway_candidate.assets import ExistingWorkflowAssets
    from production_workflow_gateway_candidate.authority import WorkflowAuthority
    from .engine import IntegratedWorkflowEngine
    authority=WorkflowAuthority(access,studio,None,None,value['pools'],enabled=True)
    engine=IntegratedWorkflowEngine(STORAGE/'batch.sqlite',ExistingWorkflowAssets(STORAGE/'assets'),authority,value['pools'],enabled=True)
    from production_workflow_gateway_candidate.reconciled_sources import ReconciledReelSources
    from production_workflow_gateway_candidate.factory import RVConfiguration,UploadConfiguration
    from production_workflow_upload_candidate.sources import WorkflowPins
    rv=None;uploads=None
    if value['rv_enabled']:
        ffmpeg=pinned(binaries['ffmpeg'],binaries['ffmpeg_sha256'])
        rv=RVConfiguration(STORAGE/'rv-reviews.sqlite',STORAGE/'rv.sqlite',STORAGE/'local-rv',ffmpeg,binaries['ffmpeg_sha256'],True)
    if value['upload_enabled']:
        pins=WorkflowPins(NATIVE,packaged('production_workflow_upload_candidate/runtime-pins.json'))
        uploads=UploadConfiguration(pins,DATA,STORAGE/'upload.sqlite',Path(backend.marketing_root),tuple(value['transport']['upload_hosts']),True,True)
    # Factories are source-defined and loaded lazily; no client/key is read if
    # its separately reviewed worker/reuse flags remain false.
    from .transport_startup import factories
    reel_source=ReconciledReelSources(backend.marketing_root)
    providers=factories(value,backend,access,guard,reel_source) if value['worker_enabled'] else None
    from production_operator_binding_candidate import orchestration
    return orchestration.bind_private(compose_marketing(base,access=access,engine=engine,native_originals=originals,admission=admission,
        review_database=STORAGE/'reviews.sqlite',inspection_database=STORAGE/'inspections.sqlite',source_guard=guard,
        public_origin='https://ai.holeacquisition.com',ffprobe_binary=ffprobe,ffprobe_sha256=binaries['ffprobe_sha256'],role_policy=role,
        studio_bundle=studio_bundle,native_plans=plans,contexts=contexts,reel_sources=reel_source,reel_cost_caps=value['reel_cost_caps'],
        uploads=uploads,rv=rv,vaults=vaults,provider_factories=providers,enabled=True,worker_enabled=value['worker_enabled'],native_routes_v3=value['native_routes_v3'],
        receipt_reconciliation=value['receipt_reconciliation'],approved_tools=value['approved_tools']),config,marketing_root=backend.marketing_root,guard=guard,role_policy=role,
        ffprobe=ffprobe,ffprobe_sha256=binaries['ffprobe_sha256'],pinned=pinned)
