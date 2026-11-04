"""Concrete server projections for separate original/creative/QA/release review."""
from contextlib import contextmanager
import copy
import json

from generation_candidate.batch_mcp.engine import BatchError
from production_workflow_review_candidate.review import effects,validate_target
from .validation import canonical,digest,SCHEMA


class WorkflowProjector:
    def __init__(self,access,studio,native_plans,reel_projection,originals,accepted_outputs,inspections,engine,admission,
                 *,rv_exports=None,enabled=False):
        self.access,self.studio,self.native_plans,self.reel_projection=access,studio,native_plans,reel_projection
        self.originals,self.accepted_outputs,self.inspections,self.engine,self.admission=originals,accepted_outputs,inspections,engine,admission
        self.rv_exports,self.enabled=rv_exports,enabled
        if type(enabled) is not bool or not callable(admission):raise ValueError('explicit_review_projection_configuration_required')

    def owner(self,p,purpose):
        if not self.enabled:raise BatchError('workflow_projector_disabled')
        scopes={'production.read','production.bind','generation.read','generation.plan'}
        if purpose in {'workflow_output_qa','workflow_release'}:scopes.add('generation.qa')
        fresh=self.access.resolve(p,scopes)
        if (fresh.tenant,fresh.subject,fresh.owner,fresh.role,fresh.task_owner_id)!=('main',p.subject,'Vincent','owner','ceo'):
            raise BatchError('fixed_workflow_review_owner_required')
        return fresh

    @staticmethod
    def _unique(refs):
        result={}
        for ref in refs:
            old=result.setdefault(ref['native_asset_id'],ref)
            if old!=ref:raise BatchError('workflow_original_identity_collision')
        if len(result)>64 or sum(r['bytes'] for r in result.values())>1024*1024*1024:
            raise BatchError('workflow_original_review_size_limit')
        return list(result.values())

    @contextmanager
    def _plan(self,p,target):
        if 'studio_plan_id' in target:
            with self.studio.inspect(p,target['studio_plan_id']) as record:
                dag=record['dag'];owned=record['owned'];task=owned['task']
                refs=self._unique([self.originals.describe(p,r['native_asset_id']) for r in dag['owned_assets']])
                for expected,actual in zip(dag['owned_assets'],refs):
                    if any(expected[k]!=actual[k] for k in ['native_asset_id','sha256','bytes','mime','kind']):
                        raise BatchError('studio_review_original_changed')
                details={'schema':'accepted-native-studio-plan.v1','studio_plan_id':target['studio_plan_id'],
                    'native_plan_id':dag['native_plan_id'],'native_plan_snapshot_digest':owned['native_plan_digest'],
                    'studio_plan_digest':dag['plan_digest'],'jobs':copy.deepcopy(dag['jobs']),
                    'effective_settings':copy.deepcopy(dag['effective_settings']),'saved_catalog':copy.deepcopy(dag['saved_catalog']),
                    'legacy_hazards':copy.deepcopy(dag['legacy_hazards'])}
                yield details,refs,task,{'id':target['studio_plan_id'],'digest':dag['plan_digest']}
        else:
            if self.reel_projection is None:raise BatchError('native_reel_projection_missing')
            owned=self.native_plans.current_owned(p,target['native_plan_id'])
            details=self.reel_projection.project_native_plan(p,target['native_plan_id'])
            if details['native_plan_snapshot_digest']!=owned['native_plan_digest']:raise BatchError('native_reel_review_source_changed')
            refs=self._unique([self.originals.describe(p,r['native_asset_id']) for r in details['input_bindings']])
            by_id={r['native_asset_id']:r for r in refs}
            for bound in details['input_bindings']:
                if any(by_id[bound['native_asset_id']][k]!=bound[k] for k in ['sha256','bytes','mime']):raise BatchError('native_reel_review_original_changed')
            yield details,refs,owned['task'],{'id':target['native_plan_id'],'digest':owned['native_plan_digest']}

    def _inspection(self,p,target):
        packet=self.inspections.current(p,target['job_id']);source=packet['source'];request=source['request']
        if source['batch_id']!=target['batch_id'] or source['output']['sha256']!=target['asset_sha256']:
            raise BatchError('exact_collected_output_review_required')
        checks=copy.deepcopy(packet['observations']['checks'])
        if any(row['status']=='unscored' for row in checks.values()):raise BatchError('output_inspection_is_unscored')
        with self.engine._read() as db:
            job=self.engine._job(db,p,target['job_id']);batch=self.engine._batch(db,p,target['batch_id'])
        snapshot=json.loads(batch['snapshot']);prepared=json.loads(job['prepared'])
        method=(request['studio']['native_kind'] if snapshot['schema']==SCHEMA else prepared['compiled']['native_method'])
        inspection={'output_id':job['id'],'execution_concept_id':request['ec_id'],
            'production_route':{'method':method},'intent':snapshot['workflow']['creative_mode'],
            'checks':checks,'notes':packet['observations']['notes'],
            'source_video':any(x['role'] in {'motion','driving_video','reference_video'} for x in request['inputs']),
            'needs_captions':'caption_safe_area' in request['required_qa_locks'],
            'approved_locks':copy.deepcopy(snapshot['gates'])}
        details={'job_id':job['id'],'resolved_fingerprint':source['request_fingerprint'],
            'asset_sha256':source['output']['sha256'],'inspection':inspection,'probe':source['probe']}
        task={'task_id':snapshot['origin']['task_id'],'task_revision':snapshot['origin']['task_revision'],
              'brief':{'text':snapshot['brief'],'digest':snapshot['origin']['brief_digest']}}
        return details,[source['output']],task,{'id':snapshot['native_plan_id'],'digest':snapshot['native_digest']}

    def _release(self,p,target):
        with self.engine._read() as db:
            batch=dict(self.engine._batch(db,p,target['batch_id']))
            jobs=[dict(r) for r in db.execute('SELECT * FROM jobs WHERE batch_id=? AND tenant=? AND subject=? ORDER BY position LIMIT 129',
                (batch['id'],p.tenant,p.subject))]
        snapshot=json.loads(batch['snapshot'])
        if not 1<=len(jobs)<=128:raise BatchError('bounded_finished_release_jobs_required')
        groups={};accepted=[];qa=[]
        for job in jobs:
            request=json.loads(job['request']);groups.setdefault((request['ec_id'],request['stage']),[]).append(job['state'])
            if job['state'] in {'submitting','ambiguous','submitted','result_ready','qa_pending'} or job['state'] in {'planned','cancelled'} and not request.get('only_if_failed'):
                raise BatchError('unfinished_generation_or_qa')
            if job['state']=='qa_pass':
                if not job['qa_report']:raise BatchError('genuine_output_qa_reference_required')
                report=self.engine.authority.qa_report(p,job['qa_report'])
                ref=self.originals.describe(p,'output_'+job['id'])
                if (report['request_fingerprint']!=job['resolved_fingerprint'] or report['asset_sha256']!=ref['sha256'] or
                        report['verdict']!='PASS' or report['decision']!='ACCEPT_OUTPUT'):raise BatchError('current_output_release_qa_required')
                accepted.append(ref);qa.append({'job_id':job['id'],'qa_reference':job['qa_report'],'qa_digest':digest(report)})
        if any('qa_pass' not in states for states in groups.values()) or not accepted:raise BatchError('required_stage_has_no_accepted_output')
        rv=None
        if snapshot['schema']!=SCHEMA and any(json.loads(j['request'])['stage']=='video_master' for j in jobs):
            if self.rv_exports is None:raise BatchError('completed_three_rv_export_factory_required')
            rv=self.rv_exports.current_for_batch(p,batch['id'])
            if rv.get('complete') is not True or rv.get('batch_digest')!=batch['digest']:raise BatchError('current_complete_reel_export_required')
        refs=self._unique(accepted+([] if rv is None else rv['originals']))
        details={'schema':'completed-workflow-export.v1','batch_id':batch['id'],'batch_digest':batch['digest'],
            'native_plan_id':snapshot['native_plan_id'],'accepted_asset_hashes':[r['sha256'] for r in accepted],
            'qa_receipts':qa,'exports':rv,'kind':'native_studio_originals' if snapshot['schema']==SCHEMA else 'complete_reel_pack',
            'published':False,'all_original_bytes_verified':True}
        task={'task_id':snapshot['origin']['task_id'],'task_revision':snapshot['origin']['task_revision'],
              'brief':{'text':snapshot['brief'],'digest':snapshot['origin']['brief_digest']}}
        return details,refs,task,{'id':snapshot['native_plan_id'],'digest':snapshot['native_digest']}

    @contextmanager
    def guard(self,p,purpose,target,*,phase):
        validate_target(purpose,target)
        if phase not in {'prepare','review','decision','current'}:raise BatchError('closed_review_phase_required')
        self.owner(p,purpose)
        with self.admission():
            if purpose in {'accept_workflow_plan','authorize_workflow_upload'} and set(target)!={'batch_id','job_id'}:
                with self._plan(p,target) as parts:
                    yield self._package(p,purpose,target,*parts)
            else:
                if purpose=='workflow_output_qa':parts=self._inspection(p,target)
                elif purpose=='workflow_release':parts=self._release(p,target)
                else:
                    with self.engine._read() as db:
                        job=self.engine._job(db,p,target['job_id']);batch=self.engine._batch(db,p,target['batch_id'])
                        if job['batch_id']!=batch['id']:raise BatchError('exact_accepted_output_upload_target_required')
                    handle=self.accepted_outputs.open_original(p,'output_'+job['id'])
                    try:ref={k:handle.receipt[k] for k in ['native_asset_id','sha256','bytes','mime','kind','metadata_revision']};proof=handle.receipt['ledger_row_digest']
                    finally:handle.close()
                    snapshot=json.loads(batch['snapshot'])
                    details={'schema':'accepted-intermediate-upload.v1','batch_id':batch['id'],'job_id':job['id'],
                        'batch_digest':batch['digest'],'ledger_row_digest':proof,'provider':'wavespeed',
                        'transfer_only':True,'paid_generation_authorized':False}
                    parts=(details,[ref],snapshot['origin'],{'id':snapshot['native_plan_id'],'digest':snapshot['native_digest']})
                yield self._package(p,purpose,target,*parts)
            self.owner(p,purpose)

    @staticmethod
    def _package(p,purpose,target,details,refs,task,native):
        proposal={'schema':'production-workflow-review.v1','purpose':purpose,'owner':{'tenant':p.tenant,'subject':p.subject},
                  'target':copy.deepcopy(target),'details':details,'originals':refs}
        brief=task.get('brief',{'text':task.get('details',''),'digest':digest(task.get('details',''))})
        view={'task':task,'brief':brief,'native_plan':native,'ordered_subset':details.get('jobs',refs),
            'costs':{'paid_approval':False,'native_base_prices_are_not_verified_spend_limits':True},
            'caps':{'purpose_only':purpose,'no_provider_dispatch':True},'instruction':details,'effects':effects(purpose)}
        # Exact current immutable projection. No wall clock, lifecycle counter,
        # raw provider URL, private path or original credential is projected.
        return {'proposal':proposal,'view':view,'source':{'source_digest':digest({'task':task,'native':native,'details':details,'originals':refs})}}


