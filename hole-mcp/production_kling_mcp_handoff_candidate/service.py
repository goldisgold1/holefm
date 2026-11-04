"""Durable app handoff and explicitly unverified supervisor observations.

The VPS does not invoke a connected app. No server provider task ID, verified
receipt, spend settlement, QA decision or publication follows from observations.
"""
from dataclasses import asdict
from decimal import Decimal,InvalidOperation
import json
import math
import secrets
import time
from urllib.parse import urlsplit
import uuid

from generation_candidate.batch_mcp.assets import BoundAssetReader
from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from generation_candidate.batch_mcp.engine import BatchEngine,BatchError,utc
from production_release_integration_candidate.engine import IntegratedWorkflowEngine
from generation_candidate.batch_mcp.validation import canonical,digest,text,ID,integer
from production_reel_workflow_candidate.contracts import PriceReceipt,require
from .contract import ConnectedMotionCompiler,NoServerKlingDispatch,MOTION,QUERY,check_contract
from .deadline import remaining

REQUIRED={'production.read','production.bind','marketing.read','generation.read','generation.plan','generation.run','generation.vault.read'}
CLAIM='connected_kling_claim_v1'
STATE='connected_kling_state_v1'
OBSERVATION='connected_kling_observation_v1'


def uuid7():
    ms=int(time.time()*1000)
    return str(uuid.UUID(int=(ms<<80)|(7<<76)|(secrets.randbits(12)<<64)|(2<<62)|secrets.randbits(62)))


def fields(value,names):require(isinstance(value,dict) and set(value)==set(names),'closed_connected_kling_fields_required')


