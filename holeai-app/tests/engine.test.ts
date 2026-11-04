import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_WRITER} from '../server/pipeline.ts';
import {decide,effectiveConfig,inWindow,pacing,replyDelay,storedListOverride,validateReply} from '../server/rules.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type Script} from '../shared/types.ts';

const creator:Creator={id:'creator-a',name:'Test creator',platform:'Local',config:{...INITIAL_CONFIG,creatorName:'Alex',replySpeed:'instant',nudgeEnabled:true,followupDelaySeconds:60},revision:1};
const conversation=():Conversation=>({id:randomUUID(),creatorId:creator.id,fan:{name:'Casey',nickname:'',lists:['1'],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:{...INITIAL_STATE(),lastEngagement:'neutral'},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()});
const script:Script={id:'s1',accountId:creator.id,name:'Welcome sequence',description:'Test fixture',active:true,aiMode:true,manualMode:true,templates:[{id:'welcome',name:'Welcome',aiMode:false,message:'Welcome in, {name}.',price:0,media:[{id:'a1',name:'Welcome photo',approved:true}],followUps:['How is your day going?','What have you been up to?'],creatorTags:[]},{id:'paid',name:'Approved set',aiMode:false,message:'I picked a set from my collection for you.',price:12,media:[{id:'a2',name:'Photo set',approved:true}],followUps:[],creatorTags:[]}],rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}};
async function fixture(transport?:typeof fetch){
  const store=new Store(':memory:');const {app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
  const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload!==undefined?{payload}:{})});
  store.put('creator',creator.id,structuredClone(creator),creator.id);store.put('scripts',creator.id,[structuredClone(script)],creator.id);store.put('catalog',creator.id,[],creator.id);
  const conv=conversation();store.put('conversation',conv.id,conv,creator.id);
  return {store,app,engine,request,conv,cookie,close:async()=>{await app.close();store.close();}};
}

