import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {generateKeyPairSync,sign} from 'node:crypto';
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync,copyFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {CreatorNativeResolver} from './resolver.mjs';
import {PinnedNativePolicy} from './native_policy.mjs';
import {readDatabase,sha} from './common.mjs';
import {TOOLS} from '../creator_profile_candidate/policy.mjs';

const ROOT=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const {publicKey,privateKey}=generateKeyPairSync('rsa',{modulusLength:2048});
const foreign=generateKeyPairSync('rsa',{modulusLength:2048});
const nativePolicy=new PinnedNativePolicy({holeaiSource:join(ROOT,'_inspect/holeai'),companySource:join(ROOT,'full_shared_patch/self/src/shared/company.ts')});
const names=TOOLS.map(t=>t.name),scopeRows=[...new Set(TOOLS.map(t=>t.scope))];
const A='agency-a',B='agency-b',U='member-a1',V='member-b2',ACCOUNT='11111111-2222-4333-8444-555555555555';
const deny=(fn,code)=>assert.rejects(fn,e=>e.code===code);
function db(path,fn){const handle=new DatabaseSync(path);try{return fn(handle);}finally{handle.close();}}
function records(path){db(path,d=>d.exec('CREATE TABLE records(kind TEXT NOT NULL,id TEXT NOT NULL,creator_id TEXT NOT NULL,data TEXT NOT NULL,updated_at INTEGER NOT NULL,PRIMARY KEY(kind,id));CREATE INDEX by_creator ON records(kind,creator_id);'));}
function put(path,kind,value,index=''){db(path,d=>d.prepare('INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)').run(kind,value.id,index,JSON.stringify(value),1));}
function fixture(){
  const root=mkdtempSync(join(tmpdir(),'cna-')),hole=join(root,'hole'),self=join(root,'self');
  mkdirSync(join(hole,'tenants',A),{recursive:true});mkdirSync(join(hole,'tenants',B),{recursive:true});
  mkdirSync(join(self,'workspaces',ACCOUNT),{recursive:true});
  const workspace=join(hole,'tenants',A,'workspace.sqlite'),other=join(hole,'tenants',B,'workspace.sqlite'),main=join(hole,'workspace.sqlite');
  for(const path of [workspace,other,main])records(path);
  const now=1800000000,session=sha('fixture native browser session token'),subject=`${A}.${U}`;
  const registry=join(hole,'tenants.json');writeFileSync(registry,JSON.stringify([{id:A,name:'Agency A'},{id:B,name:'Agency B'}]));
  const grants=join(root,'grants.sqlite');db(grants,d=>d.exec('CREATE TABLE grants(id TEXT PRIMARY KEY,subject TEXT NOT NULL,binding TEXT NOT NULL,client_id TEXT NOT NULL,redirect_uri TEXT NOT NULL,resource TEXT NOT NULL,scope TEXT NOT NULL,expires REAL NOT NULL,revoked INTEGER NOT NULL DEFAULT 0);'));
  const config={enabled:true,issuer:'https://connector.example.org/oauth',resource:'https://connector.example.org/mcp',
    max_token_lifetime_seconds:300,public_keys:{fixture:publicKey.export({type:'spki',format:'pem'})},revoked_jti:[],
    holeai_data_root:hole,tenant_registry_path:registry,grant_database:grants,self_data_root:self,
    tenants:{[A]:{id:A,active:true},[B]:{id:B,active:true},main:{id:'main',active:true}},
    clients:{'creator-client':{id:'creator-client',active:true,profile:'creator-v1',scopes:[...scopeRows],allowed_tools:[...names],redirect_uris:['https://chatgpt.com/connector_platform_oauth_redirect']}},
    enrollments:{[subject]:{profile:'creator-v1',active:true,subject,tenant_id:A,user_id:U,native_role:'member',client_ids:['creator-client'],
      scopes:[...scopeRows],allowed_tools:[...names],self_binding:{enabled:true,tenant_id:A,subject,account_id:ACCOUNT}}},
    approved_grants:{g1:{id:'g1',active:true,subject,client_id:'creator-client',scopes:[...scopeRows],allowed_tools:[...names],binding_digest:sha(session),self_account_id:ACCOUNT}}};
  const user={id:U,username:'fixture.member',name:'Member A',role:'member',modes:['chatting','generate','self'],
    teamRole:'manager',permissions:['messages.view','scripts.view','fans.view'],accountIds:['ca'],salt:'PRIVATE-SALT',hash:'PRIVATE-PASSWORD-HASH'};
  put(workspace,'user',user);put(other,'user',{...user,id:V,name:'PRIVATE-OTHER-TENANT'});put(main,'user',{...user,id:'mainown1',role:'owner',name:'PRIVATE-MAIN-OWNER'});
  put(workspace,'session',{id:session,key:session,userId:U,expires:(now+3600)*1000,csrf:'PRIVATE-CSRF'});
  put(workspace,'creator',{id:'ca',name:'Creator A',config:{apiKey:'PRIVATE-KEY'}});put(workspace,'creator',{id:'cb',name:'PRIVATE-OTHER-CREATOR'});
  put(other,'creator',{id:'ca',name:'PRIVATE-OTHER-TENANT-CREATOR'});
  put(workspace,'conversation',{id:'chat-a',creatorId:'ca',fan:{id:'fan-a',name:'Saved fan',apiKey:'PRIVATE-FAN-KEY'}},'ca');
  put(workspace,'conversation',{id:'chat-b',creatorId:'cb',fan:{id:'fan-b',name:'PRIVATE-OTHER-FAN'}},'cb');
  put(workspace,'message',{id:'m1',creatorId:'ca',conversationId:'chat-a',role:'fan',content:'Saved message'},'ca');
  put(workspace,'message',{id:'m2',creatorId:'cb',conversationId:'chat-a',role:'fan',content:'PRIVATE-INCONSISTENT-MESSAGE'},'ca');
  put(workspace,'script',{id:'s1',creatorId:'ca',text:'Saved script'},'ca');
  put(workspace,'script',{id:'s2',creatorId:'cb',text:'PRIVATE-SCRIPT'},'cb');
  put(workspace,'gen_asset',{id:'a1',userId:U,name:'Own image',mime:'image/png',wsUrl:'https://cdn.example.org/PRIVATE-SIGNED-URL'},U);
  put(workspace,'gen_asset',{id:'a2',userId:V,name:'PRIVATE-OTHER-MEDIA'},V);
  put(workspace,'gen_asset',{id:'a3',userId:V,name:'PRIVATE-INCONSISTENT-MEDIA'},U);
  const grant={id:'g1',subject,binding:session,client_id:'creator-client',redirect_uri:config.clients['creator-client'].redirect_uris[0],resource:config.resource,scope:scopeRows.join(' '),expires:now+1800,revoked:0};
  const saveGrant=()=>db(grants,d=>d.prepare('INSERT OR REPLACE INTO grants VALUES(?,?,?,?,?,?,?,?,?)').run(...['id','subject','binding','client_id','redirect_uri','resource','scope','expires','revoked'].map(k=>grant[k])));
  saveGrant();
  const selfRegistry=join(self,'server.sqlite');db(selfRegistry,d=>{d.exec('CREATE TABLE accounts(id TEXT PRIMARY KEY,email TEXT,status TEXT,password_hash TEXT)');d.prepare('INSERT INTO accounts VALUES(?,?,?,?)').run(ACCOUNT,subject.toLowerCase()+'@holeai.sso','active','PRIVATE-SELF-PASSWORD');});
  const personal=join(self,'workspaces',ACCOUNT,'transcendence-os.sqlite');
  db(personal,d=>d.exec('CREATE TABLE workspace_records(id TEXT PRIMARY KEY,data_json TEXT NOT NULL,updated_at TEXT NOT NULL)'));
  const wrappers=[];
  const task=(id,values={},rest={})=>{const w={id:'db_tasks:'+id,databaseId:'db_tasks',recordId:id,values:{id,title:'Task '+id,...values},updatedAt:'2026-10-17T00:00:00Z',...rest};wrappers.push(w);return w;};
  task('t1');task('tc',{title:'PRIVATE-COMPANY',companyScope:'company'});task('ta',{title:'PRIVATE-ARCHIVED'},{archived:true});
  task('tp',{title:'PRIVATE-PROJECT',projectId:'company'});task('tu',{title:'PRIVATE-UNKNOWN-PROJECT',projectId:'unknown'});
  task('t-personal-project',{projectId:'personal'});
  wrappers.push({id:'db_projects:company',databaseId:'db_projects',recordId:'company',values:{id:'company',companyScope:'company'}});
  wrappers.push({id:'db_projects:personal',databaseId:'db_projects',recordId:'personal',values:{id:'personal',title:'Own project'}});
  db(personal,d=>{for(const w of wrappers)d.prepare('INSERT INTO workspace_records VALUES(?,?,?)').run(w.id,JSON.stringify(w),w.updatedAt??'2026-10-17T00:00:00Z');});
  let time=now;
  const resolver=new CreatorNativeResolver({config,nativePolicy,enabled:true,clock:()=>time});
  const claims={iss:config.issuer,aud:config.resource,sub:subject,tenant:A,owner:'Member A',iat:now,exp:now+300,jti:'fixture-jti',grant_id:'g1',scope:grant.scope};
  const token=(changes={},header={},key=privateKey)=>{
    const a=Buffer.from(JSON.stringify({alg:'RS256',kid:'fixture',typ:'JWT',...header})).toString('base64url');
    const b=Buffer.from(JSON.stringify({...claims,...changes})).toString('base64url');
    return 'Bearer '+a+'.'+b+'.'+sign('RSA-SHA256',Buffer.from(a+'.'+b),key).toString('base64url');
  };
  const bearer=token();
  const cleanup=()=>rmSync(root,{recursive:true,force:true});
  return {root,hole,self,workspace,other,main,registry,personal,selfRegistry,grants,config,resolver,user,grant,session,subject,claims,bearer,token,wrappers,
    saveGrant,saveUser:()=>put(workspace,'user',user),tick:n=>time=now+n,cleanup};
}
const run=(name,fn)=>test(name,async()=>{const f=fixture();try{await fn(f);}finally{f.cleanup();}});

