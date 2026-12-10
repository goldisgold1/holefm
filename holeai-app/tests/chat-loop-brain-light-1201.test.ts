// FIX1201 #3: a Brain light. When the Brain model is slow or fails, a keyword reader stands in and marks the reading "uncertain"
// (pipeline.ts), and nothing is sold on an uncertain reading. The light is the weekly share of uncertain readings on judged
// Stacked chats, as a count with its rate (no rate under 20 readings), kept per week in a counts-only meta row, shown in the
// doctor's "Each layer" step and the weekly review. Red at 50%+, the same line as the sales watch's "Brain blind" alarm.
// Every line of chat below is invented; the tests check none of it leaks.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {brainWeek,brainLight,brainStep,outsideFirst} from '../server/chat-loop/doctor.ts';
import {weekly} from '../server/chat-loop/weekly.ts';
import {writeSummary,weekOf} from '../server/chat-loop/summary.ts';
import {chatLoopCycle} from '../server/chat-loop/cycle.ts';

const H=3_600_000,D=24*H,NOW=Date.UTC(2026,11,2,12),TEXT='zq made up line nobody may see';   // a Wednesday
const base=()=>{const s=new Store(':memory:');s.put('creator','m',{id:'m',name:'M',config:{}},'m');return s;};
function chat(s:Store,id:string,o:{kind?:'stacked'|'telegram';sub?:boolean}={}){
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Fan',...(o.sub===undefined?{}:{subscriber:o.sub})},state:{offers:[]},takeover:false,
    platform:{kind:o.kind??'stacked',linkedAt:0,creatorUserId:'u',channelUrl:id,fanUserId:`f-${id}`}},'m');
  s.put('message',`${id}-f0`,{id:`${id}-f0`,conversationId:id,role:'fan',content:TEXT,at:NOW-30*D,status:'sent'},'m');
}
let n=0;
/** One Brain reading on a reply job: clear, uncertain by the model itself, or uncertain because the keyword reader stood in. */
function reading(s:Store,c:string,at:number,kind:'clear'|'model'|'keyword',o:{messageId?:string}={}){
  const id=`j${++n}`,keyword=kind==='keyword';
  s.put('job',id,{id,conversationId:c,kind:'reply',status:'sent',createdAt:at,content:TEXT,
    brain:{output:{certainty:kind==='clear'?'clear':'uncertain',intent:'chat',summary:TEXT},messageId:o.messageId??`msg-${id}`,source:keyword?'replay':'model',
      model:keyword?'fixture-evaluator':'deepseek/x',provider:'host-a',at,includedMessageIds:[]}},'m');
}
const many=(s:Store,c:string,from:number,counts:{clear?:number;model?:number;keyword?:number})=>{let k=0;
  for(const [kind,x] of Object.entries(counts) as ['clear'|'model'|'keyword',number][])for(let i=0;i<x;i++)reading(s,c,from+(k++)*60_000,kind);};

test('counts this week\'s readings on judged Stacked chats only; one reading copied onto two jobs counts once',()=>{const s=base();try{
  chat(s,'st');many(s,'st',NOW-20*H,{clear:8,model:4,keyword:8});
  reading(s,'st',NOW-H,'keyword',{messageId:'dup'});const dup=s.all<any>('job').at(-1);s.put('job','j-copy',{...dup,id:'j-copy'},'m');
  chat(s,'tg',{kind:'telegram'});many(s,'tg',NOW-10*H,{keyword:15});
  chat(s,'ns',{sub:false});many(s,'ns',NOW-10*H,{keyword:15});
  many(s,'st',NOW-8*D,{clear:3});   // last week
  const w=brainWeek(s,'m',weekOf(NOW),NOW);
  assert.equal(w.week,'2026-11-30');assert.equal(w.readings,21);assert.equal(w.uncertain,13);assert.equal(w.keyword,9);
  assert.equal(w.stat.text,'13 of 21 (61.9%)');assert.equal(w.stat.rate,0.619);
  const last=brainWeek(s,'m',weekOf(NOW)-7*D,NOW);assert.equal(last.readings,3);assert.equal(last.uncertain,0);
  assert.ok(!JSON.stringify(w).includes(TEXT));}finally{s.close();}});

