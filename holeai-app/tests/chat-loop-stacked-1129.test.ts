// CHATLEARN PKG 1129 (coordinator's decision: additions 1, 2 and 4 as edits to the EXISTING chat loop).
//  1 Stacked-app PPV payments count as sales, matched to the chat by buyer; a payment with no chat is counted apart.
//  2 KPIs, reply scoring and the weekly summary judge on Stacked chats only; Telegram is kept apart, never in a rate.
//  4 The doctor: outside events first, fixed order, today's finding in plain words.
// Every line of chat below is invented; the tests also check none of it leaks.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {load,kpis,fanRows} from '../server/chat-loop/scoreboard.ts';
import {writeSummary} from '../server/chat-loop/summary.ts';
import {weekly} from '../server/chat-loop/weekly.ts';
import {outsideFirst} from '../server/chat-loop/doctor.ts';
import {judgedChat} from '../server/chat-loop/attribution.ts';
import {learningReport} from '../server/learning.ts';
import {scoreReplies,thisWeek} from '../server/learn-cycle.ts';
import '../server/chat-loop/cycle.ts';

const H=3_600_000,D=24*H,NOW=Date.UTC(2026,10,29,12),TEXT='zq made up line nobody may see';
let n=0;
function chat(s:Store,id:string,o:{kind?:'stacked'|'telegram';sub?:boolean;fanUserId?:string;playground?:boolean}={}){
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan',...(o.sub===undefined?{}:{subscriber:o.sub})},state:{offers:[]},takeover:false,
    ...(o.playground?{playground:{placeholders:false},platform:{kind:'stacked',linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}}:{platform:{kind:o.kind??'stacked',linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:o.fanUserId??`f-${id}`}})},'m');
}
const msg=(s:Store,c:string,role:'fan'|'ai'|'human',at:number,extra:Record<string,unknown>={})=>{const id=`m${++n}`;
  s.put('message',id,{id,conversationId:c,role,content:TEXT,at,status:'sent',...(role==='ai'?{jobId:`j${n}`}:{}),...extra},'m');
  if(role==='ai')s.put('job',`j${n}`,{id:`j${n}`,conversationId:c,status:'sent',kind:'reply',decision:{stage:'rapport',reasons:[]},createdAt:at},'m');return id;};
const appTx=(s:Store,id:string,buyer:string,cents:number,at:number)=>s.put('stacked_tx',id,{status:'unmatched',transactionId:id,transaction:{buyerUserId:buyer,paidUnitAmount:cents,currency:'usd',occurredAt:new Date(at).toISOString()}},'m');
const base=()=>{const s=new Store(':memory:');s.put('creator','m',{id:'m',name:'M',config:{}},'m');return s;};

// 1 · Stacked-app PPV payments
test('a Stacked-app PPV payment is a sale of the chat whose fan paid; a person sold it; a payment already on a purchase counts once',()=>{const s=base();try{
  chat(s,'a',{fanUserId:'buyer'});msg(s,'a','fan',NOW-5*D);const h=msg(s,'a','human',NOW-5*D+60_000);
  appTx(s,'t1','buyer',4500,NOW-5*D+H);
  s.put('purchase','p1',{messageId:h,conversationId:'a',price:20,at:NOW-5*D+2*H,simulated:false,transactionId:'t2'},'m');appTx(s,'t2','buyer',2000,NOW-5*D+2*H);
  const [l]=load(s,'m');assert.equal(l.sales.length,2);assert.equal(l.sales.reduce((a,x)=>a+x.usd,0),65);assert.ok(l.sales.every(x=>x.seller==='human'));
  assert.equal(kpis(s,'m',NOW).ppvUsd,65);}finally{s.close();}});

test('a Stacked payment from a fan with no chat here is counted apart as "sale with no chat", never in a rate',()=>{const s=base();try{
  chat(s,'a');msg(s,'a','fan',NOW-5*D);appTx(s,'t9','stranger',3000,NOW-4*D);appTx(s,'t8','stranger2',1000,NOW-3*D);
  const k=kpis(s,'m',NOW);assert.equal(k.noChat.sales,2);assert.equal(k.noChat.usd,40);assert.equal(k.ppvUsd,0);assert.equal(k.firstPpv.n,0);}finally{s.close();}});

// 2 · Stacked only
test('judged chats: Stacked, not Playground, not flagged non-subscriber (unknown counts as a subscriber)',()=>{
  const c=(p:any)=>({id:'x',creatorId:'m',fan:{name:'f'},state:{},...p}) as any;
  assert.equal(judgedChat(c({platform:{kind:'stacked'}})),true);assert.equal(judgedChat(c({platform:{kind:'stacked'},fan:{subscriber:true}})),true);
  assert.equal(judgedChat(c({platform:{kind:'stacked'},fan:{subscriber:false}})),false);assert.equal(judgedChat(c({platform:{kind:'telegram'}})),false);
  assert.equal(judgedChat(c({platform:{kind:'stacked'},playground:{}})),false);});