test('null pacing inherits each visible default; a fan list sets its own mode and aggressiveness, the hardest-pushing list wins',()=>{
  assert.equal(pacing({pacing:{firstPpvFloor:null,hotTurns:5}}).firstPpvFloor,6);assert.equal(pacing({pacing:{hotTurns:5}}).hotTurns,5);
  const cfg={aggroMult:1,listOverrides:{1:{aggroMult:1.8},2:{aggroMult:2}}};
  assert.equal(effectiveConfig(cfg,['2','1']).aggroMult,2,'fans in a customized list use its level; in two lists, the one that pushes hardest');
  assert.equal(effectiveConfig(cfg,['3']).aggroMult,1,'everyone else follows the page');
  assert.deepEqual(storedListOverride(cfg,['1'])?.[1],{aggroMult:1.8});
  const modes={chatStyle:'free' as const,aggroMult:1.4,listOverrides:{w:{chatStyle:'new_subs' as const}}};
  assert.equal(effectiveConfig(modes,['w']).chatStyle,'new_subs');assert.equal(effectiveConfig(modes,['w']).aggroMult,1.4,'a field the list leaves unset follows the page');
});
test('reference import repairs only untouched legacy handoff defaults and preserves saved choices',async()=>{
  const f=await fixture();try{
    const legacy={...structuredClone(creator),id:'legacy-reference',revision:1};
    const edited={...structuredClone(creator),id:'edited-reference',revision:2};
    const explicit={...structuredClone(creator),id:'explicit-reference',revision:1};
    for(const c of [legacy,edited,explicit])f.store.put('creator',c.id,c,c.id);
    const body={accounts:[{id:'new-reference',name:'New reference'}],creators:[],configs:{'new-reference':{},[legacy.id]:{},[edited.id]:{},[explicit.id]:{humanChatters:true}},scripts:[],preferences:{},sensitiveWords:[],lists:[]};
    assert.equal((await f.request('POST','/api/reference/bootstrap',body)).statusCode,200);
    assert.equal(f.engine.creator('new-reference').config.humanChatters,false);
    assert.equal(f.engine.creator(legacy.id).config.humanChatters,false);
    assert.equal(f.engine.creator(edited.id).config.humanChatters,true);
    assert.equal(f.engine.creator(explicit.id).config.humanChatters,true);
    await f.request('POST','/api/reference/bootstrap',body);
    assert.equal(f.engine.creator(legacy.id).revision,2);
  }finally{await f.close();}
});
test('overnight time windows, same-hour windows and quiet-hour slowdown',()=>{
  assert.ok(inWindow(23,22,3));assert.ok(inWindow(2,22,3));assert.equal(inWindow(12,22,3),false);
  assert.ok(inWindow(11,0,0));assert.equal(replyDelay({replySpeed:'instant',quietHours:{start:23,end:7,tzOffset:0}},Date.UTC(2026,9,10,1)),90000);
});
test('script priority falls through ineligible list/time rules',()=>{
  const conv=conversation();const wrong={...script,id:'wrong',name:'Wrong audience',rules:{...script.rules,fanLists:['other']}};
  assert.equal(decide(creator,conv,[wrong,script],[],Date.UTC(2026,9,10,12)).script?.id,script.id);
  const nights={...script,id:'night',rules:{...script.rules,timeWindow:{enabled:true,presets:['nights']}}};
  assert.equal(decide(creator,conv,[nights,script],[],Date.UTC(2026,9,10,12)).script?.id,script.id);
  conv.fan.timezone='unknown';assert.equal(decide(creator,conv,[nights],[],Date.now()).script,undefined);
});
test('paid scripts obey pacing, pending unlock, delay, price floor and approved media',()=>{
  const conv=conversation();conv.state.progress[script.id]={index:1,lastSentAt:0,pendingPaid:false};conv.state.turns=5;
  assert.equal(decide(creator,conv,[script],[],Date.now()).offer,undefined);conv.state.turns=6;
  assert.equal(decide(creator,conv,[script],[],Date.now()).offer?.price,12);conv.state.pendingOfferId='pending';
  assert.equal(decide(creator,conv,[script],[],Date.now()).offer,undefined);delete conv.state.pendingOfferId;
  const unapproved=structuredClone(script);unapproved.templates[1].media[0].approved=false;assert.equal(decide(creator,conv,[unapproved],[],Date.now()).offer,undefined);
  const delayed=structuredClone(script);delayed.rules.customDelays={enabled:true,seconds:900};conv.state.progress[script.id].lastSentAt=Date.now();assert.equal(decide(creator,conv,[delayed],[],Date.now()).offer,undefined);
});
test('age, consent, takeover and post-purchase mode gates stop automation',()=>{
  const conv=conversation();conv.fan.ageStatus='unknown';assert.ok(decide(creator,conv,[],[],Date.now()).handoff);
  conv.fan.ageStatus='verified_adult';conv.fan.consent='withdrawn';assert.ok(decide(creator,conv,[],[],Date.now()).handoff);
  conv.fan.consent='granted';conv.state.purchases=1;assert.equal(decide({...creator,config:{...creator.config,chatStyle:'new_subs'}},conv,[],[],Date.now()).stage,'handoff');
});
test('adult content setting is retained; output financial/link/repetition rules stay separate',()=>{
  assert.equal(creator.config.contentMode,'adult');assert.equal(validateReply('I appreciate hearing that.',[]),undefined);
  assert.ok(validateReply('It costs $12.',[]));assert.ok(validateReply('https://example.com',[]));
  assert.equal(validateReply('Feel free to tell me about your hike.',[]),undefined);assert.ok(validateReply('I will send the photo set for free.',[]));
  assert.ok(validateReply('Hello.',[{id:'x',conversationId:'y',role:'ai',content:'hello.',at:1,status:'local_accepted'}]));
});
test('unauthenticated requests, cross-origin requests, rebinding hosts and missing CSRF fail',async()=>{
  const f=await fixture();try{
    assert.equal((await f.app.inject({method:'GET',url:'/api/creators',headers:{host:'127.0.0.1'}})).statusCode,401);
    assert.equal((await f.app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'attacker.test'},payload:{password:randomUUID()}})).statusCode,403);
    assert.equal((await f.app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1',origin:'https://example.com'},payload:{password:'test'}})).statusCode,403);
    assert.equal((await f.app.inject({method:'POST',url:'/api/control',headers:{host:'127.0.0.1',cookie:f.cookie},payload:{stopped:true}})).statusCode,403);
  }finally{await f.close();}
});
test('duplicate incoming events increment the funnel once and reuse the stored message',async()=>{
  const f=await fixture();try{const body={content:'I enjoy hiking.',eventId:'same',engagement:'warm'};const a=await f.request('POST',`/api/conversations/${f.conv.id}/messages`,body),b=await f.request('POST',`/api/conversations/${f.conv.id}/messages`,body);assert.equal(a.statusCode,200);assert.equal(b.json().duplicate,true);assert.equal(f.engine.conversation(f.conv.id).state.turns,1);assert.equal(f.engine.messages(f.conv.id).length,1);}finally{await f.close();}
});
test('approval is queued, local acceptance advances once, unlock is idempotent',async()=>{
  const f=await fixture();try{
    const job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);f.engine.approve(job.id);assert.equal(f.engine.messages(f.conv.id).length,0);await f.engine.tick();assert.equal(f.engine.messages(f.conv.id)[0].status,'local_accepted');
    const conv=f.engine.conversation(f.conv.id);conv.state.turns=6;conv.revision++;f.store.put('conversation',conv.id,conv,creator.id);
    const paid=f.engine.queue(conv.id,'replay');await f.engine.generate(paid);f.engine.approve(paid.id);await f.engine.tick();const offer=f.engine.messages(conv.id).find(m=>m.offer?.price===12)!;assert.ok(offer);
    const a=await f.request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:offer.id}),b=await f.request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:offer.id});assert.equal(a.statusCode,200);assert.equal(b.json().duplicate,true);assert.equal(f.engine.conversation(conv.id).state.purchases,1);assert.equal(f.engine.conversation(conv.id).state.pendingOfferId,undefined);
  }finally{await f.close();}
});
test('human reply cancels an approved queue and scheduled follow-up immediately',async()=>{
  const f=await fixture();try{const job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);f.engine.approve(job.id);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'I will handle this conversation.',role:'human',eventId:'human'});await f.engine.tick();assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');assert.equal(f.engine.conversation(f.conv.id).takeover,true);}finally{await f.close();}
});
test('saving original settings invalidates drafts and keeps all config fields',async()=>{
  const f=await fixture();try{const job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);const response=await f.request('PUT',`/api/creators/${creator.id}/config`,{systemPrompt:'Friendly and concise.',rates:{customVideoPerMin:15},fetishes:['Cosplay'],contentMode:'adult',locationMode:'hide'});assert.equal(response.statusCode,200);assert.equal(f.engine.creator(creator.id).config.contentMode,'adult');assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');assert.throws(()=>f.engine.approve(job.id));}finally{await f.close();}
});
test('memory provenance is scoped to the conversation; secret never appears in provider response',async()=>{
  const f=await fixture();try{const incoming=await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'My favorite hobby is hiking.',eventId:'hobby'});const mid=incoming.json().message.id;const memory=await f.request('POST',`/api/conversations/${f.conv.id}/memory`,{key:'hobby',value:'hiking',sourceMessageIds:[mid]});assert.equal(memory.statusCode,200);const foreign=await f.request('POST',`/api/conversations/${f.conv.id}/memory`,{key:'bad',value:'other fan',sourceMessageIds:['foreign']});assert.equal(foreign.statusCode,400);const ctx=f.engine.context(f.engine.conversation(f.conv.id),f.engine.creator(creator.id),f.engine.decision(f.conv.id));assert.ok(ctx.system.includes('hiking'));
    await f.request('PUT','/api/provider',{key:'test-key-not-real',enabled:false,dailyLimit:1,totalLimit:5});const connection=await f.request('GET','/api/provider');assert.equal(connection.json().hasKey,true);assert.equal(JSON.stringify(connection.json()).includes('test-key-not-real'),false);
  }finally{await f.close();}
});
test('all follow-ups run in sequence and inbound message cancels later follow-ups',async()=>{
  const f=await fixture();try{const job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);f.engine.approve(job.id);await f.engine.tick();let followup=f.store.all<Job>('job').find(j=>j.kind==='followup')!;assert.ok(followup);f.store.put('meta','clockOffset',61000);await f.engine.tick();followup=f.store.get<Job>('job',followup.id)!;assert.equal(followup.status,'ready');f.engine.approve(followup.id);await f.engine.tick();const later=f.store.all<Job>('job').find(j=>j.kind==='followup'&&j.status==='scheduled');assert.ok(later);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'I am here.',eventId:'return'});assert.equal(f.store.get<Job>('job',later!.id)?.status,'cancelled');}finally{await f.close();}
});
test('restart interrupts generation; global stop prevents resuming stale jobs',async()=>{
  const f=await fixture();try{const job=f.engine.queue(f.conv.id,'replay');f.engine.recover();assert.equal(f.store.get<Job>('job',job.id)?.status,'interrupted');await f.request('POST','/api/control',{stopped:true});assert.throws(()=>f.engine.queue(f.conv.id,'replay'));await f.request('POST','/api/control',{stopped:false});assert.equal(f.store.get<Job>('job',job.id)?.status,'interrupted');}finally{await f.close();}
});
test('model transport is server-side, records usage, and respects a zero spend cap',async()=>{
  let calls=0;const transport=(async(_url:any,options:any)=>{calls++;assert.ok(options.headers.Authorization.startsWith('Bearer '));const body=JSON.parse(options.body);assert.equal(body.model,DEFAULT_WRITER.model);assert.equal(body.provider.data_collection,'deny');assert.equal(body.provider.require_parameters,true);assert.equal(body.response_format.type,'json_schema');assert.equal(body.response_format.json_schema.strict,true);assert.equal(body.max_tokens,512);return Response.json({choices:[{message:{content:JSON.stringify({reply:'I am glad to hear that.',memorySuggestions:[]})}}],usage:{prompt_tokens:300,completion_tokens:30,cost:0.0003}});}) as typeof fetch;
  const f=await fixture(transport);try{f.store.put('scripts',creator.id,[],creator.id);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'How are you today?',eventId:'hello'});await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:0,totalLimit:0});assert.throws(()=>f.engine.queue(f.conv.id,'model'));assert.equal(calls,0);await f.request('PUT','/api/provider',{enabled:true,dailyLimit:1,totalLimit:5});const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;assert.equal(saved.status,'ready');assert.equal(saved.cost,0.0003);assert.equal(saved.inputTokens,300);assert.equal(calls,1);}finally{await f.close();}
});

