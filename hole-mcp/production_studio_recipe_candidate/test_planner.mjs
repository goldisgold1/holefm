import test from 'node:test';
import assert from 'node:assert/strict';
import {planStudio,digest,canonical,validateRequest} from './planner.mjs';

let network=0;globalThis.fetch=()=>{network++;throw Error('Network forbidden in Studio planning');};
const rev=digest('synthetic-saved-native-revision');
const media={type:'string',format:'uri'},images={type:'array',items:media,maxItems:14};
function fixture(){
  const model=(modelId,type,params,required=[])=>({modelId,type,name:'Synthetic '+modelId,basePrice:0.125,params:structuredClone(params),required});
  const asset=(id,kind='image')=>({id,userId:'owner1',kind,mime:kind==='video'?'video/mp4':'image/png',size:10,sha256:digest('original-'+id),name:'Synthetic',characterIds:[],collectionIds:[],manual_unknown:'preserve'});
  return {schema:'native-studio-capture.v1',native_plan_id:'native-plan-1',native_revision:rev,native_user_id:'owner1',tenant:'main',subject:'main.owner1',role:'owner',generate_mode:true,
    settings:{faceSwap:{prompt:'KEEP {{refs}} source {{source}}. {{notes}}',backbone:'NBP',manual_unknown:'not emitted'},singleImage:{prompt:'NEW {{refs}} from {{source}} {{notes}}',backbone:'SD5'},cloneVideo:{stillPrompt:'IDENTITY {{refs}} into {{source}} {{notes}}',stillBackbone:'gpt2',motionPrompt:'MOTION {{refs}} {{source}} {{notes}}',keepSound:false,orientation:'image',videoModel:'pro'},promptLibrary:{backbone:'NBP',suffix:'{{refs}}. {{notes}}'}},
    assets:[asset('ref'),asset('source'),asset('frame'),asset('video','video'),asset('other-ref')],
    characters:[{id:'character',userId:'owner1',name:'Synthetic',referenceIds:['ref'],createdAt:1}],
    prompts:[{id:'own-prompt',userId:'owner1',name:'Saved prompt',prompt:'SAVED exact prompt',mode:'sfw',custom:true,aspect:'4:5'}],
    catalog:{source:'native_WaveSpeed.models.cache',cached_at:1700000000000,models:[
      ...['google/nano-banana-pro/edit','bytedance/seedream-v5.0-pro/edit','openai/gpt-image-2/edit','google/nano-banana-2.1/edit'].map(x=>model(x,'image',{prompt:{type:'string',maxLength:32000},images,aspect_ratio:{type:'string',enum:['4:5','9:16']}},['images','prompt'])),
      ...['kwaivgi/kling-v3.0-std/motion-control','kwaivgi/kling-v3.0-pro/motion-control'].map(x=>model(x,'video',{prompt:{type:'string'},video:media,image:media,character_orientation:{type:'string',enum:['image','video']},keep_original_sound:{type:'boolean'}},['video','image'])),
      model('fixture/video','video',{prompt:{type:'string'},reference_images:images,duration:{type:'integer',minimum:1,maximum:15},flag:{type:'boolean'}},['duration']),
      model('fixture/image','image',{prompt:{type:'string'},images,aspect:{type:'string',enum:['tall','square']}},['prompt'])]}};
}
const recipe=(type,patch={})=>({native_plan_id:'native-plan-1',expected_native_revision:rev,mode:'recipe',recipe:{type,characterIds:['character'],sourceIds:type==='clone_video'?['video']:type==='prompt_library'?[]:['source'],count:1,...patch}});
const run=(patch={})=>({native_plan_id:'native-plan-1',expected_native_revision:rev,mode:'playground',run:{modelId:'fixture/video',input:{prompt:'explicit video',duration:5},assets:{},characterIds:[],batch:1,...patch}});

