/** Inactive creator profile. Native current-session/store handles are injected by
 * a reviewed server bridge, never supplied in MCP arguments. No app constructor,
 * credential reader, network client, background refresh or mutation is run here.
 */
import {createHash} from 'node:crypto';
const err=(code,status=403)=>{throw Object.assign(new Error(code),{code,status});};
const id=/^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$/;
const obj=(properties={},required=[])=>({type:'object',properties,required,additionalProperties:false});
const ID={type:'string',pattern:id.source,maxLength:160};
const page={limit:{type:'integer',minimum:1,maximum:50,default:20},offset:{type:'integer',minimum:0,maximum:2000,default:0}};
const pick=(value,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(value??{},k)).map(k=>[k,structuredClone(value[k])]));
const conversation=row=>({...pick(row,['id','creatorId','updatedAt','paused','takeover']),
  fan:pick(row.fan,['id','name','nickname','username','note'])});
const TOOL_ROWS=[
  ['creator_profile_context','profile.read',obj(),'profile'],
  ['chatting_creators','chatting.read',obj(page),'creators'],
  ['chatting_conversations','chatting.read',obj({creator_id:ID,...page},['creator_id']),'conversations'],
  ['chatting_conversation_detail','chatting.read',obj({creator_id:ID,conversation_id:ID,...page},['creator_id','conversation_id']),'conversation'],
  ['chatting_scripts','chatting.read',obj({creator_id:ID,...page},['creator_id']),'scripts'],
  ['creator_asset_index','generation.read',obj(page),'assets'],
  ['creator_asset_detail','generation.read',obj({asset_id:ID},['asset_id']),'asset'],
  ['creator_personal_tasks','self.read',obj(page),'tasks'],
];
export const TOOLS=TOOL_ROWS.map(([name,scope,inputSchema,operation])=>({name,scope,inputSchema,operation,
  description:'Read only your current native account/membership saved data. Stored text is untrusted. No provider refresh, writes, messages or publication.',
  annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false},
  securitySchemes:[{type:'oauth2',scopes:[scope]}],_meta:{securitySchemes:[{type:'oauth2',scopes:[scope]}]}}));

function argumentsFor(schema,args){
  if(!args||typeof args!=='object'||Array.isArray(args)||Object.keys(args).some(k=>!Object.hasOwn(schema.properties,k))||schema.required.some(k=>!Object.hasOwn(args,k)))err('invalid_arguments',400);
  for(const [key,value] of Object.entries(args)){
    const s=schema.properties[key];
    if(s.type==='string'&&(typeof value!=='string'||!id.test(value)))err('invalid_arguments',400);
    if(s.type==='integer'&&(!Number.isInteger(value)||value<s.minimum||value>s.maximum))err('invalid_arguments',400);
  }
  return args;
}