test('under 20 readings there is a count and no rate, and the light never goes red on it',()=>{const s=base();try{
  chat(s,'st');many(s,'st',NOW-5*H,{keyword:10});
  const l=brainLight(s,'m',NOW);assert.equal(l.thisWeek.stat.text,'still collecting 10/20');assert.equal(l.thisWeek.stat.rate,undefined);
  assert.equal(l.status,'collecting');}finally{s.close();}});

test('the light: red at half or more uncertain, ok below; a quiet start of the week is judged on last week',()=>{const s=base();try{
  chat(s,'st');many(s,'st',NOW-20*H,{clear:11,keyword:9});assert.equal(brainLight(s,'m',NOW).status,'ok');
  many(s,'st',NOW-30*H,{keyword:2});assert.equal(brainLight(s,'m',NOW).status,'red','11 of 22');
  const s2=base();try{chat(s2,'st');many(s2,'st',weekOf(NOW)-3*D,{model:15,clear:5});many(s2,'st',NOW-H,{clear:2});
    const l=brainLight(s2,'m',NOW);assert.equal(l.judged,'lastWeek');assert.equal(l.status,'red');}finally{s2.close();}}finally{s.close();}});

test('stored: one counts-only meta row per week (this week and last), the same ids every run',()=>{const s=base();try{
  chat(s,'st');many(s,'st',NOW-20*H,{clear:10,keyword:10});many(s,'st',NOW-8*D,{model:1});
  brainStep(s,'m',NOW);const count=s.all('meta','m').length;brainStep(s,'m',NOW);assert.equal(s.all('meta','m').length,count,'a re-run replaces');
  const rows=[weekOf(NOW),weekOf(NOW)-7*D].map(w=>s.get<any>('meta',`chat_loop_brain_week:m:${w}`));
  assert.ok(rows.every(Boolean));assert.equal(rows[1].uncertain,1);
  const now=rows[0];
  assert.deepEqual({r:now.readings,u:now.uncertain,k:now.keyword,rate:now.rate},{r:20,u:10,k:10,rate:0.5});
  assert.ok(!JSON.stringify(rows).includes(TEXT));}finally{s.close();}});

test('the doctor shows the Brain light in "Each layer" (still four steps, same order) and turns it red',()=>{const s=base();try{
  s.put('meta','stacked',{lastPollAt:NOW-60_000,liveSend:true},'');
  chat(s,'st');many(s,'st',NOW-20*H,{clear:5,model:5,keyword:10});
  const d=outsideFirst(s,'m',NOW);
  assert.deepEqual(d.steps.map(x=>x.name),['Outside events','Never worked or sudden drop','Upstream before downstream','Each layer']);
  const layer=d.steps[3];assert.equal(layer.status,'red');
  assert.match(layer.facts.join(' '),/Brain: 15 of 20 readings uncertain this week \(75%\), 10 by the keyword reader/);
  assert.ok(!JSON.stringify(d).includes(TEXT));}finally{s.close();}});

test('the weekly review and the summary carry the Brain counts; the cycle stores the week row',()=>{const s=base();try{
  s.put('meta','stacked',{lastPollAt:NOW,liveSend:true},'');chat(s,'st');many(s,'st',NOW-20*H,{clear:18,keyword:2});
  const w:any=weekly(s,'m',NOW);assert.equal(w.brain.thisWeek.readings,20);assert.equal(w.brain.status,'ok');
  const sum:any=writeSummary(s,'m',NOW);assert.equal(sum.brain.thisWeek.uncertain,2);assert.equal(sum.brain.thisWeek.keyword,2);
  chatLoopCycle(s,NOW);assert.ok(s.get('meta',`chat_loop_brain_week:m:${weekOf(NOW)}`));
  assert.ok(!JSON.stringify(w).includes(TEXT));assert.ok(!JSON.stringify(sum).includes(TEXT));}finally{s.close();}});

test('a replay (test) job is not a reading of a real fan',()=>{const s=base();try{
  chat(s,'st');many(s,'st',NOW-5*H,{clear:2});reading(s,'st',NOW-H,'keyword');
  const last=s.all<any>('job').at(-1);s.put('job',last.id,{...last,source:'replay'},'m');
  const w=brainWeek(s,'m',weekOf(NOW),NOW);assert.equal(w.readings,2);assert.equal(w.keyword,0);}finally{s.close();}});
