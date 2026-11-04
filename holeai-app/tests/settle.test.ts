// Wait for him to finish (owner QA 2026-10-12: "it has to wait until the fan finishes typing… even 1 msg triggers the replies").
// She starts writing once he has been quiet a moment (server/rules.ts settleDelay); each message of his starts the wait again,
// and the wait is part of her reply time, so a finished message is answered as fast as before.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {replayBrain} from '../server/brain.ts';
import {settleDelay} from '../server/rules.ts';
import {INITIAL_CONFIG,type AIConfig,type Creator,type Job,type Message} from '../shared/types.ts';

const cfg=(replySpeed:AIConfig['replySpeed']='natural'):AIConfig=>({...INITIAL_CONFIG,replySpeed});
const him=(content:string,at:number)=>({role:'fan',content,at});
const her=(at:number)=>({role:'ai',content:'hey u',at});

test('she waits briefly after a finished message, longer after one that reads cut off, at his pace when he bursts',()=>{
  assert.deepEqual(settleDelay(cfg(),[him('how was ur day?',0)]),{ms:4000,why:'he sounds finished'});
  assert.deepEqual(settleDelay(cfg(),[him('good night babe',0)]),{ms:4000,why:'he sounds finished'});
  assert.deepEqual(settleDelay(cfg(),[him('can i see more pics',0)]),{ms:4000,why:'he sounds finished'},'he is waiting on her');
  for(const cut of ['heyy','omg','so i was thinking and','i went to the gym,','wait...',''])
    assert.equal(settleDelay(cfg(),[him(cut,0)]).why,'his message looks cut off',cut||'a photo with no words');
  assert.equal(settleDelay(cfg(),[him('heyy',0)]).ms,25_000);
  assert.deepEqual(settleDelay(cfg(),[him('just got home from work',0)]),{ms:10_000,why:'he may add more'});
  // Quick replies halve every wait; instant replies never wait.
  assert.equal(settleDelay(cfg('quick'),[him('heyy',0)]).ms,12_500);
  assert.equal(settleDelay(cfg('instant'),[him('heyy',0)]).ms,0);
  // He texts in bursts ~30 s apart earlier in this chat: an open message waits his gap (×1.1), a cut-off one ×1.5.
  const bursts=[him('a',0),him('b',30_000),her(40_000),him('c',100_000),him('d',130_000),her(140_000),him('e',200_000),him('f',230_000),her(240_000)];
  const open=settleDelay(cfg(),[...bursts,him('just got home from work',300_000)]);
  assert.equal(open.ms,33_000);assert.match(open.why,/bursts \(about 30 s apart\)/);
  assert.equal(settleDelay(cfg(),[...bursts,him('heyy',300_000)]).ms,45_000);
  assert.equal(settleDelay(cfg(),[...bursts,him('how r u?',300_000)]).ms,4000,'a question still gets a quick answer');
  // A long run of his still gets her answer: never past 75 s after his first message of it (and at least 2 s after his last).
  assert.equal(settleDelay(cfg(),[him('heyy',0),him('so',60_000)]).ms,15_000);
  assert.equal(settleDelay(cfg(),[him('heyy',0),him('so',80_000)]).ms,2000);
});

async function fixture(){
  const calls:string[]=[];
  const envelope=(output:unknown)=>({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:JSON.stringify(output)}}],usage:{prompt_tokens:100,completion_tokens:50,cost:0.0001}});
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body),name=body.response_format?.json_schema?.name;calls.push(name);
    if(name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'})))));}
    if(name==='her_said')return Response.json(envelope({said:[]}));
    return Response.json(envelope({bubbles:['aww thats sweet what were u thinking about']}));
  }) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const owner:Creator={id:'settle-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',humanChatters:false,replySpeed:'natural',texting:{busyMaxMinutes:0},pacing:{rapportTurns:4,firstPpvFloor:8,hotTurns:3,coldThreshold:5}}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  await request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture-provider']}});
  const fan={name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true};
  const chat=async(playground:boolean)=>(await request('POST','/api/conversations',{creatorId:owner.id,fan,mode:'auto',...(playground?{playground:{placeholders:false}}:{})})).json();
  const say=async(id:string,content:string)=>{const r=(await request('POST',`/api/conversations/${id}/messages`,{content,eventId:randomUUID(),role:'fan',autoGenerate:true,source:'model',pipeline:'two_layer'})).json();if(r.error)throw new Error(r.error);return r.message as Message;};
  const pass=(ms:number)=>store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+ms);
  const run=async()=>{await engine.tick();await Promise.all([...engine.active.values()]);};
  const jobs=(id:string)=>store.all<Job>('job').filter(j=>j.conversationId===id&&j.kind==='reply');
  return {store,engine,calls,chat,say,pass,run,jobs,close:async()=>{await app.close();store.close();}};
}

test('his burst gets one reply, written after his last message: an early message costs nothing and starts the wait again',async()=>{
  const f=await fixture();try{
    const conv=await f.chat(true);
    const first=await f.say(conv.id,'heyy');
    const [a]=f.jobs(conv.id);
    assert.equal(a.status,'pending');assert.equal(a.startAt!-first.at,25_000,'a lone "heyy": he is not done');assert.equal(a.settle?.why,'his message looks cut off');
    await f.run();assert.equal(f.calls.length,0,'no model call while he may still be typing');
    f.pass(5000);const second=await f.say(conv.id,'so i was thinking about u today');
    const after=f.store.get<Job>('job',a.id)!;assert.equal(after.status,'cancelled');assert.equal(after.cost,0,'the early job never cost anything');
    const b=f.jobs(conv.id).find(j=>j.status==='pending')!;assert.equal(b.startAt!-second.at,10_000);
    f.pass(4000);await f.run();assert.equal(f.calls.length,0,'still waiting');
    f.pass(7000);await f.run();
    assert.equal(f.calls.filter(c=>c==='creator_brain').length,1,'one read of his whole burst');
    assert.ok(['ready','queued','sent'].includes(f.store.get<Job>('job',b.id)!.status));
    assert.equal(f.jobs(conv.id).filter(j=>j.status==='cancelled'&&(j.cost??0)>0).length,0,'nothing paid for and thrown away');
  }finally{await f.close();}
});

test('a live chat: the wait is part of her reply time, so a finished message is answered as fast as before',async()=>{
  const f=await fixture();try{
    const conv=await f.chat(false);
    const msg=await f.say(conv.id,'how was ur day?');
    const [job]=f.jobs(conv.id);assert.equal(job.startAt!-msg.at,4000);
    f.pass(4000);const before=f.engine.now();await f.run();
    const done=f.store.get<Job>('job',job.id)!;
    // Natural reply speed is 12 s from his message: 4 s waited, so 8 s more after writing (never 12 s on top).
    assert.ok(done.dueAt-before>=8000&&done.dueAt-before<9000,`due ${done.dueAt-before} ms after writing started`);
  }finally{await f.close();}
});

test('a chatter drafting or a check-in never waits; only his own messages do',async()=>{
  const f=await fixture();try{
    const conv=await f.chat(false);
    await f.say(conv.id,'heyy');
    const waiting=f.jobs(conv.id)[0];assert.ok(waiting.startAt);
    f.engine.invalidate(conv.id);
    const draft=f.engine.queue(conv.id,'model',undefined,randomUUID(),'two_layer');
    assert.equal(draft.startAt,undefined,'an operator draft starts at once');
  }finally{await f.close();}
});