test('actual native face_swap uses saved prompt/model and owned ordered references without effects',async()=>{
  const f=fixture(),before=canonical(f),p=await planStudio(recipe('face_swap',{notes:'EXACT notes',count:2,aspect:'9:16'}),f);
  assert.equal(p.jobs.length,2);assert.equal(p.jobs[0].model_id,'google/nano-banana-pro/edit');assert.equal(p.jobs[0].prompt,'KEEP @image_1 source @image_2. EXACT notes');
  assert.deepEqual(p.jobs[0].input.images.map(x=>x.native_asset_id),['ref','source']);assert.equal(p.jobs[0].input.aspect_ratio,'9:16');
  assert.equal(p.price,undefined);assert.equal(p.jobs[0].price.currency,null);assert.equal(p.jobs[0].price.base_price,'0.125');
  assert.equal(p.jobs[0].approval_requirement.separate_exact_paid_confirmation,true);assert.equal(canonical(f),before);assert.equal(network,0);assert.ok(Object.isFrozen(p.jobs[0].input));
  assert.deepEqual(Object.values(p.effect_counters),[0,0,0,0,0]);
});
test('actual native single_image preserves separate saved setting and native fallback constants',async()=>{
  const f=fixture(),p=await planStudio(recipe('single_image',{notes:'note'}),f);
  assert.equal(p.jobs[0].model_id,'bytedance/seedream-v5.0-pro/edit');assert.equal(p.jobs[0].prompt,'NEW @image_1 from @image_2 note');
  const fallback=await planStudio(recipe('single_image',{backbone:'native-unknown'}),f);assert.equal(fallback.jobs[0].model_id,'google/nano-banana-pro/edit');
});
test('actual native clone frame expands identity image into QA-gated motion and separate approval',async()=>{
  const p=await planStudio(recipe('clone_video',{frameIds:['frame'],notes:'MATCH'}),fixture());
  assert.equal(p.jobs.length,2);const [first,next]=p.jobs;
  assert.equal(first.output_kind,'image');assert.equal(first.model_id,'openai/gpt-image-2/edit');assert.equal(first.prompt,'IDENTITY @image_1 into @image_2 MATCH');
  assert.deepEqual(first.input.images.map(x=>x.native_asset_id),['ref','frame']);assert.equal(next.output_kind,'video');assert.equal(next.model_id,'kwaivgi/kling-v3.0-pro/motion-control');
  assert.deepEqual(next.dependencies,[first.key]);assert.deepEqual(next.input.image,{from_job:first.key,requires:'qa_pass'});assert.equal(next.input.video.native_asset_id,'video');
  assert.equal(next.input.keep_original_sound,false);assert.equal(next.input.character_orientation,'image');assert.equal(next.prompt,'MOTION @image_1 the scene MATCH');
  assert.ok(p.jobs.every(x=>x.approval_requirement.verified_ceiling_required));assert.notEqual(first.job_digest,next.job_digest);
});
test('actual native clone without frame stays one motion job using saved first identity ref',async()=>{
  const p=await planStudio(recipe('clone_video',{count:3}),fixture());assert.equal(p.jobs.length,1);assert.equal(p.jobs[0].output_kind,'video');assert.deepEqual(p.jobs[0].dependencies,[]);assert.equal(p.jobs[0].input.image.native_asset_id,'ref');
});
test('actual native prompt library exact saved prompt, suffix, aspect and count',async()=>{
  const p=await planStudio(recipe('prompt_library',{promptIds:['own-prompt'],count:3,notes:'note'}),fixture());assert.equal(p.jobs.length,3);assert.equal(p.jobs[0].prompt,'SAVED exact prompt\n@image_1. note');assert.equal(p.jobs[0].input.aspect_ratio,'4:5');
  const r=await planStudio(recipe('prompt_library',{promptIds:['own-prompt'],aspect:'9:16'}),fixture());assert.equal(r.jobs[0].input.aspect_ratio,'9:16');
});
test('actual native Playground video uses saved schema and native character reference prepend',async()=>{
  const p=await planStudio(run({assets:{reference_images:['source']},characterIds:['character'],batch:2}),fixture());assert.equal(p.jobs.length,2);assert.equal(p.native_parse_calls,1);
  assert.deepEqual(p.jobs[0].input.reference_images.map(x=>x.native_asset_id),['ref','source']);assert.equal(p.jobs[0].output_kind,'video');assert.equal(p.jobs[0].input.duration,5);
});
test('actual native Playground reference limit and scalar input preserve native values',async()=>{
  const f=fixture();f.catalog.models.find(m=>m.modelId==='fixture/video').params.reference_images.maxItems=1;
  const p=await planStudio(run({input:{duration:8,flag:false},assets:{reference_images:['source']},characterIds:['character']}),f);
  assert.deepEqual(p.jobs[0].input.reference_images.map(x=>x.native_asset_id),['source']);assert.equal(p.jobs[0].prompt,'');assert.equal(p.jobs[0].input.flag,false);
});
test('deterministic immutable plan fingerprints include exact source settings catalog and caller counts',async()=>{
  const f=fixture(),a=await planStudio(recipe('face_swap'),f),b=await planStudio(recipe('face_swap'),f);assert.equal(a.plan_digest,b.plan_digest);
  f.settings.faceSwap.prompt+=' CHANGED';assert.notEqual((await planStudio(recipe('face_swap'),f)).plan_digest,a.plan_digest);
  assert.throws(()=>{a.jobs[0].input.prompt='mutate';},TypeError);
});
test('strict native owner, tenant, mode, revision and owned asset boundaries',async()=>{
  for(const patch of [{tenant:'agency'},{subject:'main.other'},{role:'member'},{generate_mode:false},{native_revision:digest('stale')}])await assert.rejects(planStudio(recipe('face_swap'),{...fixture(),...patch}),/owner_required|stale_native/);
  const f=fixture();f.assets[0].userId='other';await assert.rejects(planStudio(recipe('face_swap'),f),/owned_hash/);
  const g=fixture();g.characters[0].userId='other';await assert.rejects(planStudio(recipe('face_swap'),g),/owned_native_character/);
});
test('closed caller fields reject identity, budget, approval, paths, URLs and forged dependency objects',async()=>{
  for(const k of ['owner','tenant','key','path','approval','budget'])assert.throws(()=>validateRequest({...recipe('face_swap'),[k]:'forbidden'}),/closed_studio/);
  for(const input of [{prompt:'https://provider.invalid/private'},{path:'C:\\secret'},{image:{native_asset_id:'foreign',sha256:digest('fake')}},{image:{from_job:'fake',requires:'qa_pass'}}])await assert.rejects(planStudio(run({input}),fixture()),/forbidden/);
});
test('missing cached model/schema, wrong types/enums/ranges, unknown params and raw media URL deny',async()=>{
  for(const input of [{duration:20},{duration:'5'},{duration:5,extra:'unchecked'},{duration:5,reference_images:['https://untrusted.invalid/a']}])await assert.rejects(planStudio(run({input}),fixture()),/mismatch|unknown|forbidden/);
  const f=fixture();f.catalog.models=[];await assert.rejects(planStudio(run(),f),/catalog_required/);
  const g=fixture();g.catalog.models.find(m=>m.modelId==='fixture/video').params.duration.$ref='external';await assert.rejects(planStudio(run(),g),/local_cached_schema/);
  await assert.rejects(planStudio(run({input:{prompt:'missing duration'}}),fixture()),/required_cached/);
});
test('bounded jobs, frame mapping, native character/source requirements and asset kind remain native',async()=>{
  assert.throws(()=>validateRequest(recipe('clone_video',{frameIds:[]})),/alignment/);
  assert.throws(()=>validateRequest(recipe('face_swap',{count:9})),/bounded_studio_integer/);
  const f=fixture();f.assets.find(a=>a.id==='source').kind='video';f.assets.find(a=>a.id==='source').mime='video/mp4';await assert.rejects(planStudio(recipe('face_swap'),f),/Pick an image/);
  await assert.rejects(planStudio(recipe('face_swap',{sourceIds:['not-owned']}),fixture()),/asset_not_found/);
});
test('legacy hazards explicitly retained; no automatic chain, retry, upload, model refresh or submission',async()=>{
  const p=await planStudio(recipe('clone_video',{frameIds:['frame']}),fixture());assert.equal(p.legacy_hazards.length,3);assert.match(p.legacy_hazards[0],/without_qa/);assert.equal(network,0);assert.equal(p.effect_counters.provider_submissions,0);
});
