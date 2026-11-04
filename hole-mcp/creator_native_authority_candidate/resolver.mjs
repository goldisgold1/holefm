/** Inactive server-only current() resolver. No HTTP listener or grant writer. */
import {createPublicKey,verify as verifySignature} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {CreatorProfile,TOOLS} from '../creator_profile_candidate/policy.mjs';
import {PersonalSavedReader} from './self_saved.mjs';
import {canonicalPath,fail,ID,TENANT,USER,readDatabase,json,strings,boundedRows,admitRows,pick,sha} from './common.mjs';

const READ_SCOPES=['profile.read','chatting.read','generation.read','self.read'];
const WRITE_SCOPE='creator.self.tasks.write';
const WRITER_TOOLS=['creator_personal_task_creation_context','creator_personal_task_detail','creator_personal_task_create',
  'creator_personal_task_update','creator_personal_task_plan','creator_personal_task_archive'];
const TOOL_SCOPES=Object.fromEntries([...TOOLS.map(t=>[t.name,t.scope]),...WRITER_TOOLS.map(t=>[t,WRITE_SCOPE])]);
const safeEqual=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
const intersect=(a,...rest)=>a.filter(v=>rest.every(b=>b.includes(v)));
const scopes=value=>{
  if(typeof value!=='string'||value.length>1000||value!==value.trim())fail('invalid_token',401);
  const rows=value.split(/ +/);strings(rows,{maximum:100});return rows;
};
const array=(value,maximum=50)=>strings(value,{maximum});
const b64=value=>{
  if(typeof value!=='string'||!value||!/^[A-Za-z0-9_-]+$/.test(value))fail('invalid_token',401);
  const raw=Buffer.from(value,'base64url');if(raw.toString('base64url')!==value)fail('invalid_token',401);return raw;
};

