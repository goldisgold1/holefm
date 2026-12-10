// Chat loop (plan Task 4): one row per fan per day with the version of each variable live that day; the PPV KPIs from Vincent's
// rules (first PPV, repeat in three stats by path, whales, revenue per fan); counts below the sample say "still collecting".
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {buildDay,backfill,kpis,dayOf,load,cohorts,itemStats,fanRows} from '../server/chat-loop/scoreboard.ts';
import {recordChange,liveVersions} from '../server/chat-loop/changelog.ts';
import {chatLoopCycle,cycleHooks} from '../server/chat-loop/cycle.ts';
import {learningCycle} from '../server/learn-cycle.ts';
import {DAY} from '../server/chat-loop/types.ts';

const T0=Date.UTC(2026,9,1,12);   // a Thursday, noon UTC
function chat(s:Store,id:string,o:{kind?:'stacked'|'telegram';real?:boolean;msgs:[string,'fan'|'ai'|'human',number,number?][];sales?:[string,number,number][]}){
  const offers=(o.msgs.filter(m=>m[3]).map(m=>({id:`o-${m[0]}`,messageId:`${id}-${m[0]}`,price:m[3],status:(o.sales??[]).some(x=>x[0]===m[0])?'unlocked':'sent',sentAt:T0+m[2],mediaIds:[],source:'script',sessionId:'s',heatedTurns:0})));
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan'},state:{offers},takeover:false,
    ...(o.real===false?{playground:{placeholders:false}}:{platform:{kind:o.kind??'stacked',linkedAt:T0-DAY,creatorUserId:'u',channelUrl:id,fanUserId:id}})},'m');
  for(const [mid,role,dt,price] of o.msgs)s.put('message',`${id}-${mid}`,{id:`${id}-${mid}`,conversationId:id,role,content:'made up line',at:T0+dt,status:'sent',
    ...(role==='ai'?{jobId:`j-${id}-${mid}`}:{}),...(price?{offer:{price,media:[]}}:{})},'m');
  for(const [mid,usd,dt] of o.sales??[])s.put('purchase',`p-${id}-${mid}`,{messageId:`${id}-${mid}`,conversationId:id,price:usd,at:T0+dt,simulated:false},'m');
}
const H=3_600_000;

test('one row per fan per day; a second buildDay writes the same ids',()=>{const s=new Store(':memory:');try{
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H]]});chat(s,'b',{msgs:[['f1','fan',0]]});
  const day=dayOf(T0),r1=buildDay(s,'m',day),r2=buildDay(s,'m',day);
  assert.equal(r1.length,2);assert.deepEqual(r2.map(r=>r.id).sort(),r1.map(r=>r.id).sort());assert.equal(s.all('chat_day','m').length,2);}finally{s.close();}});

test('path, step and both usd columns for an interleaved chat',()=>{const s=new Store(':memory:');try{
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H],['a2','ai',2*H,15],['h1','human',3*H],['f2','fan',4*DAY],['h2','human',5*DAY,40]],sales:[['a2',15,2*H+60_000],['h2',40,5*DAY+60_000]]});
  const n=backfill(s,'m',T0+10*DAY),rows=s.all<any>('chat_day','m');assert.ok(n>=2);
  assert.equal(rows.reduce((a,r)=>a+r.usdAi,0),15);assert.equal(rows.reduce((a,r)=>a+r.usdHuman,0),40);
  assert.equal(rows.find(r=>r.firstPpv)?.firstPpv,'ai');assert.equal(rows.find(r=>r.repeat)?.repeat,'human');
  const last=rows.sort((a,b)=>a.day.localeCompare(b.day)).at(-1);assert.equal(last.path,'handoff');assert.equal(last.step,'repeat');}finally{s.close();}});

test('versions on the row equal liveVersions for that day',()=>{const s=new Store(':memory:');try{
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H]]});
  recordChange(s,{at:T0-H,creatorId:'m',kind:'prompt_adopted',variable:'prompt:writer.reply',from:'aaa',to:'bbb',by:'loop',reason:'x'});
  const [r]=buildDay(s,'m',dayOf(T0));assert.deepEqual(r.versions,liveVersions(s,'m',Date.UTC(2026,9,2)-1));assert.equal(r.versions['prompt:writer.reply'],'bbb');}finally{s.close();}});

test('first PPV: 3 buyers of 22 chatted reads "still collecting 22/50", no rate',()=>{const s=new Store(':memory:');try{
  for(let i=0;i<22;i++)chat(s,`c${i}`,{msgs:[['f1','fan',0],['a1','ai',H,i<3?10:undefined as any]],sales:i<3?[['a1',10,2*H]]:[]});
  const k=kpis(s,'m',T0+3*DAY);assert.equal(k.fans.chatted,22);assert.equal(k.firstPpv.text,'still collecting 22/50');assert.equal(k.firstPpv.rate,undefined);
  assert.equal(k.firstPpv.n,3);assert.equal(k.firstPpv.byAi,3);}finally{s.close();}});