run('real current JWT omits client_id; native grant supplies exact client and safe identity',async f=>{
  const c=await f.resolver.current(f.bearer);
  assert.equal(c.identity.client_id,'creator-client');assert.equal(c.identity.subject,f.subject);
  assert.equal(c.store.tenant,A);assert.equal(c.store.readOnly,true);assert.equal(c.store.db,undefined);
  assert.equal(c.user.salt,undefined);assert.equal(c.user.hash,undefined);assert.equal(c.self.account_id,ACCOUNT);
});
run('actual eight-tool profile works from native readonly stores without private metadata',async f=>{
  const p=await f.resolver.profile(f.bearer),definitions=await p.definitions();assert.equal(definitions.length,8);
  const outputs=[await p.call('creator_profile_context'),await p.call('chatting_creators'),
    await p.call('chatting_conversation_detail',{creator_id:'ca',conversation_id:'chat-a'}),await p.call('chatting_scripts',{creator_id:'ca'}),
    await p.call('creator_asset_index'),await p.call('creator_personal_tasks')];
  assert.ok(!JSON.stringify(outputs).includes('PRIVATE-'));
  assert.deepEqual(outputs[1].data.items.map(x=>x.id),['ca']);assert.equal(outputs[2].data.messages.items.length,1);
  assert.deepEqual(outputs[4].data.items.map(x=>x.id),['a1']);assert.equal(outputs[5].data.items.length,2);
});
run('JWT signature issuer resource expiry maximum lifetime key and alg failures reject',async f=>{
  for(const token of [f.token({}, {},foreign.privateKey),f.token({iss:'https://other.example.org'}),f.token({aud:'https://other.example.org'}),
    f.token({exp:f.claims.iat}),f.token({exp:f.claims.iat+301}),f.token({iat:f.claims.iat+30}),f.token({}, {alg:'HS256'}),
    f.token({}, {kid:'missing'}),f.token({}, {jku:'https://untrusted.example.org'}),f.token({nbf:f.claims.iat+1})])await deny(()=>f.resolver.current(token),'invalid_token');
});
run('revoked jti unknown enrollment and disabled resolver have no fallback',async f=>{
  f.config.revoked_jti.push('fixture-jti');await deny(()=>f.resolver.current(f.bearer),'invalid_token');
  f.config.revoked_jti=[];f.config.enrollments[f.subject].active=false;await deny(()=>f.resolver.current(f.bearer),'enrollment_required');
  f.resolver.enabled=false;await deny(()=>f.resolver.current(f.bearer),'creator_native_authority_disabled');
});
run('signed tenant subject membership mapping never selects another DB',async f=>{
  await deny(()=>f.resolver.current(f.token({tenant:B})),'enrollment_required');
  await deny(()=>f.resolver.current(f.token({sub:`${B}.${V}`,tenant:B})),'enrollment_required');
  f.config.enrollments[f.subject].user_id=V;await deny(()=>f.resolver.current(f.bearer),'enrollment_required');
});
run('actual grant subject session binding resource expiry and revocation rechecked',async f=>{
  for(const [key,value] of [['subject',`${A}.${V}`],['binding',sha('different fixture session')],['resource','https://other.example.org'],['expires',f.claims.iat-1],['revoked',1]]){
    const before=f.grant[key];f.grant[key]=value;f.saveGrant();await deny(()=>f.resolver.current(f.bearer),'native_grant_revoked');f.grant[key]=before;f.saveGrant();
  }
});
run('grant client authoritative; mismatched token client azp callback or approval rejects',async f=>{
  await deny(()=>f.resolver.current(f.token({client_id:'other-client'})),'native_client_binding_mismatch');
  await deny(()=>f.resolver.current(f.token({azp:'other-client'})),'native_client_binding_mismatch');
  f.grant.client_id='other-client';f.saveGrant();await deny(()=>f.resolver.current(f.bearer),'native_client_binding_mismatch');
  f.grant.client_id='creator-client';f.grant.redirect_uri='https://chatgpt.com/other';f.saveGrant();await deny(()=>f.resolver.current(f.bearer),'native_client_binding_mismatch');
});
run('exact approved grant and token scope cannot widen enrollment or client ceiling',async f=>{
  await deny(()=>f.resolver.current(f.token({scope:f.grant.scope+' marketing.read'})),'native_grant_scope_mismatch');
  f.config.approved_grants.g1.scopes=['profile.read'];await deny(()=>f.resolver.current(f.bearer),'native_grant_scope_mismatch');
});
run('tool lists have four independent exact grant enrollment client and native bounds',async f=>{
  f.config.approved_grants.g1.allowed_tools=['creator_profile_context'];
  const p=await f.resolver.profile(f.bearer);assert.deepEqual((await p.definitions()).map(t=>t.name),['creator_profile_context']);
  const c=await f.resolver.current(f.bearer);assert.throws(()=>c.store.all('creator'),e=>e.code==='exact_tool_not_granted');
  f.config.approved_grants.g1.allowed_tools=['*'];await deny(()=>f.resolver.current(f.bearer),'approved_policy_shape_invalid');
});
run('native disable removed role logout expiry applies next call',async f=>{
  for(const key of ['disabled','removed']){f.user[key]=true;f.saveUser();await deny(()=>f.resolver.current(f.bearer),'native_session_or_user_revoked');delete f.user[key];f.saveUser();}
  f.user.role='owner';f.saveUser();await deny(()=>f.resolver.current(f.bearer),'native_role_changed');f.user.role='member';f.saveUser();
  db(f.workspace,d=>d.prepare("DELETE FROM records WHERE kind='session'").run());await deny(()=>f.resolver.current(f.bearer),'native_session_or_user_revoked');
});
run('native session belongs to exact user and never falls back to first member',async f=>{
  put(f.workspace,'session',{id:f.session,userId:V,expires:(f.claims.iat+3600)*1000});await deny(()=>f.resolver.current(f.bearer),'native_session_subject_mismatch');
  put(f.workspace,'session',{id:f.session,expires:(f.claims.iat+3600)*1000});await deny(()=>f.resolver.current(f.bearer),'native_session_subject_mismatch');
});
run('tenant shutdown removal and approved enrollment revocation are current',async f=>{
  writeFileSync(f.registry,JSON.stringify([{id:A,disabled:true}]));await deny(()=>f.resolver.current(f.bearer),'native_tenant_revoked');
  writeFileSync(f.registry,'[]');await deny(()=>f.resolver.current(f.bearer),'native_tenant_revoked');
  f.config.tenants[A].active=false;await deny(()=>f.resolver.current(f.bearer),'tenant_not_enrolled');
});
run('agency owner sees only its own native tenant; main platform owner excluded',async f=>{
  f.user.role='owner';f.user.accountIds=[];f.saveUser();f.config.enrollments[f.subject].native_role='owner';
  const p=await f.resolver.profile(f.bearer),out=await p.call('creator_profile_context');assert.equal(out.data.tenant_role,'agency_workspace_owner');
  assert.equal(out.data.production.fallback_to_main_owner_key,false);
  const e=f.config.enrollments[f.subject],g=f.config.approved_grants.g1;
  e.subject='main.mainown1';e.tenant_id='main';e.user_id='mainown1';f.config.enrollments[e.subject]=e;g.subject=e.subject;
  f.grant.subject=e.subject;f.saveGrant();put(f.main,'session',{id:f.session,userId:'mainown1',expires:(f.claims.iat+3600)*1000});
  await deny(()=>f.resolver.current(f.token({sub:e.subject,tenant:'main'})),'platform_owner_profile_separate');
});
run('mode removal narrows definitions and current facade before a data read',async f=>{
  const p=await f.resolver.profile(f.bearer),c=await f.resolver.current(f.bearer);
  f.user.modes=['self'];f.saveUser();assert.equal((await p.definitions()).length,2);
  assert.throws(()=>c.store.all('gen_asset',U),e=>e.code==='exact_tool_not_granted');
  assert.throws(()=>c.store.all('conversation','ca'),e=>e.code==='exact_tool_not_granted');
});
run('creator membership and route permission refreshed inside old facade',async f=>{
  const c=await f.resolver.current(f.bearer);f.user.accountIds=['cb'];f.saveUser();
  assert.throws(()=>c.store.all('conversation','ca'),e=>e.code==='native_creator_not_permitted');
  assert.deepEqual(c.store.all('creator').map(x=>x.id),['cb']);
  f.user.permissions=['messages.view'];f.saveUser();assert.throws(()=>c.store.all('script','cb'),e=>e.code==='native_access_revoked');
});
run('empty native assignment gives current own tenant creators only',async f=>{
  f.user.accountIds=[];f.saveUser();const p=await f.resolver.profile(f.bearer);
  assert.deepEqual((await p.call('chatting_creators')).data.items.map(x=>x.id),['ca','cb']);
  assert.equal((await p.call('chatting_conversations',{creator_id:'ca'})).data.items[0].id,'chat-a');
});
run('fixed Store facade denies unindexed media and secret session or SQL kinds',async f=>{
  const c=await f.resolver.current(f.bearer);
  for(const kind of ['secret','user','session','device_token','provider','SELECT * FROM records'])assert.throws(()=>c.store.all(kind),e=>e.code==='unknown_native_kind');
  assert.throws(()=>c.store.all('gen_asset'),e=>e.code==='native_owner_index_required');
  assert.throws(()=>c.store.all('gen_asset',V),e=>e.code==='native_owner_index_required');
  assert.equal(c.store.put,undefined);assert.equal(c.store.db,undefined);
  assert.deepEqual(c.store.all('gen_asset',U).map(x=>x.id),['a1']);
});
run('verified native Self mapping yields exact native wrapper SHA and excludes Company projects',async f=>{
  const c=await f.resolver.current(f.bearer),rows=await c.self.listSaved();
  assert.deepEqual(rows.map(x=>x.values.id).sort(),['t-personal-project','t1']);
  assert.equal(rows.find(x=>x.values.id==='t1').revision,sha(JSON.stringify(f.wrappers[0])));
  assert.equal(c.self.tenant_id,A);assert.equal(c.self.subject,f.subject);
});
run('missing disabled foreign Self mapping holds Self but other safe reads survive',async f=>{
  db(f.selfRegistry,d=>d.prepare('UPDATE accounts SET email=?').run('different.person@holeai.sso'));
  const c=await f.resolver.current(f.bearer);assert.equal(c.self,undefined);assert.equal(c.identity.self_account_id,undefined);
  const p=await f.resolver.profile(f.bearer);assert.equal((await p.definitions()).length,7);
  assert.equal((await p.call('chatting_creators')).data.items[0].id,'ca');
  await deny(()=>p.call('creator_personal_tasks'),'tool_not_permitted');
});
run('Self account status and approved grant account binding are rechecked without account creation',async f=>{
  const c=await f.resolver.current(f.bearer);db(f.selfRegistry,d=>d.prepare("UPDATE accounts SET status='disabled'").run());
  await deny(()=>c.self.listSaved(),'self_mapping_unverified');
  assert.equal((await f.resolver.current(f.bearer)).self,undefined);
  db(f.selfRegistry,d=>d.prepare("UPDATE accounts SET status='active'").run());f.config.approved_grants.g1.self_account_id='22222222-2222-4333-8444-555555555555';
  assert.equal((await f.resolver.current(f.bearer)).self,undefined);
});
run('role-aware consent preview narrows explicit registered read scopes without a grant write',async f=>{
  f.user.modes=['self'];f.saveUser();const before=readFileSync(f.grants);
  const p=await f.resolver.consentPreview(f.bearer,scopeRows);
  assert.deepEqual(p.granted_scopes.sort(),['profile.read','self.read']);assert.equal(p.grants_created,0);assert.equal(p.current_token_upgraded,false);
  assert.deepEqual(readFileSync(f.grants),before);
});
run('role upgrade does not widen exact prior granted scopes or tool receipt',async f=>{
  f.grant.scope='profile.read';f.saveGrant();const token=f.token({scope:'profile.read'});
  const p=await f.resolver.profile(token);assert.deepEqual((await p.definitions()).map(t=>t.name),['creator_profile_context']);
  f.user.role='owner';f.saveUser();f.config.enrollments[f.subject].native_role='owner';
  assert.deepEqual((await p.definitions()).map(t=>t.name),['creator_profile_context']);
});
run('readOnly SQLite rejects mutation and all native data bytes stay identical',async f=>{
  assert.throws(()=>readDatabase(f.workspace,d=>d.exec('DELETE FROM records')));
  const paths=[f.workspace,f.other,f.main,f.grants,f.selfRegistry,f.personal,f.registry],before=paths.map(p=>readFileSync(p));
  const p=await f.resolver.profile(f.bearer);for(const t of TOOLS){
    const args=t.operation==='conversation'?{creator_id:'ca',conversation_id:'chat-a'}:t.operation==='conversations'||t.operation==='scripts'?{creator_id:'ca'}:t.operation==='asset'?{asset_id:'a1'}:{};
    await p.call(t.name,args);
  }
  assert.deepEqual(paths.map(p=>readFileSync(p)),before);
});
run('unprovisioned path and missing schemas never create a database directory or table',async f=>{
  f.config.grant_database=join(f.root,'missing','grants.sqlite');await deny(()=>f.resolver.current(f.bearer),'native_store_unavailable');
  assert.throws(()=>readFileSync(f.config.grant_database));
});
run('source pin mismatch fails before saved business reads',async f=>{
  const copy=join(f.root,'accounts.ts');copyFileSync(join(ROOT,'_inspect/holeai/server/accounts.ts'),copy);writeFileSync(copy,readFileSync(copy,'utf8')+'\n// changed source\n');
  const loader=new PinnedNativePolicy({holeaiSource:join(ROOT,'_inspect/holeai'),companySource:join(ROOT,'full_shared_patch/self/src/shared/company.ts')});loader.paths.accounts=copy;
  f.resolver.policyLoader=loader;await deny(()=>f.resolver.current(f.bearer),'native_policy_source_changed');
});