export class CreatorNativeResolver{
  constructor({config,nativePolicy,enabled=false,clock=()=>Date.now()/1000}={}){
    // Configuration/public key objects are supplied by the trusted server after
    // review. This constructor reads no file, DB, env, key or enrollment store.
    this.config=config;this.policyLoader=nativePolicy;this.enabled=enabled;this.clock=clock;
  }
  async policy(){
    if(!this.enabled||!this.config?.enabled)fail('creator_native_authority_disabled');
    if(!this.policyLoader?.load)fail('native_policy_unavailable',503);
    const policy=await this.policyLoader.load();policy.assertSources();return policy;
  }
  claims(bearer){
    if(!this.enabled||!this.config?.enabled)fail('creator_native_authority_disabled');
    if(typeof bearer!=='string'||!/^Bearer [A-Za-z0-9_.-]{40,16000}$/.test(bearer))fail('invalid_token',401);
    const parts=bearer.slice(7).split('.');if(parts.length!==3)fail('invalid_token',401);
    let header,claims;try{header=JSON.parse(b64(parts[0]));claims=JSON.parse(b64(parts[1]));}catch{fail('invalid_token',401);}
    if(!header||Array.isArray(header)||header.alg!=='RS256'||!ID.test(header.kid??'')||
      Object.keys(header).some(k=>!['alg','kid','typ'].includes(k))||header.typ!==undefined&&header.typ!=='JWT')fail('invalid_token',401);
    const pem=this.config.public_keys?.[header.kid];
    if(typeof pem!=='string'||!/^-----BEGIN (?:RSA )?PUBLIC KEY-----/.test(pem)||pem.length>16000)fail('invalid_token',401);
    try{
      const key=createPublicKey(pem);
      if(key.type!=='public'||key.asymmetricKeyType!=='rsa'||key.asymmetricKeyDetails?.modulusLength<2048||
        !verifySignature('RSA-SHA256',Buffer.from(parts[0]+'.'+parts[1]),key,b64(parts[2])))fail('invalid_token',401);
    }catch{fail('invalid_token',401);}
    const now=this.clock(),ttl=this.config.max_token_lifetime_seconds??300;
    if(!Number.isFinite(now)||!Number.isInteger(ttl)||ttl<1||ttl>3600)fail('approved_policy_shape_invalid',503);
    if(!claims||Array.isArray(claims)||claims.iss!==this.config.issuer||claims.aud!==this.config.resource||
      typeof this.config.issuer!=='string'||!this.config.issuer.startsWith('https://')||!this.config.resource?.startsWith('https://')||
      !Number.isSafeInteger(claims.iat)||!Number.isSafeInteger(claims.exp)||claims.iat>now+5||claims.exp<=now||
      claims.exp<=claims.iat||claims.exp-claims.iat>ttl||claims.nbf!==undefined&&(!Number.isSafeInteger(claims.nbf)||claims.nbf>now)||
      !ID.test(claims.sub??'')||!ID.test(claims.grant_id??'')||!ID.test(claims.jti??'')||
      this.config.revoked_jti?.includes(claims.jti))fail('invalid_token',401);
    claims.scope_rows=scopes(claims.scope);return claims;
  }
  workspacePath(tenant){
    const root=canonicalPath(this.config.holeai_data_root,true).path;
    if(tenant==='main')return join(root,'workspace.sqlite');
    canonicalPath(join(root,'tenants'),true);canonicalPath(join(root,'tenants',tenant),true);
    return join(root,'tenants',tenant,'workspace.sqlite');
  }
  tenant(tenant){
    const approved=this.config.tenants?.[tenant];
    if(!approved?.active||approved.id!==tenant)fail('tenant_not_enrolled');
    if(tenant==='main')return {id:tenant,active:true};
    const path=canonicalPath(this.config.tenant_registry_path).path;
    if(readFileSync(path).length>2*1024*1024)fail('native_tenant_registry_bound',413);
    let rows;try{rows=JSON.parse(readFileSync(path,'utf8'));}catch{fail('native_tenant_registry_invalid',503);}
    if(!Array.isArray(rows)||rows.length>10000)fail('native_tenant_registry_invalid',503);
    const matches=rows.filter(row=>row?.id===tenant);
    if(matches.length!==1||matches[0].disabled)fail('native_tenant_revoked');
    return {id:tenant,active:true};
  }
  nativeUser(path,userId,binding,now){
    return readDatabase(path,db=>{
      // Never select the native salt/hash/password/invite or device token keys.
      const row=db.prepare(`SELECT json_extract(data,'$.id') AS id,json_extract(data,'$.username') AS username,
        json_extract(data,'$.name') AS name,json_extract(data,'$.role') AS role,json_extract(data,'$.modes') AS modes,
        json_extract(data,'$.title') AS title,json_extract(data,'$.teamRole') AS teamRole,
        json_extract(data,'$.permissions') AS permissions,json_extract(data,'$.accountIds') AS accountIds,
        json_extract(data,'$.disabled') AS disabled,json_extract(data,'$.removed') AS removed
        FROM records WHERE kind='user' AND id=?`).get(userId);
      const session=db.prepare("SELECT json_extract(data,'$.expires') AS expires,json_extract(data,'$.userId') AS userId,json_extract(data,'$.key') AS key FROM records WHERE kind='session' AND id=?").get(binding);
      if(!row||row.id!==userId||row.disabled||row.removed||!['owner','member'].includes(row.role)||
        !session||!Number.isFinite(session.expires)||session.expires<=now*1000||session.key&&session.key!==binding)fail('native_session_or_user_revoked');
      if(session.userId?session.userId!==userId:row.role!=='owner')fail('native_session_subject_mismatch');
      if(!session.userId){
        const owners=db.prepare("SELECT id FROM records WHERE kind='user' AND json_extract(data,'$.role')='owner' LIMIT 2").all();
        if(owners.length!==1||owners[0].id!==userId)fail('native_legacy_owner_session_ambiguous');
      }
      const user=pick(row,['id','username','name','role','title','teamRole']);
      for(const key of ['modes','permissions','accountIds']){
        if(row[key]!==null){try{user[key]=JSON.parse(row[key]);}catch{fail('native_policy_shape_changed',503);}}
      }
      if(!Array.isArray(user.modes)||user.modes.some(m=>!['chatting','marketing','generate','self'].includes(m)))fail('native_policy_shape_changed',503);
      array(user.modes);if(user.permissions!==undefined)array(user.permissions,100);if(user.accountIds!==undefined)array(user.accountIds,1000);
      return {user,session_expires:session.expires/1000};
    });
  }
  facts(bearer,policy){
    const c=this.claims(bearer),e=this.config.enrollments?.[c.sub],g=this.config.approved_grants?.[c.grant_id];
    if(!e?.active||e.profile!=='creator-v1'||e.subject!==c.sub||!TENANT.test(e.tenant_id??'')||!USER.test(e.user_id??'')||
      c.sub!==`${e.tenant_id}.${e.user_id}`||c.tenant!==e.tenant_id||!['owner','member'].includes(e.native_role))fail('enrollment_required');
    for(const value of [e.client_ids,e.scopes,e.allowed_tools])array(value);
    if(!g?.active||g.id!==c.grant_id||g.subject!==e.subject)fail('exact_grant_not_enrolled');
    for(const value of [g.scopes,g.allowed_tools])array(value);
    const grant=readDatabase(this.config.grant_database,db=>db.prepare('SELECT id,subject,binding,client_id,redirect_uri,resource,scope,expires,revoked FROM grants WHERE id=?').get(c.grant_id));
    if(!grant||grant.id!==g.id||grant.subject!==c.sub||grant.revoked!==0||!Number.isFinite(grant.expires)||grant.expires<=this.clock()||
      !/^[0-9a-f]{64}$/.test(grant.binding??'')||g.binding_digest!==sha(grant.binding)||grant.resource!==this.config.resource||c.exp>grant.expires)fail('native_grant_revoked',401);
    const client=this.config.clients?.[grant.client_id];
    if(!client?.active||client.id!==grant.client_id||client.profile!=='creator-v1'||g.client_id!==grant.client_id||!e.client_ids.includes(grant.client_id)||
      c.client_id!==undefined&&c.client_id!==grant.client_id||c.azp!==undefined&&c.azp!==grant.client_id)fail('native_client_binding_mismatch',401);
    for(const value of [client.scopes,client.allowed_tools])array(value);
    strings(client.redirect_uris,{maximum:10,pattern:/^https:\/\/[^\s]{1,500}$/});
    if(!client.redirect_uris.includes(grant.redirect_uri))fail('native_client_binding_mismatch',401);
    const granted=scopes(grant.scope);
    if(!safeEqual(granted,c.scope_rows)||!granted.every(s=>g.scopes.includes(s)&&e.scopes.includes(s)&&client.scopes.includes(s)))fail('native_grant_scope_mismatch',401);
    const allowedScopes=[...READ_SCOPES,...(this.config.enable_creator_writer_context===true?[WRITE_SCOPE]:[])];
    if(granted.some(s=>!allowedScopes.includes(s)))fail('creator_scope_not_reviewed');
    if(granted.includes(WRITE_SCOPE)){
      const w=e.personal_self_writer;
      if(!w?.enabled||w.version!=='personal-tasks-v1'||w.tenant_id!==e.tenant_id||w.subject!==e.subject||
        w.account_id!==e.self_binding?.account_id||!Array.isArray(w.allowed_tools)||w.allowed_tools.some(t=>!WRITER_TOOLS.includes(t)))fail('writer_context_enrollment_required');
    }
    for(const values of [g.allowed_tools,e.allowed_tools,client.allowed_tools])if(values.some(t=>!Object.hasOwn(TOOL_SCOPES,t)))fail('exact_tool_policy_required');
    const tenant=this.tenant(e.tenant_id),path=this.workspacePath(tenant.id);
    const {user,session_expires}=this.nativeUser(path,e.user_id,grant.binding,this.clock());
    if(user.role!==e.native_role)fail('native_role_changed');
    if(tenant.id==='main'&&user.role==='owner')fail('platform_owner_profile_separate');
    if(c.exp>session_expires)fail('native_session_or_user_revoked');
    const safe=policy.publicUser(user),modes=user.role==='owner'?['chatting','marketing','generate','self']:user.modes;
    const permits=s=>s==='profile.read'||s==='chatting.read'&&modes.includes('chatting')&&policy.allowed(safe,'/api/creators','GET')||
      s==='generation.read'&&modes.includes('generate')&&policy.allowed(safe,'/api/generate/assets','GET')||
      s==='self.read'&&modes.includes('self')&&policy.allowed(safe,'/api/self','GET')||
      s===WRITE_SCOPE&&modes.includes('self')&&policy.allowed(safe,'/api/self','GET')&&policy.allowed(safe,'/api/self','POST');
    const effective=granted.filter(permits);
    const tools=intersect(g.allowed_tools,e.allowed_tools,client.allowed_tools).filter(t=>effective.includes(TOOL_SCOPES[t]));
    return {claims:c,enrollment:structuredClone(e),grant:pick(grant,['id','client_id']),client:structuredClone(client),
      tenant,user,path,scopes:effective,tools,policy};
  }
  selfProof(facts){
    const e=facts.enrollment,g=this.config.approved_grants[facts.grant.id],binding=e.self_binding;
    if(!binding?.enabled||!['self.read',WRITE_SCOPE].some(s=>facts.scopes.includes(s)))return;
    if(binding.tenant_id!==facts.tenant.id||binding.subject!==e.subject||binding.account_id!==g.self_account_id)fail('self_mapping_unverified');
    const reader=new PersonalSavedReader({dataRoot:this.config.self_data_root,isCompanyRecord:facts.policy.isCompanyRecord});
    const identity={tenant:facts.tenant.id,subject:e.subject,account_id:binding.account_id};
    return {reader,identity,proof:reader.verify(identity)};
  }
  facade(bearer,policy,original){
    const tenant=original.tenant.id,subject=original.enrollment.subject;
    const facade={tenant,readOnly:true,all:(kind,ownerFilter)=>{
      if(!['creator','conversation','message','script','gen_asset'].includes(kind))fail('unknown_native_kind',400);
      const f=this.facts(bearer,policy);policy.assertSources();
      if(f.tenant.id!==tenant||f.enrollment.subject!==subject)fail('native_identity_binding_mismatch');
      const safe=policy.publicUser(f.user),media=kind==='gen_asset';
      const needed=kind==='creator'?['chatting_creators','chatting_conversations','chatting_conversation_detail','chatting_scripts']:
        kind==='conversation'?['chatting_conversations','chatting_conversation_detail']:kind==='message'?['chatting_conversation_detail']:
        kind==='script'?['chatting_scripts']:['creator_asset_index','creator_asset_detail'];
      if(!needed.some(t=>f.tools.includes(t)))fail('exact_tool_not_granted');
      if(kind==='creator'&&ownerFilter!==undefined)fail('native_owner_index_required');
      if(media){
        if(!f.scopes.includes('generation.read')||!policy.allowed(safe,'/api/generate/assets','GET')||ownerFilter!==f.user.id)fail('native_owner_index_required');
      }else{
        if(!f.scopes.includes('chatting.read')||!policy.allowed(safe,'/api/creators','GET'))fail('native_access_revoked');
        if(kind!=='creator'&&(!ID.test(ownerFilter??'')||f.user.accountIds?.length&&!f.user.accountIds.includes(ownerFilter)))fail('native_creator_not_permitted');
        const route=kind==='script'?`/api/creators/${encodeURIComponent(ownerFilter)}/scripts`:kind==='creator'?'/api/creators':'/api/conversations';
        if(!policy.allowed(safe,route,'GET'))fail('native_access_revoked');
      }
      return readDatabase(f.path,db=>{
        if(!media&&kind!=='creator'&&!db.prepare("SELECT 1 FROM records WHERE kind='creator' AND id=?").get(ownerFilter))fail('native_creator_not_permitted');
        if(ownerFilter===undefined&&kind==='creator')admitRows(db,"SELECT data AS payload FROM records WHERE kind='creator' ORDER BY updated_at,id LIMIT 10001");
        else admitRows(db,'SELECT data AS payload FROM records WHERE kind=? AND creator_id=? ORDER BY updated_at,id LIMIT 10001',[kind,ownerFilter]);
        const rows=boundedRows(ownerFilter===undefined&&kind==='creator'?
          db.prepare("SELECT id,creator_id,data FROM records WHERE kind='creator' ORDER BY updated_at,id LIMIT 10001").all():
          db.prepare('SELECT id,creator_id,data FROM records WHERE kind=? AND creator_id=? ORDER BY updated_at,id LIMIT 10001').all(kind,ownerFilter));
        return rows.map(row=>{
          const value=json(row.data);if(value.id!==row.id)fail('native_record_identity_invalid',503);
          if(kind==='creator')return !f.user.accountIds?.length||f.user.accountIds.includes(row.id)?value:null;
          if(media)return value.userId===f.user.id?value:null;
          return (value.creatorId===ownerFilter||kind==='message'&&value.creatorId===undefined)?value:null;
        }).filter(Boolean);
      });
    }};
    return Object.freeze(facade);
  }
  async current(bearer){
    const policy=await this.policy(),f=this.facts(bearer,policy);
    const identity={active:true,subject:f.enrollment.subject,tenant:f.tenant.id,user_id:f.user.id,client_id:f.grant.client_id,
      scopes:[...f.scopes],allowed_tools:[...f.tools]};
    let self,hold='not_enrolled';
    try{
      const bound=this.selfProof(f);
      if(bound){
        identity.self_account_id=bound.identity.account_id;hold=null;
        self={tenant_id:f.tenant.id,subject:identity.subject,account_id:identity.self_account_id,listSaved:async()=>{
          const now=this.facts(bearer,policy),fresh=this.selfProof(now);
          if(!fresh||!now.scopes.includes('self.read')||!now.tools.includes('creator_personal_tasks')||fresh.identity.account_id!==bound.identity.account_id)fail('self_mapping_unverified');
          return fresh.reader.listSaved(fresh.identity,bound.proof);
        }};
      }
    }catch{hold='native_personal_mapping_unverified';}
    if(!self){identity.scopes=identity.scopes.filter(s=>!['self.read',WRITE_SCOPE].includes(s));identity.allowed_tools=identity.allowed_tools.filter(t=>!['self.read',WRITE_SCOPE].includes(TOOL_SCOPES[t]));}
    return {identity,user:f.user,tenant:f.tenant,enrollment:f.enrollment,store:this.facade(bearer,policy,f),self,self_hold:hold};
  }
  forBearer(bearer){return ()=>this.current(bearer);}
  async profile(bearer){
    const policy=await this.policy();
    return new CreatorProfile({current:this.forBearer(bearer),nativeAllowed:policy.allowed,publicUser:policy.publicUser,isCompanyRecord:policy.isCompanyRecord,enabled:true});
  }
  async consentPreview(bearer,requested){
    // Server-only narrowing, using a verified existing session-bound grant.
    // First enrollment's browser SSO wiring remains separately reviewed.
    const policy=await this.policy(),f=this.facts(bearer,policy),profile=await this.profile(bearer);
    return profile.consentPreview(requested,f.client.scopes);
  }
}
