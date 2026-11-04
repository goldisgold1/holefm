import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {DatabaseSync} from 'node:sqlite';
import {createCipheriv} from 'node:crypto';
import {readSaved,captureCatalog,hash} from './native_context.mjs';

const HERE=fileURLToPath(new URL('.',import.meta.url));
let accidental=0;globalThis.fetch=()=>{accidental++;throw Error('Network forbidden');};
function fixture(){
  const data=fs.mkdtempSync(join(tmpdir(),'studio-context-synthetic-')),native_root=join(HERE,'native_source');
  const db=new DatabaseSync(join(data,'workspace.sqlite'));
  db.exec('CREATE TABLE records(kind,id,creator_id,data,updated_at,PRIMARY KEY(kind,id))');
  const put=(kind,id,value,user='owner')=>db.prepare('INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)').run(kind,id,user,JSON.stringify(value),1);
  put('user','owner',{id:'owner',role:'owner',manual:{keep:true}});
  put('gen_settings','owner',{singleImage:{prompt:'EXACT {{refs}} {{source}}',manual_unknown:'preserve'}});
  put('gen_character','character',{id:'character',userId:'owner',name:'Native saved',referenceIds:['ref'],unknown:'keep'});
  for(const id of ['ref','source'])put('gen_asset',id,{id,userId:'owner',kind:'image',source:'uploaded',name:id,mime:'image/png',ext:'png',size:5,createdAt:1,characterIds:[],collectionIds:[],wsUrl:'https://private.invalid/never-output',unknown:'preserve'});
  put('gen_prompt','saved',{id:'saved',userId:'owner',name:'Saved',prompt:'Exact',mode:'sfw',custom:true});
  const master=Buffer.alloc(32,7),iv=Buffer.alloc(12,8),cipher=createCipheriv('aes-256-gcm',master,iv),secret='synthetic-only-key-no-real-credential';
  const encrypted=Buffer.concat([cipher.update(secret),cipher.final()]);
  put('secret','key:wavespeed:workspace',{iv:iv.toString('base64'),tag:cipher.getAuthTag().toString('base64'),data:encrypted.toString('base64')},'');
  fs.writeFileSync(join(data,'keys.secret'),master.toString('base64'),{mode:0o600});db.close();
  const names=['server/store.ts','server/keys.ts','server/wavespeed.ts','server/generate.ts','context/native_context.mjs','context/worker.mjs','context/context.py','context/child_exec.py','planner/planner.mjs','planner/source-manifest.json'];
  const pins=Object.fromEntries(names.map(name=>{const p=name.startsWith('context/')?join(HERE,name.slice(8)):name.startsWith('planner/')?join(HERE,'../production_studio_recipe_candidate',name.slice(8)):join(native_root,name);return [name,hash(fs.readFileSync(p))];}));
  const request={native_plan_id:'native-plan',expected_native_revision:'a'.repeat(64),mode:'recipe',recipe:{type:'single_image',characterIds:['character'],sourceIds:['source'],count:1}};
  const config={schema:'native-studio-context-request.v1',native_root,native_data:data,native_user_id:'owner',pins,action:'read_saved',request,existing_owner_key_reuse:false};
  return {data,put:(...args)=>{const d=new DatabaseSync(join(data,'workspace.sqlite'));try{d.prepare('INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)').run(args[0],args[1],args[3]??'owner',JSON.stringify(args[2]),1);}finally{d.close();}},config,close:()=>fs.rmSync(data,{recursive:true,force:true}),dbhash:()=>hash(fs.readFileSync(join(data,'workspace.sqlite')))};
}
const good=()=>({schema:'current-studio-catalog-proof.v1',native_user_id:'owner',current:true});
const rawModel={model_id:'native/model',name:'Native',type:'video',base_price:0.25,api_schema:{api_schemas:[{api_path:'/native/model',request_schema:{properties:{duration:{type:'integer',minimum:1,maximum:10}},required:['duration']}}]}};

