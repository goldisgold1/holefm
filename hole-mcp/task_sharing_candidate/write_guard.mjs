/** Task-only rollback guard around unchanged native domain methods.
 * SQLite authorizer denies every other write table, including reward ledgers.
 * Bounded row deltas then verify exact task/reciprocal changes and native logs.
 * No temp schema, triggers, migration, secret reader or app constructor. */
import {constants as S} from 'node:sqlite';import {createHash} from 'node:crypto';
import {canonical,fail,sha} from '../task_bridge_candidate/self/common.mjs';

const TABLES=['workspace_records','tasks','revisions','audit_events','recurrence_rules','reminders','company_sync_events','company_sync_heads'];
const JSON_TABLES=new Set(TABLES.filter(t=>!t.startsWith('company_')));
const LIMIT=3000,BYTES=4_000_000;
const key=(t,r)=>t==='company_sync_heads'?`${r.database_id}:${r.record_id}`:r.id;
const plain=v=>JSON.parse(JSON.stringify(v));
const eq=(a,b)=>canonical(a)===canonical(b);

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
function read(database,since){
  const state={__append:{}};let total=0;
  for(const table of TABLES){
    if(APPEND.has(table)){const x=readAppend(database,table,since,state);total+=x.size;if(total>BYTES)fail('native_size_bound','Task-only change evidence exceeds its reviewed byte bound',409);state[table]=x.map;continue;}
    const count=Number(database.db.prepare(`SELECT COUNT(*) n FROM ${table}`).get().n);
    if(count>LIMIT)fail('native_size_bound','Task-only change evidence exceeds its reviewed row bound',409);
    const column=JSON_TABLES.has(table)?'data_json':table==='company_sync_events'?'payload_json':null;
    if(column){const size=Number(database.db.prepare(`SELECT COALESCE(SUM(length(${column})),0) n FROM ${table}`).get().n);total+=size;if(total>BYTES)fail('native_size_bound','Task-only change evidence exceeds its reviewed byte bound',409);}
    const rows=database.db.prepare(`SELECT * FROM ${table} LIMIT ${LIMIT+1}`).all();
    state[table]=new Map(rows.map(r=>[key(table,r),plain(r)]));
  }
  return state;
}
const json=r=>r?JSON.parse(r.data_json):null;
const changed=(a,b)=>[...new Set([...a.keys(),...b.keys()])].filter(k=>!eq(a.get(k)??null,b.get(k)??null));
const metadata=v=>{const x={...v};delete x.createdAt;delete x.updatedAt;return x;};
function check(before,after,{task_id,expected_task,reciprocals,event_kind='record'}){
  const wanted=new Map([[`db_tasks:${task_id}`,plain(expected_task)],...reciprocals]);
  for(const id of changed(before.workspace_records,after.workspace_records)){
    const a=json(before.workspace_records.get(id)),b=json(after.workspace_records.get(id)),expected=wanted.get(id);
    if(!a||!b||!expected||!eq(b.values,expected)||b.archived!==a.archived||!eq(metadata({...a,values:b.values}),metadata(b)))
      fail('native_write_scope_violation','Native sharing attempted an unreviewed workspace change',409);
  }
  const task=json(after.workspace_records.get(`db_tasks:${task_id}`));
  if(!task||!eq(task.values,plain(expected_task)))fail('native_write_scope_violation','The saved native task does not match the approved operation',409);
  for(const id of changed(before.tasks,after.tasks)){
    const a=json(before.tasks.get(id)),b=json(after.tasks.get(id));
    if(id!==task_id||!a||!b||!eq(metadata(b),metadata(plain({...a,...expected_task}))))fail('native_write_scope_violation','Native sharing changed another task mirror',409);
  }
  for(const table of ['recurrence_rules','reminders'])if(changed(before[table],after[table]).length)
    fail('native_write_scope_violation','Existing recurrence and reminder metadata must remain unchanged',409);
  for(const id of changed(before.revisions,after.revisions)){
    const a=before.revisions.get(id),b=json(after.revisions.get(id));
    if(a||!b||b.entityType!=='workspaceRecord'||b.entityId!==`db_tasks:${task_id}`||!eq(b.after,plain(expected_task)))
      fail('native_write_scope_violation','Task sharing may only append its exact native revision; retention requires native review',409);
  }
  const allowedAudit=new Set([`workspaceRecords:db_tasks:${task_id}`,`tasks:${task_id}`,...[...reciprocals.keys()].map(k=>'workspaceRecords:'+k)]);
  for(const id of changed(before.audit_events,after.audit_events)){
    const a=before.audit_events.get(id),b=json(after.audit_events.get(id));
    if(a||!b||b.type!=='entity_upsert'||!allowedAudit.has(`${b.detail?.entity}:${b.detail?.id}`))
      fail('native_write_scope_violation','Native sharing may only append task or previewed relation audit rows',409);
  }
  const eventIds=changed(before.company_sync_events,after.company_sync_events);
  if(eventIds.length>1)fail('native_write_scope_violation','A task operation may emit at most one native Company event',409);
  for(const id of eventIds){const row=after.company_sync_events.get(id),e=row?JSON.parse(row.payload_json):null;
    if(before.company_sync_events.has(id)||!e||e.kind!==event_kind||e.databaseId!=='db_tasks'||e.recordId!==task_id||!eq(e.record,plain(expected_task)))
      fail('native_write_scope_violation','A Company event is outside the exact task operation',409);
  }
  const heads=changed(before.company_sync_heads,after.company_sync_heads);
  if(heads.some(k=>k!==`db_tasks:${task_id}`)||heads.length!==eventIds.length||heads.length&&after.company_sync_heads.get(heads[0]).event_id!==eventIds[0])
    fail('native_write_scope_violation','Only the exact native task event head may advance',409);
  return {schema:'native-task-write-evidence.v1',task_id,event_ids:eventIds,changed_workspace_ids:changed(before.workspace_records,after.workspace_records),
    before_digest:sha(Object.fromEntries(TABLES.map(t=>[t,[...before[t]]]))),after_digest:sha(Object.fromEntries(TABLES.map(t=>[t,[...after[t]]])))};
}

