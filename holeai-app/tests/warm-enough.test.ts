// Warm enough (owner QA 2026-10-12, the "Alex" chat): rapport, then flirting; once he is warm enough her free one goes and the
// first PPV right after his reaction. No fixed message number, no script timer on warm signals, not too long; Aggressiveness
// sets how much warmth she needs.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState,onDelivered,onFanMessage,onSignal} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type BrainOutput,type Conversation,type Creator,type Decision,type Media,type Message,type Script} from '../shared/types.ts';

const catalog:Media[]=[{id:'free-pic',name:'Tank top selfie',type:'photo',approved:true,heat:1,description:'a selfie in a white tank top'},
  {id:'tease-set',name:'Bed tease',type:'photo',approved:true,heat:1,description:'lying in bed in a t-shirt'},
  {id:'shower',name:'Shower set',type:'photo',approved:true,heat:2,description:'steamy shower photos'},
  {id:'video',name:'Full video',type:'video',approved:true,heat:3,description:'a full explicit video'}];
const script:Script={id:'f1',accountId:'w',name:'New subscriber ladder',description:'',active:true,aiMode:true,manualMode:false,
  templates:[{id:'t1',name:'Welcome',aiMode:true,message:'',price:0,media:[catalog[0]],followUps:[],creatorTags:[]},
    {id:'t2',name:'Initial tease',aiMode:true,message:'',price:12,media:[catalog[1]],followUps:[],creatorTags:[]},
    {id:'t3',name:'Shower set',aiMode:true,message:'',price:25,media:[catalog[2]],followUps:[],creatorTags:[]}],
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:true,seconds:900},fanLists:[]}};
const owner=(aggroMult=1):Creator=>({id:'w',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',aggroMult,
  pacing:{rapportTurns:4,firstPpvFloor:18,hotTurns:3,coldThreshold:5}}});
const conv=():Conversation=>({id:'c',creatorId:'w',fan:{name:'Alex',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
// His real turns from the flagged chat, with what the Brain read on each (QA 2026-10-12).
const ALEX:[string,Partial<BrainOutput>][]=[
  ['Hey',{intent:'greeting',heat:0,offerInterest:'none'}],
  ["i'm good ur so hot i found u on instagram",{intent:'casual',heat:1,offerInterest:'none'}],
  ["Yeah you're hot , i want to see u",{intent:'content_request',heat:1,offerInterest:'curious'}],
  ['omg  u look soo good , gimme a piece of that',{intent:'content_request',heat:2,offerInterest:'curious'}],
  ['hehe u better show me cause im bricked up',{intent:'casual',heat:2,offerInterest:'curious'}],
  ['take care of me baby fuck\nshow me your boobies or something',{intent:'content_request',heat:3,offerInterest:'curious'}],
  ['cmon show me now babe',{intent:'content_request',heat:3,offerInterest:'curious'}],
];
function run(aggro=1){
  const c=conv(),creator=owner(aggro),T=Date.UTC(2026,9,12,20),out:{turn:number;d:Decision}[]=[];
  for(const [k,[text,read]] of ALEX.entries()){
    const at=T+k*2*60_000;onFanMessage(c.state,at);
    const b={...replayBrain([msg(text)]),...read,certainty:'clear' as const};
    onSignal(c.state,b,{hotTurns:3,applyEngagement:true,now:at});c.state.brain=b;c.state.brainMessageId='m';
    const d=decide(creator,c,[script],catalog,at,undefined,text);onDelivered(c.state,d,`r${k}`,at,[script]);out.push({turn:c.state.turns,d});
  }
  return out;
}
const freebieTurn=(r:ReturnType<typeof run>)=>r.find(x=>x.d.offer&&!(x.d.offer.price>0))?.turn;
const ppvTurn=(r:ReturnType<typeof run>)=>r.find(x=>(x.d.offer?.price??0)>0)?.turn;

test('Alex: she flirts back on his first ask, her free one once he is warm, the first PPV right after his reaction; the script timer never holds it',()=>{
  const r=run();
  assert.equal(r[2].d.offer,undefined,'turn 3, his first ask: she flirts back first');
  const free=freebieTurn(r),ppv=ppvTurn(r);
  assert.equal(free,4,`her free one at turn 4 (Rapport turns 4, warm) (got ${free}): ${r[3].d.reasons.slice(-4).join(' | ')}`);
  assert.equal(ppv,5,`the first PPV right after his reaction (got ${ppv}): ${r[4].d.reasons.slice(-4).join(' | ')}`);
  assert.equal(r[4].d.template?.id,'t2','the script step the free one leads to');
  assert.ok(r[4].d.reasons.some(x=>/does not wait on the 15-min delay/.test(x)),'warm: the 15-min script delay does not hold it');
});

test('Aggressiveness sets how much warmth she needs: relaxed waits for more of his warm turns, never past his own point',()=>{
  const relaxed=run(0.5),normal=run(1),pushy=run(2);
  assert.ok((freebieTurn(relaxed)??99)>(freebieTurn(normal)??0),`0.50× later (${freebieTurn(relaxed)} vs ${freebieTurn(normal)})`);
  assert.ok((freebieTurn(pushy)??99)<=(freebieTurn(normal)??0),'2.00× no later');
});
