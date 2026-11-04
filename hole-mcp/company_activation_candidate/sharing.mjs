/** Inactive derivative; frozen same-ID native sharing remains unchanged. */
import {NativeTaskSharing} from '../task_sharing_candidate/sharing.mjs';
import {hubTaskOnlyWrite,hubItemWrite} from './hub_guard.mjs';
import {NativeSelfTaskBridge} from '../task_bridge_candidate/self/bridge.mjs';
import {nativeSavepoints} from '../task_bridge_candidate/self/domain.mjs';
import {canonical,closed,fail,HEX,ID,requireScope,sha,text} from '../task_bridge_candidate/self/common.mjs';
export class GuardedCompanySharing extends NativeTaskSharing{
  publish(handle,saved){
    const native=handle.store.appendSyncEvents;
    handle.store.appendSyncEvents=function(org,stream,events){
      if(org!==saved.org_id||stream!=='company')throw Object.assign(new Error('Native hub binding changed'),{code:'company_hub_scope_violation',status:409});
      return hubTaskOnlyWrite(this,org,events,()=>native.call(this,org,stream,events));
    };
    try{return super.publish(handle,saved);}finally{handle.store.appendSyncEvents=native;}
  }
}

// ---------- v88 (owner 2026-10-19): share goals, input goals, metrics and projects with the Company ----------
const ITEM_DBS=['db_goals','db_input_goals','db_metrics','db_projects'],UNSHARE_DBS=['db_goals','db_input_goals','db_metrics'];
const COMPANY_DBS=['db_goals','db_input_goals','db_metrics','db_projects','db_tasks','db_war_notes'];
const ITEM_RECEIPT='hole_mcp_company_item_share_v1:',ITEM_READ='self.company.read',ITEM_WRITE='self.company.tasks.write';
function itemArgs(a,write){
  closed(a,write?['database_id','record_id','expected_revision','request_id','reason']:['database_id','record_id']);
  if(!ITEM_DBS.includes(a.database_id)||!ID.test(a.record_id??''))fail('invalid_arguments','database_id is db_goals, db_input_goals, db_metrics or db_projects, with a record_id',400);
  if(write){if(!HEX.test(a.expected_revision??'')||!ID.test(a.request_id??''))fail('invalid_arguments','A current revision and bounded request ID are required',400);text(a.reason,500);}
  return a;
}
export class GuardedItemSharing extends NativeSelfTaskBridge{
  nativeCompany(h){const c=Object.create(h.domain.CompanyService.prototype);c.database=h.database;c.changed=()=>{};return c;}
  itemState(h,a){
    const w=h.database.get('workspaceRecords',a.database_id+':'+a.record_id);
    if(!w||w.recordId!==a.record_id||w.values?.id!==a.record_id)fail('not_found','Item not found in your Self workspace',404);
    if(w.archived===true||w.values.archived===true)fail('item_archived','Archived items stay archived',409);
    if(w.values.parentCompanyId)fail('company_mirror_unsupported','This is a Company copy; use the original item',409);
    const m=h.members(),v=w.values,c=this.nativeCompany(h);
    if(Buffer.byteLength(canonical(v))>65536)fail('native_size_bound','The item exceeds the reviewed sharing bound',409);
    const shared=c.shareableRecord(a.database_id,v),detach=[];
    for(const prop of h.database.get('workspaceDatabases',a.database_id)?.properties??[]){if(prop.type!=='relation')continue;
      const x=Array.isArray(v[prop.id])?v[prop.id]:v[prop.id]?[v[prop.id]]:[],y=Array.isArray(shared[prop.id])?shared[prop.id]:shared[prop.id]?[shared[prop.id]]:[];
      const removed=x.filter(id=>!y.includes(id));if(removed.length)detach.push({property_id:prop.id,database_id:prop.relationDatabaseId,record_ids:removed});}
    const observations=a.database_id==='db_metrics'?h.database.list('observations').filter(o=>o.metricId===a.record_id).length:0;
    const revision=sha({item:w,membership:m.revision});
    return {w,m,detach,observations,revision,company:v.companyScope==='company'};
  }
  itemResult(a,st){const v=st.w.values;return {schema:'self-company-item-sharing-context.v1',revision:st.revision,
    item:{database_id:a.database_id,record_id:a.record_id,title:v.title??v.name??null,status:v.status??null,company_scope:st.company?'company':'personal'},
    company:{organization_id:st.m.org.id,your_role:st.m.role,membership_revision:st.m.revision},
    sharing:{currently_shared:st.company,can_share:!st.company&&['owner','admin'].includes(st.m.role),can_unshare:st.company&&UNSHARE_DBS.includes(a.database_id)&&['owner','admin'].includes(st.m.role),
      visibility:'current_native_company_members',private_relations_detached:st.detach,metric_observations_published:a.database_id==='db_metrics'&&!st.company?st.observations:0},
    calendar_action_performed:false,server_time:new Date().toISOString()};}
  async itemContext(request,a){itemArgs(a,false);const i=await this.authority(request);requireScope(i,ITEM_READ);const h=await this.access.open(i,{readOnly:true});
    try{h.store.db.exec('BEGIN');h.database.db.exec('BEGIN');const r=this.itemResult(a,this.itemState(h,a));await this.fresh(request,i);h.recheck();return r;}
    finally{if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');h.close();}}
  eventCheck(h,a,kind){
    const target=new Set([a.record_id]);if(a.database_id==='db_metrics'){try{target.add(h.database.canonicalCompanyMetricId(a.record_id));}catch{}}
    return e=>kind==='share'
      ?(e.kind==='record'&&e.databaseId===a.database_id&&target.has(e.recordId)&&e.record?.companyScope==='company')||(a.database_id==='db_metrics'&&e.kind==='observation'&&e.databaseId==='observations')
      :(e.kind==='unshare'&&e.databaseId===a.database_id&&target.has(e.recordId))||(e.kind==='record'&&COMPANY_DBS.includes(e.databaseId)&&e.record?.companyScope==='company'&&!target.has(e.recordId));
  }
  publish(h,saved){
    if(!saved.item)return super.publish(h,saved);
    const native=h.store.appendSyncEvents,check=this.eventCheck(h,saved.item,saved.kind);
    h.store.appendSyncEvents=function(org,stream,events){
      if(org!==saved.org_id||stream!=='company')throw Object.assign(new Error('Native hub binding changed'),{code:'company_hub_scope_violation',status:409});
      return hubItemWrite(this,org,events,check,()=>native.call(this,org,stream,events));
    };
    try{return super.publish(h,saved);}finally{h.store.appendSyncEvents=native;}
  }
  async itemMutate(request,a,kind){itemArgs(a,true);
    const i=await this.authority(request);requireScope(i,ITEM_READ);requireScope(i,ITEM_WRITE);requireScope(i,'self.tasks.write');
    if(kind==='unshare'&&!UNSHARE_DBS.includes(a.database_id))fail('unshare_unsupported','Only a Goal, Input Goal or Metric can be moved back to My items',409);
    const h=await this.access.open(i,{readOnly:false}),digest=sha({kind,args:a});let committed=false;
    try{h.store.db.exec('BEGIN IMMEDIATE');h.database.db.exec('BEGIN IMMEDIATE');await this.fresh(request,i);h.recheck();
      const m=h.members();if(!['owner','admin'].includes(m.role))fail('company_manager_required','Company sharing needs a current native Company owner or admin');
      const key=ITEM_RECEIPT+sha([i.subject,i.account_id,i.client_id,i.grant_id,a.request_id]),raw=h.database.getSetting(key);
      if(raw){const prior=JSON.parse(raw);if(prior.request_digest!==digest)fail('request_conflict','Request ID was reused with a different sharing request',409);
        h.database.db.exec('ROLLBACK');const pub=this.publish(h,prior);h.store.db.exec('COMMIT');return {...prior.result,replayed:true,...pub};}
      const st=this.itemState(h,a);if(a.expected_revision!==st.revision)fail('revision_conflict','The item or Company membership changed; read self_company_item_sharing_context again',409);
      if(kind==='share'&&st.company)fail('already_shared','This item is already shared with the Company',409);
      if(kind==='unshare'&&!st.company)fail('not_shared','This item is not shared with the Company',409);
      const stamp=new Date(Date.now()-1).toISOString(),cal=canonical(h.database.db.prepare('SELECT count(*) n,max(updated_at) m FROM calendar_blocks').get());
      const before=h.database.companyEventCursors(),c=this.nativeCompany(h);
      // Detaching a private relation also clears the back-link on that personal item (only that relation field).
      const linked=new Map(st.detach.flatMap(d=>d.record_ids.map(id=>[d.database_id+':'+id,h.database.get('workspaceRecords',d.database_id+':'+id)?.values??null])));
      const backlinkOnly=id=>{if(!linked.has(id))return false;const [db]=id.split(':'),old=linked.get(id)??{},now=h.database.get('workspaceRecords',id)?.values??{};
        const rel=new Set((h.database.get('workspaceDatabases',db)?.properties??[]).filter(x=>x.type==='relation'&&x.relationDatabaseId===a.database_id).map(x=>x.id));
        const keys=[...new Set([...Object.keys(old),...Object.keys(now)])].filter(k=>canonical(old[k]??null)!==canonical(now[k]??null)&&!['updatedAt','updated_at'].includes(k));
        return now.companyScope!=='company'&&keys.every(k=>rel.has(k));};
      await nativeSavepoints(h.database,()=>kind==='share'?c.share(a.database_id,a.record_id):c.unshare(a.database_id,a.record_id));
      if(canonical(h.database.db.prepare('SELECT count(*) n,max(updated_at) m FROM calendar_blocks').get())!==cal)fail('calendar_action_blocked','The native save attempted a Calendar change; nothing was saved',409);
      const self=a.database_id+':'+a.record_id;
      const touched=h.database.db.prepare('SELECT id FROM workspace_records WHERE updated_at>=?').all(stamp).map(r=>r.id).filter(id=>id!==self&&!id.startsWith('db_rewards:'));
      const stray=touched.filter(id=>{if(backlinkOnly(id))return false;if(kind!=='unshare')return true;const [db]=id.split(':');const w=h.database.get('workspaceRecords',id);return !COMPANY_DBS.includes(db)||w?.values?.companyScope!=='company';});
      if(stray.length)fail('unexpected_native_effect','The native share changed unrelated records; nothing was saved ('+stray.slice(0,5).join(', ')+')',409);
      const check=this.eventCheck(h,a,kind),events=h.database.companyEventsAfter(before);
      if(events.length>600||events.some(e=>!check(e)))fail('native_event_contract_changed','Native sharing produced unexpected Company events',409);
      if(kind==='share'&&events.filter(e=>e.kind==='record').length!==1)fail('native_event_contract_changed','Native sharing event contract changed',409);
      const after=h.database.get('workspaceRecords',self);await this.fresh(request,i);h.recheck();
      if(h.members().revision!==st.m.revision)fail('company_membership_changed','Membership changed before the native commit');
      const result={schema:'self-company-item-sharing-result.v1',action:kind,database_id:a.database_id,record_id:a.record_id,
        company_scope:after?.values?.companyScope==='company'?'company':'personal',events:events.length,private_relations_detached:kind==='share'?st.detach:[],
        self_committed:true,company_publication:'pending',calendar_action_performed:false,replayed:false};
      h.database.audit('hole_mcp_company_item_sharing_v1',{action:kind,subject:i.subject,client_id:i.client_id,grant_id:i.grant_id,database_id:a.database_id,record_id:a.record_id,request_id:a.request_id,reason:a.reason});
      const saved={schema:'self-company-item-sharing-receipt.v1',request_digest:digest,result,events,org_id:st.m.org.id,item:{database_id:a.database_id,record_id:a.record_id},kind};
      if(h.database.getSetting(key)!==undefined)fail('request_conflict');h.database.setSetting(key,canonical(saved));
      h.database.db.exec('COMMIT');committed=true;const pub=this.publish(h,saved);h.store.db.exec('COMMIT');return {...result,...pub};
    }catch(e){if(h.database.db.isTransaction)h.database.db.exec('ROLLBACK');if(h.store.db.isTransaction)h.store.db.exec('ROLLBACK');if(committed){e.self_committed=true;e.company_publication='pending';}throw e;}
    finally{h.close();}
  }
}
