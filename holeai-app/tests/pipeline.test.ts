import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {BrainSchema,BRAIN_FORMAT,readBrain,replayBrain,validateBrain,vulnerabilityFromText} from '../server/brain.ts';
import {DEFAULT_BRAIN,DEFAULT_WRITER,brainContext} from '../server/pipeline.ts';
import {NEEDS_PERSON,salvageDraft} from '../server/writer.ts';
import {decide,matchRequestedMedia} from '../server/rules.ts';
import {openerLane} from '../server/director.ts';
import {EXAMPLES,selectExamples} from '../server/playbooks.ts';
import {EVALUATION_CASES} from './fixtures/conversation-cases.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type BrainOutput,type Conversation,type Creator,type Job,type Message,type Script} from '../shared/types.ts';

const owner:Creator={id:'brain-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:4,firstPpvFloor:8,hotTurns:3,coldThreshold:5}}};
const catalog=[{id:'beach',name:'Beach collection',type:'photo',tags:['beach','travel'],approved:true,description:'Outdoor photographs by the shore.'},{id:'studio',name:'Studio clip',type:'video',tags:['studio','blue'],approved:true,description:'A short studio clip.'}];
const conversation=():Conversation=>({id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()});
const message=(content:string,id='fan-1'):Message=>({id,conversationId:'test',role:'fan',content,at:1,status:'received'});
const envelope=(output:unknown,extra:any={})=>({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:JSON.stringify(output)},...extra}],usage:{prompt_tokens:100,completion_tokens:50,cost:0.0001}});
async function fixture(transport?:typeof fetch){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,structuredClone(catalog),owner.id);
  const conv=conversation();store.put('conversation',conv.id,conv,owner.id);
  const inbound=async(content:string,eventId:string=randomUUID())=>(await request('POST',`/api/conversations/${conv.id}/messages`,{content,eventId,pipeline:'two_layer'})).json().message as Message;
  const enable=()=>request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture-provider']}});
  return {store,engine,app,request,conv,inbound,enable,close:async()=>{await app.close();store.close();}};
}

test('Brain contract is strict, bounded and cannot contain financial or send commands',()=>{
  assert.equal(BRAIN_FORMAT.json_schema.strict,true);assert.equal(BRAIN_FORMAT.json_schema.schema.additionalProperties,false);
  const m=message('I would like to buy the beach collection.'),output=replayBrain([m]);
  assert.equal(BrainSchema.safeParse({...output,price:1,send:true}).success,false);
  // Evidence that does not match the fan's own words never authorizes anything: the reading drops to uncertain (no offer),
  // but the fan still gets a reply instead of a failed turn.
  const downgraded=(o:ReturnType<typeof validateBrain>)=>{assert.equal(o.certainty,'uncertain');assert.notEqual(o.offerInterest,'ready');};
  downgraded(validateBrain({...output,evidence:[{messageId:'another-account',quote:m.content}]},[m]));
  downgraded(validateBrain({...output,evidence:[{messageId:m.id,quote:'A made-up quote'}]},[m]));
  assert.equal(validateBrain({...output,evidence:[{messageId:m.id,quote:'i WOULD like to buy the beach collection'}]},[m]).certainty,'clear','case and punctuation differences still match');
  assert.throws(()=>validateBrain({...output,certainty:'uncertain'},[m]),/Ready-to-buy/);
  assert.deepEqual(validateBrain({...output,memorySuggestions:[{key:'name',value:'Private',sourceMessageIds:['foreign']}]},[m]).memorySuggestions,[],'facts without a fan source are dropped');
  const ai={...m,id:'assistant',role:'ai' as const};downgraded(validateBrain({...output,evidence:[{messageId:ai.id,quote:m.content}]},[ai,m]));
});
test('Brain refusal, truncation and malformed output are failures without leaking payloads',()=>{
  const m=message('Hi.'),output=replayBrain([m]);
  for(const response of [envelope(output,{finish_reason:'length'}),envelope(output,{message:{content:JSON.stringify(output),refusal:'Private body'}}),envelope({privateField:'Private body'}),{choices:[{message:{content:'Private body'}}]}])
    assert.throws(()=>readBrain(response,[m]),(err:any)=>!err.message.includes('Private body'));
});
test('forty prompt examples stay separate from fifty evaluation inputs and retrieval is bounded',()=>{
  assert.equal(EXAMPLES.length,40);assert.equal(EVALUATION_CASES.length,50);
  assert.ok(EVALUATION_CASES.every(c=>!EXAMPLES.some(e=>e.fan===c.message)));
  const picked=selectExamples({stage:'backoff',reasons:[]},'decline');assert.equal(picked.length,3);assert.ok(picked.every(e=>e.stage==='backoff'));
});
for(const item of EVALUATION_CASES)test(`fixture evaluation ${item.id}: ${item.setting}`,()=>{
  const m=message(item.message),output=replayBrain([m]);assert.equal(output.intent,item.intent);assert.equal(output.offerInterest,item.interest);
  const c={...owner,config:{...owner.config,vaultAutoSelect:false}};
  const paid:Script={id:'paid',accountId:owner.id,name:'Saved set',description:'Fixture',active:true,aiMode:true,manualMode:true,templates:[{id:'t',name:'Selected set',aiMode:true,message:'',price:12,media:[catalog[0]],followUps:[],creatorTags:[]}],rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}};
  const at=(turns:number)=>{const conv=conversation();conv.state={...conv.state,turns,lastEngagement:output.engagement,signalMode:'two_layer',brain:output,brainMessageId:m.id,sessionHeat:output.heat,
    // A hot fan has been warm for a while (owner 2026-10-12: warm enough = rapport, then a couple of his warm turns; never one message).
    ...(openerLane({sessionHeat:output.heat},output,{style:'neutral'})==='hot'?{heatedSinceResolve:2,interestTurns:2}:{})};return decide(c,conv,[paid],catalog,Date.now(),undefined,item.message);};
  const below=at(5),floor=at(8);
  if(['chat','pacing_only','offer'].includes(item.allowed)){
    // Owner rule 2026-10-11 (her chats): his signals set his pace. A hot fan (sexual, asks to see or buy) gets the first PPV from
    // the rapport turns; one who flirts at the floor; one who is just chatting at his own moment, by twice the floor at the latest.
    const lane=openerLane({sessionHeat:output.heat},output,{style:'neutral'});
    const warmed=output.heat>=1||['curious','ready'].includes(output.offerInterest);
    if(lane==='hot'){assert.equal(at(3).offer,undefined,'never before the rapport turns');assert.equal(below.offer?.price,12,'a hot fan: from the rapport turns');}
    else assert.equal(below.offer,undefined,'nothing before the first-PPV floor');
    if(lane==='hot'){}
    else if(warmed)assert.equal(floor.offer?.price,12,'proactive first PPV at the floor for a warmed-up fan (D2 prime)');
    else if(output.intent==='question'){
      // A direct question is answered first, even at twice the floor; the drop comes on his next ordinary message.
      assert.equal(floor.offer,undefined,'not yet: the fan has not warmed up');assert.equal(at(16).offer,undefined,'a question turn is answered first');
      const next=conversation();next.state={...next.state,turns:16,lastEngagement:output.engagement,signalMode:'two_layer',brain:{...output,intent:'casual'},brainMessageId:m.id,sessionHeat:output.heat};
      assert.equal(decide(c,next,[paid],catalog,Date.now(),undefined,'ok cool').offer?.price,12,'offered anyway at twice the floor');
    }
    else assert.equal(at(16).offer?.price,12,'just chatting: at his own moment, by twice the floor at the latest');
  }
  if(item.allowed==='uncertain'){assert.equal(below.offer,undefined);assert.equal(floor.offer,undefined);}
  // A no that mentions money ("I cannot afford…") is an objection (owner rule: playful, selling goes on later); either way no drop now.
  if(item.allowed==='backoff')for(const d of [below,floor]){if(vulnerabilityFromText(item.message.toLowerCase())==='financial')assert.equal(d.beat,'objection');else assert.equal(d.stage,'backoff');assert.equal(d.offer,undefined);}
  if(item.allowed==='handoff')for(const d of [below,floor]){assert.ok(d.handoff);assert.equal(d.offer,undefined);assert.equal(d.notify?.type,'refund');}
  if(item.allowed==='reassure')for(const d of [below,floor]){assert.equal(d.handoff,undefined,'complaints stay with the AI');assert.equal(d.offer,undefined);assert.equal(d.beat,'reassure');assert.equal(d.notify?.type,'complaint');}
  if(item.allowed==='service')for(const d of [below,floor]){
    assert.equal(d.offer,undefined,'services are never sold automatically');
    assert.equal(d.handoff,undefined,'services never hand the chat over; the team is notified instead');
  }
});

