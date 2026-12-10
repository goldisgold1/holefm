// FIX1201b #1 (Vincent, Dec 1: "one automatic retry when a reply fails"). After the writer's own retries and the backup writer, a failed
// reply is written once more RETRY_AFTER_MS later (server/reply-retry.ts), only while nobody answered him, he has not written again and
// he has not left. One retry per (chat, his message); the phones hear "A reply failed" only when the retry fails too (or cannot run and
// nobody answered him). Offline: mocked model transport, in-memory store, invented lines.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {RETRY_AFTER_MS,RETRY_KIND,bookRetry,maybeRetrySweep,retrySweep,type ReplyRetry} from '../server/reply-retry.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job} from '../shared/types.ts';

const owner:Creator={id:'retry-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant'}};
const ok=(content:unknown)=>Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});
/** The Brain always reads his turn; every other call (the writer) gets 429 while `down`, so the reply fails after its own retries. */
function provider(){
  const st={down:true};
  const transport=(async(_url:unknown,options:any)=>{const b=JSON.parse(options.body);
    if(b.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(b.messages[1].content);
      return ok(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'}))));}
    if(st.down)return new Response('{}',{status:429,headers:{'retry-after':'0'}});
    return ok({bubbles:['glad you said hello, hows ur day?']});}) as typeof fetch;
  return {st,transport};
}
async function fixture(kind:'stacked'|'telegram'='stacked'){
  const p=provider(),store=new Store(':memory:'),{app,engine,autoQa}=await createApplication(store,{transport:p.transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:unknown)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as any})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,subscriber:true},
    state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now(),
    platform:{kind,creatorUserId:'creator-user',channelUrl:`ch-${randomUUID()}`,fanUserId:'fan-user',linkedAt:1,...(kind==='telegram'?{chatId:4242}:{})}};
  store.put('conversation',conv.id,conv,owner.id);
  const told:string[]=[];engine.onEvent=e=>{told.push(e.conversationId);};// the phones ("A reply failed"), as app.ts wires them
  const say=async(content:string,role:'fan'|'human'='fan')=>{const r=await request('POST',`/api/conversations/${conv.id}/messages`,{content,eventId:randomUUID(),role,pipeline:'two_layer'});
    assert.equal(r.statusCode,200,r.body);return r.json().message.id as string;};
  const fanMsg=await say('Hello there.');
  await request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']},
    fallback:{enabled:false,model:'backup/writer-model',providerOnly:['backup-route'],inputPrice:1,outputPrice:1}});
  const jobs=()=>store.byConversation<Job>('job',conv.id).filter(j=>(j.kind??'reply')==='reply');
  const row=()=>store.get<ReplyRetry>(RETRY_KIND,`${conv.id}:${fanMsg}`);
  /** Her reply to his message fails: the writer stays down through its own retries (the backup writer is off). */
  const failFirst=async()=>{const job=engine.queue(conv.id,'model');await engine.generate(job);assert.equal(store.get<Job>('job',job.id)!.status,'failed');return {job,at:Date.now()};};
  const retryJob=(first:Job)=>jobs().find(j=>j.id!==first.id);
  /** A creator-side message stored the way the platform syncs store it (no takeover, no control change), e.g. her mass message. */
  const stored=(content:string,extra:Record<string,unknown>={})=>{const id=randomUUID();
    store.put('message',id,{id,conversationId:conv.id,role:'human',content,at:engine.now(),status:'local_accepted',...extra},owner.id);return id;};
  return {store,engine,autoQa,request,conv,told,say,stored,fanMsg,jobs,row,failFirst,retryJob,st:p.st,close:async()=>{await app.close();store.close();}};
}

test('the sweep rides the existing 500 ms tick (AutoQa.tick, run by index.ts): a due retry starts without any new timer',async()=>{
  const f=await fixture();try{
    const {job:first}=await f.failFirst();
    f.autoQa.tick();assert.equal(f.jobs().length,1,'not due yet');
    f.store.put('meta','clockOffset',RETRY_AFTER_MS+5_000);// the engine clock, 95 s on
    f.autoQa.tick();
    assert.ok(f.retryJob(first),'the retry is queued by the tick');assert.equal(f.row()?.status,'running');
  }finally{await f.close();}});

