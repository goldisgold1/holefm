// FIX1201b #2 (Vincent, Dec 1: "keep it turn off [Telegram in learning] ... sometimes i sell to telegram tho for whales obviously, and i
// can tick which one get feed into training cause i chat a lot with fans and it can learn a thing or two in it"). One rule in one place
// (attribution.learnsFrom): every learning part reads judged Stacked chats as before, plus a Telegram chat the owner ticked (the chat's
// `learn` setting). Judging (rates, KPIs) stays Stacked only. Only the owner sets or clears the tick. Every line of chat is invented.
import test from 'node:test';
import assert from 'node:assert/strict';
import Fastify from 'fastify';
import {Store} from '../server/store.ts';
import {judgedChat,learnsFrom} from '../server/chat-loop/attribution.ts';
import {autoAdd} from '../server/chat-loop/auto-add.ts';
import {humanLines,feedShift} from '../server/chat-loop/takeover-learn.ts';
import {humanExamples} from '../server/chat-loop/human-bank.ts';
import {testSet,heldOut} from '../server/chat-loop/gate.ts';
import {learnLive,liveExamples} from '../server/live-learning.ts';
import {weekStart} from '../server/learn-cycle.ts';
import {applyOldQueue} from '../server/chat-loop/weekly.ts';
import {chatLoopRoutes} from '../server/chat-loop/routes.ts';

