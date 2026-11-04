/** Restrict publication to the retained native task event INSERT only.
 * Real SQLite authorizer + exact bound prepared statement, no SQL tool/API.
 * Native task mutation/audit/receipt transaction remains in frozen sharing.mjs.
 */
import {constants as S} from 'node:sqlite';
import {canonical,fail,ID} from '../task_bridge_candidate/self/common.mjs';

const INSERT='INSERT OR IGNORE INTO org_events(org_id,stream,event_id,origin_device_id,sequence,payload_json,received_at) VALUES (?,?,?,?,?,?,?)';
const normal=sql=>String(sql).replace(/\s+/g,' ').trim();
export function hubTaskOnlyWrite(store,orgId,events,operation){
  const connection=store.db;
  if(typeof connection.setAuthorizer!=='function'||typeof operation!=='function'||!ID.test(orgId??'')||!Array.isArray(events)||events.length>1)
    fail('company_hub_guard_unavailable','A bounded native hub guard is required',503);
  if(events.some(e=>e?.databaseId!=='db_tasks'||e.kind!=='record'||e.recordId!==e.record?.id||e.record?.companyScope!=='company'||!ID.test(e.id??'')||!ID.test(e.originDeviceId??'')||!Number.isSafeInteger(e.sequence)||e.sequence<1))
    fail('company_hub_scope_violation','Only the exact native task event may publish',409);
  let denied=false,called=0,denial='sqlite_action';
  const allowed=new Set([S.SQLITE_SELECT,S.SQLITE_READ,S.SQLITE_FUNCTION,S.SQLITE_TRANSACTION,S.SQLITE_SAVEPOINT,S.SQLITE_RECURSIVE]);
  connection.setAuthorizer((action,table,column,db,trigger)=>{
    if(trigger||db&&db!=='main'){denied=true;return S.SQLITE_DENY;}
    if([S.SQLITE_INSERT,S.SQLITE_UPDATE,S.SQLITE_DELETE].includes(action)){
      const ok=action===S.SQLITE_INSERT&&table==='org_events';if(!ok)denied=true;return ok?S.SQLITE_OK:S.SQLITE_DENY;
    }
    // The fixed INSERT's native foreign key checks organizations.id. The
    // statement proxy still disallows a SELECT or any other prepared SQL.
    if(action===S.SQLITE_READ&&table!=='org_events'&&!(table==='organizations'&&column==='id')||action===S.SQLITE_FUNCTION&&/^(?:load_extension|readfile|writefile)$/i.test(column??'')){
      denied=true;return S.SQLITE_DENY;
    }
    if(allowed.has(action))return S.SQLITE_OK;denied=true;return S.SQLITE_DENY;
  });
  store.db=new Proxy(connection,{get(target,key){
    if(key==='prepare')return sql=>{
      if(normal(sql)!==INSERT){denied=true;denial='statement_shape';fail('company_hub_scope_violation','Unexpected native hub statement',409);}
      const statement=target.prepare(sql);
      return new Proxy(statement,{get(stmt,method){
        if(method==='run')return (...values)=>{
          const event=events[called++];
          if(!event||values.length!==7||values[0]!==orgId||values[1]!=='company'||values[2]!==event.id||values[3]!==event.originDeviceId||values[4]!==event.sequence||values[5]!==JSON.stringify(event)||typeof values[6]!=='string'||!Number.isFinite(Date.parse(values[6]))){
            denied=true;denial='event_binding';fail('company_hub_scope_violation','Native hub event binding changed',409);
          }
          return stmt.run(...values);
        };
        denied=true;denial='statement_method';fail('company_hub_scope_violation','Only the bound native event insert is permitted',409);
      }});
    };
    if(key==='exec')return sql=>{
      if(!/^(?:SAVEPOINT linked_task_publish|RELEASE SAVEPOINT linked_task_publish|ROLLBACK TO SAVEPOINT linked_task_publish)$/.test(String(sql).trim())){
        denied=true;denial='transaction_shape';fail('company_hub_scope_violation','Unexpected native hub transaction statement',409);
      }
      return target.exec(sql);
    };
    if(key==='isTransaction')return Reflect.get(target,key,target);
    denied=true;denial='connection_method';fail('company_hub_scope_violation','Unexpected native hub connection access',409);
  }});
  try{
    const result=operation();
    if(result&&typeof result.then==='function')fail('company_hub_scope_violation','Native event publication must remain synchronous',409);
    if(denied||called!==events.length)fail('company_hub_scope_violation','Native hub event insertion changed',409);
    return result;
  }catch(error){if(denied)fail('company_hub_scope_violation','Native hub rejected '+denial,409);throw error;}
  finally{store.db=connection;connection.setAuthorizer(null);}
}


