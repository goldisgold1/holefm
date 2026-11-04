"""Original saved Character assertion for app orchestration, never app proof.

The inherited material reader is the exact existing owner/queue/state.element_for
binding. No historical CLI observation is read, captured, refreshed or relabeled.
The explicit new route gate forces a separate current browser review.
"""
from dataclasses import dataclass,replace
import time
from generation_candidate.batch_mcp.validation import digest
from production_reel_workflow_candidate.contracts import require
from production_reel_workflow_candidate.elements import NativeElementBindings
from production_release_integration_candidate.native_routes.projection import NativeVideoProjectionV3,BrowserVideoEvidenceV3
from production_release_integration_candidate.native_routes.bridge import OwnedVideoPlanBridgeV3


@dataclass(frozen=True)
class NativeSavedElementAssertion:
    reference:str
    element_id:str
    element_name:str
    frame_sha256:str
    source_sha256:str
    model:str='kling-video-v3_0'
    trust:str='current_owned_native_saved_registry_assertion'
    provider_receipt_verified:bool=False


class NativeAppElements(NativeElementBindings):
    def __init__(self,projection,*,enabled=False):
        self.owned,self.contexts,self.resolve,self.admission,self.sources=(projection.owned,projection.contexts,
            projection.resolve,projection.admission,projection.sources)
        self.enabled=enabled

    def capture_for_plan(self,*args,**kwargs):
        require(False,'connected_kling_has_no_server_element_capture')

    def current(self,p,record,queue_id,*,require_fresh=False):
        require(type(require_fresh)is bool and callable(self.admission),'shared_native_admission_required')
        with self.admission():
            current=self.owned.current_owned(p,record['native_plan']['id'])
            require(current==record,'native_element_owned_plan_changed')
            material,_,_=self._material(p,current,queue_id)
            return NativeSavedElementAssertion('native_saved_element_'+digest(material),material['element_id'],
                material['element_name'],material['frame_sha256'],material['source_sha256'])


class AppNativeProjection(NativeVideoProjectionV3):
    def project_native_plan(self,p,native_plan_id):
        details=super().project_native_plan(p,native_plan_id)
        for route in details['native_routes']:
            legacy=route.pop('verified_element_reference',None)
            if route['route']['engine']=='kling_mc':
                require(isinstance(legacy,str) and legacy.startswith('native_saved_element_'),
                    'original_native_saved_element_assertion_required')
                route['native_saved_element_assertion_reference']=legacy
                route['element_assertion_trust']='current_owned_native_saved_registry_assertion'
                route['provider_receipt_verified']=False
        details['gates']['route_digest']=digest({'routes':details['native_routes'],
            'native_compiler_source':self.sources.digest,'app_contract':'owned-connected-kling-plan.v1'})
        return details


def bind_native(bundle,*,enabled=False):
    require(type(enabled)is bool,'explicit_connected_kling_native_flag_required')
    if not enabled:return bundle
    old=bundle.reel_projection
    require(isinstance(old,NativeVideoProjectionV3),'actual_v3_native_projection_required')
    require(old.elements is None,'no_parallel_kling_element_transport_required')
    elements=NativeAppElements(old,enabled=True)
    projection=AppNativeProjection(old.owned,old.contexts,old.resolve,old.admission,old.sources,
        pools=old.pools,cost_caps=old.caps,elements=elements,enabled=True)
    evidence=BrowserVideoEvidenceV3(bundle.services.reviews,projection)
    prior=bundle.authority.reels
    bridge=OwnedVideoPlanBridgeV3(prior.owned,evidence,prior.resolver,prior.admission,prior.paid,prior.originals,
        prior.qa,pools=prior.pools,enabled=True)
    bundle.projector.reel_projection=projection
    bundle.authority.reels=bridge
    return replace(bundle,reel_projection=projection,video_facts_evidence=evidence)
