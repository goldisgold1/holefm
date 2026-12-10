// FINAL 1129: the model move at boot (server/model-stack.ts, called from push.ts register) against the real boot order of
// server/index.ts: createApplication -> engine.recover() -> engine.resumeReplies() -> timers. Invented fixtures only; fake key.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {INITIAL_CONFIG,INITIAL_STATE} from '../shared/types.ts';
import {FLASH_MODEL,FLASH_BRAIN_ROUTE,FLASH_WRITER_ROUTE} from '../server/model-stack.ts';

const OLD='deepseek/deepseek-v3.2',OLD_ROUTE=['friendli','atlas-cloud','siliconflow'];
const FAKE_KEY='sk-or-v1-FAKE-0000-not-a-real-key-1129-zzzz';
const savedV32=()=>({key:FAKE_KEY,enabled:true,dailyLimit:3,totalLimit:9,model:OLD,providerOnly:[...OLD_ROUTE],inputPrice:0.5,outputPrice:1.5,
  brain:{enabled:true,model:OLD,providerOnly:[...OLD_ROUTE],inputPrice:0.5,outputPrice:1.5},fallback:{enabled:true,model:'x-ai/grok-4.3',providerOnly:['xai'],inputPrice:1.25,outputPrice:2.5}});

function stubTransport(bodies:any[]){
  return (async(_url:any,init:any)=>{const b=JSON.parse(init.body);bodies.push(b);const name=b.response_format?.json_schema?.name;
    const content=name==='creator_brain'?JSON.stringify({...replayBrain(JSON.parse(b.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'})))}):JSON.stringify({bubbles:['haha same','what u up to'],afterthought:''});
    return Response.json({provider:'fixture',choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
}

/** A workspace file as it is on disk before a restart: saved record on V3.2, one fan waiting, his reply cut off mid-write. */
function seedBeforeRestart(file:string){
  const store=new Store(file);
  store.put('secret','provider',savedV32());
  const owner={id:'mb',name:'Test Model',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Fixture Fan',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true},
    state:{...INITIAL_STATE(),signalMode:'two_layer' as const},revision:1,controlEpoch:1,mode:'auto' as const,paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,owner.id);
  store.put('message','mb1',{id:'mb1',conversationId:conv.id,role:'fan',content:'invented line: how was the gym',at:Date.now()-60_000,status:'received',sequence:1},owner.id);
  const job={id:randomUUID(),conversationId:conv.id,status:'generating',kind:'reply',source:'model',replySource:'model',pipeline:'two_layer',content:'',attempts:1,calls:[],createdAt:Date.now()-30_000,dueAt:Date.now()-30_000};
  store.put('job',job.id,job,owner.id);
  store.close();
  return conv.id;
}

test('boot order: the first job after a restart already sees V4.1 Flash and its host lists (no earlier read of the old record)',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'model-boot-')),file=join(dir,'workspace.sqlite');
  try{
    const convId=seedBeforeRestart(file);
    const bodies:any[]=[],store=new Store(file);
    // Same order as server/index.ts boot().
    const {app,engine}=await createApplication(store,{transport:stubTransport(bodies)});
    engine.recover();const resumed=engine.resumeReplies();
    await app.ready();
    let job=engine.activeJobs().find(j=>j.conversationId===convId);
    if(!job){job=engine.queue(convId,'model');}
    await engine.generate(job);
    assert.ok(bodies.length>=2,`model calls were made (resumed ${resumed})`);
    assert.equal(bodies[0].model,FLASH_MODEL,'the very first call of the first job uses the moved model');
    const brain=bodies.filter(b=>b.response_format?.json_schema?.name==='creator_brain'),writer=bodies.filter(b=>b.response_format?.json_schema?.name==='creator_writer');
    assert.ok(brain.length&&writer.length,'both the Brain and the writer were asked');
    for(const b of brain){assert.equal(b.model,FLASH_MODEL);assert.deepEqual(b.provider?.only,FLASH_BRAIN_ROUTE);}
    for(const b of writer){assert.equal(b.model,FLASH_MODEL);assert.deepEqual(b.provider?.only,FLASH_WRITER_ROUTE);}
    assert.ok(!bodies.some(b=>b.model===OLD),'no call went out on V3.2');
    await app.close();store.close();
  }finally{rmSync(dir,{recursive:true,force:true});}
});

test('the move never writes or logs the key: audit row and meta row hold model names and host lists only',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'model-key-')),file=join(dir,'workspace.sqlite');
  const logged:string[]=[],orig={log:console.log,error:console.error,warn:console.warn,info:console.info};
  const restore=()=>{for(const k of ['log','error','warn','info'] as const)(console as any)[k]=orig[k];};
  try{
    seedBeforeRestart(file);
    const store=new Store(file);
    for(const k of ['log','error','warn','info'] as const)(console as any)[k]=(...a:unknown[])=>{logged.push(a.map(x=>typeof x==='string'?x:JSON.stringify(x)).join(' '));};
    const {app}=await createApplication(store,{transport:stubTransport([])});await app.ready();await app.close();
    restore();
    const audit=store.all<any>('audit').filter(a=>a.action==='model_stack_changed'),meta=store.get<any>('meta','model_stack_2026_11_29');
    assert.equal(audit.length,1,'the move is logged once');assert.ok(meta,'the meta row is written');
    assert.ok(!JSON.stringify(audit[0]).includes(FAKE_KEY),'audit row has no key');
    assert.ok(!JSON.stringify(meta).includes(FAKE_KEY),'meta row has no key');
    assert.ok(!logged.some(l=>l.includes(FAKE_KEY)),'nothing printed holds the key');
    // Only model names, host lists and times: no field named key, token, secret or auth, at any depth.
    const names=(o:any):string[]=>o&&typeof o==='object'?Object.entries(o).flatMap(([k,v])=>[k,...names(v)]):[];
    for(const row of [audit[0],meta])assert.ok(!names(row).some(k=>/key|token|secret|auth/i.test(k)),'no key-like field');
    assert.deepEqual(meta.from,{writer:OLD,writerRoute:OLD_ROUTE,brain:OLD,brainRoute:OLD_ROUTE});
    store.close();
    // The key lives only in the saved provider record, nowhere else in the database file.
    const db=new DatabaseSync(file,{readOnly:true});
    const holders=db.prepare('SELECT kind,id FROM records WHERE instr(data,?)>0').all(FAKE_KEY) as {kind:string;id:string}[];db.close();
    assert.deepEqual(holders.map(h=>`${h.kind}/${h.id}`),['secret/provider']);
  }finally{restore();rmSync(dir,{recursive:true,force:true});}
});
