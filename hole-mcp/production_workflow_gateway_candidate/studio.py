"""Concrete owned Studio DAG -> shared batch contract, with current native proof.

Every argument to the compiler comes from the server-owned Studio journal,
native plan-origin journal or an operator-pinned ceiling document. Tool callers
cannot supply a job, pricing fact, ownership proof, route gate or accepted flag.
"""
from contextlib import contextmanager
import copy
import hashlib
import json
import time

from generation_candidate.batch_mcp.engine import BatchError
from production_approval_candidate.contracts import ApprovalError, Package
from .storage import existing_file
from .validation import canonical, digest, media_refs, validate_snapshot, SCHEMA


class VerifiedStudioCeilings:
    """Existing operator-reviewed exact DAG pricing bounds; never provisions.

    A cached native basePrice does not populate this document. The explicit
    evidence reference, expiry, unit and integer maximum must be attested by
    the operator independently, then pinned into the reviewed startup config.
    """
    def __init__(self, path, sha256, *, clock=time.time):
        self.path, self.expected, self.clock = path, sha256, clock

    def for_plan(self, p, studio_id, dag, *, allow_expired=False):
        raw = existing_file(self.path).read_bytes()
        if len(raw)>200000 or hashlib.sha256(raw).hexdigest()!=self.expected:
            raise BatchError('reviewed_studio_ceiling_document_changed')
        doc=json.loads(raw)
        if set(doc)!={'schema','owner','studio_plan_id','plan_digest','expires_at','jobs'} or doc['schema']!='studio-exact-cost-ceilings.v1':
            raise BatchError('exact_studio_cost_ceiling_document_required')
        if doc['owner']!={'tenant':p.tenant,'subject':p.subject} or doc['studio_plan_id']!=studio_id or doc['plan_digest']!=dag['plan_digest'] or type(doc['expires_at']) is not int or not allow_expired and doc['expires_at']<=self.clock():
            raise BatchError('current_owned_studio_cost_ceilings_required')
        rows=doc['jobs']
        if not isinstance(rows,list) or len(rows)!=len(dag['jobs']):raise BatchError('all_studio_jobs_require_cost_bounds')
        result={}
        for job,row in zip(dag['jobs'],rows):
            if (set(row)!={'key','job_digest','model_id','pool','unit','max_cost','pricing_evidence_reference'} or
                    (row['key'],row['job_digest'],row['model_id'])!=(job['key'],job['job_digest'],job['model_id']) or
                    row['unit']!='usd_micros' or type(row['max_cost']) is not int or not 1<=row['max_cost']<=10**12 or
                    not isinstance(row['pricing_evidence_reference'],str) or not 1<=len(row['pricing_evidence_reference'])<=200):
                raise BatchError('exact_studio_job_cost_bound_required')
            result[job['key']]=copy.deepcopy(row)
        return result


