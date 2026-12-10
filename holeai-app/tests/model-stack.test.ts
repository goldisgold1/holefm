// Model stack move 2026-11-29: DeepSeek V3.2 -> V4.1 Flash (server/model-stack.ts). Fails on the code before the move.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {randomUUID} from 'node:crypto';
import {replayBrain} from '../server/brain.ts';
import {INITIAL_CONFIG,INITIAL_STATE} from '../shared/types.ts';
import {DEFAULT_BRAIN,DEFAULT_WRITER,DEFAULT_FALLBACK} from '../server/pipeline.ts';
import {FLASH_MODEL,FLASH_BRAIN_ROUTE,FLASH_WRITER_ROUTE,modelExtras} from '../server/model-stack.ts';

test('the code defaults are V4.1 Flash on their own host lists; Grok stays the backup',()=>{
  assert.equal(DEFAULT_WRITER.model,FLASH_MODEL);assert.equal(DEFAULT_BRAIN.model,FLASH_MODEL);
  assert.deepEqual(DEFAULT_WRITER.providerOnly,FLASH_WRITER_ROUTE);assert.deepEqual(DEFAULT_BRAIN.providerOnly,FLASH_BRAIN_ROUTE);
  assert.equal(DEFAULT_FALLBACK.model,'x-ai/grok-4.3');
});

test('a saved record still on V3.2 moves once, logged, key kept; a later owner choice is never moved again',async()=>{
  const store=new Store(':memory:');
  store.put('secret','provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:3,totalLimit:9,model:'deepseek/deepseek-v3.2',providerOnly:['friendli','atlas-cloud','siliconflow'],inputPrice:0.5,outputPrice:1.5,
    brain:{enabled:true,model:'deepseek/deepseek-v3.2',providerOnly:['friendli','atlas-cloud','siliconflow'],inputPrice:0.5,outputPrice:1.5},fallback:{enabled:true,model:'x-ai/grok-4.3',providerOnly:['xai'],inputPrice:1.25,outputPrice:2.5}});
  let {app}=await createApplication(store);await app.close();
  const moved=store.get<any>('secret','provider');
  assert.equal(moved.model,FLASH_MODEL);assert.deepEqual(moved.providerOnly,FLASH_WRITER_ROUTE);
  assert.equal(moved.brain.model,FLASH_MODEL);assert.deepEqual(moved.brain.providerOnly,FLASH_BRAIN_ROUTE);assert.equal(moved.brain.enabled,true);
  assert.equal(moved.key,'fixture-key-not-real');assert.equal(moved.dailyLimit,3);assert.equal(moved.fallback.model,'x-ai/grok-4.3');
  assert.equal(store.all<any>('audit').filter(a=>a.action==='model_stack_changed').length,1);
  store.put('secret','provider',{...moved,model:'deepseek/deepseek-v3.2'});
  ({app}=await createApplication(store));await app.close();
  assert.equal(store.get<any>('secret','provider').model,'deepseek/deepseek-v3.2','runs once: a later choice stays');
  assert.equal(store.all<any>('audit').filter(a=>a.action==='model_stack_changed').length,1);
  store.close();
});

test('a model the owner set on purpose is not overwritten',async()=>{
  const store=new Store(':memory:');
  store.put('secret','provider',{key:'fixture-key-not-real',enabled:true,model:'x-ai/grok-4.3',providerOnly:['xai'],inputPrice:1.25,outputPrice:2.5,brain:{enabled:true,model:'qwen/qwen3-30b-a3b-instruct-2507',providerOnly:['nebius'],inputPrice:0.1,outputPrice:0.3}});
  const {app}=await createApplication(store);await app.close();
  const p=store.get<any>('secret','provider');assert.equal(p.model,'x-ai/grok-4.3');assert.equal(p.brain.model,'qwen/qwen3-30b-a3b-instruct-2507');
  assert.ok(store.get('meta','model_stack_2026_11_29'));
  store.close();
});

test('every V4 call turns reasoning off; other models are sent as before',()=>{
  assert.deepEqual(modelExtras(FLASH_MODEL),{reasoning:{enabled:false}});
  assert.deepEqual(modelExtras('deepseek/deepseek-v3.2'),{});assert.deepEqual(modelExtras('x-ai/grok-4.3'),{});
});

test('a real reply turn: the Brain and the writer requests both carry reasoning off',async()=>{
  const bodies:any[]=[];
  const transport=(async(_url:any,init:any)=>{const b=JSON.parse(init.body);bodies.push(b);const name=b.response_format?.json_schema?.name;
    const content=name==='creator_brain'?JSON.stringify({...replayBrain(JSON.parse(b.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'})))}):JSON.stringify({bubbles:['haha same here','what u up to'],afterthought:''});
    return Response.json({provider:'fixture',choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  try{
    store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK});
    const owner={id:'ms',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true},state:{...INITIAL_STATE(),signalMode:'two_layer' as const},revision:1,controlEpoch:1,mode:'review' as const,paused:false,takeover:false,updatedAt:Date.now()};
    store.put('conversation',conv.id,conv,owner.id);
    store.put('message','m1',{id:'m1',conversationId:conv.id,role:'fan',content:'hey how was your day',at:Date.now()-1000,status:'received',sequence:1},owner.id);
    const job=engine.queue(conv.id,'model');await engine.generate(job);
    const flash=bodies.filter(b=>b.model===FLASH_MODEL);
    assert.ok(flash.some(b=>b.response_format?.json_schema?.name==='creator_brain'),'the Brain was asked');
    assert.ok(flash.some(b=>b.response_format?.json_schema?.name==='creator_writer'),'the writer was asked');
    for(const b of flash)assert.deepEqual(b.reasoning,{enabled:false});
  }finally{await app.close();store.close();}
});