test('automatic model engagement advances warmth once and money remains an engine decision',async()=>{
  const transport=(async()=>Response.json({choices:[{message:{content:JSON.stringify({reply:'I appreciate hearing that.',engagement:'warm',memorySuggestions:[]})}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}})) as typeof fetch;
  const f=await fixture(transport);try{
    const conv=f.engine.conversation(f.conv.id);conv.state={...conv.state,turns:6,hot:2,firstOfferSent:true,progress:{[script.id]:{index:1,lastSentAt:0,pendingPaid:false}}};f.store.put('conversation',conv.id,conv,creator.id);
    await f.request('POST',`/api/conversations/${conv.id}/messages`,{content:'Yes, I am interested.',eventId:'auto',engagement:'auto'});
    await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:1,totalLimit:5});
    const job=f.engine.queue(conv.id,'model');assert.equal(job.decision.offer,undefined);await f.engine.generate(job);
    const result=f.store.get<Job>('job',job.id)!;assert.equal(result.status,'ready');assert.equal(result.decision.offer?.price,12);assert.equal(f.engine.conversation(conv.id).state.hot,3);assert.equal(f.engine.messages(conv.id).at(-1)?.signalSource,'model');
  }finally{await f.close();}
});

test('takeover during inference cancels even if upstream ignores the abort signal',async()=>{
  let resolveResponse!:(r:Response)=>void;
  const transport=(()=>new Promise<Response>(resolve=>{resolveResponse=resolve;})) as typeof fetch;
  const f=await fixture(transport);try{
    f.store.put('scripts',creator.id,[],creator.id);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello.',eventId:'inference'});await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:1,totalLimit:5});
    const job=f.engine.queue(f.conv.id,'model'),generating=f.engine.generate(job);await new Promise(resolve=>setImmediate(resolve));
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'I am taking over.',role:'human',eventId:'takeover'});
    resolveResponse(Response.json({choices:[{message:{content:JSON.stringify({reply:'Thanks for saying hello.',engagement:'neutral',memorySuggestions:[]})}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}}));await generating;
    assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');await f.engine.tick();assert.equal(f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length,0);
  }finally{await f.close();}
});

