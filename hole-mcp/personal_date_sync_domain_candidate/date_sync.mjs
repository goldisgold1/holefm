/** Durable personal-only preparation -> source CAS -> native baseline receipt. */
import {closed,fail,HEX,ID,canonical,sha,requireScope,packet,text} from '../task_bridge_candidate/self/common.mjs';
import {nativeSavepoints} from '../task_bridge_candidate/self/domain.mjs';
import {personalTask} from './personal.mjs';
import {taskOnlyWrite} from './write_guard.mjs';
const PREP='hole_mcp_personal_date_prepare_v1:',DONE='hole_mcp_personal_date_complete_v1:';
const REQUEST=['self_task_id','expected_revision','expected_source_revision','expected_marketing_revision','request_id','reason','adopt_war_map_only'];
const WIRE=['schema','source_committed','replayed','request_id','source_task_id','scheduled_date','current_scheduled_date','source_still_matches','marketing_plan_revision','owner_changed','completion_changed','calendar_action_performed','linked_baseline_committed'];
const binding=i=>({tenant:i.tenant,subject:i.subject,user_id:i.user_id,account_id:i.account_id,client_id:i.client_id,grant_id:i.grant_id});
const requestArgs=a=>Object.fromEntries(['self_task_id','expected_revision','request_id','reason','adopt_war_map_only'].map(k=>[k,a[k]]));
const integrity=p=>sha(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='integrity_digest')));
const key=(prefix,i,a)=>prefix+sha([i.subject,i.account_id,i.client_id,i.grant_id,a.request_id]);
function immutable(d,k,v){if(d.getSetting(k)!==undefined)fail('request_conflict');d.setSetting(k,canonical(v));}
function read(d,k){const raw=d.getSetting(k);if(raw===undefined)return null;if(typeof raw!=='string'||!raw||Buffer.byteLength(raw)>190000)fail('native_receipt_invalid');try{return JSON.parse(raw);}catch{fail('native_receipt_invalid');}}
function selected(st,a){const p=st.policy;if(!(p.eligible||a.adopt_war_map_only&&p.legacy_adoption_eligible))fail('war_map_date_sync_required','Existing War Map policy or explicit safe legacy adoption is required',409);return st.wrapper.values.deadline??null;}
function validResult(r,prep,date){closed(r,WIRE.concat(['source_revision']),WIRE);
  if(r.schema!=='marketing-linked-date-receipt.v1'||r.source_committed!==true||typeof r.replayed!=='boolean'||r.request_id!==prep.request.request_id||r.source_task_id!==prep.packet.task_id||
    r.scheduled_date!==date||typeof r.source_still_matches!=='boolean'||!HEX.test(r.marketing_plan_revision??'')||r.owner_changed!==false||r.completion_changed!==false||
    r.calendar_action_performed!==false||r.linked_baseline_committed!==false||r.source_still_matches!==(r.current_scheduled_date===date)||r.source_revision!==undefined&&!HEX.test(r.source_revision))fail('source_receipt_invalid','Exact native source receipt required',503);
  if(r.current_scheduled_date!==null&&(typeof r.current_scheduled_date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(r.current_scheduled_date)))fail('source_receipt_invalid');return r;}
