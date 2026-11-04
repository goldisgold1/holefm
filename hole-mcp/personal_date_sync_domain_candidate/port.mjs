/** Fixed server-only composition; always uses the read-only registry factory. */
import {NativeSelfAccess} from '../task_bridge_transport_candidate/overlay/access.mjs';
import {assertIdentity,canonical,fail,packet} from '../task_bridge_candidate/self/common.mjs';
import {NativePersonalDateSync} from './personal.mjs';
import {NativeSelfAccess as WritableSelfAccess} from '../task_bridge_candidate/self/access.mjs';
import {GuardedCompanySharing} from '../company_activation_candidate/sharing.mjs';
export class NativePersonalDatePort{
  constructor({selfApp,selfData,workspaceRoot,pins,nativeTeam,current,sourceCurrent,enabled=false,syncEnabled=false,companyPins=null,companyEnabled=false}={}){
    if(typeof syncEnabled!=='boolean'||typeof enabled!=='boolean'||typeof companyEnabled!=='boolean')fail('invalid_configuration');
    if(companyEnabled&&(!companyPins||typeof companyPins!=='object'))fail('invalid_configuration');
    this.companyPins=companyPins;this.companyEnabled=companyEnabled;
    const verifiedTeam=i=>{if(typeof nativeTeam!=='function')fail('native_team_unavailable');const t=nativeTeam(i);
      if(t?.schema==='verified-marketing-team.v1')return {tenant:t.tenant,revision:t.revision,users:t.members.map(m=>({id:m.user_id,username:m.login,name:m.label,role:m.role,modes:m.modes,title:m.title,disabled:m.disabled,removed:m.removed}))};return t;};
    this.config={selfApp,selfData,workspaceRoot,pins,verifiedTeam};Object.assign(this,{current,sourceCurrent,enabled,syncEnabled});}
  bridge(identity,p=null){assertIdentity(identity);if(!this.enabled)fail('date_sync_activation_required');if(typeof this.current!=='function')fail('authority_unavailable');if(p)packet(p,identity);
    return new NativePersonalDateSync({enabled:true,syncEnabled:this.syncEnabled,access:new NativeSelfAccess(this.config),current:()=>this.current(identity),sourceCurrent:async(i,id)=>{
      if(typeof this.sourceCurrent!=='function')fail('source_unavailable');const fresh=packet(await this.sourceCurrent(i,id),i);if(p&&canonical(fresh)!==canonical(p))fail('source_revision_conflict');return fresh;}});}
  // 2026-10-19 owner: Company-scoped linked tasks use the reviewed native Company bridge with date sync on. Its hub
  // publication stays limited to the one task event by GuardedCompanySharing; it needs both Company scopes.
  company(identity,p=null){assertIdentity(identity);if(!this.enabled||!this.companyEnabled)fail('company_activation_required','Company date sync is not activated',403);
    if(typeof this.current!=='function')fail('authority_unavailable');if(p)packet(p,identity);
    return new GuardedCompanySharing({enabled:true,companyEnabled:true,syncEnabled:this.syncEnabled,registryWritable:true,
      access:new WritableSelfAccess({...this.config,pins:this.companyPins}),current:()=>this.current(identity),sourceCurrent:async(i,id)=>{
        if(typeof this.sourceCurrent!=='function')fail('source_unavailable');const fresh=packet(await this.sourceCurrent(i,id),i);if(p&&canonical(fresh)!==canonical(p))fail('source_revision_conflict');return fresh;}});}
  async sync_context(i,p,id){try{return await this.bridge(i,p).sync_context(null,p,id);}
    catch(e){if(e?.code!=='personal_scope_required'||!this.companyEnabled)throw e;return this.company(i,p).sync_context(null,p,id);}}
  async sync_date(i,p,args,commit){try{return await this.bridge(i).sync_date(null,p,args,commit);}
    catch(e){if(e?.code!=='personal_scope_required'||!this.companyEnabled)throw e;
      const {adopt_war_map_only,...rest}=args??{};if(adopt_war_map_only===true)fail('company_policy_required','A Company task needs its war_map_only policy set already; legacy adoption is personal only',409);
      return this.company(i).sync_date(null,p,rest,commit);}}
}
