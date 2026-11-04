// Source-bound recording harness. No native constructor, upload, submit,
// refresh, credentials, provider URLs, implicit file import, or model fetch.
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {stripTypeScriptTypes} from 'node:module';

const HERE=fileURLToPath(new URL('.',import.meta.url));
const ID=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/,SHA=/^[0-9a-f]{64}$/;
const fail=code=>{throw Error(code);};
export function canonical(v){if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(v&&typeof v==='object')return '{'+Object.keys(v).sort().filter(k=>v[k]!==undefined).map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';if(v===undefined||typeof v==='number'&&!Number.isFinite(v))fail('noncanonical_studio_material');return JSON.stringify(v);}
export const digest=v=>createHash('sha256').update(typeof v==='string'?v:canonical(v)).digest('hex');
const copy=v=>JSON.parse(canonical(v));
function closed(v,required,optional=[]){if(!v||typeof v!=='object'||Array.isArray(v)||required.some(k=>!Object.hasOwn(v,k))||Object.keys(v).some(k=>!required.includes(k)&&!optional.includes(k)))fail('closed_studio_fields_required');}
function text(v,max=8000){if(typeof v!=='string'||v.length>max)fail('bounded_studio_text_required');noUnsafe(v);return v;}
function id(v){if(typeof v!=='string'||!ID.test(v))fail('native_studio_identifier_required');return v;}
function integer(v,min,max){if(!Number.isSafeInteger(v)||v<min||v>max)fail('bounded_studio_integer_required');return v;}
function ids(v,max=20){if(!Array.isArray(v)||v.length>max||new Set(v).size!==v.length)fail('bounded_unique_native_ids_required');v.forEach(id);return v;}
function noUnsafe(v){
  if(typeof v==='string'&&(/^(?:\/|\\|~\/|@(?:\.\/|\.\.\/))/.test(v)||/(?:https?:\/\/|data:|file:|[A-Za-z]:[\\/]|\\\\|(?:^|\s)@(?:\/|[A-Za-z]:)|(?:^|[\\/])\.\.[\\/])/i.test(v)||/\b(?:hd_[a-f0-9]{64}|sk-[A-Za-z0-9_-]{20,}|hfm_[A-Za-z0-9_-]{20,})\b/.test(v)))fail('studio_url_path_or_credential_forbidden');
}
function deepFreeze(v){if(v&&typeof v==='object'){Object.values(v).forEach(deepFreeze);Object.freeze(v);}return v;}
function modelKind(m){const map={'image':'image','text-to-image':'image','image-to-image':'image','image-edit':'image','video':'video','text-to-video':'video','image-to-video':'video','video-to-video':'video','motion-control':'video'};return map[m.type]??fail('cached_model_output_kind_unverified');}

export function validateRequest(request){
  closed(request,['native_plan_id','expected_native_revision','mode'],['recipe','run']);id(request.native_plan_id);
  if(!SHA.test(request.expected_native_revision))fail('opaque_native_revision_required');
  if(request.mode==='recipe'){
    if(request.run!==undefined)fail('closed_studio_fields_required');
    const r=request.recipe;closed(r,['type','characterIds','sourceIds','count'],['frameIds','notes','backbone','videoModel','promptIds','aspect']);
    if(!['clone_video','face_swap','single_image','prompt_library'].includes(r.type))fail('native_recipe_required');
    ids(r.characterIds,4);if(!r.characterIds.length)fail('native_character_required');ids(r.sourceIds,20);integer(r.count,1,8);
    if(r.frameIds!==undefined){ids(r.frameIds,20);if(r.type!=='clone_video'||r.frameIds.length!==r.sourceIds.length)fail('exact_clone_frame_source_alignment_required');}
    if(r.promptIds!==undefined)ids(r.promptIds,100);
    for(const k of ['notes','backbone','videoModel','aspect'])if(r[k]!==undefined)text(r[k],k==='notes'?2000:k==='aspect'?10:20);
    const n=r.type==='clone_video'?r.sourceIds.length*(r.frameIds?2:1):(r.type==='prompt_library'?(r.promptIds??[]).length:r.sourceIds.length)*r.count;
    if(n<1||n>128)fail('studio_job_count_limit');
  }else if(request.mode==='playground'){
    if(request.recipe!==undefined)fail('closed_studio_fields_required');
    const r=request.run;closed(r,['modelId','input','assets','characterIds','batch'],['label']);
    text(r.modelId,200);if(!/^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)+$/.test(r.modelId))fail('cached_native_model_identifier_required');
    if(r.label!==undefined)text(r.label,120);ids(r.characterIds,4);integer(r.batch,1,8);
    if(!r.input||typeof r.input!=='object'||Array.isArray(r.input)||Object.keys(r.input).length>64||!r.assets||typeof r.assets!=='object'||Array.isArray(r.assets)||Object.keys(r.assets).length>32)fail('bounded_studio_parameters_required');
    for(const [k,v] of Object.entries(r.assets)){id(k);if(Array.isArray(v))ids(v,20);else id(v);if(Object.hasOwn(r.input,k))fail('ambiguous_raw_and_native_asset_parameter');}
    const check=(v,depth=0)=>{if(depth>6)fail('studio_parameter_depth_limit');if(typeof v==='string')noUnsafe(v);if(Array.isArray(v)){if(v.length>64)fail('studio_array_limit');v.forEach(x=>check(x,depth+1));}else if(v&&typeof v==='object'){if(Object.keys(v).length>64)fail('studio_object_limit');for(const [k,x] of Object.entries(v)){if(/^(?:native_asset_id|sha256|from_job|requires|owner|tenant|userId|user_id|key|token|secret|authorization|credential|path|file)$/i.test(k))fail('private_studio_parameter_forbidden');check(x,depth+1);}}};check(r.input);
    if(canonical(r.input).length>60000)fail('studio_input_size_limit');
  }else fail('native_studio_mode_required');
  if(canonical(request).length>100000)fail('studio_request_size_limit');return copy(request);
}

