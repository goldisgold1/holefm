// The Brain's backup route (QA 2026-10-12: 23 of 77 Brain calls failed as an "invalid envelope" or a 45 s timeout; the keyword reader
// then missed "send me something"). When the main route fails, the backup vendor reads his turn before the keyword reader stands in.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../server/pipeline.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Job} from '../shared/types.ts';

test('main Brain route returns garbage: the backup route reads his turn (a real read, not the keyword reader), and the reply goes out',async()=>{
  const models:string[]=[];
  const transport=(async(_url:any,init:any)=>{const b=JSON.parse(init.body),name=b.response_format?.json_schema?.name;models.push(`${name}:${b.model}`);
    if(name==='creator_brain'&&b.model===DEFAULT_BRAIN.model)return new Response(': OPENROUTER PROCESSING\n\n<html>bad gateway</html>',{status:200});
    const content=name==='creator_brain'?JSON.stringify({...replayBrain(JSON.parse(b.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'}))),intent:'content_request',offerInterest:'curious'}):JSON.stringify({bubbles:['hehe u wanna see me huh 😏','trust me its worth the wait… what got u looking for me tonight?']});
    return Response.json({provider:'fixture',choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  try{
    store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK});
    const owner={id:'bb',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true},state:{...INITIAL_STATE(),signalMode:'two_layer' as const},revision:1,controlEpoch:1,mode:'review' as const,paused:false,takeover:false,updatedAt:1};
    store.put('conversation',conv.id,conv,owner.id);
    store.put('message','m1',{id:'m1',conversationId:conv.id,role:'fan',content:'i wanna see u',at:Date.now()-2000,status:'received',sequence:1},owner.id);
    store.put('message','m2',{id:'m2',conversationId:conv.id,role:'fan',content:'send me something',at:Date.now()-1000,status:'received',sequence:2},owner.id);
    const job=engine.queue(conv.id,'model');await engine.generate(job);const done=store.get<Job>('job',job.id)!;
    assert.equal(done.status,'ready',done.error??'');
    assert.ok(models.includes(`creator_brain:${DEFAULT_FALLBACK.model}`),'the backup route was asked');
    assert.equal(done.brain?.output?.intent,'content_request');assert.equal(done.brain?.model,DEFAULT_FALLBACK.model,'the record names the model that read it');
    assert.ok(store.all<any>('audit').some(a=>a.action==='brain_backup'));assert.ok(!store.all<any>('audit').some(a=>a.action==='brain_fallback'),'not the keyword reader');
    assert.match((done.calls??[]).find(c=>c.role==='brain'&&c.error)?.log?.map(l=>l.outcome).join(' ')??'',/invalid envelope.*chars, starts/,'an unreadable body is recorded by its shape only');
  }finally{await app.close();store.close();}
});
