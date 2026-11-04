// Fixed native prototypes only. Never boot Generate/Store/Keys or HTTP routes.
import fs from 'node:fs';
import {join,resolve} from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {stripTypeScriptTypes} from 'node:module';
import {validateRequest,canonical} from '../../../production_studio_recipe_candidate/planner.mjs';

const HERE=fileURLToPath(new URL('.',import.meta.url));
const SHA=/^[a-f0-9]{64}$/,ID=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/;
const NATIVE=["server/index.ts", "server/accounts.ts", "server/app.ts", "server/front.ts", "server/keys.ts", "server/store.ts", "server/generate.ts", "server/team.ts", "server/scopes.ts", "server/wavespeed.ts", "server/lock_fd.py", "server/native_admission.py", "server/production-native-writers.mjs", "server/production-node-admission.mjs", "server/production-upload.mjs", "server/production-writer-runtime.mjs", "shared/generate-prompts.json", "server/production-request-runtime.mjs"];
const fail=code=>{throw Error(code);};
export const hash=b=>createHash('sha256').update(b).digest('hex');
function closed(v,keys){if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join('|')!==[...keys].sort().join('|'))fail('closed_native_context_configuration_required');}
export function safe(path){let p=resolve(path);if(fs.realpathSync(p)!==p)fail('native_context_path_unsafe');for(let q=p;;q=resolve(q,'..')){if(fs.lstatSync(q).isSymbolicLink())fail('native_context_path_unsafe');if(resolve(q,'..')===q)break;}const s=fs.lstatSync(p);if(!s.isFile()||s.nlink!==1)fail('native_context_path_unsafe');return p;}
export function checkSources(c){
  const names=[...NATIVE,'context/native_context.mjs','context/worker.mjs','context/context.py','context/child_exec.py','planner/planner.mjs','planner/source-manifest.json'];
  if(Object.keys(c.pins??{}).sort().join('|')!==names.sort().join('|'))fail('exact_native_context_source_pins_required');
  for(const name of names){const p=name.startsWith('context/')?join(HERE,name.slice(8)):name.startsWith('planner/')?join(HERE,'../../../production_studio_recipe_candidate',name.slice(8)):join(c.native_root,name);if(!SHA.test(c.pins[name])||hash(fs.readFileSync(safe(p)))!==c.pins[name])fail('native_context_source_changed');}
}
function base(c){
  closed(c,['schema','native_root','native_data','native_user_id','pins','action','request','existing_owner_key_reuse']);
  if(c.schema!=='native-studio-context-request.v1'||!ID.test(c.native_user_id)||!['read_saved','capture_catalog'].includes(c.action)||typeof c.existing_owner_key_reuse!=='boolean')fail('native_context_request_required');
  checkSources(c);
}
async function readonly(c){
  const {Store}=await import(pathToFileURL(join(c.native_root,'server/store.ts')).href);
  const store=Object.create(Store.prototype),path=safe(join(c.native_data,'workspace.sqlite'));
  store.db=new DatabaseSync(path,{readOnly:true});store.db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500');
  const u=store.get('user',c.native_user_id);
  if(!u||u.id!==c.native_user_id||u.role!=='owner'||u.disabled||u.removed){store.db.close();fail('current_native_main_owner_required');}
  return store;
}
function constants(c){
  const source=fs.readFileSync(safe(join(c.native_root,'server/generate.ts')),'utf8');
  const first=source.indexOf('export const DEFAULT_SETTINGS:'),end=source.indexOf('const MIME:',first);
  if(first<0||end<first||source.indexOf('export const DEFAULT_SETTINGS:',first+1)>=0)fail('native_settings_constants_missing');
  return new Function(stripTypeScriptTypes(source.slice(first,end).replaceAll('export ',''),{mode:'strip'})+'\nreturn {DEFAULT_SETTINGS,BACKBONES,VIDEO_MODELS};')();
}
function pick(row,keys){return Object.fromEntries(keys.filter(k=>row[k]!==undefined).map(k=>[k,row[k]]));}
export async function readSaved(c){
  base(c);if(c.action!=='read_saved'||c.existing_owner_key_reuse!==false)fail('read_only_native_context_required');
  const request=validateRequest(c.request),store=await readonly(c);
  try{
    const {DEFAULT_SETTINGS,BACKBONES,VIDEO_MODELS}=constants(c),saved=store.get('gen_settings',c.native_user_id)??{};
    const settings=Object.fromEntries(Object.keys(DEFAULT_SETTINGS).map(key=>[key,{...DEFAULT_SETTINGS[key],...saved[key]}]));
    const wanted=request.mode==='recipe'?request.recipe:request.run;
    const characters=(wanted.characterIds??[]).map(id=>{
      const row=store.get('gen_character',id);
      if(!row||row.id!==id||row.userId!==c.native_user_id||!Array.isArray(row.referenceIds)||row.referenceIds.length>14)fail('owned_native_character_required');
      return pick(row,['id','userId','name','avatarId','referenceIds','notes','createdAt']);
    });
    const assetIDs=new Set(characters.flatMap(row=>[row.avatarId,...row.referenceIds]).filter(Boolean));
    if(request.mode==='recipe')for(const id of [...wanted.sourceIds,...wanted.frameIds??[]])assetIDs.add(id);
    else for(const ids of Object.values(wanted.assets))for(const id of Array.isArray(ids)?ids:[ids])assetIDs.add(id);
    if(assetIDs.size>128)fail('bounded_native_asset_context_required');
    const assets=[...assetIDs].sort().map(id=>{
      const row=store.get('gen_asset',id);
      if(!ID.test(id)||!row||row.id!==id||row.userId!==c.native_user_id||!['image','video','audio'].includes(row.kind)||!Number.isSafeInteger(row.size)||row.size<1||row.size>512*1024*1024)fail('owned_native_asset_required');
      // Cached provider locations, prompts and arbitrary unknown fields never
      // leave this private native read. Manual/native records are not written.
      return pick(row,['id','userId','kind','source','name','mime','ext','size','width','height','createdAt','characterIds','collectionIds']);
    });
    const prompts=(request.mode==='recipe'?wanted.promptIds??[]:[]).map(id=>store.get('gen_prompt',id)).filter(Boolean).map(row=>{
      if(row.userId!==c.native_user_id)fail('owned_native_prompt_required');return pick(row,['id','userId','name','mode','aspect','prompt','custom']);
    });
    const model_ids=request.mode==='playground'?[wanted.modelId]:[...new Set([...Object.values(BACKBONES),...Object.values(VIDEO_MODELS)].map(x=>x.modelId))];
    const result={schema:'native-studio-saved-records.v1',native_user_id:c.native_user_id,settings,characters,assets,prompts,model_ids};
    if(Buffer.byteLength(canonical(result))>1000000)fail('native_saved_context_size_limit');checkSources(c);return result;
  }finally{store.db.close();}
}

