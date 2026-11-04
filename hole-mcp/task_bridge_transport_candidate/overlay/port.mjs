/** Private Node port for root's closed Python catalog. Never an HTTP endpoint. */
import {NativeSelfAccess} from './access.mjs';
import {NativeSelfTaskBridge} from './bridge.mjs';
import {assertIdentity,canonical,closed,fail,HEX,ID,packet,requireScope} from '../../task_bridge_candidate/self/common.mjs';
export class NativeSelfPort{
  constructor({selfApp,selfData,workspaceRoot,pins,nativeTeam,current,sourceCurrent,enabled=false}={}){
    const verifiedTeam=i=>{
      if(typeof nativeTeam!=='function')fail('native_team_unavailable','Current verified native team reader is required',503);
      const t=nativeTeam(i);
      if(t?.schema==='verified-marketing-team.v1')return {tenant:t.tenant,revision:t.revision,users:t.members.map(m=>({id:m.user_id,username:m.login,name:m.label,
        role:m.role,modes:m.modes,title:m.title,disabled:m.disabled,removed:m.removed}))};
      return t;
    };
    this.config={selfApp,selfData,workspaceRoot,pins,verifiedTeam};this.current=current;this.sourceCurrent=sourceCurrent;this.enabled=enabled;
  }
  bridge(identity,p=null){
    assertIdentity(identity);
    if(!this.enabled)fail('task_bridge_disabled','Task bridge is inactive',503);
    if(typeof this.current!=='function')fail('authority_unavailable','Current original grant/session/client check is required',503);
    if(p)packet(p,identity);
    return new NativeSelfTaskBridge({enabled:true,access:new NativeSelfAccess(this.config),current:()=>this.current(identity),
      sourceCurrent:async(i,id)=>{
        if(!this.sourceCurrent)fail('source_unavailable','A fresh authoritative source recheck is required',503);
        const fresh=packet(await this.sourceCurrent(i,id),i);
        if(p&&canonical(p)!==canonical(fresh))fail('source_revision_conflict','Marketing source packet changed before native Add',409);return fresh;
      }});
  }
  async context(identity,p){
    const r=await this.bridge(identity,p).context(null,p.task_id);
    return {...r,existing:r.existing!==null,task:r.existing,holefmRef:p.holefmRef,scope:r.existing_scope};
  }
  async task_context(identity,self_task_id){
    const r=await this.bridge(identity).linkedContext(null,self_task_id);
    return {...r,...r.task,task:r.task};
  }
  link(identity,p,args){
    closed(args,['expected_revision','request_id','reason']);
    return this.bridge(identity,p).link(null,p.task_id,{scope:'personal',...args});
  }
  async assignees(identity,verifiedTeam){
    this.team(identity,verifiedTeam);requireScope(identity,'marketing.read');
    const native=await this.bridge(identity).assignees(null),matches=[];
    // Both independently current directories must identify the same account.
    const h=await new NativeSelfAccess(this.config).open(identity,{readOnly:true});
    try{
      const m=h.members();if(m.team_revision!==verifiedTeam.revision)fail('team_revision_conflict','Verified team changed',409);
      for(const target of verifiedTeam.members){
        const rows=m.members.filter(n=>n.subject===target.subject&&n.user_id===target.user_id&&n.login===target.login);
        if(rows.length===1)matches.push({member_id:target.member_id,label:target.label,login:target.login,native_member_id:rows[0].member_id,role:rows[0].role});
      }
      return {...native,members:matches,unavailable:verifiedTeam.unavailable??[],native_mapping:true};
    }finally{h.close();}
  }
  team(identity,t){
    if(!t||t.schema!=='verified-marketing-team.v1'||t.tenant!==identity.tenant||!HEX.test(t.revision??'')||!Array.isArray(t.members)||t.members.length>100)
      fail('native_team_unavailable','A bounded verified Marketing team is required',503);
    const seen=new Set();for(const m of t.members){if(!m||!ID.test(m.member_id??'')||seen.has(m.member_id)||typeof m.label!=='string'||m.label.length>160||
      typeof m.login!=='string'||typeof m.user_id!=='string'||m.subject!==`${identity.tenant}.${m.user_id}`)fail('native_team_unavailable','Ambiguous verified Marketing team',503);seen.add(m.member_id);}
    return t;
  }
  async plan(identity,p,verifiedTeam,args){
    packet(p,identity);this.team(identity,verifiedTeam);
    const bridge=this.bridge(identity,p),target=await bridge.linkedContext(null,args.self_task_id);
    if(target.task.holefmRef!==p.holefmRef)fail('source_binding_mismatch','Source packet does not belong to the linked native task',409);
    let a={...args};
    if(Object.hasOwn(a,'assignee_member_id')){
      if(target.task.scope!=='company')fail('shared_scope_required','Assignment requires an existing canonical Company task',409);
      const directory=await this.assignees(identity,verifiedTeam),match=directory.members.filter(m=>m.member_id===a.assignee_member_id);
      if(match.length!==1)fail('assignee_binding_unavailable','Assignee is not a current verified native member',409);
      a.assignee_member_id=match[0].native_member_id;
    }
    // The bridge never rewrites source owner/date. Native personal push/feed
    // remains the only existing backlink; Company backlink is unsupported.
    return bridge.plan(null,a);
  }
}
