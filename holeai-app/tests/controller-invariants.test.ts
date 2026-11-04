// Acceptance tests for the controller invariants from the Opus audit (OPUS-002/004/005/006/012/014).
// Offline only: in-memory SQLite, the replay fixture evaluator, fictional non-explicit text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {matchRequestedMedia} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type BrainOutput,type Conversation,type Creator,type Job,type Media,type Message,type Script} from '../shared/types.ts';

const owner:Creator={id:'invariant-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:4,firstPpvFloor:8,hotTurns:3,coldThreshold:5}}};
const catalog:Media[]=[
  {id:'beach',name:'Beach collection',type:'photo',tags:['beach','travel'],approved:true,description:'Outdoor photographs by the shore.'},
  {id:'studio',name:'Studio clip',type:'video',tags:['studio','blue'],approved:true,description:'A short studio clip.'},
  {id:'welcome-photo',name:'Welcome photo',type:'photo',tags:['opener'],approved:true,description:'A friendly portrait.'}
];
const rules={timeWindow:{enabled:false,presets:[] as string[]},customDelays:{enabled:false,seconds:0},fanLists:[] as string[]};
const fan=()=>({name:'Casey',nickname:'',lists:[] as string[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true});
const welcomeScript=(followUps:string[]=[]):Script=>({id:'welcome-script',accountId:owner.id,name:'Welcome sequence',description:'',active:true,aiMode:true,manualMode:true,templates:[
  {id:'welcome',name:'Welcome',aiMode:false,message:'Welcome in, {name}.',price:0,media:[catalog[2]],followUps,creatorTags:[]},
  {id:'beach-step',name:'Beach set',aiMode:false,message:'This one is for you.',price:25,media:[catalog[0]],followUps:[],creatorTags:[]}],rules});

async function fixture(opts:{creator?:Creator;scripts?:Script[];catalog?:Media[]}={}){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const creator=structuredClone(opts.creator??owner);
  store.put('creator',creator.id,creator,creator.id);store.put('scripts',creator.id,structuredClone(opts.scripts??[]),creator.id);store.put('catalog',creator.id,structuredClone(opts.catalog??catalog),creator.id);
  const conv:Conversation={id:randomUUID(),creatorId:creator.id,fan:fan(),state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,creator.id);
  const inbound=async(content:string,extra:any={pipeline:'two_layer'})=>(await request('POST',`/api/conversations/${conv.id}/messages`,{content,eventId:randomUUID(),...extra})).json().message as Message;
  const turn=async(content:string)=>{await inbound(content);const job=engine.queue(conv.id,'replay',undefined,undefined,'two_layer');await engine.generate(job);return store.get<Job>('job',job.id)!;};
  const send=async(job:Job)=>{engine.approve(job.id);await engine.tick();return engine.messages(conv.id).find(m=>m.jobId===job.id)!;};
  return {store,engine,request,conv,inbound,turn,send,close:async()=>{await app.close();store.close();}};
}

test('OPUS-002: a sales detour skips the displaced free opener and never attaches media while an offer is pending',async()=>{
  const f=await fixture({scripts:[welcomeScript()]});try{
    const first=await f.turn('I want to buy the studio video.');
    assert.equal(first.decision.offer?.origin,'requested_content');assert.equal(first.decision.offer?.media[0].id,'studio');
    await f.send(first);
    const state=f.engine.conversation(f.conv.id).state;
    assert.ok(state.pendingOfferId);assert.equal(state.progress['welcome-script']?.index,1,'opener recorded as skipped');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='script_opener_skipped'));
    const second=await f.turn('Thanks!');
    assert.equal(second.status,'ready',second.error??'');
    assert.equal(second.decision.stage,'awaiting_unlock');
    assert.notEqual(second.decision.template?.id,'welcome');
    assert.notEqual(second.content,'Welcome in, Casey.');
    assert.equal(second.decision.offer,undefined,'no attachment while the paid offer is pending');
  }finally{await f.close();}
});

test('OPUS-002: a script that was not eligible at detour time keeps its opener',async()=>{
  const listed={...welcomeScript(),rules:{...rules,fanLists:['whales']}};
  const f=await fixture({scripts:[listed]});try{
    const first=await f.turn('I want to buy the studio video.');await f.send(first);
    assert.equal(f.engine.conversation(f.conv.id).state.progress['welcome-script'],undefined);
  }finally{await f.close();}
});

