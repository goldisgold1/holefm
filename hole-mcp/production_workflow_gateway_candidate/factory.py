"""Private owner-worker composition over existing native service instances.

No constructor creates a database/schema, wallet, directory, listener, grant,
provider session or service. The thin public gateway must retain its private
RPC role separation: do not import this privileged composition into that role.
All optional transmission/render flags stay false unless separately configured.
"""
from dataclasses import dataclass
from pathlib import Path

from generation_candidate.batch_mcp.engine import BatchError
from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_approval_candidate.service import NativeHumanBridge
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_bootstrap_candidate.browser import GrantReviewService
from production_plan_authoring_candidate.service import NativePlanService
from production_studio_native_context_candidate.factory import StudioContextBundle
from production_workflow_review_candidate.review import (
    WorkflowApprovalStore,WorkflowAccess,WorkflowReviewSource,WorkflowReviewService,
    WorkflowReviewHTTP,WorkflowOriginalPreviewHTTP,VaultWorkflowOriginals,VideoReviewAdapter)
from production_workflow_upload_candidate.runtime import WorkflowOriginalRuntime
from production_workflow_upload_candidate.originals import WorkflowOriginals as UploadOriginals
from production_workflow_upload_candidate.sources import WorkflowPins
from production_reel_workflow_candidate.projection import NativeVideoProjection,BrowserVideoEvidence
from production_reel_workflow_candidate.native_bridge import OwnedVideoPlanBridge
from production_reel_workflow_candidate.qa import VideoQABridge
from production_reel_workflow_candidate.local_rv import RVStore,LocalRVWorker,FixedFFmpeg
from production_reel_workflow_candidate.rv_review import RVDraftStore,RVDrafts,RVAccess,RVReviewSource,RVReviewService,RVReviewHTTP,RVPlanSource
from production_reel_workflow_candidate.rv_originals import RVOriginals,RVWorkflowOriginals,RVReviewPreviewHTTP
from production_reel_workflow_candidate.rv_pack import RVPackExports
from production_reel_workflow_candidate.tools import RVRegistration
from .access import WorkflowBrowserAccess
from .assets import ExistingWorkflowAssets
from .authority import WorkflowAuthority
from .browser_http import FullOriginalVideoPreview
from .catalog import WorkflowCatalog,WorkflowServices
from .engine import WorkflowEngine
from .http import WorkflowHTTP
from .inspection import InspectionDrafts,MediaProbe
from .originals import WorkflowOriginals,LedgerOriginals,AcceptedOutputOriginals
from .projector import WorkflowProjector,WorkflowReports
from .reconciled_sources import ReconciledReelSources
from .saved_reads import install_saved_read_policy
from .storage import existing_file
from .rv_storage import ExistingRVStore
from .studio import StudioSnapshotSource,WorkflowPaidSource,PaidReceiptAuthority


@dataclass(frozen=True)
class UploadConfiguration:
    pins: WorkflowPins
    native_data: Path
    upload_journal: Path
    native_admission_root: Path
    operator_upload_hosts: tuple[str,...]
    credential_reuse_enabled: bool=False
    enabled: bool=False


@dataclass(frozen=True)
class RVConfiguration:
    review_database: Path
    run_database: Path
    storage_root: Path
    ffmpeg_binary: Path
    ffmpeg_sha256: str
    enabled: bool=False


@dataclass(frozen=True)
class WorkflowBundle:
    catalog: WorkflowCatalog
    http: WorkflowHTTP
    services: WorkflowServices
    authority: WorkflowAuthority
    originals: object
    outputs: LedgerOriginals
    accepted: AcceptedOutputOriginals
    projector: WorkflowProjector
    review_store: WorkflowApprovalStore
    upload_receipts: object
    reel_projection: object
    video_facts_evidence: object
    native_video_qa: object


