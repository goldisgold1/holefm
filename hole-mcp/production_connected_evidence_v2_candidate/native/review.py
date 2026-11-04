"""C5 input-only projection on two existing native SSO review purposes.

The immutable journal, original grant/session/client, CSRF, browser decision and
original preview remain the actual existing implementations. A probe decides
technical facts only and cannot create a human acceptance or upload decision.
"""
from contextlib import contextmanager
from copy import deepcopy
import json

from production_approval_candidate.http_component import Request, response
from production_workflow_review_candidate.review import validate_target, PATH
from production_workflow_gateway_candidate.projector import WorkflowProjector
from production_workflow_gateway_candidate.http import REVIEW
from production_wan_apps_handoff_candidate.contracts import require, digest
from .scope import SCHEMA

PURPOSES = frozenset({'accept_workflow_plan','authorize_workflow_upload'})


class C5InputProjector:
    def __init__(self,scope,prior):self.scope,self.prior=scope,prior

    @contextmanager
    def guard(self,p,purpose,target,*,phase):
        validate_target(purpose,target)
        require(phase in {'prepare','review','decision','current'},'closed_c5_input_review_phase_required')
        if not (purpose in PURPOSES and set(target)=={'native_plan_id'} and target['native_plan_id'] in self.scope.plan_ids):
            require(self.prior is not None,'existing_non_c5_workflow_projector_missing')
            with self.prior.guard(p,purpose,target,phase=phase) as value:yield value
            return
        with self.scope.bind(p,target['native_plan_id']) as current:
            details=deepcopy(current.details);refs=deepcopy(list(current.originals));task=deepcopy(current.record['task'])
            if purpose=='authorize_workflow_upload':
                # The full source is read/preview lineage, not an app input.
                # Transfer consent covers only actual compiled references.
                refs=[v for v in refs if v['native_asset_id'] in current.probes]
            native={'id':current.native_plan_id,'digest':current.record['native_plan_digest']}
            value=WorkflowProjector._package(p,purpose,target,details,refs,task,native)
            value['view']['ordered_subset']=deepcopy(details['parents'])
            value['view']['costs']={'paid_approval':False,'generation_estimate_not_requested':True,'no_app_invocation':True}
            value['view']['caps']={'purpose_only':purpose,'no_provider_dispatch':True,'original_count':len(refs),
                'source_linked_children':sum(len(v['children']) for v in details['parents'])}
            value['view']['instruction']=('Accept only these exact owned C5 source/image/muted-motion inputs and creative instructions. '
                'Technical checks do not decide creative suitability. Upload, spending, output QA and publication remain separate.'
                if purpose=='accept_workflow_plan' else
                'Authorize transfer of only these exact owned originals to the connected WaveSpeed app. '
                'This decision does not accept creative inputs, approve generation spending or dispatch any app call.')
            value['source']={'schema':SCHEMA,'source_digest':digest({'base':value['source'],'binding':current.binding}),
                'request_binding':current.binding}
            yield value


class CurrentBrowserInputQA:
    def __init__(self,scope,reviews):self.scope,self.reviews=scope,reviews

    def current(self,p,original):
        current=self.scope._scope.get()
        require(current is not None,'original_request_native_c5_plan_scope_required')
        self.scope.current(p,original)
        proof=self.reviews.require_current(p,'accept_workflow_plan',{'native_plan_id':current.native_plan_id})
        proposal=proof['proposal']
        require(proposal['details']==current.details and proposal['originals']==list(current.originals) and
            digest(proposal)==proof['proposal_digest'] and original in proposal['originals'],
            'exact_current_c5_browser_input_acceptance_required')
        # ACCEPT_INPUT is this adapter's name for the exact creative browser
        # decision; it is not a native output-QA verdict.
        return {'sha256':original['sha256'],'metadata_revision':original['metadata_revision'],'decision':'ACCEPT_INPUT',
            'reference':proof['reference'],'evidence':{'source':'current_native_sso_accept_workflow_plan',
                'proposal_digest':proof['proposal_digest'],'native_plan_snapshot_digest':current.record['native_plan_digest']}}


class C5InputHTTP:
    def __init__(self,prior,reviews,review_http,preview,*,check_sources,enabled=False):
        self.base,self.reviews,self.review,self.preview=prior,reviews,review_http,preview
        self.guard,self.enabled=check_sources,enabled

    def handle(self,request):
        if self.enabled is not True:return self.base.handle(request)
        if not isinstance(request,Request):return response(400,'Invalid request')
        if len(request.path)>512 or '?' in request.path or '#' in request.path:return response(404,'Not found')
        try:
            self.guard();found=REVIEW.fullmatch(request.path);preview=PATH.fullmatch(request.path)
            if found is None and preview is None:return self.base.handle(request)
            rid=found[1] if found else preview[1]
            with self.reviews.store.read() as db:
                row=db.execute('SELECT purpose,source_json FROM pending WHERE id=?',(rid,)).fetchone()
            if row is None:return self.base.handle(request)
            if json.loads(row['source_json']).get('schema')!=SCHEMA:return self.base.handle(request)
            if row['purpose'] not in PURPOSES:return response(503,'Review unavailable')
            return (self.review if found else self.preview).handle(request)
        except Exception as error:return response(getattr(error,'status',503),'Review unavailable')
