// Not buying right now (owner rules 2026-10-11): after a PPV he let go she chats a bit and tries again, up to a cap the Director
// sets from who he is (whale 3, buyer 2, new sub 1, time waster 0); past it she chats a few more messages, wraps up warmly and
// stays quiet for the session (she does not talk for free) until he unlocks something, asks to buy, or comes back next session.
// A time waster gets one PPV at the floor each session and no follow-ups; after 3 sessions in a row without a buy, mass messages
// only. A whale who goes 2 sessions in a row without buying goes to a chatter. Offline only: replay Brain, fictional text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {FREE_CHAT,GFE_FREE_CHAT,SALES_TRIES,handoffDue,salesTries} from '../server/director.ts';
import {SESSION_GAP_MS,normalizeState,onDelivered,onFanMessage,onPurchase,onSignal} from '../server/ledger.ts';
import {windDownLine} from '../server/writer.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type OfferRecord} from '../shared/types.ts';

const owner:Creator={id:'nb-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',negotiation:{enabled:false},pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:5}}};
const item=(id:string,heat=1):Media=>({id,name:id,type:'photo',approved:true,heat,description:`${id} set.`});
const catalog=['a','b','c','d','e','f','g'].map(id=>item(id));
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
const conv=(state:Partial<Conversation['state']>={},spentUsd?:number):Conversation=>({id:'c',creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,...(spentUsd?{spentUsd}:{})},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1} as Conversation);
const say=(c:Conversation,text:string,who:Creator=owner)=>{const out=replayBrain([msg(text)]);c.state.turns++;onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now:1});c.state.brain=out;c.state.brainMessageId='m';return decide(who,c,[],catalog,Date.now(),undefined,text);};
const gone=(k:number,extra:Partial<OfferRecord>={}):OfferRecord=>({id:`o${k}`,messageId:`m${k}`,source:'ladder',ladderIndex:0,mediaIds:[catalog[k].id],price:12,status:'unpurchased',sessionId:'s1',sentAt:k+1,heatedTurns:2,resolvedTurn:10,...extra});
const bought=(k:number,session='s0'):OfferRecord=>({...gone(k),status:'unlocked',sessionId:session});

test('the Director caps the tries by who he is, and a clear ask to buy opens selling again',()=>{
  assert.deepEqual(SALES_TRIES,{whale:3,regular:2,new:1,timewaster:0});
  const s=(offers:OfferRecord[],extra:Partial<Conversation['state']>={})=>normalizeState({...INITIAL_STATE(),sessionId:'s1',turns:12,offers,...extra});
  assert.equal(salesTries(s([]),{tier:'regular',style:'neutral'},{}),undefined,'nothing let go');
  const buyer=salesTries(s([bought(5),gone(0),gone(1)]),{tier:'regular',style:'neutral'},{})!;
  assert.equal(buyer.letGo,2);assert.equal(buyer.stopped,false,'a buyer: 2 tries');
  assert.equal(salesTries(s([bought(5),gone(0),gone(1),gone(2)]),{tier:'regular',style:'neutral'},{})!.stopped,true);
  assert.equal(salesTries(s([bought(5),gone(0),gone(1),gone(2)]),{tier:'regular',style:'neutral'},{aggroMult:2})!.stopped,false,'2.00×: one more');
  assert.equal(salesTries(s([gone(0)]),{tier:'timewaster',style:'neutral'},{})!.stopped,true,'a time waster: none');
  // A sale this session starts the count again; a deal that replaced the PPV is the same no-sale.
  assert.equal(salesTries(s([gone(0),gone(1),gone(2),bought(3,'s1'),gone(4)].map((o,k)=>({...o,sentAt:k+1}))),{tier:'regular',style:'neutral'},{})!.letGo,1);
  assert.equal(salesTries(s([gone(0,{replaced:true}),gone(1)]),{tier:'new',style:'neutral'},{})!.letGo,1);
  const asking=salesTries(s([gone(0)]),{tier:'timewaster',style:'neutral'},{},{...replayBrain([msg('ok send it')]),certainty:'clear',offerInterest:'ready'})!;
  assert.equal(asking.stopped,false,'he asks to buy: open, cap or not');
  // Free chat past the cap: a GFE fan about 20 whoever he is (owner), transactional half.
  const free=(style:'neutral'|'gfe'|'transactional')=>salesTries(s([gone(0)],{turns:10}),{tier:'timewaster',style},{})!.freeLeft;
  assert.equal(free('neutral'),FREE_CHAT.timewaster);assert.equal(free('gfe'),GFE_FREE_CHAT,'a GFE fan: about 20 (owner)');assert.equal(free('transactional'),1);
});

test('past his cap: a few more messages, one warm wrap-up, then no reply for the session; an ask to buy or an unlock reopens',()=>{
  // A buyer from an earlier session lets 3 go this session (cap 2): 5 free messages from the last one (resolved at message 10).
  const c=conv({turns:10,firstOfferSent:true,purchases:1,sessionId:'s1',seenMediaIds:['a','b','c','d'],offers:[bought(3),gone(0),gone(1),gone(2)]});
  for(let k=0;k<4;k++){const d=say(c,'haha ur funny');assert.equal(d.offer,undefined);assert.equal(d.windDown,undefined,`free message ${k+1}`);assert.ok(!d.blocked);onDelivered(c.state,d,`r${k}`,1,[]);}
  const wrap=say(c,'what are u up to');
  assert.equal(wrap.windDown,true,wrap.reasons.join(' | '));assert.equal(wrap.offer,undefined);assert.equal(wrap.notBuying?.tier,'regular');
  onDelivered(c.state,wrap,'wrap',1,[]);
  assert.equal(c.state.windDownSession,'s1');
  const quiet=say(c,'heyyy');
  assert.match(quiet.blocked??'',/went quiet for this session/);
  const ask=say(c,'ok what else do u have');
  assert.ok(!ask.blocked,'an ask to buy reaches her');
  // An unlock of anything reopens selling and the reply.
  onPurchase(c.state,{id:'m2',conversationId:'c',role:'ai',content:'',at:1,status:'local_accepted',offer:{price:12,media:[item('c')],ladderIndex:0}} as Message,2,[]);
  assert.equal(c.state.windDownSession,undefined);assert.ok(!say(c,'mmm').blocked);
  // His next session starts fresh.
  const next=conv({...c.state,windDownSession:'s1'});next.state.lastFanAt=1;onFanMessage(next.state,2+SESSION_GAP_MS);
  assert.notEqual(next.state.sessionId,'s1');
});

