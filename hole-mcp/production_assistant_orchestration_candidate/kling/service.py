"""Concrete native observation transaction, never a host/provider attestation.

Prepare/claim/status and the native transfer/price/approval requirements are
inherited unchanged from the immutable reviewed native service. This override
changes only the assistant record's closed fields and locally assigned metadata.
"""
from decimal import Decimal,InvalidOperation
import json
import math
from urllib.parse import urlsplit
import uuid

from generation_candidate.batch_mcp.engine import utc
from generation_candidate.batch_mcp.validation import canonical,digest,text,ID,integer
from production_reel_workflow_candidate.contracts import require
from production_kling_mcp_handoff_candidate.service import (
    ConnectedKlingHandoff,OBSERVATION,STATE,MOTION,QUERY,remaining)


def validate_observation(observation,now):
    required={'tool','app_call_digest','result','assistant_observed_at'}
    require(type(observation)is dict and required<=set(observation)<=required|{'host_tool_call_id'},
        'closed_assistant_kling_observation_required')
    require(observation['tool']in{MOTION,QUERY},'fixed_connected_kling_observation_tool_required')
    require(type(observation['app_call_digest'])is str and len(observation['app_call_digest'])==64
        and all(c in '0123456789abcdef'for c in observation['app_call_digest']),'exact_assistant_kling_call_digest_required')
    if 'host_tool_call_id'in observation:
        value=observation['host_tool_call_id'];text(value,192)
        require(value.strip() and all(ord(c)>=32 for c in value),'bounded_optional_host_tool_call_id_required')
    observed=observation['assistant_observed_at']
    require(type(observed)in(int,float) and math.isfinite(observed) and 0<observed<=now+30,
        'bounded_unverified_assistant_observation_time_required')
    result=observation['result']
    require(type(result)is dict and {'status'}<=set(result)<={'generationId','status','works','creditsConsumed'},
        'closed_kling_assistant_result_required')
    require(type(result['status'])is str and result['status'].lower()in{'submitted','pending','queued','queuing','running',
        'processing','generating','completed','succeed','succeeded','success','failed','fail','cancelled','error','unknown'},
        'bounded_kling_observed_status_required')
    generation=result.get('generationId')
    if generation is not None:
        require(type(generation)is str and 0<len(generation)<=192 and all(c.isalnum()or c in '_-.'for c in generation),
            'observed_kling_generation_id_required')
    works=result.get('works',[])
    require(type(works)is list and len(works)<=8,'bounded_kling_observed_works_required')
    for work in works:
        require(type(work)is dict and 0<len(work)<=3 and set(work)<={'url','urlWithoutWatermark','cover'},
            'closed_kling_observed_work_required')
        for value in work.values():
            require(type(value)is str and len(value)<=8192 and urlsplit(value).scheme=='https'
                and urlsplit(value).hostname and not urlsplit(value).username and not urlsplit(value).password
                and not any(ord(c)<32 for c in value),'bounded_observed_kling_url_required')
    if 'creditsConsumed'in result:
        require(type(result['creditsConsumed'])in(int,float,str),'bounded_observed_kling_cost_required')
        try:cost=Decimal(str(result['creditsConsumed']))
        except InvalidOperation:require(False,'bounded_observed_kling_cost_required')
        require(cost.is_finite() and 0<=cost<=1000000,'bounded_observed_kling_cost_required')
    require(len(canonical(observation).encode())<=80000,'bounded_assistant_kling_observation_required')
    return generation


class AssistantKlingHandoff(ConnectedKlingHandoff):
    def record_observation(self,p,handoff_id,expected_revision,request_id,observation):
        text(handoff_id,96,ID);text(request_id,96,ID);integer(expected_revision,1,2**53-1)
        _,bp,binding=self._fresh(p)
        generation=validate_observation(observation,self.clock())
        payload={'handoff_id':handoff_id,'expected_revision':expected_revision,'observation':observation,'original_binding':binding}
        with self.engine._transaction()as db:
            # Reuse the existing operation and exact replay key. A different
            # optional host ID/timestamp/result cannot append a second event.
            replay=self.engine._replay(db,bp,OBSERVATION,request_id,payload)
            if replay:return replay
            state=self._state(db,bp,handoff_id,binding)
            require(state['revision']==expected_revision and state['observation_count']<64,
                'stale_or_full_kling_observation_journal')
            require((observation['tool']==MOTION and observation['app_call_digest']==state['approved_payload_digest'])
                or(observation['tool']==QUERY and observation['app_call_digest']==digest(self._query(state))),
                'original_connected_kling_call_digest_required')
            require(state['observed_generation_id']is None or generation in{None,state['observed_generation_id']},
                'observed_kling_generation_id_changed')
            job=self.engine._job(db,bp,state['job_id'])
            require(job['state']=='ambiguous' and job['intent_id']==state['intent_id'] and job['provider_task_id']is None,
                'original_connected_kling_exposure_hold_changed')
            # This ID identifies this local audit record. It is never labeled a
            # provider ID, host call ID, signature or confirmation of execution.
            observation_id='kobs_'+uuid.uuid4().hex
            recorded=utc()
            state={**state,'revision':state['revision']+1,'observed_generation_id':generation or state['observed_generation_id'],
                'observation_count':state['observation_count']+1,'last_observation_digest':digest(observation),
                'state':'assistant_result_observed_full_exposure_held'if generation or state['observed_generation_id']else'unknown_submission_full_exposure_held',
                'observation_id':observation_id,'assistant_observed_at':observation['assistant_observed_at'],
                'server_recorded_at':recorded,'observation_trust':'assistant_observation','provider_receipt_verified':False}
            state.pop('supervisor_observed_at',None)
            state.pop('host_tool_call_id',None)
            if 'host_tool_call_id'in observation:state['host_tool_call_id']=observation['host_tool_call_id']
            db.execute('UPDATE idempotency SET response=? WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                (canonical(state),bp.tenant,bp.subject,STATE,handoff_id))
            summary={'handoff_id':handoff_id,'revision':state['revision'],'state':state['state'],'execute':False,
                'observation_id':observation_id,'assistant_observed_at':observation['assistant_observed_at'],
                'server_recorded_at':recorded,'observed_generation_id':state['observed_generation_id'],
                'observation_trust':'assistant_observation','provider_receipt_verified':False,'core_job_state':'ambiguous',
                'budget_released':False,'qa_accepted':False}
            if 'host_tool_call_id'in observation:summary['host_tool_call_id']=observation['host_tool_call_id']
            self.engine._remember(db,bp,OBSERVATION,request_id,payload,summary)
            self.engine._audit(db,bp,'connected_kling_assistant_observation',state['batch_id'],state['job_id'],
                {'handoff_id':handoff_id,'observation_id':observation_id,'observation_digest':digest(observation),
                 'assistant_observed_at':observation['assistant_observed_at'],'server_recorded_at':recorded,
                 'provider_receipt_verified':False})
            self._fresh(p);remaining()
        self._fresh(p)
        return summary
