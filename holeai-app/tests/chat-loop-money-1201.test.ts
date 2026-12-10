// FIX1201 #2 (audit Dec 1: tips were 61% of November's NET and invisible to her). How money is on record:
//  - a PPV HoleAI matched: `purchase` {price = her list price, transactionId}; a tip: `tip` {amountUsd = what he paid, transactionId}
//    (both written by app.ts, which is hash-pinned and is not changed);
//  - the after-fee amount is Stacked's own `netCreatorUnitAmount` ("creator take-home after platform, agency and affiliate fees",
//    Stacked OpenAPI Transaction), kept on the `stacked_tx` row of that transaction (stacked-sync.ts); never a guessed fee.
// Money (whale line, $ per fan, revenue, the per-fan rows, cohorts) counts PPV and tips after the fee; the PPV rates (first PPV,
// repeat) stay PPV only. A sale whose fee is not on record is counted at its pre-fee amount and counted apart (feeMissing).
// Every number and line below is invented.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {load,kpis,fanRows,cohorts,buildDay,dayOf} from '../server/chat-loop/scoreboard.ts';
import {writeSummary} from '../server/chat-loop/summary.ts';
import {scoreReplies} from '../server/learn-cycle.ts';
import {slowOf} from '../server/chat-loop/slow.ts';
import {chatLoopCycle} from '../server/chat-loop/cycle.ts';
import {learningReport} from '../server/learning.ts';
import {humanLines} from '../server/chat-loop/takeover-learn.ts';
import {heldOut} from '../server/chat-loop/gate.ts';

const H=3_600_000,D=24*H,NOW=Date.UTC(2026,10,29,12),T=NOW-10*D;
let n=0;
const base=()=>{const s=new Store(':memory:');s.put('creator','m',{id:'m',name:'M',config:{}},'m');return s;};
function chat(s:Store,id:string,kind:'stacked'|'telegram'='stacked'){
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{offers:[]},takeover:false,platform:{kind,linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}},'m');
  s.put('message',`${id}-f`,{id:`${id}-f`,conversationId:id,role:'fan',content:'made up',at:T,status:'sent'},'m');
}
/** The money facts stacked-sync keeps on a transaction row (cents, as Stacked sends them). */
const money=(buyer:string,paid:number,net:number|undefined,at:number,type:string)=>({buyerUserId:buyer,paidUnitAmount:paid,...(net===undefined?{}:{netCreatorUnitAmount:net}),currency:'usd',occurredAt:new Date(at).toISOString(),type});
/** A PPV the AI sold, unlocked through a matched Stacked payment. */
function ppv(s:Store,c:string,price:number,at:number,o:{paid?:number;net?:number;tx?:boolean}={}){
  const mid=`${c}-a${++n}`,job=`${mid}-j`;
  s.put('message',mid,{id:mid,conversationId:c,role:'ai',content:'made up',at:at-60_000,status:'sent',jobId:job,offer:{price,media:[]}},'m');
  const cv=s.get<any>('conversation',c);cv.state.offers.push({id:`o-${mid}`,messageId:mid,price,status:'unlocked',sentAt:at-60_000,resolvedAt:at,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0});s.put('conversation',c,cv,'m');
  const txId=o.tx===false?undefined:`tx-${mid}`;
  s.put('purchase',mid,{messageId:mid,conversationId:c,price,at,simulated:false,...(txId?{transactionId:txId}:{})},'m');
  if(txId)s.put('stacked_tx',txId,{status:'applied',offerId:`o-${mid}`,confidence:'exact',transaction:money(`f-${c}`,o.paid??Math.round(price*112.5),o.net,at,'ppv_message')},'m');
}
/** A real tip from the fan of chat c (or a stranger with no chat), as the sync records it. */
function tip(s:Store,c:string|undefined,paid:number,net:number|undefined,at:number,o:{simulated?:boolean;buyer?:string}={}){
  const txId=`tt-${++n}`;
  if(c)s.put('tip',txId,{conversationId:c,amountUsd:paid/100,at:at+30_000,simulated:o.simulated??false,...(o.simulated?{}:{transactionId:txId})},'m');
  if(!o.simulated)s.put('stacked_tx',txId,{status:c?'applied':'unmatched_tip',kind:'tip',transaction:money(o.buyer??`f-${c}`,paid,net,at,'tip')},'m');
}

