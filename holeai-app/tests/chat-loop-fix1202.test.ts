// FIX1202 (Part 14 finish list, Dec 2). Every line of chat here is invented; counts only.
//  C-CB04 (decision A25, Vincent Dec 1 "keep it turn off [Telegram in learning] ... i can tick which one get feed into training"):
//    Telegram chats stay out of her learning when it READS (nothing deleted); judging (rates, the doctor, the human score) is Stacked only.
//  C-CB03 (guru SOP, Vincent Nov 30 "she can change her aggressiveness and the other dials"): the question-at-the-end dial is a trial
//    dial; her opener is a prompt she can trial on a share of new fans; the doctor checks each whale was handed to a person.
//  H20 (guru: lifetime value over rinsing): lifetime $ per fan type next to the 30-day number, and a dial trial never keeps a value
//    that lowers it.
//  C-CB02: a reply a restart cut off is retried or told (never silently lost); a second thought that would be dropped is never
//    scheduled; "dollars she sold alone today" with a zero alarm in the counts-only summary.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {liveExamplesOf,LIVE_KIND} from '../server/live-learning.ts';
import {humanExamplesOf,HUMAN_KIND} from '../server/chat-loop/human-bank.ts';
import {styleStats,botAsks} from '../server/chat-loop/human-score.ts';
import {lostChats,outsideFirst} from '../server/chat-loop/doctor.ts';
import {refreshQueue,queueOf,flagGroups,weekStart} from '../server/learn-cycle.ts';
import {startDialTrial,currentValue,TRIAL_DIALS,keepTrial} from '../server/chat-loop/dial-trials.ts';
import {effectiveFor,setDialTrials} from '../server/rules.ts';
import {slowOf} from '../server/chat-loop/slow.ts';
import {load} from '../server/chat-loop/scoreboard.ts';
import {writeSummary,learnedByChannel} from '../server/chat-loop/summary.ts';
import {weekly} from '../server/chat-loop/weekly.ts';
import {writerSystem,styleProfile,writerOpener} from '../server/writer.ts';
import {thoughtWorthSending} from '../server/pipeline.ts';
import {startExperiment,stopExperiment,replyFan,bucketOf,listPrompts} from '../server/prompts.ts';
import {learningReport} from '../server/learning.ts';
import {replayBrain} from '../server/brain.ts';
import {restartSweep,RETRY_KIND} from '../server/reply-retry.ts';
import {INITIAL_CONFIG} from '../shared/types.ts';

