import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {resolve} from 'node:path';
import {copyFileSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {fixture,service,BINDING} from './fixture.mjs';
import {ChatParityService} from './service.mjs';
import {PinnedChatAccess} from './native.mjs';
import {TOOLS} from './contract.mjs';
let networkCalls=0;globalThis.fetch=()=>{networkCalls++;throw new Error('No fixture network');};
const err=(fn,code)=>assert.throws(fn,e=>e.code===code,code);
const D={creator_id:'c1',job_id:'j1'},F={creator_id:'c1',fan_id:'fan1'};
const edit=(rev,request_id='req1')=>({expected_revision:rev,request_id,reason:'Explicit fixture request'});
const withFixture=async fn=>{const f=fixture();try{await fn(f,await service(f));}finally{f.close();}};
const detail=s=>s.call('chatting_saved_draft_detail',D);
const note=s=>s.call('chatting_fan_note_context',F);
test('all three reads use saved native data, exact revisions and distinct freshness without mutation',()=>withFixture((f,s)=>{
  const before=f.rows();for(const [name,args] of [['chatting_saved_drafts',{creator_id:'c1'}],['chatting_saved_draft_detail',D],['chatting_fan_note_context',F]]){
    const out=s.call(name,args);assert.equal(out._freshness.provider_refresh_performed,false);assert.equal(out._freshness.provider_observed_at,null);assert(!JSON.stringify(out).includes('NEVER-'));assert(!JSON.stringify(out).includes('OUTSIDE-'));
  }
  assert.deepEqual(f.rows(),before);assert.equal(networkCalls,0);assert.equal(detail(s).job.content,'A saved draft');assert.equal(note(s).conversations.length,2);
}));
test('native reject preserves content, manual fields, all messages and existing history',()=>withFixture((f,s)=>{
  const before=f.store.get('job','j1'),messages=f.count('message'),rev=detail(s).revision;
  const out=s.call('chatting_saved_draft_reject',{...D,...edit(rev)}),after=f.store.get('job','j1');
  assert.equal(out.status,'rejected');assert.equal(out.sent,false);assert.equal(out.provider_action_performed,false);assert.deepEqual(after,{...before,status:'rejected'});assert.equal(f.count('message'),messages);assert.equal(f.count('mcp_chat_receipt'),1);assert.equal(f.count('audit'),2);assert(f.store.get('audit','before'));
}));
test('exact retry returns its committed result without repeated mutation or audit',()=>withFixture((f,s)=>{
  const args={...D,...edit(detail(s).revision)};const first=s.call('chatting_saved_draft_reject',args),rows=f.rows(),second=s.call('chatting_saved_draft_reject',args);assert.equal(first.replayed,false);assert.equal(second.replayed,true);assert.equal(second.revision,first.revision);assert.deepEqual(f.rows(),rows);
}));
test('same idempotency key with another payload or another operation conflicts',()=>withFixture((f,s)=>{
  const args={...D,...edit(detail(s).revision)};s.call('chatting_saved_draft_reject',args);err(()=>s.call('chatting_saved_draft_reject',{...args,reason:'Changed'}),'idempotency_conflict');err(()=>s.call('chatting_fan_note_update',{...F,note:'New',...edit(note(s).revision)}),'idempotency_conflict');
}));
test('stale expected draft revision rejects without writes',()=>withFixture((f,s)=>{
  const before=f.rows();err(()=>s.call('chatting_saved_draft_reject',{...D,...edit('0'.repeat(64))}),'revision_conflict');assert.deepEqual(f.rows(),before);
}));
for(const status of ['pending','generating','queued','scheduled','sent','failed','cancelled','rejected'])test(`draft state ${status} cannot be rejected through this narrow tool`,()=>withFixture((f,s)=>{
  f.put('job','j1',{...f.store.get('job','j1'),status},'c1');const before=f.rows();err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(detail(s).revision)}),'draft_not_review_ready');assert.deepEqual(f.rows(),before);
}));
test('automatic-mode ready drafts are not presented as rejectable review drafts',()=>withFixture((f,s)=>{
  f.put('conversation','conv1',{...f.store.get('conversation','conv1'),mode:'auto'},'c1');assert.equal(detail(s).reject_available,false);err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(detail(s).revision)}),'draft_not_review_ready');
}));
test('native fan note touches matching local conversations only and preserves all manual/history fields',()=>withFixture((f,s)=>{
  const before=f.store.get('conversation','conv1'),outside=f.store.get('conversation','conv2');const out=s.call('chatting_fan_note_update',{...F,note:'  Team update  ',...edit(note(s).revision)});
  const after=f.store.get('conversation','conv1');assert.equal(after.fan.note,'Team update');assert.equal(after.revision,before.revision+1);assert.equal(after.fan.manualFlag,'keep');assert.deepEqual(after.history,before.history);assert.deepEqual(after.manual,before.manual);assert.equal(f.store.get('fan_note','c1:fan1').manualFlag,'preserve');assert.equal(f.store.get('conversation','conv1b').fan.note,'Team update');assert.deepEqual(f.store.get('conversation','conv2'),outside);assert.equal(out.updated_conversations,2);assert.equal(f.count('message'),1);
}));
test('native empty note clears only note field and retains other fan fields',()=>withFixture((f,s)=>{
  s.call('chatting_fan_note_update',{...F,note:'   ',...edit(note(s).revision)});assert.equal(f.store.get('conversation','conv1').fan.note,undefined);assert.equal(f.store.get('fan_note','c1:fan1').note,'');assert.equal(f.store.get('conversation','conv1').fan.spentUsd,42);
}));
test('nickname uses exact native trim/revision behavior and preserves second conversation',()=>withFixture((f,s)=>{
  const c=note(s).conversations.find(c=>c.id==='conv1');const before=f.store.get('conversation','conv1');s.call('chatting_fan_nickname_update',{creator_id:'c1',conversation_id:c.id,nickname:'  New nickname  ',...edit(c.nickname_revision)});const after=f.store.get('conversation','conv1');assert.deepEqual(after,{...before,fan:{...before.fan,nickname:'New nickname'},revision:before.revision+1});assert.equal(f.store.get('conversation','conv1b').fan.nickname,'Second nickname');
}));
test('old fan revision includes all matching conversations and current saved note',()=>withFixture((f,s)=>{
  const revision=note(s).revision;f.put('conversation','conv1b',{...f.store.get('conversation','conv1b'),manualNew:'New human edit'},'c1');err(()=>s.call('chatting_fan_note_update',{...F,note:'Override',...edit(revision)}),'revision_conflict');
}));
test('unknown provider-only fan cannot create a note or spoof membership',()=>withFixture((f,s)=>{
  const before=f.rows();err(()=>s.call('chatting_fan_note_context',{...F,fan_id:'provider-only'}),'not_found');err(()=>s.call('chatting_fan_note_update',{...F,fan_id:'provider-only',note:'No',...edit('a'.repeat(64))}),'not_found');assert.deepEqual(f.rows(),before);
}));
test('cross-creator source IDs fail without exposing another conversation or draft',()=>withFixture((f,s)=>{
  for(const [name,args] of [['chatting_saved_draft_detail',{...D,job_id:'j2'}],['chatting_fan_note_context',{...F,fan_id:'fan2'}],['chatting_fan_nickname_update',{creator_id:'c1',conversation_id:'conv2',nickname:'No',...edit('a'.repeat(64))}]])err(()=>s.call(name,args),'not_found');err(()=>s.call('chatting_saved_drafts',{creator_id:'c2'}),'current_grant_required');
}));
test('private Self, arbitrary SQL/routes/files/tenant/URL are absent and invalid fields fail before reads',()=>withFixture((f,s)=>{
  for(const name of ['sql.query','self_task_detail','chatting_send','chatting_saved_draft_approve'])err(()=>s.call(name,{}),'unknown_operation');for(const patch of [{tenant:'other'},{path:'/etc/passwd'},{sql:'select * from secret'},{url:'https://example.com'},{route:'/api/users'}])err(()=>s.call('chatting_saved_drafts',{creator_id:'c1',...patch}),'invalid_arguments');
}));
test('bounds, types, malformed revision and extra write fields fail strictly',()=>withFixture((f,s)=>{
  for(const patch of [{limit:0},{limit:51},{limit:1.5},{offset:-1},{offset:10001},{status:'sent'},{creator_id:null},{creator_id:['c1']}])err(()=>s.call('chatting_saved_drafts',{creator_id:'c1',...patch}),'invalid_arguments');err(()=>s.call('chatting_saved_draft_reject',{...D,...edit('x')}),'invalid_arguments');err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(detail(s).revision),content:'No edit'}),'invalid_arguments');
}));
for(const property of ['scope','tools','client','expires','binding','role','tenant'])test(`current ${property} revocation/mismatch is enforced independently`,()=>withFixture((f,s)=>{
  const g=f.getGrant();if(property==='scope')g.principal.scopes=[];if(property==='tools')g.principal.allowed_tools=[];if(property==='client')g.client_id='';if(property==='expires')g.expires_at=0;if(property==='binding')g.session_binding='f'.repeat(64);if(property==='role')g.principal.role='member';if(property==='tenant')g.principal.tenant='other';f.setGrant(g);assert.throws(()=>s.call('chatting_saved_drafts',{creator_id:'c1'}));
}));
test('native disabled/removed session and chatting-mode revocations fail closed',()=>withFixture((f,s)=>{
  const u=f.store.get('user','v');for(const patch of [{disabled:true},{removed:true}]){f.put('user','v',{...u,...patch});err(()=>s.call('chatting_saved_drafts',{creator_id:'c1'}),'native_session_or_user_revoked');}f.put('user','v',u);f.put('session',BINDING,{userId:'v',expires:0,key:BINDING});err(()=>s.call('chatting_saved_drafts',{creator_id:'c1'}),'native_session_or_user_revoked');
}));
test('managed member needs current creator assignment and native permission in addition to scope',()=>withFixture((f,s)=>{
  const g=f.getGrant();g.principal.subject='main.e';g.principal.role='member';f.setGrant(g);f.put('session',BINDING,{userId:'e',expires:Date.now()+3600000,key:BINDING});assert.equal(detail(s).job.id,'j1');f.put('user','e',{...f.store.get('user','e'),accountIds:['c2']});err(()=>detail(s),'creator_assignment_revoked');f.put('user','e',{...f.store.get('user','e'),accountIds:['c1'],permissions:['messages.view','fans.view']});err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(detail(s).revision)}),'native_permission_revoked');err(()=>s.call('chatting_fan_note_update',{...F,note:'No',...edit(note(s).revision)}),'native_permission_revoked');
}));
test('revocation at final original-token recheck rolls native mutation, audit and receipt back atomically',()=>withFixture((f,s)=>{
  const revision=detail(s).revision,before=f.rows();f.setHook((n,g)=>n===3?{...g,principal:{...g.principal,scopes:[]}}:structuredClone(g));err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(revision)}),'current_grant_required');assert.deepEqual(f.rows(),before);
}));
test('archived saved state blocks edits without changing archive/manual/history',()=>withFixture((f,s)=>{
  f.put('conversation','conv1',{...f.store.get('conversation','conv1'),archived:true},'c1');const before=f.rows();err(()=>s.call('chatting_saved_draft_reject',{...D,...edit(detail(s).revision)}),'archived_record_unavailable');err(()=>s.call('chatting_fan_note_update',{...F,note:'No',...edit(note(s).revision)}),'archived_record_unavailable');assert.deepEqual(f.rows(),before);
}));
test('catalog is disabled by default and explicit narrow tool allowlist cannot be omitted',()=>withFixture(async(f,s)=>{
  const disabled=new ChatParityService({access:s.access,current:f.current});err(()=>disabled.call('chatting_saved_drafts',{creator_id:'c1'}),'chat_parity_disabled');const g=f.getGrant();g.principal.allowed_tools=null;f.setGrant(g);err(()=>detail(s),'current_grant_required');
}));
test('MCP annotations: four explicit non-send destructive mutations plus one additive custom log (2026-10-18 v54)',()=>{
  assert.equal(TOOLS.length,9);assert.equal(TOOLS.filter(t=>t.annotations.readOnlyHint).length,4);assert.equal(TOOLS.filter(t=>t.annotations.destructiveHint).length,4);assert(TOOLS.every(t=>t.annotations.openWorldHint===false&&t.annotations.idempotentHint));assert(TOOLS.every(t=>t.inputSchema.additionalProperties===false));
});
const race=(f,revision,request)=>new Promise((resolvePromise,reject)=>{
  const child=spawn(process.execPath,[resolve('chat_parity_candidate/race_worker.mjs'),f.dbPath,revision,request],{stdio:['ignore','pipe','pipe'],windowsHide:true});let out='',errors='';child.stdout.on('data',b=>out+=b);child.stderr.on('data',b=>errors+=b);child.on('error',reject);child.on('exit',code=>{try{if(code!==0)throw new Error('Fixture worker failed: '+errors);resolvePromise(JSON.parse(out.trim()));}catch(e){reject(e);}});
});
test('two independent processes commit one native mutation and replay the same request',()=>withFixture(async(f,s)=>{
  const revision=detail(s).revision;const results=await Promise.all([race(f,revision,'same-race'),race(f,revision,'same-race')]);assert(results.every(r=>r.ok));assert.equal(results.filter(r=>r.replayed===false).length,1);assert.equal(results.filter(r=>r.replayed===true).length,1);assert.equal(f.count('mcp_chat_receipt'),1);assert.equal(f.count('audit'),2);
}));
test('two independent requests with one revision cannot both overwrite the native record',()=>withFixture(async(f,s)=>{
  const revision=detail(s).revision;const results=await Promise.all([race(f,revision,'race-one'),race(f,revision,'race-two')]);assert.equal(results.filter(r=>r.ok).length,1);assert.equal(results.find(r=>!r.ok).code,'revision_conflict');assert.equal(f.count('mcp_chat_receipt'),1);
}));
test('source drift is rejected before importing or running native code',()=>withFixture(async(f,s)=>{
  const dir=resolve(f.dir,'sources');for(const name of Object.keys(JSON.parse(readFileSync(resolve('chat_parity_candidate/source-pins.json'),'utf8')))){const target=resolve(dir,name);mkdirSync(resolve(target,'..'),{recursive:true});copyFileSync(resolve('_inspect/holeai',name),target);}writeFileSync(resolve(dir,'server/app.ts'),'export const changed=true;');const access=new PinnedChatAccess({chatApp:dir,tenantDatabases:{main:f.dbPath}});await assert.rejects(()=>access.load(),e=>e.code==='native_source_changed');
}));
test('receipt storage failure rolls back native state and both audits without a partial success',()=>withFixture((f,s)=>{
  const revision=detail(s).revision,before=f.rows();f.store.db.exec("CREATE TRIGGER fixture_fail_receipt BEFORE INSERT ON records WHEN NEW.kind='mcp_chat_receipt' BEGIN SELECT RAISE(ABORT,'fixture receipt failure'); END");
  assert.throws(()=>s.call('chatting_saved_draft_reject',{...D,...edit(revision)}));assert.deepEqual(f.rows(),before);f.store.db.exec('DROP TRIGGER fixture_fail_receipt');const out=s.call('chatting_saved_draft_reject',{...D,...edit(revision)});assert.equal(out.replayed,false);assert.equal(f.count('audit'),2);assert.equal(f.count('mcp_chat_receipt'),1);
}));
test('oversized job and fan sources fail before unbounded private JSON materialization',()=>withFixture((f,s)=>{
  f.put('job','j1',{...f.store.get('job','j1'),content:'x'.repeat(270000)},'c1');err(()=>detail(s),'source_too_large');
  f.put('conversation','conv1',{...f.store.get('conversation','conv1'),manualLarge:'x'.repeat(270000)},'c1');err(()=>note(s),'source_too_large');
}));
test('draft pagination returns a bounded page with truthful unknown totals and no list content',()=>withFixture((f,s)=>{
  const base=f.store.get('job','j1');for(let n=0;n<53;n++)f.put('job',`page${n}`,{...base,id:`page${n}`},'c1');const out=s.call('chatting_saved_drafts',{creator_id:'c1',limit:50});assert.equal(out.drafts.length,50);assert.equal(out.next_offset,50);assert.equal(out.total,null);assert.equal(out.total_exact,false);assert(out.drafts.every(d=>!Object.hasOwn(d.job,'content')));
}));
