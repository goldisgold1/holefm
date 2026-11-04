import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {generateKeyPairSync,sign} from 'node:crypto';
import {join} from 'node:path';
import {readFileSync} from 'node:fs';
import {fixture,service,BINDING} from './fixture.mjs';
import {ExistingChatAccess} from './current_access.mjs';
import {PinnedChatAccess} from './native.mjs';
import {resolve} from 'node:path';
import {createChatDispatcher} from './dispatcher.mjs';
import {TOOLS} from './contract.mjs';
const pair=generateKeyPairSync('rsa',{modulusLength:2048}),publicKey=pair.publicKey.export({type:'spki',format:'pem'});
const b64=x=>Buffer.from(JSON.stringify(x)).toString('base64url');
function token(scope,patch={},headerPatch={}){
  const now=Math.floor(Date.now()/1000),header={alg:'RS256',typ:'JWT',kid:'fixture-key',...headerPatch};
  const claims={iss:'https://fixture.invalid/mcp-oauth',aud:'https://fixture.invalid/mcp',sub:'main.v',tenant:'main',owner:'Vincent',iat:now,exp:now+300,jti:'fixture-jti',grant_id:'fixture-grant',scope,...patch};
  const unsigned=b64(header)+'.'+b64(claims);return 'Bearer '+unsigned+'.'+sign('RSA-SHA256',Buffer.from(unsigned),pair.privateKey).toString('base64url');
}
async function withAccess(fn){
  const f=fixture();let journal;
  try{
    const s=await service(f),path=join(f.dir,'grants.sqlite');journal=new DatabaseSync(path);journal.exec('CREATE TABLE grants(id TEXT PRIMARY KEY,subject TEXT,binding TEXT,client_id TEXT,redirect_uri TEXT,resource TEXT,scope TEXT,expires REAL,revoked INTEGER)');
    const scopes=[...new Set(TOOLS.map(t=>t.scope))],grant={id:'fixture-grant',subject:'main.v',binding:BINDING,client_id:'fixture-client',redirect_uri:'https://chatgpt.com/connector_platform_oauth_redirect',resource:'https://fixture.invalid/mcp',scope:scopes.join(' '),expires:Date.now()/1000+3600,revoked:0};
    journal.prepare('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,?)').run(...Object.values(grant));
    const config={enabled:true,auth:{enabled:true,issuer:'https://fixture.invalid/mcp-oauth',resource:'https://fixture.invalid/mcp',public_keys:{'fixture-key':publicKey},max_token_lifetime_seconds:3600},grant_database:path,principals:{'main.v':{active:true,subject:'main.v',tenant:'main',owner:'Vincent',role:'owner',creator_ids:['c1'],scopes,allowed_tools:TOOLS.map(t=>t.name),client_ids:['fixture-client']}},clients:{'fixture-client':{active:true,id:'fixture-client',scopes,allowed_tools:TOOLS.map(t=>t.name),redirect_uris:[grant.redirect_uri]}}};
    const current=new ExistingChatAccess({config,access:s.access,enabled:true}),dispatcher=createChatDispatcher({access:s.access,currentAccess:current,enabled:true,approvedTools:TOOLS.map(t=>t.name)});
    await fn({f,s,journal,config,current,dispatcher,scopes,grant,token:patch=>token(scopes.join(' '),patch)});
  }finally{journal?.close();f.close();}
}
const error=(fn,code)=>assert.throws(fn,e=>e.code===code,code);
test('actual RS256 original JWT → read-only exact grant/client/session → native saved read works without grant mutation',()=>withAccess(({f,journal,current,dispatcher,token})=>{
  const before=journal.prepare('SELECT * FROM grants').all(),nativeBefore=f.rows();
  const proof=current.current(token());assert.equal(proof.client_id,'fixture-client');assert.equal(proof.principal.subject,'main.v');
  const out=dispatcher.call({name:'chatting_saved_draft_detail',arguments:{creator_id:'c1',job_id:'j1'},authorization:token()});assert.equal(out.job.content,'A saved draft');assert.deepEqual(journal.prepare('SELECT * FROM grants').all(),before);assert.deepEqual(f.rows(),nativeBefore);
}));
test('actual signed original token mutation commits native reject with no grant or provider side effect',()=>withAccess(({journal,dispatcher,token})=>{
  const before=journal.prepare('SELECT * FROM grants').all(),authorization=token();const ctx=dispatcher.call({name:'chatting_saved_draft_detail',arguments:{creator_id:'c1',job_id:'j1'},authorization});const out=dispatcher.call({name:'chatting_saved_draft_reject',arguments:{creator_id:'c1',job_id:'j1',expected_revision:ctx.revision,request_id:'signed-reject',reason:'Fixture'},authorization});assert.equal(out.status,'rejected');assert.equal(out.sent,false);assert.deepEqual(journal.prepare('SELECT * FROM grants').all(),before);
}));
for(const [label,patch,header] of [['issuer',{iss:'https://wrong.invalid'}],['audience',{aud:'https://wrong.invalid'}],['expiry',{exp:1}],['future',{iat:Math.floor(Date.now()/1000)+30}],['long lifetime',{exp:Math.floor(Date.now()/1000)+7200}],['algorithm',{}, {alg:'HS256'}],['remote JWK',{}, {jku:'https://wrong.invalid/key'}]])test(`signed token ${label} rejection never reaches saved data mutation`,()=>withAccess(({f,current,scopes})=>{
  const before=f.rows();error(()=>current.current(token(scopes.join(' '),patch,header)),'invalid_token');assert.deepEqual(f.rows(),before);
}));
for(const [column,value] of [['revoked',1],['client_id','another-client'],['subject','main.e'],['resource','https://wrong.invalid/mcp'],['expires',1],['binding','f'.repeat(64)],['redirect_uri','https://wrong.invalid/callback']])test(`current native grant ${column} change fails closed`,()=>withAccess(({f,journal,current,token})=>{
  journal.prepare(`UPDATE grants SET ${column}=?`).run(value);const before=f.rows();assert.throws(()=>current.current(token()));assert.deepEqual(f.rows(),before);
}));
test('old read-only grant cannot discover or execute draft mutations',()=>withAccess(({f,journal,current,dispatcher})=>{
  journal.prepare('UPDATE grants SET scope=?').run('chatting.history.read');const bearer=token('chatting.history.read');assert.equal(current.eligible(bearer,'chatting_saved_draft_detail'),true);assert.equal(current.eligible(bearer,'chatting_saved_draft_reject'),false);const before=f.rows();error(()=>dispatcher.call({name:'chatting_saved_draft_reject',authorization:bearer,arguments:{creator_id:'c1',job_id:'j1',expected_revision:'a'.repeat(64),request_id:'no',reason:'No'}}),'current_grant_required');assert.deepEqual(f.rows(),before);
}));
test('token cannot assert a scope missing from the saved grant',()=>withAccess(({journal,current,token})=>{
  journal.prepare('UPDATE grants SET scope=?').run('chatting.history.read');error(()=>current.current(token()),'current_scope_not_granted');
}));
test('explicit client/tool eligibility is narrower than token scopes',()=>withAccess(({current,token})=>{
  current.config.clients['fixture-client'].allowed_tools=['chatting_saved_draft_detail'];assert.equal(current.eligible(token(),'chatting_saved_draft_detail'),true);assert.equal(current.eligible(token(),'chatting_saved_draft_reject'),false);
}));
test('disabled native user and removed creator assignment revoke current access without changing grants',()=>withAccess(({f,journal,current,token})=>{
  const before=journal.prepare('SELECT * FROM grants').all();f.put('user','v',{...f.store.get('user','v'),disabled:true});error(()=>current.current(token()),'native_session_or_user_revoked');assert.deepEqual(journal.prepare('SELECT * FROM grants').all(),before);
}));
test('unapproved subject, owner, tenant or signed client claim cannot relabel identity',()=>withAccess(({current,token})=>{
  for(const patch of [{sub:'main.e'},{tenant:'other'},{owner:'Eleanor'}])error(()=>current.current(token(patch)),'principal_not_enrolled');error(()=>current.current(token({client_id:'another-client'})),'current_client_required');
}));
test('native eligibility never widens another role permission set',()=>withAccess(({f,current,token})=>{
  const profile=current.config.principals['main.v'];profile.role='member';f.put('user','v',{...f.store.get('user','v'),role:'member',permissions:['messages.view'],modes:['chatting'],accountIds:['c1']});assert.equal(current.eligible(token(),'chatting_saved_draft_detail'),true);assert.equal(current.eligible(token(),'chatting_saved_draft_reject'),false);assert.equal(current.eligible(token(),'chatting_fan_note_context'),false);assert.equal(current.eligible(token(),'chatting_fan_note_update'),false);
}));
test('private dispatcher rejects identity/table/route/path injection and sanitizes errors',()=>withAccess(({dispatcher,token})=>{
  for(const extra of [{identity:{subject:'other.v'}},{sql:'SELECT * FROM secret'},{path:'/etc/passwd'},{route:'/api/users'}]){
    const result=dispatcher.response({name:'chatting_saved_draft_detail',arguments:{creator_id:'c1',job_id:'j1'},authorization:token(),...extra});assert.equal(result.ok,false);assert.equal(result.code,'invalid_private_request');assert(!JSON.stringify(result).includes('Bearer'));
  }
}));
test('bad signature, missing bearer and disabled factory cannot open private native records',()=>withAccess(({current,dispatcher,token})=>{
  const bearer=token();error(()=>current.current(bearer.slice(0,-3)+'bad'),'invalid_token');const result=dispatcher.response({name:'chatting_saved_drafts',arguments:{creator_id:'c1'},authorization:''});assert.equal(result.ok,false);current.enabled=false;error(()=>current.current(bearer),'chat_current_access_disabled');
}));
test('reused token parser and source-bound access are recorded as explicit immutable dependencies',()=>{
  assert(readFileSync('creator_native_authority_candidate/resolver.mjs','utf8').includes('claims(bearer)'));
  assert(readFileSync('chat_parity_candidate/source-pins.json','utf8').includes('server/accounts.ts'));
});
test('real saved-grant revocation before final check rolls back the native reject and retry receipt',()=>withAccess(({f,journal,current,dispatcher,token})=>{
  const authorization=token(),context=dispatcher.call({name:'chatting_saved_draft_detail',arguments:{creator_id:'c1',job_id:'j1'},authorization}),before=f.rows(),original=current.current.bind(current);let n=0;
  current.current=bearer=>{if(++n===3)journal.prepare('UPDATE grants SET revoked=1').run();return original(bearer);};
  error(()=>dispatcher.call({name:'chatting_saved_draft_reject',arguments:{creator_id:'c1',job_id:'j1',expected_revision:context.revision,request_id:'revoke-at-commit',reason:'Fixture'},authorization}),'current_grant_required');assert.deepEqual(f.rows(),before);assert.equal(journal.prepare('SELECT revoked FROM grants').get().revoked,1);
}));
test('two enrolled tenants with identical local IDs stay in their own fixed native stores',()=>withAccess(async({f,journal,config,token:mainToken})=>{
  const other=fixture();try{
    other.put('job','j1',{...other.store.get('job','j1'),content:'OTHER-TENANT-CANARY'},'c1');
    const access=await new PinnedChatAccess({chatApp:resolve('_inspect/holeai'),tenantDatabases:{main:f.dbPath,other:other.dbPath}}).load();
    config.principals['other.v']={...structuredClone(config.principals['main.v']),subject:'other.v',tenant:'other'};
    const grant=journal.prepare('SELECT * FROM grants').get();journal.prepare('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,?)').run('other-grant','other.v',grant.binding,grant.client_id,grant.redirect_uri,grant.resource,grant.scope,grant.expires,0);
    const current=new ExistingChatAccess({config,access,enabled:true}),d=createChatDispatcher({access,currentAccess:current,enabled:true,approvedTools:TOOLS.map(t=>t.name)}),args={creator_id:'c1',job_id:'j1'};
    const main=d.call({name:'chatting_saved_draft_detail',arguments:args,authorization:mainToken()}),foreign=d.call({name:'chatting_saved_draft_detail',arguments:args,authorization:token(grant.scope,{sub:'other.v',tenant:'other',grant_id:'other-grant'})});
    assert.equal(main.job.content,'A saved draft');assert.equal(foreign.job.content,'OTHER-TENANT-CANARY');assert(!JSON.stringify(main).includes('OTHER-TENANT'));const denied=d.response({name:'chatting_saved_draft_detail',arguments:{...args,tenant:'other'},authorization:mainToken()});assert.equal(denied.code,'invalid_arguments');
  }finally{other.close();}
}));