test('repeat aiAlone excludes a chat taken over on day 3',()=>{const s=new Store(':memory:');try{
  chat(s,'t',{msgs:[['f1','fan',0],['a1','ai',H,10],['h1','human',3*DAY],['h2','human',5*DAY,20]],sales:[['a1',10,2*H],['h2',20,5*DAY+H]]});
  chat(s,'u',{msgs:[['f1','fan',0],['a1','ai',H,10],['a2','ai',2*DAY,25]],sales:[['a1',10,2*H],['a2',25,2*DAY+H]]});
  const k=kpis(s,'m',T0+20*DAY);
  assert.equal(k.repeat.all.d,2);assert.equal(k.repeat.all.n,2);
  assert.equal(k.repeat.human.d,1);assert.equal(k.repeat.human.n,1);
  assert.equal(k.repeat.aiAlone.d,1,'the taken-over chat is not in the AI-alone base');assert.equal(k.repeat.aiAlone.n,1);
  assert.equal(k.repeat.all.text,'still collecting 2/30');}finally{s.close();}});

test('a first buyer 10 days old is not in any repeat denominator',()=>{const s=new Store(':memory:');try{
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H,10]],sales:[['a1',10,2*H]]});
  const k=kpis(s,'m',T0+10*DAY);assert.equal(k.repeat.all.d,0);assert.equal(k.repeat.human.d,0);assert.equal(k.repeat.aiAlone.d,0);}finally{s.close();}});

test('whales and revenue per fan',()=>{const s=new Store(':memory:');try{
  chat(s,'w',{msgs:[['f1','fan',0],['h1','human',H,150],['h2','human',2*H,80]],sales:[['h1',150,H+1],['h2',80,2*H+1]]});chat(s,'x',{msgs:[['f1','fan',0]]});
  const k=kpis(s,'m',T0+DAY);assert.equal(k.whales,1);assert.equal(k.ppvUsd,230);assert.equal(k.perFanUsd,115);assert.equal(k.fans.human,1);}finally{s.close();}});

test('cohorts by arrival week, and items: which PPV made him buy again',()=>{const s=new Store(':memory:');try{
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H,10],['h1','human',2*DAY,25]],sales:[['a1',10,2*H],['h1',25,2*DAY+H]]});
  chat(s,'b',{msgs:[['f1','fan',8*DAY],['a1','ai',8*DAY+H,10]],sales:[]});
  const loaded=load(s,'m'),c=cohorts(loaded,T0+30*DAY);
  assert.equal(c.length,2);assert.equal(c[0].chatted,1);assert.equal(c[0].firstPpv,1);assert.equal(c[0].repeat,1);assert.equal(c[0].repeatHuman,1);assert.equal(c[0].usd,35);
  assert.equal(c[1].firstPpv,0);
  const items=itemStats(loaded,T0+30*DAY),ten=items.find(i=>i.price===10)!;
  assert.equal(ten.offers,2);assert.equal(ten.sold,1);assert.equal(ten.firstBuys,1);assert.equal(ten.repeatAfter,1);assert.equal(ten.offersAi,2);}finally{s.close();}});

test('fan rows: money in his first 7/14/30 days, whale flag, no ids or text',()=>{const s=new Store(':memory:');try{
  chat(s,'w',{msgs:[['f1','fan',0],['a1','ai',H,150],['h1','human',10*DAY,80],['h2','human',40*DAY,60]],sales:[['a1',150,H+1],['h1',80,10*DAY+1],['h2',60,40*DAY+1]]});
  const [r]=fanRows(load(s,'m'),T0+60*DAY);
  assert.deepEqual([r.u7,r.u14,r.u30],[150,230,230]);assert.equal(r.bought30,true);assert.equal(r.repeat14,true);assert.equal(r.whale,true);assert.equal(r.firstBy,'ai');
  assert.ok(!('conversationId' in r));assert.ok(!JSON.stringify(r).includes('made up'));}finally{s.close();}});

test('playground and unlinked chats never produce a row',()=>{const s=new Store(':memory:');try{
  chat(s,'p',{real:false,msgs:[['f1','fan',0],['a1','ai',H]]});assert.equal(buildDay(s,'m',dayOf(T0)).length,0);assert.equal(kpis(s,'m',T0+DAY).fans.chatted,0);}finally{s.close();}});

test('chatLoopCycle writes rows and a summary; failing does not make learningCycle throw',()=>{const s=new Store(':memory:');try{
  s.put('creator','m',{id:'m',name:'M',platform:'stacked',config:{},revision:1},'m');
  chat(s,'a',{msgs:[['f1','fan',0],['a1','ai',H]]});
  const r=chatLoopCycle(s,T0+DAY);assert.equal(r.creators,1);assert.ok(s.get('meta','chat_loop_summary:m'));
  const keep=cycleHooks.run;cycleHooks.run=()=>{throw new Error('boom');};
  try{assert.doesNotThrow(()=>learningCycle(s,T0+DAY,false));}finally{cycleHooks.run=keep;}
  assert.ok(s.all<any>('audit').some(a=>a.action==='chat_loop_cycle_failed'));}finally{s.close();}});
