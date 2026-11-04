/** Disabled local candidate. The canonical Self task is native; these receipts
 * only record retry/publication state. No Marketing, Calendar or network call. */
import {randomUUID} from 'node:crypto';
import {nativeSavepoints} from '../../task_bridge_candidate/self/domain.mjs';
import {assertIdentity,sameAuthority,requireScope,packet,mutationArgs,closed,fail,sha,canonical,own,ID,revision,publicTask} from '../../task_bridge_candidate/self/common.mjs';
const RECEIPT='hole_mcp_linked_task_receipt_v1:';
const MAX_EVENTS=2000,MAX_TASKS=2000,MAX_BYTES=2_000_000;
const queueSymbol=Symbol.for('hole-mcp.self-task-bridge.queue.v1');
const queues=globalThis[queueSymbol]??=new Map();
async function serialize(key,operation){
  const before=queues.get(key)??Promise.resolve();let release;const gate=new Promise(r=>{release=r;});queues.set(key,gate);
  await before;try{return await operation();}finally{release();if(queues.get(key)===gate)queues.delete(key);}
}
const readPrefix='self.company.read',writePrefix='self.company.tasks.write';
const getWrapper=(d,id)=>d.get('workspaceRecords','db_tasks:'+id);
function wrappers(d){
  const n=Number(d.db.prepare('SELECT COUNT(*) n FROM workspace_records').get().n);
  if(n>MAX_TASKS)fail('native_size_bound','Native workspace requires a reviewed bounded task index',409);
  const rows=d.listWorkspaceRecordWrappers('db_tasks');if(Buffer.byteLength(canonical(rows))>MAX_BYTES)fail('native_size_bound','Task data exceeds the read bound',409);return rows;
}
function hub(h){
  const m=h.membership(),count=h.store.syncEventCount(m.org.id,'company');
  if(count>MAX_EVENTS)fail('native_size_bound','Company event history requires a reviewed target index',409);
  const events=h.store.syncEventsAfter(m.org.id,'company',{},MAX_EVENTS+1);
  if(events.length>MAX_EVENTS||Buffer.byteLength(canonical(events))>MAX_BYTES)fail('native_size_bound','Company event history exceeds the read bound',409);
  return events.filter(e=>e.databaseId==='db_tasks');
}
function stateFor(events,id){
  const history=events.filter(e=>e.recordId===id);let head=null,record=null,archived=false,conflict=false;
  for(const e of history){
    if(!ID.test(e.id??'')||!ID.test(e.originDeviceId??'')||!Number.isSafeInteger(e.sequence)||e.sequence<1||!['record','archive','unshare'].includes(e.kind))fail('native_event_invalid','Invalid saved Company event',409);
    if((e.baseEventId??null)!==head&&!(head&&e.resolvedHeadIds?.includes(head))){conflict=true;continue;}
    if(e.kind==='record'){
      if(e.record?.id!==id||e.record.companyScope!=='company')fail('native_event_invalid','Saved Company task scope is invalid',409);
      record=e.record;archived=false;
    }else archived=true;
    head=e.id;
  }
  return history.length?{head,record,archived,conflict,history}:null;
}
function safeHub(s){return s?{head:s.head,record:s.record,archived:s.archived,conflict:s.conflict}:null;}
function assertTask(w){
  if(!w||w.databaseId!=='db_tasks'||!w.values||w.recordId!==w.values.id)fail('not_found','Task not found in the authenticated Self workspace',404);
  if(w.archived===true||w.values.archived===true)fail('task_archived','Archived tasks remain archived',409);
  if(w.values.parentCompanyId)fail('company_mirror_unsupported','Use the canonical native Company task',409);
}
function immutableSetting(db,key,value,server=false){
  const getter=server?()=>db.getSetting(key):()=>db.getSetting(key);
  if(getter()!==undefined)fail('request_conflict','A receipt already exists',409);
  db.setSetting(key,canonical(value));
}
function receiptKey(i,request){return RECEIPT+sha([i.subject,i.account_id,i.client_id,i.grant_id,request]);}
function readReceipt(d,i,a,digest){const raw=d.getSetting(receiptKey(i,a.request_id));if(!raw)return null;const r=JSON.parse(raw);
  if(r.request_digest!==digest)fail('request_conflict','Request ID was reused with different task instructions',409);return r;}
