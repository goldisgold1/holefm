// Generate mode (owner 2026-10-12: aio.fm's studio): the Vault stores uploads and results; a Face Swap sends the model's reference
// photos and the source image to WaveSpeed (uploaded first) and its output is saved back into the Vault; collections and delete.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import sharp from 'sharp';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';

const PW='owner-password-123';
const MODELS=[{model_id:'openai/gpt-image-2/edit',name:'GPT Image 2 Edit',type:'image-to-image',base_price:0.07,api_schema:{api_schemas:[{request_schema:{required:['prompt','images'],properties:{prompt:{type:'string'},images:{type:'array'}}}}]}},{model_id:'google/nano-banana-2.1/edit',name:'Nano Banana 2.1 Edit',type:'image-to-image',base_price:0.04,api_schema:{api_schemas:[{request_schema:{required:['prompt','images'],properties:{prompt:{type:'string'},images:{type:'array'},aspect_ratio:{type:'string',enum:['1:1','4:5']}}}}]}},
  {model_id:'kwaivgi/kling-v3.0-std/motion-control',name:'Kling MC',type:'motion-control',base_price:0.63,api_schema:{api_schemas:[{request_schema:{required:['image','video'],properties:{image:{type:'string'},video:{type:'string'},prompt:{type:'string'},keep_original_sound:{type:'boolean'},character_orientation:{type:'string'}}}}]}}];