class StudioSnapshotSource:
    def __init__(self, access, planner, native_plans, native_studio_sources, originals, ceilings, pools, admission,
                 reviews=None, *, enabled=False):
        from production_studio_native_context_candidate.context import BoundStudioPlanner
        if (not isinstance(planner, BoundStudioPlanner) or planner.sources is not native_studio_sources
                or planner.store is not native_studio_sources.store
                or planner.planner.sources is not native_studio_sources
                or planner.store.admission is not admission or planner.planner.store.admission is not admission):
            raise ValueError('exact_bound_studio_source_and_shared_fence_required')
        self.access,self.planner,self.plans,self.native_sources=access,planner,native_plans,native_studio_sources
        self.originals,self.ceilings,self.pools,self.admission,self.reviews=originals,ceilings,copy.deepcopy(pools),admission,reviews
        self.enabled=enabled
        if type(enabled) is not bool or not callable(admission):raise ValueError('explicit_workflow_configuration_required')

    def owner(self,p,scope='generation.read'):
        if not self.enabled:raise BatchError('studio_source_not_activated')
        fresh=self.access.resolve(p,{'production.read','generation.read',scope})
        if (fresh.tenant,fresh.owner,fresh.role,fresh.task_owner_id)!=('main','Vincent','owner','ceo') or fresh.subject!=p.subject:
            raise BatchError('fixed_native_studio_owner_required')
        return fresh

    @contextmanager
    def inspect(self,p,studio_id):
        fresh=self.owner(p)
        with self.admission():
            # The public bound reader already enters this exact guard. Here
            # hold it once across the complete use, rather than finish one
            # full native pre/post check and immediately repeat it.
            draft=self.planner.planner.read_owned(fresh,studio_id)
            dag=draft['plan'];owned=self.plans.current_owned(fresh,dag['native_plan_id'])
            if dag['native_revision']!=owned['native_plan_digest']:raise BatchError('studio_native_plan_revision_changed')
            # Saved Test/EC workflows have their own Reel compiler and policy.
            # A generic native Studio recipe cannot declare its own stage.
            if any(row.get('ec') or row['item'].get('execution_concept_id') or row['item'].get('test_id') for row in owned['queue_items']):
                raise BatchError('saved_test_requires_native_reel_workflow')
            with self.native_sources.guard_plan(fresh,dag):
                yield {'studio_plan_id':studio_id,'draft':draft,'dag':dag,'owned':owned}
                self.owner(p)
                again=self.plans.current_owned(fresh,dag['native_plan_id'])
                if digest(again)!=digest(owned):raise BatchError('owned_native_plan_changed_during_workflow')

    def paid_costs_current(self,p,studio_id):
        fresh=self.owner(p,'generation.run')
        # Human.confirmation already revalidates the native guard/package.
        # Cost expiry is paid-only and must remain even though retained QA
        # and result guards deliberately allow expired planning ceilings.
        with self.admission():
            draft=self.planner.planner.read_owned(fresh,studio_id)
            self.ceilings.for_plan(p,studio_id,draft['plan'],allow_expired=False)
            self.owner(p,'generation.run')

    def _snapshot(self,p,record,*,allow_expired_costs=False):
        sid,dag,owned=record['studio_plan_id'],record['dag'],record['owned']
        if self.reviews is None:raise BatchError('workflow_plan_browser_review_missing')
        creative=self.reviews.require_current(p,'accept_workflow_plan',{'studio_plan_id':sid})
        costs=self.ceilings.for_plan(p,sid,dag,allow_expired=allow_expired_costs)
        jobs=[]
        for native in dag['jobs']:
            bound=costs[native['key']];refs=list(media_refs(native['input']));inputs=[];seen=set()
            for ref in refs:
                key=('asset',ref['sha256']) if 'sha256' in ref else ('job',ref['from_job'])
                if key in seen:continue
                seen.add(key);role='input_'+str(len(inputs)+1)
                inputs.append({'role':role,'asset_id':'asset_'+ref['sha256'],'sha256':ref['sha256']} if 'sha256' in ref else {'role':role,'from_job':ref['from_job']})
            locks=['identity','source_fidelity','technical_media']
            if native['output_kind']=='video':locks+=['motion_fidelity','audio_fidelity']
            jobs.append({'key':native['key'],'ec_id':'studio_'+digest(sid)[:32],
                'stage':'native_studio_'+native['output_kind'],'route':'studio_'+native['output_kind'],
                'provider':'wavespeed','pool':bound['pool'],'model':native['model_id'],'candidate':1,
                'prompt':native['prompt'],'negative_prompt':'','settings':{'output_count':1},'inputs':inputs,
                'dependencies':copy.deepcopy(native['dependencies']),'max_cost':bound['max_cost'],'unit':bound['unit'],
                'required_qa_locks':locks,'studio':{'native_kind':native['native_kind'],'native_job_digest':native['job_digest'],
                    'catalog_digest':dag['saved_catalog']['digest'],'model_digest':native['price']['model_digest'],
                    'input_template':copy.deepcopy(native['input'])}})
        task=owned['task'];brief=task['brief']['text']
        if not isinstance(brief,str) or not brief or len(brief)>16000:raise BatchError('bounded_native_task_brief_required')
        document={'schema':SCHEMA,'native_plan_id':sid,'native_digest':digest({'dag':dag,'owned_plan':owned['native_plan_digest']}),
            'origin':{'system':'marketing','task_id':task['task_id'],'task_revision':task['task_revision'],
                'brief_digest':digest(brief),'canonical_task_key':task['canonical_task_key'],'source_lineage_digest':task['source_lineage_digest']},
            'brief':brief,'workflow':{'stage':'untethered_approved','creative_mode':'original_creative',
                'pack_kind':'native_studio_saved_plan','experiment_decision_owner':'human','allowed_native_action':'generate_approved_assets'},
            'gates':{'ec_digest':digest(owned['queue_items']),'episode_digest':digest(dag['effective_settings']),
                'route_digest':digest([{'model':j['model'],'route':j['route'],'native':j['studio']['native_job_digest']} for j in jobs]),
                'assets_digest':digest(dag['owned_assets']),'ofm_digest':digest({'owner_original_creative':True,'acceptance':creative['reference']}),
                'qa_profile_digest':digest([j['required_qa_locks'] for j in jobs])},'jobs':jobs}
        validate_snapshot(document,self.pools)
        return document

    def snapshot(self,p,studio_id):
        with self.inspect(p,studio_id) as record:return self._snapshot(p,record)

    @contextmanager
    def guard(self,p,document):
        with self.inspect(p,document['native_plan_id']) as record:
            # Retained results/QA remain readable after this pricing document's
            # planning window. New plans/paid dispatch still call snapshot()
            # with current costs and require their own current paid receipt.
            fresh=self._snapshot(p,record,allow_expired_costs=True)
            if canonical(fresh)!=canonical(document):raise BatchError('current_studio_batch_source_changed')
            yield
            if canonical(self._snapshot(p,record,allow_expired_costs=True))!=canonical(document):raise BatchError('current_studio_batch_source_changed')

    def asset(self,p,native_asset_id):
        self.owner(p,'generation.plan')
        return self.originals.asset(p,native_asset_id)


