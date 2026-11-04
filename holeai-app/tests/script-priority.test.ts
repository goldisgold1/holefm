// Owner 2026-10-12 ("the whale chat are not starting with $35?"): a script aimed at one of his lists comes before a general one, so a
// whale who is also a new subscriber gets the whale run, not the new-subscriber ladder; a fan not on the list still gets the ladder.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type Script} from '../shared/types.ts';

const creator={id:'prio',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,aggroMult:1.8,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',negotiation:{enabled:false},
  pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:4,coldThreshold:5}}} as Creator;
const item=(id:string,heat=1):Media=>({id,name:id,type:'photo',approved:true,heat,description:`Set ${id}.`});
const step=(id:string,price:number,media:Media[])=>({id,name:id,aiMode:true,message:'',price,media,followUps:[],creatorTags:[]});
const script=(id:string,name:string,lists:string[],steps:ReturnType<typeof step>[]):Script=>({id,accountId:'prio',name,description:'',active:true,aiMode:true,manualMode:false,templates:steps,
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:lists}});
const ladder=script('ladder','New subscriber ladder',[],[step('l1',12,[item('a')]),step('l2',25,[item('b',2)])]);
const whale=script('whale','Weekend whale run',['whales'],[step('w1',35,[item('c',2)]),step('w2',80,[item('d',3)])]);
const msg=(content:string):Message=>({id:String(Math.random()),conversationId:'c',role:'fan',content,at:1,status:'received'});
function run(lists:string[]){
  const c:Conversation={id:'c',creatorId:'prio',fan:{name:'Sam',nickname:'',lists,timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:2,heatedSinceResolve:3,interestTurns:3} as any),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  const t='omg show me something baby';c.state.brain=replayBrain([msg(t)]);c.state.brainMessageId='m';
  return decide(creator,c,[ladder,whale],[item('a'),item('b',2),item('c',2),item('d',3)],Date.now(),undefined,t);
}

test('a whale who is also new gets his whale run first; a fan not on the list gets the ladder',()=>{
  const w=run(['whales']);assert.equal(w.script?.id,'whale',w.reasons.slice(-4).join(' | '));assert.equal(w.offer?.price,35);
  const n=run([]);assert.equal(n.script?.id,'ladder',n.reasons.slice(-4).join(' | '));assert.equal(n.offer?.price,12);
});

test('a custom ask none of her items has is a custom request, never the next script PPV (owner 2026-10-12, Chat E)',()=>{
  const ask=(on:boolean)=>{
    const cr={...creator,config:{...creator.config,restrictions:{customVideos:on}}} as Creator;
    const c:Conversation={id:'c',creatorId:'prio',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:3,heatedSinceResolve:3,interestTurns:3} as any),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
    const t='can i get a vid of u squirting';
    // What the Brain read on that turn (QA 11:29): a content request at heat 3 with two terms none of her items has.
    c.state.brain={...replayBrain([msg(t)]),intent:'content_request',heat:3,offerInterest:'ready',certainty:'clear',requestedContent:{terms:['vid','squirting'],mediaType:'video'}} as any;c.state.brainMessageId='m';
    return decide(cr,c,[ladder],[item('a'),item('b',2)],Date.now(),undefined,t);
  };
  const on=ask(true);
  if(on.reasons.some(r=>/No approved item matches the specific request/.test(r))){
    assert.equal(on.serviceRequest?.type,'customVideos',on.reasons.slice(-3).join(' | '));assert.equal(on.notify?.type,'service');assert.equal(on.offer,undefined);
    const off=ask(false);assert.equal(off.offer,undefined,'nothing goes out in its place');assert.ok(off.reasons.some(r=>/no script step goes out in its place|switched off/.test(r)));
  }else assert.fail('the replay brain did not read a specific request: '+on.reasons.slice(0,4).join(' | '));
});

test('scripts only (vault auto-select off, owner 2026-10-12 launch): an order none of her script items has is a custom request, never her next script PPV; a catalog question still follows pacing',()=>{
  const ask=(t:string,customVideos:boolean)=>{
    const cr={...creator,config:{...creator.config,vaultAutoSelect:false,restrictions:{customVideos}}} as Creator;
    const c:Conversation={id:'c',creatorId:'prio',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:3,heatedSinceResolve:3,interestTurns:3} as any),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
    c.state.brain={...replayBrain([msg(t)]),intent:'content_request',heat:3,offerInterest:'ready',certainty:'clear',requestedContent:{terms:t.split(' ').slice(-2),mediaType:'video'}} as any;c.state.brainMessageId='m';
    return decide(cr,c,[ladder],[item('a'),item('b',2)],Date.now(),undefined,t);
  };
  const on=ask('can i get a vid of u squirting',true);assert.equal(on.serviceRequest?.type,'customVideos',on.reasons.slice(-3).join(' | '));assert.equal(on.offer,undefined);
  const off=ask('can i get a vid of u squirting',false);assert.equal(off.offer,undefined,'no script step in its place');assert.ok(off.reasons.some(r=>/no script step goes out in its place/.test(r)));
  assert.equal(ask('do you have any mountain videos',false).offer?.scriptId,'ladder','a catalog question still gets her script on pacing');
});

test('her own script steps go out on pacing whatever the chat\'s heat (owner 2026-10-12: "doesnt it follow the scripts and initiate"): an explicit step for a fan who only flirts',()=>{
  const hot=script('hot','Main',[],[step('h1',20,[item('x',3)]),step('h2',40,[item('y',3)])]);
  const c:Conversation={id:'c',creatorId:'prio',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:1,heatedSinceResolve:3,interestTurns:3} as any),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  const t='ur so cute babe';c.state.brain={...replayBrain([msg(t)]),heat:1} as any;c.state.brainMessageId='m';
  const d=decide(creator,c,[hot],[item('x',3),item('y',3)],Date.now(),undefined,t);
  assert.equal(d.offer?.scriptId,'hot',d.reasons.slice(-3).join(' | '));assert.equal(d.offer?.price,20,'her first script PPV, though the chat is only flirty');
});
