/** 2026-10-18 owner-requested Self planning writes: outcome/input goals and War Map notes,
 * plus read-only Company assignment evidence for the linked Marketing owner sync.
 * Writes use the app's own AppDatabase.saveWorkspaceRecord (its workspace:save-record route)
 * inside one IMMEDIATE transaction with an idempotency receipt and an audit event.
 * No Calendar, Company event, task, schema, provider or network change. */
import {createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {existsSync,realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {fail,nativeSavepoints} from '../self_task_writes.mjs';
import {loadSelfDomain} from '../domain_loader.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex');
const stable=x=>JSON.stringify(x,(_k,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const own=(o,k)=>o&&Object.prototype.hasOwnProperty.call(o,k);
const ID=/^[A-Za-z0-9_.:@-]{1,160}$/,REQ=/^[A-Za-z0-9_.:-]{1,120}$/,HEX=/^[0-9a-f]{64}$/,WP=/^wp_[a-f0-9]{24}$/;
const validDate=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
const addDays=(d,n)=>new Date(Date.parse(d+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
export const revisionOf=wrapper=>hash(JSON.stringify(wrapper));
const RECEIPT='hole_mcp_planning_receipt_v1:';
const STATUSES=['Backlog','Active','Scheduled','Doing','Paused'];   // Done uses the native completion/reward flow

// ---------- native planning periods (same rules as the app's planning-period module) ----------
function yearStart(database){
  const m=/^(0[1-9]|1[0-2])-([0-2]\d|3[01])$/.exec(String(database.getSetting('planning_year_start_date_v2')??''));
  if(m){const month=Number(m[1]),day=Number(m[2]);if(day>=1&&day<=new Date(Date.UTC(2024,month,0)).getUTCDate())return {month,day};}
  return {month:9,day:28};
}
const fmt=d=>new Date(d+'T12:00:00Z').toLocaleString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
function anchor(y,n,month,day){const r=new Date(Date.UTC(y,month-1+n,1)),last=new Date(Date.UTC(r.getUTCFullYear(),r.getUTCMonth()+1,0)).getUTCDate();
  return new Date(Date.UTC(r.getUTCFullYear(),r.getUTCMonth(),Math.min(day,last))).toISOString().slice(0,10);}
function monthPeriod(y,n,{month,day}){
  if(day===1){const s=new Date(Date.UTC(y,month-1+n,1)).toISOString().slice(0,10),e=addDays(new Date(Date.UTC(y,month+n,1)).toISOString().slice(0,10),-1);
    return {type:'month',year:y,index:n,start:s,end:e,label:new Date(s+'T12:00:00Z').toLocaleString('en-US',{month:'short',timeZone:'UTC'})};}
  const s=anchor(y,n,month,day),e=addDays(anchor(y,n+1,month,day),-1);return {type:'month',year:y,index:n,start:s,end:e,label:`${fmt(s)}–${fmt(e)}`};
}
function quarterPeriod(y,q,ys){const a=monthPeriod(y,(q-1)*3,ys),b=monthPeriod(y,(q-1)*3+2,ys);
  return {type:'quarter',year:y,index:q,start:a.start,end:b.end,label:ys.day===1?`Q${q} · ${a.label}–${b.label}`:`Q${q} · ${fmt(a.start)}–${fmt(b.end)}`};}
const planningYear=(date,{month,day})=>Number(date.slice(0,4))-(date.slice(5,10)<`${String(month).padStart(2,'0')}-${String(day).padStart(2,'0')}`?1:0);
function periodsAround(start,end,ys){
  const out=[];for(let y=planningYear(start,ys)-1;y<=planningYear(end,ys)+1;y++){
    for(let n=0;n<12;n++)out.push(monthPeriod(y,n,ys));for(let q=1;q<=4;q++)out.push(quarterPeriod(y,q,ys));}
  return out.filter(p=>p.start<=end&&p.end>=start);
}
function nativePeriod(database,type,key){
  if(!['month','quarter'].includes(type)||!validDate(key))fail('invalid_arguments','Use a native month or quarter and its start date',400);
  const ys=yearStart(database),p=periodsAround(key,key,ys).find(x=>x.type===type&&x.start===key);
  if(!p)fail('period_not_native',`${key} does not start a native Self ${type} (planning year starts ${String(ys.month).padStart(2,'0')}-${String(ys.day).padStart(2,'0')})`,409);
  return p;
}
function marketingWeeks(start,end){
  // Marketing (core/goals.py, Weekly planner): Monday–Sunday weeks; a week's OKR month holds its Thursday.
  const weeks=[];let d=addDays(start,-((new Date(start+'T00:00:00Z').getUTCDay()+6)%7));
  while(d<=end){weeks.push({start:d,end:addDays(d,6),okr_month:addDays(d,3).slice(0,7)});d=addDays(d,7);}
  return weeks;
}
export function boundaries(database,start,end){
  const ys=yearStart(database),periods=periodsAround(start,end,ys),weeks=marketingWeeks(start,end);
  const exactWeek=weeks.length===1&&weeks[0].start===start&&weeks[0].end===end;
  const exactNative=periods.find(p=>p.start===start&&p.end===end)??null;
  return {requested:{start,end},self_native_periods:periods.map(({type,start,end,label,index,year})=>({type,start,end,label,year,index,contains_request:start<=start&&true})).map(p=>({...p,contains_request:p.start<=start&&p.end>=end})),
    self_weekly_note_supported:false,self_planning_year_start:`${String(ys.month).padStart(2,'0')}-${String(ys.day).padStart(2,'0')}`,
    marketing_weeks:weeks,marketing_week_rule:'Monday–Sunday, America/New_York; OKR month = month holding the week\'s Thursday',
    matches_one_marketing_week:exactWeek,matches_native_self_period:exactNative?{type:exactNative.type,start:exactNative.start}:null,
    boundary_mismatch:!exactWeek&&!exactNative,
    note:(!exactWeek&&!exactNative)?'The requested range is neither one Marketing week nor a native Self period. Nothing is moved; save it as a labelled section of an explicit native month/quarter note.':null};
}

// ---------- shared helpers ----------
function wrapperOf(database,db,id){const w=database.get('workspaceRecords',db+':'+id);return w&&w.databaseId===db&&w.recordId===id?w:null;}
function metadata(database,db){const m=database.get('workspaceDatabases',db),ws=database.getSetting('active_workspace_id')??'workspace_primary';
  if(!m||m.archived||m.workspaceId!==ws)fail('domain_unavailable','The native database is unavailable in this workspace',503);return m;}
function edit(a,extra){
  if(!a||typeof a!=='object'||Array.isArray(a))fail('invalid_arguments','Arguments must be an object',400);
  if(!REQ.test(a.request_id??'')||!HEX.test(a.expected_revision??''))fail('invalid_arguments','A current revision and bounded request ID are required',400);
  if(typeof a.reason!=='string'||!a.reason.trim()||a.reason.length>500)fail('invalid_arguments','A short reason is required',400);
  const allowed=new Set(['expected_revision','request_id','reason','preview',...extra]);
  if(Object.keys(a).some(k=>!allowed.has(k)))fail('invalid_arguments','Unexpected field',400);
}
function touchedSince(database,stamp){return database.db.prepare('SELECT id FROM workspace_records WHERE updated_at>=?').all(stamp).map(r=>r.id);}
function calendarMark(database){return stable(database.db.prepare('SELECT count(*) n,max(updated_at) m FROM calendar_blocks').get());}

async function transact(ctx,op,args,work,{companyEvents=false,allowPrefixes=[]}={}){
  const {database,identity}=ctx;
  if(!identity?.subject||!identity.account_id||!['Vincent','Eleanor'].includes(identity.owner))fail('forbidden','Missing authenticated workspace ownership');
  const key=RECEIPT+hash(identity.subject+'\0'+args.request_id);
  const fingerprint=hash(stable({subject:identity.subject,account:identity.account_id,op,args:{...args,preview:undefined}}));
  database.db.exec('BEGIN IMMEDIATE');
  const companyEvent=database.recordCompanyEvent;let committed=false;
  try{
    const stored=args.preview?null:database.getSetting(key);
    if(stored){let r;try{r=JSON.parse(stored);}catch{fail('receipt_unavailable','The saved retry receipt requires review',503);}
      if(r.fingerprint!==fingerprint)fail('request_conflict','This request ID was already used for a different edit',409);
      database.db.exec('ROLLBACK');return {...r.result,replayed:true};}
    const stamp=new Date(Date.now()-1).toISOString(),cal=calendarMark(database);
    if(!companyEvents)database.recordCompanyEvent=()=>fail('shared_scope_required','This edit would publish shared Company state; use the Company flow');
    const result=await work({stamp});
    if(calendarMark(database)!==cal)fail('calendar_action_blocked','The native save attempted a Calendar change; nothing was saved',409);
    // Native side effects the app applies itself (e.g. identity evidence after a metric log) may touch these record families.
    const unexpected=touchedSince(database,stamp).filter(id=>!(result._allowed_touch??[]).includes(id)&&!allowPrefixes.some(p=>id.startsWith(p)));
    if(unexpected.length)fail('unexpected_native_effect','The native save changed unrelated records; nothing was saved ('+unexpected.slice(0,5).join(', ')+')',409);
    delete result._allowed_touch;
    if(args.preview){database.db.exec('ROLLBACK');return {...result,preview:true,saved:false,replayed:false};}
    database.audit('hole_mcp_planning_write_v1',{subject:identity.subject,owner:identity.owner,op,record_id:result.record_id,request_id:args.request_id,
      reason:args.reason,before_revision:result.before_revision??null,after_revision:result.revision,changed_fields:(result.changed_fields??[]).map(c=>c.field),request_hash:fingerprint});
    database.setSetting(key,JSON.stringify({fingerprint,result}));
    database.db.exec('COMMIT');committed=true;return {...result,replayed:false};
  }catch(error){
    if(!committed){try{database.db.exec('ROLLBACK');}catch{}}
    if(error.code==='ERR_SQLITE_ERROR'&&/locked|busy/i.test(error.message))fail('source_busy','Another save is in progress; retry the same request ID',503);
    if(!error.status&&error instanceof Error&&!error.code)fail('native_validation_failed','The app rejected this change: '+String(error.message).slice(0,300),409);
    throw error;
  }finally{database.recordCompanyEvent=companyEvent;}
}
function diff(before,after){const keys=[...new Set([...Object.keys(before??{}),...Object.keys(after??{})])].sort();
  return keys.filter(k=>stable(before?.[k])!==stable(after?.[k])).map(k=>({field:k,from:before?.[k]??null,to:after?.[k]??null}));}

// ---------- goals ----------
const GOAL_DB={outcome:'db_goals',input:'db_input_goals'};
const TEXT=(n,req=false)=>({kind:'text',max:n,req});
const FIELDS={
  outcome:{title:['title',TEXT(300,true)],notes:['notes',TEXT(10000)],status:['status',{kind:'status'}],target:['target',{kind:'number'}],
    baseline:['baseline',{kind:'number',nullable:true}],metric_id:['metricId',{kind:'metric',nullable:true}],
    metric_window:['goalMetricWindow',{kind:'enum',values:['current_month','goal_period','latest']}],
    metric_direction:['goalMetricDirection',{kind:'enum',values:['higher_better','lower_better']}],
    start_date:['startDate',{kind:'date',nullable:true}],end_date:['deadline',{kind:'date',nullable:true}],
    completion_criteria:['completionCriteria',TEXT(2000,true)],review_date:['reviewDate',{kind:'date',nullable:true}],
    strategy:['strategy',TEXT(10000)],key_actions:['keyActions',TEXT(10000)],constraints:['constraints',TEXT(10000)],
    input_goal_ids:['inputGoals',{kind:'relations',db:'db_input_goals'}]},
  input:{title:['title',TEXT(300,true)],notes:['notes',TEXT(10000)],status:['status',{kind:'status'}],goal_id:['goalId',{kind:'relation1',db:'db_goals'}],
    metric_ids:['metricIds',{kind:'relations',db:'db_metrics'}],project_ids:['projectIds',{kind:'relations',db:'db_projects'}],task_ids:['taskIds',{kind:'relations',db:'db_tasks'}],
    progress_mode:['progressMode',{kind:'enum',values:['average_completion','sum_completion','lowest_completion']}],
    start_date:['startDate',{kind:'date',nullable:true}],end_date:['deadline',{kind:'date',nullable:true}],weight:['weight',{kind:'number',nullable:true}]},
};
function nativeValues(database,type,patch){
  if(!patch||typeof patch!=='object'||Array.isArray(patch)||!Object.keys(patch).length)fail('invalid_arguments','Provide at least one goal field',400);
  const spec=FIELDS[type],out={};
  for(const [k,v] of Object.entries(patch)){
    const f=spec[k];if(!f)fail('invalid_arguments',`${k} is not an editable ${type} goal field`+(k==='unit'?' (the unit comes from the linked metric)':''),400);
    const [name,rule]=f;
    if(v===null){if(!rule.nullable)fail('invalid_arguments',`${k} cannot be cleared`,400);out[name]=undefined;continue;}
    if(rule.kind==='text'&&(typeof v!=='string'||v.length>rule.max||(rule.req&&!v.trim())))fail('invalid_arguments',`Invalid ${k}`,400);
    if(rule.kind==='status'&&!STATUSES.includes(v))fail('completion_flow_required',`Use one of ${STATUSES.join(', ')}; completing a goal uses the app's completion flow (rewards)`,409);
    if(rule.kind==='number'&&(typeof v!=='number'||!Number.isFinite(v)||Math.abs(v)>1e12))fail('invalid_arguments',`Invalid ${k}`,400);
    if(rule.kind==='enum'&&!rule.values.includes(v))fail('invalid_arguments',`Invalid ${k}`,400);
    if(rule.kind==='date'&&!validDate(v))fail('invalid_arguments',`Invalid ${k}`,400);
    if(rule.kind==='metric'){const m=typeof v==='string'&&ID.test(v)?wrapperOf(database,'db_metrics',v):null;if(!m||m.archived)fail('not_found',`Metric ${v} is not an active metric in this workspace`,404);}
    if(rule.kind==='relations'||rule.kind==='relation1'){
      const ids=rule.kind==='relation1'?[v]:v;
      if(!Array.isArray(ids)||ids.length>64||new Set(ids).size!==ids.length||ids.some(x=>typeof x!=='string'||!ID.test(x)))fail('invalid_arguments',`Invalid ${k}`,400);
      for(const x of ids){const w=wrapperOf(database,rule.db,x);if(!w||w.archived)fail('not_found',`${k}: ${x} is not an existing active record`,404);
        if(w.values?.companyScope==='company')fail('shared_scope_required',`${k}: ${x} is a shared Company record`,409);}
      out[name]=rule.kind==='relation1'?[v]:[...ids];continue;
    }
    out[name]=v;
  }
  return out;
}
function relationIds(values){return ['inputGoals','goalId','metricIds','projectIds','taskIds'].flatMap(k=>Array.isArray(values?.[k])?values[k]:values?.[k]?[values[k]]:[]).map(String);}
function relationTouch(type,before,after){
  const dbs={inputGoals:'db_input_goals',goalId:'db_goals',metricIds:'db_metrics',projectIds:'db_projects',taskIds:'db_tasks'},out=[];
  for(const [k,db] of Object.entries(dbs))for(const id of new Set([...(Array.isArray(before?.[k])?before[k]:before?.[k]?[before[k]]:[]),...(Array.isArray(after?.[k])?after[k]:after?.[k]?[after[k]]:[])]))out.push(db+':'+id);
  return out;
}
function planningFields(database,values){
  const start=values.startDate,end=values.endDate??values.deadline;
  if(!start||!end)return {planning_period:{kind:values.planningPeriodKind??null,native_match:false}};
  if(start>end)fail('invalid_arguments','start_date must not follow end_date',400);
  const ys=yearStart(database),match=periodsAround(start,end,ys).find(p=>p.start===start&&p.end===end&&(p.type==='quarter'||p.type==='month'));
  const fields=match?{planningPeriodKind:match.type,planningPeriodYear:match.year,planningPeriodIndex:match.index,planningPeriodCustomized:false}
    :{planningPeriodKind:'custom',planningPeriodYear:undefined,planningPeriodIndex:undefined,planningPeriodCustomized:false};
  return {fields,planning_period:{kind:fields.planningPeriodKind,native_match:Boolean(match),label:match?.label??`${fmt(start)}–${fmt(end)} (custom dates)`}};
}
function metricInfo(database,id){
  const m=id?wrapperOf(database,'db_metrics',Array.isArray(id)?String(id[0]):String(id)):null;if(!m)return null;const v=m.values??{};
  return {id:m.recordId,title:v.title??null,unit:v.unit??null,value_type:v.valueType??null,aggregation:v.aggregation??null,
    accounting_source:v.accountingSource??null,company_scope:v.companyScope??null,archived:m.archived===true,meaning:MONEY[m.recordId]??null};
}
const MONEY={
  accounting_business_net_profit:'Business book net profit: gross income − operating expenses ± FX (profit after expenses). With metric_window goal_period it accumulates over the goal dates; current_month resets monthly.',
  accounting_business_income:'Business book gross income (revenue before expenses). Not profit.',
  accounting_business_expenses:'Business book operating expenses.',
  accounting_business_cash_received:'Cash actually received into the Business book.',
};
const MONEY_NOTES={cumulative_business_profit_after_expenses:'metric accounting_business_net_profit + metric_window goal_period',
  monthly_profit:'metric accounting_business_net_profit + metric_window current_month',revenue:'metric accounting_business_income',
  platform_net:'Marketing metric "net" (HoleAI/Stacked platform NET after platform fees, before business expenses); not a Self metric'};

function publicGoal(database,type,w){
  const v=w.values??{},end=v.endDate??v.deadline??null;
  return {goal_type:type,id:w.recordId,archived:w.archived===true,title:v.title??null,status:v.status??null,target:v.target??null,baseline:v.baseline??null,
    unit:metricInfo(database,v.metricId)?.unit??null,metric:metricInfo(database,v.metricId),metric_window:v.goalMetricWindow??null,metric_direction:v.goalMetricDirection??null,
    start_date:v.startDate??null,end_date:end,completion_criteria:v.completionCriteria??null,company_scope:v.companyScope??null,
    assignee_device_ids:v.assigneeDeviceIds??[],relations:Object.fromEntries(['inputGoals','goalId','metricIds','projectIds','taskIds'].filter(k=>own(v,k)).map(k=>[k,v[k]])),
    planning_period:{kind:v.planningPeriodKind??null,year:v.planningPeriodYear??null,index:v.planningPeriodIndex??null},
    other_fields:Object.keys(v).filter(k=>!['title','status','target','baseline','metricId','goalMetricWindow','goalMetricDirection','startDate','endDate','deadline','completionCriteria','companyScope','assigneeDeviceIds','inputGoals','goalId','metricIds','projectIds','taskIds','planningPeriodKind','planningPeriodYear','planningPeriodIndex','id'].includes(k)).sort()};
}
function history(database,db,id){
  // The app prunes old revisions, so compare the newest revision ID rather than a count.
  const r=database.db.prepare("SELECT count(*) n,max(created_at) last FROM revisions WHERE json_extract(data_json,'$.entityId')=?").get(db+':'+id);
  const latest=database.db.prepare("SELECT id FROM revisions WHERE json_extract(data_json,'$.entityId')=? ORDER BY rowid DESC LIMIT 1").get(db+':'+id);
  return {native_revisions:r.n,last_at:r.last??null,latest_revision_id:latest?.id??null};
}
export function goalContext(ctx,a){
  const {database,identity}=ctx,type=a?.goal_type;
  if(!GOAL_DB[type]||Object.keys(a).some(k=>!['goal_type','goal_id'].includes(k)))fail('invalid_arguments','goal_type is outcome or input',400);
  const db=GOAL_DB[type],meta=metadata(database,db);
  const metrics=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_metrics:%'").all().map(r=>JSON.parse(r.data_json)).filter(w=>!w.archived)
    .slice(0,80).map(w=>({id:w.recordId,title:w.values?.title??null,unit:w.values?.unit??null,aggregation:w.values?.aggregation??null,meaning:MONEY[w.recordId]??null}));
  const base={owner:identity.owner,goal_type:type,editable_fields:Object.keys(FIELDS[type]),allowed_statuses:STATUSES,
    required_on_create:type==='outcome'?['title','target','completion_criteria']:['title','goal_id'],metric_options:metrics,money_semantics:MONEY_NOTES,
    end_date_note:'end_date sets the native "Plan until" (deadline and endDate); dates matching a native month/quarter keep that planning period, others become custom dates.',
    planning_year_start:boundaries(database,'2026-01-01','2026-01-01').self_planning_year_start,calendar_action_performed:false};
  if(a.goal_id===undefined)return {...base,creation_revision:hash(stable({subject:identity.subject,account:identity.account_id,db,meta}))};
  if(!ID.test(a.goal_id??''))fail('invalid_arguments','Invalid goal ID',400);
  const w=wrapperOf(database,db,a.goal_id);if(!w)fail('not_found',`${type} goal not found in this workspace`,404);
  return {...base,goal:publicGoal(database,type,w),revision:revisionOf(w),history:history(database,db,a.goal_id)};
}
export async function goalWrite(ctx,action,a){
  const {database,identity}=ctx;
  edit(a,action==='create'?['goal_type','fields']:['goal_type','goal_id','patch']);
  const type=a.goal_type;if(!GOAL_DB[type])fail('invalid_arguments','goal_type is outcome or input',400);
  const db=GOAL_DB[type],meta=metadata(database,db);
  return transact(ctx,'goal_'+action,a,async()=>{
    let id,before,beforeRevision,w=null;
    if(action==='create'){
      const h=hash('goal\0'+identity.subject+'\0'+a.request_id);id=`${h.slice(0,8)}-${h.slice(8,12)}-4${h.slice(13,16)}-a${h.slice(17,20)}-${h.slice(20,32)}`;
      if(wrapperOf(database,db,id))fail('request_conflict','The deterministic goal ID already exists without its receipt',409);
      beforeRevision=hash(stable({subject:identity.subject,account:identity.account_id,db,meta}));before={};
    }else{
      if(!ID.test(a.goal_id??''))fail('invalid_arguments','Invalid goal ID',400);
      id=a.goal_id;w=wrapperOf(database,db,id);if(!w)fail('not_found',`${type} goal not found in this workspace`,404);
      if(w.archived)fail('archived_goal','Restore the goal in the app before editing it',409);
      beforeRevision=revisionOf(w);before=w.values??{};
    }
    if(beforeRevision!==a.expected_revision)fail('revision_conflict','The goal changed; read self_goal_edit_context again',409);
    if(before.companyScope==='company')fail('shared_scope_required','Shared Company goals change through the Company flow',409);
    if(before.status==='Done')fail('completion_flow_required','Completed goals are edited in the app',409);
    const values=nativeValues(database,type,action==='create'?a.fields:a.patch);
    if(action==='create'){
      const need=type==='outcome'?['title','target','completionCriteria']:['title','goalId'];
      for(const k of need)if(values[k]===undefined)fail('invalid_arguments','Missing required field for a new '+type+' goal',400);
      Object.assign(values,{status:values.status??'Active',companyScope:'personal'},type==='input'?{progressMode:values.progressMode??'average_completion'}:{});
    }
    if(own(values,'deadline'))values.endDate=values.deadline;
    const merged={...before,...values};
    const period=(own(values,'startDate')||own(values,'deadline'))?planningFields(database,merged):{planning_period:{kind:merged.planningPeriodKind??null,native_match:null,unchanged:true}};
    Object.assign(values,period.fields??{});
    const record={id,...values};
    const revBefore=history(database,db,id).latest_revision_id;
    await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord(db,record);});
    const after=wrapperOf(database,db,id);
    const changed=diff(before,after.values).filter(c=>c.field!=='id');
    return {owner:identity.owner,goal_type:type,record_id:id,action,changed_fields:changed,before_revision:action==='create'?null:beforeRevision,
      revision:revisionOf(after),goal:publicGoal(database,type,after),planning_period:period.planning_period,
      history_recorded:history(database,db,id).latest_revision_id!==revBefore,preserved_fields:Object.keys(before).filter(k=>!changed.some(c=>c.field===k)).sort(),
      reciprocal_records:relationTouch(type,before,after.values),calendar_action_performed:false,
      _allowed_touch:[db+':'+id,...relationTouch(type,before,after.values)]};
  });
}

// ---------- War Map notes ----------
function notesFor(database,type,key){
  return database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_war_notes:%'").all().map(r=>JSON.parse(r.data_json))
    .filter(w=>w.values?.periodType===type&&w.values?.periodKey===key);
}
function personalNote(database,type,key){
  const all=notesFor(database,type,key),company=all.filter(w=>w.values?.companyScope==='company'),mine=all.filter(w=>w.values?.companyScope!=='company'&&!w.archived);
  if(mine.length>1)fail('ambiguous_note','More than one personal note exists for this period: '+mine.map(w=>w.recordId).join(', '),409);
  return {note:mine[0]??null,company_note_ids:company.map(w=>w.recordId)};
}
const absentRevision=(identity,type,key)=>hash(stable({absent:true,subject:identity.subject,account:identity.account_id,type,key}));
function sections(text){return String(text??'').split('\n').filter(l=>/^#{2,3} /.test(l)).map(l=>l.replace(/^#{2,3} /,'').trim());}
export function noteContext(ctx,a){
  const {database,identity}=ctx;
  if(!a||!validDate(a.start_date)||(a.end_date!==undefined&&!validDate(a.end_date))||Object.keys(a).some(k=>!['start_date','end_date'].includes(k)))fail('invalid_arguments','Use start_date and optional end_date',400);
  const end=a.end_date??a.start_date;if(end<a.start_date)fail('invalid_arguments','end_date must not precede start_date',400);
  metadata(database,'db_war_notes');
  const b=boundaries(database,a.start_date,end);
  const notes=b.self_native_periods.map(p=>{const {note,company_note_ids}=personalNote(database,p.type,p.start);
    return {period_type:p.type,period_key:p.start,title:p.label,start:p.start,end:p.end,contains_request:p.contains_request,
      note:note?{id:note.recordId,text:note.values?.text??'',sections:sections(note.values?.text)}:null,
      revision:note?revisionOf(note):absentRevision(identity,p.type,p.start),company_note_ids};});
  return {owner:identity.owner,scope:'personal',notes,boundaries:b,
    save_rule:'self_war_note_save needs an explicit native period_type + period_key; use section {heading, body} to add or replace one labelled section without touching the rest. No task or Calendar change.'};
}
export async function noteSave(ctx,a){
  const {database,identity}=ctx;
  edit(a,['period_type','period_key','text','section','scope']);
  if(a.scope!==undefined&&a.scope!=='personal')fail('shared_scope_required','Company War Map notes change through the Company flow',409);
  if((a.text===undefined)===(a.section===undefined))fail('invalid_arguments','Provide either text or section',400);
  if(a.text!==undefined&&(typeof a.text!=='string'||a.text.length>20000))fail('invalid_arguments','Invalid note text',400);
  if(a.section!==undefined){const s=a.section;if(!s||typeof s!=='object'||Object.keys(s).some(k=>!['heading','body'].includes(k))||typeof s.heading!=='string'||!s.heading.trim()||s.heading.length>160||/\n/.test(s.heading)||typeof s.body!=='string'||s.body.length>10000)
    fail('invalid_arguments','section needs a one-line heading and a body',400);}
  metadata(database,'db_war_notes');
  const p=nativePeriod(database,a.period_type,a.period_key);
  return transact(ctx,'war_note_save',a,async()=>{
    const {note,company_note_ids}=personalNote(database,p.type,p.start);
    const beforeRevision=note?revisionOf(note):absentRevision(identity,p.type,p.start);
    if(beforeRevision!==a.expected_revision)fail('revision_conflict','The note changed; read self_war_note_context again',409);
    const old=String(note?.values?.text??'');let text,action='replaced_text';
    if(a.text!==undefined)text=a.text;
    else{
      const heading=a.section.heading.trim(),lines=old.split('\n'),at=lines.findIndex(l=>/^#{2,3} /.test(l)&&l.replace(/^#{2,3} /,'').trim()===heading);
      const body=a.section.body.replace(/\s+$/,'');
      if(at<0){text=(old.replace(/\s+$/,'')+(old.trim()?'\n\n':'')+`### ${heading}\n${body}\n`);action='section_added';}
      else{let end=at+1;while(end<lines.length&&!/^#{2,3} /.test(lines[end]))end++;
        const rest=lines.slice(end);text=[...lines.slice(0,at),`### ${heading}`,body,...(rest.length?['',...rest]:[''])].join('\n').replace(/\n{3,}/g,'\n\n');action='section_replaced';}
    }
    const id=note?.recordId??`war-note:personal:${p.type}:${p.start}`;
    if(note&&text===old)return {owner:identity.owner,record_id:id,note_id:id,changed:false,section_action:'unchanged',changed_fields:[],before_revision:beforeRevision,revision:beforeRevision,
      period:{type:p.type,key:p.start,title:p.label,start:p.start,end:p.end},tasks_changed:0,calendar_action_performed:false,_allowed_touch:[]};
    const record=note?{id,text}:{id,title:p.label,text,periodType:p.type,periodKey:p.start,companyScope:'personal',status:'Active'};
    await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord('db_war_notes',record);});
    const after=wrapperOf(database,'db_war_notes',id);
    return {owner:identity.owner,record_id:id,note_id:id,created_note:!note,changed:true,section_action:a.section?action:'replaced_text',
      changed_fields:diff(note?.values??{},after.values).filter(c=>c.field!=='id'),before_revision:beforeRevision,revision:revisionOf(after),
      period:{type:p.type,key:p.start,title:p.label,start:p.start,end:p.end},sections:sections(text),company_note_ids_untouched:company_note_ids,
      tasks_changed:0,calendar_action_performed:false,_allowed_touch:['db_war_notes:'+id]};
  });
}

// ---------- Company assignment evidence for the linked Marketing owner sync (read-only) ----------
function readOnly(path){
  const key=realpathSync(path);
  try{const db=new DatabaseSync(key,{readOnly:true});db.prepare('SELECT 1').get();return db;}
  catch(error){if(existsSync(key+'-wal')||existsSync(key+'-shm'))throw error;return new DatabaseSync(new URL('file://'+key+'?immutable=1'),{readOnly:true});}
}
// ---------- Calendar time block on an existing task (no second task or event) ----------
// Personal task: the block is the task's own scheduledStart/scheduledEnd (PlanningService.saveTask), so the
// app's Calendar sync creates or moves the ONE event linked to that task. Company task: the assignee's native
// work block (PlanningService.saveWorkBlock), which reuses the existing block for that task and assignee.
// Marketing War Map-only tasks never go to Calendar in the app (isHoleFmWarMapTask), so they are refused.
const ISO=/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?(?:Z|[+-]\d{2}:\d{2})$/;
const warMapOnly=v=>v?.holefmPlanCalendarPolicy==='war_map_only'&&String(v.holefmRef??'').startsWith('plan:')&&v.companyScope!=='company'&&!v.parentCompanyId;
function blockState(database,w){
  const v=w.values??{},me=database.getSetting('company_device_id_v1');
  const kind=warMapOnly(v)?'war_map_only':v.companyScope==='company'?'company':'personal';
  const blocks=kind==='company'?database.listCompanyWorkBlocks().filter(b=>b.taskId===w.recordId&&b.assigneeDeviceId===me&&b.calendarSyncStatus!=='pending_delete')
    .map(b=>({id:b.id,start:b.start,end:b.end,auto_all_day:b.autoAllDay===true,calendar_linked:Boolean(b.calendarEventId),sync:b.calendarSyncStatus??null})):[];
  const personal=kind==='company'?null:{start:v.scheduledStart??null,end:v.scheduledEnd??null,calendar_linked:Boolean(v.calendarEventId),sync:v.calendarSyncStatus??null};
  return {kind,me,blocks,personal,assigned_here:kind!=='company'||(Array.isArray(v.assigneeDeviceIds)&&v.assigneeDeviceIds.includes(me))};
}
export async function taskTimeBlock(ctx,a){
  const {database,planning,identity}=ctx;
  if(!a||typeof a!=='object'||Object.keys(a).some(k=>!['task_id','start','end','clear','preview','expected_revision','request_id','reason'].includes(k)))fail('invalid_arguments','Unexpected field',400);
  if(!ID.test(a.task_id??''))fail('invalid_arguments','Invalid task ID',400);
  if(!a.clear&&!a.preview||a.start!==undefined||a.end!==undefined){
    if(a.clear)fail('invalid_arguments','Use clear without start/end',400);
    if(!ISO.test(a.start??'')||!ISO.test(a.end??''))fail('invalid_arguments','start and end must be ISO date-times with a UTC offset, e.g. 2026-10-20T14:00:00+02:00',400);
    const ms=Date.parse(a.end)-Date.parse(a.start);if(!(ms>0)||ms>12*3600000)fail('invalid_arguments','end must follow start, at most 12 hours later',400);
  }
  if(!a.preview)edit(a,['task_id','start','end','clear']);
  const w=database.get('workspaceRecords','db_tasks:'+a.task_id);
  if(!w||w.databaseId!=='db_tasks')fail('not_found','Task not found in this workspace',404);
  if(w.archived===true)fail('archived_task','Restore the task in the app first',409);
  const st=blockState(database,w),revision=hash(stable({wrapper:w,blocks:st.blocks}));
  const base={owner:identity.owner,record_id:a.task_id,title:w.values?.title??null,kind:st.kind,current:st.kind==='company'?st.blocks:st.personal,revision,calendar_action_performed:false};
  if(st.kind==='war_map_only')fail('war_map_only_policy','This Marketing-linked task is War Map only: its Marketing calendar policy keeps it off Calendar, and the app would not sync a time block for it. Change its date with self_task_schedule, or change the policy in Marketing first.',409);
  if(['Done','Cancelled'].includes(String(w.values?.status)))fail('task_closed','Closed tasks do not get time blocks',409);
  if(st.kind==='company'&&!st.assigned_here)fail('not_assignee','A Company work block belongs to the assignee: pass member for the person this task is assigned to',409);
  if(a.preview)return {...base,preview:true,would:a.clear?'clear':{start:a.start??null,end:a.end??null}};
  return transact(ctx,'task_time_block',a,async()=>{
    if(a.expected_revision!==revision)fail('revision_conflict','The task or its time block changed; preview again',409);
    let action;
    if(st.kind==='personal'){
      const same=st.personal.start===a.start&&st.personal.end===a.end;
      if(a.clear&&!st.personal.start){action='unchanged';}
      else if(!a.clear&&same){action='unchanged';}
      else{await nativeSavepoints(database,async()=>{await planning.saveTask(a.clear?{id:a.task_id,scheduledStart:undefined,scheduledEnd:undefined}:{id:a.task_id,scheduledStart:a.start,scheduledEnd:a.end});});
        action=a.clear?(st.personal.calendar_linked?'cleared (the app deletes its Calendar event at the next sync)':'cleared'):(st.personal.start?'moved':'attached');}
    }else{
      const existing=st.blocks.find(b=>b.auto_all_day)??st.blocks.find(b=>b.start===a.start&&b.end===a.end)??(st.blocks.length===1?st.blocks[0]:null);
      if(st.blocks.length>1&&!st.blocks.some(b=>b.start===a.start&&b.end===a.end)&&!a.clear)fail('several_work_blocks','This task already has several work blocks for this person; choose one in the app',409);
      if(a.clear){
        if(!existing)action='unchanged';
        else if(existing.calendar_linked)fail('calendar_action_required','This work block already has a Calendar event; remove it in the app so the event is deleted too',409);
        else{await nativeSavepoints(database,async()=>{database.archiveCompanyWorkBlock(existing.id);});action='cleared';}
      }else if(existing&&existing.start===a.start&&existing.end===a.end){action='unchanged';}
      else{await nativeSavepoints(database,async()=>{await planning.saveWorkBlock({...(existing?{id:existing.id}:{}),taskId:a.task_id,start:a.start,end:a.end});});action=existing?'moved':'attached';}
    }
    const after=database.get('workspaceRecords','db_tasks:'+a.task_id),now=blockState(database,after);
    if(now.kind==='company'&&now.blocks.length>Math.max(1,st.blocks.length))fail('unexpected_native_effect','A second work block appeared; nothing was saved',409);
    return {...base,action,time_block:now.kind==='company'?now.blocks:now.personal,
      changed_fields:action==='unchanged'?[]:[{field:now.kind==='company'?'work_block':'scheduledStart/scheduledEnd',from:base.current,to:now.kind==='company'?now.blocks:now.personal}],
      before_revision:revision,revision:hash(stable({wrapper:after,blocks:now.blocks})),tasks_created:0,duplicate_events_created:0,
      calendar_sync:(()=>{const st=now.kind==='company'?(now.blocks[0]?.sync??null):now.personal?.sync,linked=now.kind==='company'?now.blocks[0]?.calendar_linked:now.personal?.calendar_linked;
        if(st==='pending'||st==='pending_delete')return 'pending: waiting for the Self app\'s Calendar sync (it runs when Self\'s planner is open); it will '+(linked?'update':'create')+' the single Calendar event linked to this '+(now.kind==='company'?'work block':'task');
        if(st==='synced')return 'synced: linked to its Calendar event';
        return action==='unchanged'?'no Calendar change requested':'pending';})(),
      _allowed_touch:['db_tasks:'+a.task_id]};
  },{companyEvents:st.kind==='company'});
}

// ---------- Apply Marketing's Calendar policy to the linked Self task (the app's HoleFm feed step) ----------
// Native (HoleFmBridge feed): when Marketing says native_calendar and the Self task is war_map_only, the app clears
// holefmPlanCalendarPolicy on that same task. The feed only runs when the Self client opens its business view; this
// runs that one step. ID, dates, status, completion and links are unchanged.
export async function calendarPolicyApply(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>!['task_id','marketing_policy','preview','expected_revision','request_id','reason'].includes(k)))fail('invalid_arguments','Unexpected field',400);
  if(!ID.test(a.task_id??''))fail('invalid_arguments','Invalid task ID',400);
  const w=database.get('workspaceRecords','db_tasks:'+a.task_id);
  if(!w||w.databaseId!=='db_tasks')fail('not_found','Task not found in this workspace',404);
  const v=w.values??{},ref=String(v.holefmRef??'');
  if(!ref.startsWith('plan:'))fail('not_marketing_linked','This Self task is not linked to a Marketing Weekly task',409);
  const revision=revisionOf(w);
  const base={owner:identity.owner,record_id:a.task_id,title:v.title??null,marketing_task_id:ref.slice(5),self_policy:v.holefmPlanCalendarPolicy??'default',
    company_scope:v.companyScope??null,revision,calendar_action_performed:false};
  if(a.preview||a.marketing_policy===undefined)return {...base,preview:true};
  edit(a,['task_id','marketing_policy']);
  if(!['native_calendar','war_map_only','default'].includes(a.marketing_policy))fail('invalid_arguments','Unknown Marketing policy',400);
  return transact(ctx,'calendar_policy_apply',a,async()=>{
    if(a.expected_revision!==revision)fail('revision_conflict','The Self task changed; preview again',409);
    if(a.marketing_policy!=='native_calendar'||v.holefmPlanCalendarPolicy!=='war_map_only')
      return {...base,changed:false,changed_fields:[],note:a.marketing_policy==='native_calendar'?'Already released for Calendar':'Marketing keeps this task War Map only; nothing to apply',_allowed_touch:[]};
    await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord('db_tasks',{...v,id:a.task_id,holefmPlanCalendarPolicy:undefined});});
    const after=database.get('workspaceRecords','db_tasks:'+a.task_id);
    const kept=Object.fromEntries(['title','status','deadline','holefmPlanDate','holefmRef','scheduledStart','scheduledEnd','companyScope','assigneeDeviceIds'].map(k=>[k,stable(v[k])===stable(after.values[k])]));
    if(!Object.values(kept).every(Boolean))fail('unexpected_native_effect','The policy step changed other task fields; nothing was saved',409);
    return {...base,changed:true,self_policy:after.values.holefmPlanCalendarPolicy??'default',
      changed_fields:[{field:'holefmPlanCalendarPolicy',from:'war_map_only',to:null}],before_revision:revision,revision:revisionOf(after),preserved:kept,
      next:'The task can now take a time block (self_task_time_block); it reaches Google Calendar at the Self app\'s next Calendar sync.',
      _allowed_touch:['db_tasks:'+a.task_id]};
  });
}

// ---------- Metrics, fitness and meals (the app's own logObservation / applyMealEstimate / record service) ----------
// Formula, accounting and Marketing-synced values are read-only: the app recalculates or syncs them itself.
const DERIVED_METRICS=new Set(['fitness_bmr','fitness_neat','calorie_deficit','shoulder_width_to_waist_ratio','waist_to_height_ratio']);
const SYNCED_SOURCES=new Set(['fitness_formula','accounting_daily','accounting_monthly','hole.fm','time_tracking']);
const FITNESS_INPUTS=['body_weight_kg','fitness_steps','calories_intake','calories_burned','protein_grams','body_fat_percent','waist_circumference_cm','shoulder_width_cm','workout_done'];
const NATIVE_EFFECTS=['db_identity_votes:','db_meals:','db_fitness:','db_metrics:','db_resistance:','db_rewards:'];
function metricRow(database,id){const w=wrapperOf(database,'db_metrics',id);return w&&!w.archived?w:null;}
function readOnlyReason(w){
  const v=w.values??{},id=w.recordId;
  if(DERIVED_METRICS.has(id))return 'calculated by the app\'s fitness formula';
  if(v.accountingSource)return 'synced from Accounting';
  if(String(id).startsWith('holefm-')||v.holefmRef)return 'synced from hole.fm Marketing';
  if(v.companyScope==='company')return 'a shared Company metric';
  return null;
}
function dayObservations(database,date){
  return database.db.prepare("SELECT data_json FROM metric_observations WHERE json_extract(data_json,'$.date')=?").all(date).map(r=>JSON.parse(r.data_json));
}
function latest(obs,metricId){return obs.filter(o=>o.metricId===metricId).sort((a,b)=>String(b.updatedAt??b.createdAt??'').localeCompare(String(a.updatedAt??a.createdAt??'')))[0]??null;}
const obsValue=o=>o?(o.numericValue??o.booleanValue??o.textValue??null):null;
const dayRevision=(identity,date,obs)=>hash(stable({account:identity.account_id,date,obs:obs.map(o=>[o.id,o.metricId,o.numericValue??null,o.booleanValue??null,o.textValue??null,o.updatedAt??null]).sort()}));
function valueFor(w,value,key){
  const type=String(w.values?.valueType??'number');
  if(type==='boolean'){if(typeof value!=='boolean')fail('invalid_arguments',`${key} needs true or false`,400);return {numericValue:null,booleanValue:value,textValue:null};}
  if(type==='text'){if(typeof value!=='string'||value.length>2000)fail('invalid_arguments',`${key} needs text`,400);return {numericValue:null,booleanValue:null,textValue:value};}
  if(typeof value!=='number'||!Number.isFinite(value)||Math.abs(value)>1e9)fail('invalid_arguments',`${key} needs a number`,400);
  return {numericValue:value,booleanValue:null,textValue:null};
}
function jkdId(database){
  const r=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_metrics:%'").all().map(x=>JSON.parse(x.data_json))
    .find(w=>!w.archived&&/jkd/i.test(String(w.values?.title??'')));
  return r?.recordId??null;
}
export function metricContext(ctx,a){
  const {database,identity}=ctx;
  if(!a||!validDate(a.date)||Object.keys(a).some(k=>!['date'].includes(k)))fail('invalid_arguments','Use date',400);
  const obs=dayObservations(database,a.date);
  const metrics=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_metrics:%'").all().map(x=>JSON.parse(x.data_json)).filter(w=>!w.archived)
    .map(w=>{const v=w.values??{},o=latest(obs,w.recordId),ro=readOnlyReason(w);
      return {metric_id:w.recordId,title:v.title??null,value_type:v.valueType??'number',unit:v.unit??null,aggregation:v.aggregation??null,
        input_frequency:v.inputFrequency??null,status:v.status??null,loggable:!ro,read_only_reason:ro,value:obsValue(o),source:o?.source??null};});
  return {owner:identity.owner,date:a.date,metrics,revision:dayRevision(identity,a.date,obs),
    fitness_summary:database.getFitnessSummary(a.date),note:'Log with self_metric_log or self_fitness_log; one value per metric per day (a new log corrects that day).'};
}
async function logEntries(ctx,a,entries,op){
  const {database,identity}=ctx;
  return transact(ctx,op,a,async()=>{
    const obs=dayObservations(database,a.date),before=dayRevision(identity,a.date,obs);
    if(a.expected_revision!==before)fail('revision_conflict','That day\'s values changed; read self_metric_context again',409);
    const changed=[];let fitness=false;
    for(const [metricId,value] of entries){
      const w=metricRow(database,metricId);if(!w)fail('not_found',`Metric ${metricId} is not an active metric in this workspace`,404);
      const ro=readOnlyReason(w);if(ro)fail('metric_read_only',`${w.values?.title??metricId} is ${ro}; it is not logged by hand`,409);
      const fields=valueFor(w,value,metricId),prev=latest(obs,metricId);
      const id=prev&&!SYNCED_SOURCES.has(prev.source)?prev.id:`hud_${a.date}_${metricId}`;
      database.logObservation({id,metricId,date:a.date,...fields,source:'chatgpt'});
      changed.push({field:metricId,title:w.values?.title??null,from:obsValue(prev),to:obsValue(fields),entry_id:id,corrected_existing:Boolean(prev&&prev.id===id)});
      if(FITNESS_INPUTS.includes(metricId))fitness=true;
    }
    const after=dayObservations(database,a.date);
    return {owner:identity.owner,record_id:a.date,date:a.date,changed_fields:changed,before_revision:before,revision:dayRevision(identity,a.date,after),
      fitness_summary:fitness?database.getFitnessSummary(a.date):undefined,
      recalculated_by_app:fitness?['fitness_bmr','fitness_neat','calorie_deficit','shoulder_width_to_waist_ratio']:[],duplicates_created:0,_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function metricLog(ctx,a){
  edit(a,['date','entries']);
  if(!validDate(a.date)||!Array.isArray(a.entries)||!a.entries.length||a.entries.length>20)fail('invalid_arguments','Use a date and 1–20 entries',400);
  const seen=new Set();
  const entries=a.entries.map(e=>{if(!e||!ID.test(e.metric_id??'')||!('value' in e)||Object.keys(e).some(k=>!['metric_id','value'].includes(k)))fail('invalid_arguments','Each entry is {metric_id, value}',400);
    if(seen.has(e.metric_id))fail('invalid_arguments','One value per metric per call',400);seen.add(e.metric_id);return [e.metric_id,e.value];});
  return logEntries(ctx,a,entries,'metric_log');
}
export async function fitnessLog(ctx,a){
  edit(a,['date','inputs']);
  if(!validDate(a.date)||!a.inputs||typeof a.inputs!=='object'||!Object.keys(a.inputs).length)fail('invalid_arguments','Use a date and at least one input',400);
  const entries=[];
  for(const [k,v] of Object.entries(a.inputs)){
    if(k==='jkd_boxing'){const id=jkdId(ctx.database);if(!id)fail('not_found','No JKD & Boxing metric in this workspace',404);entries.push([id,v]);}
    else if(FITNESS_INPUTS.includes(k))entries.push([k,v]);
    else fail('invalid_arguments',`${k} is not a fitness input`+(DERIVED_METRICS.has(k)?' (it is calculated by the app)':''),400);
  }
  return logEntries(ctx,a,entries,'fitness_log');
}
const METRIC_FIELDS={title:['title','text'],unit:['unit','text'],value_type:['valueType',['number','currency','duration_minutes','percent','boolean','text']],
  direction:['direction',['higher_better','lower_better','target_range']],aggregation:['aggregation',['sum','average','count_true','percent_true','min','max','last']],
  input_frequency:['inputFrequency',['daily','weekly','monthly']],status:['status',['Active','Paused']],show_in_today_output:['showInTodayOutput','boolean']};
export function metricDefinitionContext(ctx,a){
  const {database}=ctx;
  if(a?.metric_id===undefined)return {creation_revision:revisionOf(metadata(database,'db_metrics')),fields:Object.keys(METRIC_FIELDS)};
  const w=metricRow(database,a.metric_id);if(!w)fail('not_found','Metric not found',404);
  return {metric_id:w.recordId,values:w.values,revision:revisionOf(w),read_only_reason:readOnlyReason(w),fields:Object.keys(METRIC_FIELDS)};
}
export async function metricDefinitionSave(ctx,a){
  const {database,identity}=ctx;
  edit(a,['metric_id','fields']);
  if(!a.fields||typeof a.fields!=='object'||!Object.keys(a.fields).length)fail('invalid_arguments','Provide fields',400);
  const values={};
  for(const [k,v] of Object.entries(a.fields)){const f=METRIC_FIELDS[k];if(!f)fail('invalid_arguments',`${k} is not an editable metric field`,400);
    const [name,rule]=f;
    if(rule==='text'&&(typeof v!=='string'||!v.trim()||v.length>120))fail('invalid_arguments',`Invalid ${k}`,400);
    if(rule==='boolean'&&typeof v!=='boolean')fail('invalid_arguments',`Invalid ${k}`,400);
    if(Array.isArray(rule)&&!rule.includes(v))fail('invalid_arguments',`Invalid ${k}`,400);
    values[name]=v;}
  return transact(ctx,'metric_definition_save',a,async()=>{
    let id,before={},beforeRevision;
    if(a.metric_id===undefined){
      if(!values.title)fail('invalid_arguments','A new metric needs a title',400);
      beforeRevision=revisionOf(metadata(database,'db_metrics'));
      const h=hash('metric\0'+identity.subject+'\0'+a.request_id);id=`${h.slice(0,8)}-${h.slice(8,12)}-4${h.slice(13,16)}-a${h.slice(17,20)}-${h.slice(20,32)}`;
      Object.assign(values,{status:values.status??'Active',valueType:values.valueType??'number',aggregation:values.aggregation??'sum',inputFrequency:values.inputFrequency??'daily',companyScope:'personal'});
    }else{
      const w=metricRow(database,a.metric_id);if(!w)fail('not_found','Metric not found',404);
      const ro=readOnlyReason(w);if(ro)fail('metric_read_only',`This metric is ${ro}; its definition is managed there`,409);
      id=a.metric_id;before=w.values??{};beforeRevision=revisionOf(w);
    }
    if(a.expected_revision!==beforeRevision)fail('revision_conflict','The metric changed; read its context again',409);
    await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord('db_metrics',{id,...values});});
    const after=wrapperOf(database,'db_metrics',id);
    return {owner:identity.owner,record_id:id,changed_fields:diff(before,after.values).filter(c=>c.field!=='id'),before_revision:beforeRevision,revision:revisionOf(after),_allowed_touch:['db_metrics:'+id]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
function mealsOn(database,date){return database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_meals:%' AND json_extract(data_json,'$.values.date')=?").all(date).map(r=>JSON.parse(r.data_json));}
const mealView=w=>({meal_id:w.recordId,archived:w.archived===true,...Object.fromEntries(['title','status','date','description','calories','proteinGrams','carbsGrams','fatGrams','confidence','source'].map(k=>[k,w.values?.[k]??null])),revision:revisionOf(w)});
function profileRow(database){return database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_fitness:%'").all().map(r=>JSON.parse(r.data_json)).find(w=>!w.archived&&w.values?.status!=='Paused')??null;}
export function fitnessSummary(ctx,a){
  const {database,identity}=ctx;
  if(!a||!validDate(a.start_date)||(a.end_date!==undefined&&!validDate(a.end_date)))fail('invalid_arguments','Use start_date and optional end_date',400);
  const end=a.end_date??a.start_date;if(end<a.start_date)fail('invalid_arguments','end_date precedes start_date',400);
  const days=[];for(let d=a.start_date;d<=end;d=addDays(d,1)){if(days.length>=31)fail('invalid_arguments','At most 31 days per read',400);
    days.push({date:d,summary:database.getFitnessSummary(d),meals:mealsOn(database,d).filter(w=>!w.archived).map(mealView),
      meals_revision:hash(stable(mealsOn(database,d).map(w=>[w.recordId,revisionOf(w)])))});}
  const p=profileRow(database);
  return {owner:identity.owner,days,profile:p?{...p.values,id:p.recordId,revision:revisionOf(p)}:null,
    read_only:['bmr','neat','deficit','shoulderWidthToWaistRatio (calculated by the app)']};
}
const PROFILE_FIELDS={height_cm:['heightCm',50,250],age:['age',10,100],sex:['sex',['male','female']],neat_step_multiplier:['neatStepMultiplier',0,1],
  base_neat:['baseNeat',0,3000],thermic_food_ratio:['thermicFoodRatio',0,0.5],target_deficit:['targetDeficit',-3000,3000],notifications_enabled:['notificationsEnabled','boolean'],
  calorie_reminder_time:['calorieReminderTime','time'],workout_reminder_time:['workoutReminderTime','time']};
export async function fitnessProfileUpdate(ctx,a){
  const {database,identity}=ctx;
  edit(a,['patch']);
  if(!a.patch||typeof a.patch!=='object'||!Object.keys(a.patch).length)fail('invalid_arguments','Provide a patch',400);
  const values={};
  for(const [k,v] of Object.entries(a.patch)){const f=PROFILE_FIELDS[k];if(!f)fail('invalid_arguments',`${k} is not a profile field`,400);
    const [name,x,y]=f;
    if(Array.isArray(x)){if(!x.includes(v))fail('invalid_arguments',`Invalid ${k}`,400);}
    else if(x==='boolean'){if(typeof v!=='boolean')fail('invalid_arguments',`Invalid ${k}`,400);}
    else if(x==='time'){if(typeof v!=='string'||!/^([01]\d|2[0-3]):[0-5]\d$/.test(v))fail('invalid_arguments',`Invalid ${k}`,400);}
    else if(typeof v!=='number'||v<x||v>y)fail('invalid_arguments',`${k} must be between ${x} and ${y}`,400);
    values[name]=v;}
  return transact(ctx,'fitness_profile_update',a,async()=>{
    const p=profileRow(database);if(!p)fail('not_found','No active fitness profile; create it in the Fitness page',404);
    if(a.expected_revision!==revisionOf(p))fail('revision_conflict','The fitness profile changed; read self_fitness_summary again',409);
    await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord('db_fitness',{id:p.recordId,...values});});
    const after=wrapperOf(database,'db_fitness',p.recordId);
    return {owner:identity.owner,record_id:p.recordId,changed_fields:diff(p.values,after.values).filter(c=>c.field!=='id'),before_revision:revisionOf(p),revision:revisionOf(after),
      today_recalculated:database.getFitnessSummary(new Date().toISOString().slice(0,10)),_allowed_touch:['db_fitness:'+p.recordId]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
function adjustDaily(database,metricId,date,delta){
  // Same rule as the app's meal estimate: the day's total moves by the meal amount (never below zero).
  if(!Number.isFinite(delta)||delta===0)return null;
  const current=database.numericObservation(metricId,date)??0,next=Math.max(0,Math.round((current+delta)*10)/10);
  database.logObservation({id:`fitness_ai_${metricId}_${date}`,metricId,date,numericValue:next,booleanValue:null,textValue:null,source:'fitness_ai'});
  return {metric:metricId,from:current,to:next};
}
export async function mealLog(ctx,a){
  const {database,identity}=ctx;
  edit(a,['action','meal_id','date','meal']);
  if(!['create','update','archive'].includes(a.action))fail('invalid_arguments','action is create, update or archive',400);
  const m=a.meal??{};
  const allowed=['title','description','calories','protein_grams','carbs_grams','fat_grams','confidence','status'];
  if(Object.keys(m).some(k=>!allowed.includes(k)))fail('invalid_arguments','Unknown meal field',400);
  for(const k of ['calories','protein_grams','carbs_grams','fat_grams','confidence'])if(k in m&&(typeof m[k]!=='number'||m[k]<0||m[k]>(k==='confidence'?100:20000)))fail('invalid_arguments',`Invalid ${k}`,400);
  if('status' in m&&!['Estimated','Confirmed','Ignored'].includes(m.status))fail('invalid_arguments','Invalid status',400);
  return transact(ctx,'meal_'+a.action,a,async({stamp})=>{
    const totals=[];
    if(a.action==='create'){
      if(!validDate(a.date)||typeof m.title!=='string'||!m.title.trim()||typeof m.calories!=='number')fail('invalid_arguments','A new meal needs date, title and calories',400);
      const before=hash(stable(mealsOn(database,a.date).map(w=>[w.recordId,revisionOf(w)])));
      if(a.expected_revision!==before)fail('revision_conflict','That day\'s meals changed; read self_fitness_summary again',409);
      const conf=(m.confidence??100)/100;
      await nativeSavepoints(database,async()=>{database.applyMealEstimate(a.date,{calories:m.calories,proteinGrams:m.protein_grams??0,carbsGrams:m.carbs_grams??0,fatGrams:m.fat_grams??0,
        confidence:conf,items:[],notes:'',source:'manual',meals:[{name:m.title,description:m.description??'',calories:m.calories,proteinGrams:m.protein_grams??0,
        carbsGrams:m.carbs_grams??0,fatGrams:m.fat_grams??0,confidence:conf,items:[],notes:''}]},undefined);});
      const created=mealsOn(database,a.date).filter(w=>String(w.updatedAt??'')>=stamp||!before);
      const row=mealsOn(database,a.date).sort((x,y)=>String(y.createdAt??'').localeCompare(String(x.createdAt??'')))[0];
      return {owner:identity.owner,record_id:row?.recordId,action:'create',meal:row?mealView(row):null,changed_fields:[{field:'meal',from:null,to:m.title}],before_revision:before,
        revision:hash(stable(mealsOn(database,a.date).map(w=>[w.recordId,revisionOf(w)]))),daily_totals:database.getFitnessSummary(a.date),_allowed_touch:row?['db_meals:'+row.recordId]:[]};
    }
    if(!ID.test(a.meal_id??''))fail('invalid_arguments','meal_id is required',400);
    const w=wrapperOf(database,'db_meals',a.meal_id);if(!w)fail('not_found','Meal not found',404);
    if(a.expected_revision!==revisionOf(w))fail('revision_conflict','The meal changed; read it again',409);
    const v=w.values??{},date=v.date;
    if(a.action==='archive'){
      if(w.archived)return {owner:identity.owner,record_id:a.meal_id,action:'archive',changed_fields:[],revision:revisionOf(w),_allowed_touch:[]};
      await nativeSavepoints(database,async()=>{database.archiveWorkspaceRecord('db_meals',a.meal_id);
        totals.push(adjustDaily(database,'calories_intake',date,-(Number(v.calories)||0)),adjustDaily(database,'protein_grams',date,-(Number(v.proteinGrams)||0)));});
    }else{
      if(w.archived)fail('archived_meal','Restore the meal in the app before editing it',409);
      const map={title:'title',description:'description',calories:'calories',protein_grams:'proteinGrams',carbs_grams:'carbsGrams',fat_grams:'fatGrams',confidence:'confidence',status:'status'};
      const patch=Object.fromEntries(Object.entries(m).map(([k,x])=>[map[k],x]));
      await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord('db_meals',{id:a.meal_id,...patch});
        if('calories' in patch)totals.push(adjustDaily(database,'calories_intake',date,patch.calories-(Number(v.calories)||0)));
        if('proteinGrams' in patch)totals.push(adjustDaily(database,'protein_grams',date,patch.proteinGrams-(Number(v.proteinGrams)||0)));});
    }
    const after=wrapperOf(database,'db_meals',a.meal_id);
    return {owner:identity.owner,record_id:a.meal_id,action:a.action,meal:mealView(after),changed_fields:diff(v,after.values).filter(c=>c.field!=='id'),
      before_revision:revisionOf(w),revision:revisionOf(after),daily_totals_adjusted:totals.filter(Boolean),daily_totals:database.getFitnessSummary(date),_allowed_touch:['db_meals:'+a.meal_id]};
  },{allowPrefixes:NATIVE_EFFECTS});
}

// ---------- Generic workspace database rows (schema-checked, app record service, archive never delete) ----------
const ROW_DEDICATED={db_tasks:'self_task_* tools',db_goals:'self_goal_* tools',db_input_goals:'self_goal_* tools',db_war_notes:'self_war_note_save',
  db_metrics:'self_metric_definition_save',db_meals:'self_meal_log',db_fitness:'self_fitness_profile_update',db_floors:'read-only (game rules)',
  db_time_labels:'read-only (GOD MODE protected)',db_events:'read-only here (a Calendar source)',db_resistance:'self_resistance_* tools'};
const COMPUTED_TYPES=new Set(['formula','rollup','created_time','last_edited_time']);
function dbMeta(database,dbId){
  if(!/^db_[A-Za-z0-9_]{1,60}$/.test(dbId??''))fail('invalid_arguments','Use a workspace database id like db_resistance',400);
  const m=database.get('workspaceDatabases',dbId);if(!m||m.archived)fail('not_found','Database not found in this workspace',404);return m;
}
export function databaseRows(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>!['database_id','limit','offset','include_archived'].includes(k)))fail('invalid_arguments','Unexpected field',400);
  const m=dbMeta(database,a.database_id),limit=Math.min(Math.max(a.limit??20,1),50),offset=Math.max(a.offset??0,0);
  const rows=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE ? ORDER BY updated_at DESC").all(a.database_id+':%').map(r=>JSON.parse(r.data_json)).filter(w=>a.include_archived||!w.archived);
  return {owner:identity.owner,database_id:a.database_id,name:m.name,writable:!ROW_DEDICATED[a.database_id],dedicated_tool:ROW_DEDICATED[a.database_id]??null,
    columns:(m.properties??[]).map(p=>({id:p.id,name:p.name,type:p.type,required:p.required,options:p.options?.length?p.options:undefined,relation:p.relationDatabaseId??undefined,read_only:COMPUTED_TYPES.has(p.type)||undefined})),
    total:rows.length,offset,rows:rows.slice(offset,offset+limit).map(w=>({row_id:w.recordId,archived:w.archived===true,values:w.values,revision:revisionOf(w),updated_at:w.updatedAt??null})),
    creation_revision:revisionOf(m)};
}
function rowValues(m,patch){
  const props=new Map((m.properties??[]).map(p=>[p.id,p])),out={};
  if(!patch||typeof patch!=='object'||Array.isArray(patch)||!Object.keys(patch).length)fail('invalid_arguments','Provide values',400);
  for(const [k,v] of Object.entries(patch)){
    const p=props.get(k);if(!p)fail('invalid_arguments',`${k} is not a column of ${m.name}`,400);
    if(COMPUTED_TYPES.has(p.type))fail('invalid_arguments',`${p.name} is calculated by the app`,400);
    if(k==='companyScope'||k==='assigneeDeviceIds')fail('shared_scope_required','Company sharing uses the Company tools',409);
    if(v===null){if(p.required)fail('invalid_arguments',`${p.name} is required`,400);out[k]=undefined;continue;}
    const bad=()=>fail('invalid_arguments',`Invalid value for ${p.name} (${p.type})`,400);
    switch(p.type){
      case 'title':case 'text':case 'rich_text':case 'url':case 'email':case 'phone':if(typeof v!=='string'||v.length>20000||(p.type==='title'&&!v.trim()))bad();break;
      case 'number':case 'duration':case 'progress':if(typeof v!=='number'||!Number.isFinite(v))bad();break;
      case 'boolean':case 'checkbox':if(typeof v!=='boolean')bad();break;
      case 'date':if(typeof v!=='string'||!(validDate(v)||ISO.test(v)))bad();break;
      case 'date_range':if(!v||typeof v!=='object'||Object.keys(v).some(x=>!['start','end'].includes(x)))bad();break;
      case 'select':case 'status':if(typeof v!=='string'||(p.options?.length&&!p.options.includes(v)))bad();break;
      case 'multi_select':if(!Array.isArray(v)||v.some(x=>typeof x!=='string'))bad();break;
      case 'relation':if(!(typeof v==='string'&&ID.test(v))&&!(Array.isArray(v)&&v.length<=64&&v.every(x=>typeof x==='string'&&ID.test(x))))bad();break;
      case 'metric_reference':if(typeof v!=='string'||!ID.test(v))bad();break;
      default:bad();
    }
    out[k]=v;
  }
  return out;
}
export async function databaseRowSave(ctx,a){
  const {database,identity}=ctx;
  edit(a,['database_id','row_id','values','archive']);
  const m=dbMeta(database,a.database_id);
  if(ROW_DEDICATED[a.database_id])fail('use_dedicated_tool',`${m.name} rows change through ${ROW_DEDICATED[a.database_id]}`,409);
  const values=a.archive?null:rowValues(m,a.values);
  return transact(ctx,'database_row_'+(a.archive?'archive':a.row_id?'update':'create'),a,async()=>{
    let id,before={},beforeRevision,w=null;
    if(!a.row_id){
      if(a.archive)fail('invalid_arguments','archive needs row_id',400);
      beforeRevision=revisionOf(m);const h=hash('row\0'+identity.subject+'\0'+a.request_id);id=`${h.slice(0,8)}-${h.slice(8,12)}-4${h.slice(13,16)}-a${h.slice(17,20)}-${h.slice(20,32)}`;
      if(wrapperOf(database,a.database_id,id))fail('request_conflict','The deterministic row id already exists without its receipt',409);
    }else{
      if(!ID.test(a.row_id))fail('invalid_arguments','Invalid row_id',400);
      w=wrapperOf(database,a.database_id,a.row_id);if(!w)fail('not_found','Row not found',404);
      if(w.values?.companyScope==='company')fail('shared_scope_required','Shared Company rows change through the Company tools',409);
      id=a.row_id;before=w.values??{};beforeRevision=revisionOf(w);
      if(w.archived&&!a.archive)fail('archived_row','Restore the row in the app before editing it',409);
    }
    if(a.expected_revision!==beforeRevision)fail('revision_conflict','The row or database changed; read self_database_rows again',409);
    if(a.archive){
      if(!w.archived)await nativeSavepoints(database,async()=>{database.archiveWorkspaceRecord(a.database_id,id);});
    }else{
      await nativeSavepoints(database,async()=>{database.saveWorkspaceRecord(a.database_id,{id,...values});});
    }
    const after=wrapperOf(database,a.database_id,id);
    return {owner:identity.owner,record_id:id,database_id:a.database_id,action:a.archive?'archive':a.row_id?'update':'create',archived:after.archived===true,
      changed_fields:diff(before,after.values).filter(c=>c.field!=='id'),before_revision:beforeRevision,revision:revisionOf(after),values:after.values,
      _allowed_touch:[a.database_id+':'+id,...relationTouchAll(m,before,after.values)]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
function relationTouchAll(m,before,after){
  const out=[];for(const p of (m.properties??[]).filter(p=>p.type==='relation'&&p.relationDatabaseId)){
    for(const id of new Set([...[].concat(before?.[p.id]??[]),...[].concat(after?.[p.id]??[])]))out.push(p.relationDatabaseId+':'+id);}
  return out;
}

// ---------- Sleep, habits, morning routine, time report (the app's own methods) ----------
const sleepRow=(database,date)=>database.db.prepare('SELECT * FROM sleep_logs WHERE date=?').get(date)??null;
const sleepRevision=(identity,date,row)=>hash(stable({account:identity.account_id,date,row}));
export function sleepOverview(ctx,a){
  const {database,identity}=ctx;if(!a||!validDate(a.date))fail('invalid_arguments','Use date',400);
  return {owner:identity.owner,...database.getSleepOverview(a.date),revision:sleepRevision(identity,a.date,sleepRow(database,a.date))};
}
export async function sleepLog(ctx,a){
  const {database,identity}=ctx;
  edit(a,['date','bedtime','wake_time','awake_minutes','sleep_score','rem_minutes','deep_minutes','awakenings','notes']);
  if(!validDate(a.date)||!ISO.test(a.bedtime??'')||!ISO.test(a.wake_time??''))fail('invalid_arguments','date plus bedtime/wake_time as ISO date-times with a UTC offset',400);
  return transact(ctx,'sleep_log',a,async()=>{
    const before=sleepRow(database,a.date);
    if(a.expected_revision!==sleepRevision(identity,a.date,before))fail('revision_conflict','That night changed; read self_sleep_log_context again',409);
    await nativeSavepoints(database,async()=>{database.saveSleepLog({date:a.date,bedtime:a.bedtime,wakeTime:a.wake_time,awakeMinutes:a.awake_minutes,sleepScore:a.sleep_score,
      remMinutes:a.rem_minutes,deepMinutes:a.deep_minutes,awakenings:a.awakenings,notes:a.notes??''});});
    const after=sleepRow(database,a.date);
    return {owner:identity.owner,record_id:after?.id,date:a.date,changed_fields:diff(before??{},after??{}).filter(c=>!['updated_at','created_at'].includes(c.field)),
      before_revision:sleepRevision(identity,a.date,before),revision:sleepRevision(identity,a.date,after),one_per_night:true,_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export function habitsRead(ctx,a){
  const {database,identity}=ctx;if(!a||!validDate(a.start_date)||(a.end_date!==undefined&&!validDate(a.end_date)))fail('invalid_arguments','Use start_date and optional end_date',400);
  const end=a.end_date??a.start_date;
  const habits=database.list('habits').map(h=>({...h,revision:hash(stable(h))}));
  const logs=database.list('habitLogs').filter(l=>l.date>=a.start_date&&l.date<=end).map(l=>({...l,revision:hash(stable(l))}));
  return {owner:identity.owner,habits,logs,creation_revision:hash(stable({create:'habit',account:identity.account_id})),absent_log_revision_rule:'For a day without a log use expected_revision = hash of nothing: pass the value from the absent_revisions map.',
    absent_revisions:Object.fromEntries(habits.flatMap(h=>{const out=[];for(let d=a.start_date;d<=end&&out.length<62;d=addDays(d,1))if(!logs.some(l=>l.habitId===h.id&&l.date===d))out.push([`${h.id}|${d}`,hash(stable({absent:true,habit:h.id,date:d}))]);return out;}))};
}
export async function habitLog(ctx,a){
  const {database,identity}=ctx;
  edit(a,['habit_id','date','value','skipped']);
  if(!ID.test(a.habit_id??'')||!validDate(a.date)||!['boolean','number'].includes(typeof a.value))fail('invalid_arguments','habit_id, date and a boolean/number value',400);
  return transact(ctx,'habit_log',a,async()=>{
    if(!database.get('habits',a.habit_id))fail('not_found','Habit not found',404);
    const id=`habit_log_${a.habit_id}_${a.date}`,before=database.get('habitLogs',id)??null;
    const rev=before?hash(stable(before)):hash(stable({absent:true,habit:a.habit_id,date:a.date}));
    if(a.expected_revision!==rev)fail('revision_conflict','That habit day changed; read self_habit_context again',409);
    await nativeSavepoints(database,async()=>{database.logHabit(a.habit_id,a.date,a.value,a.skipped===true);});
    const after=database.get('habitLogs',id);
    return {owner:identity.owner,record_id:id,changed_fields:diff(before??{},after??{}).filter(c=>!['updatedAt','createdAt'].includes(c.field)),before_revision:rev,revision:hash(stable(after)),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
const HABIT_FIELDS=['title','valueType','scheduleType','weekdays','weeklyQuota','intervalDays','minimum','target','ceiling','metricId','goalId','projectId','contributesToFloor','recoveryBehavior','active'];
export async function habitSave(ctx,a){
  const {database,identity}=ctx;
  edit(a,['habit_id','fields']);
  if(!a.fields||typeof a.fields!=='object'||Object.keys(a.fields).some(k=>!HABIT_FIELDS.includes(k)))fail('invalid_arguments','Unknown habit field',400);
  return transact(ctx,'habit_save',a,async()=>{
    let before=null,id;
    if(a.habit_id){before=database.get('habits',a.habit_id);if(!before)fail('not_found','Habit not found',404);id=a.habit_id;
      if(a.expected_revision!==hash(stable(before)))fail('revision_conflict','The habit changed; read self_habit_context again',409);}
    else{const h=hash('habit\0'+identity.subject+'\0'+a.request_id);id='habit_'+h.slice(0,24);
      if(a.expected_revision!==hash(stable({create:'habit',account:identity.account_id})))fail('revision_conflict','Use the habit creation revision',409);}
    const ws=database.getSetting('active_workspace_id')??'workspace_primary';
    await nativeSavepoints(database,async()=>{database.saveHabit({...(before??{weekdays:[],contributesToFloor:false,recoveryBehavior:'optional',calendarMinutes:0,active:true}),...a.fields,id,workspaceId:before?.workspaceId??ws});});
    const after=database.get('habits',id);
    return {owner:identity.owner,record_id:id,changed_fields:diff(before??{},after).filter(c=>!['updatedAt','createdAt'].includes(c.field)),revision:hash(stable(after)),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export const habitCreationRevision=identity=>hash(stable({create:'habit',account:identity.account_id}));
export function morningRoutine(ctx,a){
  const {database,identity}=ctx;if(!a||!validDate(a.date))fail('invalid_arguments','Use date',400);
  // The app's overview materializes today's checklist rows; read it inside a rolled-back transaction.
  database.db.exec('BEGIN');
  try{const r=database.getMorningRoutine(a.date);return {owner:identity.owner,...r,revision:hash(stable(database.list('morningRoutineLogs').filter(l=>l.date===a.date)))};}
  finally{database.db.exec('ROLLBACK');}
}
export async function morningCheck(ctx,a){
  const {database,identity}=ctx;
  edit(a,['item_id','date','completed']);
  if(!ID.test(a.item_id??'')||!validDate(a.date)||typeof a.completed!=='boolean')fail('invalid_arguments','item_id, date and completed',400);
  return transact(ctx,'morning_check',a,async()=>{
    const rev=hash(stable(database.list('morningRoutineLogs').filter(l=>l.date===a.date)));
    if(a.expected_revision!==rev)fail('revision_conflict','The routine changed; read self_morning_routine again',409);
    let r;await nativeSavepoints(database,async()=>{r=database.setMorningRoutineCheck({itemId:a.item_id,date:a.date,completed:a.completed});});
    return {owner:identity.owner,record_id:a.item_id,date:a.date,changed_fields:[{field:'completed',to:a.completed}],
      revision:hash(stable(database.list('morningRoutineLogs').filter(l=>l.date===a.date))),routine:r,_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export function timeReport(ctx,a){
  const {database,identity}=ctx;if(!a||!validDate(a.start_date)||!validDate(a.end_date??''))fail('invalid_arguments','Use start_date and end_date',400);
  return {owner:identity.owner,report:database.getTimeTrackingReport({start:a.start_date,end:a.end_date})};
}

// ---------- Accounting (the app's own AccountingService on this workspace file) ----------
// Posting and reversing run AccountingService.post/reverse exactly as accounting:post / accounting:reverse do,
// then the same refreshCompanyMetrics step. Entries are never deleted: a mistake is reversed.
async function accountingFor(ctx){
  const {AccountingService}=await loadSelfDomain(process.env.MCP_SELF_APP||'/opt/transcendence/app');
  const svc=Object.create(AccountingService.prototype);
  svc.appDatabase=ctx.database;svc.db=ctx.database.db;svc.closed=false;svc.companyMetricChanged=()=>{};
  svc.deviceId=svc.stateValue('device_id');svc.deviceName=svc.stateValue('device_name');
  if(!svc.deviceId)fail('domain_unavailable','This workspace has no Accounting device identity yet; open Accounting in the app once',503);
  svc.syncStatus={state:'idle',deviceId:svc.deviceId,deviceName:svc.deviceName};
  return svc;
}
const metricsNote=database=>{let w=false;try{w=database.companyOwnerId()===database.companyDeviceId();}catch{}
  return w?'Accounting-synced metrics refreshed here by the app.':'The app refreshes the Accounting-synced Company metrics on the Company owner device (one-writer rule); they update when that device syncs this entry.';};
const ENTRY_KINDS=['income','expense','refund','transfer','exchange','owner_transfer'];
const entryRow=(database,id)=>database.db.prepare('SELECT * FROM accounting_entries WHERE id=?').get(id)??null;
const entryRevision=row=>row?hash(stable({id:row.id,status:row.status,revision:Number(row.revision),updated_at:row.updated_at})):null;
const ledgerRevision=(database,bookId)=>hash(stable({book:bookId,...database.db.prepare('SELECT count(*) n,max(updated_at) m FROM accounting_entries WHERE book_id=?').get(bookId)}));
export async function accountingRead(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>!['book_id','month','limit','offset','entry_id'].includes(k)))fail('invalid_arguments','Unexpected field',400);
  if(a.month!==undefined&&!/^\d{4}-(0[1-9]|1[0-2])$/.test(a.month))fail('invalid_arguments','month is YYYY-MM',400);
  const svc=await accountingFor(ctx);
  if(a.entry_id){const row=entryRow(database,a.entry_id);if(!row)fail('not_found','Entry not found',404);
    const e=svc.mapEntry(row);return {owner:identity.owner,entry:e,revision:entryRevision(row),reversals:database.db.prepare('SELECT id FROM accounting_entries WHERE reversed_entry_id=?').all(a.entry_id).map(r=>r.id)};}
  let d;database.db.exec('BEGIN');   // read only: anything the dashboard might materialize is rolled back
  try{d=svc.dashboard(a.book_id,a.month);}finally{database.db.exec('ROLLBACK');}
  const off=a.offset??0,lim=Math.min(a.limit??25,50);
  return {owner:identity.owner,month:d.month,book_id:d.selectedBookId,books:d.books,accounts:d.accounts,categories:d.categories,
    summary:d.summary,budgets:d.budgets,budget_goals:d.budgetGoals,open_conflicts:d.conflicts.length,
    entries:d.entries.slice(off,off+lim).map(e=>({...e,revision:entryRevision(entryRow(database,e.id))})),total_entries_listed:d.entries.length,
    amounts_note:'Amounts are integer minor units of the currency (e.g. cents; VND has no minor unit). Base = the book\'s base currency.',
    creation_revision:ledgerRevision(database,d.selectedBookId)};
}
export async function accountingPost(ctx,a){
  const {database,identity}=ctx;
  edit(a,['book_id','kind','account_id','category_id','amount','fee_amount','source_account_id','destination_account_id','destination_amount',
    'occurred_at','description','source_rate_to_base','destination_rate_to_base','rate_as_of','status']);
  if(!ENTRY_KINDS.includes(a.kind))fail('invalid_arguments','kind must be '+ENTRY_KINDS.join(', '),400);
  if(typeof a.amount!=='string'||!/^\d{1,13}(\.\d{1,4})?$/.test(a.amount))fail('invalid_arguments','amount is a positive decimal string, e.g. "125.50"',400);
  if(!['posted','draft',undefined].includes(a.status))fail('invalid_arguments','status is posted or draft',400);
  return transact(ctx,'accounting_post',a,async()=>{
    if(a.expected_revision!==ledgerRevision(database,a.book_id))fail('revision_conflict','The ledger changed; read self_accounting_edit_context again',409);
    const id='mcp_'+hash(identity.subject+'\0accounting\0'+a.request_id).slice(0,32);
    if(entryRow(database,id)||entryRow(database,id+':source'))fail('request_conflict','An entry for this request already exists',409);
    const svc=await accountingFor(ctx);let out;
    await nativeSavepoints(database,async()=>{svc.db=database.db;
      out=svc.post({id,bookId:a.book_id,kind:a.kind,accountId:a.account_id,categoryId:a.category_id,amount:a.amount,feeAmount:a.fee_amount,
        sourceAccountId:a.source_account_id,destinationAccountId:a.destination_account_id,destinationAmount:a.destination_amount,
        occurredAt:a.occurred_at,description:String(a.description??''),sourceRateToBase:a.source_rate_to_base,destinationRateToBase:a.destination_rate_to_base,
        rateAsOf:a.rate_as_of,status:a.status??'posted'});
      svc.refreshCompanyMetrics();});
    const entries=[].concat(out);
    return {owner:identity.owner,record_id:entries[0].id,entries:entries.map(e=>({id:e.id,book_id:e.bookId,kind:e.kind,status:e.status,occurred_at:e.occurredAt,
      description:e.description,lines:e.lines.map(l=>({account_id:l.accountId??null,category_id:l.categoryId??null,currency:l.currency,native_amount:l.nativeAmount,debit_base:l.debitBase,credit_base:l.creditBase}))})),
      balanced:true,changed_fields:[{field:'entry',to:entries.map(e=>e.id)}],revision:ledgerRevision(database,a.book_id),before_revision:a.expected_revision,
      synced_metrics:metricsNote(database),_allowed_touch:[]};
  },{companyEvents:true,allowPrefixes:['db_metrics:']});
}
export async function accountingReverse(ctx,a){
  const {database,identity}=ctx;
  edit(a,['entry_id','description']);
  if(!ID.test(a.entry_id??''))fail('invalid_arguments','entry_id',400);
  return transact(ctx,'accounting_reverse',a,async()=>{
    const row=entryRow(database,a.entry_id);if(!row)fail('not_found','Entry not found',404);
    if(a.expected_revision!==entryRevision(row))fail('revision_conflict','The entry changed; read it again',409);
    if(row.status!=='posted')fail('not_reversible','Only a posted entry can be reversed (this one is '+row.status+')',409);
    const svc=await accountingFor(ctx);let reversal;
    await nativeSavepoints(database,async()=>{svc.db=database.db;reversal=svc.reverse(a.entry_id,String(a.description??a.reason));svc.refreshCompanyMetrics();});
    const after=entryRow(database,a.entry_id);
    return {owner:identity.owner,record_id:a.entry_id,reversal_entry_id:reversal.id,changed_fields:[{field:'status',from:'posted',to:after.status}],
      before_revision:a.expected_revision,revision:entryRevision(after),original_kept:true,synced_metrics:metricsNote(database),_allowed_touch:[]};
  },{companyEvents:true,allowPrefixes:['db_metrics:']});
}
export async function accountingPostDraft(ctx,a){
  const {database,identity}=ctx;
  edit(a,['entry_id']);
  if(!ID.test(a.entry_id??''))fail('invalid_arguments','entry_id',400);
  return transact(ctx,'accounting_post_draft',a,async()=>{
    const row=entryRow(database,a.entry_id);if(!row)fail('not_found','Entry not found',404);
    if(a.expected_revision!==entryRevision(row))fail('revision_conflict','The entry changed; read it again',409);
    if(row.status!=='draft')fail('not_a_draft','Only a saved draft can be posted (this one is '+row.status+')',409);
    const svc=await accountingFor(ctx);
    await nativeSavepoints(database,async()=>{svc.db=database.db;svc.postDraft(a.entry_id);svc.refreshCompanyMetrics();});
    const after=entryRow(database,a.entry_id);
    return {owner:identity.owner,record_id:a.entry_id,changed_fields:[{field:'status',from:'draft',to:after.status}],
      before_revision:a.expected_revision,revision:entryRevision(after),synced_metrics:metricsNote(database),_allowed_touch:[]};
  },{companyEvents:true,allowPrefixes:['db_metrics:']});
}

// ---------- Execution: identity votes, manual time entries, close the day, end the week ----------
// Each write is the app's own method (the Execution page's vote save, Time tracking's manual entry / correction,
// execution:close-day, performance:end-week) inside the same guarded transaction as the other Self writes.
const voteId=(def,date)=>`vote_log_${def}_${date}`;
const voteRevision=(identity,def,date,log)=>hash(stable({account:identity.account_id,vote:def,date,log:log??null}));
const closeDayRevision=(identity,date,session)=>hash(stable({account:identity.account_id,day:date,session:session??null}));
const weekMarks=database=>({active:database.getSetting('performance_active_week_start_v1')??null,pending:database.getSetting('performance_pending_week_anchor_v1')??null});
const weekRevision=(identity,database)=>hash(stable({account:identity.account_id,week:weekMarks(database)}));
const entryDay=e=>String(e?.date??'');
const timeCreationRevision=(identity,database,date)=>hash(stable({account:identity.account_id,time_entries:date,
  entries:database.list('focusSessions').filter(e=>e.manual===true&&entryDay(e)===date).map(e=>e.id).sort()}));
export async function executionContext(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>k!=='date')||!validDate(a.date))fail('invalid_arguments','Use date (YYYY-MM-DD)',400);
  const defs=database.listWorkspaceRecords('db_identity_votes').filter(d=>!d.archived&&d.values?.archived!==true);
  const votes=defs.map(d=>{const log=database.get('identityVoteLogs',voteId(d.id,a.date))??null;
    return {definition_id:d.id,title:d.values?.title??d.values?.name??d.title??null,completed:log?.completed===true,revision:voteRevision(identity,d.id,a.date,log)};});
  const entries=database.list('focusSessions').filter(e=>entryDay(e)===a.date).map(e=>({entry_id:e.id,title:e.title??null,manual:e.manual===true,
    status:e.status??null,started_at:e.sessionStartedAt??e.startedAt??null,ended_at:e.endedAt??null,label_id:e.labelId??null,task_id:e.taskId??null,revision:hash(stable(e))}));
  const session=database.get('dailySessions',`daily_session_${a.date}`)??null;
  return {owner:identity.owner,date:a.date,identity_votes:votes,time_entries:entries,time_entry_creation_revision:timeCreationRevision(identity,database,a.date),
    day:{closed:session?.closed===true,closed_at:session?.closedAt??null,revision:closeDayRevision(identity,a.date,session)},
    performance_week:{...weekMarks(database),revision:weekRevision(identity,database)}};
}
export async function identityVoteLog(ctx,a){
  const {database,identity}=ctx;
  edit(a,['definition_id','date','completed']);
  if(!ID.test(a.definition_id??'')||!validDate(a.date)||typeof a.completed!=='boolean')fail('invalid_arguments','definition_id, date and completed (true/false)',400);
  return transact(ctx,'identity_vote_log',a,async()=>{
    const def=database.listWorkspaceRecords('db_identity_votes').find(d=>d.id===a.definition_id);
    if(!def||def.archived||def.values?.archived===true)fail('not_found','Identity vote not found in this workspace',404);
    const id=voteId(a.definition_id,a.date),before=database.get('identityVoteLogs',id)??null;
    if(a.expected_revision!==voteRevision(identity,a.definition_id,a.date,before))fail('revision_conflict','That vote changed; read self_execution_context again',409);
    await nativeSavepoints(database,async()=>{database.upsert('identityVoteLogs',{...(before??{}),id,definitionId:a.definition_id,date:a.date,completed:a.completed,
      note:before?.note??'',createdAt:before?.createdAt??new Date().toISOString()});});
    const after=database.get('identityVoteLogs',id);
    return {owner:identity.owner,record_id:id,changed_fields:[{field:'completed',from:before?.completed===true,to:after?.completed===true}],
      before_revision:a.expected_revision,revision:voteRevision(identity,a.definition_id,a.date,after),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function timeEntrySave(ctx,a){
  const {database,identity}=ctx;
  edit(a,['entry_id','title','started_at','ended_at','label_id','task_id','description']);
  if(a.started_at!==undefined&&!ISO.test(a.started_at))fail('invalid_arguments','started_at is an ISO date-time with a UTC offset',400);
  if(a.ended_at!==undefined&&!ISO.test(a.ended_at))fail('invalid_arguments','ended_at is an ISO date-time with a UTC offset',400);
  return transact(ctx,'time_entry_save',a,async()=>{
    let before=null,entry;
    const startOf=e=>e?.sessionStartedAt??e?.startedAt??null;
    if(a.entry_id){before=database.get('focusSessions',a.entry_id);if(!before)fail('not_found','Time entry not found',404);
      if(a.expected_revision!==hash(stable(before)))fail('revision_conflict','The time entry changed; read self_execution_context again',409);}
    else{
      if(!a.title||!a.started_at||!a.ended_at)fail('invalid_arguments','A new entry needs title, started_at and ended_at',400);
      const day=new Date(a.started_at).toLocaleDateString('en-CA');
      const ok=[day,a.started_at.slice(0,10)].some(d=>a.expected_revision===timeCreationRevision(identity,database,d));
      if(!ok)fail('revision_conflict','Time entries for that day changed; read self_execution_context again (time_entry_creation_revision)',409);}
    const s0=Date.parse(a.started_at??startOf(before)??''),e0=Date.parse(a.ended_at??before?.endedAt??'');
    if(!Number.isFinite(s0)||!Number.isFinite(e0)||e0<=s0||e0-s0>24*3600e3)fail('invalid_time_range','A time entry needs a start and an end, end after start, at most 24 hours long',400);
    await nativeSavepoints(database,async()=>{
      if(!before||before.manual===true){
        entry=database.saveManualTimeEntry({...(before?{id:before.id}:{}),title:String(a.title??before?.title??''),startedAt:a.started_at??startOf(before),
          endedAt:a.ended_at??before?.endedAt,labelId:a.label_id??before?.labelId??undefined,taskId:a.task_id??before?.taskId??undefined,
          description:a.description??before?.description??''});
      }else{
        entry=database.updateTimeEntry({id:before.id,...(a.started_at!==undefined?{startedAt:a.started_at}:{}),...(a.ended_at!==undefined?{endedAt:a.ended_at}:{}),
          ...(a.label_id!==undefined?{labelId:a.label_id}:{}),...(a.title!==undefined?{title:a.title}:{}),...(a.description!==undefined?{description:a.description}:{})});
      }});
    const id=entry?.id??before?.id,after=database.get('focusSessions',id);
    return {owner:identity.owner,record_id:id,action:before?(before.manual===true?'manual_entry_edited':'timer_entry_corrected'):'manual_entry_created',
      changed_fields:diff(before??{},after??{}).filter(c=>!['updated_at','updatedAt'].includes(c.field)).map(c=>({field:c.field})),
      before_revision:a.expected_revision,revision:after?hash(stable(after)):null,_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function dayClose(ctx,a){
  const {database,identity}=ctx;
  edit(a,['date']);if(!validDate(a.date))fail('invalid_arguments','date',400);
  return transact(ctx,'day_close',a,async()=>{
    const id=`daily_session_${a.date}`,before=database.get('dailySessions',id)??null;
    if(a.expected_revision!==closeDayRevision(identity,a.date,before))fail('revision_conflict','That day changed; read self_execution_context again',409);
    let result;await nativeSavepoints(database,async()=>{result=database.closeDay(a.date);});
    const after=database.get('dailySessions',id)??null;
    return {owner:identity.owner,record_id:id,closed:result?.closed===true,blockers:result?.closed?[]:(result?.reasons??result?.blockers??result?.missing??result),
      changed_fields:[{field:'closed',from:before?.closed===true,to:after?.closed===true}],before_revision:a.expected_revision,
      revision:closeDayRevision(identity,a.date,after),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function weekEnd(ctx,a){
  const {database,identity}=ctx;
  edit(a,['date']);if(!validDate(a.date))fail('invalid_arguments','date',400);
  return transact(ctx,'week_end',a,async()=>{
    if(a.expected_revision!==weekRevision(identity,database))fail('revision_conflict','The performance week changed; read self_execution_context again',409);
    const before=weekMarks(database);let overview;
    await nativeSavepoints(database,async()=>{overview=database.endPerformanceWeek(a.date);});
    const after=weekMarks(database);
    return {owner:identity.owner,record_id:'performance_week:'+(before.active??a.date),week_before:before,week_after:after,
      summary:overview&&typeof overview==='object'?Object.fromEntries(Object.entries(overview).filter(([,v])=>typeof v!=='object').slice(0,20)):null,
      changed_fields:[{field:'performance_week'}],before_revision:a.expected_revision,revision:weekRevision(identity,database),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}

// ---------- Rewards / level (progression API), pages, doctrine ----------
const rewardView=r=>{const {imageUrl,...rest}=r;return {...rest,has_image:Boolean(imageUrl)};};
const claimRevision=(identity,summary,rewardId,claims)=>hash(stable({account:identity.account_id,coins:summary.coins,reward:rewardId,claims}));
async function financials(ctx){try{return (await accountingFor(ctx)).motivationSummary(true);}catch{return undefined;}}
export async function progressionRead(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>!['date','reward_id'].includes(k))||(a.date!==undefined&&!validDate(a.date)))fail('invalid_arguments','Use optional date and reward_id',400);
  const fin=await financials(ctx);let out;
  database.db.exec('BEGIN');   // summaries may materialize derived rows; this read keeps nothing
  try{
    const date=a.date??new Date(Date.now()+7*36e5).toISOString().slice(0,10);
    const summary=database.getProgressionSummary(fin);
    const rewards=database.listProgressionRewards().filter(r=>!('deletedAt' in r));
    const claims=id=>database.list('rewardEvents').filter(e=>e.sourceId==='claim:'+id).length;
    const {recentEvents,...core}=summary;
    const pick=(o,keys)=>Object.fromEntries(keys.filter(k=>k in o).map(k=>[k,o[k]]));
    out={owner:identity.owner,date,summary:core,level:database.evaluateLevel(date),
      floors:database.calculateFloors(date).map(f=>pick(f,['floorId','currentFloor','desiredFloor','status','flipped','coverage','qualifyingDays','consecutiveDays'])),
      rewards:rewards.map(r=>({...rewardView(r),claimed_count:claims(r.id),claim_revision:claimRevision(identity,summary,r.id,claims(r.id))})),
      recent_reward_events:database.list('rewardEvents').sort((x,y)=>String(y.createdAt??'').localeCompare(String(x.createdAt??''))).slice(0,15)
        .map(e=>pick(e,['id','kind','source','sourceId','xp','coins','hp','createdAt','title','label'])),
      weekly_reviews:database.list('weeklyReviews').sort((x,y)=>String(y.startDate??y.weekStart??'').localeCompare(String(x.startDate??x.weekStart??''))).slice(0,8)
        .map(w=>pick(w,['id','kind','status','startDate','endDate','weekStart','weekEnd','closedOn','score','floorScore','outputScore','workSeconds','focusedSeconds','focusPercent','newLevel','nextFloorStatement','oneRuleNextWeek'])),
      read_only:'Floors, levels and weekly performance reviews are computed and closed by the app; only claiming a reward writes.'};
  }finally{database.db.exec('ROLLBACK');}
  return out;
}
export async function rewardClaim(ctx,a){
  const {database,identity}=ctx;
  edit(a,['reward_id']);
  if(!ID.test(a.reward_id??''))fail('invalid_arguments','reward_id',400);
  return transact(ctx,'reward_claim',a,async()=>{
    const fin=await financials(ctx);
    const summary=database.getProgressionSummary(fin),claims=database.list('rewardEvents').filter(e=>e.sourceId==='claim:'+a.reward_id).length;
    if(a.expected_revision!==claimRevision(identity,summary,a.reward_id,claims))fail('revision_conflict','Coins or claims changed; read self_progression again',409);
    let r;await nativeSavepoints(database,async()=>{r=database.claimProgressionReward({mutationId:'mcp_'+hash(identity.subject+'\0claim\0'+a.request_id).slice(0,32),rewardId:a.reward_id},fin);});
    return {owner:identity.owner,record_id:r.event?.id,reward_id:a.reward_id,coins_before:summary.coins,coins_after:r.summary?.coins,
      changed_fields:[{field:'coins',from:summary.coins,to:r.summary?.coins}],revision:claimRevision(identity,r.summary,a.reward_id,claims+1),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
const BLOCK_TYPES=['text','heading','bulleted_list','numbered_list','quote','todo','callout','divider'];
const pageRevision=(database,pageId)=>hash(stable(database.listPageBlocks(pageId).map(b=>[b.id,b.updatedAt,b.sortOrder])));
export function pageContext(ctx,a){
  const {database,identity}=ctx;if(!a||!ID.test(a.page_id??''))fail('invalid_arguments','page_id',400);
  const page=database.listWorkspacePages().find(p=>p.id===a.page_id);if(!page)fail('not_found','Page not found',404);
  return {owner:identity.owner,page,blocks:database.listPageBlocks(a.page_id),revision:pageRevision(database,a.page_id)};
}
export async function pageAppend(ctx,a){
  const {database,identity}=ctx;
  edit(a,['page_id','blocks']);
  if(!ID.test(a.page_id??'')||!Array.isArray(a.blocks)||!a.blocks.length||a.blocks.length>30)fail('invalid_arguments','page_id and 1-30 blocks',400);
  for(const b of a.blocks)if(!b||!BLOCK_TYPES.includes(b.type)||Object.keys(b).some(k=>!['type','text','checked'].includes(k))||(b.text!==undefined&&(typeof b.text!=='string'||b.text.length>10000)))
    fail('invalid_arguments','Each block is {type: '+BLOCK_TYPES.join('|')+', text, checked (todo)}',400);
  return transact(ctx,'page_append',a,async()=>{
    const page=database.listWorkspacePages().find(p=>p.id===a.page_id);if(!page)fail('not_found','Page not found',404);
    if(page.archived)fail('archived_page','Restore the page in the app before adding to it',409);
    if(page.kind!=='document')fail('not_a_document','This page is a '+page.kind+' page; only document pages take appended blocks (database rows: self_database_row_save)',409);
    if(a.expected_revision!==pageRevision(database,a.page_id))fail('revision_conflict','The page changed; read self_page_edit_context again',409);
    const existing=database.listPageBlocks(a.page_id);let order=Math.max(-1,...existing.map(b=>b.sortOrder))+1;const ids=[];
    await nativeSavepoints(database,async()=>{a.blocks.forEach((b,i)=>{const id='block_mcp_'+hash(identity.subject+'\0'+a.request_id+'\0'+i).slice(0,24);ids.push(id);
      database.savePageBlock({id,workspaceId:page.workspaceId,pageId:a.page_id,type:b.type,content:b.type==='divider'?{}:{text:b.text??'',...(b.type==='todo'?{checked:b.checked===true}:{})},sortOrder:order++});});});
    return {owner:identity.owner,record_id:a.page_id,added_block_ids:ids,changed_fields:[{field:'blocks',to:ids}],existing_blocks_unchanged:true,
      before_revision:a.expected_revision,revision:pageRevision(database,a.page_id),_allowed_touch:[]};
  });
}
export function doctrineRead(ctx,a){
  const {database,identity}=ctx;
  if(!a||Object.keys(a).some(k=>!['query','doc_id'].includes(k)))fail('invalid_arguments','Use query or doc_id',400);
  if(a.doc_id){const d=database.get('doctrineDocs',a.doc_id);if(!d)fail('not_found','Doctrine document not found',404);return {owner:identity.owner,doc:d};}
  if(a.query){if(typeof a.query!=='string'||a.query.length>200)fail('invalid_arguments','query is up to 200 characters',400);
    let hits;try{hits=database.doctrineSearch(a.query.replace(/[^\p{L}\p{N}\s]/gu,' '));}catch{hits=[];}return {owner:identity.owner,query:a.query,results:hits};}
  return {owner:identity.owner,docs:database.list('doctrineDocs').map(({content,...d})=>d)};
}

// ---------- Company delivery (the pull a member's Self runs when it opens) + read-back ----------
// MCP Company writes append to the server hub directly, so a member whose Self is not open never pulls
// them. This runs the app's own AppDatabase.applyCompanyEvents on that member's workspace with the hub's
// pending events (same query as ServerStore.syncEventsAfter). Collisions become native conflicts, never overwrites.
function hubPending(server,orgId,cursors,limit=2000){
  const origins=server.prepare("SELECT DISTINCT origin_device_id o FROM org_events WHERE org_id=? AND stream='company'").all(orgId).map(r=>String(r.o));
  const q=server.prepare("SELECT seq,payload_json FROM org_events WHERE org_id=? AND stream='company' AND origin_device_id=? AND sequence>? ORDER BY sequence LIMIT ?");
  return origins.flatMap(o=>q.all(orgId,o,cursors[o]??0,limit)).sort((a,b)=>Number(a.seq)-Number(b.seq)).slice(0,limit).map(r=>JSON.parse(String(r.payload_json)));
}
function readBack(database,taskId){
  if(!taskId)return null;
  const ref='plan:'+taskId,device=database.getSetting('company_device_id_v1');
  const rows=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_tasks:%' AND json_extract(data_json,'$.values.holefmRef')=?").all(ref).map(r=>JSON.parse(r.data_json));
  const shared=rows.filter(w=>w.values?.companyScope==='company');
  const w=shared[0]??null,v=w?.values??{};
  return {task_id:taskId,self_task_id:w?.recordId??null,present:Boolean(w),archived:w?.archived===true,
    assigned_to_this_member:Array.isArray(v.assigneeDeviceIds)&&v.assigneeDeviceIds.includes(device),
    in_war_map:Boolean(w&&!w.archived&&Array.isArray(v.assigneeDeviceIds)&&v.assigneeDeviceIds.includes(device)),
    linked_copies:rows.length,duplicate_link:rows.length>1};
}
export async function companyDeliver(ctx,a,{selfData}){
  const {database,identity}=ctx;
  if(!a||typeof a!=='object'||Object.keys(a).some(k=>!['task_id','preview','expected_revision','request_id','reason'].includes(k)))fail('invalid_arguments','Unexpected field',400);
  if(a.task_id!==undefined&&!WP.test(a.task_id))fail('invalid_arguments','task_id is a Marketing Weekly task ID (wp_…)',400);
  if(!a.preview)edit(a,['task_id']);
  const server=readOnly(join(selfData,'server.sqlite'));
  try{
    const m=server.prepare('SELECT o.id org_id,o.company_space_id space FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.account_id=?').get(identity.account_id);
    if(!m||database.companySpaceId()!==m.space)fail('company_not_joined','This workspace is not joined to the organization\'s Company space',409);
    const cursors=database.companyEventCursors(),pending=hubPending(server,m.org_id,cursors);
    const revision=hash(stable({account:identity.account_id,cursors,pending:pending.map(e=>e.id)}));
    const before=readBack(database,a.task_id),conflicts=()=>database.db.prepare('SELECT count(*) n FROM company_sync_conflicts').get().n;
    const base={owner:identity.owner,record_id:a.task_id??null,pending_events:pending.length,
      pending_kinds:[...new Set(pending.map(e=>e.databaseId))],revision,read_back:before,calendar_action_performed:false};
    if(a.preview)return {...base,preview:true};
    const rkey=RECEIPT+hash(identity.subject+'\0'+a.request_id),rfp=hash(stable({op:'company_deliver',args:a}));
    const prior=database.getSetting(rkey);
    if(prior){const p=JSON.parse(prior);if(p.fingerprint!==rfp)fail('request_conflict','This request ID was already used for a different delivery',409);
      return {...p.result,read_back:readBack(database,a.task_id),replayed:true};}
    if(a.expected_revision!==revision)fail('revision_conflict','Pending Company events changed; preview again',409);
    const c0=conflicts();let received=0,rounds=0;
    for(let batch=pending;batch.length&&rounds<10;rounds++){
      received+=database.applyCompanyEvents(batch);
      if(batch.length<2000)break;batch=hubPending(server,m.org_id,database.companyEventCursors());
    }
    const after=readBack(database,a.task_id),newConflicts=conflicts()-c0;
    database.audit('hole_mcp_company_delivery_v1',{subject:identity.subject,owner:identity.owner,request_id:a.request_id,reason:a.reason,
      pending:pending.length,received,conflicts:newConflicts,task_id:a.task_id??null,in_war_map:after?.in_war_map??null});
    const result={...base,pending_events_before:pending.length,pending_events:hubPending(server,m.org_id,database.companyEventCursors()).length,
      applied:received,new_conflicts:newConflicts,read_back:after,changed_fields:[],
      revision:hash(stable({account:identity.account_id,cursors:database.companyEventCursors()})),replayed:false,
      note:newConflicts?'Some events collided with local edits and were kept as native Company conflicts for review in the app; nothing was overwritten.':null};
    database.setSetting(rkey,JSON.stringify({fingerprint:rfp,result}));
    return result;
  }finally{server.close();}
}

export function ownerSyncEvidence(ctx,a,{bindings,selfData}){
  const {database,identity}=ctx;
  if(!a||!WP.test(a.task_id??'')||Object.keys(a).some(k=>k!=='task_id'))fail('invalid_arguments','Use a Marketing Weekly task ID (wp_…)',400);
  if(identity.owner!=='Vincent'||identity.role!=='owner')fail('owner_workspace_only','The linked owner sync reads the agency owner\'s own Company task',403);
  const ref='plan:'+a.task_id;
  const rows=database.db.prepare("SELECT data_json FROM workspace_records WHERE id LIKE 'db_tasks:%' AND json_extract(data_json,'$.values.holefmRef')=?").all(ref).map(r=>JSON.parse(r.data_json));
  if(!rows.length)fail('not_found','No linked Self task for this Marketing task in your workspace',404);
  if(rows.length>1)fail('duplicate_native_link','Several Self tasks link this Marketing task; owner review required: '+rows.map(r=>r.recordId).join(', '),409);
  const w=rows[0],v=w.values??{},devices=Array.isArray(v.assigneeDeviceIds)?v.assigneeDeviceIds.map(String):[];
  const server=readOnly(join(selfData,'server.sqlite'));
  let assignees;
  try{assignees=devices.map(device=>{const row=server.prepare('SELECT account_id,label FROM org_devices WHERE device_id=?').get(device);
    const binding=row?Object.entries(bindings).find(([,b])=>b.self_account_id===row.account_id):null;
    return {device_id:device,account_id:row?.account_id??null,device_label:row?.label??null,subject:binding?.[0]??null,owner:binding?.[1].owner??null};});}
  finally{server.close();}
  const deliveries=assignees.map(x=>{
    if(!x.account_id||x.account_id===identity.account_id)return {...x,delivered:x.account_id===identity.account_id};
    const path=resolve(selfData,'workspaces',x.account_id,'transcendence-os.sqlite');if(!existsSync(path))return {...x,delivered:false};
    const db=readOnly(path);
    try{const r=db.prepare('SELECT data_json FROM workspace_records WHERE id=?').get('db_tasks:'+w.recordId);const c=r?JSON.parse(r.data_json):null;
      const device=db.prepare("SELECT value FROM app_settings WHERE key='company_device_id_v1'").get()?.value;
      const delivered=Boolean(c&&!c.archived&&c.values?.holefmRef===ref&&c.values?.companyScope==='company');
      return {...x,delivered,in_war_map:delivered&&Array.isArray(c.values?.assigneeDeviceIds)&&c.values.assigneeDeviceIds.includes(device),delivered_record_id:c?w.recordId:null};}
    finally{db.close();}
  });
  const evidence={schema:'self-company-owner-evidence.v1',task_id:a.task_id,holefmRef:ref,self_task_id:w.recordId,title:v.title??null,status:v.status??null,
    archived:w.archived===true,company_shared:v.companyScope==='company',assignee_mode:v.assigneeMode??null,assignees:deliveries,
    self_task_revision:revisionOf(w),calendar_action_performed:false};
  return {...evidence,revision:hash(stable(evidence))};
}

// ---------- v88: page edit / create ----------
const pageMetaRevision=(database,page)=>hash(stable([page.id,page.title,page.icon,page.favorite,page.parentId??null,page.archived,page.updatedAt??null,pageRevision(database,page.id)]));
const pagesRevision=database=>hash(stable(database.listWorkspacePages().map(p=>[p.id,p.updatedAt??null])));
export function pageContextV2(ctx,a){
  const base=pageContext(ctx,a);
  return {...base,edit_revision:pageMetaRevision(ctx.database,base.page),pages_revision:pagesRevision(ctx.database)};
}
export async function pageEdit(ctx,a){
  const {database,identity}=ctx;
  edit(a,['page_id','page','update_blocks','archive_block_ids','move']);
  if(!ID.test(a.page_id??''))fail('invalid_arguments','page_id',400);
  const meta=a.page??null,upd=a.update_blocks??[],arch=a.archive_block_ids??[],move=a.move??[];
  if(!meta&&!upd.length&&!arch.length&&!move.length)fail('invalid_arguments','Give page, update_blocks, archive_block_ids or move',400);
  if(meta&&(typeof meta!=='object'||Object.keys(meta).some(k=>!['title','icon','favorite'].includes(k))))fail('invalid_arguments','page takes title, icon, favorite',400);
  if(meta?.title!==undefined&&(typeof meta.title!=='string'||!meta.title.trim()||meta.title.length>300))fail('invalid_arguments','title is 1-300 characters',400);
  if(![upd,arch,move].every(Array.isArray)||upd.length+arch.length+move.length>30)fail('invalid_arguments','At most 30 block changes',400);
  for(const b of upd)if(!b||!ID.test(b.block_id??'')||Object.keys(b).some(k=>!['block_id','text','checked','type'].includes(k))||(b.text!==undefined&&(typeof b.text!=='string'||b.text.length>10000))||(b.type!==undefined&&!BLOCK_TYPES.includes(b.type)))
    fail('invalid_arguments','update_blocks items are {block_id, text, checked, type}',400);
  for(const m of move)if(!m||!ID.test(m.block_id??'')||!Number.isInteger(m.sort_order)||m.sort_order<0||m.sort_order>100000)fail('invalid_arguments','move items are {block_id, sort_order}',400);
  return transact(ctx,'page_edit',a,async()=>{
    const page=database.listWorkspacePages().find(p=>p.id===a.page_id);if(!page)fail('not_found','Page not found',404);
    if(page.archived)fail('archived_page','Restore the page in the app before editing it',409);
    if((upd.length||arch.length||move.length)&&page.kind!=='document')fail('not_a_document','Blocks change only on document pages',409);
    if(a.expected_revision!==pageMetaRevision(database,page))fail('revision_conflict','The page changed; read self_page_edit_context again (edit_revision)',409);
    const blocks=new Map(database.listPageBlocks(a.page_id).map(b=>[b.id,b]));
    for(const id of [...upd.map(b=>b.block_id),...arch,...move.map(m=>m.block_id)])if(!blocks.has(id)||blocks.get(id).archived)fail('not_found','Block not found on this page: '+id,404);
    const changed=[];
    await nativeSavepoints(database,async()=>{
      if(meta){database.saveWorkspacePage({...page,...(meta.title!==undefined?{title:meta.title.trim()}:{}),...(meta.icon!==undefined?{icon:String(meta.icon).slice(0,40)}:{}),
        ...(meta.favorite!==undefined?{favorite:meta.favorite===true}:{})});changed.push({field:'page',to:Object.keys(meta)});}
      for(const b of upd){const old=blocks.get(b.block_id);
        if(b.type!==undefined&&!BLOCK_TYPES.includes(old.type))fail('invalid_arguments','Only text-like blocks change type here',400);
        const type=b.type??old.type,content=type==='divider'?{}:{...(old.content??{}),...(b.text!==undefined?{text:b.text}:{}),...(type==='todo'&&b.checked!==undefined?{checked:b.checked===true}:{})};
        database.savePageBlock({...old,type,content});changed.push({field:'block',id:b.block_id});}
      for(const m of move){const old=database.listPageBlocks(a.page_id).find(x=>x.id===m.block_id);database.savePageBlock({...old,sortOrder:m.sort_order});changed.push({field:'block_order',id:m.block_id});}
      for(const id of arch){database.archivePageBlock(id);changed.push({field:'block_archived',id});}
    });
    const after=database.listWorkspacePages().find(p=>p.id===a.page_id);
    return {owner:identity.owner,record_id:a.page_id,changed_fields:changed,before_revision:a.expected_revision,revision:pageMetaRevision(database,after),_allowed_touch:[]};
  });
}
export async function pageCreate(ctx,a){
  const {database,identity}=ctx;
  edit(a,['title','icon','parent_id']);
  if(typeof a.title!=='string'||!a.title.trim()||a.title.length>300)fail('invalid_arguments','title is 1-300 characters',400);
  if(a.parent_id!==undefined&&!ID.test(a.parent_id))fail('invalid_arguments','parent_id',400);
  return transact(ctx,'page_create',a,async()=>{
    if(a.expected_revision!==pagesRevision(database))fail('revision_conflict','Pages changed; read self_page_edit_context again (pages_revision)',409);
    const pages=database.listWorkspacePages();
    const parent=a.parent_id?pages.find(p=>p.id===a.parent_id&&!p.archived):null;if(a.parent_id&&!parent)fail('not_found','Parent page not found',404);
    const workspaceId=(parent??pages.find(p=>!p.archived)??pages[0])?.workspaceId;if(!workspaceId)fail('not_found','No workspace page to attach to',404);
    const id='page_mcp_'+hash(identity.subject+'\0'+a.request_id).slice(0,24);
    await nativeSavepoints(database,async()=>{database.saveWorkspacePage({id,workspaceId,...(parent?{parentId:parent.id}:{}),title:a.title.trim(),icon:String(a.icon??'📄').slice(0,40),
      kind:'document',favorite:false,archived:false,sortOrder:pages.length});});
    return {owner:identity.owner,record_id:id,changed_fields:[{field:'page',to:id}],revision:pagesRevision(database),_allowed_touch:[]};
  });
}
// ---------- v88: HUD resistance (the app's HudService) ----------
async function hudOf(database){
  const {HudService,RESISTANCE_TYPES}=await loadSelfDomain(process.env.MCP_SELF_APP||'/opt/transcendence/app');
  return {hud:new HudService(database,{}),types:RESISTANCE_TYPES};
}
const HUD_SOURCES=['hud','hud_mid_session','morning_routine'];
function openEncounters(database){
  return database.listWorkspaceRecords('db_resistance').filter(r=>HUD_SOURCES.includes(String(r.source))&&r.resolved!==true&&r.defeated!==true&&!r.giveUpAt&&r.archived!==true)
    .sort((x,y)=>String(y.date??'').localeCompare(String(x.date??''))).slice(0,30);
}
function resistanceRevision(identity,database){const f=database.getFocusState().active;
  return hash(stable([identity.account_id,openEncounters(database).map(r=>[r.id,r.status,r.updatedAt??null]),f?[f.id,f.status,f.areaId??null]:null]));}
export async function resistanceContext(ctx,a){
  const {database,identity}=ctx;const {hud,types}=await hudOf(database);const snap=hud.getSnapshot(),f=database.getFocusState().active;
  return {owner:identity.owner,resistance_types:types,
    input_goals:(snap.goals??[]).map(g=>({id:g.id,title:g.title,metric_ids:(g.drivers??[]).filter(d=>d.kind==='metric').map(d=>d.id),metrics:(g.drivers??[]).filter(d=>d.kind==='metric').map(d=>({id:d.id,title:d.title??d.label}))})),
    focus:f?{id:f.id,status:f.status,area_id:f.areaId??null,title:f.title??null,god_mode:f.godMode===true}:null,
    open_encounters:openEncounters(database).map(r=>({id:r.id,date:r.date,source:r.source,type:r.resistanceType,thought:r.exactThought,two_minute_action:r.twoMinuteAction,focus_session_id:r.focusSessionId??null,status:r.status})),
    revision:resistanceRevision(identity,database)};
}
const mutationOf=(identity,a)=>'mcp_'+hash(identity.subject+'\0resist\0'+a.request_id).slice(0,32);
export async function resistanceDefeat(ctx,a){
  const {database,identity}=ctx;
  edit(a,['resistance_type','thought','what_needs_done','input_goal_id','metric_ids','two_minute_action','target_minutes']);
  for(const k of ['thought','what_needs_done','two_minute_action'])if(typeof a[k]!=='string'||!a[k].trim()||a[k].length>2000)fail('invalid_arguments',k+' is 1-2,000 characters',400);
  if(!ID.test(a.input_goal_id??'')||typeof a.resistance_type!=='string')fail('invalid_arguments','resistance_type and input_goal_id',400);
  if(a.metric_ids!==undefined&&(!Array.isArray(a.metric_ids)||a.metric_ids.length>20||a.metric_ids.some(x=>!ID.test(String(x)))))fail('invalid_arguments','metric_ids',400);
  const {hud}=await hudOf(database);
  return transact(ctx,'resistance_defeat',a,async()=>{
    if(a.expected_revision!==resistanceRevision(identity,database))fail('revision_conflict','The HUD changed; read self_resistance_context again',409);
    let r;await nativeSavepoints(database,async()=>{r=hud.defeatResistance({thought:a.thought,resistanceType:a.resistance_type,whatNeedsDone:a.what_needs_done,inputGoalId:a.input_goal_id,
      metricIds:a.metric_ids??[],twoMinuteAction:a.two_minute_action,...(a.target_minutes?{startOptions:{targetMinutes:a.target_minutes}}:{}),mutationId:mutationOf(identity,a)});});
    return {owner:identity.owner,record_id:r.resistanceId,focus_session_id:r.focusSessionId,two_minute_action:r.twoMinuteAction,timer:'running',
      changed_fields:[{field:'resistance',to:r.resistanceId},{field:'focus_session',to:r.focusSessionId}],before_revision:a.expected_revision,revision:resistanceRevision(identity,database),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function resistanceFelt(ctx,a){
  const {database,identity}=ctx;edit(a,[]);const {hud}=await hudOf(database);
  return transact(ctx,'resistance_felt',a,async()=>{
    if(a.expected_revision!==resistanceRevision(identity,database))fail('revision_conflict','The HUD changed; read self_resistance_context again',409);
    let r;await nativeSavepoints(database,async()=>{r=hud.feelResistance({mutationId:mutationOf(identity,a)});});
    return {owner:identity.owner,record_id:r.resistanceId,focus_session_id:r.focusSessionId,changed_fields:[{field:'resistance',to:r.resistanceId}],
      before_revision:a.expected_revision,revision:resistanceRevision(identity,database),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function resistanceResolve(ctx,a){
  const {database,identity}=ctx;edit(a,['resistance_id','outcome']);
  if(!ID.test(a.resistance_id??'')||!['overcome','failed'].includes(a.outcome))fail('invalid_arguments','resistance_id and outcome overcome|failed',400);
  const {hud}=await hudOf(database);
  return transact(ctx,'resistance_resolve',a,async()=>{
    if(a.expected_revision!==resistanceRevision(identity,database))fail('revision_conflict','The HUD changed; read self_resistance_context again',409);
    const before=database.getWorkspaceRecord('db_resistance',a.resistance_id);if(!before||!['hud','hud_mid_session'].includes(String(before.source)))fail('not_found','Resistance encounter not found',404);
    await nativeSavepoints(database,async()=>{if(a.outcome==='overcome')hud.continueResistance({resistanceId:a.resistance_id,mutationId:mutationOf(identity,a)});
      else hud.failResistance({resistanceId:a.resistance_id,mutationId:mutationOf(identity,a)});});
    const after=database.getWorkspaceRecord('db_resistance',a.resistance_id);
    return {owner:identity.owner,record_id:a.resistance_id,outcome:a.outcome,status:after?.status??null,
      changed_fields:diff(before,after??{}).filter(c=>!['updatedAt','updated_at'].includes(c.field)).map(c=>({field:c.field})),before_revision:a.expected_revision,revision:resistanceRevision(identity,database),_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}
export async function morningResistance(ctx,a){
  const {database,identity}=ctx;edit(a,['item_id','date','thought']);
  if(!ID.test(a.item_id??'')||!validDate(a.date)||typeof a.thought!=='string'||!a.thought.trim()||a.thought.length>2000)fail('invalid_arguments','item_id, date and thought',400);
  return transact(ctx,'morning_resistance',a,async()=>{
    const rev=hash(stable(database.list('morningRoutineLogs').filter(l=>l.date===a.date)));
    if(a.expected_revision!==rev)fail('revision_conflict','The routine changed; read self_morning_routine again',409);
    let r;await nativeSavepoints(database,async()=>{r=database.feelMorningRoutineResistance({itemId:a.item_id,date:a.date,thought:a.thought});});
    return {owner:identity.owner,record_id:a.item_id,date:a.date,changed_fields:[{field:'resistance',to:a.thought.slice(0,80)}],
      revision:hash(stable(database.list('morningRoutineLogs').filter(l=>l.date===a.date))),routine:r,_allowed_touch:[]};
  },{allowPrefixes:NATIVE_EFFECTS});
}

// ---------- v96: loop numbers for the weekly digest (Self + Company) ----------
export function selfLoopStats(ctx,a){
  const {database,identity}=ctx;const weeks=Math.max(1,Math.min(Number(a?.weeks)||1,12));
  const now=Date.now(),since=now-weeks*7*86400e3,day=t=>new Date(t).toISOString().slice(0,10);
  const recs=db=>database.listWorkspaceRecordWrappers(db).filter(w=>w&&w.values&&w.archived!==true&&w.values.archived!==true);
  const when=v=>Date.parse(v.feltAt??v.failedAt??v.date??'')||0;
  const res=recs('db_resistance').map(w=>w.values).filter(v=>when(v)>=since);
  const byType={},byHour={};
  for(const v of res){const t=v.resistanceType||'other',ok=v.resolved===true||v.defeated===true;
    const g=byType[t]??={type:t,count:0,overcome:0};g.count++;if(ok)g.overcome++;
    const h=new Date(when(v)).getHours();byHour[h]=(byHour[h]??0)+1;}
  const votes=(database.list('identityVoteLogs')||[]).filter(l=>l.date>=day(since));
  const tasks=recs('db_tasks');const today=day(now);
  const company=tasks.filter(w=>w.values.companyScope==='company'),done=w=>String(w.values.status)==='Done';
  const doneIn=company.filter(w=>done(w)&&Date.parse(w.updatedAt??'')>=since);
  const onTime=doneIn.filter(w=>!w.values.deadline||day(Date.parse(w.updatedAt))<=String(w.values.deadline).slice(0,10));
  const late=company.filter(w=>!done(w)&&w.values.deadline&&String(w.values.deadline).slice(0,10)<today&&!['Cancelled'].includes(String(w.values.status)));
  const personalDone=tasks.filter(w=>w.values.companyScope!=='company'&&done(w)&&Date.parse(w.updatedAt??'')>=since).length;
  const peak=Object.entries(byHour).sort((x,y)=>y[1]-x[1])[0];
  return {owner:identity.owner,weeks,since:day(since),
    resistance:{total:res.length,overcome:res.filter(v=>v.resolved===true||v.defeated===true).length,
      by_type:Object.values(byType).sort((x,y)=>y.count-x.count).map(g=>({...g,overcome_rate:g.count?Math.round(100*g.overcome/g.count):null})),
      peak_hour:peak?Number(peak[0]):null,by_hour:byHour},
    identity_votes:{logged:votes.length,completed:votes.filter(v=>v.completed).length,
      completion_rate:votes.length?Math.round(100*votes.filter(v=>v.completed).length/votes.length):null},
    company_tasks:{done:doneIn.length,done_on_time:onTime.length,on_time_rate:doneIn.length?Math.round(100*onTime.length/doneIn.length):null,
      late_open:late.length,late:late.slice(0,15).map(w=>({task_id:w.recordId,title:w.values.title,deadline:w.values.deadline,status:w.values.status}))},
    personal_tasks_done:personalDone,
    how_to_use:'Weekly digest: one Self line (resistance pattern, identity-vote rate) and one Company line (on-time rate, late tasks); propose at most one change each, applied only after the owner says yes.'};
}