function cleanSchema(s,depth=0){
  if(depth>6||!s||typeof s!=='object'||Array.isArray(s)||Object.hasOwn(s,'$ref')||Object.hasOwn(s,'$dynamicRef'))fail('bounded_local_cached_schema_required');
  const out={},allowed=new Set(['type','enum','minimum','maximum','minLength','maxLength','minItems','maxItems','items','properties','required','additionalProperties','format']);
  const ignored=new Set(['description','title','default','examples','example']);
  for(const k of Object.keys(s))if(!allowed.has(k)&&!ignored.has(k))fail('unsupported_cached_schema_constraint');
  if(s.type!==undefined&&!['string','number','integer','boolean','array','object'].includes(s.type))fail('cached_schema_type_required');
  for(const k of ['type','enum','minimum','maximum','minLength','maxLength','minItems','maxItems','required','format'])if(s[k]!==undefined)out[k]=copy(s[k]);
  if(out.enum&&(!Array.isArray(out.enum)||out.enum.length>100||out.enum.some(x=>x!==null&&!['string','number','boolean'].includes(typeof x))))fail('bounded_cached_enum_required');
  if(out.format&&!['uri','url','uuid','date-time'].includes(out.format))fail('unsupported_cached_schema_format');
  if(s.items!==undefined)out.items=cleanSchema(s.items,depth+1);
  if(s.properties!==undefined){if(!s.properties||typeof s.properties!=='object'||Array.isArray(s.properties)||Object.keys(s.properties).length>64)fail('bounded_cached_schema_properties_required');out.properties={};for(const [k,v] of Object.entries(s.properties)){id(k);out.properties[k]=cleanSchema(v,depth+1);}}
  if(s.additionalProperties!==undefined){if(s.additionalProperties!==false)fail('closed_cached_object_schema_required');out.additionalProperties=false;}
  return out;
}
function validateValue(v,s,path,depth=0){
  if(depth>6)fail('studio_parameter_depth_limit');
  if(v&&typeof v==='object'&&!Array.isArray(v)&&(Object.hasOwn(v,'native_asset_id')||Object.hasOwn(v,'from_job'))){
    if(Object.hasOwn(v,'native_asset_id')){closed(v,['native_asset_id','sha256']);id(v.native_asset_id);if(!SHA.test(v.sha256))fail('owned_hash_bound_native_asset_required');}
    else{closed(v,['from_job','requires']);id(v.from_job);if(v.requires!=='qa_pass')fail('native_dependency_qa_required');}
    if(s.type&&s.type!=='string')fail('native_asset_parameter_type_mismatch');return;
  }
  if(typeof v==='string')text(v,32000);
  const field=[...path].reverse().find(x=>typeof x==='string')??'';
  if(typeof v==='string'&&/^(?:(?:reference|ref|input|source|first|last)_)?(?:image|video|audio|mask)(?:_urls?|s|_\d+)?$|^(?:url|uri|file_url|first_frame|last_frame)$/.test(field))fail('media_requires_owned_native_asset');
  if(v===null||!['string','number','boolean','object'].includes(typeof v))fail('unsupported_studio_parameter_value');
  const type=Array.isArray(v)?'array':typeof v;
  if(s.type&&s.type!==type&&!(s.type==='integer'&&Number.isSafeInteger(v)))fail('cached_model_parameter_type_mismatch');
  if(s.enum&&!s.enum.some(x=>canonical(x)===canonical(v)))fail('cached_model_parameter_enum_mismatch');
  if(typeof v==='number'&&(!Number.isFinite(v)||s.minimum!==undefined&&v<s.minimum||s.maximum!==undefined&&v>s.maximum))fail('cached_model_parameter_range_mismatch');
  if(typeof v==='string'&&(s.minLength!==undefined&&v.length<s.minLength||s.maxLength!==undefined&&v.length>s.maxLength))fail('cached_model_parameter_length_mismatch');
  if(typeof v==='string'&&['uri','url'].includes(s.format))fail('media_url_requires_owned_native_asset');
  if(Array.isArray(v)){
    if(v.length>64||s.minItems!==undefined&&v.length<s.minItems||s.maxItems!==undefined&&v.length>s.maxItems||!s.items&&v.length)fail('cached_model_array_bounds_required');
    v.forEach((x,i)=>validateValue(x,s.items,[...path,i],depth+1));
  }else if(v&&typeof v==='object'){
    if(!s.properties)fail('closed_cached_object_schema_required');
    for(const k of Object.keys(v)){if(!Object.hasOwn(s.properties,k))fail('unknown_cached_model_parameter');validateValue(v[k],s.properties[k],[...path,k],depth+1);}
    for(const k of s.required??[])if(v[k]===undefined||v[k]==='')fail('required_cached_model_parameter_missing');
  }
}
function sourceMaterial(){
  const manifest=JSON.parse(fs.readFileSync(join(HERE,'source-manifest.json'),'utf8'));
  const files={};for(const [name,sha] of Object.entries(manifest.native_source)){
    const path=join(HERE,'native_source',name),st=fs.lstatSync(path);
    if(!st.isFile()||st.isSymbolicLink()||st.nlink!==1)fail('native_studio_source_changed');
    const bytes=fs.readFileSync(path);if(digest(bytes.toString('utf8'))!==sha)fail('native_studio_source_changed');files[name]=bytes.toString('utf8');
  }
  return {manifest,files,source_digest:digest(manifest.native_source)};
}
function exactBetween(source,start,end){if(source.split(start).length!==2)fail('native_studio_source_anchor_changed');const a=source.indexOf(start),b=source.indexOf(end,a);if(b<0)fail('native_studio_source_anchor_changed');return source.slice(a,b);}
function compileNative(source){
  const constants=exactBetween(source,'export const DEFAULT_SETTINGS:GenSettings=',"const MIME:");
  const ref=exactBetween(source,'export function refField(', '/** wavespeedFor:');
  const settings=exactBetween(source,'  const settings=(userId:string)', '  async function compose(');
  const compose=exactBetween(source,'  async function compose(', '  const seed:GenPrompt[]=').replace(/\n  \/\/[^\n]*Prompt Library:[\s\S]*$/,'');
  const prompts=exactBetween(source,'  function prompts(userId:string)', '  function register(');
  const block=exactBetween(source,"    app.post('/api/generate/run',", "    app.get('/api/generate/jobs',");
  const run=block.slice(block.indexOf('async(req:any)=>'),block.lastIndexOf(');'));
  const nativeIds=source.split('\n').find(line=>line.trim().startsWith('const ids=z.array(z.string().max(80)).max(500);'));
  if(!nativeIds)fail('native_studio_source_anchor_changed');
  const program=(constants+ref+settings+compose+prompts+'\n'+nativeIds+'\nconst run='+run+';').replaceAll('export ','');
  return new Function('store','asset','wsUrl','submit','wavespeedFor','randomUUID','seed','uid','z',stripTypeScriptTypes(program,{mode:'strip'})+'\nreturn {compose,run,settings,fillPrompt,refField,BACKBONES,VIDEO_MODELS,DEFAULT_SETTINGS};');
}