test('malformed structured response records usage and does not expose private output in audit',async()=>{
  const privateText='Private fixture body must not be in audit';
  const transport=(async()=>Response.json({choices:[{message:{content:privateText}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}})) as typeof fetch;
  const f=await fixture(transport);try{
    f.store.put('scripts',creator.id,[],creator.id);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello.',eventId:'format'});await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:1,totalLimit:5});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);assert.equal(f.store.get<Job>('job',job.id)?.status,'failed');assert.equal(f.store.get<Job>('job',job.id)?.cost,0.0001);assert.equal(JSON.stringify(f.store.all('audit')).includes(privateText),false);
  }finally{await f.close();}
});

test('catalog approval is authoritative over older script attachments',()=>{
  const conv=conversation();conv.state.turns=6;conv.state.progress[script.id]={index:1,lastSentAt:0,pendingPaid:false};
  const catalog=[{id:'a2',approved:false}];assert.equal(decide(creator,conv,[script],catalog,Date.now()).offer,undefined);
  const typed=[{id:'a2',approved:true,offerType:'nude'}];assert.equal(decide({...creator,config:{...creator.config,restrictions:{nude:false}}},conv,[script],typed,Date.now()).offer,undefined);
});

test('underage claim and explicit consent withdrawal stay blocked after pause is cleared',async()=>{
  const f=await fixture();try{await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'I am 17.',eventId:'age'});assert.equal(f.engine.conversation(f.conv.id).fan.ageStatus,'underage');await f.request('PATCH',`/api/conversations/${f.conv.id}`,{paused:false,takeover:false});assert.throws(()=>f.engine.queue(f.conv.id,'replay'));}finally{await f.close();}
  const g=await fixture();try{await g.request('POST',`/api/conversations/${g.conv.id}/messages`,{content:'Stop messaging me.',eventId:'withdraw'});assert.equal(g.engine.conversation(g.conv.id).fan.consent,'withdrawn');await g.request('PATCH',`/api/conversations/${g.conv.id}`,{paused:false,takeover:false});assert.throws(()=>g.engine.queue(g.conv.id,'replay'));}finally{await g.close();}
});

