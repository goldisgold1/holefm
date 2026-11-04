// Scale safety for the AI model API (server/ai-queue.ts, owner 2026-10-11, before the pilot widens): one queue for every model
// call (at most N in flight, a fan's reply before background work, whales first), no background AI for dormant fans, and
// background work held under a share of the daily limit so live replies are never starved.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {readSaid} from '../server/facts.ts';
import {replayBrain} from '../server/brain.ts';
import {AiQueue,aiLimits,fanWeight,isDormant,type Ticket} from '../server/ai-queue.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type AIConfig,type Conversation,type Creator,type Job,type Message} from '../shared/types.ts';

const DAY=86_400_000;
const fanMsg=(text:string,id:string):Message=>({id,conversationId:'test',role:'fan',content:text,at:1,status:'received'});
const envelope=(output:unknown)=>({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:JSON.stringify(output)}}],usage:{prompt_tokens:100,completion_tokens:50,cost:0.0001}});
async function fixture(config:Partial<AIConfig>={}){
  const calls:string[]=[];
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body),name=body.response_format?.json_schema?.name;calls.push(name);
    if(name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>fanMsg(m.text,m.id)))));}
    if(name==='her_said')return Response.json(envelope({said:[]}));
    return Response.json(envelope({bubbles:['aww poor u, long day here too']}));
  }) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const owner:Creator={id:'queue-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:4,firstPpvFloor:8,hotTurns:3,coldThreshold:5},...config}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const chat=(spentUsd?:number):Conversation=>{const c:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,...(spentUsd===undefined?{}:{spentUsd})},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};store.put('conversation',c.id,c,owner.id);return c;};
  const conv=chat();
  const inbound=async(id:string,content:string)=>(await request('POST',`/api/conversations/${id}/messages`,{content,eventId:randomUUID(),pipeline:'two_layer'})).json().message as Message;
  const enable=()=>request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture-provider']}});
  return {store,engine,app,owner,conv,chat,inbound,enable,calls,close:async()=>{await app.close();store.close();}};
}
type F=Awaited<ReturnType<typeof fixture>>;
/** A reply of hers, ready to deliver (the shape style.test.ts uses for the "u there?" ping). */
const reply=(f:F,content:string):Job=>({id:randomUUID(),conversationId:f.conv.id,status:'queued',kind:'reply',source:'model',replySource:'model',content,decision:{stage:'rapport',beat:'warm_up',reasons:[]},conversationRevision:f.engine.conversation(f.conv.id).revision,creatorRevision:1,controlEpoch:1,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()});
const lastSeen=(f:F,daysAgo:number)=>{const c=f.engine.conversation(f.conv.id);c.state.lastFanAt=f.engine.now()-daysAgo*DAY;f.store.put('conversation',c.id,c,f.owner.id);};
const followups=(f:F,status='scheduled')=>f.store.all<Job>('job').filter(j=>(j.kind==='ping'||j.kind==='checkin')&&j.status===status);