test('a tip counts in her money after the fee: revenue, $ per fan, the whale line; first PPV stays PPV only',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',100,T+H,{paid:11000,net:8000});tip(s,'a',15000,13000,T+2*H);
  chat(s,'b');tip(s,'b',2000,1500,T+3*H);
  const k=kpis(s,'m',NOW);
  assert.equal(k.ppvUsd,80,'PPV after the fee, not the $100 list price');
  assert.equal(k.tipUsd,145,'both tips, after the fee');
  assert.equal(k.perFanUsd,112.5,'(80 + 130 + 15) / 2 fans');
  assert.equal(k.whales,1,'$80 + $130 is over the $200 whale line only with the tip');
  assert.equal(k.firstPpv.n,1,'a tip is not a first PPV');assert.equal(k.feeMissing,0);
  assert.equal(k.usdAi+k.usdHuman,80,'the seller split is PPV only');}finally{s.close();}});

test('a sale whose fee is not on record is counted at its pre-fee amount and counted apart, never dropped',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',30,T+H,{tx:false});tip(s,'a',1000,undefined,T+2*H);
  const k=kpis(s,'m',NOW);assert.equal(k.ppvUsd,30);assert.equal(k.tipUsd,10);assert.equal(k.feeMissing,2);}finally{s.close();}});

test('a Stacked-app PPV HoleAI could not match is counted after the fee too',()=>{const s=base();try{
  chat(s,'a');
  s.put('stacked_tx','u1',{status:'unmatched',transactionId:'u1',transaction:money('f-a',4500,3600,T+H,'ppv_message')},'m');
  const k=kpis(s,'m',NOW);assert.equal(k.ppvUsd,36);assert.equal(k.feeMissing,0);}finally{s.close();}});

test('tips from a fan with no chat here are counted apart, never in a rate; a simulated tip never counts',()=>{const s=base();try{
  chat(s,'a');tip(s,undefined,5000,4000,T+H,{buyer:'stranger'});tip(s,'a',2000,undefined,T+2*H,{simulated:true});
  const k=kpis(s,'m',NOW);assert.equal(k.noChat.tips,1);assert.equal(k.noChat.tipUsd,40);
  assert.equal(k.tipUsd,0);assert.equal(k.perFanUsd,0);assert.equal(k.whales,0);}finally{s.close();}});

test('a Telegram tip stays out of the Stacked money',()=>{const s=base();try{
  chat(s,'tg','telegram');s.put('tip','t-tg',{conversationId:'tg',amountUsd:300,at:T+H,simulated:false},'m');
  const k=kpis(s,'m',NOW);assert.equal(k.tipUsd,0);assert.equal(k.whales,0);assert.equal(k.fans.chatted,0);}finally{s.close();}});

test('per-fan rows, cohorts and the day rows carry the tip money',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',20,T+H,{net:1600});tip(s,'a',1000,800,T+2*D);
  const l=load(s,'m');
  const [r]=fanRows(l,NOW);assert.equal(r.u7,24);assert.equal(r.bought30,true);
  const [c]=cohorts(l,NOW);assert.equal(c.usd,24);assert.equal(c.tipUsd,8);
  const rows=buildDay(s,'m',dayOf(T+2*D+30_000));assert.equal(rows.length,1,'a day with only a tip is a day he was active');assert.equal(rows[0].usdTip,8);}finally{s.close();}});

test('the summary hole.fm reads carries tips and the after-fee $ per fan, counts only',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',100,T+H,{net:8000});tip(s,'a',15000,13000,T+2*H);
  const sum=writeSummary(s,'m',NOW);
  assert.equal(sum.revenue.ppvUsd,80);assert.equal(sum.revenue.tipUsd,130);assert.equal(sum.revenue.perFanUsd,210);assert.equal(sum.revenue.feeMissing,0);
  assert.equal(sum.whales.n,1);assert.ok(!JSON.stringify(sum).includes('made up'));}finally{s.close();}});