test('Vault → model → Face Swap → result saved in the Vault',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'holeai-gen-test-'));
  const png=await sharp({create:{width:40,height:50,channels:3,background:'#c0a080'}}).png().toBuffer();
  const calls:{url:string;body?:any}[]=[];let uploads=0,polls=0;
  const fake=async(url:string,init:RequestInit={})=>{
    calls.push({url,body:typeof init.body==='string'?JSON.parse(init.body):undefined});
    const ok=(data:unknown)=>new Response(JSON.stringify({code:200,data}),{status:200,headers:{'content-type':'application/json'}});
    if(url.endsWith('/models'))return ok(MODELS);
    if(url.endsWith('/media/upload/binary')){uploads++;return ok({download_url:`https://cdn.example/up${uploads}.png`});}
    if(url.endsWith('/google/nano-banana-2.1/edit'))return ok({id:'task-1',status:'created',urls:{get:'https://api.wavespeed.ai/api/v3/predictions/task-1/result'}});
    if(url.endsWith('/openai/gpt-image-2/edit'))return ok({id:'still-1',status:'created',urls:{get:'https://api.wavespeed.ai/api/v3/predictions/still-1/result'}});
    if(url.includes('/predictions/still-1/result'))return ok({id:'still-1',status:'completed',outputs:['https://cdn.example/out.png']});
    if(url.endsWith('/kwaivgi/kling-v3.0-std/motion-control'))return ok({id:'mc-1',status:'created',urls:{get:'https://api.wavespeed.ai/api/v3/predictions/mc-1/result'}});
    if(url.includes('/predictions/mc-1/result'))return ok({id:'mc-1',status:'processing'});
    if(url.includes('/predictions/task-1/result')){polls++;return ok({id:'task-1',status:'completed',outputs:['https://cdn.example/out.png']});}
    if(url==='https://cdn.example/out.png')return new Response(new Uint8Array(png),{status:200,headers:{'content-type':'image/png'}});
    return new Response('{}',{status:404});
  };
  const store=new Store(':memory:'),{app}=await createApplication(store,{generateDir:dir,wavespeedKey:'test-key',wavespeedFetch:fake as any});await app.ready();
  try{
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf,h={host:'127.0.0.1',cookie,'x-holeai-csrf':csrf};
    const json=async(method:string,url:string,payload?:unknown)=>{const r=await app.inject({method:method as any,url,headers:h,payload:payload as any});assert.ok(r.statusCode<400,`${method} ${url}: ${r.body}`);return r.json();};
    const upload=(name:string)=>app.inject({method:'POST',url:'/api/generate/assets/upload',headers:{...h,'content-type':'application/octet-stream','x-file-name':name,'x-file-type':'image/png'},payload:png}).then(r=>{assert.equal(r.statusCode,200,r.body);return r.json();});

    const face=await upload('luna-face.png'),src=await upload('beach.png');
    assert.equal(face.kind,'image');assert.equal(face.width,40);assert.ok(face.thumb,'images get a preview');
    assert.equal((await app.inject({method:'GET',url:`/api/generate/media/${face.id}`,headers:h})).statusCode,200);
    assert.equal((await app.inject({method:'GET',url:`/api/generate/media/${face.id}`,headers:{host:'127.0.0.1'}})).statusCode,401,'media needs a sign-in');

    const luna=await json('POST','/api/generate/characters',{name:'Luna',referenceIds:[face.id],avatarId:face.id});
    const recipes=await json('GET','/api/generate/recipes');assert.equal(recipes.backbones.find((b:any)=>b.id==='NB2.1').price,0.04);

    const jobs=await json('POST','/api/generate/compose',{type:'face_swap',characterIds:[luna.id],sourceIds:[src.id],backbone:'NB2.1',count:1});
    assert.equal(jobs.length,1);assert.equal(jobs[0].status,'created');
    const sent=calls.find(c=>c.url.endsWith('/google/nano-banana-2.1/edit'))!.body;
    assert.deepEqual(sent.images,['https://cdn.example/up1.png','https://cdn.example/up2.png'],'her references first, the image to recreate last');
    assert.match(sent.prompt,/^Insert the woman from @image_1 into the scene from @image_2\./,'the owner\'s Hole AI prompt, numbered to her references');

    const after=await json('GET','/api/generate/jobs');
    assert.equal(after[0].status,'completed');assert.equal(after[0].assetIds.length,1,'the output is saved');
    const vault=await json('GET','/api/generate/assets?source=generations');
    assert.equal(vault.total,1);assert.equal(vault.items[0].jobId,'task-1');assert.deepEqual(vault.items[0].characterIds,[luna.id]);
    await json('GET','/api/generate/jobs');assert.equal(polls,1,'a finished run is not polled again');

    const c=await json('POST','/api/generate/collections',{name:'Beach'});
    await json('POST','/api/generate/assets/collect',{ids:[src.id],collectionId:c.id});
    assert.equal((await json('GET',`/api/generate/assets?collection=${c.id}`)).total,1);
    assert.equal((await json('GET','/api/generate/collections'))[0].count,1);
    assert.equal((await json('POST','/api/generate/assets/delete',{ids:[src.id]})).deleted,1);
    assert.equal((await json('GET','/api/generate/assets')).total,2);


    const bad=await app.inject({method:'POST',url:'/api/generate/compose',headers:h,payload:{type:'clone_video',characterIds:[luna.id],sourceIds:[face.id]}});
    assert.equal(bad.statusCode,400);assert.match(bad.json().error,/source video/);
    // Clone Video: the identity still from the clip's first frame, then the clip's motion with that still.
    const clip=(await app.inject({method:'POST',url:'/api/generate/assets/upload',headers:{...h,'content-type':'application/octet-stream','x-file-name':'reel.mp4','x-file-type':'video/mp4'},payload:Buffer.from('fake-mp4')})).json();
    const frame=await upload('reel frame.png');
    const cv=await json('POST','/api/generate/compose',{type:'clone_video',characterIds:[luna.id],sourceIds:[clip.id],frameIds:[frame.id]});
    assert.equal(cv[0].modelId,'openai/gpt-image-2/edit');assert.equal(cv[0].next.modelId,'kwaivgi/kling-v3.0-std/motion-control');
    assert.match(calls.find(c=>c.url.endsWith('/openai/gpt-image-2/edit'))!.body.prompt,/^Swap the face, hair, body and skin tone of @image_1 into @image_2/);
    await json('GET','/api/generate/jobs');
    const mc=calls.find(c=>c.url.endsWith('/kwaivgi/kling-v3.0-std/motion-control'))!.body;
    assert.equal(mc.image,'https://cdn.example/out.png','the still goes into the motion step');assert.equal(mc.keep_original_sound,true);assert.match(mc.prompt,/Recreate the selected source motion/);
    // Settings: her own prompt for Face Swap.
    const set=await json('PUT','/api/generate/settings',{faceSwap:{prompt:'Put {{refs}} in {{source}}. {{notes}}'}});assert.equal(set.faceSwap.backbone,'NB2.1');
    const src2=await upload('gym.png');await json('POST','/api/generate/compose',{type:'face_swap',characterIds:[luna.id],sourceIds:[src2.id],notes:'smiling'});
    assert.equal(calls.filter(c=>c.url.endsWith('/google/nano-banana-2.1/edit')).at(-1)!.body.prompt,'Put @image_1 in @image_2. smiling');
    // Send to Stacked vault: only to a linked page, and a dry run while dashboard writes are off.
    const dest=await json('GET','/api/generate/destinations');assert.equal(dest.writes,false);assert.deepEqual(dest.stacked,[]);
    const notLinked=await app.inject({method:'POST',url:'/api/generate/assets/send-stacked',headers:h,payload:{ids:[face.id],pageId:'nope'}});
    assert.equal(notLinked.statusCode,400);assert.match(notLinked.json().error,/not linked/);
    const prompts=await json('GET','/api/generate/prompts');assert.ok(prompts.length>=80,'aio.fm prompts are in the library');
    const p=await json('PUT',`/api/generate/prompts/${prompts[0].id}`,{prompt:'On a seaside balcony in an aqua dress, golden hour'});assert.match(p.prompt,/seaside/);
  }finally{await app.close();store.close();rmSync(dir,{recursive:true,force:true});}
});