test('the queue never has more than N calls in flight, serves replies before background, and a whale before a regular fan',async()=>{
  const q=new AiQueue(()=>3);let now=0,max=0;
  await Promise.all(Array.from({length:24},(_,i)=>q.run({lane:i%3?'reply':'background',weight:i},async()=>{now++;max=Math.max(max,now);await new Promise(r=>setTimeout(r,1+(i*7)%5));now--;})));
  assert.equal(max,3,'never more than 3 at once');assert.deepEqual(q.stats(),{inFlight:0,background:0,waiting:0,limit:3});
  // One slot, busy: a note, a regular fan's reply and a whale's reply wait; the whale goes first, the note last.
  const whale:Conversation['fan']={name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,spentUsd:500};
  const one=new AiQueue(()=>1),hold=one.take({lane:'reply'})!,served:string[]=[];
  const wait=(name:string,t:Ticket)=>one.acquire(t).then(release=>{served.push(name);release();});
  assert.equal(one.take({lane:'reply'}),undefined,'no room: it must wait');
  const all=[wait('note',{lane:'background'}),wait('regular',{lane:'reply',weight:fanWeight({state:INITIAL_STATE(),fan:{...whale,spentUsd:20}})}),wait('whale',{lane:'reply',weight:fanWeight({state:INITIAL_STATE(),fan:whale})})];
  assert.equal(one.stats().waiting,3);hold();await Promise.all(all);
  assert.deepEqual(served,['whale','regular','note']);
  // Background never holds more than half the slots, so a fan who writes always finds one.
  const four=new AiQueue(()=>4),b1=four.take({lane:'background'}),b2=four.take({lane:'background'});
  assert.ok(b1&&b2);assert.equal(four.take({lane:'background'}),undefined);assert.ok(four.take({lane:'reply'}),'a reply still gets in');
  // A stop while waiting gives up the place in line; no call is made.
  const solo=new AiQueue(()=>1),busy=solo.take({lane:'reply'})!,stop=new AbortController(),gone=solo.acquire({lane:'reply',signal:stop.signal});
  stop.abort();await assert.rejects(gone,/Context changed/);assert.equal(solo.stats().waiting,0);
  busy();assert.equal(solo.stats().inFlight,0,'the slot is free again');
  // Limits: the owner's saved values, else env, else 6 calls and 30%; kept in sane ranges.
  assert.deepEqual(aiLimits(undefined,{}),{maxInFlight:6,backgroundShare:0.3});
  assert.deepEqual(aiLimits({maxInFlight:0,backgroundShare:2},{}),{maxInFlight:1,backgroundShare:1});
  assert.deepEqual(aiLimits(null,{HOLEAI_AI_MAX_IN_FLIGHT:'10',HOLEAI_AI_BACKGROUND_SHARE:'0.2'}),{maxInFlight:10,backgroundShare:0.2});
});

test('the engine starts more than 2 chats at once, in priority order: whale, then a regular fan, then a check-in',async()=>{
  const f=await fixture();try{
    const background=f.chat(),regular=f.chat(20),whale=f.chat(500);
    for(const c of [background,regular,whale])await f.inbound(c.id,'hey there');
    // One slot: the order shows. A check-in was queued first and the whale last.
    f.store.put('meta','aiLimits',{maxInFlight:1});
    const jobs={checkin:f.engine.queue(background.id,'replay',undefined,undefined,'two_layer','checkin'),regular:f.engine.queue(regular.id,'replay',undefined,undefined,'two_layer'),whale:f.engine.queue(whale.id,'replay',undefined,undefined,'two_layer')};
    const pending=()=>Object.entries(jobs).filter(([,j])=>f.store.get<Job>('job',j.id)!.status==='pending').map(([k])=>k);
    const tick=async()=>{await f.engine.tick();const left=pending();await new Promise(r=>setImmediate(r));return left;};
    assert.deepEqual(await tick(),['checkin','regular'],'the whale first');
    assert.deepEqual(await tick(),['checkin'],'then the regular fan');
    assert.deepEqual(await tick(),[],'background last');
    // Six slots (the default): three chats start in the same tick (it was at most 2).
    f.store.put('meta','aiLimits',{});
    const more=[f.chat(),f.chat(),f.chat()];for(const c of more)await f.inbound(c.id,'hiii');
    const queued=more.map(c=>f.engine.queue(c.id,'replay',undefined,undefined,'two_layer'));
    await f.engine.tick();
    assert.equal(queued.filter(j=>f.store.get<Job>('job',j.id)!.status==='pending').length,0);
  }finally{await f.close();}
});