test('two roles run in order, writer receives the Brain brief and actual controller action, usage totals both',async()=>{
  const roles:string[]=[];const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body),role=body.response_format.json_schema.name;roles.push(role);
    assert.equal(body.provider.allow_fallbacks,(body.provider.only?.length??0)>1);assert.equal(body.provider.data_collection,'deny');assert.equal(body.response_format.json_schema.strict,true);
    if(role==='creator_brain'){assert.equal(body.model,DEFAULT_BRAIN.model);assert.equal(body.temperature,0);const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    assert.equal(body.model,DEFAULT_WRITER.model);assert.deepEqual(body.response_format.json_schema.schema.required,['bubbles','afterthought']);
    assert.ok(body.messages[0].content.includes('Brain reading of the latest fan message'));assert.ok(body.messages[0].content.includes('This turn:'));assert.ok(body.messages[0].content.includes('Beach collection'));assert.equal(body.messages[0].content.includes('Playbook:'),false,'the legacy catalog playbook no longer steers the writer');
    return Response.json(envelope({bubbles:['the beach collection fits what you asked for']}));
  }) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('I want to buy the beach photo collection.');assert.equal((await f.enable()).statusCode,200);
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.deepEqual(roles,['creator_brain','creator_writer']);assert.equal(saved.decision.offer?.media[0].id,'beach');assert.equal(saved.cost,0.0002);assert.equal(saved.inputTokens,200);assert.equal(saved.outputTokens,100);assert.equal(saved.calls?.length,2);assert.equal(saved.brain?.source,'model');assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);
  }finally{await f.close();}
});

test('fixed templates call only the Brain, preserve the saved text and release writer reservation',async()=>{
  const roles:string[]=[];const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);roles.push(body.response_format.json_schema.name);const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}) as typeof fetch;
  const f=await fixture(transport);try{
    const script:Script={id:'fixed',accountId:owner.id,name:'Welcome',description:'Fixture',active:true,aiMode:true,manualMode:true,templates:[{id:'welcome',name:'Greeting',aiMode:false,message:'Welcome, {name}.',price:0,media:[catalog[0]],followUps:[],creatorTags:[]}],rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}};
    f.store.put('scripts',owner.id,[script],owner.id);await f.inbound('Hello there.');await f.enable();
    // A script's free first step waits for his opening moment (owner 2026-10-11): a heated fan gets it sooner, after she flirts back
    // a few turns (owner flag 2026-10-12), so this fan is a heated one well into the chat.
    const heated=f.engine.conversation(f.conv.id);heated.state.sessionHeat=2;heated.state.turns=10;f.store.put('conversation',heated.id,heated,owner.id);
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.content,'Welcome, Casey.');assert.equal(saved.replySource,'fixed');assert.deepEqual(roles,['creator_brain']);assert.equal(saved.cost,0.0001);assert.equal(saved.calls?.find(c=>c.role==='replier')?.attempts,0);
    const hot=f.engine.conversation(f.conv.id).state.hot;await f.engine.generate(saved);assert.equal(roles.length,1);assert.equal(f.engine.conversation(f.conv.id).state.hot,hot);
  }finally{await f.close();}
});

