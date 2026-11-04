"""Original-request native queue authoring; no approval, execution or refresh."""
from contextvars import ContextVar
from datetime import datetime,timezone
import copy
import re
from hole_mcp.backend import read_guard
from hole_mcp.security import Fault
from production_approval_candidate.contracts import ApprovalError
from .contracts import BASE,TOOLS,validate,canonical,digest,fail

METHODS={
 'generation_inbox_context':'item_context','generation_inbox_item_create':'create_item',
 'generation_inbox_item_edit':'edit_item','generation_native_plan_context':'plan_context',
 'generation_native_plan_create':'create_plan','generation_owned_plan_context':'owned_plan_context'}
RUNTIME_FIELDS={'status','when','plan_id','plan_digest','approved_plan_id','approved_digest'}
BINDINGS={'first_frame_asset_id':('first_frame','first_frame'),'storyboard_asset_id':('storyboard','storyboard'),
    'audio_asset_id':('audio','audio_reference')}


def public_assets(rows):return [{k:v for k,v in x.items() if k not in {'location','identity'}} for x in rows]
def usable(item):
    return (not any(item.get(k) for k in ['archived','archived_at','deleted_at','output'])
        and item.get('status') not in {'done','generating','resolving','running','submitted','archived','deleted'})
def inputs_digest(item):return digest({k:v for k,v in item.items() if k not in RUNTIME_FIELDS})


