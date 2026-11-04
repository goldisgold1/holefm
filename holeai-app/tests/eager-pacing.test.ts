// Owner flag 2026-10-12: the heated turns between PPVs are the base pace; an eager buyer asking for the next one gets it after 1–2
// heated turns (owner 2026-10-13: half the pacing, at least 2), while a fan who is just sexting keeps the base pace.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message} from '../shared/types.ts';

const creator=(aggroMult=1):Creator=>({id:'eager-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,aggroMult,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',
  negotiation:{enabled:false},pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:4,coldThreshold:5}}} as Creator);
const catalog:Media[]=[
  {id:'first',name:'Garden portraits',type:'photo',approved:true,heat:1,description:'Daylight portraits outdoors.'},
  {id:'next',name:'Evening set',type:'photo',approved:true,heat:2,description:'A styled evening shoot.'},
  {id:'next2',name:'Night set',type:'photo',approved:true,heat:3,description:'Late at night in bed.'},
];
const msg=(content:string):Message=>({id:String(Math.random()),conversationId:'c',role:'fan',content,at:1,status:'received'});
// He bought the first PPV and has been heated for `heated` turns since.
const after=(heated:number,text:string):[Conversation,string]=>{
  const c:Conversation={id:'c',creatorId:'eager-owner',fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:12,firstOfferSent:true,lastOfferTurn:8,ladderIndex:0,purchases:1,sessionHeat:3,heatedSinceResolve:heated,seenMediaIds:['first'],
      offers:[{id:'o1',messageId:'m1',source:'ladder',ladderIndex:0,mediaIds:['first'],price:12,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0,resolvedTurn:8}]} as any),
    revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  c.state.brain=replayBrain([msg(text)]);c.state.brainMessageId='m';return [c,text];
};
const run=(aggro:number,heated:number,text:string)=>{const [c,t]=after(heated,text);return decide(creator(aggro),c,[],catalog,Date.now(),undefined,t);};

test('an eager buyer asking for more gets the next PPV after 2 heated turns, not the base 4; just sexting keeps the base pace',()=>{
  const eager=run(1,2,'omg show me more babe let me see');
  assert.ok(eager.offer?.price,`asked for more after 2 heated turns: ${eager.reasons.slice(-2).join(' | ')}`);
  assert.ok(eager.reasons.some(r=>/eager for the next one/.test(r)));
  assert.equal(run(1,1,'omg show me more babe let me see').offer,undefined,'not after only 1 heated turn at 1.00×');
  assert.equal(run(1,2,'mmm ur so hot i want u so bad').offer,undefined,'sexting without asking keeps the base pace (4)');
  // Owner 2026-10-13 ("for realism"): even at high Aggressiveness she sexts first: half the pacing, at least 2 heated turns.
  assert.equal(run(1.5,1,'let me see more').offer,undefined,'not after 1 heated turn, even at 1.50×');
  const quick=run(1.5,2,'let me see more');assert.ok(quick.offer?.price,'after 2 heated turns at 1.50×: '+quick.reasons.slice(-3).join(' | '));
});

test('"show me more" follows her script: a due script step goes out before any vault item (owner rule 2026-10-12)',()=>{
  const script:any={id:'sc1',accountId:'eager-owner',name:'New sub ladder',description:'',active:true,aiMode:true,manualMode:false,
    templates:[{id:'t2',name:'Shower set',aiMode:true,message:'',price:25,media:[{id:'next2',name:'Night set',type:'photo',approved:true,heat:3,description:'Late at night in bed.'}],followUps:[],creatorTags:[]}],
    rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}};
  const [c,t]=after(2,'omg show me more babe let me see');
  const d=decide(creator(1),c,[script],catalog,Date.now(),undefined,t);
  assert.equal(d.script?.id,'sc1',d.reasons.slice(-3).join(' | '));assert.equal(d.offer?.price,25);
});