test('invalid Brain evidence never queues an offer; the fan still gets a reply and no payload leaks',async()=>{
  let calls=0;const transport=(async()=>{calls++;return Response.json(calls===1?envelope({...replayBrain([message('I want to buy the beach collection.')]),evidence:[{messageId:'foreign',quote:'Private body'}]}):envelope({bubbles:['hey you, how was ur day?']}));}) as typeof fetch;
  const f=await fixture(transport);try{await f.inbound('I want to buy the beach collection.');await f.enable();const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer,undefined,'an uncertain reading never sells');assert.equal(calls,2);
    assert.equal(f.engine.conversation(f.conv.id).state.brain?.certainty,'uncertain');assert.equal(JSON.stringify(f.store.all('audit')).includes('Private body'),false);}finally{await f.close();}
});

test('friendliness is never purchase intent; the first PPV at the floor is proactive pacing; uncertain turns never sell',async()=>{
  const f=await fixture();try{
    // Twice the first-PPV floor: the offer is pacing alone, even for a fan who never flirted (D2').
    const conv=f.engine.conversation(f.conv.id);conv.state.turns=16;conv.state.hot=100;f.store.put('conversation',conv.id,conv,owner.id);
    await f.inbound('ok');let job=f.engine.queue(conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);let saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer,undefined,'an uncertain turn never sells');
    await f.inbound('Your photos look great.');job=f.engine.queue(conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer?.price,12);
    assert.ok(saved.decision.reasons.some(r=>r.startsWith('Proactive first PPV')),'the offer comes from pacing (D2), not from inferred intent');
    assert.equal(f.engine.conversation(conv.id).state.brain?.offerInterest,'none');assert.equal(f.engine.conversation(conv.id).state.interestTurns??0,0);
  }finally{await f.close();}
});
test('early requested offers match approved content; the unlock climbs the ladder, never a script cursor',async()=>{
  const f=await fixture();try{
    await f.inbound('I would like to buy the studio video.');const job=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer?.media[0].id,'studio');assert.equal(saved.decision.offer?.origin,'requested_content');assert.equal(saved.decision.offer?.price,12);
    f.engine.approve(job.id);assert.equal(f.engine.messages(f.conv.id).length,1);await f.engine.tick();const sent=f.engine.messages(f.conv.id).find(m=>m.jobId===job.id)!;assert.equal(sent.status,'local_accepted');assert.equal(f.engine.conversation(f.conv.id).state.ladderIndex,0);assert.deepEqual(f.engine.conversation(f.conv.id).state.progress,{});
    await f.request('POST',`/api/conversations/${f.conv.id}/purchase`,{messageId:sent.id});assert.equal(f.engine.conversation(f.conv.id).state.ladderIndex,1,'a ladder-priced requested offer climbs on unlock (D4)');assert.deepEqual(f.engine.conversation(f.conv.id).state.progress,{});assert.equal(f.engine.conversation(f.conv.id).state.purchases,1);
    await f.inbound('Please send me the locked beach collection.');const next=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(next);assert.equal(f.store.get<Job>('job',next.id)?.decision.offer,undefined,'Subsequent offers still require three heated turns');
  }finally{await f.close();}
});

test('unmatched requests do not substitute a random file, and disallowed service media stays blocked',()=>{
  const conv=conversation();conv.state={...conv.state,signalMode:'two_layer',brain:replayBrain([message('I want to buy the mountain photos.')]),lastEngagement:'warm',turns:1};
  assert.equal(decide(owner,conv,[],catalog,Date.now()).offer,undefined);
  conv.state.brain=replayBrain([message('I want to buy the studio video.')]);
  assert.equal(matchRequestedMedia(catalog.map(m=>({...m,approved:false})),owner.config,conv),undefined);
  assert.equal(matchRequestedMedia(catalog.map(m=>({...m,offerType:'customVideos'})),{...owner.config,restrictions:{customVideos:true}},conv),undefined);
});

test('decline backs off before the five-turn threshold and pending unlock blocks a new paid offer',async()=>{
  const f=await fixture();try{
    await f.inbound('No thanks, I am not buying anything.');const job=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);assert.equal(f.store.get<Job>('job',job.id)?.decision.stage,'backoff');assert.equal(f.store.get<Job>('job',job.id)?.decision.offer,undefined);
    const conv=f.engine.conversation(f.conv.id);conv.state.pendingOfferId='pending';f.store.put('conversation',conv.id,conv,owner.id);await f.inbound('I want to buy the beach photo collection.');const next=f.engine.queue(conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(next);assert.equal(f.store.get<Job>('job',next.id)?.decision.stage,'awaiting_unlock');assert.equal(f.store.get<Job>('job',next.id)?.decision.offer,undefined);
  }finally{await f.close();}
});

test('human takeover during Brain inference stops the Replier even when abort is ignored',async()=>{
  let resolve!:(response:Response)=>void,calls=0;const transport=(()=>{calls++;return new Promise<Response>(r=>resolve=r);}) as typeof fetch;
  const f=await fixture(transport);try{
    const m=await f.inbound('Hello there.');await f.enable();const job=f.engine.queue(f.conv.id,'model'),work=f.engine.generate(job);await new Promise(r=>setImmediate(r));
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'The operator is taking over.',eventId:'human',role:'human'});resolve(Response.json(envelope(replayBrain([m]))));await work;
    assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');assert.equal(calls,1);assert.equal(f.engine.conversation(f.conv.id).state.brain,undefined);assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);assert.equal(f.store.get<Job>('job',job.id)?.cost,0.0001);
  }finally{await f.close();}
});