export async function captureCatalog(c,rpc,{fetchImpl=fetch,now=()=>Date.now()}={}){
  base(c);if(c.action!=='capture_catalog'||c.existing_owner_key_reuse!==true||c.request!==null||typeof rpc!=='function')fail('explicit_native_catalog_capture_required');
  // The original Python request thread holds shared native admission through
  // this fixed child. Only it can answer fresh proof; no bearer goes to Node.
  const proof=()=>{checkSources(c);const v=rpc({op:'current_catalog_proof',native_user_id:c.native_user_id});closed(v,['schema','native_user_id','current']);if(v.schema!=='current-studio-catalog-proof.v1'||v.native_user_id!==c.native_user_id||v.current!==true)fail('current_original_catalog_authority_required');};
  proof();const store=await readonly(c);
  let master;
  try{
    proof();
    const {Keys}=await import(pathToFileURL(join(c.native_root,'server/keys.ts')).href);
    const {WaveSpeed}=await import(pathToFileURL(join(c.native_root,'server/wavespeed.ts')).href);
    const keyFile=safe(join(c.native_data,'keys.secret')),st=fs.lstatSync(keyFile);
    if(st.size<40||st.size>128||process.platform==='linux'&&(st.mode&0o077))fail('existing_owner_key_storage_unsafe');
    master=Buffer.from(fs.readFileSync(keyFile,'utf8').trim(),'base64');if(master.length!==32)fail('existing_owner_key_unavailable');
    const keys=Object.create(Keys.prototype);keys.store=store;keys.master=master;keys.env=Object.freeze({});
    proof();const key=Keys.prototype.get.call(keys,'wavespeed');if(!key)fail('existing_owner_key_unavailable');
    let calls=0;
    const ws=Object.create(WaveSpeed.prototype);ws.key=()=>{proof();return key;};ws.now=now;ws.base='https://api.wavespeed.ai/api/v3';
    ws.fetchImpl=async(url,init)=>{
      proof();if(url!=='https://api.wavespeed.ai/api/v3/models'||init?.method||init?.body||++calls!==1)fail('fixed_read_only_models_endpoint_required');
      const response=await fetchImpl(url,{...init,redirect:'error',signal:AbortSignal.timeout(15000)});
      const declared=response.headers.get('content-length');if(declared!==null&&(!/^\d+$/.test(declared)||Number(declared)>16*1024*1024))fail('native_catalog_size_limit');
      // Bound actual bytes even if the provider omits Content-Length. The real
      // native call/toModel remains unchanged; it receives this bounded JSON.
      let bytes=0;const chunks=[];if(!response.body)fail('native_catalog_response_required');
      for await(const chunk of response.body){bytes+=chunk.byteLength;if(bytes>16*1024*1024)fail('native_catalog_size_limit');chunks.push(Buffer.from(chunk));}
      proof();return {ok:response.ok,status:response.status,json:async()=>{const parsed=JSON.parse(Buffer.concat(chunks).toString('utf8'));if(Array.isArray(parsed?.data)&&parsed.data.length>4096)fail('bounded_native_catalog_required');return parsed;}};
    };
    const models=await WaveSpeed.prototype.models.call(ws,false);
    if(!Array.isArray(models)||!models.length||models.length>4096||new Set(models.map(m=>m.modelId)).size!==models.length)fail('bounded_native_catalog_required');
    for(const m of models)if(!/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)+$/.test(m.modelId)||!Number.isFinite(m.basePrice)||m.basePrice<0||!m.params||typeof m.params!=='object'||Array.isArray(m.params)||Object.keys(m.params).length>128||!Array.isArray(m.required)||m.required.some(k=>!Object.hasOwn(m.params,k)))fail('native_catalog_model_invalid');
    proof();const result={schema:'native-studio-catalog-capture.v1',source:'native_WaveSpeed.models.cache',cached_at:ws.cache.at,provider_observed_at:null,models,provider_model_reads:calls,paid_generation_calls:0,uploads:0};
    if(Buffer.byteLength(canonical(result))>16*1024*1024)fail('native_catalog_size_limit');return JSON.parse(canonical(result));
  }finally{master?.fill(0);store.db.close();}
}
