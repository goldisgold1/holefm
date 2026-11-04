// Fixed native WaveSpeed binary upload. No listener, app/key/store constructor or cache writer.
import fs from 'node:fs';
import {join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {DatabaseSync} from 'node:sqlite';
import {NativeUploadRecorder,UploadJournal,canonical,digest,readOriginalBytes} from '../production_bootstrap_candidate/production-upload.mjs';
import {createSupervisedAdmission} from '../production_node_admission_candidate/node_admission.mjs';
import {createEffectfulWriter} from '../production_node_admission_candidate/native_writers.mjs';

const HERE=fileURLToPath(new URL('.',import.meta.url)),WORK=resolve(HERE,'..');
const MIME={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','image/gif':'gif','image/avif':'avif','video/mp4':'mp4','video/webm':'webm','video/quicktime':'mov','audio/mpeg':'mp3','audio/wav':'wav','audio/mp4':'m4a'};
const MAX=512*1024*1024,CHUNK=65536,SHA=/^[a-f0-9]{64}$/,ID=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/;
const NATIVE=['store.ts','keys.ts','wavespeed.ts','production-native-writers.mjs'];
const RUNTIME=['__init__.py','contracts.py','sources.py','consent.py','runtime.py','receipts.py','originals.py','native_upload.mjs','runtime_worker.mjs','child_exec.py'];
const FROZEN={'shared/upload.mjs':'production_bootstrap_candidate/production-upload.mjs',
 'shared/node_admission.mjs':'production_node_admission_candidate/node_admission.mjs',
 'shared/native_writers.mjs':'production_node_admission_candidate/native_writers.mjs',
 'python/original_runtime.py':'production_runtime_candidate/runtime.py','python/consent.py':'production_runtime_candidate/consent.py',
 'python/access.py':'production_access_candidate/access.py','python/browser.py':'production_bootstrap_candidate/browser.py',
 'python/workflow_review.py':'production_workflow_review_candidate/review.py','python/output_originals.py':'production_workflow_gateway_candidate/originals.py',
 'python/upload_receipts.py':'production_bootstrap_candidate/uploads.py','python/native_originals.py':'production_provider_candidate/originals.py',
 'python/approval_contracts.py':'production_approval_candidate/contracts.py','python/approval_service.py':'production_approval_candidate/service.py',
 'python/approval_store.py':'production_approval_candidate/store.py','python/approval_access.py':'production_approval_candidate/access.py',
 'python/admission.py':'production_admission_candidate/native_admission.py'};
const NAMES=[...NATIVE.map(n=>'native/server/'+n),...RUNTIME.map(n=>'runtime/'+n),...Object.keys(FROZEN)];
const fail=code=>{throw Error(code);};
function closed(v,keys){if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join('|')!==[...keys].sort().join('|'))fail('closed_workflow_upload_material_required');}
function safe(path,checked=new Set()){const p=resolve(path);if(fs.realpathSync(p)!==p)fail('workflow_upload_path_unsafe');for(let q=p;;q=resolve(q,'..')){if(!checked.has(q)){if(fs.lstatSync(q).isSymbolicLink())fail('workflow_upload_path_unsafe');checked.add(q);}if(resolve(q,'..')===q)break;}const st=fs.lstatSync(p);if(!st.isFile()||st.nlink!==1)fail('workflow_upload_path_unsafe');return p;}
export function sourceCheck(c){
 if(Object.keys(c.pins??{}).sort().join('|')!==NAMES.sort().join('|'))fail('exact_workflow_upload_source_union_required');
 return ()=>{const checked=new Set();for(const name of NAMES){const p=name.startsWith('native/')?join(c.native_root,name.slice(7)):name.startsWith('runtime/')?join(HERE,name.slice(8)):join(WORK,FROZEN[name]);const path=safe(p,checked);if(!SHA.test(c.pins[name])||fs.statSync(path).size>4*1024*1024||digest(fs.readFileSync(path))!==c.pins[name])fail('workflow_upload_source_changed');}return digest(c.pins);};
}
function checked(ref){
 closed(ref,['native_asset_id','sha256','bytes','mime','kind','metadata_revision']);
 if(!ID.test(ref.native_asset_id)||!SHA.test(ref.sha256)||!SHA.test(ref.metadata_revision)||!Object.hasOwn(MIME,ref.mime)||!['image','video','audio'].includes(ref.kind)||!ref.mime.startsWith(ref.kind+'/')||!Number.isSafeInteger(ref.bytes)||ref.bytes<1||ref.bytes>MAX)fail('workflow_original_bound_or_mime');
}
class WorkflowRecorder extends NativeUploadRecorder{
 snapshot(a,current,read){
  const live=current();
  if(canonical(live)!==canonical(a)||!ID.test(a.id)||!Object.hasOwn(MIME,a.mime)||MIME[a.mime]!==a.ext||!Number.isSafeInteger(a.size)||a.size<1||a.size>MAX)fail('workflow_original_changed');
  const bytes=read();if(!Buffer.isBuffer(bytes)||bytes.length!==a.size)fail('workflow_original_bytes_required');
  return {bytes,sha:digest(bytes)};
 }
}
export async function runWorkflowOriginals(c,rpc,{fetchImpl}={}){
 closed(c,['schema','native_root','native_data','admission_root','upload_journal','pins','operator_upload_hosts','native_user_id','originals','existing_owner_key_reuse']);
 if(c.schema!=='workflow-original-request.v1'||c.existing_owner_key_reuse!==true||!ID.test(c.native_user_id)||!Array.isArray(c.originals)||!c.originals.length||c.originals.length>32)fail('current_owned_workflow_upload_required');
 if(!Array.isArray(c.operator_upload_hosts)||!c.operator_upload_hosts.length||c.operator_upload_hosts.length>16||c.operator_upload_hosts.some(h=>typeof h!=='string'||h!==h.toLowerCase()||!/^([a-z0-9-]+\.)+[a-z][a-z0-9-]*$/.test(h)))fail('reviewed_workflow_upload_hosts_required');
 c.originals.forEach(checked);
 if(new Set(c.originals.map(r=>r.native_asset_id)).size!==c.originals.length||c.originals.reduce((n,r)=>n+r.bytes,0)>1024*1024*1024)fail('workflow_original_total_or_duplicate');
 const check=sourceCheck(c);check();
 const admission=createSupervisedAdmission({nativeRoot:c.admission_root,rpc,sourceCheck:check,enabled:true});
 const {Store}=await import(pathToFileURL(join(c.native_root,'server/store.ts')).href);
 const {Keys}=await import(pathToFileURL(join(c.native_root,'server/keys.ts')).href);
 const {WaveSpeed}=await import(pathToFileURL(join(c.native_root,'server/wavespeed.ts')).href);
 const ro=Object.create(Store.prototype);ro.db=new DatabaseSync(safe(join(c.native_data,'workspace.sqlite')),{readOnly:true});ro.db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500');
 let active,uploads=0;
 const message=op=>({op,native_user_id:c.native_user_id,native_asset_id:active.native_asset_id,sha256:active.sha256});
 const proof=user=>{check();if(!active||user!==c.native_user_id)fail('active_workflow_original_required');return rpc(message('current_proof'));};
 const current=()=>{check();const row=rpc(message('original_check'));closed(row,['id','userId','mime','ext','size']);if(row.id!==active.native_asset_id||row.userId!==c.native_user_id||row.mime!==active.mime||row.ext!==MIME[active.mime]||row.size!==active.bytes)fail('workflow_original_changed');return row;};
 const effect=createEffectfulWriter({admission,assertCurrent:()=>{check();current();proof(c.native_user_id);return true;}});
 const send=bytes=>{
  admission.assertHeld();check();proof(c.native_user_id);
  const user=ro.get('user',c.native_user_id);if(!user||user.id!==c.native_user_id||user.role!=='owner'||user.disabled||user.removed)fail('current_native_owner_required');
  const file=safe(join(c.native_data,'keys.secret')),st=fs.lstatSync(file);if(st.size<40||st.size>128||(process.platform==='linux'&&(st.mode&0o077)))fail('existing_owner_key_storage_unsafe');
  const master=Buffer.from(readOriginalBytes(file,st.size).toString('utf8').trim(),'base64');if(master.length!==32)fail('existing_owner_key_unavailable');
  const keys=Object.create(Keys.prototype);keys.store=ro;keys.master=master;keys.env=Object.freeze({});
  const key=Keys.prototype.get.call(keys,'wavespeed');if(!key)fail('existing_owner_key_unavailable');
  const client=new WaveSpeed(()=>key,(url,init)=>{
   if(url!=='https://api.wavespeed.ai/api/v3/media/upload/binary'||init?.method!=='POST'||!(init.body instanceof FormData))fail('fixed_workflow_upload_endpoint_required');
   admission.assertHeld();proof(c.native_user_id);
   return (fetchImpl??fetch)(url,{...init,redirect:'error',signal:AbortSignal.timeout(15000)});
  });
  return effect.initiate(()=>{uploads++;return client.upload(new Blob([bytes],{type:active.mime}),active.native_asset_id+'.'+MIME[active.mime]);}).response;
 };
 const recorder=new WorkflowRecorder({journal:new UploadJournal(c.upload_journal),currentProof:proof,withAdmission:fn=>admission.withAdmission(fn),sourceDigest:check,uploadHosts:c.operator_upload_hosts,enabled:true});
 try{
  for(const ref of c.originals){
   active=ref;const descriptor=rpc(message('original_open'));closed(descriptor,['id','userId','mime','ext','size']);
   const parts=[];let size=0;
   while(true){const row=rpc(message('original_next'));closed(row,['done','base64']);if(typeof row.done!=='boolean'||typeof row.base64!=='string'||row.base64.length>87384)fail('private_workflow_frame_bound');if(row.done){if(row.base64)fail('private_workflow_frame_invalid');break;}
    if(!/^[A-Za-z0-9+/]*={0,2}$/.test(row.base64))fail('private_workflow_frame_invalid');const raw=Buffer.from(row.base64,'base64');if(!raw.length||raw.length>CHUNK||raw.toString('base64')!==row.base64)fail('private_workflow_frame_invalid');parts.push(raw);size+=raw.length;if(size>ref.bytes)fail('workflow_original_changed');}
   const bytes=Buffer.concat(parts,size);if(size!==ref.bytes||digest(bytes)!==ref.sha256)fail('workflow_original_changed');
   await recorder.url(descriptor,current,()=>bytes,send,()=>{});
  }
  return {schema:'workflow-original-results.v1',originals:c.originals,provider_upload_calls:uploads,paid_generation_calls:0};
 }finally{ro.db.close();active=undefined;}
}