class WorkflowPaidSource:
    """Exact bounded paid review without enumerating 2**128 subsets."""
    def __init__(self,authority,engine,access):self.native,self.batches,self.access=authority,engine,access

    @contextmanager
    def guard(self,access,purpose,target,*,phase):
        if purpose!='paid_batch' or phase not in {'prepare','review','decision','current'} or not isinstance(target,dict) or set(target)!={'batch_id','expected_revision','job_keys'}:
            raise ApprovalError('invalid_workflow_paid_review_target',400)
        p=self.access.resolve(access,{'production.read','generation.read','generation.approve','generation.run'})
        self.access.for_principal(p)
        keys=target['job_keys']
        if not isinstance(keys,list) or not 1<=len(keys)<=128 or len(set(keys))!=len(keys):raise ApprovalError('ordered_workflow_paid_subset_required',400)
        with self.batches._read() as db:
            row=self.batches._batch(db,p,target['batch_id']);document=json.loads(row['snapshot'])
        if type(target['expected_revision']) is not int or (row['revision']<target['expected_revision'] if phase=='current' else row['revision']!=target['expected_revision']):
            raise ApprovalError('stale_batch_revision')
        with self.native.guard(p,document):
            exact=digest({'tenant':p.tenant,'subject':p.subject,'snapshot':document,'pool_config':self.native.pools})
            if row['digest']!=exact:raise ApprovalError('saved_workflow_batch_digest_changed')
            selected=[j for j in document['jobs'] if j['key'] in keys]
            if [j['key'] for j in selected]!=keys:raise ApprovalError('ordered_workflow_paid_subset_required',400)
            totals={}
            for j in selected:totals[j['unit']]=totals.get(j['unit'],0)+j['max_cost']
            subset=digest({'plan_digest':exact,'job_keys':keys})
            proposal={'schema':'production-exact-paid-approval.v1','owner':{'tenant':p.tenant,'subject':p.subject},
                'batch_digest':subset,'snapshot_digest':digest(document),'binding_digest':digest(document['origin']),
                'limits':{'job_keys':keys,'max_cost_by_unit':totals,'native_plan_id':document['native_plan_id']}}
            view={'task':document['origin'],'brief':{'text':document['brief'],'digest':digest(document['brief'])},
                'native_plan':{'id':document['native_plan_id'],'digest':document['native_digest'],'batch_id':row['id'],
                    'reviewed_batch_revision':target['expected_revision'],'plan_digest':exact},'instruction':document['brief'],
                'ordered_subset':selected,'costs':totals,'caps':{'provider_pools':self.native.pools,
                    'reserved_by_this_review':False,'live_budget_admission_still_required':True},
                'effects':{'paid_approval':True,'dispatch':False,'publication':False,'stage_change':False,'experiment_decision':False}}
            yield Package('paid_batch',canonical(target),canonical(proposal),canonical(view),
                canonical({'snapshot_digest':digest(document),'plan_digest':exact,'reviewed_batch_revision':target['expected_revision']})).validate(access)


