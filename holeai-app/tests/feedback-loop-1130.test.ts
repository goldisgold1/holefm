// PKG4 1130: the feedback loop the owner asked for ("map it out and then implement"). Each rule has a test that fails when broken.
// Invented data only; nothing calls a model or sends.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {effectiveConfig,effectiveFor,setDialTrials} from '../server/rules.ts';
import {slowByType,slowOf} from '../server/chat-loop/slow.ts';
import {load} from '../server/chat-loop/scoreboard.ts';
import {startDialTrial,judgeDialTrial,dialTrials,inArm,NEVER_TRIAL,TRIAL_DIALS,loadDialTrials} from '../server/chat-loop/dial-trials.ts';
import {undoChange} from '../server/chat-loop/changelog.ts';
import {labelSample,answerLabel,labelTrust,labelAuto} from '../server/chat-loop/labels.ts';
import {directorRead} from '../server/director.ts';
import {weekly} from '../server/chat-loop/weekly.ts';
import {INITIAL_CONFIG,type AIConfig} from '../shared/types.ts';
import '../server/chat-loop/cycle.ts';

const H=3_600_000,D=24*H,NOW=Date.UTC(2026,10,30,12),TEXT='zq invented line nobody may see';
let n=0;
const st=()=>({turns:0,hot:0,cold:0,ladderIndex:0,firstOfferSent:false,lastOfferTurn:0,purchases:0,stage:'rapport',lastEngagement:'unknown',seenMediaIds:[],progress:{},offers:[]});
function fan(s:Store,c:string,o:{start:number;stayAt?:number;sales?:[number,number][];kind?:'stacked'|'telegram';creator?:string}){
  const cr=o.creator??'m';s.put('conversation',c,{id:c,creatorId:cr,fan:{name:'F',nickname:'',lists:[],subscriber:true},state:st(),takeover:false,platform:{kind:o.kind??'stacked',creatorUserId:'u',channelUrl:c,fanUserId:`f-${c}`,linkedAt:0}},cr);
  const msg=(role:string,at:number)=>{const id=`m${++n}`;s.put('message',id,{id,conversationId:c,role,content:TEXT,at,status:'sent',...(role==='ai'?{jobId:`j${n}`}:{})},cr);return id;};
  msg('fan',o.start);const a=msg('ai',o.start+60_000);if(o.stayAt)msg('fan',o.stayAt);
  for(const [dt,usd] of o.sales??[])s.put('purchase',`p${++n}`,{messageId:a,conversationId:c,price:usd,at:o.start+dt,simulated:false},cr);
}
const base=(config:Partial<AIConfig>={})=>{const s=new Store(':memory:');s.put('creator','m',{id:'m',name:'Model',config:{...INITIAL_CONFIG,...config},revision:1},'m');return s;};

// 1 · Slow numbers per fan type ------------------------------------------------------------------------------------------
test('slow numbers: $ per fan in his first 30 days, still writing at 14 days, bought again; Stacked only',()=>{const s=base();try{
  fan(s,'a',{start:NOW-40*D,stayAt:NOW-20*D,sales:[[H,20],[2*D,30]]});fan(s,'b',{start:NOW-40*D,sales:[[H,10]]});fan(s,'c',{start:NOW-5*D});
  fan(s,'t',{start:NOW-40*D,stayAt:NOW-20*D,sales:[[H,99]],kind:'telegram'});
  const r=slowByType(s,'m',NOW);assert.equal(r.all.fans,3);assert.equal(r.all.matured30,2);assert.equal(r.all.usd30,30);assert.equal(r.all.staying14,0.5);assert.equal(r.all.boughtAgain,0.5);
  assert.ok(r.byType.every(x=>/×/.test(x.type)));}finally{s.close();}});

// 2 · Dials per fan type ------------------------------------------------------------------------------------------------
const old=(config:AIConfig,lists:string[])=>{const lo=config.listOverrides??{};const m=lists.map(id=>[id,lo[id]] as const).filter(x=>!!x[1]&&(x[1].chatStyle!==undefined||x[1].aggroMult!==undefined));
  const o=m.reduce<any>((b,x)=>!b||(x[1].aggroMult??config.aggroMult??1)>(b[1].aggroMult??config.aggroMult??1)?x:b,undefined)?.[1];
  return o?{...config,...(o.chatStyle?{chatStyle:o.chatStyle}:{}),...(typeof o.aggroMult==='number'?{aggroMult:o.aggroMult}:{})}:config;};