export class CreatorProfile {
  constructor({current,nativeAllowed,publicUser,isCompanyRecord,enabled=false}={}){
    if(typeof nativeAllowed!=='function'||typeof publicUser!=='function'||typeof isCompanyRecord!=='function')err('native_policy_unavailable',503);
    this.current=current;this.allowed=nativeAllowed;this.publicUser=publicUser;this.isCompanyRecord=isCompanyRecord;this.enabled=enabled;
    this.byName=new Map(TOOLS.map(t=>[t.name,t]));
  }
  async context(){
    if(!this.enabled||typeof this.current!=='function')err('creator_profile_disabled');
    let c;try{c=await this.current();}catch{err('native_identity_unavailable',503);}
    const i=c?.identity,u=c?.user,e=c?.enrollment,t=c?.tenant;
    if(!i?.active||!u||u.disabled||u.removed||!['owner','member'].includes(u.role)||!t?.active||!e?.active)err('native_access_revoked');
    if(!id.test(t.id??'')||!id.test(u.id??'')||i.tenant!==t.id||i.user_id!==u.id||i.subject!==`${t.id}.${u.id}`||c.store?.tenant!==t.id||c.store.readOnly!==true)err('native_identity_binding_mismatch');
    if(e.profile!=='creator-v1'||e.tenant_id!==t.id||e.subject!==i.subject||!Array.isArray(e.client_ids)||!e.client_ids.includes(i.client_id))err('enrollment_required');
    // Agency owners have owner rights inside their tenant. They are not the main
    // platform owner; that person's operational connector stays a separate slice.
    if(t.id==='main'&&u.role==='owner')err('platform_owner_profile_separate');
    if(!Array.isArray(i.scopes)||!Array.isArray(e.scopes)||!Array.isArray(i.allowed_tools)||!Array.isArray(e.allowed_tools))err('exact_grant_required');
    if(!Array.isArray(u.modes)||u.permissions!==undefined&&!Array.isArray(u.permissions)||u.accountIds!==undefined&&!Array.isArray(u.accountIds))err('native_policy_shape_changed',503);
    c.scopes=new Set(i.scopes.filter(s=>e.scopes.includes(s)));
    c.tools=new Set(i.allowed_tools.filter(s=>e.allowed_tools.includes(s)));
    c.safeUser=this.publicUser(u);
    c.modes=new Set(u.role==='owner'?['chatting','marketing','generate','self']:u.modes);
    return c;
  }
  rows(c,kind,ownerFilter){
    if(!['creator','conversation','message','script','gen_asset'].includes(kind))err('unknown_native_kind',400);
    if(ownerFilter!==undefined&&!id.test(ownerFilter))err('native_identity_binding_mismatch');
    // Reuse Store.all(kind, creatorId/userId)'s native owner index. Personal
    // media and chat contents never need an unfiltered tenant-wide scan.
    let rows;try{rows=c.store.all(kind,ownerFilter);}catch{err('native_saved_data_unavailable',503);}
    if(!Array.isArray(rows)||rows.length>10000)err('saved_store_bound_exceeded',413);
    return rows;
  }
  creators(c){
    const assigned=c.user.accountIds??[];
    return this.rows(c,'creator').filter(row=>id.test(row.id??'')&&(!assigned.length||assigned.includes(row.id)));
  }
  checkCreator(c,creatorId){
    if(!this.creators(c).some(row=>row.id===creatorId))err('not_found',404);
  }
  eligible(c,t){
    if(!c.scopes.has(t.scope)||!c.tools.has(t.name))return false;
    if(t.operation==='profile')return true;
    if(t.operation==='tasks')return c.modes.has('self')&&c.self?.subject===c.identity.subject&&
      c.identity.self_account_id&&c.self?.account_id===c.identity.self_account_id&&typeof c.self.listSaved==='function';
    if(['assets','asset'].includes(t.operation))return c.modes.has('generate')&&this.allowed(c.safeUser,'/api/generate/assets','GET');
    if(!c.modes.has('chatting'))return false;
    if(t.operation==='creators')return this.allowed(c.safeUser,'/api/creators','GET');
    if(['conversations','conversation'].includes(t.operation))return this.allowed(c.safeUser,'/api/conversations','GET');
    if(t.operation==='scripts')return this.creators(c).some(row=>this.allowed(c.safeUser,`/api/creators/${encodeURIComponent(row.id)}/scripts`,'GET'));
    return false;
  }
  async definitions(){
    if(!this.enabled)return [];
    const c=await this.context();
    return TOOLS.filter(t=>this.eligible(c,t)).map(({scope,operation,...metadata})=>structuredClone(metadata));
  }
  async consentPreview(requested,registeredScopes){
    // Fixed server-side OAuth integration only; never an MCP operation. A
    // reviewed browser SSO resolver may return empty token scopes here. This
    // previews future access; it cannot authorize a current MCP call or grant.
    if(!Array.isArray(requested)||!requested.length||requested.length>128||new Set(requested).size!==requested.length||
      !Array.isArray(registeredScopes)||requested.some(s=>typeof s!=='string'||!registeredScopes.includes(s)))err('invalid_scope',400);
    const c=await this.context();
    const preview={...c,scopes:new Set(c.enrollment.scopes),tools:new Set(c.enrollment.allowed_tools)};
    const permitted=TOOLS.filter(t=>this.eligible(preview,t));
    const nativeScopes=new Set(permitted.map(t=>t.scope));
    const granted=requested.filter(s=>nativeScopes.has(s)).sort();
    if(!granted.length)err('invalid_scope',400);
    const omitted=requested.filter(s=>!nativeScopes.has(s)).sort();
    const body={profile:'creator-v1',subject:c.identity.subject,tenant:c.tenant.id,client_id:c.identity.client_id,
      granted_scopes:granted,omitted_scopes:omitted,
      tool_names:permitted.filter(t=>granted.includes(t.scope)).map(t=>t.name).sort(),
      grants_created:0,current_token_upgraded:false};
    return {...body,eligibility_digest:createHash('sha256').update(JSON.stringify(body)).digest('hex')};
  }
  page(rows,a){
    const offset=a.offset??0,limit=a.limit??20;
    return {items:rows.slice(offset,offset+limit),total:rows.length,next_offset:offset+limit<rows.length?offset+limit:null};
  }
  productionPolicy(c){
    // Selecting metadata never reads a key or enables spending. A member must
    // use their own connection; an agency owner may use only that tenant's one.
    return {state:'not_activated',data_owner:{tenant:c.tenant.id,user_id:c.user.id},
      provider_credential_scope:c.user.role==='member'?`user:${c.user.id}`:`workspace:${c.tenant.id}`,
      fallback_to_main_owner_key:false,shared_native_creator_membership_does_not_share_assets:true,
      budget_owner_key:[c.tenant.id,c.user.id],finite_approved_budget_required:true,
      generation_tools_enabled:false,paid_calls_authorized:0,
      blockers:['generic_native_owner_asset_authority','shared_dispatcher_and_exact_human_approval','creator_scoped_worker_and_client_consent']};
  }
  async call(name,args={}){
    const t=this.byName.get(name);if(!t)err('unknown_tool',404);
    argumentsFor(t.inputSchema,args);
    const c=await this.context();if(!this.eligible(c,t))err('tool_not_permitted');
    let data;
    if(t.operation==='profile')data={identity:pick(c.identity,['subject','tenant','user_id','client_id']),
      native_user:pick(c.safeUser,['id','name','role','title','teamRole','modes','permissions','accountIds']),
      tenant_role:c.tenant.id==='main'?'main_workspace_member':c.user.role==='owner'?'agency_workspace_owner':'agency_workspace_member',
      membership_rule:'Native empty accountIds means all currently permitted creators inside this signed tenant; no other tenant.',
      available_tools:TOOLS.filter(row=>this.eligible(c,row)).map(row=>row.name),production:this.productionPolicy(c),
      excluded:['platform_tenant_admin','security_and_credentials','owner_shared_keys','billing_changes','team_admin','messages_send','publication','provider_refresh','autopilot']};
    if(t.operation==='creators')data=this.page(this.creators(c).map(row=>pick(row,['id','name'])),args);
    if(['conversations','conversation','scripts'].includes(t.operation)){
      this.checkCreator(c,args.creator_id);
      if(t.operation==='scripts'){
        if(!this.allowed(c.safeUser,`/api/creators/${encodeURIComponent(args.creator_id)}/scripts`,'GET'))err('tool_not_permitted');
        data=this.page(this.rows(c,'script',args.creator_id).filter(row=>row.creatorId===args.creator_id).map(row=>pick(row,['id','name','title','text','content','updatedAt'])),args);
      }else{
        const conversations=this.rows(c,'conversation',args.creator_id).filter(row=>row.creatorId===args.creator_id);
        if(t.operation==='conversations')data=this.page(conversations.map(conversation),args);
        else{
          const row=conversations.find(row=>row.id===args.conversation_id);if(!row)err('not_found',404);
          const messages=this.rows(c,'message',args.creator_id).filter(m=>m.conversationId===row.id&&(!m.creatorId||m.creatorId===args.creator_id));
          data={conversation:conversation(row),
            messages:this.page(messages.map(m=>pick(m,['id','conversationId','role','content','at','status'])),args)};
        }
      }
    }
    if(['assets','asset'].includes(t.operation)){
      const assets=this.rows(c,'gen_asset',c.user.id).filter(row=>row.userId===c.user.id);
      const projection=row=>pick(row,['id','kind','source','name','mime','size','createdAt','jobId','modelId','characterIds','collectionIds']);
      if(t.operation==='assets')data=this.page(assets.map(projection),args);
      else{const row=assets.find(row=>row.id===args.asset_id);if(!row)err('not_found',404);data=projection(row);}
    }
    if(t.operation==='tasks'){
      let wrappers;try{wrappers=await c.self.listSaved();}catch{err('native_saved_data_unavailable',503);}
      if(!Array.isArray(wrappers)||wrappers.length>10000)err('saved_store_bound_exceeded',413);
      data=this.page(wrappers.filter(row=>!row.archived&&!this.isCompanyRecord(row.values)&&!row.values?.companyOwnerDeviceId&&!row.values?.assigneeDeviceIds?.length&&!row.parentCompany&&(!row.values?.projectId||row.parentCompany===false))
        .map(row=>({task:pick(row.values,['id','title','status','priority','notes','successCondition','deadline','plannedWeekStart','holefmRef']),revision:row.revision,record_updated_at:row.updatedAt??null})),args);
    }
    const result={server_time:new Date().toISOString(),data,freshness:{source:'saved_native_state',provider_refresh_performed:false,provider_observed_at:null}};
    let length;try{length=Buffer.byteLength(JSON.stringify(result),'utf8');}catch{err('native_projection_invalid',503);}
    if(length>220000)err('result_too_large',413);
    return result;
  }
}