test('KPIs judge on Stacked only: a Telegram buyer moves no rate and is shown apart; flagged chats are counted apart',()=>{const s=base();try{
  chat(s,'st');msg(s,'st','fan',NOW-20*D);
  chat(s,'tg',{kind:'telegram'});msg(s,'tg','fan',NOW-20*D);const a=msg(s,'tg','ai',NOW-20*D+60_000);s.put('purchase','pt',{messageId:a,conversationId:'tg',price:30,at:NOW-20*D+H,simulated:false},'m');
  chat(s,'ns',{sub:false});msg(s,'ns','fan',NOW-20*D);
  const k=kpis(s,'m',NOW);assert.equal(k.fans.chatted,1);assert.equal(k.firstPpv.n,0);assert.equal(k.ppvUsd,0);
  assert.equal(k.other.telegram.chatted,1);assert.equal(k.other.telegram.buyers,1);assert.equal(k.other.telegram.ppvUsd,30);assert.equal(k.other.flaggedStacked,1);
  const sum=writeSummary(s,'m',NOW);assert.equal(sum.fans.chatted,1);assert.equal(sum.fanRows.length,1);assert.equal(sum.other.telegram.chatted,1);
  assert.equal(fanRows(load(s,'m').filter(l=>judgedChat(l.conv)),NOW).length,1);}finally{s.close();}});

test('reply scoring ("bought within 48 h") and the learning report judge on Stacked only; Telegram kept apart',()=>{const s=base();try{
  const t=NOW-2*H;chat(s,'st');msg(s,'st','fan',t);msg(s,'st','ai',t+60_000);msg(s,'st','fan',t+5*60_000);
  chat(s,'tg',{kind:'telegram'});msg(s,'tg','fan',t);const a=msg(s,'tg','ai',t+60_000);
  s.put('conversation','tg',{...s.get<any>('conversation','tg'),state:{offers:[{id:'o',messageId:a,price:30,status:'unlocked',sentAt:t+60_000,resolvedAt:t+H,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}]}},'m');
  const sc=scoreReplies(s,'m',NOW-D,NOW);assert.deepEqual(sc.map(x=>x.platform).sort(),['stacked','telegram']);
  const w=thisWeek(s,NOW);assert.equal(w.scored,1);assert.equal(w.scoredOther,1);
  const r=learningReport(s,{days:7,now:NOW});assert.equal(r.replies,1);assert.equal(r.offers,0);assert.equal(r.other.replies,1);assert.equal(r.other.sold,1);}finally{s.close();}});

// 4 · Doctor, outside events first
test('doctor: fixed order, outside events first; says in plain words when the bot has not replied on a usable Stacked chat and where its replies went',()=>{const s=base();try{
  s.put('meta','stacked',{lastPollAt:NOW-60_000,liveSend:true},'');
  chat(s,'ok');msg(s,'ok','fan',NOW-47*D-H);msg(s,'ok','ai',NOW-47*D);
  chat(s,'ns',{sub:false});for(let i=0;i<5;i++){msg(s,'ns','fan',NOW-3*D+i*H);msg(s,'ns','ai',NOW-3*D+i*H+60_000);}
  const d=outsideFirst(s,'m',NOW);
  assert.deepEqual(d.steps.map(x=>x.name),['Outside events','Never worked or sudden drop','Upstream before downstream','Each layer']);
  assert.equal(d.steps[0].status,'red');assert.match(d.headline,/last reply on a usable Stacked chat was 47 days ago/);assert.match(d.headline,/5 .*flagged/);
  assert.match(d.steps[1].facts.join(' '),/never/i);assert.ok(!JSON.stringify(d).includes(TEXT));}finally{s.close();}});

test('doctor: a stale Stacked sync turns outside events red; fresh sync and a recent reply keep it clear',()=>{const s=base();try{
  chat(s,'ok');msg(s,'ok','fan',NOW-2*H);msg(s,'ok','ai',NOW-2*H+60_000);
  s.put('meta','stacked',{lastPollAt:NOW-2*H,liveSend:true},'');assert.equal(outsideFirst(s,'m',NOW).steps[0].status,'red');
  s.put('meta','stacked',{lastPollAt:NOW-60_000,liveSend:true},'');assert.notEqual(outsideFirst(s,'m',NOW).steps[0].status,'red');}finally{s.close();}});

test('weekly review data carries the doctor and the Telegram numbers apart, and no message text',()=>{const s=base();try{
  s.put('meta','stacked',{lastPollAt:NOW,liveSend:true},'');chat(s,'ok');msg(s,'ok','fan',NOW-D);chat(s,'tg',{kind:'telegram'});msg(s,'tg','fan',NOW-D);
  const w:any=weekly(s,'m',NOW);assert.ok(w.doctor&&w.doctor.steps.length===4);assert.equal(w.kpis.other.telegram.chatted,1);assert.equal(w.kpis.fans.chatted,1);
  assert.ok(!JSON.stringify(w).includes(TEXT));}finally{s.close();}});
