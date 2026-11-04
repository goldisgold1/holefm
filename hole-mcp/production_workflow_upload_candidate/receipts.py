"""Concrete RO upload receipt and immutable existing-audit provenance factory."""
from contextlib import closing
import copy
import json
import time
from production_bootstrap_candidate.uploads import RecordedUploadReceipts
from production_approval_candidate.contracts import canonical,digest,identifier,sha
from .contracts import PURPOSE,fail

class WorkflowUploadReceipts(RecordedUploadReceipts):
    def __init__(self,runtime):
        self.runtime=runtime
        super().__init__(runtime.journal,None,runtime.access.receipt_proof,runtime.pins,
            operator_hosts=runtime.hosts,enabled=runtime.enabled,clock=runtime.service.clock)
    def _material(self,p,native_asset_id,original_sha256):
        if self.enabled is not True:fail('workflow_upload_receipts_disabled')
        identifier(native_asset_id);sha(original_sha256)
        r=self.runtime;proof=self.identity(p);source=self.pins()
        key={k:proof[k] for k in ('tenant','subject','client_id','grant_hash','session_hash')};key.update(native_asset_id=native_asset_id,sha256=original_sha256)
        intent_id='upintent_'+digest(key)
        with closing(self._read()) as db:
            row=db.execute("SELECT i.*,r.state,r.material_json AS result_json,r.material_digest AS result_digest FROM upload_intents i JOIN upload_results r ON r.intent_id=i.id WHERE i.id=? AND i.tenant=? AND i.subject=? AND length(i.material_json)<16000 AND length(r.material_json)<16000",(intent_id,p.tenant,p.subject)).fetchone()
            if row is None or row['state']!='committed':fail('trusted_workflow_upload_receipt_missing',409)
            try:
                intent,record=json.loads(row['material_json']),json.loads(row['result_json'])
                if digest(intent)!=row['material_digest'] or digest(record)!=row['result_digest'] or canonical(intent)!=row['material_json'] or canonical(record)!=row['result_json']:raise ValueError()
                if set(intent)!=set(key)|{'schema','proof','bytes','mime','source_digest','started_ms'} or set(record)!=set(key)|{'schema','intent_id','proof','bytes','mime','provider','url','source_digest','completed_ms','expires_at_ms'}:raise ValueError()
                if intent['schema']!='native-original-upload-intent.v1' or record['schema']!='native-original-upload.v1' or record['intent_id']!=intent_id or record['provider']!='wavespeed':raise ValueError()
                if any(row[k]!=v or record[k]!=v or intent[k]!=v for k,v in key.items()) or intent['proof']!=proof or record['proof']!=proof or record['source_digest']!=source or intent['source_digest']!=source:raise ValueError()
                if (intent['bytes'],intent['mime'])!=(record['bytes'],record['mime']) or not intent['started_ms']<=record['completed_ms']<=self.clock()*1000:raise ValueError()
                if not self.clock()*1000<record['expires_at_ms']<=min(proof['expires_at_ms'],record['completed_ms']+6*3600*1000):raise ValueError()
                audit=db.execute('SELECT event,payload_digest FROM upload_audit WHERE intent_id=? ORDER BY sequence',(intent_id,)).fetchall()
                if [(v[0],v[1]) for v in audit]!=[('intent',digest(intent)),('committed',digest(record))]:raise ValueError()
            except (TypeError,ValueError,KeyError):fail('workflow_upload_receipt_integrity_failed')
        self.hosts.destination(record['url'])
        subset={'native_asset_id':native_asset_id,'sha256':original_sha256,'mime':record['mime'],'bytes':record['bytes']}
        current=r.consent.for_intent(p,intent_id,key,subset)
        ref=next(ref for ref in current['proposal']['originals'] if all(ref.get(k)==v for k,v in subset.items()))
        origin=r._check_original(p,ref,consume=True)
        # Hashing may take time. Revalidate exact authority and browser consent
        # after the complete stream, immediately before releasing the URL.
        if self.identity(p)!=proof or self.pins()!=source:fail('workflow_upload_authority_changed',403)
        r.consent.current(p,current['proposal']['target'],current['reference'],current['proposal_digest'])
        return record,intent_id,current,ref,origin,key
    def receipt(self,p,native_asset_id,original_sha256):
        record,intent_id,current,ref,origin,key=self._material(p,native_asset_id,original_sha256)
        return {'schema':'verified-workflow-upload.v1','reference':intent_id,'provider':'wavespeed',**copy.deepcopy(ref),
            'url':record['url'],'expires_at':min(record['expires_at_ms']/1000,current['expires_at']),
            'authorization_reference':current['reference'],'proposal_digest':current['proposal_digest'],
            'original_bytes_verified':True,'ownership_verified':True}
    def record_input_provenance(self,p,native_asset_id,original_sha256):
        r=self.runtime
        with r.admission():
            record,intent_id,current,ref,origin,key=self._material(p,native_asset_id,original_sha256)
            material={'schema':'workflow-upload-input-provenance.v1','tenant':p.tenant,'subject':p.subject,
                'original':copy.deepcopy(ref),'original_receipt_digest':digest(origin),'upload_intent_id':intent_id,
                'upload_receipt_digest':digest(record),'authorization_reference':current['reference'],
                'proposal_digest':current['proposal_digest'],'source_digest':self.pins()}
            action='workflow_input_provenance:'+native_asset_id+':'+original_sha256
            value=digest(material);service=r.service;access=service.access.for_principal(p,PURPOSE)
            with service.store.transaction() as db:
                row=db.execute("SELECT p.* FROM pending p JOIN decisions d ON d.review_id=p.id WHERE d.reference=? AND d.decision='approve'",(current['reference'],)).fetchone()
                if row is None:fail('workflow_upload_consent_audit_missing',403)
                service._live_access(row,access)
                prior=db.execute('SELECT payload_digest FROM audit WHERE review_id=? AND action=?',(row['id'],action)).fetchone()
                if prior is not None and prior[0]!=value:fail('workflow_input_provenance_conflict')
                if prior is None:db.execute('INSERT INTO audit(review_id,action,actor,client_id,created,payload_digest) VALUES(?,?,?,?,?,?)',
                    (row['id'],action,access.actor,access.client_id,service._now(),value))
            return {**material,'reference':'wfinput_'+value,'audit_recorded':True,'provider_calls':0}