test('the wrap-up line fits who he is: a whale sweetly, a buyer with a reason to come back, never a word about money',()=>{
  const line=(tier:'whale'|'regular'|'new'|'timewaster',style:'neutral'|'gfe'|'transactional'='neutral')=>windDownLine({letGo:3,cap:2,stopped:true,why:'',tier,style});
  assert.match(line('whale'),/never pouty/);assert.match(line('regular'),/reason to come back/);assert.match(line('timewaster'),/busy/);
  assert.match(line('new','gfe'),/girlfriend/);assert.match(line('regular','transactional'),/one quick line/);
  for(const t of ['whale','regular','new','timewaster'] as const)assert.match(line(t),/No offer, no nudge about what he did not buy, no mention of money/);
});

test('a time waster gets one PPV at the floor each session, warmed up or not, and after 3 sessions without a buy mass messages only',()=>{
  // He let 2 go in earlier sessions and never bought: a time waster. New session (s3) from message 20.
  const history=[gone(0,{sessionId:'s1'}),gone(1,{sessionId:'s2'})];
  const c=conv({turns:20,sessionTurn0:20,sessionId:'s3',firstOfferSent:true,seenMediaIds:['a','b'],offers:history,noBuySessions:2});
  const calm=['i made pasta','long day at work','watching tv'].map(t=>say(c,t));
  assert.equal(calm[1].offer,undefined,'under the floor');
  assert.ok(calm[2].offer?.price,calm[2].reasons.join(' | '));assert.ok(calm[2].reasons.some(r=>r.includes('Time waster: one PPV at the first-PPV floor')));
  // Three sessions in a row without a buy: no 1:1 chat, only an ask to buy gets through.
  const dead=conv({turns:30,sessionId:'s4',firstOfferSent:true,seenMediaIds:['a','b','c'],offers:[...history,gone(2,{sessionId:'s3'})],noBuySessions:3});
  assert.match(say(dead,'hey beautiful').blocked??'',/Mass messages only/);
  assert.ok(!say(dead,'how much for the new pics').blocked);
});

test('sessions in a row without a buy are counted; a buy resets them; a whale at 2 goes to a chatter',()=>{
  const c=conv({turns:5,sessionId:'s1',offers:[{...gone(0),status:'sent'}],pendingOfferId:'m0'});c.state.lastFanAt=1;
  onFanMessage(c.state,2+SESSION_GAP_MS);
  assert.equal(c.state.offers![0].status,'unpurchased');assert.equal(c.state.noBuySessions,1);assert.equal(c.state.sessionTurn0,5);
  c.state.offers!.push(gone(1,{sessionId:c.state.sessionId!}));c.state.lastFanAt=3+SESSION_GAP_MS;onFanMessage(c.state,4+2*SESSION_GAP_MS);
  assert.equal(c.state.noBuySessions,2);
  onPurchase(c.state,{id:'m1',conversationId:'c',role:'ai',content:'',at:1,status:'local_accepted',offer:{price:12,media:[item('b')],ladderIndex:0}} as Message,5,[]);
  assert.equal(c.state.noBuySessions,0,'any buy resets it');
  const chatters={...owner.config,humanChatters:true};
  const whale=normalizeState({...INITIAL_STATE(),offers:[bought(5)],purchases:1,noBuySessions:2});
  const due=handoffDue(whale,{spentUsd:400},chatters,Date.now());
  assert.equal(due.due,true);assert.match((due as {why:string}).why,/2 sessions in a row without buying/);
  assert.equal(handoffDue({...whale,noBuySessions:1},{spentUsd:400},chatters,Date.now()).due,false,'one cold session is fine');
  assert.equal(handoffDue(whale,{spentUsd:60},chatters,Date.now()).due,false,'a regular is not handed off for it');
  assert.equal(handoffDue(whale,{spentUsd:400},{...chatters,humanChatters:false},Date.now()).due,false,'no chatters: the bot keeps him');
});

test('her Not buying settings override the defaults (Selling → Not buying)',()=>{
  const s=normalizeState({...INITIAL_STATE(),sessionId:'s1',turns:10,offers:[bought(5),gone(0),gone(1)]});
  assert.equal(salesTries(s,{tier:'regular',style:'neutral'},{})!.stopped,false,'default: a buyer gets 2 tries');
  assert.equal(salesTries(s,{tier:'regular',style:'neutral'},{notBuying:{tries:{regular:1}}})!.stopped,true,'set to 1');
  const quiet=normalizeState({...INITIAL_STATE(),sessionId:'s1',turns:10,offers:[gone(0)]});
  assert.equal(salesTries(quiet,{tier:'timewaster',style:'gfe'},{notBuying:{gfeFreeChat:6}})!.freeLeft,6);
  assert.equal(salesTries(quiet,{tier:'timewaster',style:'neutral'},{notBuying:{freeChat:{timewaster:0}}})!.freeLeft,1,'at least one message, never a slammed door');
});