class WorkflowReports:
    def __init__(self,engine,reviews,native_video_qa=None):self.engine,self.reviews,self.video=engine,reviews,native_video_qa
    def qa_report(self,p,reference):
        proof=self.reviews.current_reference(p,reference,'workflow_output_qa');details=proof['proposal']['details']
        with self.engine._read() as db:
            job=self.engine._job(db,p,details['job_id']);request=json.loads(job['request'])
        if request['stage']=='video_master':
            if self.video is None:raise BatchError('native_reel_video_qa_factory_required')
            return self.video.qa_report(p,reference)
        if request['stage'] not in {'native_studio_image','native_studio_video'}:raise BatchError('implemented_workflow_qa_route_required')
        checks=details['inspection']['checks']
        if set(checks)!=set(request['required_qa_locks']):raise BatchError('exact_native_studio_qa_locks_required')
        passed=all(r['status']=='pass' for r in checks.values())
        return {'report_id':reference,'request_fingerprint':details['resolved_fingerprint'],'asset_sha256':details['asset_sha256'],
            'verdict':'PASS' if passed else 'FAIL','decision':'ACCEPT_OUTPUT' if passed else 'REGENERATE_FAILED_LOCKS',
            'checks':{k:{'passed':v['status']=='pass','evidence':'; '.join(v['evidence_refs'])+' — '+v['observation']} for k,v in checks.items()}}
    def release_report(self,p,reference):
        proof=self.reviews.current_reference(p,reference,'workflow_release');details=proof['proposal']['details']
        if details['schema']!='completed-workflow-export.v1' or details['all_original_bytes_verified'] is not True:raise BatchError('complete_workflow_export_proof_required')
        return {'report_id':reference,'batch_digest':details['batch_digest'],'accepted_asset_hashes':details['accepted_asset_hashes'],
            'verdict':'PASS','decision':'ACCEPT_OUTPUT','export_verified':True}