export async function planStudio(request,capture){
  request=validateRequest(request);
  closed(capture,['schema','native_plan_id','native_revision','native_user_id','tenant','subject','role','generate_mode','settings','assets','characters','prompts','catalog']);
  if(capture.schema!=='native-studio-capture.v1'||capture.tenant!=='main'||capture.role!=='owner'||capture.generate_mode!==true||capture.subject!=='main.'+capture.native_user_id)fail('verified_current_native_studio_owner_required');
  id(capture.native_user_id);if(capture.native_plan_id!==request.native_plan_id||capture.native_revision!==request.expected_native_revision)fail('stale_native_studio_revision');
  if(!Array.isArray(capture.assets)||capture.assets.length>256||!Array.isArray(capture.characters)||capture.characters.length>64||!Array.isArray(capture.prompts)||capture.prompts.length>100)fail('bounded_saved_studio_capture_required');
  closed(capture.catalog,['source','cached_at','models']);
  if(capture.catalog.source!=='native_WaveSpeed.models.cache'||!Number.isSafeInteger(capture.catalog.cached_at)||capture.catalog.cached_at<1||!Array.isArray(capture.catalog.models)||!capture.catalog.models.length||capture.catalog.models.length>128)fail('saved_native_model_catalog_required');
  const {files,source_digest}=sourceMaterial(),used=new Map(),recorded=[],assets=new Map(),characters=new Map(),prompts=new Map(),models=new Map();
  for(const a of capture.assets){id(a.id);if(a.userId!==capture.native_user_id||!SHA.test(a.sha256)||!['image','video','audio'].includes(a.kind)||typeof a.mime!=='string'||!a.mime.startsWith(a.kind+'/')||!Number.isSafeInteger(a.size)||a.size<1||a.size>512*1024*1024||assets.has(a.id))fail('owned_hash_bound_native_asset_required');assets.set(a.id,copy(a));}
  for(const c of capture.characters){id(c.id);if(c.userId!==capture.native_user_id||characters.has(c.id))fail('owned_native_character_required');ids(c.referenceIds,14);if(c.avatarId!==undefined)id(c.avatarId);characters.set(c.id,copy(c));}
  for(const p of capture.prompts){id(p.id);if(p.userId!==capture.native_user_id||prompts.has(p.id))fail('owned_native_prompt_required');prompts.set(p.id,copy(p));}
  for(const m of capture.catalog.models){if(typeof m.modelId!=='string'||models.has(m.modelId)||!m.params||typeof m.params!=='object'||Array.isArray(m.params)||!Array.isArray(m.required)||m.required.some(k=>!Object.hasOwn(m.params,k)))fail('saved_native_model_catalog_invalid');models.set(m.modelId,copy(m));}
  const asset=(user,id)=>{const a=assets.get(id);if(user!==capture.native_user_id||!a)fail('owned_native_asset_not_found');return copy(a);};
  const store=Object.freeze({get(kind,id){
    if(kind==='gen_settings'&&id===capture.native_user_id)return copy(capture.settings);
    if(kind==='gen_character')return characters.has(id)?copy(characters.get(id)):undefined;
    if(kind==='gen_prompt')return prompts.has(id)?copy(prompts.get(id)):undefined;
    if(kind==='gen_asset')return assets.has(id)?copy(assets.get(id)):undefined;
    fail('unknown_native_studio_read');
  },all(kind,user){if(user!==capture.native_user_id||!['gen_prompt','gen_asset'].includes(kind))fail('indexed_owned_native_studio_read_required');return [...(kind==='gen_prompt'?prompts:assets).values()].map(copy);},put(){fail('native_studio_write_forbidden');},remove(){fail('native_studio_write_forbidden');}});
  const wsUrl=async a=>{const fresh=asset(capture.native_user_id,a.id);used.set(a.id,fresh);return 'studio-asset:'+a.id;};
  const submit=async(user,spec)=>{if(user!==capture.native_user_id||recorded.length>=128)fail('studio_job_count_limit');const row={id:'recording_'+(recorded.length+1),userId:user,...copy(spec)};recorded.push(row);return row;};
  const wavespeedFor=user=>{if(user!==capture.native_user_id)fail('verified_current_native_studio_owner_required');return Object.freeze({models:async()=>[...models.values()].map(copy),upload(){fail('native_upload_forbidden');},submit(){fail('native_submit_forbidden');},result(){fail('native_refresh_forbidden');}});};
  let parseCalls=0,batch=0;
  const fluent=new Proxy(function(){return fluent;},{get:(_t,k)=>k==='parse'?v=>{parseCalls++;return v;}:fluent,apply:()=>fluent});
  const pure=compileNative(files['generate.ts'])(store,asset,wsUrl,submit,wavespeedFor,()=> 'recording_batch_'+(++batch),JSON.parse(files['generate-prompts.json']),req=>req.user.id,fluent);
  if(request.mode==='recipe')await pure.compose(capture.native_user_id,request.recipe);
  else await pure.run({body:request.run,user:{id:capture.native_user_id}});
  if(recorded.length<1)fail('native_studio_empty_plan');
  const replaceRefs=v=>{
    if(typeof v==='string'&&v.startsWith('studio-asset:')){const a=asset(capture.native_user_id,v.slice(13));used.set(a.id,a);return {native_asset_id:a.id,sha256:a.sha256};}
    if(Array.isArray(v))return v.map(replaceRefs);
    if(v&&typeof v==='object')return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,replaceRefs(x)]));
    if(typeof v==='string')noUnsafe(v);return v;
  };
  const jobs=[];
  function job(spec,key,outputKind,dependencies=[]){
    const m=models.get(spec.modelId);if(!m)fail('cached_native_model_missing');if(modelKind(m)!==outputKind)fail('cached_model_recipe_kind_mismatch');
    const schema={type:'object',properties:Object.fromEntries(Object.entries(m.params).map(([k,s])=>{id(k);if(/^(?:key|token|secret|authorization|owner|tenant|userId|user_id|path|file)$/i.test(k))fail('unsafe_cached_parameter_selector');return [k,cleanSchema(s)];})),required:copy(m.required),additionalProperties:false};
    const input=replaceRefs(spec.input);validateValue(input,schema,[]);
    const value={key,native_kind:spec.kind,output_kind:outputKind,model_id:m.modelId,label:text(spec.label,160),prompt:text(spec.prompt??'',32000),input,
      character_ids:copy(spec.characterIds),input_asset_ids:copy(spec.inputAssetIds),dependencies,model_schema:schema,
      price:{base_price:Number.isFinite(m.basePrice)&&m.basePrice>=0?String(m.basePrice):null,currency:null,unit:null,source:'native_cached_WsModel.basePrice',catalog_cached_at:capture.catalog.cached_at,model_digest:digest(m)},
      approval_requirement:{separate_exact_paid_confirmation:true,verified_ceiling_required:true}};
    for(const aid of value.input_asset_ids){const a=asset(capture.native_user_id,aid);used.set(aid,a);}
    value.job_digest=digest(value);jobs.push(value);
  }
  for(const row of recorded){
    const key='studio_job_'+String(jobs.length+1).padStart(3,'0'),kind=row.kind==='clone_video'?(row.next?'image':'video'):request.mode==='playground'?modelKind(models.get(row.modelId)??{}):'image';
    job(row,key,kind);
    if(row.next){const next={kind:row.kind,modelId:row.next.modelId,label:row.next.label,input:{...row.next.input,image:{from_job:key,requires:'qa_pass'}},inputAssetIds:row.inputAssetIds.slice(0,1),characterIds:row.characterIds,prompt:row.next.prompt};job(next,'studio_job_'+String(jobs.length+1).padStart(3,'0'),'video',[key]);}
  }
  const merged=pure.settings(capture.native_user_id),effective={};
  for(const [section,defaults] of Object.entries(pure.DEFAULT_SETTINGS))effective[section]=Object.fromEntries(Object.keys(defaults).map(k=>[k,merged[section][k]]));
  const plan={schema:'native-studio-job-dag.v1',native_plan_id:request.native_plan_id,native_revision:request.expected_native_revision,request_digest:digest(request),source_digest,
    saved_catalog:{digest:digest(capture.catalog),cached_at:capture.catalog.cached_at,provider_observed_at:null},effective_settings:effective,
    owned_assets:[...used.values()].map(a=>({native_asset_id:a.id,sha256:a.sha256,kind:a.kind,mime:a.mime,bytes:a.size})).sort((a,b)=>a.native_asset_id.localeCompare(b.native_asset_id)),jobs,
    legacy_hazards:['native_refresh_automatically_submits_saved_next_without_qa_or_exact_step_approval','native_retry_has_no_durable_paid_intent_or_uncertain_request_fence','native_basePrice_has_no_verified_currency_or_charge_basis'],
    effect_counters:{uploads:0,provider_submissions:0,provider_refreshes:0,provider_model_reads:0,native_writes:0},native_parse_calls:parseCalls};
  if(canonical(plan).length>1500000)fail('studio_plan_size_limit');
  noUnsafe(canonical(plan));plan.plan_digest=digest(plan);return deepFreeze(plan);
}
