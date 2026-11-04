"""Recover a known private submission reply without a second provider call.

This cannot discover a task whose provider reply was never received. Such an
attempt remains ambiguous with its exposure held; no account search is invented.
"""
import json

from generation_candidate.batch_mcp.contracts import Submission
from generation_candidate.batch_mcp.validation import canonical,digest,text,ID
from generation_candidate.batch_mcp.engine import BatchError
from production_workflow_gateway_candidate.worker import StudioProviderFactory,REQUIRED
from .native_wiring import IntegratedReelProviderFactory

OPERATION='production_provider_receipt_v1'


class ReceiptProvider:
    def __init__(self,provider,engine,p,access,guard):
        self.provider,self.engine,self.p,self.access,self.guard=provider,engine,p,access,guard
        self.prepared=None
    def __getattr__(self,name):return getattr(self.provider,name)
    def prepare(self,request,assets):
        self.guard();self.access.for_principal(self.p)
        prepared=self.provider.prepare(request,assets)
        self.prepared=(digest(prepared),digest(request))
        self.guard();self.access.for_principal(self.p)
        return prepared
    def submit_once(self,prepared,intent_id):
        self.guard();g=self.access.for_principal(self.p)
        if self.prepared is None or digest(prepared)!=self.prepared[0]:raise BatchError('request_local_prepared_receipt_binding_required')
        fingerprint=self.prepared[1]
        # Delegate once to the actual reviewed provider. Never accept a tool-
        # supplied ID, claimed 'verified' flag or JSON receipt as proof.
        result=self.provider.submit_once(prepared,intent_id)
        if not isinstance(result,Submission):raise BatchError('actual_submission_receipt_required')
        reference='receipt_'+digest({'intent':intent_id,'fingerprint':fingerprint})[:56]
        with self.engine._transaction() as db:
            row=db.execute('SELECT id,resolved_fingerprint,state FROM jobs WHERE tenant=? AND subject=? AND intent_id=?',
                            (self.p.tenant,self.p.subject,intent_id)).fetchall()
            if len(row)!=1 or row[0]['state']!='submitting' or row[0]['resolved_fingerprint']!=fingerprint:raise BatchError('durable_receipt_intent_required')
            payload={'intent_id':intent_id,'resolved_fingerprint':fingerprint,
                     'original_binding':digest({'grant':g.grant_reference,'client':g.client_id,'session':g.session_binding})}
            evidence={'verified':True,'intent_id':intent_id,'resolved_fingerprint':fingerprint,'provider_task_id':result.task_id,'report_id':reference}
            previous=self.engine._replay(db,self.p,OPERATION,reference,payload)
            if previous is None:self.engine._remember(db,self.p,OPERATION,reference,payload,evidence)
            elif previous!=evidence:raise BatchError('provider_receipt_conflict')
            self.engine._audit(db,self.p,'provider_reply_receipt_recorded',job_id=row[0]['id'],detail={'reference':reference,'intent_id':intent_id})
        self.guard();self.access.for_principal(self.p)
        return result


class SubmissionReceiptAuthority:
    def __init__(self,access,engine,guard,*,enabled=False):
        if type(enabled)is not bool or not callable(guard):raise ValueError('explicit_receipt_authority_required')
        self.access,self.engine,self.guard,self.enabled=access,engine,guard,enabled
    def reconciliation_report(self,p,reference):
        if not self.enabled:raise BatchError('provider_receipt_reconciliation_disabled')
        text(reference,96,ID);self.guard();self.access.resolve(p,REQUIRED)
        g=self.access.for_principal(p)
        with self.engine._read() as db:
            row=db.execute('SELECT payload_digest,response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                            (p.tenant,p.subject,OPERATION,reference)).fetchone()
            if row is None:raise BatchError('verified_provider_receipt_not_found')
            value=json.loads(row['response'])
            expected={'intent_id':value['intent_id'],'resolved_fingerprint':value['resolved_fingerprint'],
                      'original_binding':digest({'grant':g.grant_reference,'client':g.client_id,'session':g.session_binding})}
            if row['payload_digest']!=digest(expected) or value.get('report_id')!=reference:raise BatchError('provider_receipt_binding_changed')
            jobs=db.execute('SELECT id,state,resolved_fingerprint FROM jobs WHERE tenant=? AND subject=? AND intent_id=?',
                             (p.tenant,p.subject,value['intent_id'])).fetchall()
            if len(jobs)!=1 or jobs[0]['resolved_fingerprint']!=value['resolved_fingerprint'] or jobs[0]['state'] not in {'ambiguous','submitted'}:raise BatchError('provider_receipt_job_changed')
        self.guard();self.access.for_principal(p)
        return value


class ReceiptStudioProviderFactory(StudioProviderFactory):
    def __init__(self,*args,receipt_access,receipt_guard,**kwargs):
        super().__init__(*args,**kwargs);self.receipt_access,self.receipt_guard=receipt_access,receipt_guard
    def build(self,engine,p,snapshot,provider):
        return ReceiptProvider(super().build(engine,p,snapshot,provider),engine,p,self.receipt_access,self.receipt_guard)


class ReceiptReelProviderFactory(IntegratedReelProviderFactory):
    def __init__(self,*args,receipt_access,receipt_guard,**kwargs):
        super().__init__(*args,**kwargs);self.receipt_access,self.receipt_guard=receipt_access,receipt_guard
    def build(self,engine,p,snapshot,provider):
        return ReceiptProvider(super().build(engine,p,snapshot,provider),engine,p,self.receipt_access,self.receipt_guard)
