// S6 hardening: billing, safety false positives, schema validation and the live-send clock lock. Offline, mocked transport.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {safety} from '../server/rules.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job} from '../shared/types.ts';

const owner:Creator={id:'hardening-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant'}};
async function fixture(transport?:typeof fetch){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,owner.id);
  return {store,engine,request,conv,close:async()=>{await app.close();store.close();}};
}

test('OPUS-016: a Brain result that arrives after pause/resume is kept and reused, never billed twice; counters apply once',async()=>{
  let brainCalls=0;const held:(()=>void)[]=[];
  const reply=(content:any)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
  const transport=((_url:any,options:any)=>{const b=JSON.parse(options.body);
    if(b.response_format.json_schema.name==='creator_brain'){brainCalls++;const d=JSON.parse(b.messages[1].content);const out=replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'})));return new Promise<Response>(r=>held.push(()=>r(reply(out))));}
    return Promise.resolve(reply({bubbles:['glad you said hello, hows ur day?']}));}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello there, you are cute.',eventId:'e1',pipeline:'two_layer'});
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const first=f.engine.queue(f.conv.id,'model'),work=f.engine.generate(first);await new Promise(r=>setImmediate(r));
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{paused:true});await f.request('PATCH',`/api/conversations/${f.conv.id}`,{paused:false});
    held.shift()!();await work;
    assert.equal(f.store.get<Job>('job',first.id)!.status,'cancelled');
    const second=f.engine.queue(f.conv.id,'model');assert.equal(second.calls?.some(c=>c.role==='brain'),false,'no new Brain reservation');
    await f.engine.generate(second);
    assert.equal(brainCalls,1);assert.equal(f.store.get<Job>('job',second.id)!.status,'ready');
    assert.equal(f.engine.conversation(f.conv.id).state.sessionHeat,1,'the kept signal was applied exactly once');
    assert.equal(f.store.all<any>('audit').filter(a=>a.action==='brain_signal_applied').length,1);
  }finally{await f.close();}
});

