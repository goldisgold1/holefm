// Script Center → Free toggle (owner 2026-10-12: "make the free toggleable, so if the other steps dont have me fill the price it
// autofill base on the funnel steps"): Free on is free, a typed price is that price, Free off with no price takes her Funnel
// steps for this fan (his place on the ladder, then the next step up each time). Older $0 steps stay free.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide,pricedScripts} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,freeStep,type Conversation,type Creator,type Media,type Message,type OfferRecord,type Script,type Template} from '../shared/types.ts';

const config={...INITIAL_CONFIG,aggroMult:1.8,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant' as const,negotiation:{enabled:false},
  pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:4,coldThreshold:5},funnelSteps:[12,18,27,40,60].map(priceUsd=>({kind:'ppv' as const,priceUsd}))};
const creator={id:'price',name:'Alex',platform:'Local',revision:1,config} as Creator;
const item=(id:string,heat=1):Media=>({id,name:id,type:'photo',approved:true,heat,description:`Set ${id}.`});
const step=(id:string,price:number,extra:Partial<Template>={}):Template=>({id,name:id,aiMode:true,message:'',price,media:[item(`m-${id}`)],followUps:[],creatorTags:[],...extra});
const script=(templates:Template[]):Script=>({id:'s',accountId:'price',name:'Test ladder',description:'',active:true,aiMode:true,manualMode:false,templates,
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}});
const conv=(state:Partial<Conversation['state']>={},spentUsd=0):Conversation=>({id:'c',creatorId:'price',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,spentUsd},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:2,heatedSinceResolve:3,interestTurns:3,...state} as any),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const prices=(sc:Script,c=conv())=>pricedScripts([sc],c,config)[0].templates.map(t=>t.price);
const auto=(id:string)=>step(id,0,{free:false});

test('free on, a typed price, or no price: free, that price, or her Funnel steps climbing from his place on the ladder',()=>{
  assert.deepEqual(prices(script([step('t1',0,{free:true}),auto('t2'),auto('t3'),step('t4',50),auto('t5')])),[0,12,18,50,60],'free, $12, $18, her own $50, then the next step up');
  assert.deepEqual(prices(script([step('old',0),auto('a')])),[0,12],'an older $0 step stays free');
  assert.equal(freeStep({price:0}),true);assert.equal(freeStep({price:0,free:false}),false);assert.equal(freeStep({price:25,free:true}),false);
  assert.deepEqual(prices(script([auto('a'),auto('b'),auto('c'),auto('d'),auto('e'),auto('f')])),[12,18,27,40,60,60],'stays at her top step');
});

test('the ladder part is per fan: a big spender starts higher, and a fan never goes under what he paid last',()=>{
  const sc=script([auto('a'),auto('b')]);
  assert.deepEqual(prices(sc,conv({},400)),[40,60],'spent $400 on her page: starts at the step about a tenth of it');
  const paid:OfferRecord={id:'o',messageId:'x',source:'ladder',mediaIds:['v'],price:27,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0};
  assert.deepEqual(prices(sc,conv({offers:[paid],purchases:1})),[27,40],'he bought a $27 item: never cheaper than that');
});

test('a sent step keeps the price it went out at, so the steps after it never shift',()=>{
  const sc=script([auto('a'),auto('b'),auto('c')]);
  const sent:OfferRecord={id:'o',messageId:'x',source:'script',scriptId:'s',templateId:'a',mediaIds:['m-a'],price:12,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0};
  assert.deepEqual(prices(sc,conv({offers:[sent],purchases:1})),[12,18,27]);
});

test('the policy sells a no-price step at its Funnel steps price, and a Free step as her free opener',()=>{
  const msg=(content:string):Message=>({id:String(Math.random()),conversationId:'c',role:'fan',content,at:1,status:'received'});
  const c=conv(),t='omg show me something baby';c.state.brain=replayBrain([msg(t)]);c.state.brainMessageId='m';
  const sc=script([auto('a'),auto('b')]);
  const d=decide(creator,c,[sc],[item('m-a'),item('m-b')],Date.now(),undefined,t);
  assert.equal(d.script?.id,'s',d.reasons.slice(-4).join(' | '));assert.equal(d.offer?.price,12,'priced by her Funnel steps, never sent free');
});