test('reply scores: a real tip within 48 h after her reply counts as buying, like an unlock',()=>{const s=base();try{
  const at=NOW-6*H;
  for(const id of ['a','b']){
    s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{offers:[],turns:3},takeover:false,platform:{kind:'stacked',linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}},'m');
    s.put('message',`${id}-f`,{id:`${id}-f`,conversationId:id,role:'fan',content:'hey',at,status:'sent'},'m');
    s.put('job',`${id}-j`,{id:`${id}-j`,conversationId:id,kind:'reply',status:'sent',createdAt:at+60_000,decision:{stage:'rapport',beat:'rapport'}},'m');
    s.put('message',`${id}-a`,{id:`${id}-a`,conversationId:id,role:'ai',content:'heyy',at:at+60_000,status:'sent',jobId:`${id}-j`,platformStatus:'sent'},'m');
  }
  tip(s,'a',2000,1500,at+H);
  const by=Object.fromEntries(scoreReplies(s,'m',NOW-D,NOW).map(x=>[x.conversationId,x.score]));
  assert.ok(by.a>by.b,`tipped ${by.a} vs not ${by.b}`);assert.equal(by.a,0.35);}finally{s.close();}});

test('the slow $ per fan (his first 30 days, which dial trials are judged on) counts tips after the fee',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',20,T+H,{net:1600});tip(s,'a',1000,800,T+2*D);
  assert.equal(slowOf(load(s,'m'),T+31*D).usd30,24);}finally{s.close();}});

// Review round (doubt pass): no payment may fall between the chats and "no chat"; day rows are rebuilt once the old payments carry
// the after-fee amount; the reply score dates a tip the way the money does.
test('a payment from a fan whose chat has no message from him is counted with "no chat", never lost',()=>{const s=base();try{
  s.put('conversation','quiet',{id:'quiet',creatorId:'m',fan:{name:'Fan'},state:{offers:[]},takeover:false,platform:{kind:'stacked',linkedAt:0,creatorUserId:'u',channelUrl:'quiet',fanUserId:'f-quiet'}},'m');
  s.put('message','quiet-w',{id:'quiet-w',conversationId:'quiet',role:'human',content:'made up',at:T,status:'sent'},'m');   // only her welcome
  tip(s,'quiet',2500,2000,T+H);
  s.put('stacked_tx','uq',{status:'unmatched',transactionId:'uq',transaction:money('f-quiet',1000,800,T+2*H,'ppv_message')},'m');
  chat(s,'a');
  const k=kpis(s,'m',NOW);assert.equal(k.noChat.tips,1);assert.equal(k.noChat.tipUsd,20);assert.equal(k.noChat.sales,1);assert.equal(k.noChat.usd,8);
  assert.equal(k.tipUsd,0);assert.equal(k.fans.chatted,1);}finally{s.close();}});

test('once the ledger read has filled old payments, every day row is rebuilt once, after the fee and with tips',()=>{const s=base();try{
  chat(s,'a');tip(s,'a',1000,800,T+2*D);s.put('meta','chat_loop_backfilled:m',{at:1},'m');
  chatLoopCycle(s,NOW);assert.equal(s.get('chat_day',`a:${dayOf(T+2*D)}`),undefined,'not rebuilt before the ledger read is done');
  s.put('meta','stacked_money_backfill:m',{doneAt:NOW},'');chatLoopCycle(s,NOW);
  assert.equal(s.get<any>('chat_day',`a:${dayOf(T+2*D)}`)?.usdTip,8);assert.ok(s.get('meta','chat_loop_backfilled_money:m'));}finally{s.close();}});

