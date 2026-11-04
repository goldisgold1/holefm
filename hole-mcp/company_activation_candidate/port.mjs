/** Fixed native port with a review-supplied current native closure, never old pins. */
import {NativeSelfPort} from '../task_bridge_candidate/self/port.mjs';
import {NativeSelfAccess} from '../task_bridge_candidate/self/access.mjs';
import {assertIdentity,canonical,fail,HEX,packet} from '../task_bridge_candidate/self/common.mjs';
import {GuardedCompanySharing,GuardedItemSharing} from './sharing.mjs';
import {readFileSync} from 'node:fs';
const REQUIRED=JSON.parse(readFileSync(new URL('./required-native-files.json',import.meta.url),'utf8'));

export class NativeCompanyPort extends NativeSelfPort{
  constructor({companyEnabled=false,...config}={}){
    if(typeof companyEnabled!=='boolean'||!config.pins||Object.values(config.pins).some(x=>!HEX.test(x))||canonical(Object.keys(config.pins).sort())!==canonical(REQUIRED))fail('invalid_configuration');
    super(config);this.companyEnabled=companyEnabled;
  }
  bridge(identity,p=null){
    assertIdentity(identity);
    if(!this.enabled||!this.companyEnabled)fail('company_activation_required','Company sharing has not been activated',403);
    if(typeof this.current!=='function')fail('authority_unavailable');if(p)packet(p,identity);
    return new GuardedCompanySharing({enabled:true,companyEnabled:true,syncEnabled:false,registryWritable:true,
      access:new NativeSelfAccess(this.config),current:()=>this.current(identity),sourceCurrent:async(i,id)=>{
        if(typeof this.sourceCurrent!=='function')fail('source_unavailable');
        const fresh=packet(await this.sourceCurrent(i,id),i);
        if(p&&canonical(fresh)!==canonical(p))fail('source_revision_conflict');return fresh;
      }});
  }
  itemBridge(identity){
    assertIdentity(identity);
    if(!this.enabled||!this.companyEnabled)fail('company_activation_required','Company sharing has not been activated',403);
    if(typeof this.current!=='function')fail('authority_unavailable');
    return new GuardedItemSharing({enabled:true,access:new NativeSelfAccess(this.config),current:()=>this.current(identity),sourceCurrent:()=>fail('source_unavailable')});
  }
  item_context(identity,args){return this.itemBridge(identity).itemContext(null,args);}
  item_share(identity,args){return this.itemBridge(identity).itemMutate(null,args,'share');}
  item_unshare(identity,args){return this.itemBridge(identity).itemMutate(null,args,'unshare');}
  sharing_context(identity,p,id){return this.bridge(identity,p).context(null,p,id);}
  share(identity,p,args){return this.bridge(identity,p).share(null,p,args);}
  async assign(identity,p,verifiedTeam,args){
    this.team(identity,verifiedTeam);
    const directory=await super.assignees(identity,verifiedTeam),matches=directory.members.filter(m=>m.member_id===args.assignee_member_id);
    if(matches.length!==1)fail('assignee_binding_unavailable','A unique verified existing Company member/device is required',409);
    return this.bridge(identity,p).assign(null,p,{...args,assignee_member_id:matches[0].native_member_id});
  }
}