test('actual Store.get + pure native constants reads selected owned context with no constructor/write/provider',async()=>{
  const f=fixture();try{const before=f.dbhash(),out=await readSaved(f.config);assert.equal(out.settings.singleImage.prompt,'EXACT {{refs}} {{source}}');assert.equal(out.settings.singleImage.manual_unknown,'preserve');assert.equal(out.assets.length,2);assert.equal(out.characters.length,1);assert.ok(out.model_ids.includes('openai/gpt-image-2/edit'));assert.ok(!JSON.stringify(out).includes('https://'));assert.equal(before,f.dbhash());assert.equal(accidental,0);}finally{f.close();}
});
test('actual WaveSpeed.models/toModel + Keys.get prototypes use only one fixed GET and preserve native schema provenance',async()=>{
  const f=fixture();try{const before=f.dbhash(),calls=[];const out=await captureCatalog({...f.config,action:'capture_catalog',request:null,existing_owner_key_reuse:true},good,{now:()=>123456789,fetchImpl:async(url,init)=>{calls.push({url,method:init.method});assert.equal(init.redirect,'error');assert.ok(init.headers.Authorization.startsWith('Bearer synthetic-only-'));return new Response(JSON.stringify({code:200,data:[rawModel]}));}});assert.equal(out.provider_model_reads,1);assert.equal(out.models[0].basePrice,0.25);assert.equal(out.models[0].params.duration.maximum,10);assert.equal(out.cached_at,123456789);assert.equal(out.provider_observed_at,null);assert.equal(calls.length,1);assert.equal(out.paid_generation_calls,0);assert.equal(out.uploads,0);assert.ok(!JSON.stringify(out).includes('synthetic-only-key'));assert.equal(before,f.dbhash());assert.equal(accidental,0);}finally{f.close();}
});
test('disabled key reuse or missing current original proof denies before fetch',async()=>{
  const f=fixture();let calls=0;try{await assert.rejects(captureCatalog({...f.config,action:'capture_catalog',request:null},good,{fetchImpl:()=>{calls++;}}),/explicit_native_catalog/);await assert.rejects(captureCatalog({...f.config,action:'capture_catalog',request:null,existing_owner_key_reuse:true},()=>({...good(),current:false}),{fetchImpl:()=>{calls++;}}),/current_original_catalog/);assert.equal(calls,0);}finally{f.close();}
});
test('proof revocation immediately before native model GET prevents transport initiation',async()=>{
  const f=fixture();let proofs=0,calls=0;try{await assert.rejects(captureCatalog({...f.config,action:'capture_catalog',request:null,existing_owner_key_reuse:true},()=>{proofs++;return {...good(),current:proofs<5};},{fetchImpl:()=>{calls++;throw Error('should not send');}}),/current_original_catalog/);assert.equal(calls,0);}finally{f.close();}
});
test('member/foreign asset/foreign character/source pin/raw URL selectors fail closed',async()=>{
  const f=fixture();try{await assert.rejects(readSaved({...f.config,pins:{...f.config.pins,'server/store.ts':'0'.repeat(64)}}),/source_changed/);await assert.rejects(readSaved({...f.config,request:{...f.config.request,tenant:'agency'}}),/closed_studio/);f.put('gen_asset','source',{id:'source',userId:'foreign',kind:'image',size:5});await assert.rejects(readSaved(f.config),/owned_native_asset/);f.put('user','owner',{id:'owner',role:'member'});await assert.rejects(readSaved(f.config),/current_native_main_owner/);}finally{f.close();}
});
test('native failed/malformed/oversized catalog is held and never retried by capture',async()=>{
  const f=fixture();try{for(const response of [()=>new Response(JSON.stringify({code:500,message:'synthetic failure'}),{status:500}),()=>new Response(JSON.stringify({data:[{...rawModel,base_price:'NaN'}]})),()=>new Response('x',{headers:{'content-length':String(17*1024*1024)}})]){let calls=0;await assert.rejects(captureCatalog({...f.config,action:'capture_catalog',request:null,existing_owner_key_reuse:true},good,{fetchImpl:async()=>{calls++;return response();}}));assert.equal(calls,1);}}finally{f.close();}
});
