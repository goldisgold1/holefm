/** Durable one-request date bridge. The caller supplies a fixed trusted Python
 * callback, never a public date/owner/status or credential. Default disabled. */
import {closed,fail,HEX,ID,canonical,sha,requireScope,packet,text} from '../task_bridge_candidate/self/common.mjs';
import {nativeSavepoints} from '../task_bridge_candidate/self/domain.mjs';
import {taskOnlyWrite,reciprocalChanges} from './write_guard.mjs';
const PREP='hole_mcp_linked_date_prepare_v1:',DONE='hole_mcp_linked_date_complete_v1:';
const REQUEST=['self_task_id','expected_revision','request_id','reason','expected_source_revision','expected_marketing_revision'];
const WIRE=['schema','source_committed','replayed','request_id','source_task_id','scheduled_date','current_scheduled_date','source_still_matches','marketing_plan_revision','owner_changed','completion_changed','calendar_action_performed','linked_baseline_committed'];
const binding=i=>({tenant:i.tenant,subject:i.subject,user_id:i.user_id,account_id:i.account_id,client_id:i.client_id,grant_id:i.grant_id});
const requestArgs=a=>Object.fromEntries(['self_task_id','expected_revision','request_id','reason'].map(k=>[k,a[k]]));
const preparationDigest=p=>sha(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='integrity_digest')));
const key=(prefix,i,a)=>prefix+sha([i.subject,i.account_id,i.client_id,i.grant_id,a.request_id]);
function immutable(d,k,value){if(d.getSetting(k)!==undefined)fail('request_conflict');d.setSetting(k,canonical(value));}
function read(d,k){const value=d.getSetting(k);if(!value)return null;if(Buffer.byteLength(value)>190000)fail('native_receipt_invalid');try{return JSON.parse(value);}catch{fail('native_receipt_invalid');}}
function selected(h,st){const v=st.s.wrapper.values;if(v.holefmPlanCalendarPolicy!=='war_map_only'||v.parentCompanyId)fail('war_map_date_sync_required');
  if(['Done','Cancelled','Canceled'].includes(v.status))fail('task_closed');
  for(const name of ['deadline','holefmPlanDate'])if(v[name]!==undefined&&v[name]!==null&&(typeof v[name]!=='string'||!h.domain.validPlanningDate(v[name])))fail('invalid_planned_date');
  if(!st.companyCurrent)fail('company_projection_stale');return v.deadline??null;}
function validateResult(r,prep,date){closed(r,WIRE.concat(['source_revision']),WIRE);
  if(r.schema!=='marketing-linked-date-receipt.v1'||r.source_committed!==true||typeof r.replayed!=='boolean'||r.request_id!==prep.request.request_id||r.source_task_id!==prep.packet.task_id||
    r.scheduled_date!==date||typeof r.source_still_matches!=='boolean'||!HEX.test(r.marketing_plan_revision??'')||r.owner_changed!==false||r.completion_changed!==false||
    r.calendar_action_performed!==false||r.linked_baseline_committed!==false||r.source_still_matches!==(r.current_scheduled_date===date)||r.source_revision!==undefined&&!HEX.test(r.source_revision))
    fail('source_receipt_invalid','The exact native source receipt is required',503);
  if(r.current_scheduled_date!==null&&(typeof r.current_scheduled_date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(r.current_scheduled_date)))fail('source_receipt_invalid');return r;
}
function scopes(i,scope){for(const s of ['marketing.read','marketing.tasks.write','self.read','self.tasks.write'])requireScope(i,s);
  if(scope==='company'){requireScope(i,'self.company.read');requireScope(i,'self.company.tasks.write');}}