test('OPUS-004: catalog paths respect Script Center fan lists',async()=>{
  const whales:Script={id:'whales-only',accountId:owner.id,name:'Weekend whale run',description:'',active:true,aiMode:true,manualMode:false,templates:[{id:'w1',name:'Exclusive',aiMode:true,message:'',price:100,media:[{id:'vip-beach',name:'Exclusive beach set',type:'photo'}],followUps:[],creatorTags:[]}],rules:{...rules,fanLists:['whales']}};
  const f=await fixture({catalog:[]});try{
    assert.equal((await f.request('PUT',`/api/creators/${owner.id}/scripts`,[whales])).statusCode,200);
    const outsider=await f.turn('I want to buy the exclusive beach set.');
    assert.equal(outsider.decision.offer,undefined,'non-member never receives list-restricted media');
  }finally{await f.close();}
  const g=await fixture({catalog:[]});try{
    assert.equal((await g.request('PUT',`/api/creators/${owner.id}/scripts`,[whales])).statusCode,200);
    const c=g.engine.conversation(g.conv.id);c.fan.lists=['whales'];g.store.put('conversation',c.id,c,owner.id);
    const member=await g.turn('I want to buy the exclusive beach set.');
    assert.equal(member.decision.offer?.media[0].id,'vip-beach');
  }finally{await g.close();}
});

test('OPUS-005: a specific request never gets an unrelated catalog item from the ladder',async()=>{
  const f=await fixture();try{
    for(let i=0;i<8;i++)await f.inbound('I spent today kayaking at the lake.');
    const job=await f.turn('Do you have any travel videos?');
    assert.equal(job.status,'ready',job.error??'');
    assert.notEqual(job.decision.offer?.media[0]?.id,'beach','no photo-set substitution for a travel video request');
  }finally{await f.close();}
});

test('OPUS-006: negated themes and generic words do not select media',()=>{
  const conv:Conversation={id:'c',creatorId:owner.id,fan:fan(),state:{...INITIAL_STATE(),signalMode:'two_layer'},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  const ask=(text:string)=>{conv.state.brain=replayBrain([{id:'m',conversationId:'c',role:'fan',content:text,at:1,status:'received'}]);conv.state.brainMessageId='m';return matchRequestedMedia(catalog,owner.config,conv,[],Date.now(),text)?.id;};
  assert.equal(ask('I want to buy a set that is not from the beach.'),undefined);
  assert.equal(ask('I want to buy the beach photos please.'),'beach');
  const items:Media[]=[{id:'old',name:'Beach photo set',type:'photo',approved:true},{id:'new',name:'October collection',description:'Newest release',type:'photo',approved:true}];
  conv.state.brain={...(conv.state.brain as BrainOutput),requestedContent:{terms:['latest photo set'],mediaType:'any'}};
  assert.equal(matchRequestedMedia(items,owner.config,conv,[],Date.now(),'I want your latest photo set.'),undefined,'generic tokens alone never match');
});

test('OPUS-012: operator text never rewrites the fan record; fan text still does',async()=>{
  const f=await fixture();try{
    await f.inbound('Hello.');
    await f.inbound("Don't message me after midnight, I am 5 minutes from the studio.",{role:'human'});
    let c=f.engine.conversation(f.conv.id);
    assert.equal(c.fan.consent,'granted');assert.equal(c.fan.ageStatus,'verified_adult');assert.equal(c.takeover,true);
    await f.inbound('Please stop messaging me.');
    c=f.engine.conversation(f.conv.id);assert.equal(c.fan.consent,'withdrawn');
  }finally{await f.close();}
});

test('OPUS-014: follow-ups use the saved default nickname',async()=>{
  const f=await fixture({scripts:[welcomeScript(['Still there, {name}?'])],creator:{...owner,config:{...owner.config,nudgeEnabled:true,followupDelaySeconds:60}}});try{
    const c=f.engine.conversation(f.conv.id);c.fan.name='';f.store.put('conversation',c.id,c,owner.id);f.store.put('meta','preferences',{defaultNickname:'friend'});
    await f.inbound('Hello.',{pipeline:'legacy',engagement:'neutral'});
    const job=f.engine.queue(c.id,'replay',undefined,undefined,'legacy');await f.engine.generate(job);
    assert.equal(f.store.get<Job>('job',job.id)!.content,'Welcome in, friend.');
    await f.send(f.store.get<Job>('job',job.id)!);
    assert.equal(f.store.all<Job>('job').find(j=>j.kind==='followup')?.content,'Still there, friend?');
  }finally{await f.close();}
});
