"""Hash-bound observation drafts and actual bounded technical media probes.

Draft observations remain untrusted until a separate browser review accepts
the exact source and output. No tool field is treated as a human decision.
"""
from contextlib import contextmanager
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import time

from generation_candidate.batch_mcp.engine import BatchError
from .storage import existing_file, readonly
from .validation import canonical, digest

SCHEMA="""
CREATE TABLE inspection_meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO inspection_meta VALUES('schema','workflow-inspection-drafts.v1');
CREATE TABLE inspection_drafts(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,client_id TEXT,
 job_id TEXT,revision INTEGER,request_id TEXT,request_digest TEXT,source_digest TEXT,packet TEXT,
 UNIQUE(tenant,subject,client_id,request_id),UNIQUE(tenant,subject,job_id,revision));
CREATE TABLE inspection_audit(id INTEGER PRIMARY KEY,draft_id TEXT,actor TEXT,client_id TEXT,action TEXT,created REAL);
"""+'\n'.join('CREATE TRIGGER '+t+'_no_'+op.lower()+' BEFORE '+op+' ON '+t+" BEGIN SELECT RAISE(ABORT,'immutable'); END;" for t in ['inspection_meta','inspection_drafts','inspection_audit'] for op in ['UPDATE','DELETE'])


class MediaProbe:
    def __init__(self,engine,*,ffprobe_binary=None,ffprobe_sha256=None,enabled=False):
        self.engine,self.binary,self.expected,self.enabled=engine,ffprobe_binary,ffprobe_sha256,enabled
    def inspect(self,p,ref):
        if self.enabled is not True:raise BatchError('workflow_media_probe_disabled')
        path=existing_file(self.engine.assets.verify(p.tenant,p.subject,ref['sha256']))
        mime=ref['mime']
        if mime.startswith('image/'):
            from PIL import Image
            with Image.open(path) as image:
                width,height=image.size
                if image.format not in {'PNG','JPEG','WEBP'} or not 0<width*height<=64000000:raise BatchError('bounded_workflow_image_required')
                image.verify()
            duration_ms=0
        elif mime in {'video/mp4','video/webm'}:
            binary=existing_file(self.binary)
            if hashlib.sha256(binary.read_bytes()).hexdigest()!=self.expected:raise BatchError('reviewed_ffprobe_binary_required')
            fmt='mov' if mime=='video/mp4' else 'matroska,webm'
            args=[str(binary),'-v','error','-protocol_whitelist','file,pipe','-f',fmt]
            if mime=='video/mp4':args+=['-enable_drefs','0']
            args+=['-show_entries','stream=codec_type,width,height:format=duration','-of','json',str(path)]
            env={'PATH':str(binary.parent)}
            import os
            env.update({k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP'}})
            result=subprocess.run(args,capture_output=True,timeout=20,env=env)
            if result.returncode or len(result.stdout)>100000:raise BatchError('bounded_video_probe_failed')
            value=json.loads(result.stdout);video=[s for s in value.get('streams',[]) if s.get('codec_type')=='video']
            if len(video)!=1:raise BatchError('single_video_stream_required')
            width,height=video[0].get('width'),video[0].get('height')
            seconds=float(value.get('format',{}).get('duration',0))
            if not math.isfinite(seconds) or not 0<seconds<=1800:raise BatchError('bounded_video_duration_required')
            duration_ms=round(seconds*1000)
        else:raise BatchError('supported_output_probe_required')
        if type(width) is not int or type(height) is not int or not 0<width<=16384 or not 0<height<=16384:raise BatchError('bounded_output_dimensions_required')
        self.engine.assets.verify(p.tenant,p.subject,ref['sha256'])
        result={'asset_sha256':ref['sha256'],'width':width,'height':height,'duration_ms':duration_ms}
        return {**result,'probe_reference':'probe_'+digest(result)}


class InspectionDrafts:
    def __init__(self,database,engine,access,originals,probe,admission,*,enabled=False):
        self.path,self.engine,self.access,self.originals,self.probe,self.admission,self.enabled=database,engine,access,originals,probe,admission,enabled
        if type(enabled) is not bool or not callable(admission):raise ValueError('explicit_inspection_configuration_required')

    def owner(self,p):
        if not self.enabled:raise BatchError('workflow_inspection_disabled')
        fresh=self.access.resolve(p,{'production.read','generation.read','generation.qa'})
        if (fresh.owner,fresh.role,fresh.task_owner_id)!=('Vincent','owner','ceo'):raise BatchError('fixed_inspection_owner_required')
        return fresh,self.access.for_principal(p)

    def job_source(self,p,job_id):
        self.owner(p)
        with self.engine._read() as db:
            job=dict(self.engine._job(db,p,job_id));batch=dict(self.engine._batch(db,p,job['batch_id']))
        if job['state'] not in {'qa_pending','qa_pass','qa_fail'}:raise BatchError('collected_output_inspection_required')
        request=json.loads(job['request']);snapshot=json.loads(batch['snapshot'])
        with self.engine.authority.guard(p,snapshot):
            ref=self.originals.describe(p,'output_'+job_id)
            technical=self.probe.inspect(p,ref)
        # Lifecycle state/revisions and report IDs are intentionally excluded.
        # Native source, resolved payload and exact collected bytes stay bound.
        fixed={'job_id':job_id,'batch_id':batch['id'],'batch_digest':batch['digest'],'snapshot_digest':digest(snapshot),
               'request_fingerprint':job['resolved_fingerprint'],'request':request,'output':ref,'probe':technical}
        return fixed,snapshot,job

    @staticmethod
    def validate(observations,locks,ref,probe):
        if not isinstance(observations,dict) or set(observations)!={'checks','notes'} or not isinstance(observations['notes'],str) or len(observations['notes'])>4000:
            raise BatchError('closed_output_observation_draft_required')
        checks=observations['checks']
        if not isinstance(checks,dict) or set(checks)!=set(locks):raise BatchError('exact_required_output_checks_required')
        for row in checks.values():
            if (not isinstance(row,dict) or set(row)!={'status','observation','evidence_refs'} or row['status'] not in {'pass','fail','unscored'} or
                    not isinstance(row['observation'],str) or not 1<=len(row['observation'].strip())<=2000 or
                    not isinstance(row['evidence_refs'],list) or not 1<=len(row['evidence_refs'])<=12):raise BatchError('bounded_output_check_evidence_required')
            for evidence in row['evidence_refs']:
                if evidence=='asset:'+ref['sha256']:continue
                match=re.fullmatch(r'timecode@([0-9]+(?:\.[0-9]{1,3})?)(?:-([0-9]+(?:\.[0-9]{1,3})?))?',evidence) if isinstance(evidence,str) else None
                if not match or ref['kind']!='video':raise BatchError('hash_or_exact_output_timecode_evidence_required')
                start=float(match[1]);end=float(match[2] or match[1])
                if not 0<=start<=end<=probe['duration_ms']/1000:raise BatchError('output_evidence_timecode_out_of_bounds')

    def _read(self):
        db=readonly(self.path)
        row=db.execute("SELECT value FROM inspection_meta WHERE name='schema'").fetchone()
        if row is None or row[0]!='workflow-inspection-drafts.v1':db.close();raise BatchError('inspection_schema_not_provisioned')
        return db

    @contextmanager
    def read(self):
        db=self._read()
        try:yield db
        finally:db.close()

    def draft(self,p,job_id,expected_job_revision,observations,expected_draft_revision,request_id):
        fresh,grant=self.owner(p)
        if not isinstance(request_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}',request_id):raise BatchError('inspection_request_id_required')
        if type(expected_draft_revision) is not int or expected_draft_revision<0:raise BatchError('inspection_draft_revision_required')
        payload={'job_id':job_id,'expected_job_revision':expected_job_revision,'observations':observations,'expected_draft_revision':expected_draft_revision}
        fingerprint=digest(payload)
        with self.read() as db:
            prior=db.execute('SELECT * FROM inspection_drafts WHERE tenant=? AND subject=? AND client_id=? AND request_id=?',(p.tenant,p.subject,grant.client_id,request_id)).fetchone()
        if prior:
            if prior['request_digest']!=fingerprint:raise BatchError('inspection_idempotency_conflict')
            self.current(p,job_id)
            return {'draft_id':prior['id'],'revision':prior['revision'],'human_accepted':False,'paid_calls':0}
        source,snapshot,job=self.job_source(p,job_id)
        if type(expected_job_revision) is not int or job['revision']!=expected_job_revision:raise BatchError('stale_inspected_job_revision')
        self.validate(observations,source['request']['required_qa_locks'],source['output'],source['probe'])
        packet={'source':source,'observations':copy.deepcopy(observations),'human_accepted':False}
        with self.admission(), self.engine.authority.guard(p,snapshot):
            again,_,job=self.job_source(p,job_id)
            if digest(again)!=digest(source) or job['revision']!=expected_job_revision:raise BatchError('inspected_output_changed_before_commit')
            self.owner(p)
            db=sqlite3.connect(existing_file(self.path).as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=5)
            try:
                db.execute('BEGIN IMMEDIATE')
                prior=db.execute('SELECT id,revision,request_digest FROM inspection_drafts WHERE tenant=? AND subject=? AND client_id=? AND request_id=?',(p.tenant,p.subject,grant.client_id,request_id)).fetchone()
                if prior:
                    if prior[2]!=fingerprint:raise BatchError('inspection_idempotency_conflict')
                    return {'draft_id':prior[0],'revision':prior[1],'human_accepted':False,'paid_calls':0}
                latest=db.execute('SELECT MAX(revision) FROM inspection_drafts WHERE tenant=? AND subject=? AND job_id=?',(p.tenant,p.subject,job_id)).fetchone()[0] or 0
                if latest!=expected_draft_revision:raise BatchError('stale_inspection_draft_revision')
                ident='inspection_'+digest({'owner':[p.tenant,p.subject],'request':fingerprint})[:40]
                db.execute('INSERT INTO inspection_drafts VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,p.tenant,p.subject,grant.client_id,job_id,latest+1,request_id,fingerprint,digest(source),canonical(packet)))
                db.execute('INSERT INTO inspection_audit(draft_id,actor,client_id,action,created) VALUES(?,?,?,?,?)',(ident,grant.actor or p.subject,grant.client_id,'unaccepted_observations_saved',time.time()))
                self.owner(p);db.commit()
                return {'draft_id':ident,'revision':latest+1,'human_accepted':False,'paid_calls':0}
            except BaseException:db.rollback();raise
            finally:db.close()

    def current(self,p,job_id):
        self.owner(p)
        with self.read() as db:rows=db.execute('SELECT * FROM inspection_drafts WHERE tenant=? AND subject=? AND job_id=? ORDER BY revision DESC LIMIT 1',(p.tenant,p.subject,job_id)).fetchall()
        if not rows:raise BatchError('owned_output_inspection_draft_missing')
        row=rows[0];packet=json.loads(row['packet'])
        source,_,_=self.job_source(p,job_id)
        if canonical(packet)!=row['packet'] or row['source_digest']!=digest(source) or packet['source']!=source or packet['human_accepted'] is not False:
            raise BatchError('current_hash_bound_output_inspection_required')
        self.validate(packet['observations'],source['request']['required_qa_locks'],source['output'],source['probe'])
        return {'draft_id':row['id'],'revision':row['revision'],**packet}
