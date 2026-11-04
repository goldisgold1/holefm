"""Default-off in-process composition over existing native workflow objects.

No database/schema, grant, listener, daemon, paid provider or direct transport is
created. The returned copied projection and wrappers leave the old bundle intact.
"""
from copy import copy
from dataclasses import dataclass,replace
import time

from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_approval_candidate.store import ApprovalStore
from production_release_integration_candidate.access import RemoteWorkflowAccess
from production_workflow_gateway_candidate.factory import WorkflowBundle
from production_workflow_gateway_candidate.originals import WorkflowOriginals
from production_workflow_gateway_candidate.saved_reads import install_saved_read_policy
from production_workflow_gateway_candidate.browser_http import FullOriginalVideoPreview
from production_workflow_review_candidate.review import (WorkflowApprovalStore,WorkflowAccess,WorkflowReviewSource,
    WorkflowReviewService,WorkflowReviewHTTP,WorkflowOriginalPreviewHTTP,VaultWorkflowOriginals)
from production_workflow_upload_candidate.consent import WorkflowConsent
from production_reel_workflow_candidate.rv_originals import RVWorkflowOriginals
from production_wan_apps_handoff_candidate.bindings import FixedC5PlanFiles
from production_wan_apps_handoff_candidate.planning import OwnedC5AppPlanner
from production_wan_apps_handoff_candidate.source import NativeC5Planning
from production_wan_apps_handoff_candidate.contracts import require
from .originals import NativeOwnedWithOriginals
from .probes import HashBoundInputProbes
from .scope import CurrentC5Inputs,ScopedOwnedC5AppPlanner
from .review import C5InputProjector,CurrentBrowserInputQA,C5InputHTTP
from .catalog import C5InputCatalog


@dataclass(frozen=True)
class NativeInputPorts:
    originals: object
    projection: object
    bindings: FixedC5PlanFiles
    probes: CurrentC5Inputs
    qa: CurrentBrowserInputQA
    reviews: WorkflowReviewService
    consent: WorkflowConsent
    projector: C5InputProjector
    check_sources: object
    source_bundle: WorkflowBundle

    def scoped_planner(self,planner):
        require(isinstance(planner,OwnedC5AppPlanner) and planner.base is self.projection and planner.plans is self.bindings and
            planner.sources is self.probes.sources and planner.inputs.originals is self.originals and
            planner.inputs.probes is self.probes and planner.inputs.qa is self.qa,
            'exact_native_c5_input_ports_planner_required')
        return ScopedOwnedC5AppPlanner(planner,self.probes)

    def wrap_http(self,prior):
        review=WorkflowReviewHTTP(self.reviews,public_origin='https://ai.holeacquisition.com',enabled=True)
        preview=FullOriginalVideoPreview(WorkflowOriginalPreviewHTTP(self.reviews,VaultWorkflowOriginals(self.originals),
            public_origin='https://ai.holeacquisition.com',enabled=True))
        return C5InputHTTP(prior,self.reviews,review,preview,check_sources=self.check_sources,enabled=True)

    def wrap_catalog(self,prior):
        return C5InputCatalog(prior,self.probes,self.reviews,self.projection.owned.access,check_sources=self.check_sources,enabled=True)

    def compose(self,bundle):
        require(bundle.services.access is self.projection.owned.access and bundle.services.engine is self.source_bundle.services.engine and
            bundle.review_store is self.source_bundle.review_store and bundle.reel_projection is self.source_bundle.reel_projection,
            'exact_native_input_bundle_access_required')
        return replace(bundle,reel_projection=self.projection,http=self.wrap_http(bundle.http),catalog=self.wrap_catalog(bundle.catalog))

    def prepare_inputs(self,p,native_plan_id,request_id):
        return self.reviews.prepare(p,'accept_workflow_plan',{'native_plan_id':native_plan_id},request_id)

    def prepare_upload(self,p,native_plan_id,request_id):
        return self.reviews.prepare(p,'authorize_workflow_upload',{'native_plan_id':native_plan_id},request_id)


def build_native_input_ports(bundle,c5_sources,bindings,*,ffprobe_config=None,check_execution_policy=None,
        check_sources,enabled=False,clock=time.time):
    require(type(enabled) is bool,'explicit_native_input_ports_flag_required')
    if not enabled:return None
    require(isinstance(bundle,WorkflowBundle) and isinstance(bundle.services.access,RemoteWorkflowAccess) and
        isinstance(bundle.review_store,ApprovalStore) and bundle.reel_projection is not None and bundle.http is not None and
        isinstance(c5_sources,NativeC5Planning) and callable(check_sources),'existing_private_native_input_bundle_required')
    fixed=bindings if type(bindings) is FixedC5PlanFiles else FixedC5PlanFiles(bindings,enabled=True)
    require(fixed.enabled is True and 1<=len(fixed.bindings)<=3,'fixed_bounded_c5_input_bindings_required')
    originals=bundle.originals
    if type(originals) is RVWorkflowOriginals:originals=originals.other
    require(type(originals) is WorkflowOriginals,'actual_native_workflow_originals_required')
    check_sources();c5_sources.check();bundle.reel_projection.sources.check()
    projection=copy(bundle.reel_projection)
    projection.owned=NativeOwnedWithOriginals(bundle.reel_projection.owned,originals,bundle.services.access,check_sources)
    inspector=HashBoundInputProbes(originals,bundle.services.access,ffprobe_config=ffprobe_config,
        check_execution_policy=check_execution_policy,check_sources=check_sources,enabled=True)
    scope=CurrentC5Inputs(projection,c5_sources,fixed,inspector,check_sources=check_sources,enabled=True)
    projector=C5InputProjector(scope,bundle.projector)
    store=WorkflowApprovalStore(bundle.review_store.database,admission=bundle.review_store.admission)
    access=bundle.services.access
    reviews=install_saved_read_policy(WorkflowReviewService(store,
        WorkflowAccess(GrantBoundSessionAccess(access,ExistingClients(access),access)),
        WorkflowReviewSource(projector,access.principal),native_access=access,enabled=True,clock=clock))
    qa=CurrentBrowserInputQA(scope,reviews)
    return NativeInputPorts(originals,projection,fixed,scope,qa,reviews,WorkflowConsent(reviews,check_sources),projector,check_sources,bundle)
