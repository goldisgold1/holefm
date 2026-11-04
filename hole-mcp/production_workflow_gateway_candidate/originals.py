"""Fixed native Vault and collected-ledger originals, no caller path/URL."""
from contextlib import contextmanager
import hashlib
import json
import os
import re
import stat

from generation_candidate.batch_mcp.engine import BatchError
from .storage import existing_file
from .validation import digest

OUTPUT=re.compile(r'^output_(job_[a-f0-9]{32})$')
MIMES={'image/png','image/jpeg','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/flac'}
REF_FIELDS={'native_asset_id','sha256','bytes','mime','kind','metadata_revision'}


class VaultPrincipalOriginals:
    """Bind the concrete fixed private child to an authenticated principal."""
    def __init__(self,port,proof):self.port,self.proof=port,proof
    def open_original(self,p,native_asset_id):
        identity=self.proof.identity('generation_vault_asset_detail')
        if (identity['tenant'],identity['subject'])!=(p.tenant,p.subject):raise BatchError('native_original_owner_mismatch')
        return self.port.open_original(identity,native_asset_id)
    def asset(self,p,native_asset_id):
        handle=self.open_original(p,native_asset_id)
        def chunks():
            try:yield from handle.chunks()
            finally:handle.close()
        return handle.receipt['mime'],chunks()


class LedgerOriginals:
    """Read only an exact owned collected output through its durable hash."""
    def __init__(self,engine,owner_resolver,*,enabled=False,max_bytes=512*1024*1024):
        self.engine,self.resolve,self.enabled,self.max_bytes=engine,owner_resolver,enabled,max_bytes
        if type(enabled) is not bool or type(max_bytes) is not int or not 1<=max_bytes<=512*1024*1024:raise ValueError('bounded_ledger_original_configuration_required')

    def _row(self,p,asset_id):
        if not self.enabled:raise BatchError('ledger_original_reader_disabled')
        fresh=self.resolve(p,{'production.read','generation.read'})
        if (fresh.tenant,fresh.subject,fresh.owner,fresh.role)!=('main',p.subject,'Vincent','owner'):raise BatchError('ledger_original_not_found')
        found=OUTPUT.fullmatch(asset_id)
        if found is None:raise BatchError('ledger_original_not_found')
        with self.engine._read() as db:
            job=self.engine._job(db,p,found[1]);batch=self.engine._batch(db,p,job['batch_id'])
            rows=db.execute('SELECT ja.ordinal,a.sha256,a.size,a.mime FROM job_assets ja JOIN assets a ON a.tenant=? AND a.subject=? AND a.sha256=ja.sha256 WHERE ja.job_id=? ORDER BY ja.ordinal LIMIT 9',
                (p.tenant,p.subject,job['id'])).fetchall()
        if (job['state'] not in {'qa_pending','qa_pass','qa_fail'} or len(rows)!=1 or rows[0]['ordinal']!=0 or
                not job['resolved_fingerprint'] or rows[0]['mime'] not in MIMES or not 1<=rows[0]['size']<=self.max_bytes):
            raise BatchError('single_collected_workflow_original_required')
        row=dict(rows[0]);row.update(job_id=job['id'],batch_id=job['batch_id'],state=job['state'])
        fixed={'job_id':job['id'],'batch_id':job['batch_id'],'batch_digest':batch['digest'],
               'request_fingerprint':job['resolved_fingerprint'],'provider_task_id':job['provider_task_id'],
               'asset_sha256':row['sha256'],'mime':row['mime'],'bytes':row['size']}
        # Do not include state/revision/qa_report, which change when this same
        # exact output's accepted QA is attached to its originating job.
        row['metadata_revision']=digest(fixed)
        return row

    def open_original(self,p,asset_id):
        row=self._row(p,asset_id)
        path=existing_file(self.engine.assets.root/self.engine.assets.partition(p.tenant,p.subject)/row['sha256'])
        flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0)
        fd=os.open(path,flags)
        try:
            original=os.fstat(fd)
            if not stat.S_ISREG(original.st_mode) or original.st_nlink!=1 or original.st_size!=row['size']:raise BatchError('ledger_original_changed')
            hashed=hashlib.sha256()
            while True:
                chunk=os.read(fd,256*1024)
                if not chunk:break
                hashed.update(chunk)
            if hashed.hexdigest()!=row['sha256']:raise BatchError('ledger_original_hash_changed')
            os.lseek(fd,0,os.SEEK_SET)
            latest=self._row(p,asset_id)
            if latest['metadata_revision']!=row['metadata_revision']:raise BatchError('ledger_original_changed')
        except BaseException:os.close(fd);raise
        reader=self
        class Original:
            receipt={'schema':'native-vault-original.v1','tenant':p.tenant,'subject':p.subject,'user_id':p.subject[5:],
                'native_asset_id':asset_id,'sha256':row['sha256'],'bytes':row['size'],'mime':row['mime'],
                'kind':row['mime'].split('/')[0],'metadata_revision':row['metadata_revision'],
                'original_bytes_verified':True,'ownership_verified':True,'provider_called':False,'upload_authorized':False,
                'provenance':'recorded_owner_batch_output','duration_seconds':None,'duration_verified':False}
            closed=False
            consumed=False
            def close(self):
                if not self.closed:self.closed=True;os.close(fd)
            def chunks(self):
                if self.closed or self.consumed:raise BatchError('ledger_original_stream_consumed')
                self.consumed=True;size=0;hashed=hashlib.sha256()
                try:
                    while True:
                        current=reader._row(p,asset_id)
                        if current['metadata_revision']!=row['metadata_revision']:raise BatchError('ledger_original_changed')
                        chunk=os.read(fd,64*1024)
                        if not chunk:break
                        size+=len(chunk)
                        if size>row['size']:raise BatchError('ledger_original_changed')
                        hashed.update(chunk);yield chunk
                    final=os.fstat(fd);present=path.stat()
                    if (size!=row['size'] or hashed.hexdigest()!=row['sha256'] or
                        (original.st_dev,original.st_ino,original.st_size,original.st_mtime_ns)!=(final.st_dev,final.st_ino,final.st_size,final.st_mtime_ns) or
                        (present.st_dev,present.st_ino)!=(original.st_dev,original.st_ino)):
                        raise BatchError('ledger_original_changed')
                    reader._row(p,asset_id)
                finally:self.close()
        return Original()


