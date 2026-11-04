"""Exact current workflow browser upload receipt and existing audit linkage."""
import json
import time
from production_approval_candidate.contracts import canonical,digest
from .contracts import PURPOSE,target,originals,closed,fail

class WorkflowConsent:
    def __init__(self,service,source_check):self.service,self.check=service,source_check
    def current(self,p,requested,reference=None,proposal_digest=None):
        target(requested);self.check()
        result=self.service.require_current(p,PURPOSE,requested)
        closed(result,{'reference','proposal_digest','expires_at','proposal'})
        proposal=result['proposal']
        if (proposal.get('schema')!='production-workflow-review.v1' or proposal.get('purpose')!=PURPOSE
                or proposal.get('owner')!={'tenant':p.tenant,'subject':p.subject} or proposal.get('target')!=requested
                or digest(proposal)!=result['proposal_digest'] or self.service.clock()>=result['expires_at']):fail('current_workflow_upload_consent_required',403)
        originals(proposal['originals'])
        if reference is not None and (result['reference'],result['proposal_digest'])!=(reference,proposal_digest):fail('workflow_upload_authorization_changed',403)
        return result
    def link(self,p,current,intent_id,key):
        service=self.service;access=service.access.for_principal(p,PURPOSE)
        reference=current['reference'];action='workflow_upload_intent:'+intent_id
        value=digest({'authorization_reference':reference,'proposal_digest':current['proposal_digest'],'intent':key})
        with service.store.transaction() as db:
            row=db.execute("SELECT p.*,d.reference FROM pending p JOIN decisions d ON d.review_id=p.id WHERE d.reference=? AND d.decision='approve'",(reference,)).fetchone()
            if row is None or row['purpose']!=PURPOSE:fail('workflow_upload_consent_audit_missing',403)
            service._live_access(row,access)
            old=db.execute('SELECT payload_digest FROM audit WHERE review_id=? AND action=?',(row['id'],action)).fetchone()
            if old is not None and old[0]!=value:fail('workflow_upload_consent_audit_conflict')
            if old is None:db.execute('INSERT INTO audit(review_id,action,actor,client_id,created,payload_digest) VALUES(?,?,?,?,?,?)',
                (row['id'],action,access.actor,access.client_id,service._now(),value))
    def for_intent(self,p,intent_id,key,ref):
        service=self.service;access=service.access.for_principal(p,PURPOSE)
        action='workflow_upload_intent:'+intent_id
        with service.store.read() as db:
            rows=db.execute("SELECT p.target_json,d.reference,a.payload_digest FROM pending p JOIN decisions d ON d.review_id=p.id JOIN audit a ON a.review_id=p.id WHERE p.tenant=? AND p.subject=? AND p.client_id=? AND p.session_hash=? AND p.purpose=? AND d.decision='approve' AND a.action=? ORDER BY a.created DESC,p.id DESC LIMIT 32",(p.tenant,p.subject,access.client_id,access.session_hash,PURPOSE,action)).fetchall()
        for row in rows:
            try:
                current=self.current(p,json.loads(row['target_json']))
                if current['reference']!=row['reference'] or not any(all(r.get(k)==v for k,v in ref.items()) for r in current['proposal']['originals']):continue
                expected=digest({'authorization_reference':current['reference'],'proposal_digest':current['proposal_digest'],'intent':key})
                if row['payload_digest']!=expected:fail('workflow_upload_consent_audit_conflict')
                return current
            except Exception as error:
                if getattr(error,'code','')=='workflow_upload_consent_audit_conflict':raise
        fail('current_workflow_upload_consent_audit_required',403)