class ConnectedKlingHandoff:
    def __init__(self,engine,access,facts,quotes_factory,*,upload_hosts,source_guard,enabled=False,clock=time.time):
        require(type(enabled)is bool and isinstance(engine,(BatchEngine,IntegratedWorkflowEngine)) and callable(source_guard)
                and callable(quotes_factory),'actual_connected_kling_ledger_required')
        self.engine,self.access,self.facts,self.quotes_factory=engine,access,facts,quotes_factory
        self.guard,self.enabled,self.clock=source_guard,enabled,clock
        self.compiler=ConnectedMotionCompiler(upload_hosts=upload_hosts,clock=clock)
        if enabled:
            require('kling' not in engine.providers or isinstance(engine.providers['kling'],NoServerKlingDispatch),
                    'no_parallel_server_kling_dispatcher_required')
            engine.providers['kling']=NoServerKlingDispatch()

    def _fresh(self,p):
        remaining()
        require(self.enabled is True,'connected_kling_handoff_disabled')
        self.guard();check_contract();current=self.access.resolve(p,REQUIRED)
        require((current.tenant,current.subject)==(p.tenant,p.subject) and
                (current.tenant,current.owner,current.role,current.task_owner_id)==('main','Vincent','owner','ceo'),
                'fixed_original_kling_handoff_owner_required')
        grant=self.access.for_principal(current)
        bp=BatchPrincipal(current.tenant,current.subject,current.scopes,True,grant.actor or grant.subject,grant.client_id)
        self.engine.require(bp,'generation.run')
        return current,bp,digest({'grant':grant.grant_reference,'client':grant.client_id,'session':grant.session_binding})

    def _context(self,p,job_id):
        current,bp,binding=self._fresh(p)
        with self.engine._read() as db:
            job=dict(self.engine._job(db,bp,job_id));batch=dict(self.engine._batch(db,bp,job['batch_id']))
            request=self.engine._resolved(db,bp,job)
        require(request is not None and request['provider']=='kling' and request['route']=='kling_motion_control',
                'owned_connected_kling_job_required')
        require(batch['state']=='running' and job['state']=='planned' and job['authorization'],
                'current_enqueued_kling_attempt_required')
        approval=json.loads(job['authorization'])
        require(approval.get('client_id')==bp.client_id and approval.get('plan_digest')==batch['digest']
                and request['key'] in approval.get('job_keys',[]) and approval['expires_at']>self.clock()
                and self.engine.authority.still_authorized(bp,approval)is True,'current_original_paid_kling_approval_required')
        return current,bp,binding,job,batch,request,approval,json.loads(batch['snapshot'])

    def _prepared(self,p,job_id):
        current,bp,binding,job,batch,request,approval,snapshot=self._context(p,job_id)
        with self.engine.authority.guard(bp,snapshot):
            facts=self.facts.read(bp,snapshot['native_plan_id'],request['key'],request['inputs'])
            compiled=self.compiler(request,facts,BoundAssetReader(self.engine.assets,bp.tenant,bp.subject))
            quote=self.quotes_factory(bp,snapshot).current(bp,compiled)
            require(isinstance(quote,PriceReceipt) and (quote.tenant,quote.subject,quote.provider,quote.model,quote.payload_sha256)==
                    (bp.tenant,bp.subject,'kling',compiled.model,compiled.payload_sha256)
                    and quote.unit==request['unit']=='credits_milli' and type(quote.maximum_cost)is int
                    and 0<quote.maximum_cost<=request['max_cost'] and quote.reference and quote.pricing_source_reference
                    and quote.expires_at>self.clock() and quote.expires_at<=approval['expires_at'],
                    'complete_current_connected_kling_price_bound_required')
            self._fresh(p)
        fixed={'job_id':job_id,'job_revision':job['revision'],'batch_id':batch['id'],'batch_digest':batch['digest'],
            'request_fingerprint':digest(request),'compiled_payload_sha256':compiled.payload_sha256,
            'facts_digest':compiled.facts_digest,'input_role_digest':compiled.input_role_digest,
            'quote':asdict(quote),'original_binding':binding}
        return fixed,current,bp,job,batch,request,approval,snapshot,compiled

    def prepare(self,p,job_id):
        text(job_id,96,ID)
        fixed,_,_,job,batch,request,approval,_,compiled=self._prepared(p,job_id)
        return {'schema':'connected-kling-preparation.v1','job_id':job_id,'job_revision':job['revision'],
            'batch_id':batch['id'],'prepared_digest':digest(fixed),'native_payload_sha256':compiled.payload_sha256,
            'ordered_inputs':request['inputs'],'model':compiled.model,'maximum_reserved_cost':job['max_cost'],'unit':job['unit'],
            'exact_price_bound_reference':fixed['quote']['reference'],'paid_approval_reference':approval['reference'],
            'dispatch_authorized':False,'server_provider_calls':0,'executable_packet_released':False,
            'required_supervisor_reads':['who_am_i.motion_control','element_get.exact_saved_element'],
            'server_time':utc(),'provider_observed_at':None}

    def _state(self,db,bp,handoff_id,binding):
        row=db.execute('SELECT payload_digest,response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
            (bp.tenant,bp.subject,STATE,handoff_id)).fetchone()
        require(row is not None,'owned_connected_kling_handoff_not_found')
        value=json.loads(row['response'])
        require(value['original_binding']==binding and row['payload_digest']==digest({'handoff_id':handoff_id,'job_id':value['job_id'],'original_binding':binding}),
                'original_connected_kling_binding_changed')
        return value

    def claim(self,p,job_id,expected_revision,prepared_digest,request_id):
        text(job_id,96,ID);text(request_id,96,ID);integer(expected_revision,1,2**53-1)
        require(isinstance(prepared_digest,str) and len(prepared_digest)==64,'prepared_kling_digest_required')
        _,bp,binding=self._fresh(p)
        payload={'job_id':job_id,'expected_revision':expected_revision,'prepared_digest':prepared_digest,'original_binding':binding}
        with self.engine._read() as db:
            replay=self.engine._replay(db,bp,CLAIM,request_id,payload)
            if replay:return {'handoff_id':replay['handoff_id'],'revision':replay['revision'],'execute':False,
                'approved_payload_digest':replay['approved_payload_digest'],'state':'already_claimed_reconcile_do_not_resubmit'}
        fixed,_,bp,job,batch,request,approval,snapshot,compiled=self._prepared(p,job_id)
        require(digest(fixed)==prepared_digest and job['revision']==expected_revision,'stale_connected_kling_preparation')
        call=compiled.payload;call['arguments']['taskTraceId']=uuid7()
        handoff_id='khandoff_'+uuid.uuid4().hex;intent='intent_'+uuid.uuid4().hex
        full_digest=digest(call)
        result={'handoff_id':handoff_id,'revision':1,'job_id':job_id,'execute':True,'app_call':call,
            'approved_payload_digest':full_digest,'trust':'assistant_orchestrated_connected_app',
            'provider_receipt_verified':False,'paid_call_performed_by_server':False}
        state={'handoff_id':handoff_id,'job_id':job_id,'revision':1,'original_binding':binding,
            'batch_id':batch['id'],'intent_id':intent,'approved_payload_digest':full_digest,'taskTraceId':call['arguments']['taskTraceId'],
            'observed_generation_id':None,'observation_count':0,'last_observation_digest':None,
            'state':'claimed_full_exposure_held','provider_receipt_verified':False,'server_recorded_at':utc()}
        with self.engine.authority.guard(bp,snapshot),self.engine._transaction() as db:
            replay=self.engine._replay(db,bp,CLAIM,request_id,payload)
            if replay:return {'handoff_id':replay['handoff_id'],'revision':1,'execute':False,
                'approved_payload_digest':replay['approved_payload_digest'],'state':'already_claimed_reconcile_do_not_resubmit'}
            current=self.engine._job(db,bp,job_id);current_batch=self.engine._batch(db,bp,batch['id'])
            require(current['state']=='planned' and current['revision']==expected_revision and current_batch['state']=='running'
                    and current_batch['digest']==batch['digest'] and current['authorization']==job['authorization'],
                    'connected_kling_attempt_already_claimed_or_changed')
            require(self.engine._resolved(db,bp,current)==request and approval['expires_at']>self.clock()
                    and self.engine.authority.still_authorized(bp,approval)is True,'connected_kling_approval_or_inputs_changed')
            self._fresh(p);self.engine._assert_budget_current(db,bp,current['pool'])
            reservation=db.execute('SELECT held FROM reservations WHERE job_id=?',(job_id,)).fetchone()
            require(reservation is not None and reservation['held']==current['max_cost'],'exact_connected_kling_reservation_required')
            occupied=db.execute("SELECT COUNT(*) FROM jobs WHERE pool=? AND state IN ('submitting','ambiguous','submitted')",(current['pool'],)).fetchone()[0]
            require(occupied<self.engine.pools[current['pool']]['cap'] and not db.execute('SELECT 1 FROM pool_holds WHERE pool=?',(current['pool'],)).fetchone(),
                    'connected_kling_provider_quota_or_hold')
            db.execute("UPDATE jobs SET state='ambiguous',intent_id=?,worker='assistant_connected_kling',claimed=?,prepared=?,resolved_fingerprint=?,error_code='connected_kling_supervisor_handoff_held',revision=revision+1 WHERE id=?",
                (intent,self.clock(),canonical({'native_payload_sha256':compiled.payload_sha256,'approved_payload_digest':full_digest,
                    'prepared_digest':prepared_digest,'facts_digest':compiled.facts_digest}),digest(request),job_id))
            db.execute('UPDATE batches SET revision=revision+1,updated=? WHERE id=?',(self.clock(),batch['id']))
            self.engine._remember(db,bp,STATE,handoff_id,{'handoff_id':handoff_id,'job_id':job_id,'original_binding':binding},state)
            self.engine._remember(db,bp,CLAIM,request_id,payload,result)
            self.engine._audit(db,bp,'connected_kling_handoff_claimed',batch['id'],job_id,
                {'handoff_id':handoff_id,'intent_id':intent,'approved_payload_digest':full_digest,'supervisor_observation_is_provider_proof':False})
            self._fresh(p)
            remaining()
        return result

    def _query(self,state):
        require(state['observed_generation_id'],'known_supervisor_observed_kling_id_required')
        return {'tool':QUERY,'arguments':{'generationId':state['observed_generation_id'],'taskTraceId':state['taskTraceId']}}

    def record_observation(self,p,handoff_id,expected_revision,request_id,observation):
        text(handoff_id,96,ID);text(request_id,96,ID);integer(expected_revision,1,2**53-1)
        _,bp,binding=self._fresh(p)
        fields(observation,{'tool','tool_call_id','app_call_digest','result','observed_at'})
        require(observation['tool']in{MOTION,QUERY},'fixed_connected_kling_observation_tool_required')
        text(observation['tool_call_id'],192)
        require(type(observation['observed_at'])in(int,float) and math.isfinite(observation['observed_at'])
                and 0<observation['observed_at']<=self.clock()+30,'bounded_kling_supervisor_observation_time_required')
        result=observation['result']
        require(isinstance(result,dict) and {'status'}<=set(result)<={'generationId','status','works','creditsConsumed'},'closed_kling_supervisor_result_required')
        require(isinstance(result['status'],str) and result['status'].lower()in{'submitted','pending','queued','queuing','running','processing','generating','completed','succeed','succeeded','success','failed','fail','cancelled','error','unknown'},
                'bounded_kling_observed_status_required')
        generation=result.get('generationId')
        if generation is not None:
            require(isinstance(generation,str) and 0<len(generation)<=192 and all(c.isalnum() or c in '_-.' for c in generation),'observed_kling_generation_id_required')
        works=result.get('works',[])
        require(isinstance(works,list) and len(works)<=8,'bounded_kling_observed_works_required')
        for work in works:
            require(isinstance(work,dict) and 0<len(work)<=3 and set(work)<={'url','urlWithoutWatermark','cover'},'closed_kling_observed_work_required')
            for url in work.values():
                require(isinstance(url,str) and len(url)<=8192 and urlsplit(url).scheme=='https'
                        and not urlsplit(url).username and not any(ord(c)<32 for c in url),'bounded_observed_kling_url_required')
        if 'creditsConsumed'in result:
            require(type(result['creditsConsumed'])in(int,float,str),'bounded_observed_kling_cost_required')
            try:cost=Decimal(str(result['creditsConsumed']))
            except InvalidOperation:require(False,'bounded_observed_kling_cost_required')
            require(cost.is_finite() and 0<=cost<=1000000,'bounded_observed_kling_cost_required')
        require(len(canonical(observation).encode())<=80000,'bounded_connected_kling_observation_required')
        payload={'handoff_id':handoff_id,'expected_revision':expected_revision,'observation':observation,'original_binding':binding}
        with self.engine._transaction() as db:
            replay=self.engine._replay(db,bp,OBSERVATION,request_id,payload)
            if replay:return replay
            state=self._state(db,bp,handoff_id,binding)
            require(state['revision']==expected_revision and state['observation_count']<64,'stale_or_full_kling_observation_journal')
            require((observation['tool']==MOTION and observation['app_call_digest']==state['approved_payload_digest']) or
                    (observation['tool']==QUERY and observation['app_call_digest']==digest(self._query(state))),
                    'original_connected_kling_call_digest_required')
            require(state['observed_generation_id']is None or generation in {None,state['observed_generation_id']},'observed_kling_generation_id_changed')
            job=self.engine._job(db,bp,state['job_id'])
            require(job['state']=='ambiguous' and job['intent_id']==state['intent_id'] and job['provider_task_id']is None,'original_connected_kling_exposure_hold_changed')
            state={**state,'revision':state['revision']+1,'observed_generation_id':generation or state['observed_generation_id'],
                'observation_count':state['observation_count']+1,'last_observation_digest':digest(observation),
                'state':'assistant_result_observed_full_exposure_held' if generation or state['observed_generation_id'] else 'unknown_submission_full_exposure_held',
                'supervisor_observed_at':observation['observed_at'],'server_recorded_at':utc()}
            db.execute('UPDATE idempotency SET response=? WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                (canonical(state),bp.tenant,bp.subject,STATE,handoff_id))
            summary={'handoff_id':handoff_id,'revision':state['revision'],'state':state['state'],'execute':False,
                'observed_generation_id':state['observed_generation_id'],'observation_trust':'assistant_observation',
                'provider_receipt_verified':False,'core_job_state':'ambiguous','budget_released':False,'qa_accepted':False}
            self.engine._remember(db,bp,OBSERVATION,request_id,payload,summary)
            self.engine._audit(db,bp,'connected_kling_supervisor_observation',state['batch_id'],state['job_id'],
                {'handoff_id':handoff_id,'observation_digest':digest(observation),'provider_receipt_verified':False})
            self._fresh(p)
            remaining()
        self._fresh(p);return summary

    def status(self,p,handoff_id):
        text(handoff_id,96,ID);_,bp,binding=self._fresh(p)
        with self.engine._read() as db:
            state=self._state(db,bp,handoff_id,binding)
            job=self.engine._job(db,bp,state['job_id'])
            reservation=db.execute('SELECT held,spent FROM reservations WHERE job_id=?',(state['job_id'],)).fetchone()
        result={k:v for k,v in state.items() if k not in {'original_binding','taskTraceId'}}
        result.update({'execute':False,'core_job_state':job['state'],'core_provider_task_id':job['provider_task_id'],
            'held_cost':reservation['held'],'spent_cost':reservation['spent'],'unit':job['unit'],
            'observation_trust':'assistant_observation','budget_released':False,'qa_accepted':False,
            'server_time':utc(),'provider_observed_at':None})
        result.update(self._dispatch_current(p,bp,state,job))
        if state['observed_generation_id']:result['query_call']=self._query(state)
        return result

    def _dispatch_current(self,p,bp,state,job):
        """Post-claim supervisor check, not a second execution permission.

        The original native source, browser decisions, exact bytes/transfers and
        complete payload-specific ceiling must still match immediately before
        the supervising host makes its sole connected-app call.
        """
        try:
            require(state['observation_count']==0 and job['state']=='ambiguous'
                and job['intent_id']==state['intent_id'] and job['provider_task_id']is None,
                'connected_kling_dispatch_already_observed_or_changed')
            with self.engine._read()as db:
                batch=dict(self.engine._batch(db,bp,state['batch_id']))
                request=self.engine._resolved(db,bp,job)
                self.engine._assert_budget_current(db,bp,job['pool'])
                reservation=db.execute('SELECT held FROM reservations WHERE job_id=?',(job['id'],)).fetchone()
                require(reservation is not None and reservation['held']==job['max_cost'],
                    'exact_connected_kling_reservation_required')
            approval=json.loads(job['authorization']);snapshot=json.loads(batch['snapshot'])
            require(batch['state']=='running' and approval['client_id']==bp.client_id
                and approval['plan_digest']==batch['digest'] and request['key']in approval['job_keys']
                and approval['expires_at']>self.clock() and self.engine.authority.still_authorized(bp,approval)is True,
                'current_original_paid_kling_approval_required')
            with self.engine.authority.guard(bp,snapshot):
                facts=self.facts.read(bp,snapshot['native_plan_id'],request['key'],request['inputs'])
                compiled=self.compiler(request,facts,BoundAssetReader(self.engine.assets,bp.tenant,bp.subject))
                prepared=json.loads(job['prepared'])
                require(prepared['native_payload_sha256']==compiled.payload_sha256
                    and prepared['facts_digest']==compiled.facts_digest and job['resolved_fingerprint']==digest(request),
                    'claimed_connected_kling_inputs_or_native_source_changed')
                quote=self.quotes_factory(bp,snapshot).current(bp,compiled)
                require(isinstance(quote,PriceReceipt) and quote.payload_sha256==compiled.payload_sha256
                    and (quote.tenant,quote.subject,quote.provider,quote.model,quote.unit)==
                        (bp.tenant,bp.subject,'kling',compiled.model,job['unit'])
                    and 0<quote.maximum_cost<=job['max_cost'] and quote.reference and quote.pricing_source_reference
                    and self.clock()<quote.expires_at<=approval['expires_at'],
                    'complete_current_connected_kling_price_bound_required')
                self._fresh(p)
            return {'dispatch_approval_current':True,'dispatch_approval_reference':approval['reference'],
                'native_assertion_trust':'current_owned_native_saved_registry_assertion',
                'supervisor_account_element_checks_required':True}
        except Exception:
            return {'dispatch_approval_current':False,'dispatch_approval_reference':None,
                'dispatch_hold':'original_approval_source_inputs_or_price_no_longer_current',
                'supervisor_account_element_checks_required':True}
