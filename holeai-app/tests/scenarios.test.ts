// Situations on his words (owner 2026-10-11): a payment or PPV not working (reassure, team told, no selling until sorted), an ask
// for something free or live proof (playful no), unhappy with what he just bought (make it right), rude to her (a boundary, then
// quiet), promo or spam accounts (no reply, flagged), his voice note (she cannot listen), back after months (she remembers him).
// Offline: replay Brain, fictional text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide,ingestEngagement} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState,onPurchase,onSignal} from '../server/ledger.ts';
import {ABUSE,FREEBIE,PAYMENT_PROBLEM,REMORSE,SPAM} from '../server/scenarios.ts';
import {SCENARIO_GUIDE,styleProfile,writerSystem} from '../server/writer.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Decision,type Media,type Message} from '../shared/types.ts';

const owner:Creator={id:'sc-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:5}}};
const catalog:Media[]=['a','b','c'].map(id=>({id,name:id,type:'photo',approved:true,heat:1,description:`${id} set.`}));
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
const conv=(state:Partial<Conversation['state']>={}):Conversation=>({id:'c',creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',sessionId:'s1',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1} as Conversation);
/** His message as the app takes it in (session situations), read by the replay Brain, then the policy. */
const say=(c:Conversation,text:string,now=Date.now()):Decision=>{
  const next=ingestEngagement(c,'auto',now,text);c.state=next.state;
  const out=replayBrain([msg(text)]);onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now});c.state.brain=out;c.state.brainMessageId='m';
  return decide(owner,c,[],catalog,now,undefined,text);
};

test('what each situation looks like in his words, and what it does not',()=>{
  for(const t of ["it won't load","i paid but i cant see it","still blurred lol","my card got declined"])assert.ok(PAYMENT_PROBLEM.test(t),t);
  for(const t of ['send me a free pic','prove ur real','pic holding a sign with my name','any freebies?'])assert.ok(FREEBIE.test(t),t);
  for(const t of ['not worth it tbh',"that's it?",'waste of money','expected more'])assert.ok(REMORSE.test(t),t);
  for(const t of ['ur ugly','fuck off','stupid bitch','kys'])assert.ok(ABUSE.test(t),t);
  for(const t of ['s4s?','check out my page babe','onlyfans.com/someone','wanna collab'])assert.ok(SPAM.test(t),t);
  // Dirty talk and everyday words are not rudeness, and a normal ask is not a payment problem.
  for(const t of ['i wanna fuck you so bad','ur such a good slut for me','i hate mondays'])assert.ok(!ABUSE.test(t),t);
  for(const t of ['i cant wait to see it','open it later','show me more'])assert.ok(!PAYMENT_PROBLEM.test(t)&&!FREEBIE.test(t),t);
});

test('a payment or PPV not working: she reassures him, the team is told, and nothing is sold until it is sorted',()=>{
  const c=conv({turns:9,firstOfferSent:true,lastOfferTurn:2,purchases:1,heatedSinceResolve:3,seenMediaIds:['a']});
  const d=say(c,"i paid but it won't load 😩");
  assert.equal(d.scenario,'payment');assert.equal(d.notify?.type,'payment');assert.equal(d.offer,undefined);
  assert.equal(c.state.paymentIssueSession,'s1');
  const later=say(c,'ur so hot babe 😍');
  assert.equal(later.offer,undefined);assert.ok(later.reasons.some(r=>r.includes('payment or PPV problem this session')),later.reasons.join(' | '));
  // A purchase (it went through after all) lifts it.
  onPurchase(c.state,{id:'p',conversationId:'c',role:'ai',content:'',at:1,status:'local_accepted',offer:{price:12,media:[catalog[1]],ladderIndex:0}} as Message,2,[]);
  assert.equal(c.state.paymentIssueSession,undefined);
});

test('rude to her: a playful boundary once; again this session and she goes quiet; dirty talk is never that',()=>{
  const c=conv({turns:5});
  assert.equal(say(c,'ur ugly lol').scenario,'boundary');
  assert.ok(!say(c,'ok sorry').blocked,'she still answers in between');
  assert.match(say(c,'fuck off then').blocked??'',/goes quiet/);
  assert.match(say(c,'hello?').blocked??'',/goes quiet/,'quiet for the rest of the session');
  assert.equal(say(conv({turns:5}),'ur such a good slut for me').scenario,undefined);
});

test('unhappy with what he just bought: she makes it right; long after, it is the usual complaint path',()=>{
  const now=Date.now(),c=conv({turns:6,purchases:1,lastUnlockAt:now-3600_000});
  const d=say(c,"that's it? not worth it",now);
  assert.equal(d.scenario,'remorse');assert.equal(d.offer,undefined);assert.equal(d.notify,undefined);
  const old=say(conv({turns:6,purchases:1,lastUnlockAt:now-3*24*3600_000}),'not worth it',now);
  assert.equal(old.scenario,undefined);assert.equal(old.notify?.type,'complaint');
});

test('free pics or live proof: a playful no, the sale flow unchanged; promo and spam: no reply, the team is told',()=>{
  const d=say(conv({turns:2}),'send me a free pic first');
  assert.equal(d.scenario,'freebie');assert.match(SCENARIO_GUIDE.freebie,/never takes a photo for him right now/);
  const spam=say(conv({turns:1}),'hey babe s4s? check out my page');
  assert.equal(spam.handoff,'Spam or promotion');assert.equal(spam.notify?.type,'spam');
});

test('the writer gets the situation in place of the beat, his voice note, and a long absence',()=>{
  const sys=(decision:Decision,extra:Record<string,unknown>={})=>JSON.stringify(writerSystem({creatorName:'Alex',config:owner.config,decision,brain:replayBrain([msg('x')]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[],...extra}));
  assert.match(sys({stage:'quiet',beat:'reassure',scenario:'payment',reasons:[]}),/getting it checked right now/);
  assert.match(sys({stage:'quiet',beat:'reassure',scenario:'boundary',reasons:[]}),/playful but firm boundary/);
  assert.match(sys({stage:'rapport',beat:'warm_up',reasons:[]},{fanText:'[sent a voice note]'}),/cant listen rn/);
  assert.match(sys({stage:'rapport',beat:'warm_up',reasons:[]},{returningAfter:'45 days'}),/where have u been/);
  assert.doesNotMatch(sys({stage:'rapport',beat:'warm_up',reasons:[]},{returningAfter:'2 days'}),/where have u been/);
});