// Owner 2026-10-13: the Playground brings her model's reference photos on its own, like Face Swap; they go into the model's own
// list-of-images field (here "image_urls"), not only a field named "images".
test("Playground: her model's reference photos go into the model's own image field",async()=>{
  const {refField}=await import('../server/generate.ts');
  assert.equal(refField({prompt:{type:'string'},image_urls:{type:'array'}}),'image_urls');
  assert.equal(refField({images:{type:'array'},reference_images:{type:'array'}}),'images');
  assert.equal(refField({image:{type:'string'},prompt:{type:'string'}}),undefined,'a single image is the source, not her references');
  const dir=mkdtempSync(join(tmpdir(),'holeai-gen-test-'));
  const png=await sharp({create:{width:40,height:50,channels:3,background:'#c0a080'}}).png().toBuffer();
  let sent:any;let uploads=0;
  const ok=(data:unknown)=>new Response(JSON.stringify({code:200,data}),{status:200,headers:{'content-type':'application/json'}});
  const fake=async(url:string,init:RequestInit={})=>{
    if(url.endsWith('/models'))return ok([{model_id:'bytedance/seedream-v4/edit',name:'Seedream Edit',type:'image-to-image',base_price:0.03,api_schema:{api_schemas:[{request_schema:{required:['prompt','image_urls'],properties:{prompt:{type:'string'},image_urls:{type:'array',maxItems:10}}}}]}}]);
    if(url.endsWith('/media/upload/binary')){uploads++;return ok({download_url:`https://cdn.example/ref${uploads}.png`});}
    if(url.endsWith('/bytedance/seedream-v4/edit')){sent=JSON.parse(String(init.body));return ok({id:'pg-1',status:'created'});}
    return new Response('{}',{status:404});
  };
  const store=new Store(':memory:'),{app}=await createApplication(store,{generateDir:dir,wavespeedKey:'test-key',wavespeedFetch:fake as any});await app.ready();
  try{
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const h={host:'127.0.0.1',cookie:String(login.headers['set-cookie']).split(';')[0],'x-holeai-csrf':login.json().csrf};
    const face=(await app.inject({method:'POST',url:'/api/generate/assets/upload',headers:{...h,'content-type':'application/octet-stream','x-file-name':'face.png','x-file-type':'image/png'},payload:png})).json();
    const luna=(await app.inject({method:'POST',url:'/api/generate/characters',headers:h,payload:{name:'Luna',referenceIds:[face.id],avatarId:face.id}})).json();
    const r=await app.inject({method:'POST',url:'/api/generate/run',headers:h,payload:{modelId:'bytedance/seedream-v4/edit',input:{prompt:'her at the beach'},characterIds:[luna.id]}});
    assert.equal(r.statusCode,200,r.body);
    assert.deepEqual(sent.image_urls,['https://cdn.example/ref1.png'],'her photo went in, uploaded once');
    assert.deepEqual(r.json().inputAssetIds,[face.id]);
  }finally{await app.close();store.close();rmSync(dir,{recursive:true,force:true});}
});