export async function syncDate(bridge,request,p,a,sourceCommit){
  closed(a,REQUEST);if(!ID.test(a.self_task_id??'')||!ID.test(a.request_id??'')||!HEX.test(a.expected_revision??'')||!HEX.test(a.expected_source_revision??'')||!HEX.test(a.expected_marketing_revision??''))fail('invalid_arguments');text(a.reason,500);
  if(!bridge.syncEnabled||typeof sourceCommit!=='function')fail('date_sync_activation_required','The reviewed fixed date callback is not activated',403);
  const i=await bridge.authority(request);scopes(i,'personal');packet(p,i);
  const h=await bridge.access.open(i,{readOnly:false}),digest=sha({action:'sync_date',request:a});let prepared=null,sourceResult=null,callbackStarted=false,baselineCommitted=false;
  const registryBegin=bridge.registryWritable?'BEGIN IMMEDIATE':'BEGIN';
  try{
    h.store.db.exec(registryBegin);h.database.db.exec('BEGIN IMMEDIATE');await bridge.fresh(request,i);h.recheck();
    prepared=read(h.database,key(PREP,i,a));
    if(prepared&&(prepared.request_digest!==digest||canonical(prepared.binding)!==canonical(binding(i))))fail('request_conflict','The exact original prepared request is required',409);
    if(prepared){
      if(prepared.schema!=='self-linked-date-preparation.v1'||prepared.integrity_digest!==preparationDigest(prepared)||canonical(prepared.request)!==canonical(a)||
        prepared.context?.schema!=='self-linked-sharing-context.v1'||prepared.context.revision!==a.expected_revision||prepared.context.task?.self_task_id!==a.self_task_id||
        prepared.packet?.source_revision!==a.expected_source_revision||prepared.context.source?.holefmRef!==prepared.packet?.holefmRef||prepared.context.task?.holefmRef!==prepared.packet?.holefmRef)
        fail('native_receipt_invalid','The saved date preparation changed',409);
      packet(prepared.packet,i);
    }
    const completed=read(h.database,key(DONE,i,a));
    if(completed){
      if(!prepared||completed.request_digest!==digest)fail('native_receipt_invalid');
      const current=h.database.get('workspaceRecords','db_tasks:'+a.self_task_id);
      if(!current||current.archived===true||current.values?.archived===true||current.values?.holefmRef!==prepared.packet.holefmRef)fail('prepared_task_changed');scopes(i,current.values.companyScope==='company'?'company':'personal');
      if(current.values.companyScope==='company'&&(!bridge.companyEnabled||!bridge.registryWritable))fail('company_activation_required');
      if(completed.integrity_digest!==preparationDigest(completed))fail('native_receipt_invalid');
      await bridge.fresh(request,i);h.recheck();h.database.db.exec('ROLLBACK');const published=bridge.publish(h,completed);h.store.db.exec('COMMIT');
      return {...completed.result,...published,replayed:true,historical_receipt:true,source_still_matches:null,current_source_not_rechecked:true};
    }
    if(!prepared){
      await bridge.checkedSource(i,p);if(p.source_revision!==a.expected_source_revision)fail('source_revision_conflict');
      const st=bridge.state(h,i,p,a.self_task_id);scopes(i,st.s.wrapper.values.companyScope==='company'?'company':'personal');
      if(st.s.wrapper.values.companyScope==='company'&&(!bridge.companyEnabled||!bridge.registryWritable))fail('company_activation_required');
      if(st.revision!==a.expected_revision)fail('revision_conflict');selected(h,st);
      prepared={schema:'self-linked-date-preparation.v1',binding:binding(i),request_digest:digest,request:structuredClone(a),packet:structuredClone(p),context:bridge.dateContext(p,st)};
      prepared.integrity_digest=preparationDigest(prepared);
      if(Buffer.byteLength(canonical(prepared))>100000)fail('native_size_bound');
      h.database.audit('hole_mcp_linked_date_prepare_v1',{...binding(i),task_id:a.self_task_id,request_id:a.request_id,request_digest:digest,source_revision:p.source_revision});
      immutable(h.database,key(PREP,i,a),prepared);await bridge.fresh(request,i);h.recheck();
      // Crash-safe preparation exists before any source callback. No task,
      // Calendar, source, event or schema mutation occurs in this phase.
      h.database.db.exec('COMMIT');h.database.db.exec('BEGIN IMMEDIATE');
    }
    const st=bridge.state(h,i,prepared.packet,a.self_task_id);scopes(i,st.s.wrapper.values.companyScope==='company'?'company':'personal');
    if(st.s.wrapper.values.companyScope==='company'&&(!bridge.companyEnabled||!bridge.registryWritable))fail('company_activation_required');
    if(st.revision!==prepared.context.revision)fail('prepared_task_changed','The native task/member/ref changed after date preparation',409);
    const date=selected(h,st);if(date!==prepared.context.task.deadline)fail('prepared_task_changed');
    await bridge.fresh(request,i);h.recheck();callbackStarted=true;
    sourceResult=validateResult(await sourceCommit({context:structuredClone(prepared.context),request:requestArgs(prepared.request),
      expected_source_revision:prepared.request.expected_source_revision,expected_marketing_revision:prepared.request.expected_marketing_revision}),prepared,date);
    await bridge.fresh(request,i);h.recheck();if(bridge.state(h,i,prepared.packet,a.self_task_id).revision!==st.revision)fail('prepared_task_changed');
    const before=st.s.wrapper.values,nativeBefore=h.database.companyEventCursors();let evidence=null;
    if(sourceResult.source_still_matches){
      const wanted={...before,holefmPlanDate:date};
      evidence=await taskOnlyWrite(h.database,{task_id:a.self_task_id,expected_task:wanted,reciprocals:reciprocalChanges(h.database,before,wanted)},()=>nativeSavepoints(h.database,()=>h.database.saveWorkspaceRecord('db_tasks',wanted)));
    }
    const events=h.database.companyEventsAfter(nativeBefore).filter(e=>e.databaseId==='db_tasks'&&e.recordId===a.self_task_id);
    if(events.length>1)fail('native_event_contract_changed');
    const result={schema:'self-linked-date-sync-result.v1',request_id:a.request_id,source_committed:true,linked_baseline_committed:sourceResult.source_still_matches,
      source_still_matches:sourceResult.source_still_matches,current_source_not_rechecked:false,marketing_plan_revision:sourceResult.marketing_plan_revision,
      task_id:a.self_task_id,holefmRef:prepared.packet.holefmRef,scheduled_date:date,current_scheduled_date:sourceResult.current_scheduled_date,
      company_publication:before.companyScope==='company'?'pending':'not_applicable',owner_changed:false,completion_changed:false,calendar_action_performed:false,
      code:sourceResult.source_still_matches?null:'source_date_changed_after_receipt',replayed:false,historical_receipt:false};
    h.database.audit('hole_mcp_linked_date_complete_v1',{...binding(i),task_id:a.self_task_id,request_id:a.request_id,request_digest:digest,source_receipt_digest:sha(sourceResult),evidence_digest:evidence?sha(evidence):null,
      source_committed:true,linked_baseline_committed:result.linked_baseline_committed});
    const saved={schema:'self-linked-date-completion.v1',request_digest:digest,source_receipt:sourceResult,result,events,org_id:before.companyScope==='company'?st.m.org.id:null};
    saved.integrity_digest=preparationDigest(saved);
    immutable(h.database,key(DONE,i,a),saved);await bridge.fresh(request,i);h.recheck();if(h.members().revision!==st.m.revision)fail('company_membership_changed');
    h.database.db.exec('COMMIT');baselineCommitted=result.linked_baseline_committed;const published=bridge.publish(h,saved);h.store.db.exec('COMMIT');return {...result,...published};
  }catch(e){
    if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');
    if(callbackStarted)return {schema:'self-linked-date-sync-result.v1',request_id:a.request_id,source_committed:sourceResult?.source_committed===true?true:null,
      linked_baseline_committed:baselineCommitted,company_publication:'pending',prepared:true,retry_same_request:true,owner_changed:false,completion_changed:false,calendar_action_performed:false,
      code:typeof e?.code==='string'?e.code:'source_outcome_uncertain',replayed:false};
    throw e;
  }finally{h.close();}
}