/** v88 (owner 2026-10-19): one Company item's publication. Same authorizer + bound statement as the task guard; the
 * caller supplies the closed event check (that item's record/unshare event, a shared metric's observations, and the
 * native relation clean-up of already-shared items on unshare). At most 600 events. */
export function hubItemWrite(store,orgId,events,check,operation){
  const connection=store.db;
  if(typeof connection.setAuthorizer!=='function'||typeof operation!=='function'||typeof check!=='function'||!ID.test(orgId??'')||!Array.isArray(events)||!events.length||events.length>600)
    fail('company_hub_guard_unavailable','A bounded native hub guard is required',503);
  if(events.some(e=>!ID.test(e?.id??'')||!ID.test(e.originDeviceId??'')||!Number.isSafeInteger(e.sequence)||e.sequence<1||!check(e)))
    fail('company_hub_scope_violation','Only the exact Company item events may publish',409);
  let denied=false,called=0,denial='sqlite_action';
  const allowed=new Set([S.SQLITE_SELECT,S.SQLITE_READ,S.SQLITE_FUNCTION,S.SQLITE_TRANSACTION,S.SQLITE_SAVEPOINT,S.SQLITE_RECURSIVE]);
  connection.setAuthorizer((action,table,column,db,trigger)=>{
    if(trigger||db&&db!=='main'){denied=true;return S.SQLITE_DENY;}
    if([S.SQLITE_INSERT,S.SQLITE_UPDATE,S.SQLITE_DELETE].includes(action)){const ok=action===S.SQLITE_INSERT&&table==='org_events';if(!ok)denied=true;return ok?S.SQLITE_OK:S.SQLITE_DENY;}
    if(action===S.SQLITE_READ&&table!=='org_events'&&!(table==='organizations'&&column==='id')||action===S.SQLITE_FUNCTION&&/^(?:load_extension|readfile|writefile)$/i.test(column??'')){denied=true;return S.SQLITE_DENY;}
    if(allowed.has(action))return S.SQLITE_OK;denied=true;return S.SQLITE_DENY;
  });
  store.db=new Proxy(connection,{get(target,key){
    if(key==='prepare')return sql=>{
      if(normal(sql)!==INSERT){denied=true;denial='statement_shape';fail('company_hub_scope_violation','Unexpected native hub statement',409);}
      const statement=target.prepare(sql);
      return new Proxy(statement,{get(stmt,method){
        if(method==='run')return (...values)=>{
          const event=events[called++];
          if(!event||values.length!==7||values[0]!==orgId||values[1]!=='company'||values[2]!==event.id||values[3]!==event.originDeviceId||values[4]!==event.sequence||values[5]!==JSON.stringify(event)||typeof values[6]!=='string'||!Number.isFinite(Date.parse(values[6]))){
            denied=true;denial='event_binding';fail('company_hub_scope_violation','Native hub event binding changed',409);}
          return stmt.run(...values);
        };
        denied=true;denial='statement_method';fail('company_hub_scope_violation','Only the bound native event insert is permitted',409);
      }});
    };
    if(key==='exec')return sql=>{
      if(!/^(?:SAVEPOINT linked_task_publish|RELEASE SAVEPOINT linked_task_publish|ROLLBACK TO SAVEPOINT linked_task_publish)$/.test(String(sql).trim())){
        denied=true;denial='transaction_shape';fail('company_hub_scope_violation','Unexpected native hub transaction statement',409);}
      return target.exec(sql);
    };
    if(key==='isTransaction')return Reflect.get(target,key,target);
    denied=true;denial='connection_method';fail('company_hub_scope_violation','Unexpected native hub connection access',409);
  }});
  try{
    const result=operation();
    if(result&&typeof result.then==='function')fail('company_hub_scope_violation','Native event publication must remain synchronous',409);
    if(denied||called!==events.length)fail('company_hub_scope_violation','Native hub event insertion changed',409);
    return result;
  }catch(error){if(denied)fail('company_hub_scope_violation','Native hub rejected '+denial,409);throw error;}
  finally{store.db=connection;connection.setAuthorizer(null);}
}