type Kind='stacked'|'telegram';
const M=60_000,H=60*M,DAY=24*H;
const conv=(s:Store,id:string,kind:Kind,extra:Record<string,unknown>={})=>
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan',lists:[]},state:{turns:3,offers:[]},revision:4,controlEpoch:2,mode:'auto',paused:false,takeover:false,
    platform:{kind,linkedAt:1,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`},...extra},'m');
const msg=(s:Store,c:string,id:string,role:'fan'|'ai'|'human',at:number,content:string,extra:Record<string,unknown>={})=>
  s.put('message',id,{id,conversationId:c,role,content,at,status:'sent',...(role==='ai'?{jobId:`${id}-j`,platformStatus:'sent'}:{}),...extra},'m');
const creator=(s:Store,config:Record<string,unknown>={})=>s.put('creator','m',{id:'m',name:'Her',platform:'Local',revision:1,config:{...INITIAL_CONFIG,...config}},'m');

// ---------------- C-CB04: Telegram out of her learning when it reads ----------------
test('C-CB04: her bank of the bot\'s lines skips a line from an unticked Telegram chat, keeps Stacked and a ticked Telegram chat',()=>{const s=new Store(':memory:');try{
  conv(s,'st','stacked');conv(s,'tg','telegram');conv(s,'tgon','telegram',{learn:true});
  const ex=(chat:string,i:number)=>({live:true,key:`k${i}`,at:i,step:'rapport',heat:0,fan:['hi'],her:[`line ${i}`],worked:0.9,chat});
  s.put(LIVE_KIND,'m',{examples:[ex('live:st',1),ex('live:tg',2),ex('loop:tgon',3),ex('queue:tg',4),ex('loop:gone',5)]},'m');
  assert.deepEqual(liveExamplesOf(s,'m').map(e=>e.chat),['live:st','loop:tgon','loop:gone'],'unticked Telegram lines are skipped, nothing deleted');
  assert.equal(s.get<any>(LIVE_KIND,'m').examples.length,5,'the stored bank is untouched');
}finally{s.close();}});
test('C-CB04: lines people typed in an unticked Telegram chat are not shown to the writer; ticked and Stacked ones are',()=>{const s=new Store(':memory:');try{
  conv(s,'st','stacked');conv(s,'tg','telegram');conv(s,'tgon','telegram',{learn:true});
  const ex=(id:string,platform:Kind,i:number)=>({key:`human:${i}`,at:i,step:'rapport',heat:0,fan:['hi'],her:[`typed ${i}`],worked:0.8,chat:`human:${id}`,afterAiSale:false,platform});
  s.put(HUMAN_KIND,'m',{examples:[ex('st','stacked',1),ex('tg','telegram',2),ex('tgon','telegram',3)]},'m');
  assert.deepEqual(humanExamplesOf(s,'m').map(e=>e.her[0]),['typed 1','typed 3']);
}finally{s.close();}});
test('C-CB04: the human score (style, "are you a bot") reads Stacked chats only',()=>{const s=new Store(':memory:');try{
  conv(s,'st','stacked');conv(s,'tg','telegram');
  msg(s,'st','s1','fan',1000,'hey');msg(s,'tg','t1','fan',1000,'are u a bot');msg(s,'tg','t2','ai',2000,'Hello There.');
  assert.deepEqual([botAsks(s,'m',5000).asks,botAsks(s,'m',5000).fanMsgs],[0,1],'his Telegram messages are not counted');
}finally{s.close();}});
test('C-CB04: lost chats are tagged on judged Stacked chats only (the doctor and the code-change trigger read them)',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,1);conv(s,'st','stacked');conv(s,'tg','telegram');
  for(const c of ['st','tg']){msg(s,c,`${c}-f`,'fan',now-20*DAY,'hey');msg(s,c,`${c}-a`,'ai',now-20*DAY+M,'hii');}
  s.put('chat_lost','tg',{conversationId:'tg',creatorId:'m',tag:'rapport_stall',layer:'Writer',diedAt:now-20*DAY,path:'ai',lostUsd:0,fanMsgs:1},'m');
  assert.deepEqual(lostChats(s,'m',now).map(l=>l.conversationId),['st']);
  assert.deepEqual(s.all<any>('chat_lost','m').map(l=>l.conversationId),['st'],'a stale Telegram row (a derived count) is cleared');
}finally{s.close();}});
test('C-CB04: the old approval queue takes no reply from an unticked Telegram chat; flags per 100 replies count Stacked flags only',()=>{const s=new Store(':memory:');try{
  const now=Date.now(),t0=Math.max(weekStart(now)+1000,now-H);
  for(const [id,kind,line] of [['st','stacked','heyy i was literally just thinking about u haha wbu'],['tg','telegram','omg hii just got back from the gym lol what are u up to']] as [string,Kind,string][]){
    conv(s,id,kind);msg(s,id,`${id}-f1`,'fan',t0,'hey whats up');
    s.put('job',`${id}-a1-j`,{id:`${id}-a1-j`,conversationId:id,kind:'reply',status:'sent',createdAt:t0+1000,decision:{stage:'rapport',beat:'rapport'}},'m');
    msg(s,id,`${id}-a1`,'ai',t0+2000,line);
    msg(s,id,`${id}-f2`,'fan',t0+M,'not much just chilling at home after work, u?');
    s.put('qa_feedback',`${id}-fb`,{id:`${id}-fb`,creatorId:'m',conversationId:id,jobId:`${id}-other-j`,kind:'flag',tags:['Too long'],at:t0+2*M},'m');
  }
  refreshQueue(s,'m',now);
  assert.deepEqual(queueOf(s,'m').map(q=>q.conversationId),['st']);
  assert.equal(flagGroups(s,'m',t0-1,'judged').reduce((a,g)=>a+g.count,0),1,'judging reads Stacked flags only');
}finally{s.close();}});

// ---------------- C-CB03: question dial, opener trials, whale hand-off check ----------------
test('C-CB03: the question-at-the-end dial is a trial dial inside a fixed range; a trial arm gets it',()=>{const s=new Store(':memory:');try{
  assert.deepEqual(TRIAL_DIALS.askEnd,[0.1,0.6]);
  assert.equal(currentValue({} as any,'askEnd'),0.35);assert.equal(currentValue({askEnd:0.2} as any,'askEnd'),0.2);
  creator(s);s.put('meta','dial_trials_switch',{on:true});
  assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'askEnd',fanType:'style:gfe',value:0.9},1),/outside the fixed range/);
  assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'askEnd',fanType:'style:gfe',value:0.2},1),/not enough data yet/,'the A26 sample gate still holds');
  const c={id:'c',creatorId:'m',fan:{name:'F',lists:[]},state:{turns:3,offers:[]},platform:{kind:'stacked',fanUserId:'fx'}} as any;
  setDialTrials([{id:'t1',creatorId:'m',dial:'askEnd',fanType:'style:neutral',value:0.15,from:0.35,share:1,startedAt:0,status:'running'}]);
  try{assert.equal((effectiveFor({} as any,c) as any).askEnd,0.15);}finally{setDialTrials([]);}
}finally{s.close();}});
test('C-CB03: her opener is a prompt with an empty default (nothing changes until a trial); a trial shows it to its share of new fans',()=>{const s=new Store(':memory:');try{
  assert.equal(listPrompts().find(p=>p.id==='writer.opener')?.default,'');
  const brain=replayBrain([{id:'m',conversationId:'c',role:'fan',content:'hey',at:1,status:'received'} as any]);
  const sys=()=>writerSystem({creatorName:'Luna',config:{...INITIAL_CONFIG},decision:{stage:'rapport',beat:'warm_up',reasons:[],heatCeiling:2},brain,fanAddress:'babe',facts:[],profile:styleProfile(['hey u']),examples:[],playbook:{},catalogPreview:[],recentLines:[]} as any);
  assert.doesNotMatch(sys(),/OPENER-TRIAL/,'no trial: her prompt is unchanged');
  startExperiment(s,'writer.opener','OPENER-TRIAL: open with a playful tease about his name',0.5);
  try{
    let inSeed='',outSeed='';for(let i=0;!inSeed||!outSeed;i++){const b=bucketOf(`f${i}`,'writer.opener');if(b<0.5&&!inSeed)inSeed=`f${i}`;if(b>=0.5&&!outSeed)outSeed=`f${i}`;}
    const run=(seed:string)=>{const used=new Set<string>();const text=replyFan.run({seed,used},sys);return {text,used:[...used]};};
    const a=run(inSeed),b=run(outSeed);
    assert.match(a.text,/OPENER-TRIAL/);assert.ok(a.used.includes('writer.opener'));
    assert.doesNotMatch(b.text,/OPENER-TRIAL/);assert.ok(b.used.includes('writer.opener~base'),'the rest arm is marked, so only openers are compared');
  }finally{stopExperiment(s,'writer.opener');}
}finally{s.close();}});
test('C-CB03: an opener trial is judged on openers only (the rest arm is the openers outside the trial, not every reply)',()=>{const s=new Store(':memory:');try{
  startExperiment(s,'writer.opener','OPENER-TRIAL',0.5);const T=Date.now()+1000;
  try{
    const reply=(id:string,variants:string[],answered:boolean)=>{conv(s,id,'stacked');msg(s,id,`${id}-f`,'fan',T,'hey');
      s.put('job',`${id}-a-j`,{id:`${id}-a-j`,conversationId:id,kind:'reply',status:'sent',createdAt:T+1000,variants,decision:{stage:'rapport'}},'m');
      msg(s,id,`${id}-a`,'ai',T+2000,'hii');if(answered)msg(s,id,`${id}-f2`,'fan',T+3*M,'lol');};
    reply('a',['writer.opener'],true);reply('b',['writer.opener~base'],false);reply('c',[],true);reply('d',[],true);
    const e=learningReport(s,{days:2,now:T+H}).experiments.find(x=>x.id==='writer.opener')!;
    assert.equal(e.tried.replies,1);assert.equal(e.rest.replies,1,'replies that never read the opener prompt are left out');
  }finally{stopExperiment(s,'writer.opener');}
}finally{s.close();}});
test('C-CB03: the doctor checks each whale on a usable Stacked chat was handed to a person (counts and ids only)',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,1);creator(s,{humanChatters:true});s.put('meta','stacked',{lastPollAt:now});
  conv(s,'w1','stacked',{fan:{name:'F',lists:[],spentUsd:250}});conv(s,'w2','stacked',{fan:{name:'F',lists:[],spentUsd:300}});conv(s,'r1','stacked',{fan:{name:'F',lists:[],spentUsd:40}});
  for(const c of ['w1','w2','r1']){msg(s,c,`${c}-f`,'fan',now-2*DAY,'hey');msg(s,c,`${c}-a`,'ai',now-2*DAY+M,'hii');}
  msg(s,'w2','w2-h','human',now-DAY,'hey babe its me');
  const d=outsideFirst(s,'m',now),step=d.steps.find(x=>x.name==='Each layer')!;assert.equal(d.steps.length,4,'still four steps in their fixed order');
  assert.equal(step.status,'red');assert.match(step.facts.join(' '),/Director: 2 whales.*1 with a person.*1 still with the AI alone/);
  assert.match(step.facts.join(' '),/w1/);assert.doesNotMatch(step.facts.join(' '),/r1/);
}finally{s.close();}});

// ---------------- H20: lifetime value per fan type ----------------
test('H20: lifetime $ per fan (after the fee, PPV and tips, everything to date) sits beside the 30-day number',()=>{
  const l=(first:number,sales:[number,number][])=>({conv:{} as any,msgs:[{role:'fan',at:first}] as any,sales:sales.map(([at,usd])=>({offerId:'o',at,usd,seller:'ai' as const})),tips:[]});
  const now=100*DAY,s=slowOf([l(0,[[DAY,20],[60*DAY,80]]),l(0,[]),l(80*DAY,[[81*DAY,10]])],now);
  assert.equal(s.usd30,10,'30-day: (20 + 0) / 2 matured');assert.equal(s.ltv,36.67,'lifetime: 110 / 3 fans');assert.equal(s.ltvBuyer,55,'per paying fan: 110 / 2');
});
test('H20: a dial trial keeps a value only when lifetime $ per fan is not worse either (the 30-day number equal is not enough)',()=>{
  const k=keepTrial({usd30:10,staying14:0.5,ltv:12},{usd30:10,staying14:0.5,ltv:30});
  assert.equal(k.keep,false);assert.match(k.why,/lifetime \$\/fan 12 vs 30/);
  assert.equal(keepTrial({usd30:11,staying14:0.5,ltv:30},{usd30:10,staying14:0.5,ltv:30}).keep,true);
  assert.equal(keepTrial({usd30:11,staying14:0.5,ltv:null},{usd30:10,staying14:0.5,ltv:null}).keep,true,'no lifetime number on either arm: the other two decide');
});

// ---------------- C-CB02 ----------------
test('C-CB02: a reply a restart cut off, that the resume did not pick up, is booked for one retry; one partly sent is told; never silent',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,1,12);const told:string[]=[];
  conv(s,'a','stacked');msg(s,'a','a-f','fan',now-5*M,'hey u there');
  s.put('job','a-j',{id:'a-j',conversationId:'a',kind:'reply',source:'model',status:'interrupted',error:'Server restarted with unfinished work; review manually to avoid duplicate billing or sends',createdAt:now-4*M,decision:{}},'m');
  conv(s,'b','stacked');msg(s,'b','b-f','fan',now-5*M,'so what u doing');
  s.put('job','b-j',{id:'b-j',conversationId:'b',kind:'reply',source:'model',status:'interrupted',error:'Server restarted with unfinished work; review manually to avoid duplicate billing or sends',createdAt:now-4*M,decision:{}},'m');
  s.put('message','b-a1',{id:'b-a1',conversationId:'b',role:'ai',content:'just got home',at:now-3*M,status:'sent',jobId:'b-j',platformStatus:'sent'},'m');
  conv(s,'c','stacked',{takeover:true});msg(s,'c','c-f','fan',now-5*M,'hi');
  s.put('job','c-j',{id:'c-j',conversationId:'c',kind:'reply',source:'model',status:'interrupted',error:'Server restarted with unfinished work; review manually to avoid duplicate billing or sends',createdAt:now-4*M,decision:{}},'m');
  const engine={store:s,now:()=>now,activeJobs:()=>[],messages:(id:string)=>s.byConversation<any>('message',id).sort((x:any,y:any)=>x.at-y.at),
    onEvent:(e:any)=>told.push(e.conversationId)} as any;
  const r=restartSweep(engine,now,now-2*M);
  assert.deepEqual([r.booked,r.told],[1,1]);
  assert.equal(s.get<any>(RETRY_KIND,'a:a-f')?.status,'waiting','the regular sweep re-queues it');
  assert.deepEqual(told,['b'],'partly sent: the phones hear once; a chat a person holds is theirs');
  assert.deepEqual(restartSweep(engine,now+5000,now-2*M),{booked:0,told:0},'once per message');
}finally{s.close();}});
test('C-CB02: a second thought that the send step would drop anyway is never scheduled (no dead job)',()=>{
  assert.equal(thoughtWorthSending('wait what are u doing tonight?'),undefined,'a question: dropped');
  assert.equal(thoughtWorthSending('lol same'),undefined,'filler: dropped');
  assert.equal(thoughtWorthSending('ok but the gym was brutal today honestly'),'ok but the gym was brutal today honestly');
});
test('C-CB02: the summary carries "dollars she sold alone today" (after the fee, Stacked only) and a zero alarm only after she had sold',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,2,15);creator(s);
  const sale=(id:string,kind:Kind,at:number,price:number)=>{conv(s,id,kind);msg(s,id,`${id}-f`,'fan',at-H,'hey');
    s.put('message',`${id}-o`,{id:`${id}-o`,conversationId:id,role:'ai',content:'for u',at:at-M,status:'sent',jobId:`${id}-oj`,platformStatus:'sent'},'m');
    s.put('purchase',`${id}-o`,{messageId:`${id}-o`,conversationId:id,at,price,simulated:false},'m');};
  sale('y','stacked',now-DAY,30);sale('tg','telegram',now-H,50);
  let sum=writeSummary(s,'m',now) as any;
  assert.deepEqual([sum.aiToday.usd,sum.aiToday.sales,sum.aiToday.alarm],[0,0,'zero'],'sold alone yesterday, $0 today: alarm (Telegram never counts)');
  sale('t','stacked',now-2*H,25);sum=writeSummary(s,'m',now) as any;
  assert.deepEqual([sum.aiToday.usd,sum.aiToday.sales,sum.aiToday.alarm],[25,1,'ok']);
  const fresh=new Store(':memory:');try{creator(fresh);assert.equal((writeSummary(fresh,'m',now) as any).aiToday.alarm,'never','never sold alone: no daily alarm (the doctor says "never worked")');}finally{fresh.close();}
  void load;
}finally{s.close();}});

test('H19: the summary counts what she learned this week by channel (counts only), so the Stacked-only rule can be checked without chat text',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,2,15),wk=Date.UTC(2026,10,30);
  conv(s,'st','stacked');conv(s,'tg','telegram');conv(s,'tgon','telegram',{learn:true});
  const live=(chat:string,at:number)=>({live:true,key:`${chat}-${at}`,at,step:'rapport',heat:0,fan:['hi'],her:['x'],worked:0.9,chat});
  s.put(LIVE_KIND,'m',{examples:[live('live:st',wk+1),live('loop:tgon',wk+2),live('live:tg',wk+3),live('live:st',wk-DAY)]},'m');
  s.put(HUMAN_KIND,'m',{examples:[{key:'h1',at:wk+5,step:'rapport',heat:0,fan:['hi'],her:['y'],worked:0.8,chat:'human:st',afterAiSale:false,platform:'stacked'},
    {key:'h2',at:wk+6,step:'rapport',heat:0,fan:['hi'],her:['z'],worked:0.8,chat:'human:tg',afterAiSale:false,platform:'telegram'}]},'m');
  assert.deepEqual(learnedByChannel(s,'m',now),{week:'2026-11-30',stacked:2,telegramTicked:1,telegramLeftOut:2});
}finally{s.close();}});

test('H19: the weekly review shows the same counts (Vincent can read it on his page, no chat text)',()=>{const s=new Store(':memory:');try{
  const now=Date.UTC(2026,11,2,15),wk=Date.UTC(2026,10,30);creator(s);
  conv(s,'st','stacked');conv(s,'tg','telegram');msg(s,'st','st-f','fan',wk+1,'hey');
  s.put(LIVE_KIND,'m',{examples:[{live:true,key:'a',at:wk+1,step:'rapport',heat:0,fan:['hi'],her:['x'],worked:0.9,chat:'live:st'},{live:true,key:'b',at:wk+2,step:'rapport',heat:0,fan:['hi'],her:['x'],worked:0.9,chat:'live:tg'}]},'m');
  const w:any=weekly(s,'m',now);
  assert.deepEqual(w.learned,{week:'2026-11-30',stacked:1,telegramTicked:0,telegramLeftOut:1});
  assert.doesNotMatch(JSON.stringify(w.learned),/hi|x/);
}finally{s.close();}});
