/** Own existing personal task only. No Company publication/directory service. */
import {assertIdentity,sameAuthority,requireScope,canonical,fail,ID,packet,publicTask,sha} from '../task_bridge_candidate/self/common.mjs';
import {syncDate} from './date_sync.mjs';
const queues=globalThis[Symbol.for('hole-mcp.personal-date-sync.queue.v1')]??=new Map();
async function serial(key,work){const before=queues.get(key)??Promise.resolve();let release;const gate=new Promise(r=>{release=r;});queues.set(key,gate);await before;try{return await work();}finally{release();if(queues.get(key)===gate)queues.delete(key);}}
const CLOSED=new Set(['Done','Cancelled','Canceled']);
export function personalTask(w){
  if(!w||w.databaseId!=='db_tasks'||w.recordId!==w.values?.id)fail('not_found','Task is not in the authenticated own workspace',404);
  const v=w.values;
  if(w.archived===true||v.archived===true)fail('task_archived','Archived tasks remain archived',409);
  if(v.parentCompanyId||v.companyScope!==undefined&&v.companyScope!==null&&v.companyScope!=='personal'||v.companyOwnerDeviceId||v.companyCalendarOwnerDeviceId)
    fail('personal_scope_required','Only the retained own personal link is supported',403);
  if(CLOSED.has(v.status))fail('task_closed','Closed tasks cannot be date reconciled',409);
  if(Object.keys(v).length>128||Object.keys(v).some(k=>k.length>100)||Buffer.byteLength(canonical(v))>65536)fail('native_size_bound','Native task exceeds the reviewed bound',409);
  return v;
}
/** Unknown Calendar-shaped fields fail closed as well as current native keys. */
export function policyPreview(h,v){
  const fields=Object.keys(v).filter(k=>/^scheduled(?:Start|End)$/.test(k)||/calendar/i.test(k)&&k!=='holefmPlanCalendarPolicy');
  const calendar_fields=fields.filter(k=>v[k]!==undefined&&v[k]!==null&&v[k]!==''&&v[k]!==false&&!(k==='calendarSyncStatus'&&v[k]==='local_only'));
  for(const name of ['deadline','holefmPlanDate'])if(v[name]!==undefined&&v[name]!==null&&(typeof v[name]!=='string'||!h.domain.validPlanningDate(v[name])))fail('invalid_planned_date','Use an existing valid saved date',409);
  const present=Object.hasOwn(v,'holefmPlanCalendarPolicy'),policy=v.holefmPlanCalendarPolicy;
  const war=policy==='war_map_only'&&calendar_fields.length===0;
  const legacy=!present&&calendar_fields.length===0;
  return {current_policy:policy??null,policy_present:present,calendar_fields_present:calendar_fields.sort(),
    eligible:war,legacy_adoption_eligible:legacy,requires_explicit_adoption:legacy,
    blocker:war?null:legacy?'explicit_legacy_policy_adoption_required':policy==='native_calendar'?'native_calendar_policy':'calendar_or_policy_conflict'};
}
export class NativePersonalDateSync{
  constructor({access,current,sourceCurrent,enabled=false,syncEnabled=false}={}){if(typeof syncEnabled!=='boolean'||typeof enabled!=='boolean')fail('invalid_configuration');Object.assign(this,{access,current,sourceCurrent,enabled,syncEnabled});}
  async authority(request){if(!this.enabled)fail('date_sync_activation_required');if(!this.access||typeof this.current!=='function')fail('authority_unavailable');const i=assertIdentity(await this.current(request));requireScope(i,'self.read');requireScope(i,'marketing.read');return i;}
  async fresh(request,i){sameAuthority(i,await this.current(request));}
  async source(i,id){if(typeof this.sourceCurrent!=='function'||!/^wp_[a-f0-9]{24}$/.test(id??''))fail('source_unavailable');requireScope(i,'marketing.read');return packet(await this.sourceCurrent(i,id),i);}
  async checkedSource(i,p){const fresh=await this.source(i,p.task_id);if(canonical(fresh)!==canonical(packet(p,i)))fail('source_revision_conflict','Current Marketing source changed',409);return fresh;}
  state(h,i,p,id){
    packet(p,i);const n=Number(h.database.db.prepare('SELECT COUNT(*) n FROM workspace_records').get().n);
    if(n>2000)fail('native_size_bound','Native workspace requires a reviewed bounded task index',409);
    const rows=h.database.listWorkspaceRecordWrappers('db_tasks');if(Buffer.byteLength(canonical(rows))>2_000_000)fail('native_size_bound','Task data exceeds the reviewed read bound',409);
    const matches=rows.filter(w=>w.values?.holefmRef===p.holefmRef);
    if(matches.length>1)fail('duplicate_native_link','Duplicate saved links require owner review',409);
    const wrapper=h.database.get('workspaceRecords','db_tasks:'+id),v=personalTask(wrapper);
    if(matches.length!==1||matches[0].recordId!==id||v.holefmRef!==p.holefmRef)fail('source_binding_mismatch','The retained task must bind the exact canonical Marketing source',409);
    return {wrapper,policy:policyPreview(h,v),revision:sha({domain:'personal-linked-date-sync.v1',subject:i.subject,account_id:i.account_id,
      wrapper,source_revision:p.source_revision,canonical_source_key:p.canonical_source_key})};
  }
  dateContext(p,st){const v=st.wrapper.values,w=publicTask(st.wrapper);return {schema:'self-personal-linked-date-context.v1',revision:st.revision,
    source:{task_id:p.task_id,holefmRef:p.holefmRef,canonical_source_key:p.canonical_source_key,revision:p.source_revision,team_revision:p.team_revision},
    task:Object.fromEntries(['self_task_id','title','status','scope','archived','deadline','plannedWeekStart','holefmRef','calendar_action_performed'].map(k=>[k,w[k]])),
    native:{holefmPlanDate:v.holefmPlanDate??null,holefmPlanCalendarPolicy:v.holefmPlanCalendarPolicy??null,policy_present:Object.hasOwn(v,'holefmPlanCalendarPolicy'),calendar_fields_present:st.policy.calendar_fields_present},
    eligibility:st.policy,source_sync:{enabled:this.syncEnabled,owner:false,completion:false},calendar_action_performed:false,
    server_time:new Date().toISOString(),provider_observed_at:null};}
  async sync_context(request,p,id){if(!ID.test(id??''))fail('invalid_arguments');const i=await this.authority(request);await this.checkedSource(i,p);
    const h=await this.access.open(i,{readOnly:true});try{h.store.db.exec('BEGIN');h.database.db.exec('BEGIN');const r=this.dateContext(p,this.state(h,i,p,id));await this.fresh(request,i);h.recheck();return r;}
    finally{if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');h.close();}}
  sync_date(request,p,args,sourceCommit){return serial(this.access?.data??this,()=>syncDate(this,request,p,args,sourceCommit));}
}
