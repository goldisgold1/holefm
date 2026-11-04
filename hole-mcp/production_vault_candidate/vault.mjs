/** Inactive native saved-CRUD adapter. Every business effect uses native bodies. */
import {join} from 'node:path';
import {readFileSync,unlinkSync,lstatSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
import {TOOLS,validate,fail,definitions} from './contracts.mjs';
import {digest,canonical,pick,bounded,fixedPath} from './common.mjs';
const KINDS=['gen_asset','gen_collection','gen_character','gen_prompt','gen_settings','gen_job'];
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const EXT=/^(?:jpg|jpeg|png|webp|gif|avif|heic|mp4|mov|webm|m4v|mp3|wav|m4a|bin)$/;
const ASSET=['id','kind','source','name','mime','ext','size','width','height','createdAt','jobId','modelId','modelLabel','prompt','characterIds','collectionIds','thumb'];
const CHARACTER=['id','name','avatarId','referenceIds','notes','createdAt'];
const PROMPT=['id','name','mode','aspect','prompt','custom'];
const JOB=['id','kind','modelId','label','inputAssetIds','characterIds','prompt','status','assetIds','price','createdAt','updatedAt','batch','chainedId'];
const INPUT=['prompt','negative_prompt','width','height','resolution','aspect_ratio','duration','seed','num_images','num_inference_steps','guidance_scale','output_format','quality','keep_original_sound','character_orientation'];
const SETTINGS={faceSwap:['prompt','backbone'],singleImage:['prompt','backbone'],cloneVideo:['stillPrompt','stillBackbone','motionPrompt','videoModel','keepSound','orientation'],promptLibrary:['backbone','suffix']};
const BODY_ROUTES={
 generation_vault_asset_update:['PATCH /api/generate/assets/:id','asset_id','patch'],generation_vault_assets_collect:['POST /api/generate/assets/collect',null,null],generation_vault_assets_delete:['POST /api/generate/assets/delete',null,null],
 generation_vault_collection_create:['POST /api/generate/collections',null,'body'],generation_vault_collection_update:['PATCH /api/generate/collections/:id','collection_id','body'],generation_vault_collection_delete:['DELETE /api/generate/collections/:id','collection_id',null],
 generation_vault_character_create:['POST /api/generate/characters',null,'body'],generation_vault_character_update:['PATCH /api/generate/characters/:id','character_id','patch'],generation_vault_character_delete:['DELETE /api/generate/characters/:id','character_id',null],
 generation_vault_prompt_put:['PUT /api/generate/prompts/:id','prompt_id','body'],generation_vault_settings_update:['PUT /api/generate/settings',null,'patch'],generation_vault_job_delete:['DELETE /api/generate/jobs/:id','job_id',null]};
export class NativeVaultAdapter{
 constructor({native,readStore,writeStore=null,mediaRoot,binding,current,withAdmission=null,enabled=false}={}){
  if(typeof enabled!=='boolean')fail('invalid_configuration',503);
  this.native=native;this.ro=readStore;this.rw=writeStore;this.mediaRoot=mediaRoot;this.binding=pick(binding,['tenant','subject','user_id']);this.current=current;this.admission=withAdmission;this.enabled=enabled;
 }
 authority(identity,name){
  if(!this.enabled)fail('activation_required');if(!TOOLS[name]||typeof this.current!=='function')fail('current_request_required',401);
  this.native.check();const proof=this.current(identity,name);
  if(proof?.then)fail('synchronous_original_authority_required',503);
  const b=this.binding,p=proof;
  if(!b||!p||p.active!==true||p.tenant!==b.tenant||p.user_id!==b.user_id||p.subject!==b.subject||p.subject!==p.tenant+'.'+p.user_id||
   !p.client_id||!p.grant_id||!p.session_hash||p.subject!==identity.subject||p.tenant!==identity.tenant||p.user_id!==identity.user_id||p.client_id!==identity.client_id||p.grant_id!==identity.grant_id||p.session_hash!==identity.session_hash)fail('identity_binding_mismatch');
  if(!Array.isArray(p.scopes)||!p.scopes.includes(TOOLS[name].scope)||!Array.isArray(p.allowed_tools)||!p.allowed_tools.includes(name))fail('insufficient_scope');
  if(p.user?.id!==b.user_id||!['owner','member'].includes(p.user.role)||!this.native.allowed(this.native.publicUser(p.user),'/api/generate/assets',TOOLS[name].read?'GET':'POST'))fail('native_generate_access_denied');
  return p;
 }
 info(store,kind,id,optional=false){
  if(!KINDS.includes(kind))fail('unknown_native_kind',400);
  const row=store.db.prepare('SELECT id,creator_id,data,updated_at FROM records WHERE kind=? AND id=?').get(kind,id);
  if(!row){if(optional)return;fail('not_found',404);}
  if(row.creator_id!==this.binding.user_id)fail('not_found',404);
  if(Buffer.byteLength(row.data)>64000)fail('native_size_bound',413);
  let data;try{data=JSON.parse(row.data);}catch{fail('native_shape_changed',503);}
  if(!data||typeof data!=='object'||Array.isArray(data)||kind!=='gen_settings'&&(data.id!==id||data.userId!==this.binding.user_id)||kind==='gen_settings'&&id!==this.binding.user_id)fail('native_record_owner_mismatch',503);
  return {...row,data};
 }
 rows(store,kind){
  const counts=store.db.prepare('SELECT count(*) AS n,coalesce(sum(length(data)),0) AS bytes FROM records WHERE kind=? AND creator_id=?').get(kind,this.binding.user_id);
  if(counts.n>2000||counts.bytes>2*1024*1024)fail('native_size_bound',413);
  const values=store.all(kind,this.binding.user_id);
  return values.map(x=>this.info(store,kind,kind==='gen_settings'?this.binding.user_id:x.id).data);
 }
 revision(store){return digest({owner:this.binding,source:this.native.sourcePins,records:KINDS.map(k=>[k,this.rows(store,k).sort((a,b)=>String(a.id??'').localeCompare(String(b.id??'')))])});}
 scoped(store){
  const self=this,owner=this.binding.user_id;
  return Object.freeze({all(kind,userId){if(userId!==owner)fail('native_owner_index_required');return self.rows(store,kind);},get(kind,id){return self.info(store,kind,id,true)?.data;},
   put(kind,id,data,userId){if(!KINDS.includes(kind)||userId!==owner||kind!=='gen_settings'&&(data.id!==id||data.userId!==owner)||kind==='gen_settings'&&id!==owner)fail('native_record_owner_mismatch');
    const row=store.db.prepare('SELECT creator_id FROM records WHERE kind=? AND id=?').get(kind,id);if(row&&row.creator_id!==owner)fail('native_record_owner_mismatch');
    return store.put(kind,id,data,owner);},remove(kind,id){self.info(store,kind,id);store.remove(kind,id);}});
 }
 views(store,intents=[]){
  const media=join(this.mediaRoot,'media'),thumbs=join(this.mediaRoot,'thumbs');
  return this.native.bind({store:this.scoped(store),mediaDir:media,thumbDir:thumbs,join,randomUUID,me:()=>({id:this.binding.user_id}),
   readFileSync:(url,encoding)=>{const path=new URL(url);if(!path.pathname.endsWith('/shared/generate-prompts.json'))fail('native_source_changed',503);this.native.check();return readFileSync(url,encoding);},
   unlinkSync:path=>{if(!intents.some(x=>x.path===path))fail('native_file_effect_rejected');intents.find(x=>x.path===path).requested=true;}});
 }
 projectAsset(a){return {...pick(a,ASSET),native_asset_id:a.id,original_bytes_verified:false,metadata_only:true};}
 project(kind,value){
  if(kind==='asset')return this.projectAsset(value);
  if(kind==='character')return pick(value,CHARACTER);
  if(kind==='prompt')return {...pick(value,PROMPT),cover_present:typeof value.image==='string'};
  if(kind==='job')return {...pick(value,JOB),error_present:!!value.error,saved_input:bounded(Object.fromEntries(Object.entries(pick(value.input??{},INPUT)).filter(([,v])=>['string','number','boolean'].includes(typeof v)))),provider_urls_omitted:true,request_omitted:true,unknown_input_fields_omitted:true};
  if(kind==='collection')return pick(value,['id','name','createdAt','count']);
  return value;
 }
 page(items,a,project=x=>x){const offset=a.offset??0,limit=a.limit??20;return {items:items.slice(offset,offset+limit).map(project),total:items.length,offset,next_offset:offset+limit<items.length?offset+limit:null};}
 settings(value){return Object.fromEntries(Object.entries(SETTINGS).map(([k,fields])=>[k,pick(value[k],fields)]));}
 read(name,a){
  if(this.ro.db.prepare('PRAGMA query_only').get().query_only!==1)fail('readonly_native_store_required',503);
  const v=this.views(this.ro),owner=this.binding.user_id;
  if(name==='generation_vault_assets'){
   if(a.collection_id)this.info(this.ro,'gen_collection',a.collection_id);if(a.character_id)this.info(this.ro,'gen_character',a.character_id);
   const r=v.handlers.get('GET /api/generate/assets')({query:{...pick(a,['source','kind','q']),offset:a.offset??0,limit:a.limit??20,collection:a.collection_id,character:a.character_id}});
   return {total:r.total,items:r.items.map(x=>this.projectAsset(x)),offset:a.offset??0,next_offset:(a.offset??0)+r.items.length<r.total?(a.offset??0)+r.items.length:null};
  }
  if(name==='generation_vault_asset_detail')return this.projectAsset(v.asset(owner,a.asset_id));
  if(name==='generation_vault_collections')return this.page(v.handlers.get('GET /api/generate/collections')({}),a,x=>this.project('collection',x));
  if(name==='generation_vault_collection_detail'){
   const c=this.info(this.ro,'gen_collection',a.collection_id).data;return {collection:this.project('collection',c),members:this.page(v.assets(owner).filter(x=>x.collectionIds.includes(c.id)),a,x=>this.projectAsset(x))};
  }
  if(name==='generation_vault_characters')return this.page(v.handlers.get('GET /api/generate/characters')({}),a,x=>this.project('character',x));
  if(name==='generation_vault_character_detail'){const c=this.info(this.ro,'gen_character',a.character_id).data;for(const id of [c.avatarId,...c.referenceIds].filter(Boolean))this.info(this.ro,'gen_asset',id);return this.project('character',c);}
  if(name==='generation_vault_prompts')return this.page(v.prompts(owner),a,x=>this.project('prompt',x));
  if(name==='generation_vault_prompt_detail'){const p=v.prompts(owner).find(x=>x.id===a.prompt_id);if(!p)fail('not_found',404);return this.project('prompt',p);}
  if(name==='generation_vault_settings')return {settings:this.settings(v.settings(owner)),defaults:this.settings(v.defaults)};
  if(name==='generation_vault_jobs_saved')return this.page(v.jobs(owner).sort((a,b)=>b.createdAt-a.createdAt),a,x=>this.project('job',x));
  if(name==='generation_vault_job_detail'){this.info(this.ro,'gen_job',a.job_id);return this.project('job',v.jobs(owner).find(x=>x.id===a.job_id));}
  fail('unknown_tool',404);
 }
 fileIntent(asset,variant){
  if(!UUID.test(asset.id)||!EXT.test(asset.ext??''))fail('native_asset_path_invalid',503);
  fixedPath(this.mediaRoot,true);const dir=fixedPath(join(this.mediaRoot,variant==='original'?'media':'thumbs'),true).path,path=join(dir,variant==='original'?`${asset.id}.${asset.ext}`:`${asset.id}.webp`);
  let state=null;try{const st=lstatSync(path);if(st.isSymbolicLink()||!st.isFile()||st.nlink!==1)fail('native_asset_path_invalid',503);state=pick(st,['dev','ino','size','mtimeMs','ctimeMs']);}catch(e){if(e.code!=='ENOENT')throw e;}
  return {path,asset_id:asset.id,ext:asset.ext,variant,state,requested:false};
 }
 preflight(store,name,a){
  if(a.asset_id)this.info(store,'gen_asset',a.asset_id);if(a.collection_id)this.info(store,'gen_collection',a.collection_id);if(a.character_id)this.info(store,'gen_character',a.character_id);
  for(const id of a.asset_ids??[])this.info(store,'gen_asset',id);
  for(const id of a.patch?.characterIds??[])this.info(store,'gen_character',id);
  for(const id of [a.body?.avatarId,a.patch?.avatarId,...(a.body?.referenceIds??[]),...(a.patch?.referenceIds??[])].filter(Boolean))this.info(store,'gen_asset',id);
  if(a.prompt_id&&a.prompt_id!=='new')this.info(store,'gen_prompt',a.prompt_id,true);
  let deletes=name==='generation_vault_assets_delete'?a.asset_ids:[];
  if(a.job_id){const j=this.info(store,'gen_job',a.job_id).data;if(a.with_media){if(!Array.isArray(j.assetIds)||j.assetIds.length>20)fail('native_size_bound',413);deletes=j.assetIds;}}
  return [...new Set(deletes)].flatMap(id=>{const asset=this.info(store,'gen_asset',id).data;return ['original','thumb'].map(v=>this.fileIntent(asset,v));});
 }
 mutate(identity,name,a){
  if(!this.rw||typeof this.admission!=='function')fail('native_write_admission_required',503);
  return this.admission(()=>{
   this.authority(identity,name);const owner=this.binding.user_id,key='vault:'+digest({binding:this.binding,request_id:a.request_id}),fingerprint=digest({identity,name,args:a});
   let receipt=this.rw.get('mcp_vault_receipt',key);
   if(receipt){const {integrity,...rest}=receipt;if(integrity!==digest(rest))fail('native_receipt_changed',503);if(receipt.fingerprint!==fingerprint||receipt.userId!==owner)fail('idempotency_conflict',409);return this.cleanup(identity,name,receipt,true);}
   let concurrentReplay=false;
   this.rw.transaction(()=>{
    this.authority(identity,name);const concurrent=this.rw.get('mcp_vault_receipt',key);
    if(concurrent){const {integrity,...rest}=concurrent;if(integrity!==digest(rest))fail('native_receipt_changed',503);if(concurrent.fingerprint!==fingerprint||concurrent.userId!==owner)fail('idempotency_conflict',409);receipt=concurrent;concurrentReplay=true;return;}
    if(this.revision(this.rw)!==a.expected_revision)fail('stale_revision',409);
    const intents=this.preflight(this.rw,name,a),v=this.views(this.rw,intents),[route,idKey,bodyKey]=BODY_ROUTES[name];
    let body=bodyKey?a[bodyKey]:{};
    if(name==='generation_vault_assets_collect')body={ids:a.asset_ids,collectionId:a.collection_id,remove:a.remove};
    if(name==='generation_vault_assets_delete')body={ids:a.asset_ids};
    const result=v.handlers.get(route)({params:{id:idKey?a[idKey]:undefined},body,query:{withMedia:a.with_media===true?true:undefined}});
    if(result?.then)fail('native_handler_became_async',503);
    this.authority(identity,name);const revision=this.revision(this.rw);
    receipt={id:key,userId:owner,fingerprint,name,request_id:a.request_id,binding:pick(identity,['tenant','subject','user_id','client_id','grant_id','session_hash']),revision,result,
     intents:intents.filter(x=>x.requested).map(x=>({...x,path:undefined})),createdAt:Date.now()};
    receipt.integrity=digest(receipt);if(this.rw.get('mcp_vault_receipt',key))fail('idempotency_conflict',409);
    this.rw.put('mcp_vault_receipt',key,receipt,owner);this.rw.audit('mcp_vault_native_mutation',{userId:owner,tool:name,request_id:a.request_id,reason:a.reason,before:a.expected_revision,after:revision},owner);
    this.authority(identity,name);
   });
   return this.cleanup(identity,name,receipt,concurrentReplay);
  });
 }
 cleanup(identity,name,receipt,replayed){
  const doneKey=receipt.id+':cleanup';let done=this.rw.get('mcp_vault_receipt',doneKey);
  try{
   this.authority(identity,name);
   if(done){const {integrity,...rest}=done;if(integrity!==digest(rest)||done.userId!==this.binding.user_id)fail('native_receipt_changed',503);}
   if(!done){
    let removed=0,missing=0;
    for(const intent of receipt.intents){
     this.authority(identity,name);const fresh=this.fileIntent({id:intent.asset_id,ext:intent.ext},intent.variant);
     if(!fresh.state){missing++;continue;}if(canonical(fresh.state)!==canonical(intent.state))fail('native_asset_file_changed',409);
     unlinkSync(fresh.path);removed++;
    }
    this.authority(identity,name);done={id:doneKey,userId:this.binding.user_id,complete:true,removed,missing,at:Date.now()};done.integrity=digest(done);
    this.rw.transaction(()=>{this.authority(identity,name);if(!this.rw.get('mcp_vault_receipt',doneKey))this.rw.put('mcp_vault_receipt',doneKey,done,this.binding.user_id);});
   }
   let value=receipt.result;
   if(name==='generation_vault_asset_update')value=this.projectAsset(value);
   if(name.startsWith('generation_vault_character_')&&!name.endsWith('_delete'))value=this.project('character',value);
   if(name.startsWith('generation_vault_collection_')&&!name.endsWith('_delete'))value=this.project('collection',value);
   if(name==='generation_vault_prompt_put')value=this.project('prompt',value);
   if(name==='generation_vault_settings_update')value=this.settings(value);
   return {data_committed:true,replayed,request_id:receipt.request_id,revision:receipt.revision,result:value,media_cleanup:pick(done,['complete','removed','missing']),provider_called:false};
  }catch(e){return {data_committed:true,request_id:receipt.request_id,media_cleanup_complete:null,code:e.code??'native_cleanup_pending',retry_same_request:true};}
 }
 call(identity,name,args){
  const t=TOOLS[name];if(!t)fail('unknown_tool',404);validate(t.inputSchema,args);this.authority(identity,name);
  let data;
  if(t.read){this.ro.db.exec('BEGIN');try{data={result:this.read(name,args),revision:this.revision(this.ro),store_changed:false};this.ro.db.exec('COMMIT');}catch(e){this.ro.db.exec('ROLLBACK');throw e;}}
  else data=this.mutate(identity,name,args);
  try{this.authority(identity,name);}catch(e){if(data?.data_committed===true)return {data_committed:true,request_id:args.request_id,media_cleanup_complete:null,code:e.code??'authority_changed',retry_same_request:true};throw e;}
  return bounded({...data,server_time:new Date().toISOString(),provider_observed_at:null,provider_refresh_performed:false});
 }
 definitions(){return this.enabled?definitions():[];}
}