test('reply scores date a tip by when Stacked says he paid: a tip paid before her reply is not credited to it',()=>{const s=base();try{
  const at=NOW-6*H;
  s.put('conversation','a',{id:'a',creatorId:'m',fan:{name:'Fan'},state:{offers:[],turns:3},takeover:false,platform:{kind:'stacked',linkedAt:0,creatorUserId:'u',channelUrl:'a',fanUserId:'f-a'}},'m');
  s.put('message','a-f',{id:'a-f',conversationId:'a',role:'fan',content:'hey',at,status:'sent'},'m');
  s.put('job','a-j',{id:'a-j',conversationId:'a',kind:'reply',status:'sent',createdAt:at+60_000,decision:{stage:'rapport',beat:'rapport'}},'m');
  s.put('message','a-a',{id:'a-a',conversationId:'a',role:'ai',content:'heyy',at:at+60_000,status:'sent',jobId:'a-j',platformStatus:'sent'},'m');
  s.put('tip','late',{conversationId:'a',amountUsd:20,at:at+H,simulated:false,transactionId:'late'},'m');   // recorded after her reply...
  s.put('stacked_tx','late',{status:'applied',kind:'tip',transaction:money('f-a',2000,1500,at,'tip')},'m');   // ...but paid before it
  assert.equal(scoreReplies(s,'m',NOW-D,NOW)[0].score,0);}finally{s.close();}});

// Review round 2 (fresh-reviewer doubt pass): a PPV HoleAI matched on a chat where he never wrote, the Learning page's revenue, and
// the score of the lines people typed.
test('a matched PPV on a Stacked chat where he never wrote (her mass PPV) is counted with "no chat", after the fee; Telegram and simulated never',()=>{const s=base();try{
  for(const [id,kind] of [['silent','stacked'],['tgs','telegram']] as const){
    s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{offers:[]},takeover:false,platform:{kind,linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}},'m');
    s.put('message',`${id}-m`,{id:`${id}-m`,conversationId:id,role:'human',content:'made up',at:T,status:'sent',offer:{price:15,media:[]}},'m');   // her mass PPV only
    s.put('purchase',`${id}-m`,{messageId:`${id}-m`,conversationId:id,price:15,at:T+H,simulated:false,transactionId:`tx-${id}`},'m');
  }
  s.put('stacked_tx','tx-silent',{status:'applied',offerId:'o-silent',confidence:'exact',transaction:money('f-silent',1700,1200,T+H,'ppv_message')},'m');
  s.put('purchase','sim',{messageId:'sim',conversationId:'silent',price:9,at:T+H,simulated:true},'m');
  chat(s,'a');
  const k=kpis(s,'m',NOW);assert.equal(k.noChat.sales,1);assert.equal(k.noChat.usd,12);assert.equal(k.ppvUsd,0);assert.equal(k.fans.chatted,1);}finally{s.close();}});

test('the Learning page revenue (served at /api/learning, and its weekly trend) is after the fee and counts tips; sold stays PPV',()=>{const s=base();try{
  chat(s,'a');ppv(s,'a',100,NOW-2*D,{net:8000});tip(s,'a',15000,13000,NOW-D);tip(s,'a',5000,4000,NOW-40*D);   // the last one is outside 30 days
  const r=learningReport(s,{days:30,now:NOW});assert.equal(r.revenue,210);assert.equal(r.sold,1);assert.equal(r.offers,1);}finally{s.close();}});

test('people\'s lines: a real tip within 24 h after a person\'s line counts as a sale for it (a tip counts as buying)',()=>{const s=base();try{
  let id='';for(let i=0;;i++){id=`hl${i}`;if(!heldOut(id))break;}
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{offers:[]},takeover:false,platform:{kind:'stacked',linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}},'m');
  s.put('message',`${id}-f`,{id:`${id}-f`,conversationId:id,role:'fan',content:'hey',at:T,status:'sent'},'m');
  s.put('message',`${id}-h`,{id:`${id}-h`,conversationId:id,role:'human',content:'heyy wyd lol',at:T+60_000,status:'sent'},'m');
  const line=()=>humanLines(s,s.get<any>('conversation',id),T+2*D)[0].worked;
  assert.equal(line(),0,'no answer and no sale');
  s.put('tip','sim-t',{conversationId:id,amountUsd:20,at:T+H,simulated:true},'m');assert.equal(line(),0,'a simulated tip is not a sale');
  s.put('tip','tt-hl',{conversationId:id,amountUsd:20,at:T+H,simulated:false,transactionId:'tt-hl'},'m');assert.equal(line(),1);}finally{s.close();}});