run('session expiry token expiry and approved grant disable are independent checks',async f=>{
  put(f.workspace,'session',{id:f.session,userId:U,expires:(f.claims.iat-1)*1000});
  await deny(()=>f.resolver.current(f.bearer),'native_session_or_user_revoked');
  put(f.workspace,'session',{id:f.session,userId:U,expires:(f.claims.iat+3600)*1000});
  f.config.approved_grants.g1.active=false;await deny(()=>f.resolver.current(f.bearer),'exact_grant_not_enrolled');
  f.config.approved_grants.g1.active=true;f.tick(301);await deny(()=>f.resolver.current(f.bearer),'invalid_token');
});
run('a private key configuration or nonsigned bearer never acts as a public key',async f=>{
  await deny(()=>f.resolver.current('Bearer '+Buffer.from('not.a.signed.token').toString('base64url')),'invalid_token');
  f.config.public_keys.fixture=privateKey.export({type:'pkcs8',format:'pem'});await deny(()=>f.resolver.current(f.bearer),'invalid_token');
});
run('missing Self workspace schema holds personal read without bootstrap or migrations',async f=>{
  db(f.personal,d=>d.exec('DROP TABLE workspace_records'));
  const before=readFileSync(f.personal),c=await f.resolver.current(f.bearer);
  assert.equal(c.self,undefined);assert.deepEqual(readFileSync(f.personal),before);
  assert.equal((await (await f.resolver.profile(f.bearer)).definitions()).length,7);
});
run('bounded saved stores fail explicitly rather than materializing unlimited or unknown fields',async f=>{
  put(f.workspace,'script',{id:'large',creatorId:'ca',text:'x'.repeat(262145)},'ca');
  const c=await f.resolver.current(f.bearer);assert.throws(()=>c.store.all('script','ca'),e=>e.code==='native_saved_value_bound');
});
run('aggregate saved row admission precedes private JSON materialization in one read snapshot',async f=>{
  db(f.workspace,d=>{
    const statement=d.prepare('INSERT INTO records VALUES(?,?,?,?,?)');
    for(let n=0;n<19;n++){const row={id:'bulk-'+n,creatorId:'ca',text:'x'.repeat(240000)};statement.run('script',row.id,'ca',JSON.stringify(row),1);}
  });
  const c=await f.resolver.current(f.bearer);assert.throws(()=>c.store.all('script','ca'),e=>e.code==='native_saved_store_bound');
});
run('record column identity and body identity must agree before projection',async f=>{
  db(f.workspace,d=>d.prepare("UPDATE records SET data=? WHERE kind='gen_asset' AND id='a1'").run(JSON.stringify({id:'foreign',userId:U,name:'PRIVATE-MISMATCH'})));
  const c=await f.resolver.current(f.bearer);assert.throws(()=>c.store.all('gen_asset',U),e=>e.code==='native_record_identity_invalid');
});
run('duplicate native tenant entries cannot resolve to an arbitrary membership',async f=>{
  writeFileSync(f.registry,JSON.stringify([{id:A},{id:A,disabled:true}]));await deny(()=>f.resolver.current(f.bearer),'native_tenant_revoked');
});
run('separate writer context requires new scope flag and exact writer/account enrollment',async f=>{
  const ws='creator.self.tasks.write',tool='creator_personal_task_detail';
  for(const target of [f.config.clients['creator-client'],f.config.enrollments[f.subject],f.config.approved_grants.g1]){
    target.scopes.push(ws);target.allowed_tools.push(tool);
  }
  f.grant.scope+=' '+ws;f.saveGrant();const token=f.token({scope:f.grant.scope});
  await deny(()=>f.resolver.current(token),'creator_scope_not_reviewed');
  f.config.enable_creator_writer_context=true;await deny(()=>f.resolver.current(token),'writer_context_enrollment_required');
  f.config.enrollments[f.subject].personal_self_writer={enabled:true,version:'personal-tasks-v1',tenant_id:A,subject:f.subject,account_id:ACCOUNT,allowed_tools:[tool]};
  const c=await f.resolver.current(token);assert.ok(c.identity.scopes.includes(ws));assert.ok(c.identity.allowed_tools.includes(tool));
  assert.equal(c.self.tenant_id,A);assert.equal(c.self.account_id,ACCOUNT);
  // This resolver adds no writer to the eight-read CreatorProfile catalog.
  assert.ok(!(await (await f.resolver.profile(token)).definitions()).some(t=>t.name===tool));
});


export {fixture};