test('with no per-type override set, her config is byte-identical to today (the same object when nothing applies)',()=>{
  const cfgs:AIConfig[]=[{...INITIAL_CONFIG,aggroMult:1.8,pacing:{rapportTurns:6,firstPpvFloor:10}},{...INITIAL_CONFIG,listOverrides:{l1:{aggroMult:2},l2:{chatStyle:'new_subs'}}},{...INITIAL_CONFIG,listTypes:{l1:'whale'}}];
  for(const c of cfgs)for(const lists of [[],['l1'],['l2','l1'],['x']]){const a=effectiveConfig(c,lists),b=old(c,lists);assert.deepEqual(a,b);if(b===c)assert.equal(a,c);}});
test('a fan on a list mapped to a type gets that type\'s dials: pacing, reply speed, second thoughts, question at the end',()=>{
  const c:AIConfig={...INITIAL_CONFIG,pacing:{firstPpvFloor:10,hotTurns:4},listTypes:{wl:'whale'},listOverrides:{'type:whale':{pacing:{firstPpvFloor:4},replySpeed:'natural',texting:{secondThoughts:'rarely'},askEnd:0.2} as any}};
  const e=effectiveConfig(c,['wl']) as any;assert.equal(e.pacing.firstPpvFloor,4);assert.equal(e.pacing.hotTurns,4);assert.equal(e.replySpeed,'natural');assert.equal(e.texting.secondThoughts,'rarely');assert.equal(e.askEnd,0.2);
  assert.equal((effectiveConfig(c,['other']) as any).askEnd,undefined);});

// 5 · Question at the end --------------------------------------------------------------------------------------------------
test('question-at-end dial reaches the Director read only when set; unset, the read carries no such field (today)',()=>{
  const conv={state:st() as any,fan:{lists:[],name:'F'}};
  assert.equal('askEnd' in directorRead(conv as any,{...INITIAL_CONFIG} as any,[],[]),false);
  assert.equal((directorRead(conv as any,{...INITIAL_CONFIG,askEnd:0.3} as any,[],[]) as any).askEnd,0.3);});

// 3 · Dial trials --------------------------------------------------------------------------------------------------------
test('dial trials: off by default; prices and safety settings refused; outside the fixed range refused; below the sample refused',()=>{const s=base();try{
  assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'pacing.firstPpvFloor',fanType:'style:neutral',value:6},NOW),/switched off/);
  s.put('meta','dial_trials_switch',{on:true});
  for(const dial of ['negotiation.maxDiscountPct','whales.handoffUsd','ppvPriceFloor','restrictions.nude'])assert.throws(()=>startDialTrial(s,{creatorId:'m',dial,fanType:'style:neutral',value:5},NOW),/price or safety|not a trial dial/);
  assert.ok(Object.keys(TRIAL_DIALS).every(d=>!NEVER_TRIAL.test(d)));
  assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'pacing.firstPpvFloor',fanType:'style:neutral',value:50},NOW),/fixed range/);
  assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'pacing.firstPpvFloor',fanType:'style:neutral',value:6},NOW),/not enough data yet \(0\/600/);
  for(let i=0;i<5;i++)fan(s,`few${i}`,{start:NOW-60*D});assert.throws(()=>startDialTrial(s,{creatorId:'m',dial:'pacing.firstPpvFloor',fanType:'style:neutral',value:6},NOW),/not enough data yet \(5\/600/);}finally{s.close();}});

