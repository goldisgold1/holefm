"""Current native C5 input-only scope, without app events or paid approval.

The scope is local to one original request. It never adopts a file as an owned
asset: every source/image/motion row must already be in the actual native plan
and in the current Vault original authority. All public details omit paths.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
import time

from production_wan_apps_handoff_candidate.contracts import require, digest
from production_wan_apps_handoff_candidate.planning import OwnedC5AppPlanner
from .originals import FIELDS

SCHEMA = 'owned-c5-input-review.v2'
ROLES = ('face_identity','body_proportions','accepted_appearance','source_motion')


@dataclass(frozen=True)
class InputScope:
    native_plan_id: str
    binding: str
    record: dict
    details: dict
    originals: tuple
    probes: dict
    domain_digest: str
    started: float


class CurrentC5Inputs:
    def __init__(self, projection, sources, bindings, probes, *, check_sources, enabled=False):
        self.base,self.sources,self.bindings,self.inspector = projection,sources,bindings,probes
        self.guard,self.enabled = check_sources,enabled
        self._scope = ContextVar('native_c5_input_scope_'+str(id(self)),default=None)
        self.plan_ids = frozenset(v.native_plan_id for v in bindings.bindings)

    def owns(self, p, plan_id):
        return any((v.tenant,v.subject,v.native_plan_id)==(p.tenant,p.subject,plan_id) for v in self.bindings.bindings)

    def _current(self,p,plan_id):
        require(self.enabled is True,'native_c5_input_adapter_disabled')
        self.guard();self.sources.check();self.base.sources.check()
        binding=self.base.owned.owner(p)
        record=self.base.owned.current_owned(p,plan_id)
        require(self.owns(p,plan_id) and record['native_plan']['digest']==digest(record['native_plan']['jobs']),
            'fixed_owned_native_c5_plan_required')
        native=self.base.resolve(p,frozenset({'production.read','generation.read'}))
        task=record['task'];context=self.base.contexts.task_context(native,{'origin':'marketing','task_id':task['task_id']})
        require(context['task_revision']==task['task_revision'] and context['canonical_origin']['canonical_task_key']==task['canonical_task_key'] and
            not [v for v in context.get('blockers',[]) if v['code'] not in {'native_plan_binding_missing','native_production_link_missing'}],
            'current_native_task_context_required')
        ids=context['linked_records']['ids'];state=self.base.contexts.sources
        require(ids.get('profile_id') and ids.get('test_id'),'current_native_account_test_binding_required')
        test=state.test(native,ids['test_id']);decision=test['evaluation']
        require(test['test']['profile_id']==ids['profile_id'],'native_account_test_changed')
        permission=self.base.sources.get('core/business_state.py','creative_permission')(decision)
        require(permission.get('allowed') is True and decision.get('stage') in {
            'account_qualification','stage_a','stage_b','stage_c1','stage_c2','usr_repair','pvr_repair','production'},
            'native_stage_blocks_asset_generation')
        linked=set(ids.get('ec_ids') or [ids.get('ec_id')]);queue={v['queue_id']:v for v in record['queue_items']}
        parents=[];domain=[];seen=set();mode=None
        for saved in record['native_plan']['jobs']:
            owned=queue.get(saved['id']);require(owned is not None,'owned_native_queue_binding_missing')
            item=owned['item'];ec=item['execution_concept_id']
            require(ec in linked and ec not in seen,'one_owned_parent_per_ec_required');seen.add(ec)
            card=state.card(native,ec);work=card.get('workspace') or {};creative=state.creative_digest(card)
            require(card.get('status')=='approved' and not work.get('archived_at') and not work.get('deleted_at') and
                creative==work.get('creative_digest')==owned['ec'].get('creative_digest') and
                work.get('creative_revision')==owned['ec'].get('creative_revision') and card.get('episode_card'),
                'current_approved_native_ec_required')
            require(any(a.get('test_id')==ids['test_id'] and a.get('profile_id')==ids['profile_id'] and
                a.get('creative_digest')==creative and a.get('creative_revision')==work['creative_revision']
                for a in work.get('test_assignments',[])),'current_native_ec_test_assignment_required')
            route=state.route(item)
            require(route==saved.get('production_route') and (route.get('engine'),route.get('method'))==('wan3','wan_reference_video') and
                item.get('engine_policy')=='locked' and not any(route.get(k) for k in ('warnings','missing_inputs','route_audit')),
                'locked_native_c5_wan_route_required')
            intent=saved.get('intent')
            require(intent==item.get('intent') and intent in {'direct_copy','reference_led','remix','matched_retest','original_creative'} and
                (mode is None or mode==intent),'native_creative_intent_changed');mode=intent
            require(decision.get('stage') not in {'account_qualification','stage_a'} or intent=='direct_copy','early_stage_direct_copy_required')
            it=saved.get('iterative_context') or {}
            require((it.get('test_id'),it.get('stage'),it.get('execution_concept_id'),it.get('ofm_action'))==
                (ids['test_id'],decision.get('stage'),ec,decision.get('next_action')),'saved_native_ofm_context_changed')
            variants=[v['id'] for v in card.get('variants',[])]
            require(len(variants)==len(set(variants))==3 and item.get('reel_variant_id') in variants,'native_three_offline_variants_required')
            plan,reference=self.bindings.current(native,record,owned)
            plan=self.sources.validate_saved(plan,lambda row:self.bindings.verify_asset(native,owned,row))
            require(plan['ec_id']==ec and reference,'current_owned_c5_child_plan_required')
            parents.append((saved,owned,plan,reference))
            domain.append({'ec_id':ec,'creative':creative,'revision':work['creative_revision'],'episode':digest(card['episode_card']),
                'variants':variants,'route':route,'plan_digest':plan['digest'].lower(),'binding':reference})
        require(1<=len(parents)<=3 and 1<=sum(len(v[2]['segments']) for v in parents)<=5,'native_c5_handoff_size_bound')
        # Provider/server observation clocks are not immutable creative facts.
        # Only the current domain fields used for this authority decision enter
        # the receipt; no wall clock can invalidate an otherwise exact review.
        stable_context={'task_revision':context['task_revision'],'canonical_task_key':context['canonical_origin']['canonical_task_key'],
            'ids':ids,'blocker_codes':sorted(v['code'] for v in context.get('blockers',[]))}
        return binding,record,parents,digest({'context':stable_context,'stage':decision.get('stage'),
            'next_action':decision.get('next_action'),'permission':permission,'parents':domain})

    def _original(self,owned,row):
        found=[v for v in owned['assets'] if v['location']==row['path'] and v['sha256']==row['sha256'].lower()]
        require(len(found)==1,'c5_input_not_in_current_owned_native_plan')
        return {k:found[0][k] for k in FIELDS}

    def _build(self,p,plan_id):
        started=time.monotonic();binding,record,parents,domain=self._current(p,plan_id)
        refs={};facts={};public=[]
        for saved,owned,plan,reference in parents:
            source=self._original(owned,plan['source']);refs[source['native_asset_id']]=source
            children=[]
            for segment in plan['segments']:
                req=segment['request']
                require(req['model']=='wan/3-0-video' and req['method']=='multimodal_reference' and len(req['reference_images'])==3 and
                    req['settings']=={'resolution':'720P','aspect_ratio':'9:16','duration':req['settings']['duration'],'audio':True,'nsfw_checker':False},
                    'native_c5_reference_plan_changed')
                require([r.get('role') for r in req['reference_images']]==['Image 1 face identity','Image 2 body proportions',
                    'Image 3 accepted replacement appearance and room'] and req['reference_video'].get('role')=='Video 1 source motion only',
                    'native_c5_explicit_image_role_order_changed')
                bound=[]
                for role,row in zip(ROLES,req['reference_images']+[req['reference_video']]):
                    original=self._original(owned,row);aid=original['native_asset_id']
                    require(aid not in refs or refs[aid]==original,'current_c5_original_identity_collision');refs[aid]=original
                    if aid not in facts:
                        require(time.monotonic()-started<12,'bounded_native_c5_input_scope_expired')
                        facts[aid]=self.inspector.inspect(p,original)
                    probe=facts[aid]
                    require(original['kind']==('video' if role=='source_motion' else 'image'),'native_c5_input_kind_changed')
                    if role=='source_motion':
                        errors=self.sources.limits()['validate_prepared_clip'](probe,segment={
                            'input_seconds':req['reference_video']['duration_seconds'],'output_seconds':req['settings']['duration'],
                            'clip_sha256':req['reference_video']['sha256']})
                        require(not errors,'native_muted_motion_timing_or_caps_failed')
                    bound.append({'role':role,'original':deepcopy(original),'probe':deepcopy(probe)})
                children.append({'child_id':segment['id'],'request_fingerprint':segment['request_fingerprint'].lower(),
                    'source_start_seconds':segment['source_start_seconds'],'source_end_seconds':segment['source_end_seconds'],
                    'input_seconds':str(facts[bound[-1]['original']['native_asset_id']]['duration']),
                    'output_seconds':req['settings']['duration'],'prompt':req['prompt'],
                    'settings':{'resolution':'720p','aspect_ratio':'9:16','generate_audio':True,'enable_prompt_expansion':False},
                    'ordered_inputs':bound})
            public.append({'ec_id':plan['ec_id'],'queue_id':saved['id'],'queue_revision':digest(owned['item']),
                'binding_reference':reference,'native_child_plan_digest':plan['digest'].lower(),'source_lineage_original':source,
                'dependency':deepcopy(plan['segment_dependency']),'single_master_seconds':plan['single_master']['output_seconds'],
                'children':children})
        require(len(refs)<=18 and sum(v['bytes'] for v in refs.values())<=128_000_000,'bounded_c5_review_originals_required')
        details={'schema':SCHEMA,'native_plan_id':plan_id,'native_plan_snapshot_digest':record['native_plan_digest'],
            'native_c5_source_manifest_digest':self.sources.digest,'native_projection_source_digest':self.base.sources.digest,
            'native_domain_digest':domain,'parents':public,'technical_checks_accept_creative_inputs':False,
            'paid_generation_authorized':False,'app_upload_authorized':False,'provider_refresh_performed':False}
        scope=InputScope(plan_id,binding,record,details,tuple(refs.values()),facts,domain,started)
        self.validate(p,scope)
        return scope

    def validate(self,p,scope,*,full=True):
        require(time.monotonic()-scope.started<18,'bounded_native_c5_input_scope_expired')
        if not full:
            require(self.base.owned.owner(p)==scope.binding,'current_native_c5_input_request_binding_changed')
            return
        binding,record,_,domain=self._current(p,scope.native_plan_id)
        require(binding==scope.binding and record==scope.record and domain==scope.domain_digest,
            'current_native_c5_input_source_changed')

    @contextmanager
    def bind(self,p,plan_id):
        current=self._scope.get()
        if current is not None:
            require(current.native_plan_id==plan_id,'one_native_c5_plan_per_request_required')
            self.validate(p,current,full=False);yield current;self.validate(p,current,full=False)
            return
        with self.base.admission():
            scope=self._build(p,plan_id);token=self._scope.set(scope)
            try:yield scope;self.validate(p,scope)
            finally:self._scope.reset(token)

    def current(self,p,original):
        scope=self._scope.get();require(scope is not None,'original_request_native_c5_plan_scope_required')
        self.validate(p,scope,full=False)
        require(original in scope.originals and original['native_asset_id'] in scope.probes,'exact_scoped_native_c5_input_required')
        return deepcopy(scope.probes[original['native_asset_id']])


class ScopedOwnedC5AppPlanner(OwnedC5AppPlanner):
    def __init__(self,planner,scope):
        super().__init__(planner.base,planner.sources,planner.plans,planner.inputs,planner.app,enabled=planner.enabled,clock=planner.clock)
        self.scope=scope
    def current(self,p,native_plan_id):
        with self.scope.bind(p,native_plan_id):return super().current(p,native_plan_id)