test('her free mass message (Stacked) is not a person answering him: the retry still runs',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    f.stored('new pics on my page today 💕');// what stacked-sync stores for a free mass message: role human, no offer, no takeover
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.ok(f.retryJob(first),'the retry is queued');assert.equal(f.row()?.status,'running');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('on Telegram, a send from her side with no takeover (the composer or a mass send, stored alike): no retry, which could answer him twice, and the phones are told',async()=>{
  for(const extra of [{},{offer:{price:0,media:[{id:'v1',name:'',type:'photo'}],origin:'mass'}}]){
    const f=await fixture('telegram');try{
      const {at}=await f.failFirst();
      f.stored('heyy sorry babe here u go',{...extra,platformStatus:'sending'});// what telegram-sync sendManual (and sendMass) stores
      retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
      assert.equal(f.jobs().length,1,`no retry ${JSON.stringify(extra)}`);assert.equal(f.row()?.status,'told');assert.deepEqual(f.told,[f.conv.id],'told, never silent');
    }finally{await f.close();}}});

test('on Telegram, the owner\'s own message (it takes the chat over) is an answer: no retry, nobody told',async()=>{
  const f=await fixture('telegram');try{
    const {at}=await f.failFirst();await f.say('heyy sorry was driving','human');
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(f.jobs().length,1);assert.equal(f.row()?.status,'skipped');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('Stacked: her free mass message after the chat\'s controls moved (pause, mode switch) is unclear: no retry, the phones are told',async()=>{
  const f=await fixture();try{
    const {at}=await f.failFirst();
    f.stored('new pics on my page today 💕');
    const c=f.store.get<Conversation>('conversation',f.conv.id)!;f.store.put('conversation',c.id,{...c,controlEpoch:c.controlEpoch+1},c.creatorId);
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(f.jobs().length,1,'no retry');assert.equal(f.row()?.status,'told');assert.deepEqual(f.told,[f.conv.id]);
  }finally{await f.close();}});

test('told after the hour, then a restart re-queues the reply and it fails: still told once',async()=>{
  const f=await fixture();try{
    const {at}=await f.failFirst();
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);retrySweep(f.engine,at+RETRY_AFTER_MS+5_000+3_600_000+1_000);
    assert.deepEqual(f.told,[f.conv.id]);
    f.engine.recover();assert.equal(f.engine.resumeReplies(),1);
    const again=f.jobs().find(j=>j.status==='pending')!;await f.engine.generate(again);
    assert.equal(f.store.get<Job>('job',again.id)!.status,'failed');assert.deepEqual(f.told,[f.conv.id],'one alert per message');
  }finally{await f.close();}});

test('the sweep never throws out of the 500 ms tick, even when the store is gone',()=>{
  const broken={now(){throw new Error('database is not open');},store:{audit(){throw new Error('database is not open');}}} as unknown as Parameters<typeof maybeRetrySweep>[0];
  assert.doesNotThrow(()=>maybeRetrySweep(broken));});

test('a retry stuck for an hour is told once; if it fails later, the phones are not told again',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);const retry=f.retryJob(first)!;
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000+3_600_000+1_000);
    assert.deepEqual(f.told,[f.conv.id],'told after the hour');
    await f.engine.generate(retry);assert.equal(f.store.get<Job>('job',retry.id)!.status,'failed');
    assert.deepEqual(f.told,[f.conv.id],'not told a second time');
  }finally{await f.close();}});

test('a failed reply is not told at once: one retry 90 s later, keyed by chat and message; the phones hear only when it fails too, once',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    assert.deepEqual(f.told,[],'no "A reply failed" on the first failure');
    assert.equal(f.row()?.status,'waiting');
    retrySweep(f.engine,at+RETRY_AFTER_MS-5_000);assert.equal(f.jobs().length,1,'nothing before its time');
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);retrySweep(f.engine,at+RETRY_AFTER_MS+6_000);
    assert.equal(f.jobs().length,2,'one retry, however often the sweep runs');
    const retry=f.retryJob(first)!;
    assert.equal(f.store.get('request',`${f.conv.id}:retry:${f.fanMsg}`),retry.id,'the engine\'s own once-only key: (chat, his message)');
    await f.engine.generate(retry);
    assert.equal(f.store.get<Job>('job',retry.id)!.status,'failed');
    assert.deepEqual(f.told,[f.conv.id],'told once, after the retry failed');
    retrySweep(f.engine,at+10*RETRY_AFTER_MS);
    assert.equal(f.jobs().length,2,'never a second retry');assert.equal(f.told.length,1,'never told twice');assert.equal(f.row()?.status,'told');
  }finally{await f.close();}});