const armOf=(c:string,id:string)=>inArm({creatorId:'m',fan:{name:'F'},platform:{fanUserId:`f-${c}`}} as any,id);
function trialWorld(s:Store,t0:number,count:number,sell:(c:string)=>boolean,stay=true){for(let i=0;i<count;i++){const c=`w${t0}-${i}`;fan(s,c,{start:t0+i*60_000,...(stay?{stayAt:t0+i*60_000+15*D}:{}),sales:sell(c)?[[H,40]]:[]});}}
test('a trial puts ~10% of his type in its arm, applies the value only there, is judged on slow numbers only, and is kept with an undo',()=>{const s=base({pacing:{firstPpvFloor:10}});try{
  s.put('meta','dial_trials_switch',{on:true});trialWorld(s,NOW-200*D,600,()=>false);
  const t=startDialTrial(s,{creatorId:'m',dial:'pacing.firstPpvFloor',fanType:'style:neutral',value:4},NOW-100*D);loadDialTrials(s);
  const convs=s.all<any>('conversation','m'),inside=convs.filter(c=>inArm(c,t.id));assert.ok(inside.length>30&&inside.length<90);
  const cr=s.get<any>('creator','m');assert.equal((effectiveFor(cr.config,inside[0]).pacing as any).firstPpvFloor,4);assert.equal((effectiveFor(cr.config,convs.find(c=>!inArm(c,t.id))!).pacing as any).firstPpvFloor,10);
  assert.match(judgeDialTrial(s,t.id,NOW).state as string,/not enough data yet/);
  trialWorld(s,NOW-90*D,800,c=>armOf(c,t.id));
  const r=judgeDialTrial(s,t.id,NOW);assert.equal(r.state,'adopted');assert.equal(s.get<any>('creator','m').config.listOverrides['type:neutral'].pacing.firstPpvFloor,4);
  const ch=s.all<any>('chat_change','m').find(c=>c.kind==='setting_adopted');assert.ok(ch.undo);undoChange(s,ch.id,NOW+1);assert.equal(s.get<any>('creator','m').config.listOverrides['type:neutral'],undefined);
  setDialTrials([]);}finally{s.close();}});
test('a slow loop never reads a fast number: the trial arm numbers and verdict do not move when only his quick replies change',()=>{const s=base();try{
  s.put('meta','dial_trials_switch',{on:true});trialWorld(s,NOW-200*D,600,()=>false);
  const t=startDialTrial(s,{creatorId:'m',dial:'aggroMult',fanType:'style:neutral',value:1.2},NOW-100*D);
  trialWorld(s,NOW-90*D,800,c=>!armOf(c,t.id),false);
  const arms=()=>{const ls=load(s,'m').filter(l=>l.msgs[0].at>=t.startedAt);return [slowOf(ls.filter(l=>inArm(l.conv,t.id)),NOW),slowOf(ls.filter(l=>!inArm(l.conv,t.id)),NOW)];};
  const before=JSON.stringify(arms());
  for(const c of s.all<any>('conversation','m'))s.put('message',`q${++n}`,{id:`q${n}`,conversationId:c.id,role:'fan',content:TEXT,at:c.platform?NOW-90*D+2*60_000:0,status:'sent'},'m');
  assert.equal(JSON.stringify(arms()),before);assert.equal(judgeDialTrial(s,t.id,NOW).state,'rolled_back');}finally{setDialTrials([]);s.close();}});

// 4 · Label check ------------------------------------------------------------------------------------------------------------
test('label check: up to 20 a week, yes/no answers, trusted only at 80% over 50; automatic follow-up counts',()=>{const s=base();try{
  for(let i=0;i<30;i++){const c=`l${i}`;fan(s,c,{start:NOW-2*D});s.put('job',`lj${i}`,{id:`lj${i}`,conversationId:c,status:'sent',kind:'reply',createdAt:NOW-D,brain:{output:{scene:{hisNeed:'flirt'}}},decision:{reasons:[]}},'m');}
  const smp=labelSample(s,'m',NOW);assert.equal(smp.length,20);assert.ok(!JSON.stringify(smp).includes(TEXT));
  for(let i=0;i<49;i++)answerLabel(s,'m',`a${i}`,'l0',i%10!==0,NOW);assert.equal(labelTrust(s,'m').trusted,false);
  answerLabel(s,'m','a49','l0',true,NOW);const tr=labelTrust(s,'m');assert.equal(tr.trusted,true);assert.equal(tr.d,50);
  const au=labelAuto(s,'m',NOW);assert.equal(typeof au.transactional.fans,'number');assert.equal(typeof au.timewaster.laterSpent,'number');
  const w:any=weekly(s,'m',NOW);assert.ok(w.slow&&w.labels&&w.dialTrials);assert.equal(w.dialTrials.on,false);}finally{s.close();}});