class WorkflowOriginals:
    def __init__(self,vault,outputs):self.vault,self.outputs=vault,outputs
    def open_original(self,p,native_asset_id):
        return (self.outputs if OUTPUT.fullmatch(native_asset_id) else self.vault).open_original(p,native_asset_id)
    def describe(self,p,native_asset_id):
        handle=self.open_original(p,native_asset_id)
        try:return {k:handle.receipt[k] for k in REF_FIELDS}
        finally:handle.close()
    def asset(self,p,native_asset_id):
        handle=self.open_original(p,native_asset_id)
        def chunks():
            try:yield from handle.chunks()
            finally:handle.close()
        return handle.receipt['mime'],chunks()


class AcceptedOutputOriginals:
    """Upload-only proof; a QA preview's pending bytes grant no transfer."""
    def __init__(self,ledger_originals):self.outputs=ledger_originals

    def _accepted(self,p,native_asset_id):
        row=self.outputs._row(p,native_asset_id)
        with self.outputs.engine._read() as db:job=self.outputs.engine._job(db,p,row['job_id'])
        if row['state']!='qa_pass' or not job['qa_report']:raise BatchError('accepted_intermediate_output_required')
        report=self.outputs.engine.authority.qa_report(p,job['qa_report'])
        if (report['request_fingerprint']!=job['resolved_fingerprint'] or report['asset_sha256']!=row['sha256'] or
                report['verdict']!='PASS' or report['decision']!='ACCEPT_OUTPUT'):
            raise BatchError('current_intermediate_output_acceptance_required')
        row['ledger_row_digest']=digest({'metadata_revision':row['metadata_revision'],'qa_reference':job['qa_report'],
                                       'qa_report_digest':digest(report)})
        return row

    def open_original(self,p,native_asset_id):
        accepted=self._accepted(p,native_asset_id)
        handle=self.outputs.open_original(p,native_asset_id);source=self
        class Accepted:
            receipt={**handle.receipt,'schema':'trusted-batch-output-original.v1','accepted':True,
                     'ledger_row_digest':accepted['ledger_row_digest']}
            def close(self):handle.close()
            def chunks(self):
                try:
                    if source._accepted(p,native_asset_id)['ledger_row_digest']!=accepted['ledger_row_digest']:
                        raise BatchError('intermediate_output_acceptance_changed')
                    yield from handle.chunks()
                    if source._accepted(p,native_asset_id)['ledger_row_digest']!=accepted['ledger_row_digest']:
                        raise BatchError('intermediate_output_acceptance_changed')
                finally:handle.close()
        return Accepted()
