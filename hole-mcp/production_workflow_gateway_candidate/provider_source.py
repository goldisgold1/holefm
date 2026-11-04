"""Actual private ledger/input-receipt binding for the Studio transport.

URL strings exist only in server-owned upload receipts and recorded provider
observations. The public catalog exposes IDs/hashes. No method accepts a URL
from an MCP argument or creates a provider upload as an incidental read.
"""
from contextvars import ContextVar
import json

from generation_candidate.batch_mcp.engine import BatchError
from production_media_candidate.media_pipeline.download import OwnerContext, RecordedArtifact, MediaDownloader
from production_media_candidate.media_pipeline.policy import ExactHosts
from .validation import canonical, digest


class LedgerStudioSource:
    def __init__(self, engine, authority, uploads, principal, studio_plan_id, *, operator_hosts=(),
                 downloader_enabled=False, resolver=None, connector=None):
        self.engine,self.authority,self.uploads,self.p,self.plan_id=engine,authority,uploads,principal,studio_plan_id
        self.hosts=ExactHosts(operator_hosts)
        self._collection=ContextVar('studio-recorded-artifact-'+str(id(self)),default=None)
        self.downloader=MediaDownloader(self,operator_hosts=operator_hosts,enabled=downloader_enabled,
                                       resolver=resolver,connector=connector)

    def assert_current(self,p,studio_plan_id,scope):
        if (p.tenant,p.subject,studio_plan_id)!=(self.p.tenant,self.p.subject,self.plan_id):raise BatchError('studio_provider_owner_mismatch')
        self.authority.owner(p,scope)
        with self.authority.inspect(p,studio_plan_id):pass

    def native_job(self,p,studio_plan_id,key):
        self.assert_current(p,studio_plan_id,'generation.run')
        snapshot=self.authority.snapshot(p,studio_plan_id)
        rows=[j for j in snapshot['jobs'] if j['key']==key]
        if len(rows)!=1:raise BatchError('owned_studio_job_required')
        return rows[0]

    def _task(self,p,task_id,needs_result=False,*,full_native_check=True):
        if full_native_check:self.assert_current(p,self.plan_id,'generation.run')
        else:self.authority.owner(p,'generation.run')
        with self.engine._read() as db:
            rows=db.execute('SELECT j.*,b.snapshot FROM jobs j JOIN batches b ON b.id=j.batch_id WHERE j.tenant=? AND j.subject=? AND j.provider_task_id=? LIMIT 2',
                (p.tenant,p.subject,task_id)).fetchall()
        if len(rows)!=1:raise BatchError('exact_recorded_studio_task_required')
        row=dict(rows[0]);request=json.loads(row['request']);snapshot=json.loads(row['snapshot'])
        if (request.get('provider')!='wavespeed' or 'studio' not in request or snapshot['native_plan_id']!=self.plan_id or
                needs_result and row['state'] not in {'result_ready','qa_pending','qa_pass','qa_fail'}):
            raise BatchError('exact_recorded_studio_task_required')
        return row

    def assert_recorded_task(self,p,studio_plan_id,task_id):
        if studio_plan_id!=self.plan_id:raise BatchError('studio_provider_owner_mismatch')
        self._task(p,task_id)

    def recorded_model(self,p,task_id):
        return json.loads(self._task(p,task_id)['request'])['model']

    def assert_accepted_output(self,p,studio_plan_id,parent,sha256):
        self.assert_current(p,studio_plan_id,'generation.run')
        with self.engine._read() as db:
            rows=db.execute("SELECT j.id,j.batch_id,a.sha256,b.snapshot FROM jobs j JOIN batches b ON b.id=j.batch_id JOIN job_assets a ON a.job_id=j.id AND a.ordinal=0 WHERE j.tenant=? AND j.subject=? AND j.local_key=? AND j.state='qa_pass' LIMIT 128",
                (p.tenant,p.subject,parent)).fetchall()
        matches=[r for r in rows if json.loads(r['snapshot'])['native_plan_id']==self.plan_id and r['sha256']==sha256]
        if len(matches)!=1:raise BatchError('exact_accepted_studio_parent_required')
        self.engine.assets.verify(p.tenant,p.subject,sha256)
        return dict(matches[0])

    def _uploaded(self,p,native_asset_id,sha256):
        if self.uploads is None:raise BatchError('explicit_workflow_original_upload_receipt_required')
        receipt=self.uploads.receipt(p,native_asset_id,sha256)
        # The concrete upload reader checks current exact original-consent
        # receipt, owned bytes and immutable provider transfer journal.
        url=receipt['url'] if isinstance(receipt,dict) else receipt.url
        self.hosts.destination(url)
        return url

    def upload_reference(self,p,studio_plan_id,native_asset_id,sha256):
        self.assert_current(p,studio_plan_id,'generation.run')
        with self.authority.inspect(p,studio_plan_id) as record:
            rows=[x for x in record['dag']['owned_assets'] if x['native_asset_id']==native_asset_id and x['sha256']==sha256]
            if len(rows)!=1:raise BatchError('owned_studio_original_required')
        return self._uploaded(p,native_asset_id,sha256)

    def output_reference(self,p,studio_plan_id,parent,sha256):
        row=self.assert_accepted_output(p,studio_plan_id,parent,sha256)
        return self._uploaded(p,'output_'+row['id'],sha256)

    def assert_submission(self,p,studio_plan_id,intent_id,prepared):
        self.assert_current(p,studio_plan_id,'generation.run')
        with self.engine._read() as db:
            rows=db.execute('SELECT j.*,b.snapshot FROM jobs j JOIN batches b ON b.id=j.batch_id WHERE j.tenant=? AND j.subject=? AND j.intent_id=? LIMIT 2',
                (p.tenant,p.subject,intent_id)).fetchall()
            if len(rows)!=1:raise BatchError('exact_studio_dispatch_intent_required')
            row=rows[0]
            if (row['state']!='submitting' or json.loads(row['snapshot'])['native_plan_id']!=self.plan_id or
                    not row['prepared'] or canonical(json.loads(row['prepared']))!=canonical(prepared) or not row['authorization']):
                raise BatchError('exact_studio_dispatch_intent_required')
            resolved=self.engine._resolved(db,p,row)
        if resolved is None or prepared['request_digest']!=digest(resolved) or prepared['model']!=resolved['model']:
            raise BatchError('exact_studio_dispatch_payload_required')
        if not self.engine.authority.still_authorized(p,json.loads(row['authorization'])):raise BatchError('exact_studio_dispatch_authorization_revoked')

    def record_artifact(self,p,studio_plan_id,task_id,ordinal,url):
        self.assert_recorded_task(p,studio_plan_id,task_id)
        if type(ordinal) is not int or not 0<=ordinal<=7:raise BatchError('studio_artifact_ordinal_invalid')
        self.hosts.destination(url)
        # The shared engine atomically records these fixed provider observations
        # in jobs.artifacts. Their values never enter public status/results.
        return url

    def reference(self,p,task_id,handle,*,full_native_check=True):
        row=self._task(p,task_id,True,full_native_check=full_native_check);artifacts=json.loads(row['artifacts'])
        if not isinstance(artifacts,list) or artifacts.count(handle)!=1:raise BatchError('recorded_studio_artifact_required')
        self.hosts.destination(handle)
        ordinal=artifacts.index(handle)
        return RecordedArtifact('artifact_'+digest({'owner':[p.tenant,p.subject],'task':task_id,'ordinal':ordinal,'url':handle}),
                                p.tenant,p.subject,'wavespeed',task_id,ordinal,handle)

    def resolve(self,owner,artifact_id):
        current=self._collection.get()
        if (owner.tenant,owner.subject)!=(self.p.tenant,self.p.subject) or current is None or current.artifact_id!=artifact_id:
            raise BatchError('recorded_studio_artifact_required')
        fresh=self.reference(self.p,current.provider_task_id,current.url)
        if fresh!=current:raise BatchError('recorded_studio_artifact_changed')
        return fresh

    def download_recorded(self,p,studio_plan_id,task_id,handle):
        self.assert_current(p,studio_plan_id,'generation.run')
        artifact=self.reference(p,task_id,handle)
        marker=self._collection.set(artifact)
        try:download=self.downloader.open(OwnerContext(p.tenant,p.subject),artifact.artifact_id)
        finally:self._collection.reset(marker)
        def chunks():
            # Hold one real native source/fence guard through the stream.
            # Every chunk still freshly checks original owner/grant and exact
            # recorded artifact/host. Full native subprocess recompilation per
            # 64KiB chunk is neither an extra authorization nor bounded I/O.
            with self.authority.inspect(p,studio_plan_id),download:
                for chunk in download:
                    self.reference(p,task_id,handle,full_native_check=False)
                    yield chunk
                self.reference(p,task_id,handle,full_native_check=False)
        return download.mime,chunks()