type Kind='stacked'|'telegram';
const M=60_000,H=60*M,T=Date.UTC(2026,10,5,20);
const conv=(s:Store,id:string,kind:Kind,extra:Record<string,unknown>={})=>
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{turns:3,offers:[]},revision:4,controlEpoch:2,mode:'auto',paused:false,takeover:false,
    platform:{kind,linkedAt:1,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`},...extra},'m');
/** The owner's tick, as the route stores it: a setting on the chat itself. */
const tick=(s:Store,id:string,on=true)=>{const {learn:_l,...c}=s.get<any>('conversation',id);s.put('conversation',id,on?{...c,learn:true}:c,'m');};
const msg=(s:Store,c:string,id:string,role:'fan'|'ai'|'human',at:number,content:string,extra:Record<string,unknown>={})=>
  s.put('message',id,{id,conversationId:c,role,content,at,status:'sent',...(role==='ai'?{jobId:`${id}-j`,platformStatus:'sent'}:{}),...extra},'m');
/** A conversation id the gate does (true) or does not (false) hold out, so no test depends on the hash by luck. */
const idWith=(prefix:string,held:boolean)=>{for(let i=0;;i++){const id=`${prefix}${i}`;if(heldOut(id)===held)return id;}};
const hers=(s:Store,n:number)=>s.put('playbook','m',{key:'k',examples:Array.from({length:n},(_,i)=>({step:'rapport',heat:0,fan:['hi'],her:[`her own ${i}`],worked:0.5})),shapes:{}},'m');
const pass=async()=>({passed:true,score:1,baseline:0.5,n:30,flagsFailed:[]});

test('one rule: a judged Stacked chat learns; a Telegram chat only once ticked; never Playground; the tick never makes a chat judged',()=>{
  const stacked={fan:{name:'Fan'},platform:{kind:'stacked'}} as any,telegram={fan:{name:'Fan'},platform:{kind:'telegram'}} as any;
  assert.equal(learnsFrom(stacked),true,'Stacked: today\'s rule');
  assert.equal(learnsFrom(telegram),false,'Telegram: off by default');
  assert.equal(learnsFrom({...telegram,learn:true}),true,'Telegram: on once ticked');
  assert.equal(learnsFrom({...telegram,learn:true,playground:{placeholders:false}}),false,'Playground never');
  assert.equal(learnsFrom({...stacked,fan:{name:'Fan',subscriber:false},learn:true}),false,'a flagged Stacked test fan stays out: the tick is for Telegram');
  assert.equal(judgedChat({...telegram,learn:true}),false,'judging (rates, KPIs) stays Stacked only');
});

// ---- auto-add (her bank of the bot's best lines) ----
const now=Date.now(),t0=Math.max(weekStart(now)+1000,now-H);
function scoredReply(s:Store,id:string,kind:Kind,line:string){
  conv(s,id,kind);msg(s,id,`${id}-f1`,'fan',t0,'hey whats up');
  s.put('job',`${id}-a1-j`,{id:`${id}-a1-j`,conversationId:id,kind:'reply',status:'sent',createdAt:t0+1000,decision:{stage:'rapport',beat:'rapport'}},'m');
  msg(s,id,`${id}-a1`,'ai',t0+2000,line);
  msg(s,id,`${id}-f2`,'fan',t0+M,'not much just chilling at home after work, u?');
}
test('auto-add: a good bot line on a ticked Telegram chat joins her bank; the same on an unticked one does not',async()=>{const s=new Store(':memory:');try{
  hers(s,50);
  scoredReply(s,'tgon','telegram','heyy cutie i was literally just thinking about u haha wbu');tick(s,'tgon');
  scoredReply(s,'tgoff','telegram','omg hii just got back from the gym lol what are u up to');
  assert.equal((await autoAdd(s,'m',now,pass)).added,1);
  assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['loop:tgon']);}finally{s.close();}});

// ---- takeover-learn (lines people typed) ----
function shiftChat(s:Store,prefix:string,line:string){
  const id=idWith(prefix,false);conv(s,id,'telegram');msg(s,id,`${id}-0`,'fan',T,'hey');msg(s,id,`${id}-1`,'human',T+M,line);return id;}
test('people\'s lines: a ticked Telegram chat gives its lines to her bank through the shift feed; an unticked one gives none',async()=>{const s=new Store(':memory:');try{
  s.put('playbook','m',{key:'k',examples:[{step:'chat',heat:0,fan:['hi'],her:['heyy lol whats up'],worked:0.5}],shapes:{}},'m');
  const on=shiftChat(s,'on-','hiii how was ur day?'),off=shiftChat(s,'off-','omg stop ur so funny wyd later');tick(s,on);
  assert.equal(humanLines(s,s.get<any>('conversation',on),T+H).length,1,'ticked: its line');
  assert.equal(humanLines(s,s.get<any>('conversation',off),T+H).length,0,'unticked: none');
  const r=await feedShift(s,'m',T-M,T+5*M,T+H);
  assert.equal(r.lines,1);assert.deepEqual(r.readable,{stacked:0,telegram:1});
  assert.deepEqual(humanExamples(s,'m').map(e=>e.chat),[`human:${on}`]);}finally{s.close();}});

test('a ticked Telegram chat still gives no "bot vs you" pair: those pairs judge her (the blind human-score KPI), and judging stays Stacked',async()=>{const s=new Store(':memory:');try{
  const tg=idWith('tgp-',false);conv(s,tg,'telegram');tick(s,tg);msg(s,tg,`${tg}-0`,'fan',T,'hey');
  msg(s,tg,`${tg}-1`,'ai',T+M,'Hello, how are you today?',{platformStatus:'cancelled'});msg(s,tg,`${tg}-2`,'human',T+3*M,'heyy wyd');
  const r=await feedShift(s,'m',T-M,T+10*M,T+H);
  assert.equal(r.lines,1,'its line is learned');assert.equal(r.pairs,0,'no pair');assert.equal(s.all('chat_pair_draft','m').length,0);}finally{s.close();}});

// ---- the gate's test set ----
test('test set: a held-out ticked Telegram chat adds its moment; once unticked the moment is out of use again but kept on record',()=>{const s=new Store(':memory:');try{
  const on=idWith('hon-',true),off=idWith('hoff-',true);
  for(const id of [on,off]){conv(s,id,'telegram');msg(s,id,`${id}-0`,'fan',T,'hey u');msg(s,id,`${id}-1`,'human',T+M,'heyy whats up');}
  tick(s,on);
  const real=()=>testSet(s,'m').filter(m=>m.source==='real').map(m=>m.id);
  assert.ok(real().some(id=>id.startsWith(`real:${on}:`)),'ticked: in');
  assert.ok(!real().some(id=>id.startsWith(`real:${off}:`)),'unticked: out');
  tick(s,on,false);
  assert.ok(!real().some(id=>id.startsWith(`real:${on}:`)),'untick: out of use again');
  assert.ok(s.get<any>('chat_testset','m').moments.some((m:any)=>m.id.startsWith(`real:${on}:`)),'kept on record (append-only set)');}finally{s.close();}});

// ---- live learning from resolved offers ----
function resolvedDrop(s:Store,id:string){
  const at=Date.now()-2*H;conv(s,id,'telegram');
  msg(s,id,`${id}-0`,'fan',at,'show me something');
  s.put('job',`${id}-1-j`,{id:`${id}-1-j`,conversationId:id,kind:'reply',status:'sent',createdAt:at+M,decision:{stage:'offer',beat:'drop',reasons:[]}},'m');
  msg(s,id,`${id}-1`,'ai',at+M,'made this just for u',{offer:{price:20,media:[]}});
  const c=s.get<any>('conversation',id);
  c.state.offers=[{id:`o-${id}`,messageId:`${id}-1`,price:20,status:'unpurchased',sentAt:at+M,resolvedAt:at+H,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}];
  s.put('conversation',id,c,'m');
}
test('live learning: a resolved offer on a ticked Telegram chat teaches; the same unticked teaches nothing',()=>{const s=new Store(':memory:');try{
  resolvedDrop(s,'tgoff');assert.equal(learnLive(s,s.get<any>('conversation','tgoff'),Date.now()),0);
  resolvedDrop(s,'tgon');tick(s,'tgon');assert.equal(learnLive(s,s.get<any>('conversation','tgon'),Date.now()),1);
  assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['live:tgon']);}finally{s.close();}});

// ---- the old approval queue ----
test('old queue: an approved line from a ticked Telegram chat joins her bank; one from an unticked Telegram chat is skipped',async()=>{const s=new Store(':memory:');try{
  hers(s,50);conv(s,'tgon','telegram');tick(s,'tgon');conv(s,'tgoff','telegram');
  const row=(c:string,line:string)=>({id:`${c}-j`,jobId:`${c}-j`,conversationId:c,creatorId:'m',step:'rapport',fan:['hey'],her:[line],score:0.9,at:T,heat:0,liked:false,platform:'telegram',week:0,status:'pending'});
  const items=[row('tgon','omg hii just got back from the gym lol'),row('tgoff','heyy cutie i was literally just thinking about u')];
  for(const q of items)s.put('learn_queue',q.id,q,'m');
  const r=await applyOldQueue(s,{id:'p1',creatorId:'m',kind:'old_queue'} as any,items as any,T);
  assert.equal(r?.added,1);assert.deepEqual(liveExamples(s,'m').map(e=>e.chat),['queue:tgon']);
  assert.equal(s.get<any>('learn_queue','tgon-j').status,'approved');assert.equal(s.get<any>('learn_queue','tgoff-j').status,'skipped');}finally{s.close();}});

// ---- the owner's route ----
test('the tick: only the owner sets and clears it, on a Telegram chat only; the chat\'s other settings and any reply being written are untouched',async()=>{
  const s=new Store(':memory:');s.put('user','own',{id:'own',role:'owner'});s.put('user','mem',{id:'mem',role:'member'});
  conv(s,'tg','telegram');conv(s,'st','stacked');conv(s,'pg','telegram',{playground:{placeholders:false}});
  const app=Fastify();chatLoopRoutes(s,app as any,(req:any)=>({id:String(req.headers['x-user']??'')}));await app.ready();
  const put=(who:string,id:string,payload:unknown)=>app.inject({method:'PUT',url:`/api/chat-loop/learn/${id}`,headers:{'x-user':who},payload:payload as any});
  try{
    assert.equal((await put('mem','tg',{learn:true})).statusCode,403,'a member is refused');assert.equal(s.get<any>('conversation','tg').learn,undefined);
    const on=await put('own','tg',{learn:true});assert.equal(on.statusCode,200);assert.deepEqual(on.json(),{conversationId:'tg',learn:true});
    const c=s.get<any>('conversation','tg');assert.equal(c.learn,true);
    assert.deepEqual([c.revision,c.controlEpoch,c.mode,c.paused,c.takeover],[4,2,'auto',false,false],'no revision or control change, so no reply in progress is cancelled');
    assert.ok(s.all<any>('audit').some(a=>a.action==='chat_learn_tick'&&a.conversationId==='tg'&&a.learn===true&&a.by==='own'));
    const off=await put('own','tg',{learn:false});assert.equal(off.statusCode,200);assert.equal('learn' in s.get<any>('conversation','tg'),false,'cleared');
    assert.equal((await put('own','st',{learn:true})).statusCode,409,'Stacked chats learn by the judged rule');assert.equal(s.get<any>('conversation','st').learn,undefined);
    assert.equal((await put('own','pg',{learn:true})).statusCode,409,'never a Playground chat');
    assert.equal((await put('own','nope',{learn:true})).statusCode,404);
    assert.equal((await put('own','tg',{learn:'yes'})).statusCode,400);
  }finally{await app.close();s.close();}});
