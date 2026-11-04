import {createHash} from 'node:crypto';
import {TOOLS,BY_NAME,validate,fail,methodOf} from './contract.mjs';
import {PinnedChatAccess} from './native.mjs';
const stable=x=>JSON.stringify(x,(_k,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const sha=x=>createHash('sha256').update(typeof x==='string'?x:stable(x)).digest('hex');
const pick=(x,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(x??{},k)).map(k=>[k,structuredClone(x[k])]));
const clean=x=>JSON.parse(JSON.stringify(x,(_k,v)=>typeof v==='string'?v.replace(/\b(?:hfm_|hd_|sk-)[A-Za-z0-9_-]{20,}\b/g,'[credential removed]').replace(/\bBearer\s+[A-Za-z0-9_.-]{20,}/gi,'Bearer [credential removed]'):v));
const JOB=['id','conversationId','status','kind','source','replySource','content','createdAt','dueAt','phase','cost','inputTokens','outputTokens','pipeline','creatorRevision','conversationRevision','controlEpoch','globalEpoch'];
const id=/^[A-Za-z0-9_.:@-]{1,160}$/;
function row(store,kind,key,creator){
  const r=store.db.prepare('SELECT creator_id,CASE WHEN length(CAST(data AS BLOB))<=262144 THEN data ELSE NULL END AS data,updated_at FROM records WHERE kind=? AND id=?').get(kind,key);
  if(!r||r.creator_id!==creator)fail('not_found',404);
  if(r.data===null)fail('source_too_large',413);
  let data;try{data=JSON.parse(r.data);}catch{fail('native_record_invalid',503);}
  if(!data||typeof data!=='object'||Array.isArray(data))fail('native_record_invalid',503);
  if(data?.id&&data.id!==key)fail('native_record_invalid',503);
  return {...r,data};
}
const route=(name,a,conv)=>['chatting_custom_context','chatting_custom_create'].includes(name)?`/api/creators/${a.creator_id}/customs`:name==='chatting_custom_status_update'?`/api/customs/${a.custom_id}`:name==='chatting_fan_note_update'?`/api/creators/${a.creator_id}/fans/${a.fan_id}/note`:name==='chatting_fan_note_context'?`/api/creators/${a.creator_id}/fans`:name==='chatting_fan_nickname_update'?`/api/conversations/${a.conversation_id}/nickname`:name==='chatting_saved_draft_reject'?`/api/jobs/${a.job_id}/reject`:conv?`/api/conversations/${conv.id}`:'/api/conversations';
function localConversations(store,creatorId,fanId){
  const size=store.db.prepare("SELECT count(*) AS n,total(length(CAST(data AS BLOB))) AS bytes,max(length(CAST(data AS BLOB))) AS largest FROM (SELECT data FROM records WHERE kind='conversation' AND creator_id=? AND (COALESCE(json_extract(data,'$.platform.fanUserId'),json_extract(data,'$.id'))=?) ORDER BY id LIMIT 501)").get(creatorId,fanId);
  if(size.n>500||size.bytes>4*1024*1024||size.largest>262144)fail('source_too_large',413);
  const rows=store.db.prepare("SELECT id,data,updated_at FROM records WHERE kind='conversation' AND creator_id=? AND (COALESCE(json_extract(data,'$.platform.fanUserId'),json_extract(data,'$.id'))=?) ORDER BY id LIMIT 501").all(creatorId,fanId);
  if(rows.length>500)fail('source_too_large',413);
  const out=rows.map(r=>{const c=JSON.parse(r.data);if(c.id!==r.id||c.creatorId!==creatorId)fail('native_record_invalid',503);return {raw:r,conversation:c};});
  if(!out.length)fail('not_found',404);return out;
}
const activeRecord=c=>{if(c.archived===true||c.archivedAt||c.status==='archived')fail('archived_record_unavailable',409);};
function draftContext(store,a){
  const job=row(store,'job',a.job_id,a.creator_id),conv=row(store,'conversation',job.data.conversationId,a.creator_id),creator=row(store,'creator',a.creator_id,a.creator_id);
  if(conv.data.creatorId!==a.creator_id||job.data.creatorId!==undefined&&job.data.creatorId!==a.creator_id)fail('not_found',404);
  const revision=sha({job:job.data,conversation:conv.data,creator_revision:creator.data.revision,control:store.get('meta','control')??null});
  return {job,conv,creator,revision};
}
function fanContext(store,a){
  const convs=localConversations(store,a.creator_id,a.fan_id);
  const note=store.db.prepare("SELECT creator_id,CASE WHEN length(CAST(data AS BLOB))<=262144 THEN data ELSE NULL END AS data FROM records WHERE kind='fan_note' AND id=?").get(`${a.creator_id}:${a.fan_id}`);
  if(note&&note.creator_id!==a.creator_id)fail('native_record_invalid',503);
  if(note&&note.data===null)fail('source_too_large',413);
  return {convs,note,revision:sha({conversations:convs.map(x=>x.conversation),saved_note:note?JSON.parse(note.data):null})};
}
export class ChatParityService{
  /** current is a trusted server-only synchronous original-token/grant resolver.
   * It is never a public tool parameter or caller-supplied identity JSON. */
  constructor({access,current,enabled=false,approvedTools=[]}={}){
    if(!(access instanceof PinnedChatAccess)||typeof current!=='function')fail('current_native_authority_required',503);
    this.access=access;this.current=current;this.enabled=enabled;this.approved=new Set(approvedTools);
  }
  authority(name,tool,a,store){
    if(this.enabled!==true||!this.approved.has(name))fail('chat_parity_disabled');
    const c=this.current();if(c?.then)fail('synchronous_current_authority_required',503);
    const p=c?.principal;
    if(!p||typeof p.subject!=='string'||typeof p.tenant!=='string'||!p.subject.startsWith(p.tenant+'.')||!['owner','member'].includes(p.role)||!id.test(p.subject)||!Array.isArray(p.creator_ids)||!p.creator_ids.includes(a.creator_id)||!Array.isArray(p.scopes)||!p.scopes.includes(tool.scope)||!Array.isArray(p.allowed_tools)||!p.allowed_tools.includes(name)||typeof c.client_id!=='string'||!id.test(c.client_id)||typeof c.grant_id!=='string'||!id.test(c.grant_id)||!Number.isFinite(c.expires_at)||c.expires_at<=Date.now()/1000||!/^[0-9a-f]{64}$/.test(c.session_binding??''))fail('current_grant_required');
    const uid=p.subject.slice(p.tenant.length+1),user=store.get('user',uid),session=store.get('session',c.session_binding);
    if(!user||user.id!==uid||user.role!==p.role||user.disabled||user.removed||user.role!=='owner'&&!user.modes?.includes('chatting')||!session||session.userId!==uid||session.key&&session.key!==c.session_binding||!Number.isFinite(session.expires)||session.expires<=Date.now())fail('native_session_or_user_revoked');
    if(user.role!=='owner'&&Array.isArray(user.accountIds)&&user.accountIds.length&&!user.accountIds.includes(a.creator_id))fail('creator_assignment_revoked');
    row(store,'creator',a.creator_id,a.creator_id);
    if(!this.access.allowed(this.access.publicUser(user),route(name,a),methodOf(name,tool)))fail('native_permission_revoked');
    return {p,user,client:c.client_id,grant:c.grant_id};
  }
  call(name,args){
    const tool=BY_NAME.get(name);if(!tool)fail('unknown_operation',404);validate(tool,args);
    if(this.enabled!==true||!this.approved.has(name))fail('chat_parity_disabled');
    const first=this.current();if(first?.then||!first?.principal?.tenant)fail('current_grant_required');
    const tenant=first.principal.tenant;
    return this.access.withStore(tenant,!tool.annotations.readOnlyHint,store=>{
      const auth=this.authority(name,tool,args,store);if(auth.p.tenant!==tenant||auth.p.subject!==first.principal.subject||auth.client!==first.client_id||auth.grant!==first.grant_id)fail('authority_changed');
      const a=args,read=tool.annotations.readOnlyHint;
      const clock={provider_observed_at:null,provider_refresh_performed:false,source:'saved native HoleAI records; no send, inference, app boot or provider sync'};
      const done=data=>({...clean(data),_freshness:clock});
      if(name==='chatting_saved_drafts'){
        const offset=a.offset??0,limit=a.limit??20,status=a.status??'ready';
        const rows=store.db.prepare("SELECT j.id FROM records j JOIN records c ON c.kind='conversation' AND c.id=json_extract(j.data,'$.conversationId') AND c.creator_id=j.creator_id WHERE j.kind='job' AND j.creator_id=? AND json_extract(j.data,'$.status')=? ORDER BY j.updated_at DESC,j.id DESC LIMIT ? OFFSET ?").all(a.creator_id,status,limit+1,offset);
        return done({drafts:rows.slice(0,limit).map(r=>{const d=draftContext(store,{...a,job_id:r.id});return {job:pick(d.job.data,JOB.filter(k=>k!=='content')),revision:d.revision,local_record_observed_at:new Date(d.job.updated_at).toISOString(),reject_available:status==='ready'&&d.conv.data.mode==='review'&&!d.conv.data.archived};}),offset,next_offset:rows.length>limit?offset+limit:null,total:null,total_exact:false});
      }
      if(name==='chatting_saved_draft_detail'){
        const d=draftContext(store,a);
        if(!this.access.allowed(this.access.publicUser(auth.user),route(name,a,d.conv.data),'GET'))fail('native_permission_revoked');
        return done({job:pick(d.job.data,JOB),conversation:pick(d.conv.data,['id','creatorId','mode','paused','takeover','revision']),revision:d.revision,local_record_observed_at:new Date(d.job.updated_at).toISOString(),reject_available:d.job.data.status==='ready'&&d.conv.data.mode==='review'&&!d.conv.data.archived,edit_save_available:false,approve_send_available:false});
      }
      if(name==='chatting_fan_note_context'){
        const f=fanContext(store,a);
        return done({creator_id:a.creator_id,fan_id:a.fan_id,revision:f.revision,note:f.note?JSON.parse(f.note.data).note??'':null,conversations:f.convs.map(x=>({id:x.conversation.id,nickname:x.conversation.fan?.nickname??'',note:x.conversation.fan?.note??'',archived:x.conversation.archived===true,nickname_revision:sha(x.conversation)}))});
      }
      if(name==='chatting_custom_context'){const r=row(store,'custom',a.custom_id,a.creator_id);return done({custom:r.data,revision:sha(r.data),statuses:[...this.access.crm.CUSTOM_STATUSES]});}
      if(read)fail('unknown_operation',404);
      // Entire native mutation, audit and retry receipt share BEGIN IMMEDIATE.
      const receiptKey=sha([auth.p.subject,auth.client,a.request_id]),fingerprint=sha({operation:name,args:a}),saved=store.get('mcp_chat_receipt',receiptKey);
      const ensureTarget=()=>name==='chatting_custom_create'?localConversations(store,a.creator_id,a.fan_id):name==='chatting_custom_status_update'?row(store,'custom',a.custom_id,a.creator_id):name==='chatting_saved_draft_reject'?draftContext(store,a):name==='chatting_fan_note_update'?fanContext(store,a):row(store,'conversation',a.conversation_id,a.creator_id);
      const target=ensureTarget();
      if(saved){if(saved.subject!==auth.p.subject||saved.client!==auth.client||saved.fingerprint!==fingerprint||saved.creator_id!==a.creator_id)fail('idempotency_conflict',409);return done({...saved.result,replayed:true});}
      let revision,result;
      const engine=this.access.engine(store,a.creator_id);
      if(name==='chatting_saved_draft_reject'){
        revision=target.revision;if(revision!==a.expected_revision)fail('revision_conflict',409);
        activeRecord(target.conv.data);activeRecord(target.job.data);
        if(target.job.data.status!=='ready'||target.conv.data.mode!=='review')fail('draft_not_review_ready',409);
        this.access.rejectFactory(engine,store,this.access.z)({params:{id:a.job_id}});
        result={job_id:a.job_id,status:'rejected',revision:draftContext(store,a).revision,sent:false,provider_action_performed:false};
      }else if(name==='chatting_fan_note_update'){
        revision=target.revision;if(revision!==a.expected_revision)fail('revision_conflict',409);
        for(const x of target.convs)activeRecord(x.conversation);
        // Native setFanNote replaces only these known fields. Keep extension/manual
        // saved-note fields as well without changing the native note semantics.
        const previous=target.note?JSON.parse(target.note.data):null,put=store.put,all=store.all;
        store.put=function(kind,key,value,cid){return put.call(this,kind,key,kind==='fan_note'&&previous?{...previous,...value}:value,cid);};
        store.all=function(kind,cid){if(kind!=='conversation'||cid!==a.creator_id)fail('native_projection_changed',503);return target.convs.map(x=>structuredClone(x.conversation));};
        try{this.access.crm.setFanNote(engine,a.creator_id,a.fan_id,a.note);}finally{store.put=put;store.all=all;}
        result={creator_id:a.creator_id,fan_id:a.fan_id,updated_conversations:target.convs.length,revision:fanContext(store,a).revision,sent:false,provider_action_performed:false};
      }else if(name==='chatting_fan_nickname_update'){
        if(target.data.creatorId!==a.creator_id)fail('not_found',404);
        revision=sha(target.data);if(revision!==a.expected_revision)fail('revision_conflict',409);activeRecord(target.data);
        this.access.nicknameFactory(engine,store,this.access.z)({params:{id:a.conversation_id},body:{nickname:a.nickname}});
        result={conversation_id:a.conversation_id,revision:sha(row(store,'conversation',a.conversation_id,a.creator_id).data),nickname:store.get('conversation',a.conversation_id).fan.nickname,sent:false,provider_action_performed:false};
      }else if(name==='chatting_custom_create'){
        if(!target.some(x=>x.conversation.archived!==true&&!x.conversation.archivedAt))fail('archived_record_unavailable',409);
        const item=this.access.crm.createCustom({...engine,now:()=>Date.now()},a.creator_id,{fanId:a.fan_id,...(a.fan_name?{fanName:a.fan_name}:{}),type:a.type,...(a.price_usd!==undefined?{priceUsd:a.price_usd}:{}),request:a.request});
        revision=null;result={custom_id:item.id,fan_id:a.fan_id,status:item.status,revision:sha(row(store,'custom',item.id,a.creator_id).data),sent:false,charged:false,provider_action_performed:false};
      }else if(name==='chatting_custom_status_update'){
        revision=sha(target.data);if(revision!==a.expected_revision)fail('revision_conflict',409);
        if(target.data.creatorId!==a.creator_id)fail('not_found',404);
        if(!this.access.crm.updateCustomStatus(engine,a.custom_id,a.status)?.ok)fail('not_found',404);
        result={custom_id:a.custom_id,status_before:target.data.status,status:a.status,revision:sha(row(store,'custom',a.custom_id,a.creator_id).data),sent:false,charged:false,provider_action_performed:false};
      }else fail('unknown_operation',404);
      // Resolve original-token/grant/client authority once more before commit.
      const final=this.authority(name,tool,a,store);if(final.p.subject!==auth.p.subject||final.client!==auth.client||final.grant!==auth.grant)fail('authority_changed');
      store.audit('mcp_chat_mutation',{operation:name,actor:auth.p.subject,requestId:a.request_id,reason:a.reason,beforeRevision:revision,afterRevision:result.revision},a.creator_id);
      store.put('mcp_chat_receipt',receiptKey,{subject:auth.p.subject,client:auth.client,creator_id:a.creator_id,fingerprint,result,at:Date.now()},a.creator_id);
      return done({...result,replayed:false});
    });
  }
}
export {TOOLS};
