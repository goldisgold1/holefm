/** SQLite authorizer plus exact row deltas around unchanged native task save.
 * No Company write, Calendar operation, constructor, migration or schema edit. */
import {constants as S} from 'node:sqlite';import {createHash} from 'node:crypto';
import {canonical,fail,sha} from '../task_bridge_candidate/self/common.mjs';
const TABLES=['workspace_records','tasks','revisions','audit_events','recurrence_rules','reminders','company_sync_events','company_sync_heads'];
const JSON_TABLES=new Set(TABLES.filter(t=>!t.startsWith('company_'))),LIMIT=3000,BYTES=4_000_000;
const key=(t,r)=>t==='company_sync_heads'?`${r.database_id}:${r.record_id}`:r.id,plain=v=>JSON.parse(JSON.stringify(v)),eq=(a,b)=>canonical(a)===canonical(b);

// 2026-10-18: revisions/audit_events are append-only histories (11k+ rows, 30 MB here).
// Compare only rows added after a rowid mark; any change to an older row (upsert bumps
// updated_at, delete/replace changes the count/bytes) is a scope violation.
const APPEND=new Set(['revisions','audit_events']);
const appendMark=(d,t)=>Number(d.db.prepare(`SELECT COALESCE(MAX(rowid),0) m FROM ${t}`).get().m);
const appendAgg=(d,t,m)=>{const h=createHash('sha256');let n=0;for(const r of d.db.prepare(`SELECT rowid r,id,updated_at,data_json FROM ${t} WHERE rowid<=? ORDER BY rowid`).iterate(m)){n++;h.update(`${r.r}\u0000${r.id}\u0000${r.updated_at}\u0000${r.data_json}\u0001`);}return `${n}:${h.digest('hex')}`;};
function readAppend(d,t,since,state){
  if(!since){const m=appendMark(d,t);state.__append[t]={m,agg:appendAgg(d,t,m)};return {map:new Map(),size:0};}
  const {m,agg}=since.__append[t];if(appendAgg(d,t,m)!==agg)fail('native_write_scope_violation','An existing native history row changed',409);
  const rows=d.db.prepare(`SELECT * FROM ${t} WHERE rowid>? LIMIT ${LIMIT+1}`).all(m);if(rows.length>LIMIT)fail('native_size_bound');
  return {map:new Map(rows.map(r=>[key(t,r),plain(r)])),size:rows.reduce((n,r)=>n+String(r.data_json??'').length,0)};
}
function read(d,since){const out={__append:{}};let total=0;for(const t of TABLES){if(APPEND.has(t)){const x=readAppend(d,t,since,out);total+=x.size;if(total>BYTES)fail('native_size_bound');out[t]=x.map;continue;}const n=Number(d.db.prepare(`SELECT COUNT(*) n FROM ${t}`).get().n);if(n>LIMIT)fail('native_size_bound');
  const col=JSON_TABLES.has(t)?'data_json':t==='company_sync_events'?'payload_json':null;if(col){total+=Number(d.db.prepare(`SELECT COALESCE(SUM(length(${col})),0) n FROM ${t}`).get().n);if(total>BYTES)fail('native_size_bound');}
  out[t]=new Map(d.db.prepare(`SELECT * FROM ${t} LIMIT ${LIMIT+1}`).all().map(r=>[key(t,r),plain(r)]));}return out;}
const json=r=>r?JSON.parse(r.data_json):null,changed=(a,b)=>[...new Set([...a.keys(),...b.keys()])].filter(k=>!eq(a.get(k)??null,b.get(k)??null));
const metadata=v=>{const x={...v};delete x.createdAt;delete x.updatedAt;return x;};
function check(before,after,{task_id,expected_task}){
  for(const id of changed(before.workspace_records,after.workspace_records)){const a=json(before.workspace_records.get(id)),b=json(after.workspace_records.get(id));
    if(id!==`db_tasks:${task_id}`||!a||!b||!eq(b.values,plain(expected_task))||b.archived!==a.archived||!eq(metadata({...a,values:b.values}),metadata(b)))fail('native_write_scope_violation');}
  const task=json(after.workspace_records.get(`db_tasks:${task_id}`));if(!task||!eq(task.values,plain(expected_task)))fail('native_write_scope_violation');
  for(const id of changed(before.tasks,after.tasks)){const a=json(before.tasks.get(id)),b=json(after.tasks.get(id));if(id!==task_id||!a||!b||!eq(metadata(b),metadata(plain({...a,...expected_task}))))fail('native_write_scope_violation');}
  for(const t of ['recurrence_rules','reminders','company_sync_events','company_sync_heads'])if(changed(before[t],after[t]).length)fail('native_write_scope_violation');
  for(const id of changed(before.revisions,after.revisions)){const a=before.revisions.get(id),b=json(after.revisions.get(id));if(a||!b||b.entityType!=='workspaceRecord'||b.entityId!==`db_tasks:${task_id}`||!eq(b.after,plain(expected_task)))fail('native_write_scope_violation');}
  for(const id of changed(before.audit_events,after.audit_events)){const a=before.audit_events.get(id),b=json(after.audit_events.get(id));if(a||!b||b.type!=='entity_upsert'||!new Set([`workspaceRecords:db_tasks:${task_id}`,`tasks:${task_id}`]).has(`${b.detail?.entity}:${b.detail?.id}`))fail('native_write_scope_violation');}
  return {schema:'personal-native-task-write-evidence.v1',task_id,changed_workspace_ids:changed(before.workspace_records,after.workspace_records),before_digest:sha(Object.fromEntries(TABLES.map(t=>[t,[...before[t]]]))),after_digest:sha(Object.fromEntries(TABLES.map(t=>[t,[...after[t]]])))};
}
export async function taskOnlyWrite(database,expectation,operation){
  if(typeof database.db.setAuthorizer!=='function')fail('native_write_guard_unavailable','SQLite authorizer is required',503);
  const before=read(database),writes=new Set(TABLES.filter(t=>!t.startsWith('company_'))),allowed=new Set([S.SQLITE_SELECT,S.SQLITE_READ,S.SQLITE_FUNCTION,S.SQLITE_TRANSACTION,S.SQLITE_SAVEPOINT,S.SQLITE_RECURSIVE]);let denied=false;
  database.db.setAuthorizer((action,table,column,db,trigger)=>{
    if(trigger||db&&db!=='main'){denied=true;return S.SQLITE_DENY;}
    if([S.SQLITE_INSERT,S.SQLITE_UPDATE,S.SQLITE_DELETE].includes(action)){const ok=writes.has(table)&&(table!=='audit_events'||action===S.SQLITE_INSERT);if(!ok)denied=true;return ok?S.SQLITE_OK:S.SQLITE_DENY;}
    if(action===S.SQLITE_READ&&table==='integration_secrets'||action===S.SQLITE_FUNCTION&&/^(?:load_extension|readfile|writefile)$/i.test(column??'')){denied=true;return S.SQLITE_DENY;}
    if(allowed.has(action))return S.SQLITE_OK;denied=true;return S.SQLITE_DENY;
  });
  try{await operation();if(denied)fail('native_write_scope_violation');}catch(e){if(denied)fail('native_write_scope_violation');throw e;}finally{database.db.setAuthorizer(null);}
  return check(before,read(database,before),expectation);
}
