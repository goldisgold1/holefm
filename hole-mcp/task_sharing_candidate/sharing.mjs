/** Inactive, same-ID native task sharing. No Marketing/provider/network call. */
import {NativeSelfTaskBridge} from '../task_bridge_candidate/self/bridge.mjs';
import {nativeSavepoints} from '../task_bridge_candidate/self/domain.mjs';
import {canonical,closed,fail,HEX,ID,packet,publicTask,requireScope,sha,text} from '../task_bridge_candidate/self/common.mjs';
import {taskOnlyWrite,reciprocalChanges} from './write_guard.mjs';
import {syncDate} from './date_sync.mjs';
const PREFIX='hole_mcp_task_share_v1:',READ='self.company.read',WRITE='self.company.tasks.write';
const clean=x=>JSON.parse(JSON.stringify(x));
const queue=globalThis[Symbol.for('hole-mcp.native-task-sharing.queue.v1')]??=new Map();
async function serial(key,work){const before=queue.get(key)??Promise.resolve();let done;const next=new Promise(r=>{done=r;});queue.set(key,next);await before;try{return await work();}finally{done();if(queue.get(key)===next)queue.delete(key);}}
function args(a,kind){const fields=['self_task_id','expected_revision','request_id','reason',...(kind==='assign'?['assignee_member_id']:[])];closed(a,fields);
  if(!ID.test(a.self_task_id??'')||!HEX.test(a.expected_revision??'')||!ID.test(a.request_id??''))fail('invalid_arguments','Use a current native task ID/revision and bounded request ID',400);text(a.reason,500);
  if(kind==='assign'&&!/^member_[a-f0-9]{32}$/.test(a.assignee_member_id??''))fail('invalid_arguments','Use a current verified Company member ID',400);return a;}
const receiptKey=(i,id)=>PREFIX+sha([i.subject,i.account_id,i.client_id,i.grant_id,id]);
function receipt(h,i,a,digest){const value=h.database.getSetting(receiptKey(i,a.request_id));if(!value)return null;let r;try{r=JSON.parse(value);}catch{fail('native_receipt_invalid','Saved task receipt is invalid',409);}
  if(r.request_digest!==digest)fail('request_conflict','Request ID was reused with changed task instructions',409);return r;}
function active(w){if(!w||w.databaseId!=='db_tasks'||w.recordId!==w.values?.id)fail('not_found','Linked task is not in the authenticated workspace',404);
  if(w.archived===true||w.values.archived===true)fail('task_archived','Archived native tasks remain archived',409);
  if(w.values.parentCompanyId)fail('canonical_company_task_required','Use the retained canonical Company task',409);}