class NativePlanService:
    def __init__(self,access,sources,port,journal,assets,*,admission=None,enabled=False):
        self.access,self.sources,self.port,self.journal,self.assets=access,sources,port,journal,assets
        self.admission,self.enabled=admission,enabled
        self._fresh=ContextVar('native_plan_fresh_original_'+str(id(self)),default=None)
        if type(enabled) is not bool:raise ValueError('Explicit disabled authoring flag required')
    def _owner(self,incoming,name=None,write=False):
        if not self.enabled:fail('native_plan_authoring_disabled',403)
        callback=self._fresh.get()
        if callback is not None:callback(incoming)
        try:p=self.access.resolve(incoming,frozenset(BASE+(['generation.plan'] if write else [])))
        except ApprovalError as error:fail(error.code,error.status)
        if (p.tenant,p.owner,p.role,p.task_owner_id)!=('main','Vincent','owner','ceo') or p.subject!=incoming.subject:fail('native_owner_binding_required',403)
        if name is not None and (not p.allowed_tools or name not in p.allowed_tools):fail('tool_not_granted',403)
        self.sources.generate_identity(p);self.sources.marketing(p);self.port.check()
        try:grant=self.access.for_principal(incoming)
        except ApprovalError as error:fail(error.code,error.status)
        return p,grant
    def call(self,principal,name,args,*,fresh_original=None):
        meta=validate(name,args)
        marker=self._fresh.set(fresh_original)
        try:
            self._owner(principal,name,not meta['read'])
            return getattr(self,METHODS[name])(principal,args)
        finally:self._fresh.reset(marker)
    def _task(self,p,task_id):
        backend=getattr(self.sources,'backend',None)
        if backend is not None and hasattr(backend,'cache_lock'):
            with backend.cache_lock:backend.cache.clear()
        raw=self.sources.marketing_task(p,task_id);task=raw['task']
        if task.get('owner')!='ceo' or any(task.get(k) for k in ['archived','archived_at','deleted_at','source_waiting']) or task.get('source_eligible') is False or task.get('status') in {'done','cancelled','waiting','blocked'}:fail('native_task_not_open')
        key=task.get('source_key')
        if not isinstance(key,str) or not key:fail('native_task_source_missing')
        return {'task_id':task['id'],'task_revision':raw['revision'],'canonical_task_key':'marketing:main:'+key,
            'source_lineage_digest':digest({'source_key':key,'task':task}),
            'task':copy.deepcopy(task),'brief':{'text':task.get('details') or task.get('title') or '',
                'digest':digest(task.get('details') or task.get('title') or '')}}
    def _rows(self):
        snap=self.port.snapshot();return snap,{x['id']:x for x in snap['queue']['items']}
    def _owned_item(self,p,task,item):
        origin=self.journal.item(p,item['id'])
        if origin is None:fail('unowned_legacy_queue_item')
        if origin['task']['canonical_task_key']!=task['canonical_task_key']:fail('queue_task_owner_mismatch',403)
        if digest(origin['item'])!=digest(item):fail('owned_queue_item_changed')
        if not usable(item):fail('native_queue_item_not_editable')
        return origin
    def _item_public(self,p,item):
        owned=self.journal.item(p,item['id'])
        return {**{k:copy.deepcopy(item.get(k)) for k in ['id','status','archived','archived_at','deleted_at','format','lane','intent','method','video_input_mode','instructions','generation_prompt','negative_prompt','execution_concept_id','reel_variant_id','test_id','plan_id','plan_digest'] if k in item},
            'item_revision':digest(item),'ownership':'legacy_unowned' if owned is None else ('owned' if digest(owned['item'])==digest(item) else 'owned_stale'),
            'assets':public_assets(owned['assets']) if owned else [],'ready_for_generation':False}
    def item_context(self,incoming,args):
        validate('generation_inbox_context',args)
        p,_=self._owner(incoming,'generation_inbox_context');task=self._task(p,args['task_id']);snap,rows=self._rows()
        if args.get('queue_id'):
            if args['queue_id'] not in rows:fail('queue_item_not_found',404)
            item=self._item_public(p,rows[args['queue_id']]);items=[item]
        else:
            items=[self._item_public(p,row) for row in list(rows.values())[:40]]
        return {'schema':'native-inbox-context.v1','task':task,'queue_revision':digest(snap['queue']),'plan_revision':digest(snap['plans']),
            'items':items,'truncated':not args.get('queue_id') and len(rows)>40,'store_changed':False,
            'server_time':datetime.now(timezone.utc).isoformat(),'provider_observed_at':None,'provider_refresh_performed':False}
    def plan_context(self,incoming,args):
        validate('generation_native_plan_context',args)
        p,_=self._owner(incoming,'generation_native_plan_context');task=self._task(p,args['task_id']);snap,rows=self._rows();result=[]
        for qid in args['queue_ids']:
            if qid not in rows:fail('queue_item_not_found',404)
            self._owned_item(p,task,rows[qid])
            result.append({'item':self._item_public(p,rows[qid]),'route':self.port.route(rows[qid])})
        return {'schema':'native-plan-input-context.v1','task':task,'queue_revision':digest(snap['queue']),'plan_revision':digest(snap['plans']),
            'items':result,'store_changed':False,'native_planning_performed':False,'asset_resolution_performed':False,'provider_refresh_performed':False}
    def _media(self,p,request):
        facts=[];refs=[];video=None;bindings={}
        requested=(([{'role':'motion','native_asset_id':request['source_video_asset_id']}] if request['source_video_asset_id'] else [])+request['references'])
        for key,(role,field) in BINDINGS.items():
            if key in request:
                bindings[field]=None
                if request[key]:requested.append({'role':role,'native_asset_id':request[key]})
        if len({(r['role'],r['native_asset_id']) for r in requested})!=len(requested):fail('duplicate_native_asset_reference',400)
        for row in requested:
            value=self.assets.resolve(p,row['native_asset_id'],row['role']);facts.append(value)
            if request['source_video_asset_id']==row['native_asset_id'] and row['role']=='motion':video=value['location']
            for key,(role,field) in BINDINGS.items():
                if request.get(key)==row['native_asset_id'] and role==row['role']:bindings[field]=value['location']
            refs.append({'id':value['native_asset_id'],'url':value['location'],'role':row['role'],'mime':value['mime'],'status':'experiment'})
        if sum(x['bytes'] for x in facts)>128*1024*1024:fail('native_asset_total_bound',413)
        return facts,video,refs,bindings
    def _prepare(self,p,args,operation):
        settings=(args.get('options') or args.get('patch') or {}).get('settings_overrides') or {}
        if 'audio' in settings and 'generate_audio' in settings and settings['audio']!=settings['generate_audio']:fail('conflicting_native_audio_settings',400)
        task=self._task(p,args['task_id']);snap,rows=self._rows()
        if task['task_revision']!=args['expected_task_revision'] or digest(snap['queue'])!=args['expected_queue_revision']:fail('stale_native_authoring_revision')
        assets_by_id={};ec={}
        if operation=='create':
            facts,video,refs,bindings=self._media(p,args['assets']);patch={**copy.deepcopy(args['options']),**bindings}
            if video and any(row.get('ref_url')==video and not row.get('execution_concept_id') for row in rows.values()):fail('native_manual_dedup_conflict')
            if args['source']=='manual':
                if 'ec_id' in args or 'rv_id' in args:fail('manual_ec_lineage_not_supported',400)
                native_operation='create';inputs={'manual':{'source_video':video,'reference_assets':refs,'lane':patch.get('lane','auto'),
                    'instructions':patch.get('instructions',''),'fmt':patch.get('format')},'patch':patch}
            else:
                if not args.get('ec_id') or not args.get('rv_id'):fail('native_ec_and_rv_required',400)
                links=task['task'].get('links') or {};allowed=links.get('ec_ids') or ([links['ec_id']] if links.get('ec_id') else [])
                if args['ec_id'] not in allowed or not links.get('test_id'):fail('native_task_ec_link_mismatch')
                card=self.sources.card(p,args['ec_id']);work=(card or {}).get('workspace') or {}
                if card is None or work.get('archived_at') or work.get('deleted_at'):fail('native_ec_unavailable')
                ec={'ec_id':args['ec_id'],'rv_id':args['rv_id'],'test_id':links['test_id'],
                    'creative_digest':work.get('creative_digest'),'creative_revision':work.get('creative_revision')}
                assignment=next((a for a in work.get('test_assignments',[]) if a.get('test_id')==links['test_id']),None)
                if assignment is None or links.get('profile_id') and assignment.get('profile_id')!=links['profile_id']:fail('native_task_ec_account_mismatch')
                if video is not None:fail('native_ec_source_media_is_saved_in_creative_version')
                if any(row.get('execution_concept_id')==args['ec_id'] and row.get('test_id')==links['test_id'] and row.get('reel_variant_id')==args['rv_id'] for row in rows.values()):fail('existing_native_item_cannot_be_adopted')
                if any(k in patch for k in ['instructions','generation_prompt','format','intent','outfit_instruction','background_instruction','reel_dna']):fail('native_ec_creative_edit_requires_new_version')
                if refs:patch['reference_assets']=refs
                native_operation='queue_ec';inputs={'ec':{'ec_id':args['ec_id'],'test_id':links['test_id'],'rv_id':args['rv_id']},'patch':patch}
        elif operation=='edit':
            item=rows.get(args['queue_id'])
            if item is None:fail('queue_item_not_found',404)
            origin=self._owned_item(p,task,item)
            if digest(item)!=args['expected_item_revision']:fail('stale_native_authoring_revision')
            patch=copy.deepcopy(args['patch']);facts=origin['assets'];ec=origin.get('ec',{})
            if item.get('execution_concept_id') and any(k in patch for k in ['instructions','generation_prompt','format','intent','outfit_instruction','background_instruction','reel_dna']):fail('native_ec_creative_edit_requires_new_version')
            if not patch and 'assets' not in args:fail('empty_native_edit',400)
            if 'assets' in args:
                facts,video,refs,bindings=self._media(p,args['assets']);patch.update(bindings);patch['reference_assets']=refs
                if video is not None and video!=item.get('source_video'):fail('native_source_video_edit_not_supported')
                if item.get('source_video') and video is None:
                    facts += [f for f in origin['assets'] if f['role']=='motion' and f['location']==item['source_video']]
                for key,(role,field) in BINDINGS.items():
                    if key not in args['assets'] and item.get(field):
                        facts += [f for f in origin['assets'] if f['role']==role and f['location']==item[field]
                            and not any((v['native_asset_id'],v['role'])==(f['native_asset_id'],f['role']) for v in facts)]
            native_operation='edit';inputs={'queue_id':item['id'],'patch':patch}
        else:
            if digest(snap['plans'])!=args['expected_plan_revision'] or set(args['expected_item_revisions'])!=set(args['queue_ids']):fail('stale_native_authoring_revision')
            for qid in args['queue_ids']:
                if qid not in rows:fail('queue_item_not_found',404)
                origin=self._owned_item(p,task,rows[qid]);assets_by_id[qid]=origin['assets']
                if digest(rows[qid])!=args['expected_item_revisions'][qid]:fail('stale_native_authoring_revision')
            native_operation='plan';inputs={'queue_ids':args['queue_ids']};facts=[]
        try:
            with read_guard():stage=self.port.stage(native_operation,inputs)
        except ValueError:fail('native_authoring_inputs_invalid')
        selected=(stage['result']['job_ids'] if operation=='plan' else [stage['result']['id']])
        if operation!='plan':assets_by_id={selected[0]:facts}
        result_ids=[x['id'] for x in stage['final']['queue']['items']]
        if not set(selected)<=set(result_ids):fail('native_stage_identity_mismatch',503)
        return {'task':task,'stage':stage,'assets':assets_by_id,'ec':ec,'reason':args['reason'],'request':copy.deepcopy(args)}
    def _execute(self,incoming,name,args,operation):
        validate(name,args)
        p,grant=self._owner(incoming,name,True)
        if not callable(self.admission):fail('native_authoring_admission_missing',503)
        request_hash=digest({'name':name,'args':args});binding=digest({'grant':grant.grant_reference,'session':grant.session_binding,'client':grant.client_id})
        with self.admission():
            p,grant=self._owner(incoming,name,True);prior=self.journal.prior(p,grant.client_id,args['request_id'])
            if prior:
                if prior['request_digest']!=request_hash or prior['grant_binding']!=binding:fail('native_authoring_request_conflict')
                payload=self.journal.payload(prior);saved=self.journal.receipt(prior['id'])
                if saved is not None:
                    self._owner(incoming,name,True);self._task(p,args['task_id'])
                    return {**saved,'replayed':True}
            else:
                payload=self._prepare(p,args,operation)
                self._owner(incoming,name,True)
                prior=self.journal.insert(p,grant,args['request_id'],request_hash,payload)
            completed=self.journal.phases(prior['id']);attempted=False
            try:
                for index,step in enumerate(payload['stage']['steps']):
                    if index in completed:
                        if completed[index]!=step['after']:fail('plan_phase_integrity_failed',503)
                        continue
                    p,_=self._owner(incoming,name,True);current_task=self._task(p,args['task_id'])
                    if current_task['source_lineage_digest']!=payload['task']['source_lineage_digest']:fail('native_task_changed')
                    for facts in payload['assets'].values():
                        for fact in facts:
                            if self.assets.resolve(p,fact['native_asset_id'],fact['role'])!=fact:fail('native_asset_changed')
                    self._owner(incoming,name,True)
                    attempted=True;self.port.commit(step);self.journal.phase(prior['id'],index,step['after']);completed[index]=step['after']
                p,_=self._owner(incoming,name,True)
                final=payload['stage']['final'];selected=(payload['stage']['result']['job_ids'] if operation=='plan' else [payload['stage']['result']['id']])
                items=[]
                for qid in selected:
                    item=next(row for row in final['queue']['items'] if row['id']==qid);packet=item.get('ec_packet') or {}
                    ec={k:packet[k] for k in ['ec_id','rv_id','test_id','creative_digest','creative_revision'] if k in packet}
                    items.append({'queue_id':qid,'task':payload['task'],'item':item,'assets':payload['assets'][qid],'ec':ec})
                owned=None
                if operation=='plan':
                    native=payload['stage']['result']
                    owned={'schema':'native-owned-production-plan.v1','owner':{'tenant':p.tenant,'subject':p.subject,'native_owner_id':'ceo'},
                        'task':payload['task'],'native_plan':native,'native_plan_digest':digest(native),'queue_items':items,
                        'origin':{'receipt_reference':prior['id'],'client_id':grant.client_id,'original_grant_binding':binding,
                            'request_id':args['request_id'],'request_digest':request_hash},
                        'human_creative_acceptance':None,'paid_approval':None,'ready_for_generation':False}
                receipt={'schema':'native-authoring-operation.v1','state':'committed','request_id':args['request_id'],
                    'queue_ids':selected,'native_plan_id':owned['native_plan']['id'] if owned else None,
                    'native_plan_digest':owned['native_plan']['digest'] if owned else None,'native_steps_committed':len(completed),
                    'human_acceptance_included':False,'paid_approval_included':False,'provider_calls':0,'replayed':False}
                self.journal.finish(p,prior['id'],receipt,items,owned)
                return receipt
            except Exception as error:
                if not attempted and not completed:raise
                code=getattr(error,'code','native_save_response_uncertain')
                if not isinstance(code,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,95}',code):code='native_save_response_uncertain'
                return {'schema':'native-authoring-operation.v1','state':'uncertain','request_id':args['request_id'],
                    'code':code,'native_steps_committed':len(completed),
                    'retry_same_request':True,'provider_calls':0,'private_result_withheld':True}
    def create_item(self,p,args):return self._execute(p,'generation_inbox_item_create',args,'create')
    def edit_item(self,p,args):return self._execute(p,'generation_inbox_item_edit',args,'edit')
    def create_plan(self,p,args):return self._execute(p,'generation_native_plan_create',args,'plan')
    def read_owned(self,incoming,native_plan_id):
        p,_=self._owner(incoming);record=self.journal.plan(p,native_plan_id)
        if record is None:fail('unowned_legacy_native_plan')
        native=record['native_plan']
        if (record.get('schema')!='native-owned-production-plan.v1'
                or record.get('owner')!={'tenant':p.tenant,'subject':p.subject,'native_owner_id':'ceo'}
                or native.get('id')!=native_plan_id or digest(native)!=record['native_plan_digest']
                or digest(native['jobs'])!=native['digest']):fail('owned_native_plan_integrity_failed',503)
        self._owner(incoming)
        return copy.deepcopy(record)
    def current_owned(self,incoming,native_plan_id):
        record=self.read_owned(incoming,native_plan_id);p,_=self._owner(incoming)
        task=self._task(p,record['task']['task_id'])
        if task['source_lineage_digest']!=record['task']['source_lineage_digest']:fail('owned_native_task_changed')
        snap,rows=self._rows();native=next((r for r in snap['plans']['plans'] if r['id']==native_plan_id),None)
        if native is None or native.get('digest')!=record['native_plan']['digest'] or native.get('jobs')!=record['native_plan']['jobs']:fail('owned_native_plan_changed')
        for saved in record['queue_items']:
            item=rows.get(saved['queue_id'])
            if item is None or not usable(item) or inputs_digest(item)!=inputs_digest(saved['item']):fail('owned_native_queue_changed')
            for fact in saved['assets']:
                if self.assets.resolve(p,fact['native_asset_id'],fact['role'])!=fact:fail('native_asset_changed')
        return record
    def owned_plan_context(self,incoming,args):
        validate('generation_owned_plan_context',args)
        self._owner(incoming,'generation_owned_plan_context');record=self.current_owned(incoming,args['native_plan_id'])
        native=record['native_plan']
        return {'schema':record['schema'],'owner':record['owner'],'task':record['task'],
            'native_plan':{k:copy.deepcopy(native[k]) for k in ['id','digest','status','created_at','job_ids','estimated_known_usd','max_known_usd','unknown_cost_jobs','dispatch_blocked_jobs'] if k in native},
            'jobs':[{'queue_id':row['queue_id'],'item_revision':digest(row['item']),
                'assets':public_assets(row['assets']),'ec':row['ec']} for row in record['queue_items']],
            'origin_receipt':record['origin']['receipt_reference'],'human_creative_acceptance':None,'paid_approval':None,
            'ready_for_generation':False,'store_changed':False,'provider_refresh_performed':False}
