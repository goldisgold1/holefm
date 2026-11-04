import test from 'node:test';
import assert from 'node:assert/strict';
import {allowed,publicUser,ROLES} from '../_inspect/holeai/server/accounts.ts';
import {ROLE_DEFAULTS,TEAM_ROLES} from '../_inspect/holeai/server/scopes.ts';
import {isCompanyRecord} from '../full_shared_patch/self/src/shared/company.ts';
import {CreatorProfile,TOOLS} from './policy.mjs';

const names=TOOLS.map(t=>t.name),scopes=[...new Set(TOOLS.map(t=>t.scope))];
function fixture(){
  let writes=0,refresh=0,checks=0;const queries=[];
  const rows={creator:[{id:'ca',name:'Mine'},{id:'cb',name:'Other'}],
    conversation:[{id:'chat-a',creatorId:'ca',fan:{name:'Fan A',apiKey:'NEVER'},updatedAt:1},{id:'chat-b',creatorId:'cb',fan:{name:'Fan B'}}],
    message:[{id:'m-a',conversationId:'chat-a',creatorId:'ca',content:'Saved allowed text',role:'fan',at:1},
      {id:'m-b',conversationId:'chat-b',creatorId:'cb',content:'PRIVATE-B',role:'fan'},
      {id:'m-inconsistent',conversationId:'chat-a',creatorId:'cb',content:'PRIVATE-MISMATCH'}],
    script:[{id:'sa',creatorId:'ca',text:'My script'},{id:'sb',creatorId:'cb',text:'PRIVATE-SCRIPT'}],
    gen_asset:[{id:'asset-a',userId:'u1',name:'Mine',wsUrl:'SIGNED-URL',mime:'image/png'},
      {id:'asset-b',userId:'u2',name:'PRIVATE-ASSET',mime:'image/png'}]};
  const c={identity:{active:true,subject:'agency-a.u1',tenant:'agency-a',user_id:'u1',self_account_id:'own-self',client_id:'creator-client',scopes:[...scopes],allowed_tools:[...names]},
    tenant:{id:'agency-a',active:true},user:{id:'u1',name:'Creator A',role:'member',modes:['chatting','self','generate'],teamRole:'manager',permissions:[...ROLE_DEFAULTS.manager],accountIds:['ca'],salt:'NO',hash:'NO'},
    enrollment:{active:true,profile:'creator-v1',tenant_id:'agency-a',subject:'agency-a.u1',client_ids:['creator-client'],scopes:[...scopes],allowed_tools:[...names]},
    store:{tenant:'agency-a',readOnly:true,all:(kind,filter)=>{queries.push({kind,filter});return structuredClone(rows[kind].filter(row=>filter===undefined||(kind==='gen_asset'?row.userId:row.creatorId)===filter));},write:()=>writes++},
    self:{subject:'agency-a.u1',account_id:'own-self',listSaved:async()=>[
      {values:{id:'t1',title:'Own personal task'},revision:'a'.repeat(64)},
      {values:{id:'tc',title:'PRIVATE-COMPANY',companyScope:'company'},revision:'b'.repeat(64)},
      {values:{id:'tp',title:'PRIVATE-PARENT',projectId:'company'},parentCompany:true},
      {values:{id:'tu',title:'UNKNOWN-PARENT',projectId:'unknown'}},
      {values:{id:'old',title:'PRIVATE-ARCHIVED'},archived:true}]}};
  const profile=new CreatorProfile({current:async()=>{checks++;return c;},nativeAllowed:allowed,publicUser,isCompanyRecord,enabled:true});
  globalThis.fetch=async()=>{refresh++;throw new Error('No network allowed');};
  return {c,rows,profile,queries,counters:()=>({writes,refresh,checks})};
}
const denies=(fn,code)=>assert.rejects(fn,e=>e.code===code);