export async function taskOnlyWrite(database,expectation,operation){
  if(typeof database.db.setAuthorizer!=='function')fail('native_write_guard_unavailable','SQLite authorizer support is required',503);
  const before=read(database),writes=new Set(TABLES),allowed=new Set([S.SQLITE_SELECT,S.SQLITE_READ,S.SQLITE_FUNCTION,S.SQLITE_TRANSACTION,S.SQLITE_SAVEPOINT,S.SQLITE_RECURSIVE]);
  let denied=false;
  database.db.setAuthorizer((action,table,column,db,trigger)=>{
    if(trigger||db&&db!=='main'){denied=true;return S.SQLITE_DENY;}
    if([S.SQLITE_INSERT,S.SQLITE_UPDATE,S.SQLITE_DELETE].includes(action)){
      const ok=writes.has(table)&&(!(table==='audit_events'||table==='company_sync_events')||action===S.SQLITE_INSERT);
      if(!ok)denied=true;return ok?S.SQLITE_OK:S.SQLITE_DENY;
    }
    if(action===S.SQLITE_READ&&['integration_secrets'].includes(table)||action===S.SQLITE_FUNCTION&&/^(?:load_extension|readfile|writefile)$/i.test(column??'')){
      denied=true;return S.SQLITE_DENY;
    }
    if(allowed.has(action))return S.SQLITE_OK;denied=true;return S.SQLITE_DENY;
  });
  try{await operation();if(denied)fail('native_write_scope_violation','Native task operation requested an unrelated write',409);}
  catch(e){if(denied)fail('native_write_scope_violation','Native task operation requested an unrelated write',409);throw e;}
  finally{database.db.setAuthorizer(null);}
  return check(before,read(database,before),expectation);
}

/** The expected reciprocal detach is derived from native schema + actual
 * shareableRecord output. It never opens a relation target's private DB. */
export function reciprocalChanges(database,before,after){
  const schema=database.get('workspaceDatabases','db_tasks'),out=new Map();
  for(const p of schema?.properties??[]){
    if(p.type!=='relation'||!p.relationDatabaseId||p.config?.reciprocal!==true)continue;
    const ids=v=>Array.isArray(v)?v:v?[v]:[];
    const oldIds=new Set(ids(before[p.id])),newIds=new Set(ids(after[p.id]));
    for(const id of new Set([...oldIds,...newIds])){
      if(typeof id!=='string')fail('native_relation_invalid','A saved task relation is invalid',409);
      const w=database.get('workspaceRecords',`${p.relationDatabaseId}:${id}`);if(!w)continue;
      const relation=p.config.reciprocalPropertyId??'db_tasks_relation',v=w.values??{},current=new Set(ids(v[relation]));
      if(newIds.has(id))current.add(before.id);else current.delete(before.id);
      out.set(`${p.relationDatabaseId}:${id}`,plain({...v,[relation]:[...current]}));
    }
  }
  return out;
}
