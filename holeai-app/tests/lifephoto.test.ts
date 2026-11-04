// Photos from her life (Vault → Life photo): shared free when one fits her day, at most once a session, never sold.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {dayKey,herClock,withLifePhoto} from '../server/life.ts';
import {planSends} from '../server/stacked/outbox.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message} from '../shared/types.ts';

const lunch:Media={id:'lunch',name:'IMG_2201',type:'photo',life:true,approved:true,description:'a bowl of pasta on a kitchen table'};
const sale:Media={id:'set',name:'Garden set',type:'photo',approved:true,heat:1,description:'Portraits in a garden'};
const owner:Creator={id:'lp',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',humanChatters:false,vaultAutoSelect:true,pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:2,coldThreshold:5}}};
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});

test('a life photo is never sold: not by the ladder, even when it is the only approved item',()=>{
  const conv:Conversation={id:'c',creatorId:'lp',fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',turns:8,heatedSinceResolve:4,sessionHeat:2}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  conv.state.brain=replayBrain([msg('ur so hot babe')]);conv.state.brainMessageId='m';conv.state.lastEngagement='warm';
  const only=decide(owner,conv,[],[lunch],Date.now(),undefined,'ur so hot babe');
  assert.ok(!only.offer?.media.some(m=>m.id==='lunch'),'never in a paid offer');
  const both=decide(owner,conv,[],[lunch,sale],Date.now(),undefined,'ur so hot babe');
  assert.equal(both.offer?.media[0].id,'set');
});

test('shared when it fits her day: once a session, never with a PPV waiting, never when it is heated, never twice',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[lunch,sale],owner.id);
    const date=herClock(owner.config,engine.now()).date;
    store.put('life_day',dayKey(owner.id,date),{date,mood:'chill',schedule:[{from:0,to:24,doing:'cooking dinner',busy:false}],moments:[{id:'m1',text:'made pasta at midnight'}],beats:[],source:'owner'},owner.id);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',turns:3,sessionId:'s1'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
    conv.state.brain=replayBrain([msg('what did u eat today')]);conv.state.brainMessageId='m';store.put('message','m',{...msg('what did u eat today'),conversationId:conv.id},owner.id);
    const chat={stage:'rapport',beat:'warm_up' as const,reasons:[]};
    const d=withLifePhoto(engine,conv,chat);
    assert.equal(d.offer?.origin,'life');assert.equal(d.offer?.price,0);assert.deepEqual(d.offer?.media.map(m=>m.id),['lunch']);
    assert.equal(withLifePhoto(engine,{...conv,state:{...conv.state,lifePhotoSession:'s1'}},chat).offer,undefined,'once a session');
    assert.equal(withLifePhoto(engine,{...conv,state:{...conv.state,pendingOfferId:'x'}},chat).offer,undefined,'a PPV is waiting');
    assert.equal(withLifePhoto(engine,{...conv,state:{...conv.state,brain:{...conv.state.brain!,heat:2}}},chat).offer,undefined,'heated');
    assert.equal(withLifePhoto(engine,{...conv,state:{...conv.state,seenMediaIds:['lunch']}},chat).offer,undefined,'he has seen it');
    assert.equal(withLifePhoto(engine,conv,{...chat,beat:'drop'}).offer,undefined,'not on a selling beat');
    // Nothing in her day matches: no photo.
    store.put('life_day',dayKey(owner.id,date),{date,mood:'chill',schedule:[{from:0,to:24,doing:'studying',busy:false}],moments:[{id:'m2',text:'rainy all day'}],beats:[],source:'owner'},owner.id);
    assert.equal(withLifePhoto(engine,conv,chat).offer,undefined);
  }finally{await app.close();store.close();}
});

test('on Stacked it goes as free media after her words',()=>{
  const plan=planSends({jobId:'j1',channelUrl:'c1',bubbles:['just made this lol'],freeMedia:['lunch']});
  assert.deepEqual(plan.map(p=>p.operation),['sendText','sendMedia']);
});

test('a Playground placeholder chat has placeholder life photos to try; they are never sold',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const date=herClock(owner.config,engine.now()).date;
    store.put('life_day',dayKey(owner.id,date),{date,mood:'chill',schedule:[{from:0,to:24,doing:'studying with textbooks',busy:false}],moments:[{id:'m1',text:'made pasta for dinner'}],beats:[],source:'owner'},owner.id);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',turns:3,sessionId:'s1'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1,playground:{placeholders:true}};
    conv.state.brain=replayBrain([msg('what did u eat')]);conv.state.brainMessageId='m';store.put('message','m',{...msg('what did u eat'),conversationId:conv.id},owner.id);
    const life=engine.catalogFor(conv).filter(m=>m.life);assert.ok(life.length>=6);
    const d=withLifePhoto(engine,conv,{stage:'rapport',beat:'warm_up',reasons:[]});
    assert.equal(d.offer?.origin,'life');assert.ok(['ph-life-pasta','ph-life-study'].includes(d.offer!.media[0].id),d.offer!.media[0].id);
    const sale=decide(owner,{...conv,state:normalizeState({...conv.state,turns:8,heatedSinceResolve:4,sessionHeat:2,lastEngagement:'warm'})},[],engine.catalogFor(conv),Date.now(),undefined,'ur so hot');
    assert.ok(!sale.offer?.media.some(m=>m.life),'never sold');
  }finally{await app.close();store.close();}
});

test('no life photo when he is tired, down or stressed: care comes first',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[lunch],owner.id);
    const date=herClock(owner.config,engine.now()).date;
    store.put('life_day',dayKey(owner.id,date),{date,mood:'chill',schedule:[{from:0,to:24,doing:'cooking',busy:false}],moments:[{id:'m1',text:'made pasta at midnight'}],beats:[],source:'owner'},owner.id);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',turns:3,sessionId:'s1'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
    conv.state.brain={...replayBrain([msg('long day at work, so tired')]),mood:'tired'};conv.state.brainMessageId='m';
    assert.equal(withLifePhoto(engine,conv,{stage:'rapport',beat:'warm_up',reasons:[]}).offer,undefined);
  }finally{await app.close();store.close();}
});

test('never on a hello or early: only from his third turn, when he asks about her day (owner QA 2026-10-12)',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[lunch],owner.id);
    const date=herClock(owner.config,engine.now()).date;
    store.put('life_day',dayKey(owner.id,date),{date,mood:'chill',schedule:[{from:0,to:24,doing:'cooking dinner',busy:false}],moments:[{id:'m1',text:'made pasta at midnight'}],beats:[],source:'owner'},owner.id);
    const at=(turns:number,text:string)=>{const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',turns,sessionId:'s1'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
      conv.state.brain=replayBrain([msg(text)]);conv.state.brainMessageId='m';store.put('message',`m-${conv.id}`,{...msg(text),id:`m-${conv.id}`,conversationId:conv.id},owner.id);
      return withLifePhoto(engine,conv,{stage:'rapport',beat:'warm_up',reasons:[]}).offer;};
    assert.equal(at(1,'Hey'),undefined,'a hello');
    assert.equal(at(1,'what did u eat today'),undefined,'too early');
    assert.equal(at(4,'haha ur funny'),undefined,'he did not ask about her day');
    assert.equal(at(4,'wyd rn')?.origin,'life');
  }finally{await app.close();store.close();}
});
