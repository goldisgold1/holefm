/** Reuse the reviewed RS256 original-token parser; never mint/refresh a grant. */
import {CreatorNativeResolver} from '../creator_native_authority_candidate/resolver.mjs';
import {readDatabase} from '../creator_native_authority_candidate/common.mjs';
import {TOOLS,fail,methodOf} from './contract.mjs';
import {PinnedChatAccess} from './native.mjs';
const array=(x,max=200)=>Array.isArray(x)&&x.length<=max&&new Set(x).size===x.length&&x.every(s=>typeof s==='string'&&s.length>0&&s.length<=200);
const intersect=(x,...ys)=>x.filter(s=>ys.every(y=>y.includes(s)));
export class ExistingChatAccess{
  constructor({config,access,enabled=false}={}){
    if(!(access instanceof PinnedChatAccess)||!config||typeof config!=='object')fail('current_native_authority_required',503);
    this.config=structuredClone(config);this.access=access;this.enabled=enabled;
    this.parser=new CreatorNativeResolver({config:this.config.auth,enabled:true});
  }
  current(bearer){
    if(this.enabled!==true||this.config.enabled!==true)fail('chat_current_access_disabled');
    this.access.assertSources();
    const c=this.parser.claims(bearer),p=this.config.principals?.[c.sub];
    if(!p?.active||p.subject!==c.sub||p.tenant!==c.tenant||p.owner!==c.owner||!['owner','member'].includes(p.role)||!c.sub.startsWith(p.tenant+'.')||!array(p.creator_ids,100)||!array(p.scopes)||!array(p.allowed_tools)||!array(p.client_ids,10))fail('principal_not_enrolled');
    const g=readDatabase(this.config.grant_database,db=>db.prepare('SELECT id,subject,binding,client_id,redirect_uri,resource,scope,expires,revoked FROM grants WHERE id=?').get(c.grant_id));
    if(!g||g.subject!==c.sub||g.id!==c.grant_id||g.revoked!==0||g.resource!==this.config.auth.resource||!Number.isFinite(g.expires)||g.expires<=Date.now()/1000||c.exp>g.expires||!/^[0-9a-f]{64}$/.test(g.binding??''))fail('current_grant_required',401);
    const client=this.config.clients?.[g.client_id];
    if(!client?.active||client.id!==g.client_id||!p.client_ids.includes(g.client_id)||!array(client.scopes)||!array(client.allowed_tools)||!array(client.redirect_uris,10)||!client.redirect_uris.includes(g.redirect_uri)||c.client_id!==undefined&&c.client_id!==g.client_id||c.azp!==undefined&&c.azp!==g.client_id)fail('current_client_required',401);
    if(typeof g.scope!=='string'||g.scope.length>4096)fail('current_grant_required',401);
    const granted=g.scope.split(' ');
    if(!array(granted)||!c.scope_rows.every(s=>granted.includes(s))||!c.scope_rows.every(s=>p.scopes.includes(s)&&client.scopes.includes(s)))fail('current_scope_not_granted',401);
    return this.access.withStore(p.tenant,false,store=>{
      const uid=c.sub.slice(p.tenant.length+1),u=store.get('user',uid),session=store.get('session',g.binding);
      if(!u||u.id!==uid||u.disabled||u.removed||u.role!==p.role||u.role!=='owner'&&!u.modes?.includes('chatting')||!session||session.userId!==uid||session.key&&session.key!==g.binding||!Number.isFinite(session.expires)||session.expires<=Date.now()||c.exp>session.expires/1000)fail('native_session_or_user_revoked');
      const creator_ids=p.creator_ids.filter(id=>u.role==='owner'||!u.accountIds?.length||u.accountIds.includes(id));
      const scopes=intersect(c.scope_rows,granted,p.scopes,client.scopes);
      return {principal:{subject:p.subject,tenant:p.tenant,role:u.role,creator_ids,scopes,allowed_tools:intersect(p.allowed_tools,client.allowed_tools,TOOLS.map(t=>t.name))},client_id:g.client_id,grant_id:g.id,expires_at:Math.min(c.exp,g.expires,session.expires/1000),session_binding:g.binding};
    });
  }
  forBearer(bearer){return ()=>this.current(bearer);}
  eligible(bearer,name){
    const tool=TOOLS.find(t=>t.name===name);if(!tool)return false;
    try{
      const c=this.current(bearer),p=c.principal;
      if(!p.scopes.includes(tool.scope)||!p.allowed_tools.includes(name))return false;
      return this.access.withStore(p.tenant,false,store=>{
        const user=store.get('user',p.subject.slice(p.tenant.length+1));
        return p.creator_ids.some(id=>{
          const row=store.db.prepare("SELECT creator_id FROM records WHERE kind='creator' AND id=?").get(id);
          if(!row||row.creator_id!==id)return false;
          const path=['chatting_custom_context','chatting_custom_create'].includes(name)?`/api/creators/${id}/customs`:name==='chatting_custom_status_update'?'/api/customs/native-eligibility':name==='chatting_fan_note_context'?`/api/creators/${id}/fans`:name==='chatting_fan_note_update'?`/api/creators/${id}/fans/native-eligibility/note`:name==='chatting_fan_nickname_update'?'/api/conversations/native-eligibility/nickname':name==='chatting_saved_draft_reject'?'/api/jobs/native-eligibility/reject':'/api/conversations';
          return this.access.allowed(this.access.publicUser(user),path,methodOf(name,tool));
        });
      });
    }catch{return false;}
  }
}