function scopes(i){for(const s of ['marketing.read','marketing.tasks.write','self.read','self.tasks.write'])requireScope(i,s);}
export async function syncDate(bridge,request,p,raw,sourceCommit){
  closed(raw,REQUEST,REQUEST.filter(k=>k!=='adopt_war_map_only'));const a={...raw,adopt_war_map_only:raw.adopt_war_map_only??false};
  if(!ID.test(a.self_task_id??'')||!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/.test(a.request_id??'')||!HEX.test(a.expected_revision??'')||!HEX.test(a.expected_source_revision??'')||!HEX.test(a.expected_marketing_revision??'')||typeof a.adopt_war_map_only!=='boolean')fail('invalid_arguments');text(a.reason,500);
  if(!bridge.syncEnabled||typeof sourceCommit!=='function')fail('date_sync_activation_required','Reviewed fixed source callback is inactive',403);
  const i=await bridge.authority(request);scopes(i);packet(p,i);const h=await bridge.access.open(i,{readOnly:false}),digest=sha({action:'personal_sync_date',request:a});
  let prepared=null,sourceResult=null,callbackStarted=false,baselineCommitted=false;
  try{
    h.store.db.exec('BEGIN');h.database.db.exec('BEGIN IMMEDIATE');await bridge.fresh(request,i);h.recheck();
    prepared=read(h.database,key(PREP,i,a));
    if(prepared&&(prepared.request_digest!==digest||canonical(prepared.binding)!==canonical(binding(i))))fail('request_conflict','Exact original sync request is required',409);
    if(prepared){
      if(prepared.schema!=='self-personal-date-preparation.v1'||prepared.integrity_digest!==integrity(prepared)||canonical(prepared.request)!==canonical(a)||
        prepared.context?.schema!=='self-personal-linked-date-context.v1'||prepared.context.revision!==a.expected_revision||prepared.context.task?.self_task_id!==a.self_task_id||
        prepared.packet?.source_revision!==a.expected_source_revision||prepared.context.source?.holefmRef!==prepared.packet?.holefmRef||prepared.context.task?.holefmRef!==prepared.packet?.holefmRef)
        fail('native_receipt_invalid','Saved personal date preparation changed',409);packet(prepared.packet,i);
    }
    const completed=read(h.database,key(DONE,i,a));
    if(completed){
      if(!prepared||completed.schema!=='self-personal-date-completion.v1'||completed.request_digest!==digest||completed.integrity_digest!==integrity(completed))fail('native_receipt_invalid');
      const v=personalTask(h.database.get('workspaceRecords','db_tasks:'+a.self_task_id));if(v.holefmRef!==prepared.packet.holefmRef)fail('prepared_task_changed');
      await bridge.fresh(request,i);h.recheck();h.database.db.exec('ROLLBACK');h.store.db.exec('ROLLBACK');
      return {...completed.result,replayed:true,historical_receipt:true,source_still_matches:null,current_source_not_rechecked:true};
    }
    if(!prepared){
      await bridge.checkedSource(i,p);if(p.source_revision!==a.expected_source_revision)fail('source_revision_conflict');
      const st=bridge.state(h,i,p,a.self_task_id);if(st.revision!==a.expected_revision)fail('revision_conflict');selected(st,a);
      prepared={schema:'self-personal-date-preparation.v1',binding:binding(i),request_digest:digest,request:structuredClone(a),packet:structuredClone(p),context:bridge.dateContext(p,st)};
      prepared.integrity_digest=integrity(prepared);if(Buffer.byteLength(canonical(prepared))>100000)fail('native_size_bound');
      h.database.audit('hole_mcp_personal_date_prepare_v1',{...binding(i),task_id:a.self_task_id,request_id:a.request_id,request_digest:digest,source_revision:p.source_revision,adopt_war_map_only:a.adopt_war_map_only});
      immutable(h.database,key(PREP,i,a),prepared);await bridge.fresh(request,i);h.recheck();h.database.db.exec('COMMIT');h.database.db.exec('BEGIN IMMEDIATE');
    }
    const st=bridge.state(h,i,prepared.packet,a.self_task_id);if(st.revision!==prepared.context.revision)fail('prepared_task_changed','Native task changed after preparation',409);
    const date=selected(st,a);if(date!==prepared.context.task.deadline)fail('prepared_task_changed');await bridge.fresh(request,i);h.recheck();callbackStarted=true;
    sourceResult=validResult(await sourceCommit({context:structuredClone(prepared.context),request:requestArgs(prepared.request),expected_source_revision:prepared.request.expected_source_revision,expected_marketing_revision:prepared.request.expected_marketing_revision}),prepared,date);
    await bridge.fresh(request,i);h.recheck();if(bridge.state(h,i,prepared.packet,a.self_task_id).revision!==st.revision)fail('prepared_task_changed');
    const before=st.wrapper.values;let evidence=null;
    if(sourceResult.source_still_matches){const wanted={...before,holefmPlanDate:date,...(a.adopt_war_map_only&&st.policy.legacy_adoption_eligible?{holefmPlanCalendarPolicy:'war_map_only'}:{})};
      evidence=await taskOnlyWrite(h.database,{task_id:a.self_task_id,expected_task:wanted,reciprocals:new Map()},()=>nativeSavepoints(h.database,()=>h.database.saveWorkspaceRecord('db_tasks',wanted)));}
    const result={schema:'self-personal-date-sync-result.v1',request_id:a.request_id,source_committed:true,linked_baseline_committed:sourceResult.source_still_matches,
      source_still_matches:sourceResult.source_still_matches,current_source_not_rechecked:false,marketing_plan_revision:sourceResult.marketing_plan_revision,
      task_id:a.self_task_id,holefmRef:prepared.packet.holefmRef,scheduled_date:date,current_scheduled_date:sourceResult.current_scheduled_date,
      legacy_policy_adopted:sourceResult.source_still_matches&&a.adopt_war_map_only&&st.policy.legacy_adoption_eligible,
      owner_changed:false,completion_changed:false,calendar_action_performed:false,code:sourceResult.source_still_matches?null:'source_date_changed_after_receipt',replayed:false,historical_receipt:false};
    h.database.audit('hole_mcp_personal_date_complete_v1',{...binding(i),task_id:a.self_task_id,request_id:a.request_id,request_digest:digest,source_receipt_digest:sha(sourceResult),evidence_digest:evidence?sha(evidence):null,source_committed:true,linked_baseline_committed:result.linked_baseline_committed});
    const saved={schema:'self-personal-date-completion.v1',request_digest:digest,source_receipt:sourceResult,result};saved.integrity_digest=integrity(saved);immutable(h.database,key(DONE,i,a),saved);
    await bridge.fresh(request,i);h.recheck();h.database.db.exec('COMMIT');baselineCommitted=result.linked_baseline_committed;h.store.db.exec('ROLLBACK');return result;
  }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');
    if(callbackStarted)return {schema:'self-personal-date-sync-result.v1',request_id:a.request_id,source_committed:sourceResult?.source_committed===true?true:null,linked_baseline_committed:baselineCommitted,
      prepared:true,retry_same_request:true,owner_changed:false,completion_changed:false,calendar_action_performed:false,code:typeof e?.code==='string'&&/^[a-z_]{1,80}$/.test(e.code)?e.code:'source_outcome_uncertain',replayed:false};throw e;
  }finally{h.close();}
}