test('native role families are distinct; agency owner is not platform admin or Eleanor COO',()=>{
  assert.deepEqual(Object.keys(ROLES),['coo','manager','chatter','personal']);
  assert.deepEqual(TEAM_ROLES,['admin','manager','chatter']);
  assert.equal(ROLES.personal.modes.includes('generate'),false);
  assert.equal(ROLE_DEFAULTS.chatter.includes('scripts.view'),false);
});
test('disabled profile registers nothing and cannot read',async()=>{
  const p=new CreatorProfile({nativeAllowed:allowed,publicUser,isCompanyRecord});
  assert.deepEqual(await p.definitions(),[]);await denies(()=>p.call('creator_profile_context',{}),'creator_profile_disabled');
});
test('actual native scoped member gets permitted creator rows only with no credential fields',async()=>{
  const f=fixture(),out=await f.profile.call('chatting_creators',{});
  assert.deepEqual(out.data.items,[{id:'ca',name:'Mine'}]);
  const own=await f.profile.call('creator_profile_context',{});
  assert.equal(own.data.native_user.teamRole,'manager');assert.equal(own.data.native_user.hash,undefined);
  assert.equal(own.data.production.provider_credential_scope,'user:u1');
  assert.equal(own.data.production.fallback_to_main_owner_key,false);
  assert.equal(f.counters().writes+f.counters().refresh,0);
});
test('cross-creator guessed IDs cannot return chats scripts or assets',async()=>{
  const f=fixture();
  await denies(()=>f.profile.call('chatting_conversations',{creator_id:'cb'}),'not_found');
  await denies(()=>f.profile.call('chatting_conversation_detail',{creator_id:'ca',conversation_id:'chat-b'}),'not_found');
  await denies(()=>f.profile.call('chatting_scripts',{creator_id:'cb'}),'not_found');
  await denies(()=>f.profile.call('creator_asset_detail',{asset_id:'asset-b'}),'not_found');
});
test('cross-tenant native/session/store/enrollment mismatch fails before any store query',async()=>{
  for(const mutate of [c=>c.identity.tenant='agency-b',c=>c.store.tenant='main',c=>c.enrollment.tenant_id='agency-b',c=>c.identity.subject='agency-b.u1',c=>c.identity.user_id='u2']){
    const f=fixture();let reads=0;f.c.store.all=()=>{reads++;throw new Error('Must not query');};mutate(f.c);
    await assert.rejects(()=>f.profile.call('creator_profile_context',{}));assert.equal(reads,0);
  }
});
test('foreign enrollment subject/client and unsigned broad grant cannot enable profile',async()=>{
  for(const mutate of [c=>c.enrollment.subject='agency-a.u2',c=>c.identity.client_id='unregistered',c=>c.enrollment.active=false,c=>delete c.identity.allowed_tools]){
    const f=fixture();mutate(f.c);await assert.rejects(()=>f.profile.definitions());
  }
});
test('native disable/remove/tenant revocation and permission removal apply on the next call',async()=>{
  const f=fixture();assert.ok((await f.profile.definitions()).some(t=>t.name==='chatting_scripts'));
  f.c.user.permissions=[...ROLE_DEFAULTS.chatter];
  assert.ok(!(await f.profile.definitions()).some(t=>t.name==='chatting_scripts'));
  await denies(()=>f.profile.call('chatting_scripts',{creator_id:'ca'}),'tool_not_permitted');
  for(const [obj,key] of [[f.c.user,'disabled'],[f.c.user,'removed']]){obj[key]=true;await denies(()=>f.profile.definitions(),'native_access_revoked');delete obj[key];}
  f.c.tenant.active=false;await denies(()=>f.profile.definitions(),'native_access_revoked');
});
test('personal legacy role has Self only; COO title does not confer employee/admin permissions',async()=>{
  const f=fixture();delete f.c.user.permissions;delete f.c.user.teamRole;
  f.c.user.title='personal';f.c.user.modes=[...ROLES.personal.modes];
  const rows=await f.profile.definitions();assert.deepEqual(rows.map(t=>t.name),['creator_profile_context','creator_personal_tasks']);
  f.c.user.title='coo';f.c.user.modes=['self'];assert.deepEqual((await f.profile.definitions()).map(t=>t.name),['creator_profile_context','creator_personal_tasks']);
});
test('agency owner remains inside own tenant; main platform owner is denied this profile',async()=>{
  const f=fixture();f.c.user.role='owner';f.c.user.accountIds=[];
  const out=await f.profile.call('creator_profile_context',{});
  assert.equal(out.data.tenant_role,'agency_workspace_owner');
  assert.equal(out.data.production.provider_credential_scope,'workspace:agency-a');
  assert.ok(!out.data.available_tools.some(name=>/tenant|team|key|admin|send/.test(name)));
  f.c.tenant.id='main';f.c.identity.tenant='main';f.c.identity.subject='main.u1';f.c.store.tenant='main';f.c.enrollment.tenant_id='main';f.c.enrollment.subject='main.u1';
  await denies(()=>f.profile.definitions(),'platform_owner_profile_separate');
});
test('empty native account assignment means only current creators in this tenant and follows membership changes',async()=>{
  const f=fixture();f.c.user.accountIds=[];
  assert.deepEqual((await f.profile.call('chatting_creators',{})).data.items.map(x=>x.id),['ca','cb']);
  f.c.user.accountIds=['cb'];assert.deepEqual((await f.profile.call('chatting_creators',{})).data.items.map(x=>x.id),['cb']);
  await denies(()=>f.profile.call('chatting_conversations',{creator_id:'ca'}),'not_found');
});
test('only own generated metadata is returned; signed URLs keys and other users media omitted',async()=>{
  const f=fixture(),out=await f.profile.call('creator_asset_index',{});
  assert.deepEqual(out.data.items.map(x=>x.id),['asset-a']);
  assert.equal(out.data.items[0].wsUrl,undefined);assert.ok(!JSON.stringify(out).includes('PRIVATE-ASSET'));
  f.c.user.modes=['chatting','self'];await denies(()=>f.profile.call('creator_asset_index',{}),'tool_not_permitted');
});
test('native owner indexes bound content queries before materialization',async()=>{
  const f=fixture();await f.profile.call('creator_asset_index',{});
  await f.profile.call('chatting_conversation_detail',{creator_id:'ca',conversation_id:'chat-a'});
  await f.profile.call('chatting_scripts',{creator_id:'ca'});
  for(const q of f.queries.filter(q=>q.kind!=='creator'))assert.equal(q.filter,q.kind==='gen_asset'?'u1':'ca');
});
test('saved chat detail hides inconsistent creator rows and unreviewed fan fields; never marks seen',async()=>{
  const f=fixture(),out=await f.profile.call('chatting_conversation_detail',{creator_id:'ca',conversation_id:'chat-a'});
  assert.equal(out.data.messages.items.length,1);assert.equal(out.data.conversation.fan.apiKey,undefined);
  assert.ok(!JSON.stringify(out).includes('PRIVATE-'));assert.equal(f.counters().writes+f.counters().refresh,0);
});
test('personal Self tasks exclude archive shared Company and unresolved project provenance',async()=>{
  const f=fixture(),out=await f.profile.call('creator_personal_tasks',{});
  assert.deepEqual(out.data.items.map(x=>x.task.id),['t1']);
  f.c.self.subject='agency-a.u2';await denies(()=>f.profile.call('creator_personal_tasks',{}),'tool_not_permitted');
  f.c.self.subject='agency-a.u1';f.c.self.account_id='foreign-self';await denies(()=>f.profile.call('creator_personal_tasks',{}),'tool_not_permitted');
});
test('exact scope and tool allowlist intersection; unconsented future tools stay absent',async()=>{
  const f=fixture();f.c.enrollment.scopes=['profile.read'];
  assert.deepEqual((await f.profile.definitions()).map(t=>t.name),['creator_profile_context']);
  await denies(()=>f.profile.call('creator_asset_index',{}),'tool_not_permitted');
  f.c.enrollment.allowed_tools=[];assert.deepEqual(await f.profile.definitions(),[]);
});
test('strict schemas reject tenant user path raw URL and arbitrary admin operations',async()=>{
  const f=fixture();for(const extra of ['tenant','user_id','workspace','path','url','sql','shell'])await denies(()=>f.profile.call('creator_profile_context',{[extra]:'other'}),'invalid_arguments');
  for(const name of ['tenants_list','provider_key','generation_batch_submit','self_task_update','chatting_send'])await denies(()=>f.profile.call(name,{}),'unknown_tool');
  await denies(()=>f.profile.call('creator_asset_index',{limit:51}),'invalid_arguments');
  await denies(()=>f.profile.call('chatting_conversations',{creator_id:'../../main'}),'invalid_arguments');
});
test('read definitions carry only role-eligible scopes and safe annotations',async()=>{
  const f=fixture();for(const t of await f.profile.definitions()){
    assert.equal(t.annotations.readOnlyHint,true);assert.equal(t.annotations.destructiveHint,false);
    assert.equal(t.annotations.openWorldHint,false);assert.equal(t.inputSchema.additionalProperties,false);
    assert.deepEqual(t.securitySchemes,t._meta.securitySchemes);
  }
});
test('native source failures are redacted and source size bound blocks excessive reads',async()=>{
  const f=fixture();f.profile.current=async()=>{throw new Error('credential-fixture-never-return');};
  await denies(()=>f.profile.definitions(),'native_identity_unavailable');
  const other=fixture();other.c.store.all=()=>Array.from({length:10001},()=>({id:'x'}));
  await denies(()=>other.profile.call('chatting_creators',{}),'saved_store_bound_exceeded');
});
test('store and personal reader exceptions do not leak native paths or credential text',async()=>{
  const f=fixture();f.c.store.all=()=>{throw new Error('private-path-and-key-never-relay');};
  await denies(()=>f.profile.call('chatting_creators',{}),'native_saved_data_unavailable');
  f.c.self.listSaved=async()=>{throw new Error('other-private-workspace-path');};
  await denies(()=>f.profile.call('creator_personal_tasks',{}),'native_saved_data_unavailable');
});
test('creator consent narrows registered requests to actual native mode and role permission',async()=>{
  const f=fixture();delete f.c.user.permissions;f.c.user.title='personal';f.c.user.modes=['self'];
  const preview=await f.profile.consentPreview(scopes,scopes);
  assert.deepEqual(preview.granted_scopes,['profile.read','self.read']);
  assert.deepEqual(preview.omitted_scopes,['chatting.read','generation.read']);
  assert.deepEqual(preview.tool_names,['creator_personal_tasks','creator_profile_context']);
  assert.equal(preview.grants_created,0);assert.equal(preview.current_token_upgraded,false);
});
test('consent metadata never upgrades an old token or enables unregistered writes',async()=>{
  const f=fixture();f.c.identity.scopes=['profile.read'];
  const preview=await f.profile.consentPreview(scopes,scopes);
  assert.ok(preview.granted_scopes.includes('generation.read'));
  await denies(()=>f.profile.call('creator_asset_index',{}),'tool_not_permitted');
  await denies(()=>f.profile.consentPreview(['marketing.accounts.write'],scopes),'invalid_scope');
  await denies(()=>f.profile.consentPreview(['generation.run'],scopes),'invalid_scope');
});
test('unknown empty duplicate and entirely ineligible consent requests fail closed',async()=>{
  const f=fixture();for(const requested of [[],['unknown'],['self.read','self.read']])await denies(()=>f.profile.consentPreview(requested,scopes),'invalid_scope');
  f.c.user.modes=['self'];await denies(()=>f.profile.consentPreview(['generation.read'],scopes),'invalid_scope');
});
test('consent reflects enrollment changes and current native revocation before granting',async()=>{
  const f=fixture();f.c.enrollment.scopes=['profile.read'];
  assert.deepEqual((await f.profile.consentPreview(scopes,scopes)).granted_scopes,['profile.read']);
  f.c.user.disabled=true;await denies(()=>f.profile.consentPreview(scopes,scopes),'native_access_revoked');
});
