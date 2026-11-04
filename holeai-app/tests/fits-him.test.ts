// Before the owner's QA (2026-10-12): a returning fan is warmed up again before that session's first PPV (her chats: about 6 of his
// messages, 2–9); the next PPV is the one that fits him (what he asked for and what he bought); and it picks up from what he
// just bought. Offline: replay Brain, fictional text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {openerPlan} from '../server/director.ts';
import {SESSION_GAP_MS,normalizeState,onDelivered,onFanMessage,onPurchase,onSignal} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Decision,type Media,type Message} from '../shared/types.ts';

const owner:Creator={id:'fit-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:5}}};
const item=(id:string,heat:number,description:string):Media=>({id,name:id,type:'photo',approved:true,heat,description});
const catalog:Media[]=[item('gym',1,'Grey sports bra after the gym.'),item('lace-red',1,'Red lace lingerie on the bed.'),item('beach',1,'White bikini at the beach.'),item('lace-black',2,'Black lace bodysuit in the mirror.'),item('shower',2,'Steamy shower, wet hair.')];
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
const conv=(name:string,state:Partial<Conversation['state']>={}):Conversation=>({id:'c',creatorId:owner.id,fan:{name,nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1} as Conversation);
const say=(c:Conversation,text:string,now=1):Decision=>{const out=replayBrain([msg(text)]);c.state.turns++;onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now});c.state.brain=out;c.state.brainMessageId='m';
  const d=decide(owner,c,[],catalog,Date.now(),undefined,text);onDelivered(c.state,d,`r${c.state.turns}`,now,[]);return d;};
const buy=(c:Conversation,d:Decision,id:string)=>onPurchase(c.state,{id,conversationId:'c',role:'ai',content:'',at:1,status:'local_accepted',offer:d.offer} as Message,2,[]);

test('back for a new session she warms him up again: never on his first message back; a hot fan sooner',()=>{
  const plan=(sessionNumber:number,heat=0,flirts=0)=>openerPlan({sessionHeat:heat,heatedSinceResolve:flirts,sessionNumber},undefined,{style:'neutral'},{rapportTurns:2,firstPpvFloor:18,cap:31},'fan-x').rewarmAt;
  for(let n=2;n<8;n++){const r=plan(n);assert.ok(r>=2&&r<=9,`her range 2–9 (session ${n}: ${r})`);}
  assert.equal(plan(3,2),2,'hot: 2');
  assert.ok(plan(3,1,3)<=Math.max(2,plan(3)-3)+0,'his flirts pull it in');
  // A buyer from yesterday comes back: no PPV on his first message, one after the warm-up.
  const c=conv('Ray',{turns:10,firstOfferSent:true,purchases:1,lastOfferTurn:6,sessionId:'s1',sessionNumber:1,seenMediaIds:['gym'],offers:[{id:'o',messageId:'x',source:'ladder',ladderIndex:0,mediaIds:['gym'],price:12,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:2}]});
  c.state.lastFanAt=1;onFanMessage(c.state,2+SESSION_GAP_MS);c.state.turns--;
  const first=say(c,'Hey you, thinking about you 😏',3+SESSION_GAP_MS);
  assert.equal(first.offer,undefined,'not on his first message back');assert.ok(first.reasons.some(r=>r.startsWith('Back for a new session')),first.reasons.join(' | '));
  let at=0;for(let k=2;k<=10&&!at;k++)if(say(c,'You are so cute 😘',3+SESSION_GAP_MS+k).offer?.price)at=k;
  assert.ok(at>=2&&at<=9,`after the warm-up (his message ${at} back)`);
});

test('"fits him": near the step heat, the item closest to what he asked for and bought comes first',()=>{
  const c=conv('Lou',{turns:4});
  c.state.taste=['lace','lingerie'];
  const d=say(c,'ur so hot babe 😍');
  assert.deepEqual(d.offer?.media.map(m=>m.id),['lace-red'],d.reasons.join(' | '));assert.ok(d.reasons.some(r=>r.startsWith('Fits him')));
  // What he unlocks becomes his taste.
  buy(c,d,'r5');assert.ok(c.state.taste?.includes('lace'));
});

test('the next PPV picks up from what he just bought; not after one he let go',()=>{
  const c=conv('Sid',{turns:4});
  const d1=say(c,'ur so hot babe 😍');assert.ok(d1.offer?.price);buy(c,d1,`r${c.state.turns}`);
  let d2:Decision|undefined;for(let k=0;k<6&&!d2?.offer?.price;k++)d2=say(c,'mmm ur so sexy 😍');
  assert.ok(d2?.offer?.price,'a next PPV');assert.match(d2!.offer!.afterBuy??'',new RegExp(`^${d1.offer!.media[0].id}`),'it picks up from what he bought');
});