test('a dormant fan (31 days cold) gets no ping or check-in after a reply; a fan active yesterday does; none runs once he goes dormant',async()=>{
  const f=await fixture({texting:{pingMinutes:3},nudgeEnabled:true});try{
    lastSeen(f,31);assert.equal(isDormant(f.engine.conversation(f.conv.id),f.engine.now()),true);
    f.engine.deliver(reply(f,'omg same'));
    assert.equal(f.store.all<Job>('job').filter(j=>j.kind==='ping'||j.kind==='checkin').length,0,'dormant: no background AI scheduled');
    assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,1,'nothing is blocked: her reply went out');
    lastSeen(f,1);f.engine.deliver(reply(f,'lol same'));
    assert.deepEqual(followups(f).map(j=>j.kind).sort(),['checkin','ping'],'active yesterday: "u there?" and the check-in');
    // He goes dormant before they come due: neither runs.
    lastSeen(f,31);f.store.put('meta','clockOffset',7*3600_000);await f.engine.tick();
    const skipped=followups(f,'cancelled');assert.equal(skipped.length,2);
    for(const j of skipped)assert.match(j.error!,/dormant/);
    assert.equal(f.store.all<Job>('job').filter(j=>j.status==='pending').length,0,'no model job was queued');
    // He writes again: a normal reply, and he is no longer dormant.
    await f.inbound(f.conv.id,'hey stranger');
    assert.equal(isDormant(f.engine.conversation(f.conv.id),f.engine.now()),false);
    f.engine.deliver(reply(f,'omg hiii where have u been'));
    assert.deepEqual(followups(f).map(j=>j.kind).sort(),['checkin','ping']);
  }finally{await f.close();}
  // Unit: a purchase keeps him active; a linked chat with nothing from him counts from the link; a local chat never.
  const now=Date.now(),base={state:INITIAL_STATE()};
  assert.equal(isDormant(base,now),false,'nothing known (local chat)');
  assert.equal(isDormant({...base,platform:{kind:'stacked',creatorUserId:'c',channelUrl:'x',fanUserId:'f',linkedAt:now-40*DAY}},now),true);
  assert.equal(isDormant({state:{...INITIAL_STATE(),lastFanAt:now-40*DAY,lastUnlockAt:now-5*DAY}},now),false,'bought 5 days ago');
  assert.equal(isDormant({state:{...INITIAL_STATE(),lastFanAt:now-29*DAY}},now),false);
});

test('background calls stop once today\'s background share of the daily limit is used; replies still go',async()=>{
  const f=await fixture();try{
    await f.inbound(f.conv.id,'long day at work');await f.enable();
    const count=(name:string)=>f.calls.filter(c=>c===name).length;
    // Under the share: a "what she said" note runs.
    await readSaid(f.engine,f.owner,f.conv,['my cat mochi says hi'],undefined,f.engine.now());
    assert.equal(count('her_said'),1);assert.equal(f.engine.backgroundBlocked(f.conv.id),undefined);
    // Background spend reaches 30% of the $1 daily limit.
    f.store.put('usage',randomUUID(),{cost:0.3,createdAt:Date.now(),role:'facts',model:'fixture'},f.owner.id);
    assert.ok(f.engine.budget().background>=0.3);assert.match(f.engine.backgroundBlocked()!,/background AI budget/);
    await readSaid(f.engine,f.owner,f.conv,['my cat mochi says hi again'],undefined,f.engine.now());
    assert.equal(count('her_said'),1,'no note');
    // A check-in that comes due is skipped, and one already queued does not start.
    const c=f.engine.conversation(f.conv.id);
    const due:Job={id:randomUUID(),conversationId:c.id,status:'scheduled',kind:'checkin',source:'model',replySource:'model',content:'',decision:{stage:'rapport',beat:'checkin',checkIn:true,reasons:[]},conversationRevision:c.revision,creatorRevision:1,controlEpoch:c.controlEpoch,globalEpoch:f.engine.global().epoch,dueAt:f.engine.now()-1,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};
    f.store.put('job',due.id,due,f.owner.id);await f.engine.tick();
    assert.equal(f.store.get<Job>('job',due.id)!.status,'cancelled');assert.match(f.store.get<Job>('job',due.id)!.error!,/background AI budget/);
    const queued=f.engine.queue(f.conv.id,'model',undefined,undefined,'two_layer','checkin');await f.engine.generate(queued);
    assert.equal(f.store.get<Job>('job',queued.id)!.status,'cancelled');assert.equal(f.store.get<Job>('job',queued.id)!.cost,0,'nothing billed');
    assert.equal(count('creator_brain'),0,'no model call for background work');
    // A fan waiting on a reply still gets one.
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    assert.equal(f.store.get<Job>('job',job.id)!.status,'ready');assert.equal(count('creator_brain'),1);
    assert.ok(f.calls.length>count('her_said')+count('creator_brain'),'the writer ran');
    // The share is the owner's setting.
    f.store.put('meta','aiLimits',{backgroundShare:0.5});assert.equal(f.engine.backgroundBlocked(f.conv.id),undefined);
  }finally{await f.close();}
});