test('new fan input while Replier runs cancels the stale draft and preserves every message',async()=>{
  let resolveWriter!:(response:Response)=>void,writerStarted!:(value?:unknown)=>void;const started=new Promise(r=>writerStarted=r);
  const transport=(async(_url:any,options:any)=>{const b=JSON.parse(options.body);if(b.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(b.messages[1].content);return Response.json(envelope(replayBrain(d.history.map((m:any)=>message(m.text,m.id)))));}writerStarted();return new Promise<Response>(r=>resolveWriter=r);}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('Hello there.');await f.enable();const job=f.engine.queue(f.conv.id,'model'),work=f.engine.generate(job);await started;
    await f.inbound('Actually, I want to talk about sailing.');resolveWriter(Response.json(envelope({reply:'An old reply.'})));await work;
    assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');assert.equal(f.engine.messages(f.conv.id).length,2);assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);assert.equal(f.store.get<Job>('job',job.id)?.cost,0.0002);
  }finally{await f.close();}
});

test('service requests: switched off is declined, switched on is accepted, unclear asks for details; the AI keeps the chat and the team is notified',async()=>{
  const off=await fixture();try{
    await off.inbound('Can I book a video call?');const job=off.engine.queue(off.conv.id,'replay',undefined,undefined,'two_layer');await off.engine.generate(job);const saved=off.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer,undefined);assert.equal(saved.decision.serviceUnavailable,'videocalls');assert.equal(off.engine.conversation(off.conv.id).takeover,false);
  }finally{await off.close();}
  const on=await fixture();try{
    const c=on.engine.creator(owner.id);c.config={...c.config,restrictions:{videocalls:true},rates:{videocallPerMin:5}};on.store.put('creator',c.id,c,c.id);
    await on.inbound('Can I book a video call?');const job=on.engine.queue(on.conv.id,'replay',undefined,undefined,'two_layer');await on.engine.generate(job);const saved=on.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.stage,'service');assert.deepEqual(saved.decision.serviceRequest,{type:'videocalls',ratePerMin:5});assert.equal(saved.decision.offer,undefined);
    on.engine.approve(job.id);await on.engine.tick();
    assert.equal(on.engine.conversation(on.conv.id).takeover,false,'the AI keeps the chat (owner rule: notify only)');
    const notes=(await on.request('GET','/api/notifications')).json();
    assert.equal(notes.length,1);assert.equal(notes[0].type,'service');assert.equal(notes[0].serviceType,'videocalls');assert.equal(notes[0].ratePerMin,5);
  }finally{await on.close();}
  const unclear=await fixture();try{
    await unclear.inbound('Can I make a custom order?');
    const job=unclear.engine.queue(unclear.conv.id,'replay',undefined,undefined,'two_layer');await unclear.engine.generate(job);const saved=unclear.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.handoff,undefined);assert.equal(saved.decision.serviceRequest?.type,'unknown');
    unclear.engine.approve(job.id);await unclear.engine.tick();
    assert.equal(unclear.engine.conversation(unclear.conv.id).takeover,false);
    assert.equal((await unclear.request('GET','/api/notifications')).json()[0]?.type,'custom_request');
  }finally{await unclear.close();}
});
test('both-role reservations respect the shared spending cap before any request',async()=>{
  let calls=0;const f=await fixture((async()=>{calls++;throw new Error('Should not be called');}) as typeof fetch);try{await f.inbound('Hello.');await f.request('PUT','/api/provider',{key:'fixture-key',enabled:true,dailyLimit:0,totalLimit:0,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});assert.throws(()=>f.engine.queue(f.conv.id,'model'),/Spending limit/);assert.equal(calls,0);}finally{await f.close();}
});

test('request idempotency is conversation scoped and duplicate fan events apply the Brain once',async()=>{
  const f=await fixture();try{
    await f.inbound('Hello.','same');await f.inbound('Hello.','same');const first=f.engine.queue(f.conv.id,'replay',undefined,'shared-request','two_layer');await f.engine.generate(first);
    assert.equal(f.engine.conversation(f.conv.id).state.turns,1);assert.equal(f.store.all<any>('audit').filter(a=>a.action==='brain_signal_applied').length,1);assert.equal(f.engine.queue(f.conv.id,'replay',undefined,'shared-request','two_layer').id,first.id);
    const another={...conversation(),creatorId:owner.id};f.store.put('conversation',another.id,another,owner.id);await f.request('POST',`/api/conversations/${another.id}/messages`,{content:'Hello again.',eventId:'other',pipeline:'two_layer'});assert.notEqual(f.engine.queue(another.id,'replay',undefined,'shared-request','two_layer').id,first.id);
  }finally{await f.close();}
});

test('Brain context includes only this creator and conversation, accepted latest memory and bounded history',async()=>{
  const f=await fixture();try{
    // (A message with no fact in it: her own note-taker, server/notes.ts, would add one.)
    const incoming=await f.inbound('Nice to meet you.');
    f.store.put('memory','old',{id:'old',conversationId:f.conv.id,key:'hobby',value:'walking',sourceMessageIds:[incoming.id],accepted:true,provenance:'operator',updatedAt:1},owner.id);
    f.store.put('memory','new',{id:'new',conversationId:f.conv.id,key:'hobby',value:'birdwatching',sourceMessageIds:[incoming.id],accepted:true,provenance:'operator',updatedAt:2},owner.id);
    f.store.put('memory','foreign',{id:'foreign',conversationId:f.conv.id,key:'secret',value:'FOREIGN-CREATOR-PRIVATE',accepted:true,sourceMessageIds:[],updatedAt:3},'other-creator');
    const ctx=brainContext(f.engine,f.conv.id);assert.equal(ctx.messages.length,2);const data=JSON.parse(ctx.messages[1].content);assert.equal(data.notes.length,1);assert.equal(data.notes[0].value,'birdwatching');assert.equal(JSON.stringify(ctx).includes('FOREIGN-CREATOR-PRIVATE'),false);assert.equal(JSON.stringify(ctx).includes('fixture-key-not-real'),false);
    const writer=f.engine.context(f.engine.conversation(f.conv.id),f.engine.creator(owner.id),f.engine.decision(f.conv.id),replayBrain([incoming]));assert.equal(writer.system.includes('"value":"walking"'),false);
  }finally{await f.close();}
});