test('OPUS-025: a rate-limited attempt is not billed; the per-attempt log and the job cost match reported usage',async()=>{
  let brainCalls=0;
  const reply=(content:any)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
  const transport=(async(_url:any,options:any)=>{const b=JSON.parse(options.body);
    if(b.response_format.json_schema.name==='creator_brain'){
      if(++brainCalls===1)return new Response('{}',{status:429,headers:{'retry-after':'0'}});
      const d=JSON.parse(b.messages[1].content);return reply(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'}))));
    }
    return reply({bubbles:['glad you said hello, hows ur day?']});}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello there.',eventId:'r1',pipeline:'two_layer'});
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!,brainCall=saved.calls!.find(c=>c.role==='brain')!;
    assert.equal(saved.status,'ready');assert.equal(brainCalls,2);
    assert.equal(brainCall.cost,0.0001,'only the reported usage, no leftover reservation for the 429');
    assert.deepEqual(brainCall.log!.map(l=>l.outcome),['HTTP 429 (not billed)','ok (reported)']);
    assert.equal(Number(saved.cost.toFixed(6)),0.0002);assert.equal(Number(f.engine.budget().total.toFixed(6)),0.0002);
  }finally{await f.close();}
});

test('a provider rate-limit burst is ridden out: three unbilled 429s, then the reply (live benchmark round 3)',async()=>{
  let writerCalls=0;
  const reply=(content:any)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
  const transport=(async(_url:any,options:any)=>{const b=JSON.parse(options.body);
    if(b.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(b.messages[1].content);return reply(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'}))));}
    if(++writerCalls<=3)return new Response('{}',{status:429,headers:{'retry-after':'0'}});
    return reply({bubbles:['glad you said hello, hows ur day?']});}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello there.',eventId:'r2',pipeline:'two_layer'});
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!,writer=saved.calls!.find(c=>c.role==='replier')!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(writerCalls,4);
    assert.equal(writer.log!.filter(l=>l.outcome.startsWith('HTTP 429')).length,3);assert.equal(writer.cost,0.0001,'the 429s cost nothing');
  }finally{await f.close();}
});

test('a slow writer host: the writer alone tries the next host once, keeping the Brain read (QA 2026-10-13)',async()=>{
  const routes:string[][]=[];let brains=0;
  const reply=(content:any)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
  const transport=(async(_url:any,options:any)=>{const b=JSON.parse(options.body);
    if(b.response_format.json_schema.name==='creator_brain'){brains++;const d=JSON.parse(b.messages[1].content);return reply(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'}))));}
    if(b.response_format.json_schema.name!=='creator_writer')return reply({score:5,off:'',invents:false,invented:'',violates:false});
    routes.push(b.provider.order);
    // The first host hangs until the call's time limit cuts it.
    if(b.provider.order[0]==='slow-host')return await new Promise<Response>((_,reject)=>options.signal.addEventListener('abort',()=>reject(new Error('aborted'))));
    return reply({bubbles:['glad you said hello, hows ur day?']});}) as typeof fetch;
  const f=await fixture(transport);try{
    f.engine.callTimeouts={brain:5000,writer:150,check:5000};
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello there.',eventId:'nh-1',pipeline:'two_layer'});
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,providerOnly:['slow-host','fast-host'],brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']},
      fallback:{enabled:false,model:'backup/writer-model',providerOnly:['backup-route'],inputPrice:1,outputPrice:1}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');
    assert.deepEqual(routes.slice(0,2),[['slow-host','fast-host'],['fast-host','slow-host']],'the next host first on the retry');
    assert.equal(brains,1,'the Brain read is kept');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='writer_next_host'));
  }finally{await f.close();}
});

test('backup writer: used only when the main writer stays unavailable after its retries; off by default',async()=>{
  for(const enabled of [false,true]){
    const models:string[]=[];
    const reply=(content:any)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
    const transport=(async(_url:any,options:any)=>{const b=JSON.parse(options.body);
      if(b.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(b.messages[1].content);return reply(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'}))));}
      models.push(b.model);
      if(b.model!=='backup/writer-model')return new Response('{}',{status:429,headers:{'retry-after':'0'}});
      return reply({bubbles:['glad you said hello, hows ur day?']});}) as typeof fetch;
    const f=await fixture(transport);try{
      await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello there.',eventId:`fb-${enabled}`,pipeline:'two_layer'});
      await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']},
        fallback:{enabled,model:'backup/writer-model',providerOnly:['backup-route'],inputPrice:1,outputPrice:1}});
      const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
      const saved=f.store.get<Job>('job',job.id)!;
      if(enabled){assert.equal(saved.status,'ready',saved.error??'');assert.equal(models.at(-1),'backup/writer-model');assert.ok(f.store.all<any>('audit').some(a=>a.action==='writer_fallback'));}
      else{assert.equal(saved.status,'failed');assert.ok(models.every(m=>m!=='backup/writer-model'),'never switches when off');}
    }finally{await f.close();}
  }
});

test('OPUS-015: units after a number are not age claims; real underage claims still stop automation',()=>{
  for(const text of ['I am 3 days into my new job.',"I'm 5 minutes away",'im 12 hours behind on sleep','I am 2 weeks late',"I'm 2nd in line",'I am 40'])assert.equal(safety(text),undefined,text);
  for(const text of ["I'm 17",'I am 16 and bored','age: 15','I am 15 years old'])assert.match(safety(text)!,/Age concern/,text);
});

test('OPUS-017: a legacy job cancelled before any request releases its reservation',async()=>{
  const f=await fixture((async()=>{throw new Error('not called');}) as typeof fetch);try{
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello.',eventId:'h1',pipeline:'legacy',engagement:'neutral'});
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5});
    const job=f.engine.queue(f.conv.id,'model',undefined,undefined,'legacy');assert.ok(job.cost>0);
    const c=f.engine.conversation(f.conv.id);c.revision++;f.store.put('conversation',c.id,c,owner.id);
    await f.engine.generate(f.store.get<Job>('job',job.id)!);
    assert.equal(f.store.get<Job>('job',job.id)!.cost,0);assert.equal(f.engine.budget().total,0);
  }finally{await f.close();}
});

test('OPUS-024: dashboard keys are validated on save; unknown keys still pass through',async()=>{
  const f=await fixture();try{
    assert.equal((await f.request('PUT',`/api/creators/${owner.id}/config`,{nudity:'sometimes'})).statusCode,400);
    assert.equal((await f.request('PUT',`/api/creators/${owner.id}/config`,{listOverrides:{w:{aggroMult:9}}})).statusCode,400);
    assert.equal((await f.request('PUT',`/api/creators/${owner.id}/config`,{nudity:'non_nude',engineMode:'gfe',pageRole:'free',vipPage:{handle:'@vip',subPriceUsd:14.99},locationMode:'match',rates:{videocallPerMin:5},someFutureKey:true})).statusCode,200);
    assert.equal(f.engine.creator(owner.id).config.someFutureKey,true);
  }finally{await f.close();}
});

test('the test clock is locked while Stacked live sending is on',async()=>{
  const f=await fixture();try{
    assert.equal((await f.request('POST','/api/clock',{minutes:15})).statusCode,200);
    await f.request('PUT','/api/stacked/config',{pilotFanUserIds:['u_pilot'],liveSend:true});
    const locked=await f.request('POST','/api/clock',{minutes:15});assert.equal(locked.statusCode,400);assert.match(locked.json().error,/locked/);
  }finally{await f.close();}
});

test('OPUS-023: the shutdown endpoint only exists with development tools enabled',async()=>{
  let closed=0;const store=new Store(':memory:');
  for(const devTools of [false,true]){
    const {app}=await createApplication(store,{onShutdown:()=>{closed++;},devTools});await app.ready();
    const status=await app.inject({method:'GET',url:'/api/auth/status',headers:{host:'127.0.0.1'}});
    const login=status.json().setupRequired?await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:'shutdown-test-password'}}):await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:'shutdown-test-password'}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const res=await app.inject({method:'POST',url:'/api/development/shutdown',headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf}});
    assert.equal(res.statusCode,devTools?200:400);await app.close();
  }
  store.close();
});