test('transient provider failures retry within limits',async()=>{
  let calls=0;const transport=(async()=>{calls++;return calls===1?new Response('',{status:503,headers:{'Retry-After':'0'}}):Response.json({choices:[{message:{content:JSON.stringify({reply:'Thanks for stopping by.',engagement:'neutral',memorySuggestions:[]})}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}});}) as typeof fetch;
  const f=await fixture(transport);try{f.store.put('scripts',creator.id,[],creator.id);await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hello.',eventId:'retry'});await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:1,totalLimit:5});const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);assert.equal(calls,2);assert.equal(f.store.get<Job>('job',job.id)?.status,'ready');assert.equal(f.store.get<Job>('job',job.id)?.attempts,2);}finally{await f.close();}
});

test('the screenshot pacing maps to rapport, tease, offer, heated, quiet and backoff states',()=>{
  const owner={...creator,config:{...creator.config,pacing:{rapportTurns:4,firstPpvFloor:8,hotTurns:3,coldThreshold:5}}};
  const c=conversation();c.state.progress[script.id]={index:1,lastSentAt:0,pendingPaid:false};
  const action=()=>decide(owner,c,[script],[],Date.now());
  c.state.turns=3;assert.equal(action().stage,'rapport');assert.equal(action().funnel?.remaining.teaseTurns,1);
  // Rapport lasts until he warms up or she opens the flirt (owner 2026-10-12), not by turn count.
  c.state.turns=4;assert.equal(action().stage,'rapport');c.state.sessionHeat=1;assert.equal(action().stage,'tease');assert.equal(action().funnel?.remaining.firstOfferMessages,4);
  c.state.turns=7;assert.equal(action().offer,undefined);
  c.state.turns=8;assert.equal(action().stage,'offer');assert.equal(action().funnel?.position?.step,2);
  c.state.firstOfferSent=true;c.state.pendingOfferId='pending';c.state.hot=3;c.state.lastEngagement='warm';
  assert.equal(action().stage,'awaiting_unlock');assert.equal(action().offer,undefined);assert.equal(action().funnel?.nextAction,'wait_for_unlock');
  c.state.cold=1;c.state.lastEngagement='cold';assert.equal(action().stage,'quiet');assert.equal(action().funnel?.phase,'selling');assert.equal(action().offer,undefined);
  c.state.cold=5;assert.equal(action().stage,'backoff');
  delete c.state.pendingOfferId;c.state.cold=0;c.state.hot=2;c.state.lastEngagement='warm';
  assert.equal(action().stage,'heated');assert.equal(action().funnel?.remaining.heatedTurns,1);
  c.state.hot=3;assert.equal(action().stage,'offer');
});

test('unclassified engagement cannot authorize a paid offer and chat ladder steps keep the selling phase',()=>{
  const c=conversation();c.state.turns=8;c.state.lastEngagement='unknown';c.state.progress[script.id]={index:1,lastSentAt:0,pendingPaid:false};
  assert.equal(decide(creator,c,[script],[],Date.now()).offer,undefined);
  c.state.lastEngagement='warm';c.state.firstOfferSent=true;c.state.hot=3;
  const cfg={...creator,config:{...creator.config,vaultAutoSelect:true,funnelSteps:[{kind:'chat' as const},{kind:'ppv' as const,priceUsd:18}]}};
  const action=decide(cfg,c,[],[{id:'fresh',approved:true}],Date.now());
  assert.equal(action.stage,'chat');assert.equal(action.funnel?.phase,'selling');assert.equal(action.offer,undefined);
});

test('auto classification still runs for a fixed step, preserves wording and applies the signal once',async()=>{
  let calls=0;const transport=(async()=>{calls++;return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify({reply:'Different generated greeting.',engagement:'warm',memorySuggestions:[]})}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}});}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'Hi, I enjoy hiking.',eventId:'fixed-auto',engagement:'auto'});
    await f.request('PUT','/api/provider',{key:'test-only',enabled:true,dailyLimit:1,totalLimit:5});
    const job=f.engine.queue(f.conv.id,'model');assert.equal(job.source,'model');await f.engine.generate(job);
    const result=f.store.get<Job>('job',job.id)!;assert.equal(result.status,'ready');assert.equal(result.content,'Welcome in, Casey.');assert.equal(result.replySource,'fixed');assert.equal(f.engine.conversation(f.conv.id).state.hot,1);assert.equal(f.engine.messages(f.conv.id)[0].resolvedEngagement,'warm');
    const same=f.engine.queue(f.conv.id,'model');assert.equal(same.id,job.id);assert.equal(calls,1);
  }finally{await f.close();}
});