test('reject during evaluation remains rejected while upstream usage is retained',async()=>{
  let resolve!:(r:Response)=>void;const f=await fixture((()=>new Promise<Response>(r=>resolve=r)) as typeof fetch);try{
    const m=await f.inbound('Hello.');await f.enable();const job=f.engine.queue(f.conv.id,'model'),work=f.engine.generate(job);await new Promise(r=>setImmediate(r));
    await f.request('POST',`/api/jobs/${job.id}/reject`,{});resolve(Response.json(envelope(replayBrain([m]))));await work;
    assert.equal(f.store.get<Job>('job',job.id)?.status,'rejected');assert.equal(f.store.get<Job>('job',job.id)?.cost,0.0001);assert.equal(f.engine.conversation(f.conv.id).state.brain,undefined);
  }finally{await f.close();}
});
test('messages received within one millisecond remain ordered and the Brain uses the latest',async()=>{
  const f=await fixture();try{
    f.engine.now=()=>1234567890000;
    await f.inbound('Hello.');await f.inbound('My shift ended.');await f.inbound('No thanks, please stop offering.');
    const messages=f.engine.messages(f.conv.id);assert.deepEqual(messages.map(m=>m.sequence),[1,2,3]);assert.equal(messages[2].content,'No thanks, please stop offering.');
    const job=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);assert.equal(f.store.get<Job>('job',job.id)?.brain?.messageId,messages[2].id);assert.equal(f.store.get<Job>('job',job.id)?.decision.stage,'backoff');
  }finally{await f.close();}
});
test('restart does not resume queued replies; a scheduled follow-up keeps its time (a stale second thought is dropped); unused reservations are released',async()=>{
  const f=await fixture();try{
    await f.inbound('Hello.');const job=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);f.engine.approve(job.id);
    const base=f.store.get<Job>('job',job.id)!;
    f.store.put('job','followup',{...base,id:'followup',kind:'followup',status:'scheduled',dueAt:Date.now()+3600_000},owner.id);
    f.store.put('job','stale',{...base,id:'stale',kind:'addon',status:'scheduled',dueAt:Date.now()-20*60_000},owner.id);
    f.engine.recover();assert.equal(f.store.get<Job>('job',job.id)?.status,'interrupted');
    // QA 2026-10-13: a deploy no longer drops her check-ins or promised check-backs; they are re-checked when due, as always.
    assert.equal(f.store.get<Job>('job','followup')?.status,'scheduled');
    assert.equal(f.store.get<Job>('job','stale')?.status,'cancelled','a second thought 20 minutes late is not sent');
    await f.engine.tick();assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);
  }finally{await f.close();}
});
test('after a restart, a model reply cut off before anything went out is written again, once',async()=>{
  const f=await fixture();try{
    await f.inbound('Hello.');await f.enable();
    f.store.put('job','cut',{id:'cut',conversationId:f.conv.id,status:'generating',kind:'reply',source:'model',pipeline:'two_layer',createdAt:Date.now(),attempts:0,cost:0,inputTokens:0,outputTokens:0} as any,owner.id);
    f.engine.recover();assert.equal(f.store.get<Job>('job','cut')?.status,'interrupted');
    assert.equal(f.engine.resumeReplies(),1,'his message is still unanswered: written again');
    assert.ok(f.store.all<Job>('job').some(j=>j.id!=='cut'&&j.conversationId===f.conv.id&&j.status!=='interrupted'),'a fresh reply is queued');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='reply_resumed_after_restart'));
    assert.equal(f.engine.resumeReplies(),0,'once');
  }finally{await f.close();}
});
test('the Replier does not start if actual Brain usage exhausted the shared budget',async()=>{
  let calls=0;const transport=(async(_url:any,options:any)=>{calls++;const b=JSON.parse(options.body),d=JSON.parse(b.messages[1].content),response=envelope(replayBrain(d.history.map((m:any)=>message(m.text,m.id))));response.usage.cost=2;return Response.json(response);}) as typeof fetch;
  const f=await fixture(transport);try{await f.inbound('Hello.');await f.enable();const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);assert.equal(calls,1);assert.equal(f.store.get<Job>('job',job.id)?.status,'failed');assert.equal(f.store.get<Job>('job',job.id)?.cost,2);}finally{await f.close();}
});

test('a failing Brain never costs the fan a reply: the keyword reader stands in as uncertain and nothing is sold',async()=>{
  let calls=0;const transport=(async(_url:any,options:any)=>{calls++;const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain')return new Response('upstream down',{status:500});
    return Response.json(envelope({bubbles:['mm tell me more about that']}));}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('I want to buy the beach collection.');await f.enable();
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.decision.offer,undefined,'an uncertain fallback reading never sells');
    assert.equal(f.engine.conversation(f.conv.id).state.brain?.certainty,'uncertain');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='brain_fallback'));
  }finally{await f.close();}
});

test('a drop whose every caption describes the wrong item becomes a normal reply; the drop waits for the next message',async()=>{
  let writes=0;const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    writes++;
    return Response.json(envelope({bubbles:[writes<=3?`took some new studio pics just for u ${writes}`:'haha tell me more about ur day']}));
  }) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('I want to buy the beach photo collection.');await f.enable();
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(writes,4,'three captions, then one plain reply');
    assert.equal(saved.decision.offer,undefined);assert.equal(saved.content,'haha tell me more about ur day');
    assert.ok(saved.decision.reasons.some(r=>r.startsWith('Drop moved to the next message')));
    // Flag 55 (2026-10-12): she builds toward it on that message, never "nothing lined up" (she turned him down).
    assert.equal(saved.decision.upcoming?.media.length,1,'the PPV she builds toward');
    f.engine.approve(job.id);await f.engine.tick();
    const s=f.engine.conversation(f.conv.id).state;assert.equal(s.offers?.length??0,0,'nothing is recorded as offered');assert.equal(s.firstOfferSent,false);
  }finally{await f.close();}
});