class PaidReceiptAuthority:
    """Read the exact actual browser decision; caller digests cannot mint proof."""
    def __init__(self,source,service,human,*,clock=time.time):
        self.source,self.service,self.human,self.clock=source,service,human,clock

    def _find(self,p,*,subset=None,reference=None):
        access=self.service.access.for_principal(p,'paid_batch')
        with self.service.store.read() as db:
            rows=db.execute("SELECT p.*,d.reference decision_reference FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.tenant=? AND p.subject=? AND p.client_id=? AND p.session_hash=? AND p.purpose='paid_batch' AND d.decision='approve' AND d.expires>? ORDER BY d.created DESC,p.id DESC LIMIT 128",
                (access.tenant,access.subject,access.client_id,access.session_hash,self.clock())).fetchall()
        for row in rows:
            proposal=json.loads(row['proposal_json'])
            if reference is not None and row['decision_reference']!=reference:continue
            if subset is not None and proposal['batch_digest']!=subset:continue
            # confirmation() already calls current(): genuine original access,
            # immutable decision, revocation/expiry and the full current native
            # Package guard all execute there. Do not rebuild it twice again.
            confirmation=self.human.confirmation(p,'paid_batch',row['proposal_digest'])
            if confirmation['reference']!=row['decision_reference']:continue
            access=self.service.access.for_principal(p,'paid_batch')
            latest=self.service._pending(row['id'])
            package=self.service.store.package(latest).validate(access)
            if package.proposal_digest!=row['proposal_digest']:continue
            with self.service.store.read() as db:
                decision=db.execute('SELECT * FROM decisions WHERE review_id=?',(latest['id'],)).fetchone()
                self.service.store.verified_decision(decision,latest)
                if (self.service.store.revoked(db,latest['id']) or decision['expires']<=self.clock()
                        or decision['reference']!=confirmation['reference']):continue
            self.source.paid_costs_current(p,proposal['limits']['native_plan_id'])
            return proposal,confirmation,package
        raise BatchError('exact_current_workflow_paid_confirmation_missing')

    def approval(self,p,subset,document):
        proposal,human,_=self._find(p,subset=subset)
        if proposal['snapshot_digest']!=digest(document):raise BatchError('paid_workflow_source_changed')
        return {'reference':human['reference'],'digest':subset,'expires_at':human['expires_at']}

    def still_authorized(self,p,approval):
        try:
            self.source.owner(p,'generation.run')
            proposal,human,package=self._find(p,reference=approval['reference'])
            base={'reference','digest','expires_at'}
            extra={'plan_digest','plan_revision','job_keys','submission_key','actor','client_id'}
            if set(approval) not in (base,base|extra):return False
            if {k:approval[k] for k in base}!={'reference':human['reference'],'digest':proposal['batch_digest'],'expires_at':human['expires_at']}:return False
            if set(approval)==base|extra:
                view=json.loads(package.view_json);target=json.loads(package.target_json)
                exact=view['native_plan']['plan_digest']
                access=self.service.access.for_principal(p,'paid_batch')
                if (approval['plan_digest']!=exact or approval['job_keys']!=proposal['limits']['job_keys'] or
                        digest({'plan_digest':exact,'job_keys':approval['job_keys']})!=approval['digest'] or
                        type(approval['plan_revision']) is not int or approval['plan_revision']!=target['expected_revision'] or
                        approval['plan_revision']!=view['native_plan']['reviewed_batch_revision'] or
                        approval['client_id']!=access.client_id or approval['actor']!=(access.actor or access.subject) or
                        not isinstance(approval['submission_key'],str) or
                        not approval['submission_key']):return False
            return True
        except Exception:return False
