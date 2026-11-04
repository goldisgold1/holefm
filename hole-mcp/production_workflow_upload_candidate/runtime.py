"""Generic original transfer over the frozen original-request supervision model."""
import base64
import copy
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid

from production_runtime_candidate.runtime import OriginalRequestRuntime
from production_approval_candidate.contracts import canonical,digest
from production_provider_candidate.originals import NativeOriginals
from production_admission_candidate.native_admission import held_for
from production_workflow_review_candidate.review import WorkflowReviewService
from .contracts import PURPOSE,CHUNK,MIMES,target,closed,checked_receipt,fail
from .consent import WorkflowConsent

HERE=Path(__file__).resolve().parent

class WorkflowOriginalRuntime(OriginalRequestRuntime):
    def __init__(self,access,review_service,source_pins,originals,**configuration):
        if configuration.get('enabled') is True:source_pins()
        super().__init__(access,review_service,source_pins,**configuration)
        self.originals=originals;self.consent=WorkflowConsent(review_service,source_pins)
        from .receipts import WorkflowUploadReceipts
        self.receipts=WorkflowUploadReceipts(self)
    def _ready(self):
        super()._ready()
        if type(self.service)is not WorkflowReviewService or self.service.native_access is not self.access:fail('actual_existing_workflow_review_required')
        if self.service.store.admission is not self.admission:fail('review_and_upload_shared_admission_required')
        if not 1<=len(self.hosts)<=16:fail('reviewed_workflow_upload_hosts_required')
        if sys.platform=='linux':
            with self.admission():
                if not held_for(self.native_root):fail('actual_shared_native_runtime_admission_required')
        if self.originals is None:fail('owned_workflow_original_reader_missing')
        self.receipts._validate_schema()
    def _worker(self):return HERE/'runtime_worker.mjs'
    def _spawn(self,environment):
        if sys.platform!='linux':fail('production_runtime_requires_linux_parent_death_guard')
        node=shutil.which('node')
        if node is None:fail('reviewed_node_runtime_missing')
        return subprocess.Popen([sys.executable,'-I','-B',str(HERE/'child_exec.py'),str(os.getpid()),str(Path(node).resolve()),str(self._worker())],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',env=environment)
    def prepare(self,authorization,requested,request_id):
        self._ready();target(requested)
        with self.access.bind(authorization) as incoming:return self.service.prepare(self._principal(incoming),PURPOSE,requested,request_id)
    def _configuration(self,p,proposal):
        result=super()._configuration(p,proposal);result['schema']='workflow-original-request.v1'
        return result
    def execute(self,authorization,requested):
        self._ready();target(requested)
        with self.access.bind(authorization) as incoming:
            p=self._principal(incoming)
            with self.admission():current=self.consent.current(p,requested);configuration=self._configuration(p,current['proposal'])
            return self._run_workflow(p,requested,configuration,current)
    def _check_original(self,p,ref,*,consume=False):
        handle=self.originals.open(p,ref)
        try:
            receipt=copy.deepcopy(checked_receipt(p,ref,handle.receipt))
            if consume:
                hashed=hashlib.sha256();size=0
                for raw in handle.chunks():
                    self.access.for_principal(p)
                    if not isinstance(raw,bytes) or not 1<=len(raw)<=1024*1024:fail('bounded_owned_original_stream_required')
                    size+=len(raw)
                    if size>ref['bytes']:fail('workflow_original_changed')
                    hashed.update(raw)
                if size!=ref['bytes'] or hashed.hexdigest()!=ref['sha256']:fail('workflow_original_changed')
            self.access.for_principal(p);return receipt
        finally:handle.close()
    def read_upload_receipt(self,p,native_asset_id,sha256):
        self._ready();return self.receipts.receipt(p,native_asset_id,sha256)
    def record_input_provenance(self,p,native_asset_id,sha256):
        self._ready();return self.receipts.record_input_provenance(p,native_asset_id,sha256)
    def _run_workflow(self,p,requested,configuration,initial):
        self.pins();reference,proposal_digest=initial['reference'],initial['proposal_digest']
        allowed={'PATH','SYSTEMROOT','WINDIR','SYSTEMDRIVE','PATHEXT','COMSPEC','LANG','LC_ALL','TZ','TEMP','TMP'}
        environment={k:v for k,v in os.environ.items() if k.upper()in allowed}
        child=self._spawn(environment);messages=queue.Queue(maxsize=4);stopped=threading.Event()
        def reader():
            try:
                while not stopped.is_set():
                    raw=child.stdout.readline(32769)
                    while not stopped.is_set():
                        try:messages.put(raw,timeout=.1);break
                        except queue.Full:pass
                    if not raw or len(raw.encode())>32768:return
            except Exception:
                try:messages.put('',timeout=.1)
                except queue.Full:pass
        thread=threading.Thread(target=reader,daemon=True);thread.start()
        lease=manager=cursor=None;events=checks=admissions=0;deadline=time.monotonic()+self.deadline
        selected={r['native_asset_id']:r for r in configuration['originals']}
        event_limit=sum((r['bytes']+CHUNK-1)//CHUNK for r in selected.values())+8192
        def reply(mid,value):child.stdin.write(canonical({'id':mid,'ok':True,'data':value})+'\n');child.stdin.flush()
        def fresh():return self.consent.current(p,requested,reference,proposal_digest)
        def asset_message(message):
            closed(message,{'id','op','native_user_id','native_asset_id','sha256'})
            if message['native_user_id']!=p.subject[5:]:fail('workflow_upload_owner_mismatch',403)
            ref=selected.get(message['native_asset_id'])
            if ref is None or ref['sha256']!=message['sha256']:fail('workflow_upload_original_mismatch',403)
            return ref
        def descriptor(ref):return {'id':ref['native_asset_id'],'userId':p.subject[5:],'mime':ref['mime'],'ext':MIMES[ref['mime']],'size':ref['bytes']}
        def next_bytes(handle,ref):
            hashed=hashlib.sha256();total=0
            for raw in handle.chunks():
                if not isinstance(raw,bytes) or not 1<=len(raw)<=1024*1024:fail('bounded_owned_original_stream_required')
                for start in range(0,len(raw),CHUNK):
                    value=raw[start:start+CHUNK];total+=len(value)
                    if total>ref['bytes']:fail('workflow_original_changed')
                    hashed.update(value);yield value
            if total!=ref['bytes'] or hashed.hexdigest()!=ref['sha256']:fail('workflow_original_changed')
        try:
            child.stdin.write(canonical(configuration)+'\n');child.stdin.flush()
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0:fail('workflow_upload_deadline_uncertain',504)
                try:raw=messages.get(timeout=min(.5,remaining))
                except queue.Empty:
                    if child.poll()is not None:fail('workflow_upload_reply_lost_uncertain')
                    continue
                if not raw or len(raw.encode())>32768:fail('workflow_upload_reply_lost_uncertain')
                events+=1
                if events>event_limit:fail('workflow_upload_protocol_bound')
                try:message=json.loads(raw)
                except Exception:fail('workflow_upload_protocol_invalid')
                if not isinstance(message,dict) or type(message.get('id'))is not int or message['id']!=events:fail('workflow_upload_protocol_invalid')
                mid=message['id'];op=message.get('op')
                if op=='complete':
                    closed(message,{'id','op','result'})
                    if lease is not None or cursor is not None:fail('workflow_upload_protocol_invalid')
                    result=message['result'];closed(result,{'schema','originals','provider_upload_calls','paid_generation_calls'})
                    if (result['schema']!='workflow-original-results.v1' or result['originals']!=configuration['originals']
                            or type(result['provider_upload_calls'])is not int or not 0<=result['provider_upload_calls']<=len(selected)
                            or type(result['paid_generation_calls'])is not int or result['paid_generation_calls']!=0):fail('workflow_upload_result_invalid')
                    with self.admission():self.pins();fresh()
                    self.last_metrics={'fresh_original_proof_checks':checks,'admissions':admissions,'events':events,
                        'bearer_in_child_configuration':False,'raw_original_paths_in_child':False,'paid_generation_calls':0}
                    return {**result,'authorization_reference':reference,'proposal_digest':proposal_digest,
                        'server_time':datetime.now(timezone.utc).isoformat(),'provider_observed_at':None}
                if op=='error':closed(message,{'id','op'});fail('workflow_original_upload_held')
                if op=='admission_enter':
                    closed(message,{'id','op'})
                    if lease is not None:fail('workflow_upload_admission_invalid')
                    manager=self.admission();manager.__enter__()
                    if not self.held_check() or sys.platform=='linux' and not held_for(self.native_root):fail('shared_native_runtime_admission_missing')
                    lease='lease_'+uuid.uuid4().hex;admissions+=1;reply(mid,{'schema':'native-parent-admission.v1','phase':'entered','lease':lease})
                elif op in {'admission_check','admission_leave'}:
                    closed(message,{'id','op','lease'})
                    if not lease or message['lease']!=lease or not self.held_check() or sys.platform=='linux' and not held_for(self.native_root):fail('workflow_upload_admission_invalid')
                    with self.admission():self.pins()
                    held=lease
                    if op=='admission_leave':manager.__exit__(None,None,None);manager=lease=None
                    reply(mid,{'schema':'native-parent-admission.v1','phase':'left' if op.endswith('leave') else 'held','lease':held})
                elif op=='current_proof':
                    ref=asset_message(message)
                    with self.admission():
                        current=fresh();proof=self.access.upload_proof(p.subject[5:]);checks+=1
                        key={k:proof[k] for k in ('tenant','subject','client_id','grant_hash','session_hash')};key.update(native_asset_id=ref['native_asset_id'],sha256=ref['sha256'])
                        self.consent.link(p,current,'upintent_'+digest(key),key)
                        self.access.upload_proof(p.subject[5:]);reply(mid,proof)
                elif op=='original_open':
                    ref=asset_message(message)
                    if cursor is not None:fail('one_workflow_original_stream_required')
                    with self.admission():
                        fresh();handle=self.originals.open(p,ref)
                        try:checked_receipt(p,ref,handle.receipt);self.access.upload_proof(p.subject[5:])
                        except BaseException:handle.close();raise
                        cursor=(ref,handle,iter(next_bytes(handle,ref)));reply(mid,descriptor(ref))
                elif op=='original_next':
                    ref=asset_message(message)
                    if cursor is None or cursor[0]!=ref:fail('exact_workflow_original_stream_required')
                    self.access.upload_proof(p.subject[5:])
                    if self.service.clock()>=initial['expires_at']:fail('workflow_upload_consent_expired',403)
                    try:chunk=next(cursor[2]);reply(mid,{'done':False,'base64':base64.b64encode(chunk).decode()})
                    except StopIteration:cursor[1].close();cursor=None;reply(mid,{'done':True,'base64':''})
                elif op=='original_check':
                    ref=asset_message(message)
                    with self.admission():
                        fresh();self._check_original(p,ref);self.access.upload_proof(p.subject[5:]);reply(mid,descriptor(ref))
                else:fail('workflow_upload_operation_forbidden')
        finally:
            stopped.set()
            if child.poll()is None:child.kill()
            try:child.wait(timeout=3)
            except Exception:pass
            if cursor is not None:
                try:cursor[2].close()
                finally:cursor[1].close()
            if manager is not None:manager.__exit__(None,None,None)
            thread.join(timeout=.5)
            for stream in (child.stdin,child.stdout):
                if stream is not None:stream.close()
