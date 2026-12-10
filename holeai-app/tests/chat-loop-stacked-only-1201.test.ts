// FIX1201 #1 (owner rule, Nov 29: Telegram chats are low conversion and include test fans, so they never mix into judging or
// learning). Every learning part takes judged Stacked chats only (attribution.judgedChat): the bot's best lines (auto-add.ts), the
// lines people typed on a shift (takeover-learn.ts), the frozen test set (gate.ts), and live learning from resolved offers
// (live-learning.ts, the fourth part found while checking the first three). Every line of chat below is invented.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {autoAdd} from '../server/chat-loop/auto-add.ts';
import {humanLines,feedShift} from '../server/chat-loop/takeover-learn.ts';
import {humanExamples} from '../server/chat-loop/human-bank.ts';
import {testSet,heldOut} from '../server/chat-loop/gate.ts';
import {learnLive,liveExamples} from '../server/live-learning.ts';
import {weekStart} from '../server/learn-cycle.ts';
import {applyOldQueue} from '../server/chat-loop/weekly.ts';

type Kind='stacked'|'telegram';
const M=60_000,H=60*M;
const conv=(s:Store,id:string,kind:Kind,extra:Record<string,unknown>={})=>
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{turns:3,offers:[]},takeover:false,platform:{kind,linkedAt:1,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`},...extra},'m');
const msg=(s:Store,c:string,id:string,role:'fan'|'ai'|'human',at:number,content:string,extra:Record<string,unknown>={})=>
  s.put('message',id,{id,conversationId:c,role,content,at,status:'sent',...(role==='ai'?{jobId:`${id}-j`,platformStatus:'sent'}:{}),...extra},'m');
/** A conversation id the gate does (true) or does not (false) hold out, so the test never depends on the hash by luck. */
const idWith=(prefix:string,held:boolean)=>{for(let i=0;;i++){const id=`${prefix}${i}`;if(heldOut(id)===held)return id;}};
const hers=(s:Store,n:number)=>s.put('playbook','m',{key:'k',examples:Array.from({length:n},(_,i)=>({step:'rapport',heat:0,fan:['hi'],her:[`her own ${i}`],worked:0.5})),shapes:{}},'m');
const pass=async()=>({passed:true,score:1,baseline:0.5,n:30,flagsFailed:[]});

// ---- auto-add (her bank of the bot's best lines) ----
const now=Date.now(),t0=Math.max(weekStart(now)+1000,now-H);
function scoredReply(s:Store,id:string,kind:Kind,line:string){
  conv(s,id,kind);msg(s,id,`${id}-f1`,'fan',t0,'hey whats up');
  s.put('job',`${id}-a1-j`,{id:`${id}-a1-j`,conversationId:id,kind:'reply',status:'sent',createdAt:t0+1000,decision:{stage:'rapport',beat:'rapport'}},'m');
  msg(s,id,`${id}-a1`,'ai',t0+2000,line);
  msg(s,id,`${id}-f2`,'fan',t0+M,'not much just chilling at home after work, u?');
}
test('auto-add: a good bot line on a Telegram chat never joins her bank; the same on Stacked does',async()=>{const s=new Store(':memory:');try{
  hers(s,50);
  scoredReply(s,'st','stacked','omg hii just got back from the gym lol what are u up to');
  scoredReply(s,'tg','telegram','heyy cutie i was literally just thinking about u haha wbu');
  const r=await autoAdd(s,'m',now,pass);
  assert.equal(r.added,1);
  assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['loop:st']);}finally{s.close();}});

test('auto-add: a Stacked chat flagged non-subscriber (a test fan) is not learned from either',async()=>{const s=new Store(':memory:');try{
  hers(s,50);scoredReply(s,'ns','stacked','omg hii just got back from the gym lol what are u up to');
  s.put('conversation','ns',{...s.get<any>('conversation','ns'),fan:{name:'Fan',subscriber:false}},'m');
  assert.equal((await autoAdd(s,'m',now,pass)).added,0);}finally{s.close();}});

// ---- takeover-learn (lines people typed) ----
const T=Date.UTC(2026,10,5,20);
function shiftChat(s:Store,kind:Kind,line:string,extra:Record<string,unknown>={}){
  const id=idWith(`${kind}-`,false);conv(s,id,kind,extra);msg(s,id,`${id}-0`,'fan',T,'hey');msg(s,id,`${id}-1`,'human',T+M,line);return id;}
test('people\'s lines: a Telegram chat gives none; a Stacked chat does; the shift feed reads Stacked only',async()=>{const s=new Store(':memory:');try{
  s.put('playbook','m',{key:'k',examples:[{step:'chat',heat:0,fan:['hi'],her:['heyy lol whats up'],worked:0.5}],shapes:{}},'m');
  const st=shiftChat(s,'stacked','heyy wyd lol'),tg=shiftChat(s,'telegram','hiii how was ur day?');
  assert.equal(humanLines(s,s.get<any>('conversation',tg),T+H).length,0,'Telegram: no lines');
  assert.equal(humanLines(s,s.get<any>('conversation',st),T+H).length,1,'Stacked: its line');
  const r=await feedShift(s,'m',T-M,T+5*M,T+H);
  assert.equal(r.lines,1);assert.deepEqual(r.readable,{stacked:1,telegram:0});
  assert.deepEqual(humanExamples(s,'m').map(e=>e.platform),['stacked']);
  assert.ok(!humanExamples(s,'m').some(e=>e.her.includes('hiii how was ur day?')));}finally{s.close();}});

test('people\'s lines: a flagged non-subscriber Stacked chat gives none, and no "bot vs you" pair is taken from Telegram',async()=>{const s=new Store(':memory:');try{
  const ns=shiftChat(s,'stacked','heyy wyd lol',{fan:{name:'Fan',subscriber:false}});
  assert.equal(humanLines(s,s.get<any>('conversation',ns),T+H).length,0);
  const tg=idWith('tgp-',false);conv(s,tg,'telegram');msg(s,tg,`${tg}-0`,'fan',T,'hey');
  msg(s,tg,`${tg}-1`,'ai',T+M,'Hello, how are you today?',{platformStatus:'cancelled'});msg(s,tg,`${tg}-2`,'human',T+3*M,'heyy wyd');
  const r=await feedShift(s,'m',T-M,T+10*M,T+H);assert.equal(r.pairs,0);assert.equal(s.all('chat_pair_draft','m').length,0);}finally{s.close();}});

// ---- the gate's test set ----
test('test set: a held-out Telegram chat adds no moment; a held-out Stacked chat does',()=>{const s=new Store(':memory:');try{
  const st=idWith('hst-',true),tg=idWith('htg-',true);
  for(const [id,kind] of [[st,'stacked'],[tg,'telegram']] as const){conv(s,id,kind);msg(s,id,`${id}-0`,'fan',T,'hey u');msg(s,id,`${id}-1`,'human',T+M,'heyy whats up');}
  const real=testSet(s,'m').filter(m=>m.source==='real').map(m=>m.id);
  assert.ok(real.some(id=>id.startsWith(`real:${st}:`)),'Stacked moment in');
  assert.ok(!real.some(id=>id.startsWith(`real:${tg}:`)),'Telegram moment out');
  assert.ok(!s.get<any>('chat_testset','m').moments.some((m:any)=>m.id.startsWith(`real:${tg}:`)),'not stored either, so it never takes a place under the 200 cap');}finally{s.close();}});

test('test set: a Telegram moment already stored before the fix is never used again, and is not deleted',()=>{const s=new Store(':memory:');try{
  const tg=idWith('old-',true);conv(s,tg,'telegram');
  s.put('chat_testset','m',{moments:[{id:`real:${tg}:x1`,creatorId:'m',source:'real',context:[{role:'fan',text:'hey'}],hers:['heyy']}]},'m');
  assert.ok(!testSet(s,'m').some(m=>m.id===`real:${tg}:x1`));
  assert.ok(s.get<any>('chat_testset','m').moments.some((m:any)=>m.id===`real:${tg}:x1`),'kept on record (append-only set)');}finally{s.close();}});

test('test set: a flag the owner raised stays in the set whatever the chat (a safety check, not fan data)',()=>{const s=new Store(':memory:');try{
  s.put('qa_feedback','f1',{id:'f1',conversationId:'tg',creatorId:'m',jobId:'j',kind:'flag',tags:[],at:1,snapshot:{bubbles:['buy now']}},'m');
  assert.ok(testSet(s,'m').some(m=>m.id==='flag:f1'));}finally{s.close();}});

// ---- live learning from resolved offers ----
function resolvedDrop(s:Store,id:string,kind:Kind){
  const at=Date.now()-2*H;conv(s,id,kind);
  msg(s,id,`${id}-0`,'fan',at,'show me something');
  s.put('job',`${id}-1-j`,{id:`${id}-1-j`,conversationId:id,kind:'reply',status:'sent',createdAt:at+M,decision:{stage:'offer',beat:'drop',reasons:[]}},'m');
  msg(s,id,`${id}-1`,'ai',at+M,'made this just for u',{offer:{price:20,media:[]}});
  const c=s.get<any>('conversation',id);
  c.state.offers=[{id:`o-${id}`,messageId:`${id}-1`,price:20,status:'unpurchased',sentAt:at+M,resolvedAt:at+H,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}];
  s.put('conversation',id,c,'m');return c;
}
test('live learning: a resolved offer on Telegram teaches nothing; the same on Stacked does',()=>{const s=new Store(':memory:');try{
  assert.equal(learnLive(s,resolvedDrop(s,'tg','telegram'),Date.now()),0);assert.equal(liveExamples(s,'m').length,0);
  assert.equal(learnLive(s,resolvedDrop(s,'st','stacked'),Date.now()),1);assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['live:st']);}finally{s.close();}});

// ---- the old approval queue (review round: the fifth way into her bank) ----
// Its rows were filled before any platform rule, so the chat itself is checked, never the row's own platform tag.
test('old queue: an approved line from a Telegram or test-fan chat never joins her bank and is skipped; a Stacked one joins',async()=>{const s=new Store(':memory:');try{
  hers(s,50);conv(s,'st','stacked');conv(s,'tg','telegram');conv(s,'ns','stacked',{fan:{name:'Fan',subscriber:false}});
  const row=(c:string,line:string)=>({id:`${c}-j`,jobId:`${c}-j`,conversationId:c,creatorId:'m',step:'rapport',fan:['hey'],her:[line],score:0.9,at:T,heat:0,liked:false,platform:'stacked',week:0,status:'pending'});
  const items=[row('st','omg hii just got back from the gym lol'),row('tg','heyy cutie i was literally just thinking about u'),row('ns','haha stop it ur so cute wbu')];
  for(const q of items)s.put('learn_queue',q.id,q,'m');
  const r=await applyOldQueue(s,{id:'p1',creatorId:'m',kind:'old_queue'} as any,items as any,T);
  assert.equal(r?.added,1);assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['queue:st']);
  assert.equal(s.get<any>('learn_queue','tg-j').status,'skipped');assert.equal(s.get<any>('learn_queue','ns-j').status,'skipped');
  assert.equal(s.get<any>('learn_queue','st-j').status,'approved');}finally{s.close();}});