export class NativeTaskSharing extends NativeSelfTaskBridge{
  constructor({companyEnabled=false,syncEnabled=false,registryWritable=companyEnabled,...config}={}){super(config);if([companyEnabled,syncEnabled,registryWritable].some(x=>typeof x!=='boolean'))fail('invalid_configuration');this.companyEnabled=companyEnabled;this.syncEnabled=syncEnabled;this.registryWritable=registryWritable;}
  nativeCompany(h){const c=Object.create(h.domain.CompanyService.prototype);c.database=h.database;c.changed=()=>{};return c;}
  state(h,i,p,id){
    packet(p,i);const linked=this.linkState(h,i,p),s=this.taskState(h,i,id);active(s.wrapper);
    if(s.wrapper.values.holefmRef!==p.holefmRef||linked.wrapper?.recordId!==id||linked.shared&&linked.shared.record?.id!==id)
      fail('source_binding_mismatch','The exact source must bind one retained native task',409);
    const m=h.members();if(s.m&&s.m.revision!==m.revision)fail('company_membership_changed');
    if(!['owner','admin'].includes(m.role))fail('company_manager_required','Task sharing and assignment require a current native Company owner or admin');
    const c=this.nativeCompany(h),v=s.wrapper.values;
    if(Object.keys(v).length>128||Object.keys(v).some(k=>k.length>100)||Buffer.byteLength(canonical(v))>65536)fail('native_size_bound','The native task exceeds the reviewed sharing bound',409);
    for(const field of ['status','assigneeMode','completionMode','holefmPlanCalendarPolicy','companyOwnerDeviceId'])if(v[field]!==undefined&&v[field]!==null&&(typeof v[field]!=='string'||v[field].length>160))fail('native_record_invalid','Saved native task metadata is invalid',409);
    if(v.assigneeDeviceIds!==undefined&&(!Array.isArray(v.assigneeDeviceIds)||v.assigneeDeviceIds.length>32||v.assigneeDeviceIds.some(x=>!ID.test(x??''))))fail('native_record_invalid','Saved native assignee metadata is invalid',409);
    const shared=c.shareableRecord('db_tasks',v);
    const properties=h.database.get('workspaceDatabases','db_tasks')?.properties??[],detach=[];
    if(properties.length>128)fail('native_size_bound','Task relation schema exceeds the reviewed bound',409);
    for(const prop of properties){if(prop.type!=='relation')continue;const a=Array.isArray(v[prop.id])?v[prop.id]:v[prop.id]?[v[prop.id]]:[],b=Array.isArray(shared[prop.id])?shared[prop.id]:shared[prop.id]?[shared[prop.id]]:[];
      if(a.length>64||a.some(x=>typeof x!=='string'||!ID.test(x)))fail('native_relation_invalid','Saved task relation IDs exceed the closed native bound',409);
      const removed=a.filter(x=>!b.includes(x));if(removed.length)detach.push({property_id:prop.id,database_id:prop.relationDatabaseId,record_ids:removed});}
    const relationRevision=sha(properties.filter(x=>x.type==='relation').map(prop=>({property:prop,targets:(Array.isArray(v[prop.id])?v[prop.id]:v[prop.id]?[v[prop.id]]:[])
      .map(target=>({id:target,wrapper:h.database.get('workspaceRecords',`${prop.relationDatabaseId}:${target}`)??null}))})));
    const revision=sha({native:s.revision,membership:m.revision,source_revision:p.source_revision,source_key:p.canonical_source_key,relationRevision});
    const localHead=h.database.db.prepare("SELECT event_id FROM company_sync_heads WHERE database_id='db_tasks' AND record_id=?").get(id)?.event_id??null;
    const companyCurrent=v.companyScope!=='company'||Boolean(s.shared&&!s.shared.conflict&&!s.shared.archived&&localHead===s.shared.head);
    return {s,m,shared,detach,revision,localHead,companyCurrent};
  }
  result(p,state){const {s,m,detach,revision,localHead}=state,v=s.wrapper.values,company=v.companyScope==='company';
    return {schema:'self-linked-sharing-context.v1',revision,source:{task_id:p.task_id,holefmRef:p.holefmRef,canonical_source_key:p.canonical_source_key,revision:p.source_revision,team_revision:p.team_revision},
      task:publicTask(s.wrapper),native:{holefmPlanDate:v.holefmPlanDate??null,holefmPlanCalendarPolicy:v.holefmPlanCalendarPolicy??null,status:v.status??null,assigneeMode:v.assigneeMode??null,completionMode:v.completionMode??null,
        assigneeDeviceIds:Array.isArray(v.assigneeDeviceIds)?v.assigneeDeviceIds:[],companyOwnerDeviceId:v.companyOwnerDeviceId??null},
      company:{organization_id:m.org.id,membership_revision:m.revision,head:localHead,publication:company?state.companyCurrent?'current':'pending':'not_shared'},
      sharing:{same_task_id:true,currently_shared:company,visibility:'current_native_company_members',task_field_names:Object.keys(v).sort(),private_relations_detached:detach,
        enabled:this.companyEnabled,task_only_guard:'rollback_on_unrelated_native_effect'},
      source_sync:{enabled:false,owner:false,completion:false,blocker:'company_source_sync_policy_unreviewed'},calendar_action_performed:false,
      server_time:new Date().toISOString(),provider_observed_at:null};
  }
  dateContext(p,st){const v=st.s.wrapper.values,w=publicTask(st.s.wrapper);return {schema:'self-linked-sharing-context.v1',revision:st.revision,
    source:{task_id:p.task_id,holefmRef:p.holefmRef,canonical_source_key:p.canonical_source_key,revision:p.source_revision,team_revision:p.team_revision},
    task:Object.fromEntries(['self_task_id','title','status','scope','archived','deadline','plannedWeekStart','holefmRef','calendar_action_performed'].map(k=>[k,w[k]])),
    native:{holefmPlanDate:v.holefmPlanDate??null,holefmPlanCalendarPolicy:v.holefmPlanCalendarPolicy??null,status:v.status??null},
    source_sync:{enabled:this.syncEnabled,owner:false,completion:false},calendar_action_performed:false,server_time:new Date().toISOString(),provider_observed_at:null};}
  async checkedSource(i,p){const current=await this.source(i,p.task_id);if(canonical(current)!==canonical(packet(p,i)))fail('source_revision_conflict','Marketing source changed',409);return current;}
  async sync_context(request,p,id){if(!ID.test(id??''))fail('invalid_arguments');const i=await this.authority(request);await this.checkedSource(i,p);const h=await this.access.open(i,{readOnly:true});
    try{h.store.db.exec('BEGIN');h.database.db.exec('BEGIN');const st=this.state(h,i,p,id),r=this.dateContext(p,st);await this.fresh(request,i);h.recheck();return r;}
    finally{if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');h.close();}}
  async context(request,p,id){if(!ID.test(id??''))fail('invalid_arguments','Invalid native task ID',400);const i=await this.authority(request);await this.checkedSource(i,p);
    const h=await this.access.open(i,{readOnly:true});try{h.store.db.exec('BEGIN');h.database.db.exec('BEGIN');const r=this.result(p,this.state(h,i,p,id));await this.fresh(request,i);h.recheck();return r;}
    finally{if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');h.close();}}
  async mutate(request,p,a,kind){args(a,kind);return serial(this.access?.data??this,async()=>{
    const i=await this.authority(request);requireScope(i,READ);requireScope(i,WRITE);if(kind==='share')requireScope(i,'self.tasks.write');
    if(!this.companyEnabled)fail('company_activation_required','Native Company sharing/assignment is not activated',403);
    await this.checkedSource(i,p);const h=await this.access.open(i,{readOnly:false}),digest=sha({kind,source:{task_id:p.task_id,canonical_source_key:p.canonical_source_key,holefmRef:p.holefmRef},args:a});let committed=false;
    try{h.store.db.exec('BEGIN IMMEDIATE');h.database.db.exec('BEGIN IMMEDIATE');await this.fresh(request,i);h.recheck();const m=h.members();
      if(!['owner','admin'].includes(m.role))fail('company_manager_required','Native Company owner/admin required');
      const prior=receipt(h,i,a,digest);
      if(prior){const local=h.database.get('workspaceRecords','db_tasks:'+a.self_task_id);active(local);if(local.values.holefmRef!==p.holefmRef||local.values.companyScope!=='company'||prior.org_id!==m.org.id)fail('native_receipt_stale','Native shared receipt is no longer current',409);
        const r={...prior.result,replayed:true,historical_receipt:true,current_task:publicTask(local),...this.publish(h,prior)};h.database.db.exec('ROLLBACK');h.store.db.exec('COMMIT');return r;}
      const st=this.state(h,i,p,a.self_task_id);if(a.expected_revision!==st.revision)fail('revision_conflict','Native task, source or membership changed',409);
      if(!st.companyCurrent)fail('company_projection_stale','Publish/refresh the retained native Company task before another mutation',409);
      const before=st.s.wrapper.values;if(['Done','Cancelled'].includes(String(before.status)))fail('task_closed','Closed tasks cannot be shared or reassigned through this lane',409);
      if(before.completionMode==='everyone'||before.assigneeMode==='inherit')fail('completion_policy_required','Everyone/inherited completion semantics require explicit native policy review',409);
      const nativeBefore=h.database.companyEventCursors();let wanted,reciprocals=new Map();
      if(kind==='share'){
        if(before.companyScope==='company')fail('already_shared','The exact native task is already Company shared; use assignment',409);
        if(before.companyOwnerDeviceId&&before.companyOwnerDeviceId!==h.database.companyDeviceId())fail('native_owner_binding_mismatch','An existing personal task has a different native Company owner',409);
        if(!p.source_eligible||!['planned','in_progress','blocked','waiting'].includes(p.status))fail('source_ineligible','Share only an open eligible native Marketing task',409);
        wanted={...st.shared,companyScope:'company',companyOwnerDeviceId:before.companyOwnerDeviceId??h.database.companyDeviceId(),...(before.calendarEventId?{companyCalendarOwnerDeviceId:h.database.companyDeviceId()}: {})};
        reciprocals=reciprocalChanges(h.database,before,wanted);
      }else{
        if(before.companyScope!=='company'||!st.s.shared?.head)fail('shared_scope_required','Explicit native sharing is required before assignment',409);
        const targets=st.m.members.filter(m=>m.member_id===a.assignee_member_id);if(targets.length!==1)fail('assignee_binding_unavailable','Use one current verified Company member',409);
        wanted={...before,assigneeMode:'override',assigneeDeviceIds:[targets[0].device_id]};
        reciprocals=reciprocalChanges(h.database,before,wanted);
      }
      const evidence=await taskOnlyWrite(h.database,{task_id:a.self_task_id,expected_task:wanted,reciprocals},()=>nativeSavepoints(h.database,()=>kind==='share'?this.nativeCompany(h).share('db_tasks',a.self_task_id):h.database.saveWorkspaceRecord('db_tasks',wanted)));
      const after=h.database.get('workspaceRecords','db_tasks:'+a.self_task_id);active(after);
      const events=h.database.companyEventsAfter(nativeBefore).filter(e=>e.databaseId==='db_tasks'&&e.recordId===a.self_task_id);
      if(events.length>1||kind==='share'&&events.length!==1)fail('native_event_contract_changed','Native sharing event contract changed',409);
      await this.checkedSource(i,p);await this.fresh(request,i);h.recheck();if(h.members().revision!==st.m.revision)fail('company_membership_changed','Membership changed before the native commit');
      const result={schema:'self-native-task-sharing-result.v1',action:kind,task:publicTask(after),same_task_id:true,self_committed:true,company_publication:'pending',
        marketing_committed:false,marketing_sync:'policy_review_required',source_revision:p.source_revision,canonical_source_key:p.canonical_source_key,calendar_action_performed:false,
        write_evidence:evidence,private_relations_detached:kind==='share'?st.detach:[],replayed:false};
      h.database.audit('hole_mcp_native_task_sharing_v1',{action:kind,subject:i.subject,client_id:i.client_id,grant_id:i.grant_id,task_id:a.self_task_id,holefmRef:p.holefmRef,
        request_id:a.request_id,reason:a.reason,source_revision:p.source_revision,evidence_digest:sha(evidence)});
      const saved={schema:'self-native-task-sharing-receipt.v1',request_digest:digest,result,events,org_id:st.m.org.id};
      const key=receiptKey(i,a.request_id);if(h.database.getSetting(key)!==undefined)fail('request_conflict');h.database.setSetting(key,canonical(saved));
      h.database.db.exec('COMMIT');committed=true;const published=this.publish(h,saved);h.store.db.exec('COMMIT');return {...result,...published};
    }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');if(committed){e.self_committed=true;e.company_publication='pending';}throw e;}
    finally{h.close();}
  });}
  share(request,p,a){return this.mutate(request,p,a,'share');}
  assign(request,p,a){return this.mutate(request,p,a,'assign');}
  sync_date(request,p,a,commit){return serial(this.access?.data??this,()=>syncDate(this,request,p,a,commit));}
  /** Trusted server callback only. No handles escape. Marketing CAS must never
   * call another Self worker while the registry→own workspace locks are held. */
  guard(request,p,a,work){closed(a,['self_task_id','expected_revision','request_id','reason']);args(a,'guard');if(typeof work!=='function')fail('authority_unavailable');
    return serial(this.access?.data??this,async()=>{const i=await this.authority(request);requireScope(i,READ);requireScope(i,WRITE);
      if(!this.companyEnabled)fail('company_activation_required');await this.checkedSource(i,p);const h=await this.access.open(i,{readOnly:false});
      try{h.store.db.exec('BEGIN IMMEDIATE');h.database.db.exec('BEGIN IMMEDIATE');await this.fresh(request,i);h.recheck();const st=this.state(h,i,p,a.self_task_id);
        if(st.revision!==a.expected_revision)fail('revision_conflict');const context=this.result(p,st);let done=false;
        const assertCurrent=async()=>{if(done)fail('native_handle_closed');await this.fresh(request,i);h.recheck();if(this.state(h,i,p,a.self_task_id).revision!==st.revision)fail('revision_conflict');await this.checkedSource(i,p);};
        await assertCurrent();const result=await work({context:clean(context),assertCurrent});done=true;
        await this.fresh(request,i);h.recheck();if(this.state(h,i,p,a.self_task_id).revision!==st.revision)fail('revision_conflict');
        h.database.db.exec('COMMIT');h.store.db.exec('COMMIT');return result;
      }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');throw e;}finally{h.close();}
    });}
}
