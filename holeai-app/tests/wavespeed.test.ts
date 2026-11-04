// WaveSpeed client for Generate mode against a mocked API (no network): models come with their parameter schema, a submit sends only
// the schema's parameters and refuses a missing required one, results are read back, and the catalog is cached.
import test from 'node:test';
import assert from 'node:assert/strict';
import {WaveSpeed,matchModels,toModel} from '../server/wavespeed.ts';

const catalog={code:200,message:'success',data:[
  {model_id:'bytedance/seedream-v5.0-pro',name:'SeeDream v5 Pro',type:'text-to-image',base_price:0.04,
    api_schema:{api_schemas:[{type:'model_run',method:'POST',api_path:'/api/v3/bytedance/seedream-v5.0-pro',request_schema:{properties:{prompt:{type:'string'},size:{type:'string',enum:['1024*1024','1536*1024'],default:'1024*1024'},seed:{type:'integer',minimum:-1}},required:['prompt']}}]}},
  {model_id:'alibaba/happyhorse-1.0/video-edit',name:'Happy Horse 1.0 Video Edit',type:'video-to-video',base_price:0.3,api_schema:{api_schemas:[{request_schema:{properties:{video:{type:'string'},prompt:{type:'string'}},required:['video','prompt']}}]}},
]};
function fake(){
  const calls:{url:string;body?:any}[]=[];
  const f=async(url:string,init:RequestInit)=>{calls.push({url,body:init.body?JSON.parse(String(init.body)):undefined});
    assert.equal((init.headers as any).Authorization,'Bearer wsk_fixture');
    if(url.endsWith('/models'))return new Response(JSON.stringify(catalog),{status:200});
    if(url.includes('/predictions/'))return new Response(JSON.stringify({code:200,data:{id:'p1',status:'completed',outputs:['https://cdn/x.png']}}),{status:200});
    return new Response(JSON.stringify({code:200,data:{id:'p1',status:'created',urls:{get:'https://api.wavespeed.ai/api/v3/predictions/p1/result'}}}),{status:200});};
  return {calls,ws:new WaveSpeed(()=>'wsk_fixture',f as any)};
}

test('models carry their parameter schema; a submit sends only schema parameters and needs the required ones; results read back',async()=>{
  const {ws,calls}=fake();
  const models=await ws.models();assert.equal(models.length,2);
  const sd=models[0];assert.equal(sd.type,'text-to-image');assert.deepEqual(sd.required,['prompt']);assert.deepEqual(sd.params.size?.enum,['1024*1024','1536*1024']);
  await ws.models();assert.equal(calls.filter(c=>c.url.endsWith('/models')).length,1,'the catalog is cached');
  await assert.rejects(ws.submit('alibaba/happyhorse-1.0/video-edit',{prompt:'x'}),/Missing video/);
  const task=await ws.submit('bytedance/seedream-v5.0-pro',{prompt:'a girl at the beach',size:'1024*1024',notAParam:'drop me'});
  assert.deepEqual(calls.at(-1)!.body,{prompt:'a girl at the beach',size:'1024*1024'});assert.match(task.getUrl!,/predictions\/p1\/result$/);
  const done=await ws.result(task);assert.equal(done.status,'completed');assert.deepEqual(done.outputs,['https://cdn/x.png']);
  await assert.rejects(ws.submit('nope/model',{prompt:'x'}),/Unknown WaveSpeed model/);
});

test('aio.fm picker names map to WaveSpeed model ids by their words',()=>{
  const models=catalog.data.map(toModel);
  const [a,b]=matchModels(['SeeDream v5 Pro','Happy Horse 1.0 Video Edit'],models);
  assert.equal(a.best,'bytedance/seedream-v5.0-pro');assert.equal(b.best,'alibaba/happyhorse-1.0/video-edit');
});
