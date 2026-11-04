import test from 'node:test';
import assert from 'node:assert/strict';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdirSync,mkdtempSync,readFileSync,writeFileSync,rmSync,existsSync,lstatSync,linkSync,symlinkSync,copyFileSync} from 'node:fs';
import {generateKeyPairSync,sign,randomUUID} from 'node:crypto';
import {spawn} from 'node:child_process';
import {DatabaseSync} from 'node:sqlite';
import {TOOLS,definitions} from '../contracts.mjs';
import {loadNative,PINS,sha} from '../native.mjs';
import {openReadOnlyStore,canonical,digest} from '../common.mjs';
import {NativeVaultAdapter} from '../vault.mjs';
import {NativeVaultOriginals} from '../originals.mjs';
import {ExistingVaultAuthority} from '../authority.mjs';
const HERE=resolve(dirname(fileURLToPath(import.meta.url)),'..'),ROOT=dirname(HERE),TEMP=join(HERE,'_test_tmp');mkdirSync(TEMP,{recursive:true});
const SOURCE=join(ROOT,'_inspect/holeai'),DESKTOP='C:/Users/Administrator/Documents/New project/creator-chatbot',DEPS=process.env.VAULT_FIXTURE_DEPENDENCY_ROOT??(existsSync(join(DESKTOP,'node_modules/zod/package.json'))?DESKTOP:join(ROOT,'full_shared_patch/self'));
globalThis.fetch=()=>{throw Error('NETWORK_FORBIDDEN');};
const native=await loadNative(SOURCE,{dependencyRoot:DEPS,parserRoot:join(ROOT,'full_shared_patch/self')});
const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048});
function fixture(t){
 const root=mkdtempSync(join(TEMP,'vault-'));mkdirSync(join(root,'media'));mkdirSync(join(root,'thumbs'));
 const store=new native.Store(join(root,'native.sqlite')),grants=new DatabaseSync(join(root,'grants.sqlite'));
 grants.exec('CREATE TABLE grants(id TEXT PRIMARY KEY,subject TEXT,binding TEXT,client_id TEXT,redirect_uri TEXT,resource TEXT,scope TEXT,expires REAL,revoked INTEGER);');
 const owner='owner-user-1',other='other-user-2',session='a'.repeat(64),now=Math.floor(Date.now()/1000),scopes=['generation.vault.read','generation.vault.write','generation.vault.delete'];
 const user={id:owner,username:'owner.fixture',name:'Fixture',role:'owner',modes:['generate'],salt:'SECRET_MUST_NOT_READ',hash:'SECRET_MUST_NOT_READ'};
 store.put('user',owner,user);store.put('user',other,{id:other,username:'other',name:'Other',role:'member',modes:['generate']});store.put('session',session,{key:session,userId:owner,expires:(now+3600)*1000});
 const subject='main.'+owner,grant='original-grant',client='approved-client',resource='https://fixture.invalid/mcp';
 grants.prepare('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,0)').run(grant,subject,session,client,'https://chatgpt.com/connector_platform_oauth_redirect',resource,scopes.join(' '),now+3600);
 const config={enabled:true,issuer:'https://fixture.invalid',resource,public_keys:{fixture:publicKey.export({type:'spki',format:'pem'})},max_token_lifetime_seconds:300,
  binding:{active:true,tenant:'main',subject,user_id:owner,native_role:'owner'},native_database:join(root,'native.sqlite'),grant_database:join(root,'grants.sqlite'),scopes,allowed_tools:Object.keys(TOOLS),
  approved_grants:{[grant]:{active:true,id:grant,subject,client_id:client,binding_digest:sha(session),scopes,allowed_tools:Object.keys(TOOLS)}},
  clients:{[client]:{active:true,id:client,redirect_uris:['https://chatgpt.com/connector_platform_oauth_redirect'],scopes,allowed_tools:Object.keys(TOOLS)}}};
 function token(patch={}){const h=Buffer.from(JSON.stringify({alg:'RS256',typ:'JWT',kid:'fixture'})).toString('base64url'),b=Buffer.from(JSON.stringify({iss:config.issuer,aud:resource,sub:subject,tenant:'main',grant_id:grant,jti:'fixture-jti',iat:now,exp:now+300,scope:scopes.join(' '),...patch})).toString('base64url');return 'Bearer '+h+'.'+b+'.'+sign('RSA-SHA256',Buffer.from(h+'.'+b),privateKey).toString('base64url');}
 const bearer=token(),authority=new ExistingVaultAuthority({config,native,enabled:true}),identity=authority.identity(bearer),ro=openReadOnlyStore(join(root,'native.sqlite'),native.Store);
 let admission=0,current=authority.forBearer(bearer),onCurrent=null;
 const adapter=new NativeVaultAdapter({native,readStore:ro,writeStore:store,mediaRoot:root,binding:{tenant:'main',subject,user_id:owner},current:(i,n)=>{onCurrent?.(i,n);return current(i,n);},withAdmission:fn=>{admission++;try{return fn();}finally{admission--;}},enabled:true});
 function asset(who=owner,kind='image',bytes=Buffer.from('original-fixture-bytes'),extra={}){const id=randomUUID(),ext=kind==='video'?'mp4':kind==='audio'?'mp3':'png',mime=kind==='video'?'video/mp4':kind==='audio'?'audio/mpeg':'image/png';
  const a={id,userId:who,kind,source:'uploaded',name:'Saved '+kind,mime,ext,size:bytes.length,createdAt:Date.now(),characterIds:[],collectionIds:[],...extra};store.put('gen_asset',id,a,who);writeFileSync(join(root,'media',id+'.'+ext),bytes);return a;}
 function invoke(name,args={}){return adapter.call(identity,name,args);}
 function mutation(name,args={},rid=randomUUID()){return invoke(name,{...args,expected_revision:adapter.revision(ro),request_id:rid,reason:'Explicit fixture owner request'});}
 t.after(()=>{ro.close();store.close();grants.close();rmSync(root,{recursive:true,force:true});});
 return {root,store,ro,grants,owner,other,user,identity,adapter,authority,config,bearer,token,asset,invoke,mutation,get admission(){return admission;},set onCurrent(v){onCurrent=v;},set current(v){current=v;}};
}
const rejects=(code,fn)=>assert.throws(fn,e=>e.code===code);
test('native audited snapshot pins and cold loader capture only 17 non-await saved handlers',()=>{
 assert.equal(Object.keys(native.handlerPins).length,17);for(const [p,h]of Object.entries(PINS))assert.equal(sha(readFileSync(join(SOURCE,p))),h);
 assert.equal(native.Store.name,'Store');
});
test('all 23 closed schemas/default-disabled definitions have truthful destructive annotations',t=>{
 const f=fixture(t);assert.equal(Object.keys(TOOLS).length,23);assert.equal(definitions().filter(x=>x.annotations.destructiveHint).length,4);
 assert.equal(new NativeVaultAdapter().definitions().length,0);rejects('activation_required',()=>new NativeVaultAdapter().call(f.identity,'generation_vault_settings',{}));
 rejects('invalid_arguments',()=>f.invoke('generation_vault_asset_detail',{asset_id:'id',tenant:'other'}));rejects('invalid_arguments',()=>f.mutation('generation_vault_job_delete',{job_id:'id',with_media:false,confirm_delete:false}));
});
test('read-only own metadata list/detail and settings cause no native DB/file/provider writes',t=>{
 const f=fixture(t),own=f.asset(),other=f.asset(f.other),before=f.store.db.prepare('SELECT * FROM records ORDER BY kind,id').all();
 const list=f.invoke('generation_vault_assets');assert.deepEqual(list.result.items.map(x=>x.id),[own.id]);assert.equal(list.result.items[0].original_bytes_verified,false);
 assert.equal(f.invoke('generation_vault_asset_detail',{asset_id:own.id}).result.metadata_only,true);rejects('not_found',()=>f.invoke('generation_vault_asset_detail',{asset_id:other.id}));
 assert.ok(f.invoke('generation_vault_settings').result.defaults.cloneVideo.stillPrompt);assert.deepEqual(f.store.db.prepare('SELECT * FROM records ORDER BY kind,id').all(),before);assert.equal(f.ro.db.prepare('PRAGMA query_only').get().query_only,1);
});
test('native collection create/rename/collect/delete preserves unrelated assets and exact retry',t=>{
 const f=fixture(t),a=f.asset(),b=f.asset(),created=f.mutation('generation_vault_collection_create',{body:{name:' First '}}),id=created.result.id;
 assert.equal(created.result.name,'First');const rid=randomUUID(),args={asset_ids:[a.id],collection_id:id,remove:false,expected_revision:f.adapter.revision(f.ro),request_id:rid,reason:'Collect explicit asset'};
 const collected=f.invoke('generation_vault_assets_collect',args),after=f.adapter.revision(f.ro);assert.equal(collected.data_committed,true);assert.equal(f.invoke('generation_vault_assets_collect',args).replayed,true);assert.equal(f.adapter.revision(f.ro),after);
 rejects('idempotency_conflict',()=>f.invoke('generation_vault_assets_collect',{...args,reason:'Changed request'}));f.mutation('generation_vault_collection_update',{collection_id:id,body:{name:'Renamed'}});
 assert.equal(f.invoke('generation_vault_collection_detail',{collection_id:id}).result.members.total,1);f.mutation('generation_vault_collection_delete',{collection_id:id,confirm_delete:true});
 assert.deepEqual(f.store.get('gen_asset',a.id).collectionIds,[]);assert.deepEqual(f.store.get('gen_asset',b.id).collectionIds,[]);assert.equal(existsSync(join(f.root,'media',a.id+'.png')),true);
});
test('native characters enforce own image refs and patch/manual preservation; no invented archive',t=>{
 const f=fixture(t),a=f.asset(),video=f.asset(f.owner,'video'),foreign=f.asset(f.other),c=f.mutation('generation_vault_character_create',{body:{name:'Model',avatarId:a.id,referenceIds:[a.id],notes:'Owner notes'}}).result;
 f.store.put('gen_character',c.id,{...f.store.get('gen_character',c.id),manualExtension:{retained:true}},f.owner);
 f.mutation('generation_vault_character_update',{character_id:c.id,patch:{notes:'Updated'}});assert.deepEqual(f.store.get('gen_character',c.id).manualExtension,{retained:true});
 rejects('not_found',()=>f.mutation('generation_vault_character_update',{character_id:c.id,patch:{referenceIds:[foreign.id]}}));assert.throws(()=>f.mutation('generation_vault_character_update',{character_id:c.id,patch:{referenceIds:[video.id]}}));
 f.mutation('generation_vault_character_delete',{character_id:c.id,confirm_delete:true});assert.equal(f.store.get('gen_character',c.id),undefined);assert.equal(TOOLS.generation_vault_character_archive,undefined);
});
test('native prompt upsert and settings merge preserve manual fields; global seeded ID collision blocked',t=>{
 const f=fixture(t),seed=f.invoke('generation_vault_prompts',{limit:1}).result.items[0];assert.ok(seed.id);
 f.store.put('gen_prompt',seed.id,{id:seed.id,userId:f.other,name:'Private foreign override',prompt:'DO_NOT_LEAK'},f.other);
 rejects('not_found',()=>f.mutation('generation_vault_prompt_put',{prompt_id:seed.id,body:{prompt:'Own overwrite'}}));assert.equal(JSON.stringify(f.invoke('generation_vault_prompts')).includes('DO_NOT_LEAK'),false);
 const p=f.mutation('generation_vault_prompt_put',{prompt_id:'new',body:{name:'Own prompt',prompt:'Saved source instruction',mode:'sfw'}}).result;
 assert.equal(f.invoke('generation_vault_prompt_detail',{prompt_id:p.id}).result.prompt,'Saved source instruction');
 f.store.put('gen_settings',f.owner,{cloneVideo:{keepSound:true,manualValue:'keep'}},f.owner);f.mutation('generation_vault_settings_update',{patch:{cloneVideo:{orientation:'image'}}});assert.equal(f.store.get('gen_settings',f.owner).cloneVideo.manualValue,'keep');
 assert.equal(f.invoke('generation_vault_settings').result.settings.cloneVideo.manualValue,undefined);
});
test('stored job detail never refreshes/submits and sanitizes all URLs/secrets/diagnostics',t=>{
 const f=fixture(t),a=f.asset();f.store.put('gen_job','saved-job',{id:'saved-job',userId:f.owner,modelId:'native/model',label:'Saved',status:'processing',createdAt:1,updatedAt:2,price:1,
  input:{prompt:'saved prompt',image:'https://private.invalid/token?key=SECRET',api_key:'SECRET',nested:{access_token:'SECRET'}},assetIds:[a.id],getUrl:'https://provider.invalid',outputs:['https://output.invalid'],request:{secret:'SECRET'},error:'SECRET diagnostic'},f.owner);
 const detail=f.invoke('generation_vault_job_detail',{job_id:'saved-job'});assert.equal(detail.result.kind,'playground');assert.equal(detail.result.status,'processing');assert.equal(detail.result.error_present,true);
 const text=JSON.stringify(detail);assert.equal(text.includes('SECRET'),false);assert.equal(text.includes('https://'),false);assert.equal(f.invoke('generation_vault_jobs_saved').result.total,1);
});
test('native saved job delete without media retains originals and does not cancel provider',t=>{
 const f=fixture(t),a=f.asset();f.store.put('gen_job','saved-job',{id:'saved-job',userId:f.owner,assetIds:[a.id],createdAt:1},f.owner);
 const r=f.mutation('generation_vault_job_delete',{job_id:'saved-job',with_media:false,confirm_delete:true});assert.equal(r.data_committed,true);assert.equal(f.store.get('gen_job','saved-job'),undefined);assert.ok(f.store.get('gen_asset',a.id));assert.equal(existsSync(join(f.root,'media',a.id+'.png')),true);
});
test('destructive native asset and job-with-media delete exact owned files, never foreign ones',t=>{
 const f=fixture(t),a=f.asset(),b=f.asset(f.other);writeFileSync(join(f.root,'thumbs',a.id+'.webp'),'thumb');
 rejects('not_found',()=>f.mutation('generation_vault_assets_delete',{asset_ids:[a.id,b.id],confirm_delete:true}));assert.ok(f.store.get('gen_asset',a.id));
 f.store.put('gen_job','saved-job',{id:'saved-job',userId:f.owner,assetIds:[a.id],createdAt:1},f.owner);
 const r=f.mutation('generation_vault_job_delete',{job_id:'saved-job',with_media:true,confirm_delete:true});assert.equal(r.media_cleanup.complete,true);assert.equal(existsSync(join(f.root,'media',a.id+'.png')),false);assert.equal(existsSync(join(f.root,'thumbs',a.id+'.webp')),false);assert.equal(existsSync(join(f.root,'media',b.id+'.png')),true);
});
test('stale revision and original grant revoke before commit roll back native changes and queued file intents',t=>{
 const f=fixture(t),a=f.asset(),old=f.adapter.revision(f.ro);f.asset();rejects('stale_revision',()=>f.invoke('generation_vault_asset_update',{asset_id:a.id,patch:{name:'No'},expected_revision:old,request_id:'stale',reason:'Explicit fixture'}));
 let checks=0;f.onCurrent=()=>{if(f.admission&&++checks===3)f.grants.prepare('UPDATE grants SET revoked=1').run();};
 assert.throws(()=>f.mutation('generation_vault_assets_delete',{asset_ids:[a.id],confirm_delete:true}));assert.ok(f.store.get('gen_asset',a.id));assert.equal(existsSync(join(f.root,'media',a.id+'.png')),true);
});
test('actual signed grant/client/session/native mode and cross-owner revocation are checked afresh',t=>{
 const f=fixture(t);f.asset();rejects('identity_binding_mismatch',()=>f.adapter.call({...f.identity,user_id:f.other},'generation_vault_assets',{}));
 f.grants.prepare('UPDATE grants SET client_id=?').run('unapproved');rejects('native_client_binding_mismatch',()=>f.invoke('generation_vault_assets'));f.grants.prepare('UPDATE grants SET client_id=?').run('approved-client');
 f.store.put('user',f.owner,{...f.user,disabled:true});rejects('native_session_or_user_revoked',()=>f.invoke('generation_vault_assets'));f.store.put('user',f.owner,f.user);
 f.store.put('session','a'.repeat(64),{key:'a'.repeat(64),userId:f.other,expires:Date.now()+300000});rejects('native_session_subject_mismatch',()=>f.invoke('generation_vault_assets'));
});
test('missing native write admission is blocked and immutable replay tamper is rejected',t=>{
 const f=fixture(t),a=f.asset();f.adapter.admission=null;rejects('native_write_admission_required',()=>f.mutation('generation_vault_asset_update',{asset_id:a.id,patch:{name:'No'}}));f.adapter.admission=fn=>fn();
 const args={asset_id:a.id,patch:{name:'Yes'},expected_revision:f.adapter.revision(f.ro),request_id:'tamper',reason:'Explicit fixture'},r=f.invoke('generation_vault_asset_update',args);
 const row=f.store.all('mcp_vault_receipt',f.owner).find(x=>x.request_id==='tamper');row.result.name='Tampered';f.store.put('mcp_vault_receipt',row.id,row,f.owner);rejects('native_receipt_changed',()=>f.invoke('generation_vault_asset_update',args));
});
test('original reader hashes exact authorized image/video/audio bytes, preserves MIME, iterator closes',t=>{
 const f=fixture(t),reader=new NativeVaultOriginals(f.adapter,{enabled:true,chunkBytes:3});
 for(const kind of ['image','video','audio']){const bytes=Buffer.from(kind+'-ORIGINAL-BYTES'),a=f.asset(f.owner,kind,bytes),opened=reader.open_original(f.identity,a.id);assert.equal(opened.receipt.sha256,sha(bytes));assert.equal(opened.receipt.kind,kind);assert.equal(opened.receipt.duration_verified,false);assert.equal(opened.receipt.upload_authorized,false);assert.deepEqual(Buffer.concat([...opened.chunks()]),bytes);opened.close();}
});
test('original reader rejects foreign owner, changed metadata/bytes and size bounds',t=>{
 const f=fixture(t),reader=new NativeVaultOriginals(f.adapter,{enabled:true,maxBytes:100});rejects('not_found',()=>reader.open_original(f.identity,f.asset(f.other).id));
 const b=f.asset(),opened=reader.open_original(f.identity,b.id);writeFileSync(join(f.root,'media',b.id+'.png'),'changed');rejects('native_original_changed',()=>[...opened.chunks()]);opened.close();
 const huge=f.asset(f.owner,'video',Buffer.alloc(101));rejects('native_original_bound_or_size_changed',()=>reader.open_original(f.identity,huge.id));
});
test('actual hardlinked original is rejected',{skip:process.platform==='win32'?'AppContainer disallows creating hardlinks; execute actual inode case on Linux':false},t=>{
 const f=fixture(t),reader=new NativeVaultOriginals(f.adapter,{enabled:true}),a=f.asset(),path=join(f.root,'media',a.id+'.png');linkSync(path,join(f.root,'extra-hardlink'));rejects('native_original_bound_or_size_changed',()=>reader.open_original(f.identity,a.id));
});
test('actual symbolic-linked original cannot escape media root',{skip:process.platform==='win32'?'AppContainer disallows creating symlinks; execute actual no-follow case on Linux':false},t=>{
 const f=fixture(t),reader=new NativeVaultOriginals(f.adapter,{enabled:true}),a=f.asset(),path=join(f.root,'media',a.id+'.png');rmSync(path);writeFileSync(join(f.root,'elsewhere'),'outside');symlinkSync(join(f.root,'elsewhere'),path);rejects('native_path_rejected',()=>reader.open_original(f.identity,a.id));
});
test('member COO with native Generate can edit only own rows; two signed identities deny cross-owner CRUD',t=>{
 const f=fixture(t),own=f.asset(),memberAsset=f.asset(f.other),memberSession='b'.repeat(64),memberGrant='member-grant',memberSubject='main.'+f.other,config=structuredClone(f.config);
 f.store.put('user',f.other,{id:f.other,username:'eleanor.fixture',name:'Eleanor',role:'member',title:'coo',modes:['chatting','marketing','generate','self'],permissions:['vault.view']});
 f.store.put('session',memberSession,{key:memberSession,userId:f.other,expires:Date.now()+3600000});
 f.grants.prepare('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,0)').run(memberGrant,memberSubject,memberSession,'approved-client','https://chatgpt.com/connector_platform_oauth_redirect',config.resource,config.scopes.join(' '),Date.now()/1000+3600);
 config.binding={active:true,tenant:'main',subject:memberSubject,user_id:f.other,native_role:'member'};config.approved_grants={[memberGrant]:{...config.approved_grants['original-grant'],id:memberGrant,subject:memberSubject,binding_digest:sha(memberSession)}};
 const bearer=f.token({sub:memberSubject,grant_id:memberGrant}),authority=new ExistingVaultAuthority({config,native,enabled:true}),identity=authority.identity(bearer),adapter=new NativeVaultAdapter({native,readStore:f.ro,writeStore:f.store,mediaRoot:f.root,binding:{tenant:'main',subject:memberSubject,user_id:f.other},current:authority.forBearer(bearer),withAdmission:fn=>fn(),enabled:true});
 const read=adapter.call(identity,'generation_vault_assets',{});assert.deepEqual(read.result.items.map(x=>x.id),[memberAsset.id]);
 const mutate=(id)=>adapter.call(identity,'generation_vault_asset_update',{asset_id:id,patch:{name:'Member own edit'},expected_revision:adapter.revision(f.ro),request_id:randomUUID(),reason:'Explicit member own edit'});
 assert.equal(mutate(memberAsset.id).data_committed,true);rejects('not_found',()=>mutate(own.id));rejects('not_found',()=>f.mutation('generation_vault_asset_update',{asset_id:memberAsset.id,patch:{name:'Owner cannot read another private Vault'}}));
 f.store.put('user',f.other,{id:f.other,username:'eleanor.fixture',role:'member',modes:['self']});rejects('native_generate_access_denied',()=>adapter.call(identity,'generation_vault_assets',{}));
});
test('unknown saved fields, provider keys and unbounded parameters never escape fixed projections',t=>{
 const f=fixture(t),a=f.asset(f.owner,'image',Buffer.from('bytes'),{debugInternal:{value:'HIDDEN'},wsUrl:'https://secret.invalid',wsUrlAt:1});
 const r=f.invoke('generation_vault_asset_detail',{asset_id:a.id});assert.equal(JSON.stringify(r).includes('HIDDEN'),false);assert.equal(JSON.stringify(r).includes('secret.invalid'),false);
 rejects('invalid_arguments',()=>f.invoke('generation_vault_assets',{limit:51}));rejects('invalid_arguments',()=>f.mutation('generation_vault_asset_update',{asset_id:a.id,patch:{archive:true}}));
 f.store.put('gen_job','unknown-job',{id:'unknown-job',userId:f.owner,status:'failed',input:{unexpectedPrivateKey:'HIDDEN',prompt:'saved'},createdAt:1},f.owner);assert.equal(JSON.stringify(f.invoke('generation_vault_job_detail',{job_id:'unknown-job'})).includes('HIDDEN'),false);
});
test('native asset paging defaults to twenty and caps at fifty instead of native route default two hundred',t=>{
 const f=fixture(t);for(let i=0;i<24;i++)f.asset();const r=f.invoke('generation_vault_assets');assert.equal(r.result.total,24);assert.equal(r.result.items.length,20);assert.equal(r.result.next_offset,20);assert.equal(f.invoke('generation_vault_assets',{offset:20,limit:50}).result.items.length,4);
});
test('post-commit original grant revocation yields only honest phase and no revoked result body',t=>{
 const f=fixture(t),a=f.asset(),transaction=f.store.transaction.bind(f.store);let first=true;
 f.store.transaction=fn=>{const r=transaction(fn);if(first){first=false;f.grants.prepare('UPDATE grants SET revoked=1').run();}return r;};
 const r=f.mutation('generation_vault_asset_update',{asset_id:a.id,patch:{name:'Committed before revoke'}});assert.equal(r.data_committed,true);assert.equal(r.retry_same_request,true);assert.equal(r.result,undefined);assert.equal(r.revision,undefined);assert.equal(f.store.get('gen_asset',a.id).name,'Committed before revoke');
});
function childMutation(f,args){return new Promise((ok,no)=>{
 const child=spawn(process.execPath,['--disable-warning=ExperimentalWarning',join(HERE,'tests/mutation_worker.mjs')],{cwd:ROOT,stdio:['pipe','pipe','pipe'],windowsHide:true,env:Object.fromEntries(Object.entries(process.env).filter(([k])=>['PATH','SYSTEMROOT','TEMP','TMP'].includes(k.toUpperCase())))});let output='',error='';
 child.stdout.on('data',x=>output+=x);child.stderr.on('data',x=>{if(error.length<2000)error+=x;});child.on('error',no);child.on('exit',code=>{if(code)no(Error('Fixture child failed: '+error.slice(-500)));else try{ok(JSON.parse(output));}catch{no(Error('Invalid fixture child result'));}});
 child.stdin.end(JSON.stringify({sourceRoot:SOURCE,dependencyRoot:DEPS,parserRoot:join(ROOT,'full_shared_patch/self'),root:f.root,config:f.config,bearer:f.bearer,args}));
});}
test('two real SQLite writer processes concurrently replay one exact native request with one audit effect',async t=>{
 const f=fixture(t),a=f.asset(),args={asset_id:a.id,patch:{name:'One concurrent native mutation'},expected_revision:f.adapter.revision(f.ro),request_id:'parallel-same',reason:'Explicit concurrent fixture'};
 const rows=await Promise.all([childMutation(f,args),childMutation(f,args)]);assert.equal(rows.every(x=>x.data_committed===true),true);assert.equal(rows.some(x=>x.replayed===true),true);assert.equal(f.store.all('audit',f.owner).filter(x=>x.request_id==='parallel-same').length,1);
});
test('original stream revocation closes before yielding further original bytes',t=>{
 const f=fixture(t),a=f.asset(),opened=new NativeVaultOriginals(f.adapter,{enabled:true,chunkBytes:3}).open_original(f.identity,a.id),iterator=opened.chunks();assert.equal(iterator.next().value.length,3);
 f.grants.prepare('UPDATE grants SET revoked=1').run();rejects('native_grant_revoked',()=>iterator.next());opened.close();
});
