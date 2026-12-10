import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type Script} from '../shared/types.ts';

const creator:Creator={
  id:'pg-creator',name:'Scarlett',platform:'Local',revision:1,
  config:{...INITIAL_CONFIG,aggroMult:1.8,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',negotiation:{enabled:false},
    pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:4,coldThreshold:5}}
};

const item=(id:string,platform:'stacked'|'dropfans',heat=1):Media=>({
  id,name:id,type:'photo',platform,approved:true,heat,description:`Set ${id}.`
});
const step=(id:string,price:number,media:Media[])=>({id,name:id,aiMode:true,message:'',price,media,followUps:[],creatorTags:[]});
const makeScript=(id:string,name:string,steps:ReturnType<typeof step>[]):Script=>({
  id,accountId:'pg-creator',name,description:'',active:true,aiMode:true,manualMode:false,templates:steps,
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}
});
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,createdAt:1});

function makeConv(platform:Conversation['platform'],progress:Record<string,any>={}):Conversation{
  const c:Conversation={
    id:'c',creatorId:'pg-creator',platform,
    fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:8,sessionHeat:2,heatedSinceResolve:3,interestTurns:3,progress} as any),
    revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1
  };
  const t='omg show me something baby';
  c.state.brain={...replayBrain([msg(t)]),heat:2,offerInterest:'ready',certainty:'clear'} as any;
  c.state.brainMessageId='m';
  return c;
}

test('Stacked script before DropFans script never blocks Telegram chat from starting DropFans free opener',()=>{
  const stPaid=item('st_ppv','stacked',2);
  const dfFree=item('df_free','dropfans',1),dfPaid=item('df_ppv','dropfans',2);
  // Stacked script has NO free opener (starts with PPV); previously firstScript picked Stacked so scriptFreebie was false and blocked DropFans free opener.
  const stacked=makeScript('sc_stacked','Stacked Main',[step('st1',20,[stPaid])]);
  const dropfans=makeScript('sc_dropfans','DropFans Main',[step('df0',0,[dfFree]),step('df1',15,[dfPaid])]);
  const conv=makeConv({kind:'telegram',accountId:'tg1',chatId:'123'});
  const d=decide(creator,conv,[stacked,dropfans],[dfFree,dfPaid],Date.now(),undefined,'omg show me something baby');
  assert.equal(d.script?.id,'sc_dropfans',d.reasons.slice(-5).join(' | '));
  assert.equal(d.offer?.price,0);
  assert.equal(d.offer?.media[0]?.id,'df_free');
});

test('Stacked script with free opener before DropFans paid script never blocks Telegram chat from starting DropFans PPV',()=>{
  const stFree=item('st_free','stacked',1),stPaid=item('st_ppv','stacked',2);
  const dfPaid=item('df_ppv','dropfans',2);
  // Stacked script HAS a free opener; previously firstScript picked Stacked so freebieWaits=true blocked DropFans paid PPV.
  const stacked=makeScript('sc_stacked','Stacked Main',[step('st0',0,[stFree]),step('st1',20,[stPaid])]);
  const dropfans=makeScript('sc_dropfans','DropFans Paid',[step('df1',15,[dfPaid])]);
  const conv=makeConv({kind:'telegram',accountId:'tg1',chatId:'123'});
  const d=decide(creator,conv,[stacked,dropfans],[dfPaid],Date.now(),undefined,'omg show me something baby');
  assert.equal(d.script?.id,'sc_dropfans',d.reasons.slice(-5).join(' | '));
  assert.equal(d.offer?.price,15);
  assert.equal(d.offer?.media[0]?.id,'df_ppv');
});

test('DropFans script before Stacked script never blocks Stacked chat from starting Stacked script (free opener or paid)',()=>{
  const dfFree=item('df_free','dropfans',1),dfPaid=item('df_ppv','dropfans',2);
  const stFree=item('st_free','stacked',1),stPaid=item('st_ppv','stacked',2);
  const conv=makeConv({kind:'stacked',chatId:'st_chat_1',fanId:'fan_1'});

  // Case 1: DropFans paid-only before Stacked free-opener
  const dfOnlyPaid=makeScript('sc_df','DropFans Paid',[step('df1',15,[dfPaid])]);
  const stWithFree=makeScript('sc_st','Stacked Main',[step('st0',0,[stFree]),step('st1',25,[stPaid])]);
  const d1=decide(creator,conv,[dfOnlyPaid,stWithFree],[stFree,stPaid],Date.now(),undefined,'omg show me something baby');
  assert.equal(d1.script?.id,'sc_st',d1.reasons.slice(-5).join(' | '));
  assert.equal(d1.offer?.price,0);
  assert.equal(d1.offer?.media[0]?.id,'st_free');

  // Case 2: DropFans free-opener before Stacked paid-only
  const dfWithFree=makeScript('sc_df2','DropFans Free',[step('df0',0,[dfFree]),step('df1',15,[dfPaid])]);
  const stOnlyPaid=makeScript('sc_st2','Stacked Paid',[step('st1',25,[stPaid])]);
  const d2=decide(creator,conv,[dfWithFree,stOnlyPaid],[stPaid],Date.now(),undefined,'omg show me something baby');
  assert.equal(d2.script?.id,'sc_st2',d2.reasons.slice(-5).join(' | '));
  assert.equal(d2.offer?.price,25);
  assert.equal(d2.offer?.media[0]?.id,'st_ppv');
});

test('in-progress cross-platform script does not block the active platform script',()=>{
  const stFree=item('st_free','stacked',1),stPaid=item('st_ppv','stacked',2);
  const dfFree=item('df_free','dropfans',1),dfPaid=item('df_ppv','dropfans',2);
  const stacked=makeScript('sc_stacked','Stacked Main',[step('st0',0,[stFree]),step('st1',20,[stPaid])]);
  const dropfans=makeScript('sc_dropfans','DropFans Main',[step('df0',0,[dfFree]),step('df1',15,[dfPaid])]);
  const conv=makeConv({kind:'telegram',accountId:'tg1',chatId:'123'},{
    sc_stacked:{index:1,done:['st0'],lastSentAt:Date.now()-60_000,pendingPaid:false}
  });
  const d=decide(creator,conv,[stacked,dropfans],[dfFree,dfPaid],Date.now(),undefined,'omg show me something baby');
  assert.equal(d.script?.id,'sc_dropfans',d.reasons.slice(-5).join(' | '));
  assert.equal(d.offer?.media[0]?.id,'df_free');
});