test('a retry that works: her reply is written, nobody is told',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    f.st.down=false;retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    const retry=f.retryJob(first)!;await f.engine.generate(retry);
    assert.equal(f.store.get<Job>('job',retry.id)!.status,'ready','a draft for review, as any reply in review mode');
    retrySweep(f.engine,at+RETRY_AFTER_MS+10_000);
    assert.equal(f.row()?.status,'done');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('a person answered him meanwhile: no retry, nobody told',async()=>{
  const f=await fixture();try{
    const {at}=await f.failFirst();
    await f.say('heyy sorry was driving','human');
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(f.jobs().length,1,'no retry');assert.equal(f.row()?.status,'skipped');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('her thank-you for a tip is not an answer to his message: the retry still runs',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    const thanks={id:randomUUID(),conversationId:f.conv.id,status:'sent',kind:'thanks',source:'model',content:'',createdAt:Date.now(),decision:{stage:'heated',beat:'payoff',reasons:[]}};
    f.store.put('job',thanks.id,thanks,owner.id);
    f.store.put('message',`${thanks.id}-m`,{id:`${thanks.id}-m`,conversationId:f.conv.id,role:'ai',content:'omg thank u babe',at:f.engine.now(),status:'sent',jobId:thanks.id,platformStatus:'sent'},owner.id);
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.ok(f.retryJob(first)&&f.retryJob(first)!.id!==thanks.id,'the retry is queued');assert.equal(f.row()?.status,'running');
  }finally{await f.close();}});

test('he wrote again: the retry is dropped (his newer message gets its own reply), nobody told',async()=>{
  const f=await fixture();try{
    const {at}=await f.failFirst();
    await f.say('hello??');
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(f.jobs().length,1,'no retry for the older message');assert.equal(f.row()?.status,'skipped');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('he left (his Stacked membership ended since): no retry, nobody told',async()=>{
  const f=await fixture();try{
    const {at}=await f.failFirst();
    const c=f.store.get<Conversation>('conversation',f.conv.id)!;f.store.put('conversation',c.id,{...c,fan:{...c.fan,subscriber:false}},c.creatorId);
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(f.jobs().length,1);assert.equal(f.row()?.status,'skipped');assert.deepEqual(f.told,[]);
  }finally{await f.close();}});

test('a retry cancelled with nobody answering him (her settings changed) is told; so is one that cannot start (global stop)',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);const retry=f.retryJob(first)!;
    f.engine.invalidate(undefined,owner.id);assert.equal(f.store.get<Job>('job',retry.id)!.status,'cancelled');
    retrySweep(f.engine,at+RETRY_AFTER_MS+10_000);
    assert.deepEqual(f.told,[f.conv.id],'no reply went out and nobody answered: the phones are told');
  }finally{await f.close();}
  const g=await fixture();try{
    const {at}=await g.failFirst();
    assert.equal((await g.request('POST','/api/control',{stopped:true})).statusCode,200);
    retrySweep(g.engine,at+RETRY_AFTER_MS+5_000);
    assert.equal(g.jobs().length,1);assert.deepEqual(g.told,[g.conv.id],'the retry could not start: told at once');assert.equal(g.row()?.status,'told');
  }finally{await g.close();}});

test('a restart during the retry: the job it cut off is re-queued by resumeReplies and followed; told once when that fails',async()=>{
  const f=await fixture();try{
    const {job:first,at}=await f.failFirst();
    retrySweep(f.engine,at+RETRY_AFTER_MS+5_000);const retry=f.retryJob(first)!;
    f.engine.recover();assert.equal(f.store.get<Job>('job',retry.id)!.status,'interrupted');
    assert.equal(f.engine.resumeReplies(),1);
    const again=f.jobs().find(j=>![first.id,retry.id].includes(j.id))!;assert.ok(again,'re-queued after the restart');
    retrySweep(f.engine,at+RETRY_AFTER_MS+10_000);
    assert.equal(f.row()?.jobId,again.id,'the row follows the re-queued job');assert.deepEqual(f.told,[]);
    await f.engine.generate(again);
    retrySweep(f.engine,at+RETRY_AFTER_MS+15_000);
    assert.deepEqual(f.told,[f.conv.id],'told once');assert.equal(f.jobs().length,3,'no further retry');
  }finally{await f.close();}});

test('only a fan reply is retried: a check-in, a manual script step, a connector draft or a Playground chat is told at once, as before',async()=>{
  const f=await fixture();try{
    const {job}=await f.failFirst();f.store.remove(RETRY_KIND,`${f.conv.id}:${f.fanMsg}`);
    for(const other of [{...job,kind:'checkin' as const},{...job,manualScriptId:'s1'},{...job,requestOrigin:'mcp'}])
      assert.equal(bookRetry(f.engine,other as Job),false,JSON.stringify({kind:other.kind}));
    const c=f.store.get<Conversation>('conversation',f.conv.id)!;f.store.put('conversation',c.id,{...c,playground:{placeholders:false}},c.creatorId);
    assert.equal(bookRetry(f.engine,job),false,'Playground');
    assert.equal(f.store.get(RETRY_KIND,`${f.conv.id}:${f.fanMsg}`),undefined,'nothing booked');
  }finally{await f.close();}});