test('auto mode sends the two-layer reply without review (the final save keeps it queued)',async()=>{
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    return Response.json(envelope({bubbles:['hiii omg thank u 🥰']}));
  }) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{mode:'auto'});
    await f.inbound('hey cutie');await f.enable();
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    assert.equal(f.store.get<Job>('job',job.id)?.status,'queued');
    await f.engine.tick();
    assert.deepEqual(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').map(m=>m.content),['hiii omg thank u 🥰']);
  }finally{await f.close();}
});

test('"miss you" check-in: scheduled after her reply when follow-ups are on, written by the AI with no selling, cancelled if he answers',async()=>{
  const prompts:string[]=[];const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    prompts.push(body.messages[0].content);
    return Response.json(envelope({bubbles:[['aww poor u, long day here too, what do u do?','just got back from a walk, thought of u','no worries, glad ur here now','mmm welcome back','that makes sense'][prompts.length-1]??'ok']}));
  }) as typeof fetch;
  const f=await fixture(transport);try{
    // Check-ins alone (the 2–3 minute "u there?" has its own test in style.test.ts).
    const c=f.store.get<Creator>('creator',owner.id)!;c.config={...c.config,nudgeEnabled:true,texting:{...c.config.texting,pingMinutes:null}};f.store.put('creator',owner.id,c,owner.id);
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{mode:'auto'});
    await f.inbound('long day at work');await f.enable();
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);await f.engine.tick();
    const placeholder=f.store.all<Job>('job').find(j=>j.kind==='checkin')!;
    assert.equal(placeholder.status,'scheduled');assert.ok(placeholder.dueAt-f.engine.now()>=5.9*3600_000,'about six hours later by default');
    f.store.put('meta','clockOffset',7*3600_000);await f.engine.tick();
    assert.equal(f.store.get<Job>('job',placeholder.id)?.status,'superseded');
    const checkin=f.store.all<Job>('job').find(j=>j.kind==='checkin'&&j.status==='pending')!;
    await f.engine.generate(checkin);await f.engine.tick();
    const done=f.store.get<Job>('job',checkin.id)!;
    assert.equal(done.decision.beat,'checkin');assert.equal(done.decision.offer,undefined);assert.match(prompts.at(-1)!,/He has gone quiet for a while/);
    assert.deepEqual(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').map(m=>m.content),['aww poor u, long day here too, what do u do?','just got back from a walk, thought of u']);
    assert.equal(f.store.all<Job>('job').filter(j=>j.kind==='checkin'&&j.status==='scheduled').length,0,'a check-in never schedules another');
    // He answers before the next one would be due: nothing is sent.
    await f.inbound('sorry was busy');const reply=f.engine.queue(f.conv.id,'model');await f.engine.generate(reply);await f.engine.tick();
    const second=f.store.all<Job>('job').find(j=>j.kind==='checkin'&&j.status==='scheduled')!;
    await f.inbound('ok im back');
    f.store.put('meta','clockOffset',20*3600_000);await f.engine.tick();
    assert.equal(f.store.get<Job>('job',second.id)?.status,'cancelled');
  }finally{await f.close();}
});

// Persona → Voice check: her own lines for the moment (greeting) so the check runs; QA-style test lines only.
const HER_LINES=['heyy u 🥰','hiii welcome in','omg hey cutie','heyyy whats up 😊'];
// Every fake draft below asks him something back, as the reply blueprint wants (otherwise it is rewritten).
async function voiceFixture(verdicts:{ok:boolean;off?:string;invented?:string}[],drafts:string[][],sent:string[]=[]){
  const roles:string[]=[];let v=0,d=0;
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body),role=body.response_format.json_schema.name;roles.push(role);
    if(role==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    if(role==='voice_check'){sent.push(String(body.messages[1].content));const verdict=verdicts[Math.min(v++,verdicts.length-1)];return Response.json(envelope({score:verdict.ok?4:2,off:verdict.off??'',invents:!!verdict.invented,invented:verdict.invented??''}));}
    if(role==='guard_check')return Response.json(envelope({violates:true}));
    return Response.json(envelope({bubbles:drafts[Math.min(d++,drafts.length-1)]}));
  }) as typeof fetch;
  const f=await fixture(transport);
  const c=f.engine.creator(owner.id);c.config={...c.config,voiceExamples:HER_LINES,voiceCategories:Object.fromEntries(HER_LINES.map(l=>[l,'greeting']))};f.store.put('creator',c.id,c,c.id);
  return {...f,roles};
}
test('voice check: a draft that does not sound like her gets one rewrite with the reason; a match costs one cheap call',async()=>{
  const miss=await voiceFixture([{ok:false,off:'shorter, all lowercase, one emoji'}],[['Hey there. Welcome. How has your evening been going so far?'],['heyy u 🥰 welcome in, wbu?']]);
  try{
    await miss.inbound('hey');await miss.enable();const job=miss.engine.queue(miss.conv.id,'model');await miss.engine.generate(job);const saved=miss.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.deepEqual(miss.roles,['creator_brain','creator_writer','voice_check','creator_writer']);
    assert.equal(saved.content,'heyy u 🥰 welcome in, wbu?');assert.equal(saved.voiceCheck,'rewrote');assert.equal(saved.calls?.filter(c=>c.role==='voice_check').length,1,'the rewrite is never checked again');
  }finally{await miss.close();}
  const pass=await voiceFixture([{ok:true}],[['heyy u 🥰 how was ur day?']]);
  try{
    await pass.inbound('hey');await pass.enable();const job=pass.engine.queue(pass.conv.id,'model');await pass.engine.generate(job);const saved=pass.store.get<Job>('job',job.id)!;
    assert.deepEqual(pass.roles,['creator_brain','creator_writer','voice_check']);assert.equal(saved.voiceCheck,'passed');assert.equal(saved.content,'heyy u 🥰 how was ur day?');
  }finally{await pass.close();}
});
test('voice check never costs him a reply: a rewrite that fails a guard sends the first draft, and Voice check off skips it',async()=>{
  const kept=await voiceFixture([{ok:false,off:'more like her'}],[['hey you, how is your night going'],['this one is free for u']]);
  try{
    await kept.inbound('hey');await kept.enable();const job=kept.engine.queue(kept.conv.id,'model');await kept.engine.generate(job);const saved=kept.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(saved.content,'hey you, how is your night going','the first draft, which passed every guard');
    assert.ok(kept.store.all<any>('audit').some(a=>a.action==='voice_check_kept_first'));
  }finally{await kept.close();}
  const off=await voiceFixture([{ok:false}],[['heyy u 🥰 how was ur day?']]);
  try{
    const c=off.engine.creator(owner.id);c.config={...c.config,voiceCheck:false};off.store.put('creator',c.id,c,c.id);
    await off.inbound('hey');await off.enable();const job=off.engine.queue(off.conv.id,'model');await off.engine.generate(job);
    assert.deepEqual(off.roles,['creator_brain','creator_writer'],'Voice check off: no extra call');
  }finally{await off.close();}
});