test('persona, page strategy, pressure, service settings and prospect state enter context without changing price',async()=>{
  const f=await fixture();try{
    const cfg={...creator,config:{...creator.config,creatorName:'River',bio:'An approved fictional hiking creator.',systemPrompt:'Use short friendly sentences.',personaTone:'calm',voiceExamples:['Hey there, friend.'],engineMode:'bigpage' as const,pageRole:'free' as const,vipPage:{handle:'river-vip',subPriceUsd:20},aggroMult:2.5,nudity:'non_nude' as const,restrictions:{videocalls:false},rates:{videocallPerMin:15},fetishes:['Cosplay'],locationMode:'hide' as const,location:'Hidden city'}};
    const c=f.engine.conversation(f.conv.id);c.state.turns=6;c.state.progress[script.id]={index:1,lastSentAt:0,pendingPaid:false};
    const decision=decide(cfg,c,[script],[],Date.now()),context=f.engine.context(c,cfg,decision);
    assert.equal(decision.offer?.price,12);
    for(const text of ['River','approved fictional hiking','short friendly sentences','calm','Hey there, friend.','large audience','multiplier 2.5','river-vip','"videocalls":false','"videocallPerMin":15','"nudity":"non_nude"','"fetishes":["Cosplay"]','Authoritative prospect state:','"phase":"selling"','"step":2'])assert.ok(context.system.includes(text),text);
    assert.equal(context.system.includes('Hidden city'),false);
  }finally{await f.close();}
});

