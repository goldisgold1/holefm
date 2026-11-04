"""Fresh-original application invocation; replay cannot submit a second job."""
import json

from generation_candidate.batch_mcp.contracts import Principal
from generation_candidate.batch_mcp.validation import canonical,digest,text,ID
from production_workflow_gateway_candidate.worker import OriginalRequestWorker,REQUIRED
from .protocol import closed,fail,error

OPERATION='production_app_advance_v1'


def advance_once(worker,authorization,incoming,arguments,*,guard):
    """One existing batch phase, recorded before I/O in existing idempotency.

    No stored bearer, scheduler or TTL renewal. A crash/unknown response leaves
    the same request held. Native job reconciliation is a separate read/receipt
    operation; no fresh paid request is made to discover an earlier result.
    """
    closed(arguments,{'batch_id','request_id'})
    for value in arguments.values():text(value,96,ID)
    if not isinstance(worker,OriginalRequestWorker) or not worker.enabled:fail('private_application_worker_disabled',503)
    guard();access=worker.access;p=access.resolve(incoming,REQUIRED)
    if (p.tenant,p.owner,p.role,p.task_owner_id)!=('main','Vincent','owner','ceo') or not {'generation_batch_submit','generation_batch_advance'}<=p.allowed_tools:fail('fixed_production_owner_required',403)
    g=access.for_principal(p);bp=Principal(p.tenant,p.subject,p.scopes,True,g.actor or g.subject,g.client_id)
    engine=worker.engine
    # The original exact client/grant/session binds a replay. Caller IDs never
    # establish a grant; all material below came from the authorizer callback.
    payload={**arguments,'binding':digest({'grant':g.grant_reference,'session':g.session_binding,'client':g.client_id})}
    with engine._transaction() as db:
        engine._batch(db,bp,arguments['batch_id'])
        previous=engine._replay(db,bp,OPERATION,arguments['request_id'],payload)
        if previous is not None:return previous
        rows=db.execute('SELECT id,state FROM jobs WHERE batch_id=? AND tenant=? AND subject=? ORDER BY position',
                        (arguments['batch_id'],bp.tenant,bp.subject)).fetchall()
        if any(row['state'] in {'submitting','ambiguous'} for row in rows):
            result={'state':'reconciliation_required','paid_calls':0}
            engine._remember(db,bp,OPERATION,arguments['request_id'],payload,result);return result
        selected=next((row for row in rows if row['state'] in {'submitted','result_ready'}),None)
        phase='observe' if selected is not None and selected['state']=='submitted' else 'collect' if selected is not None else 'dispatch'
        job_id=selected['id'] if selected is not None else None
        held={'state':'application_action_unknown','retry_same_request':True,'paid_calls':None,'phase':phase}
        engine._remember(db,bp,OPERATION,arguments['request_id'],payload,held)
        engine._audit(db,bp,'app_phase_started',arguments['batch_id'],job_id,{'request_id':arguments['request_id'],'phase':phase})
    try:
        guard();access.for_principal(p)
        if phase=='observe':result=worker.observe_one(authorization,job_id)
        elif phase=='collect':result=worker.collect_one(authorization,job_id)
        else:result=worker.dispatch_one(authorization,arguments['batch_id'])
        guard();access.for_principal(p)
        result={**result,'application_phase':phase,'retry_same_request':False}
    except Exception as exc:
        # A failed post-effect auth check cannot turn a possibly paid dispatch
        # into a safe retry. Keep the prewritten unknown receipt and holds.
        return {**held,**error(exc)}
    with engine._transaction() as db:
        prior=db.execute('SELECT payload_digest,response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                         (bp.tenant,bp.subject,OPERATION,arguments['request_id'])).fetchone()
        if prior is None or prior['payload_digest']!=digest(payload) or json.loads(prior['response'])!=held:fail('production_app_receipt_changed',409)
        db.execute('UPDATE idempotency SET response=? WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                   (canonical(result),bp.tenant,bp.subject,OPERATION,arguments['request_id']))
        engine._audit(db,bp,'app_phase_recorded',arguments['batch_id'],job_id,{'request_id':arguments['request_id'],'phase':phase,'state':result.get('state')})
    return result


class ApplicationInvocation:
    """Called by the app for one fresh original request, not a background job."""
    def __init__(self,client):self.client=client
    def advance(self,authorization,p,batch_id,request_id):
        from .protocol import token_context
        return self.client.call('tool',token_context(authorization,'generation_batch_advance',p),'generation_batch_advance',{'batch_id':batch_id,'request_id':request_id})