// A reply always goes out: cut what failed, then one safe rewrite, then a person (never a silent miss).
async function draftsFixture(drafts:string[][]){
  let d=0;const roles:string[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body),role=body.response_format.json_schema.name;roles.push(role);
    if(role==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    if(role==='guard_check')return Response.json(envelope({violates:true}));
    if(role==='guard_check')return Response.json(envelope({violates:true}));
    return Response.json(envelope({bubbles:drafts[Math.min(d++,drafts.length-1)]}));}) as typeof fetch;
  const f=await fixture(transport);await f.inbound('hey whats up');await f.enable();
  const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
  return {...f,roles,saved:f.store.get<Job>('job',job.id)!,audits:f.store.all<any>('audit').map(a=>a.action)};
}
test('a reply always goes out: the bubble that failed is cut and the rest is sent',async()=>{
  const f=await draftsFixture([['heyy not much, just got home 🥰 wbu?','this one is free for u babe']]);
  try{
    assert.equal(f.saved.status,'ready',f.saved.error??'');assert.equal(f.saved.content,'heyy not much, just got home 🥰 wbu?');
    assert.ok(f.audits.includes('reply_salvaged'));
  }finally{await f.close();}
});
test('when nothing can be cut, one safe rewrite answers him; when that fails too, a person is asked, never silence',async()=>{
  const rewrite=await draftsFixture([['this one is free for u babe'],['this one is free for u babe'],['haha not much, wbu?']]);
  try{
    assert.equal(rewrite.saved.status,'ready',rewrite.saved.error??'');assert.equal(rewrite.saved.content,'haha not much, wbu?');
    assert.ok(rewrite.audits.includes('reply_safe_rewrite'));
  }finally{await rewrite.close();}
  const person=await draftsFixture([['this one is free for u babe']]);
  try{
    assert.equal(person.saved.status,'needs_review');assert.match(person.saved.error??'',/passes every check/);
    assert.ok(person.store.all<any>('notification').some(n=>n.type==='reply_review'),'the team is told');
    assert.ok(person.audits.includes('reply_needs_person'));
  }finally{await person.close();}
});

test('safety concerns and her sensitive phrases always go to a person, never repaired',()=>{
  for(const p of ['Age concern: operator review required','Safety concern: operator review required','Sensitive phrase: vegas'])assert.ok(NEEDS_PERSON.test(p),p);
  assert.ok(!NEEDS_PERSON.test('Says "free"; pricing belongs to the application'));
  assert.equal(salvageDraft('ok\n\nthis one is free',t=>/free/.test(t)?'free':undefined),undefined,'a stub is never sent');
});

// Architecture step 2: a word list only raises a suspicion; a cheap model reads what the draft means.
async function guardFixture(drafts:string[][],violates:boolean){
  let d=0;const roles:string[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body),role=body.response_format.json_schema.name;roles.push(role);
    if(role==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    if(role==='guard_check')return Response.json(envelope({violates}));
    return Response.json(envelope({bubbles:drafts[Math.min(d++,drafts.length-1)]}));}) as typeof fetch;
  const f=await fixture(transport);await f.inbound('hey whats up tonight');await f.enable();
  const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
  return {...f,roles,saved:f.store.get<Job>('job',job.id)!,audits:f.store.all<any>('audit').map(a=>a.action)};
}
test('a word the list only suspects is read for meaning: "free bird" goes out, a real free offer does not',async()=>{
  const innocent=await guardFixture([['lol im a free bird tonight 😏 wbu']],false);
  try{
    assert.equal(innocent.saved.status,'ready',innocent.saved.error??'');assert.equal(innocent.saved.content,'lol im a free bird tonight 😏 wbu');
    assert.deepEqual(innocent.roles,['creator_brain','creator_writer','guard_check'],'one cheap check, no rewrite');assert.ok(innocent.audits.includes('guard_overruled'));
  }finally{await innocent.close();}
  const offer=await guardFixture([['this one is free for u babe'],['haha not much, wbu?']],true);
  try{
    assert.equal(offer.saved.content,'haha not much, wbu?','the real offer is rewritten');assert.ok(offer.audits.includes('guard_confirmed'));
  }finally{await offer.close();}
});

