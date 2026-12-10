// ROUND2 1129 (BRAIN HOSTS): in the real-data replay one of the three Brain hosts answered every call, so the fallbacks were never
// seen working. Stubbed transport, $0: what happens when the first host fails or returns an unusable reading. Before this round a
// well-formed answer with a broken reading (bad JSON, wrong shape, empty) skipped the other hosts and the backup model and went
// straight to the keyword reader (uncertain: nothing sells on it). Fictional data, fake key.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../server/pipeline.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Job} from '../shared/types.ts';

const HOSTS=['fireworks','morph','parasail'];
type Answer={status?:number;content?:string;provider?:string;headers?:Record<string,string>};
type Brain={model:string;only:string[];order:string[];fallbacks:boolean};

async function run(brainAnswer:(b:Brain,k:number)=>Answer){
  const brainCalls:Brain[]=[];let writerCalls=0;
  const good=(b:any)=>JSON.stringify({...replayBrain(JSON.parse(b.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:m.role,content:m.text,at:1,status:'received'}))),intent:'content_request',offerInterest:'curious'});
  const transport=(async(_url:any,init:any)=>{const b=JSON.parse(init.body),name=b.response_format?.json_schema?.name;
    if(name==='creator_brain'){
      const call={model:b.model,only:b.provider?.only??[],order:b.provider?.order??[],fallbacks:b.provider?.allow_fallbacks};brainCalls.push(call);
      const a=brainAnswer(call,brainCalls.length);
      if(a.status&&a.status!==200)return new Response('{"error":"down"}',{status:a.status,headers:a.headers});
      return Response.json({provider:a.provider??'fixture',choices:[{finish_reason:'stop',message:{content:a.content??good(b)}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});
    }
    writerCalls++;
    return Response.json({provider:'fixture',choices:[{finish_reason:'stop',message:{content:JSON.stringify({bubbles:['hehe u wanna see me huh','what got u looking tonight?'],afterthought:''})}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  try{
    store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:[...HOSTS]},fallback:DEFAULT_FALLBACK});
    const owner={id:'bh',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true},state:{...INITIAL_STATE(),signalMode:'two_layer' as const},revision:1,controlEpoch:1,mode:'review' as const,paused:false,takeover:false,updatedAt:1};
    store.put('conversation',conv.id,conv,owner.id);
    store.put('message','m1',{id:'m1',conversationId:conv.id,role:'fan',content:'i wanna see u',at:Date.now()-2000,status:'received',sequence:1},owner.id);
    store.put('message','m2',{id:'m2',conversationId:conv.id,role:'fan',content:'send me something',at:Date.now()-1000,status:'received',sequence:2},owner.id);
    const job=engine.queue(conv.id,'model');await engine.generate(job);const done=store.get<Job>('job',job.id)!;
    const audits=store.all<any>('audit').map(a=>a.action);
    return {done,brainCalls,writerCalls,audits};
  }finally{await app.close();store.close();}
}
const BAD_JSON='{"intent":"casual","engagement":';// a cut-off reading inside a well-formed answer

test('the Brain asks for all three saved hosts, in order, with fallbacks on (a host that is down is skipped by the router)',async()=>{
  const r=await run(()=>({provider:'Fireworks'}));
  assert.equal(r.done.status,'ready',r.done.error??'');
  assert.deepEqual(r.brainCalls[0],{model:DEFAULT_BRAIN.model,only:HOSTS,order:HOSTS,fallbacks:true});
});

test('first host returns an unusable reading: the next host reads his turn (same model), a real read, and the reply goes out',async()=>{
  const r=await run((b,k)=>k===1?{content:BAD_JSON,provider:'Fireworks'}:{provider:'Morph'});
  assert.equal(r.done.status,'ready',r.done.error??'');
  assert.equal(r.brainCalls.length,2);
  assert.equal(r.brainCalls[1].model,DEFAULT_BRAIN.model,'same model');
  assert.ok(!r.brainCalls[1].only.includes('fireworks')&&r.brainCalls[1].only[0]==='morph','the host that gave the bad reading is left out');
  assert.equal(r.done.brain?.source,'model','a real read, not the keyword reader');assert.equal(r.done.brain?.provider,'Morph','the record names the host that read it');
  assert.equal(r.done.brain?.output?.intent,'content_request');
  assert.ok(r.audits.includes('brain_next_host'));assert.ok(!r.audits.includes('brain_fallback'));
  assert.equal(r.writerCalls,1,'the reply was written');
});

test('every host of the main model gives unusable readings: the backup model reads, and the reply goes out',async()=>{
  const r=await run(b=>b.model===DEFAULT_BRAIN.model?{content:'',provider:'Morph'}:{provider:'xAI'});
  assert.equal(r.done.status,'ready',r.done.error??'');
  assert.deepEqual(r.brainCalls.map(c=>c.model),[DEFAULT_BRAIN.model,DEFAULT_BRAIN.model,DEFAULT_FALLBACK.model],'main, next host, backup: at most 3 Brain calls');
  assert.equal(r.done.brain?.model,DEFAULT_FALLBACK.model);assert.equal(r.done.brain?.source,'model');
  assert.ok(r.audits.includes('brain_backup'));assert.ok(!r.audits.includes('brain_fallback'));
});

test('main route down (HTTP 503 after its retries): the backup model reads, and the reply goes out',async()=>{
  const r=await run(b=>b.model===DEFAULT_BRAIN.model?{status:503,headers:{'retry-after':'0'}}:{provider:'xAI'});
  assert.equal(r.done.status,'ready',r.done.error??'');
  assert.equal(r.brainCalls.at(-1)?.model,DEFAULT_FALLBACK.model);assert.equal(r.done.brain?.model,DEFAULT_FALLBACK.model);
  assert.equal(r.brainCalls.filter(c=>c.model===DEFAULT_BRAIN.model).length,4,'the main call and its 3 unbilled retries');
});

test('everything unusable (main hosts and backup): the keyword reader stands in, uncertain (nothing sells), and the reply still goes out',async()=>{
  const r=await run(()=>({content:BAD_JSON}));
  assert.equal(r.done.status,'ready',r.done.error??'');
  assert.equal(r.done.brain?.source,'replay');assert.equal(r.done.brain?.output?.certainty,'uncertain');
  assert.ok(r.audits.includes('brain_fallback'));
  assert.ok(r.brainCalls.length<=3,`${r.brainCalls.length} Brain calls (cap 3)`);
  assert.equal(r.writerCalls,1);
});