test('content switches: nude media only when on and never in non-nude mode; calls and customs are never auto-sold, even when on',()=>{
  const c=conversation();c.state.turns=6;
  const nude=[{id:'typed',approved:true,offerType:'nude'}];
  const off={...creator,config:{...creator.config,vaultAutoSelect:true,restrictions:{nude:false}}};
  assert.equal(decide(off,c,[],nude,Date.now()).offer,undefined);
  assert.ok(decide({...off,config:{...off.config,restrictions:{nude:true}}},c,[],nude,Date.now()).offer);
  for(const offerType of ['videocalls','phonecalls','customVideos','customPhotos']){
    const media=[{id:'typed',approved:true,offerType}];
    for(const on of [false,true])assert.equal(decide({...creator,config:{...creator.config,vaultAutoSelect:true,restrictions:{[offerType]:on}}},c,[],media,Date.now()).offer,undefined,offerType);
  }
  const nonNude={...creator,config:{...creator.config,vaultAutoSelect:true,nudity:'non_nude' as const,restrictions:{nude:true}}};
  assert.equal(decide(nonNude,c,[],nude,Date.now()).offer,undefined);
});
test('nudges inherit mass setting, explicit off stops them, and nickname fallback stays consistent',async()=>{
  for(const nudgeEnabled of [undefined,false]){
    const f=await fixture();try{
      const c=f.engine.creator(creator.id);c.config={...c.config,massEnabled:true,nudgeEnabled};f.store.put('creator',c.id,c,c.id);
      const conv=f.engine.conversation(f.conv.id);conv.fan.name='';f.store.put('conversation',conv.id,conv,c.id);f.store.put('meta','preferences',{defaultNickname:'friend'});
      const job=f.engine.queue(conv.id,'replay');await f.engine.generate(job);assert.equal(f.store.get<Job>('job',job.id)?.content,'Welcome in, friend.');f.engine.approve(job.id);await f.engine.tick();
      assert.equal(f.store.all<Job>('job').some(j=>j.status==='scheduled'),nudgeEnabled===undefined);
    }finally{await f.close();}
  }
});

/** She answered (a turn is his messages until she replies, owner 2026-10-12). */
const herReply=(f:any)=>{const c=f.engine.conversation(f.conv.id);c.state.replied=true;f.store.put('conversation',c.id,c,c.creatorId);};
test('API stage labels stay current after inbound events and global stop without waiting for a send',async()=>{
  const f=await fixture();try{
    for(let i=0;i<4;i++){await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'An ordinary test message.',eventId:`turn-${i}`,engagement:'warm'});if(i<3)await herReply(f);}
    const detail=(await f.request('GET',`/api/conversations/${f.conv.id}`)).json();assert.equal(detail.conversation.state.stage,'tease');assert.equal(detail.decision.funnel.phase,'tease');
    await f.request('POST','/api/control',{stopped:true});const paused=(await f.request('GET',`/api/conversations/${f.conv.id}`)).json();assert.equal(paused.decision.funnel.nextAction,'paused');assert.equal(paused.conversation.state.stage,'paused');
  }finally{await f.close();}
});

test('changing nickname or disabling the provider invalidates existing AI work',async()=>{
  const f=await fixture();try{
    let job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);
    await f.request('PUT','/api/preferences',{defaultNickname:'friend'});assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');
    job=f.engine.queue(f.conv.id,'replay');await f.engine.generate(job);
    await f.request('PUT','/api/provider',{enabled:false,dailyLimit:1,totalLimit:5});assert.equal(f.store.get<Job>('job',job.id)?.status,'cancelled');
  }finally{await f.close();}
});

test('replay can traverse separate catalog ladder steps without repeating a prior caption',async()=>{
  const f=await fixture();try{
    f.store.put('scripts',creator.id,[],creator.id);const owner=f.engine.creator(creator.id);owner.config={...owner.config,vaultAutoSelect:true,nudgeEnabled:false,funnelSteps:[{kind:'ppv',priceUsd:12},{kind:'ppv',priceUsd:18}]};f.store.put('creator',owner.id,owner,owner.id);
    f.store.put('catalog',owner.id,[{id:'first-photo',approved:true},{id:'second-photo',approved:true}],owner.id);
    for(let i=0;i<6;i++){await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'An ordinary interested test message.',eventId:`start-${i}`,engagement:'warm'});if(i<5)herReply(f);}
    const first=f.engine.queue(f.conv.id,'replay');await f.engine.generate(first);f.engine.approve(first.id);await f.engine.tick();const msg=f.engine.messages(f.conv.id).find(m=>m.jobId===first.id)!;
    await f.request('POST',`/api/conversations/${f.conv.id}/purchase`,{messageId:msg.id});
    for(let i=0;i<3;i++){await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'I am interested in the next approved photo set.',eventId:`later-${i}`,engagement:'warm'});if(i<2)herReply(f);}
    const second=f.engine.queue(f.conv.id,'replay');await f.engine.generate(second);const saved=f.store.get<Job>('job',second.id)!;assert.equal(saved.status,'ready');assert.equal(saved.decision.offer?.price,18);assert.notEqual(saved.content,first.content);assert.equal(saved.decision.funnel?.position?.step,2);
  }finally{await f.close();}
});
