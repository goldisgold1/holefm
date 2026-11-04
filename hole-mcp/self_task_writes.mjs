/** Disabled until separately approved. Fixed personal-task mutations only.
 * The existing workspace DB holds both native effects and the idempotency receipt
 * in one IMMEDIATE transaction. No app schema, credential, provider or boot code.
 * Local scheduling changes only due date/planned week; Calendar fields stay intact.
 */
import {createHash} from 'node:crypto';

export const fail=(code,message,status=403)=>{throw Object.assign(new Error(message),{code,status});};
const hash=x=>createHash('sha256').update(x).digest('hex');
const stable=x=>JSON.stringify(x,(_k,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
export const taskRevision=wrapper=>hash(JSON.stringify(wrapper));
const id=/^[A-Za-z0-9_.:@-]{1,160}$/;
const date=/^\d{4}-\d{2}-\d{2}$/;
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const object=x=>x&&typeof x==='object'&&!Array.isArray(x);
const PATCH=new Set(['title','notes','priority','status','deadline','plannedWeekStart','estimateMinutes']);
const STATES=new Set(['Backlog','Active','Scheduled','Doing','Done','Paused']);
const TYPES=new Set(['Deep Work','Output','Maintenance','Admin','Routine']);
const validDate=value=>typeof value==='string'&&date.test(value)&&Number.isFinite(Date.parse(value+'T00:00:00Z'))&&new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
function scheduleValues(a) {
  const fields={planned_date:'deadline',planned_week_start:'plannedWeekStart'},patch={};
  for(const [input,field] of Object.entries(fields))if(own(a,input)) {
    if(a[input]!==null&&!validDate(a[input]))fail('invalid_arguments','Use a valid local planning date or null',400);
    patch[field]=a[input]===null?undefined:a[input];
  }
  if(!Object.keys(patch).length)fail('invalid_arguments','Provide a local due date or planned week',400);
  if(patch.deadline&&patch.plannedWeekStart) {
    const days=(Date.parse(patch.deadline+'T00:00:00Z')-Date.parse(patch.plannedWeekStart+'T00:00:00Z'))/86400000;
    if(days<0||days>6)fail('invalid_arguments','The due date must belong to the explicitly selected planned week',400);
  }
  return patch;
}

export function taskCreateContext(database,identity,projectId) {
  if(!identity?.subject||!identity.account_id)fail('forbidden','Missing authenticated task ownership');
  const metadata=database.get('workspaceDatabases','db_tasks');
  const workspaceId=database.getSetting('active_workspace_id')??'workspace_primary';
  if(!metadata||metadata.archived||metadata.workspaceId!==workspaceId)fail('domain_unavailable','The active personal task database is unavailable',503);
  let project=null;
  if(projectId!==undefined) {
    if(!id.test(projectId??''))fail('invalid_arguments','Invalid personal project reference',400);
    project=database.get('workspaceRecords','db_projects:'+projectId);
    if(!project||project.archived||project.workspaceId!==workspaceId)fail('not_found','Personal project not found in this workspace',404);
    assertPersonalTask(database,project.values);
  }
  const revision=hash(stable({subject:identity.subject,account_id:identity.account_id,workspace_id:workspaceId,metadata,project}));
  return {creation_revision:revision,project_id:projectId??null,required_fields:(metadata.properties??[]).filter(p=>p.required).map(p=>({id:p.id,name:p.name,type:p.type})),
    scope:'personal',initial_status:'Backlog',calendar_action_performed:false};
}

export async function nativeSavepoints(database,operation) {
  const connection=database.db;let serial=0;const stack=[];
  const allowed=sql=>{
    if(/\b(?:CREATE|ALTER|DROP|VACUUM|ATTACH|DETACH)\b/i.test(sql))fail('migration_required','Database schema changes require the native app maintenance flow',409);
  };
  database.db=new Proxy(connection,{get(target,key){
    if(key==='exec')return sql=>{
      const command=String(sql).trim().replace(/;$/,'').trim();
      if(/^BEGIN(?: (?:IMMEDIATE|DEFERRED|EXCLUSIVE))?$/i.test(command)) {
        const name='hole_mcp_native_'+(++serial);target.exec('SAVEPOINT '+name);stack.push(name);return;
      }
      if(/^(?:COMMIT|END)(?: TRANSACTION)?$/i.test(command)) {
        if(!stack.length)fail('transaction_contract_changed','The native operation attempted to commit outside its savepoint',503);
        target.exec('RELEASE SAVEPOINT '+stack.pop());return;
      }
      if(/^ROLLBACK(?: TRANSACTION)?$/i.test(command)) {
        if(!stack.length)fail('transaction_contract_changed','The native operation attempted an unmatched rollback',503);
        const name=stack.pop();target.exec('ROLLBACK TO SAVEPOINT '+name);target.exec('RELEASE SAVEPOINT '+name);return;
      }
      allowed(command);
      if(/\b(?:BEGIN|COMMIT|END TRANSACTION)\b/i.test(command))fail('transaction_contract_changed','The native transaction boundary requires review',503);
      return target.exec(sql);
    };
    if(key==='prepare')return sql=>{allowed(String(sql));return target.prepare(sql);};
    const value=Reflect.get(target,key,target);return typeof value==='function'?value.bind(target):value;
  }});
  try {
    const result=await operation();
    if(stack.length)fail('transaction_contract_changed','The native operation left an incomplete transaction',503);
    return result;
  }finally{database.db=connection;}
}
export function validateTaskMutation(action,a) {
  if(!['create','update','schedule','archive'].includes(action)||!object(a)) fail('invalid_arguments','Unsupported task mutation',400);
  const common=['expected_revision','request_id','reason'];
  const optional=action==='create'?['notes','priority','project_id','estimateMinutes','successCondition','taskType','deadline','plannedWeekStart']:action==='schedule'?['planned_date','planned_week_start']:[];
  const required=[...common,...(action==='create'?['title']:['task_id']),...(action==='update'?['patch']:[])];
  if(Object.keys(a).some(k=>![...required,...optional].includes(k))||required.some(k=>!own(a,k))) fail('invalid_arguments','Unexpected or missing task fields',400);
  if((action!=='create'&&!id.test(a.task_id??''))||!/^[A-Za-z0-9_.:-]{1,120}$/.test(a.request_id??'')||!/^[0-9a-f]{64}$/.test(a.expected_revision??'')) fail('invalid_arguments','Invalid task reference or revision',400);
  if(typeof a.reason!=='string'||!a.reason.trim()||a.reason.length>500) fail('invalid_arguments','A short reason is required',400);
  if(action==='schedule'){scheduleValues(a);return;}
  if(action==='archive')return;
  const p=action==='create'?a:a.patch;
  if(action==='update'&&(!object(p)||!Object.keys(p).length||Object.keys(p).some(k=>!PATCH.has(k)))) fail('invalid_arguments','Unsupported task edit field',400);
  for(const k of ['title','notes','successCondition']) if(own(p,k)&&(typeof p[k]!=='string'||p[k].length>(k==='title'?300:10000)||(k==='title'&&!p[k].trim()))) fail('invalid_arguments','Invalid task text',400);
  if(action==='create'&&own(p,'project_id')&&!id.test(p.project_id??'')) fail('invalid_arguments','Invalid personal project reference',400);
  if(own(p,'taskType')&&!TYPES.has(p.taskType)) fail('invalid_arguments','Invalid native task type',400);
  if(own(p,'priority')&&!['mit','secondary','delegate'].includes(p.priority)) fail('invalid_arguments','Invalid task priority',400);
  if(own(p,'status')&&!STATES.has(p.status)) fail('invalid_arguments','Invalid task status',400);
  if(own(p,'estimateMinutes')&&(!Number.isInteger(p.estimateMinutes)||p.estimateMinutes<1||p.estimateMinutes>1440)) fail('invalid_arguments','Invalid task estimate',400);
  for(const key of ['deadline','plannedWeekStart']) if(own(p,key)&&p[key]!==null) {
    if(!validDate(p[key])) fail('invalid_arguments','Invalid task date',400);
  }
}

export function assertPersonalTask(database,task) {
  if(task.holefmRef||task.holefmAuto) fail('managed_task','This task is managed by hole.fm Marketing; use its canonical task tool');
  if(task.companyScope==='company'||task.companyOwnerDeviceId||task.assigneeDeviceIds?.length)
    fail('shared_scope_required','Shared Company tasks require a separately reviewed ownership contract');
  const parent=task.projectId?database.getWorkspaceRecord('db_projects',String(task.projectId)):null;
  if(parent?.companyScope==='company') fail('shared_scope_required','A shared Company project is outside this write grant');
}

export function assertCalendarSafe(action,before,patch,calendarFields) {
  const linked=Boolean(before.calendarId||before.calendarEventId||before.calendarEventKey||before.calendarImportSource||String(before.id).startsWith('calendar_'));
  const scheduled=Boolean(before.scheduledStart);
  const pending=before.calendarSyncStatus&&before.calendarSyncStatus!=='local_only'&&before.calendarSyncStatus!=='synced';
  if(action==='archive'&&(linked||scheduled||pending)) fail('calendar_action_required','Calendar-linked or scheduled tasks must be archived through the Calendar-aware app flow');
  if(action==='update'&&pending) fail('calendar_action_required','Resolve the pending Calendar state before editing this task');
  if(action==='update'&&(linked||scheduled)&&stable(calendarFields(before))!==stable(calendarFields({...before,...patch})))
    fail('calendar_action_required','This edit changes Calendar fields; use the Calendar-aware app flow');
}

export async function mutatePersonalTask({database,planning,identity,calendarFields,progressionKey='progression_canonical_migration_v1',beforeCommit},action,args) {
  validateTaskMutation(action,args);
  // Authorization is rechecked by the fixed writer before obtaining this DB.
  // The same immutable subject/account binding namespaces receipts and audit.
  if(!identity?.subject||!identity.account_id||!['Vincent','Eleanor'].includes(identity.owner)) fail('forbidden','Missing authenticated task ownership');
  const key='hole_mcp_task_receipt_v1:'+hash(identity.subject+'\0'+args.request_id);
  const fingerprint=hash(stable({subject:identity.subject,account:identity.account_id,action,args}));
  database.db.exec('BEGIN IMMEDIATE');
  try {
    const stored=database.getSetting(key);
    if(stored) {
      let receipt;try{receipt=JSON.parse(stored);}catch{fail('receipt_unavailable','The saved retry receipt requires review',503);}
      if(receipt.fingerprint!==fingerprint) fail('request_conflict','This request ID was already used for a different edit',409);
      database.db.exec('COMMIT');
      return {...receipt.result,replayed:true};
    }
    const taskId=action==='create'?'mcp_'+hash(identity.subject+'\0'+args.request_id):args.task_id;
    const wrapper=database.get('workspaceRecords','db_tasks:'+taskId);
    if(action!=='create'&&(!wrapper||wrapper.databaseId!=='db_tasks'||wrapper.recordId!==taskId)) fail('not_found','Task not found in this workspace',404);
    if(action==='create'&&wrapper)fail('request_conflict','The deterministic task reference already exists without its matching receipt',409);
    const beforeRevision=action==='create'?taskCreateContext(database,identity,args.project_id).creation_revision:taskRevision(wrapper);
    if(beforeRevision!==args.expected_revision) fail('revision_conflict','The task changed; read its current details before retrying',409);
    const task=action==='create'?{id:taskId,projectId:args.project_id}:database.getWorkspaceRecord('db_tasks',taskId);
    assertPersonalTask(database,task);
    if(wrapper?.archived===true&&action!=='archive') fail('archived_task','Restore the task through the app before editing it',409);
    const patch=action==='schedule'?scheduleValues(args):args.patch??{};
    if(action==='update'||action==='archive'||action==='schedule')assertCalendarSafe(action==='schedule'?'update':action,task,patch,calendarFields);
    // No Company sync event may escape a supposedly personal task operation.
    const companyEvent=database.recordCompanyEvent;
    const migration=database.ensureProgressionMigration;
    database.recordCompanyEvent=()=>fail('shared_scope_required','This operation would modify shared Company state');
    database.ensureProgressionMigration=()=>{
      if(database.getSetting(progressionKey)!=='complete')fail('migration_required','Open the native app to complete its existing progression migration before a completion edit',409);
    };
    try {
      await nativeSavepoints(database,async()=>{
        if(action==='create') {
          const fields=Object.fromEntries(['title','notes','priority','estimateMinutes','successCondition','taskType','deadline','plannedWeekStart'].filter(k=>own(args,k)).map(k=>[k,args[k]===null?undefined:args[k]]));
          await planning.saveTask({id:taskId,...fields,projectId:args.project_id,status:'Backlog'});
        } else if(action==='schedule') {
          await planning.saveTask({id:taskId,...patch});
        } else if(action==='update') {
          const normalized=Object.fromEntries(Object.entries(patch).map(([k,v])=>[k,v===null?undefined:v]));
          await planning.saveTask({id:taskId,...normalized});
        } else if(wrapper.archived!==true) await planning.archiveTask(taskId,false);
      });
    } finally {database.recordCompanyEvent=companyEvent;database.ensureProgressionMigration=migration;}
    const after=database.get('workspaceRecords','db_tasks:'+taskId);
    if(action==='schedule'&&(stable(calendarFields(task))!==stable(calendarFields(after.values))||task.calendarSyncStatus!==after.values.calendarSyncStatus))
      fail('calendar_action_blocked','The native save attempted a Calendar change; the local plan was rolled back',409);
    const result={task_id:taskId,owner:identity.owner,revision:taskRevision(after),archived:after.archived===true,
      changed:taskRevision(after)!==beforeRevision,replayed:false,calendar_action_performed:false,
      ...(action==='schedule'?{planned_date:after.values.deadline??null,planned_week_start:after.values.plannedWeekStart??null,planning_kind:'local_due_date_and_week',calendar_fields_unchanged:true,calendar_sync_queued:false}:{}),
      native_completion_rules_applied:action==='update'&&own(patch,'status')};
    database.audit('hole_mcp_task_write_v1',{subject:identity.subject,owner:identity.owner,action,task_id:taskId,
      request_id:args.request_id,reason:args.reason,before_revision:beforeRevision,after_revision:result.revision,request_hash:fingerprint});
    database.setSetting(key,JSON.stringify({fingerprint,result}));
    // Test-only dependency injection. The stdin protocol never accepts a hook.
    if(beforeCommit) await beforeCommit(result);
    database.db.exec('COMMIT');return result;
  } catch(error) {
    try{database.db.exec('ROLLBACK');}catch{}
    if(error.code==='ERR_SQLITE_ERROR'&&/locked|busy/i.test(error.message)) fail('source_busy','Another task save is in progress; retry the same request ID',503);
    throw error;
  }
}