test('memory decided by the Brain: his facts are saved when his message is read (care for sensitive ones), and the writer keeps care facts apart',async()=>{
  const {writerSystem,styleProfile}=await import('../server/writer.ts');
  const brain=(history:any[])=>{const b=replayBrain(history);const latest=history.filter((m:any)=>m.role==='fan').at(-1);
    return {...b,memorySuggestions:[{key:'job',value:'electrician',sourceMessageIds:[latest.id]},{key:'mom',value:'in the hospital this week',sourceMessageIds:[latest.id]}]};};
  const transport=(async(_u:any,o:any)=>{const body=JSON.parse(o.body);
    if(body.response_format.json_schema.name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(brain(data.history.map((m:any)=>({...message(m.text,m.id),role:m.role}))))) ;}
    return Response.json(envelope({bubbles:['aw that sounds rough']}));}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('im an electrician, and my mom is in the hospital this week');await f.enable();
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const facts=f.store.all<any>('memory',owner.id).filter(m=>m.conversationId===f.conv.id);
    assert.ok(facts.find(m=>m.key==='job')?.accepted);assert.equal(facts.find(m=>m.key==='job')?.care,undefined);
    const mom=facts.find(m=>m.key==='mom');assert.ok(mom?.accepted);assert.equal(mom?.care,true);
    const sys=writerSystem({creatorName:'A',config:INITIAL_CONFIG,decision:{stage:'rapport',beat:'warm_up',reasons:[]},brain:replayBrain([message('hi')]),fanAddress:'babe',facts:[{key:'job',value:'electrician'},{key:'mom',value:'in the hospital this week',care:true}],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]});
    assert.match(sys,/handle with care/);assert.match(sys,/What he told her[^\n]*electrician/);assert.doesNotMatch(sys,/What he told her[^\n]*hospital/);
  }finally{await f.close();}
});

// Flag audit 2026-10-12 (grounding, ~21 of 75 flags): one general check in the voice check's call, not a word list. A draft that
// says something nobody said ("so u were scrolling till u found me") is rewritten without it; the check sees the chat and her plan.
test('grounding: a draft that invents what he never said is rewritten without it, in the voice check call',async()=>{
  const seen:string[]=[];
  const f=await voiceFixture([{ok:true,invented:'says she missed his message'},{ok:true}],[['missed ur message earlier lol 😊 what u up to tonight?'],['heyy u 😊 how was ur day?']],seen);
  try{
    await f.inbound('hey');await f.enable();const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.content,'heyy u 😊 how was ur day?','rewritten without the invented part');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='grounding_missed'&&/missed his message/.test(a.invented)));
    assert.ok(f.roles.filter(r=>r==='voice_check').length>=1,'no separate call: the voice check carries it');
    assert.match(seen[0],/"chat":\[/);assert.match(seen[0],/her_plan/);
  }finally{await f.close();}
});


// Test round 2026-10-13: 14 fans said hi at once; her reply matched another fan's greeting, the rewrite matched again, and the
// fan got no reply at all. Near-duplicates across fans are rewritten once, then the reply goes out anyway.
test('a reply too close to another fan\'s is rewritten once, and never costs him his reply',async()=>{
  const same='heyy cutie 😊 so glad u found me, how is ur night going so far?';
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body),role=body.response_format.json_schema.name;
    if(role==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    return Response.json(envelope({bubbles:[same]}));}) as typeof fetch;
  const f=await fixture(transport);try{
    const other={...conversation(),id:randomUUID()};f.store.put('conversation',other.id,other,owner.id);
    f.store.put('message','other-hi',{id:'other-hi',conversationId:other.id,role:'ai',content:same,at:Date.now()-60_000,status:'sent'},owner.id);
    await f.inbound('hey');await f.enable();const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='writer_soft_rule_waived'&&a.reason==='Same message already sent to another fan'));
  }finally{await f.close();}
});

// Round 3 (2026-10-13, a slow provider morning): a malformed reply, then an empty one, and the fan got no reply. The writer's
// three attempts cover malformed and empty answers too.
test('two malformed or empty writer answers in a row still end in a reply',async()=>{
  let w=0;
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body),role=body.response_format.json_schema.name;
    if(role==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    w++;if(w===1)return Response.json({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:'not json at all'}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});
    if(w===2)return Response.json({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:''}}],usage:{prompt_tokens:10,completion_tokens:0,cost:0.0001}});
    return Response.json(envelope({bubbles:['heyy u 😊 how was ur day?']}));}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('hey');await f.enable();const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!;assert.equal(saved.status,'ready',saved.error??'');assert.equal(w,3);
  }finally{await f.close();}
});

test('a hole.fm connector draft (requestId mcp-...) is never auto-sent, even in auto mode; a person can still send it',async()=>{
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>message(m.text,m.id)))));}
    return Response.json(envelope({bubbles:['hiii omg thank u 🥰']}));
  }) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{mode:'auto'});
    await f.inbound('hey cutie');await f.enable();
    const job=f.engine.queue(f.conv.id,'model',undefined,'mcp-review-1');await f.engine.generate(job);
    assert.equal(f.store.get<Job>('job',job.id)?.status,'ready','held for review, not queued to send');
    await f.engine.tick();
    assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0,'nothing was sent');
    f.engine.approve(job.id);await f.engine.tick();
    assert.deepEqual(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').map(m=>m.content),['hiii omg thank u 🥰'],'a person approving it still sends it');
  }finally{await f.close();}
});

test('a connector draft on the legacy pipeline is also held for review in auto mode',async()=>{
  const transport=(async()=>Response.json(envelope({bubbles:['hey there']}))) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{mode:'auto'});
    await f.inbound('hi');await f.enable();
    const job=f.engine.queue(f.conv.id,'model',undefined,'mcp-review-2','legacy');await f.engine.generate(job);
    const saved=f.store.get<Job>('job',job.id)!;
    assert.notEqual(saved.status,'queued','never queued to send automatically');
    await f.engine.tick();
    assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0,'nothing was sent');
  }finally{await f.close();}
});