function publicMembers(m){return m.members.map(r=>({member_id:r.member_id,name:r.name,login:r.login,role:r.role}));}

export class NativeSelfTaskBridge{
  constructor({access,current,sourceCurrent,enabled=false}={}){this.access=access;this.current=current;this.sourceCurrent=sourceCurrent;this.enabled=enabled;}
  async authority(request){
    if(!this.enabled)fail('task_bridge_disabled','The proposed task bridge is disabled',503);
    if(!this.access||typeof this.current!=='function')fail('authority_unavailable','Current authenticated native authority is required',503);
    const i=assertIdentity(await this.current(request));requireScope(i,'self.read');requireScope(i,'marketing.read');return i;
  }
  async fresh(request,i){sameAuthority(i,await this.current(request));}
  async source(i,id){
    if(typeof this.sourceCurrent!=='function'||!/^wp_[a-f0-9]{24}$/.test(id??''))fail('source_unavailable','A fixed current native Marketing task reader is required',503);
    requireScope(i,'marketing.read');return packet(await this.sourceCurrent(i,id),i);
  }
  async assignees(request){
    const i=await this.authority(request);requireScope(i,readPrefix);const h=await this.access.open(i,{readOnly:true});
    try{const m=h.members();await this.fresh(request,i);h.recheck();return {schema:'self-company-assignees.v1',revision:m.revision,team_revision:m.team_revision,
      organization:{name:m.org.name},members:publicMembers(m),server_time:new Date().toISOString(),provider_observed_at:null};}finally{h.close();}
  }
  linkState(h,i,p){
    const matches=wrappers(h.database).filter(w=>w.values?.holefmRef===p.holefmRef);
    if(matches.length>1)fail('duplicate_native_link','Multiple saved native links require owner review',409);
    let shared=null,m=null;
    if(i.scopes.includes(readPrefix)){
      m=h.members();const events=hub(h);const ids=[...new Set(events.filter(e=>e.record?.holefmRef===p.holefmRef).map(e=>e.recordId))];
      if(ids.length>1)fail('duplicate_company_link','Multiple Company canonical links require owner review',409);
      if(ids.length)shared=stateFor(events,ids[0]);
      if(shared?.conflict)fail('company_conflict','Native Company conflict must be resolved in Self',409);
    }
    const w=matches[0]??null;
    if(w?.values?.companyScope==='company')requireScope(i,readPrefix);
    return {wrapper:w,shared,m,revision:sha({native:revision(i,w,safeHub(shared),m?.revision??null),source_revision:p.source_revision,canonical_source_key:p.canonical_source_key})};
  }
  async context(request,task_id){
    const i=await this.authority(request),p=await this.source(i,task_id),h=await this.access.open(i,{readOnly:true});
    try{const s=this.linkState(h,i,p);await this.fresh(request,i);h.recheck();return this.linkResult(p,s); }finally{h.close();}
  }
  linkResult(p,s){return {schema:'marketing-self-link-context.v1',revision:s.revision,source:{task_id:p.task_id,holefmRef:p.holefmRef,
      canonical_source_key:p.canonical_source_key,revision:p.source_revision,team_revision:p.team_revision,title:p.title,owner:p.owner.login,eligible:p.source_eligible},
    existing:publicTask(s.wrapper)??(s.shared?publicTask({recordId:s.shared.record.id,values:s.shared.record,archived:s.shared.archived}):null),
    existing_scope:s.wrapper?(s.wrapper.values.companyScope==='company'?'company':'personal'):s.shared?'company':null,
    link_allowed:!s.wrapper&&!s.shared&&p.source_eligible&&['planned','in_progress','blocked','waiting'].includes(p.status),
    company_creation:{enabled:false,blocker:'company_link_semantics_unreviewed'},calendar_action_performed:false,
    server_time:new Date().toISOString(),provider_observed_at:null};}
  async link(request,task_id,args){
    return serialize(this.access?.data??this,()=>this._link(request,task_id,args));
  }
  async _link(request,task_id,args){
    mutationArgs(args,'link');const i=await this.authority(request),p=await this.source(i,task_id);
    requireScope(i,args.scope==='company'?writePrefix:'self.tasks.write');
    const h=await this.access.open(i,{readOnly:false}),digest=sha({action:'link',task_id,args});
    try{
      h.database.db.exec('BEGIN IMMEDIATE');
      try{
        await this.fresh(request,i);h.recheck();const prior=readReceipt(h.database,i,args,digest);if(prior){h.database.db.exec('ROLLBACK');return {...prior.result,replayed:true};}
        const fresh=await this.source(i,task_id);if(canonical(p)!==canonical(fresh))fail('source_revision_conflict','Marketing task changed before Add to Self',409);
        const s=this.linkState(h,i,p);
        if(s.wrapper||s.shared){
          const result={...this.linkResult(p,s),outcome:'existing_link',scope_existing:args.scope!==(s.wrapper?.values.companyScope==='company'||!s.wrapper?'company':'personal'),
            created:false,archived_preserved:s.wrapper?.archived===true||s.shared?.archived===true,replayed:false};
          immutableSetting(h.database,receiptKey(i,args.request_id),{request_digest:digest,result});h.database.db.exec('COMMIT');return result;
        }
        if(args.expected_revision!==s.revision)fail('revision_conflict','Saved native link state changed',409);
        if(args.scope==='company')fail('company_link_semantics_unreviewed','New Company links require a reviewed native date/owner backlink design',409);
        if(!p.source_eligible||!['planned','in_progress','blocked','waiting'].includes(p.status))fail('source_ineligible','The Marketing task is not currently open and eligible',409);
        const native=Object.create(h.domain.PlanningService.prototype);native.database=h.database;native.calendar=undefined;native.changed=undefined;
        native.taskCalendarWrites=new Map();native.workBlockCalendarWrites=new Map();
        await nativeSavepoints(h.database,()=>native.saveTask({id:randomUUID(),title:p.title,status:'Backlog',
          deadline:p.scheduled_date??undefined,holefmPlanCalendarPolicy:'war_map_only',successCondition:p.details||'Done in hole.fm Weekly work.',
          taskType:'Output',holefmRef:p.holefmRef,holefmPlanDate:p.scheduled_date??undefined,
          notes:'From hole.fm Weekly work. Ticking it done here marks it done in Marketing too.'}));
        const after=wrappers(h.database).find(w=>w.values?.holefmRef===p.holefmRef);assertTask(after);
        // Canonical source stays in the receipt; do not add an invented task field
        // to the native record or alter native feed/push semantics.
        const result={schema:'self-task-link-result.v1',outcome:'created',created:true,task:publicTask(after),revision:revision(i,after,null,null),
          source_revision:p.source_revision,canonical_source_key:p.canonical_source_key,calendar_action_performed:false,marketing_sync:'native_saved_link',replayed:false};
        const beforeCommitSource=await this.source(i,task_id);if(canonical(p)!==canonical(beforeCommitSource))fail('source_revision_conflict','Marketing source changed before the native Add commit',409);
        await this.fresh(request,i);h.recheck();
        await nativeSavepoints(h.database,()=>this.audit(h,i,'link',args,after.recordId,p.source_revision));
        immutableSetting(h.database,receiptKey(i,args.request_id),{request_digest:digest,result,source:p.canonical_source_key});
        h.database.db.exec('COMMIT');return result;
      }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');throw e;}
    }finally{h.close();}
  }
  taskState(h,i,id){
    let w=getWrapper(h.database,id),s=null,m=null;
    if(w?.values?.companyScope==='company'||!w&&i.scopes.includes(readPrefix)){
      requireScope(i,readPrefix);m=h.members();s=stateFor(hub(h),id);
      if(s?.conflict)fail('company_conflict','Resolve the native Company conflict before planning',409);
      if(!w&&s?.record)w={id:'db_tasks:'+id,databaseId:'db_tasks',recordId:id,values:s.record,archived:s.archived};
    }
    if(!w||typeof w.values?.holefmRef!=='string'||!/^plan:wp_[a-f0-9]{24}$/.test(w.values.holefmRef))fail('not_found','A linked native task was not found in this authorized workspace',404);
    return {wrapper:w,shared:s,m,revision:revision(i,w,safeHub(s),m?.revision??null)};
  }
  async linkedContext(request,self_task_id){
    if(!ID.test(self_task_id??''))fail('invalid_arguments','Invalid native task ID',400);const i=await this.authority(request),h=await this.access.open(i,{readOnly:true});
    try{const s=this.taskState(h,i,self_task_id);await this.fresh(request,i);h.recheck();return {schema:'self-linked-task-context.v1',revision:s.revision,task:publicTask(s.wrapper),
      company_revision:s.shared?.head??null,planning_allowed:s.wrapper.archived!==true&&s.wrapper.values.archived!==true,
      native_marketing_sync:s.wrapper.values.companyScope==='company'?'unsupported_company_backlink':'native_saved_link',calendar_action_performed:false,
      server_time:new Date().toISOString(),provider_observed_at:null};}finally{h.close();}
  }
  audit(h,i,action,a,id,source_revision=null){
    h.database.audit('hole_mcp_task_link_plan_v1',{subject:i.subject,client_id:i.client_id,grant_id:i.grant_id,action,task_id:id,
      request_id:a.request_id,reason:a.reason,source_revision});
  }
  dates(domain,a,before){
    const p={};for(const k of ['deadline','plannedWeekStart'])if(own(a,k)){
      if(a[k]!==null&&(typeof a[k]!=='string'||!domain.validPlanningDate(a[k])))fail('invalid_arguments','Use a valid date or null',400);p[k]=a[k]===null?undefined:a[k];
    }
    const merged={...before,...p};if(merged.deadline&&merged.plannedWeekStart){
      const n=(Date.parse(merged.deadline+'T00:00:00Z')-Date.parse(merged.plannedWeekStart+'T00:00:00Z'))/86400000;
      if(!Number.isFinite(n)||n<0||n>6)fail('invalid_arguments','Deadline must fall in the selected native planned week',400);
    }return p;
  }
  async plan(request,args){
    return serialize(this.access?.data??this,()=>this._plan(request,args));
  }
  async _plan(request,args){
    mutationArgs(args,'plan');const i=await this.authority(request),h=await this.access.open(i,{readOnly:false});
    let serverTx=false;const digest=sha({action:'plan',args});
    try{
      // Registry/hub first, then personal workspace: the native organization
      // writer's lock order. There is no SQL+JSON or two-file atomicity claim.
      h.store.db.exec('BEGIN');serverTx=true;h.database.db.exec('BEGIN IMMEDIATE');
      await this.fresh(request,i);h.recheck();let prior=readReceipt(h.database,i,args,digest);
      if(prior){if(prior.result.task.scope==='company')fail('company_write_requires_activation','Company writes require a separately reviewed native hub writer',403);requireScope(i,prior.result.task.scope==='company'?writePrefix:'self.tasks.write');h.database.db.exec('ROLLBACK');const published=this.publish(h,prior);h.store.db.exec('COMMIT');serverTx=false;return {...prior.result,replayed:true,...published};}
      const s=this.taskState(h,i,args.self_task_id);assertTask(s.wrapper);
      if(s.revision!==args.expected_revision)fail('revision_conflict','Native task or membership changed',409);
      const company=s.wrapper.values.companyScope==='company';if(company)fail('company_write_requires_activation','Company writes require a separately reviewed native hub writer',403);requireScope(i,company?writePrefix:'self.tasks.write');
      if(company){
        if(!['owner','admin'].includes(s.m.role))fail('company_manager_required','Shared reassignment and planning require a native owner or admin');
        if(!s.shared?.head||s.shared.archived)fail('company_hub_unavailable','A current retained canonical Company task is required',409);
        // Import only this authorized canonical task through the actual domain.
        // Existing native conflicts abort; no other private workspace is opened.
        for(const event of s.shared.history)await nativeSavepoints(h.database,()=>h.database.applyCompanyEvents([event]));
        const localHead=h.database.db.prepare("SELECT event_id FROM company_sync_heads WHERE database_id='db_tasks' AND record_id=?").get(args.self_task_id)?.event_id;
        if(localHead!==s.shared.head)fail('company_conflict','The local native Company head cannot fast-forward safely',409);
      }else if(own(args,'assignee_member_id'))fail('private_workspace_forbidden','Personal tasks cannot be assigned into another private workspace');
      const before=getWrapper(h.database,args.self_task_id);assertTask(before);const changes=this.dates(h.domain,args,before.values);
      if(company&&own(args,'assignee_member_id')){
        const member=s.m.members.find(r=>r.member_id===args.assignee_member_id);if(!member)fail('assignee_binding_unavailable','Choose a current verified Company member',409);
        changes.assigneeDeviceIds=[member.device_id];changes.assigneeMode='explicit';
      }
      const nativeBefore=h.database.companyEventCursors();
      await nativeSavepoints(h.database,()=>h.database.saveWorkspaceRecord('db_tasks',{...before.values,...changes,id:args.self_task_id}));
      const after=getWrapper(h.database,args.self_task_id);assertTask(after);
      const events=company?h.database.companyEventsAfter(nativeBefore).filter(e=>e.databaseId==='db_tasks'&&e.recordId===args.self_task_id):[];
      if(company&&events.length>1)fail('native_event_contract_changed','Planning produced an unexpected Company event batch',409);
      const result={schema:'self-task-plan-result.v1',task:publicTask(after),revision:revision(i,after,company?safeHub(stateFor([...s.shared.history,...events],args.self_task_id)):null,s.m?.revision??null),
        self_committed:true,marketing_committed:false,marketing_sync:company?'unsupported_company_backlink':'native_sync_pending',
        company_publication:company?'pending':'not_applicable',calendar_action_performed:false,replayed:false};
      await this.fresh(request,i);h.recheck();
      if(company&&h.members().revision!==s.m.revision)fail('company_membership_changed','Current native membership changed before commit',409);
      await nativeSavepoints(h.database,()=>this.audit(h,i,'plan',args,args.self_task_id));
      const r={request_digest:digest,result,events,org_id:s.m?.org.id??null};immutableSetting(h.database,receiptKey(i,args.request_id),r);
      h.database.db.exec('COMMIT');
      const published=this.publish(h,r);h.store.db.exec('COMMIT');serverTx=false;return {...result,...published};
    }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(serverTx&&h.store.db.isTransaction)h.store.db.exec('ROLLBACK');throw e;}
    finally{h.close();}
  }
  publish(h,r){
    if(!r.events?.length)return {company_publication:r.org_id?'current':'not_applicable'};
    const m=h.members();if(m.org.id!==r.org_id)fail('company_membership_changed','Company membership changed before publication');
    // appendSyncEvents is native and normally opens its own transaction. Here
    // its callback joins the already-held native hub IMMEDIATE transaction.
    const original=h.store.transaction;h.store.transaction=work=>{
      h.store.db.exec('SAVEPOINT linked_task_publish');
      try{const result=work();h.store.db.exec('RELEASE SAVEPOINT linked_task_publish');return result;}
      catch(e){h.store.db.exec('ROLLBACK TO SAVEPOINT linked_task_publish');h.store.db.exec('RELEASE SAVEPOINT linked_task_publish');throw e;}
    };
    try{h.store.appendSyncEvents(r.org_id,'company',r.events);return {company_publication:'current'};}
    catch{return {company_publication:'pending',projection_pending:true};}
    finally{h.store.transaction=original;}
  }
}