def compose_workflow(base,*,access,engine,native_originals,admission,review_database,inspection_database,
                     source_guard,public_origin,ffprobe_binary,ffprobe_sha256,studio_bundle=None,
                     native_plans=None,contexts=None,reel_sources=None,reel_cost_caps=None,elements=None,
                     uploads=None,rv=None,vaults=None,enabled=False):
    """Assemble current components; callers cannot pass these through an MCP tool.

    The caller owns the preexisting source-bound NativePlanService, actual native
    Studio context and fixed native Vault ports. This function creates only Python
    objects and closes review/paid/original/QA cycles around ONE existing ledger.
    Provider workers remain separate and require their own existing-account setup.
    """
    if type(enabled)is not bool:raise ValueError('explicit_workflow_composition_flag_required')
    if not enabled:return None
    # Validate proposed HTTPS syntax before any shared Python object is bound.
    ReviewHTTPComponent(None,public_origin=public_origin)
    if (not isinstance(access,WorkflowBrowserAccess) or not isinstance(engine,WorkflowEngine) or
            not isinstance(engine.authority,WorkflowAuthority) or engine.authority.access is not access or
            not isinstance(engine.assets,ExistingWorkflowAssets) or not callable(admission) or not callable(source_guard)):
        raise ValueError('actual_private_workflow_services_required')
    authority=engine.authority
    if authority.paid is not None or authority.qa is not None or authority.originals is not None:
        raise ValueError('workflow_authority_already_composed')
    if native_plans is not None and (not isinstance(native_plans,NativePlanService) or native_plans.access is not access or native_plans.admission is not admission):
        raise ValueError('exact_native_plan_access_and_admission_required')
    studio=authority.studio
    if studio is not None:
        if (not isinstance(studio,StudioSnapshotSource) or studio.access is not access or studio.admission is not admission or
                not isinstance(studio_bundle,StudioContextBundle) or studio_bundle.planner is not studio.planner or
                studio_bundle.sources is not studio.native_sources or studio_bundle.originals is not native_originals):
            raise ValueError('exact_native_studio_bundle_required')
        if native_plans is not None and studio.plans is not native_plans:raise ValueError('shared_native_plan_service_required')
    elif studio_bundle is not None:raise ValueError('studio_source_missing')
    if not callable(getattr(native_originals,'open_original',None)) or not callable(getattr(native_originals,'asset',None)):
        raise ValueError('owned_native_original_reader_required')
    if authority.reels is not None:raise ValueError('reel_source_must_be_composed_with_browser_evidence')
    projection=None
    if reel_sources is not None:
        from production_context_candidate.context import ProductionContexts
        if (not isinstance(reel_sources,ReconciledReelSources) or native_plans is None or
                not isinstance(contexts,ProductionContexts) or
                Path(native_plans.port.root).resolve()!=reel_sources.root.resolve()):
            raise ValueError('reviewed_reconciled_native_reel_factories_required')
        projection=NativeVideoProjection(native_plans,contexts,access.resolve,admission,reel_sources,
            pools=engine.pools,cost_caps=reel_cost_caps or {},elements=elements,enabled=True)
    elif contexts is not None or reel_cost_caps is not None or elements is not None:
        raise ValueError('native_reel_source_required')
    if studio is None and projection is None:raise ValueError('one_native_workflow_source_required')
    for option,kind in ((uploads,UploadConfiguration),(rv,RVConfiguration)):
        if option is not None and (not isinstance(option,kind) or type(option.enabled)is not bool):
            raise ValueError('closed_optional_workflow_configuration_required')
    if uploads is not None and type(uploads.credential_reuse_enabled)is not bool:raise ValueError('explicit_upload_key_reuse_flag_required')
    if rv is not None and rv.enabled and projection is None:raise ValueError('native_reel_source_required_for_rv')
    if vaults is not None:
        from production_vault_transport_candidate.port import FixedNativeVaultPort
        from production_vault_transport_candidate.proof import NativeRequestProof
        from .native_identity import NativeGenerateIdentity
        if not isinstance(access.sources,NativeGenerateIdentity) or access.sources.sso is not access.sso:
            raise ValueError('native_vault_identity_without_production_scope_required')
        if not isinstance(vaults,dict) or not set(vaults)<={'Vincent','Eleanor'}:raise ValueError('fixed_vault_profiles_required')
        for owner,pair in vaults.items():
            if not isinstance(pair,tuple) or len(pair)!=2:raise ValueError('fixed_vault_pair_required')
            proof,port=pair
            if (not isinstance(proof,NativeRequestProof) or proof.access is not access or not isinstance(port,FixedNativeVaultPort)
                    or port.current is not proof or port.admission is not admission or port.fixture_windows
                    or port.config['binding']['tenant']!='main'):
                raise ValueError('actual_original_bound_fixed_vault_required')
            profile=access.config.get('principals',{}).get(port.config['binding']['subject'],{})
            if profile.get('owner')!=owner:raise ValueError('fixed_vault_owner_mismatch')
    source_guard()
    existing_file(review_database);existing_file(inspection_database)
    outputs=LedgerOriginals(engine,access.resolve,enabled=True)
    originals=WorkflowOriginals(native_originals,outputs)
    accepted=AcceptedOutputOriginals(outputs)
    probe=MediaProbe(engine,ffprobe_binary=ffprobe_binary,ffprobe_sha256=ffprobe_sha256,enabled=True)
    inspections=InspectionDrafts(inspection_database,engine,access,originals,probe,admission,enabled=True)
    # Opening the existing schema is a read; creation/migration is never implicit.
    with inspections.read():pass
    projector=WorkflowProjector(access,studio,native_plans,projection,originals,accepted,inspections,engine,admission,enabled=True)
    store=WorkflowApprovalStore(review_database,admission=admission)
    session=GrantBoundSessionAccess(access,ExistingClients(access),access)
    reviews=install_saved_read_policy(WorkflowReviewService(store,WorkflowAccess(session),
        WorkflowReviewSource(projector,access.principal),native_access=access,enabled=True))
    paid=install_saved_read_policy(GrantReviewService(store,session,WorkflowPaidSource(authority,engine,access),native_access=access,enabled=True))
    paid_bridge=PaidReceiptAuthority(authority,paid,NativeHumanBridge(paid,enabled=True))
    evidence=BrowserVideoEvidence(reviews,projection) if projection is not None else None
    reels=(OwnedVideoPlanBridge(native_plans,evidence,access.resolve,admission,paid_bridge,originals,None,
        pools=engine.pools,enabled=True) if projection is not None else None)
    video_qa=VideoQABridge(engine,reel_sources,VideoReviewAdapter(reviews),enabled=True) if projection is not None else None
    reports=WorkflowReports(engine,reviews,video_qa)
    uploads_runtime=None
    if uploads is not None and uploads.enabled:
        if not isinstance(uploads.pins,WorkflowPins) or not uploads.credential_reuse_enabled:
            raise ValueError('reviewed_upload_runtime_and_key_reuse_required')
        if studio_bundle is not None:
            context_pins=studio_bundle.port.pins
            if Path(context_pins.native_root).resolve()!=Path(uploads.pins.native_root).resolve():raise ValueError('shared_native_source_root_required')
            for leaf in ('store.ts','keys.ts','wavespeed.ts'):
                if context_pins.expected['server/'+leaf]!=uploads.pins.expected['native/server/'+leaf]:
                    raise ValueError('shared_native_executable_bytes_required')
        if native_plans is not None and Path(native_plans.port.root).resolve()!=Path(uploads.native_admission_root).resolve():
            raise ValueError('shared_native_admission_root_required')
        uploads_runtime=WorkflowOriginalRuntime(access,reviews,uploads.pins,
            UploadOriginals(VaultWorkflowOriginals(native_originals),accepted),native_data=uploads.native_data,
            upload_journal=uploads.upload_journal,native_admission_root=uploads.native_admission_root,
            operator_upload_hosts=uploads.operator_upload_hosts,admission=admission,
            enabled=True,credential_reuse_enabled=True)
        uploads_runtime._ready()
    rv_tools=rv_http=rv_preview=None
    if rv is not None and rv.enabled:
        if Path(rv.review_database).resolve()==Path(review_database).resolve():raise ValueError('separate_rv_review_store_required')
        rv_store=RVDraftStore(rv.review_database,admission=admission)
        drafts=RVDrafts(rv_store,engine,RVAccess(session),video_qa.reviews,outputs,reel_sources,enabled=True)
        rv_reviews=RVReviewService(rv_store,RVAccess(session),RVReviewSource(drafts,access),native_access=access,enabled=True)
        rv_plans=RVPlanSource(rv_reviews)
        worker=LocalRVWorker(engine,reel_sources,rv_plans,ExistingRVStore(rv.run_database,rv.storage_root,admission=admission),
            FixedFFmpeg(rv.ffmpeg_binary,binary_sha256=rv.ffmpeg_sha256,enabled=True),enabled=True)
        rv_originals=RVOriginals(worker,enabled=True)
        exports=RVPackExports(worker,drafts,rv_originals,probe,enabled=True)
        originals=RVWorkflowOriginals(originals,rv_originals)
        projector.originals=originals;projector.rv_exports=exports;inspections.originals=originals
        rv_tools=RVRegistration(drafts,rv_reviews,rv_plans,worker,exports,enabled=True)
        rv_http=RVReviewHTTP(rv_reviews,public_origin=public_origin,enabled=True)
        rv_preview=RVReviewPreviewHTTP(rv_reviews,outputs,public_origin=public_origin,enabled=True)
    services=WorkflowServices(access,engine,native_plans,studio_bundle,reviews,paid,uploads_runtime,inspections,rv_tools,vaults)
    catalog=WorkflowCatalog(base,services,check_sources=source_guard,enabled=True)
    preview=FullOriginalVideoPreview(WorkflowOriginalPreviewHTTP(reviews,VaultWorkflowOriginals(originals),public_origin=public_origin,enabled=True))
    http=WorkflowHTTP(WorkflowReviewHTTP(reviews,public_origin=public_origin,enabled=True),
        ReviewHTTPComponent(paid,public_origin=public_origin,enabled=True),preview,rv_http,rv_preview,
        check_sources=source_guard,enabled=True)
    # Only after all constructors/preconditions pass do we close authority links.
    source_guard()
    authority.originals=originals;authority.paid=paid_bridge;authority.qa=reports;authority.reels=reels
    if studio is not None:studio.reviews=reviews
    if reels is not None:reels.qa=reports
    return WorkflowBundle(catalog,http,services,authority,originals,outputs,accepted,projector,store,
        None if uploads_runtime is None else uploads_runtime.receipts,projection,evidence,video_qa)
