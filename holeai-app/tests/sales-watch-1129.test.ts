// Sales watch (WATCH 1129): an alarm so the AI chatter can never again stop selling in silence. Week of Nov 23 she reached
// "ready to offer" on dozens of reply turns and sent 0 offers; her Brain read "uncertain" on most readings; nobody was told.
// Offline only: an in-memory store, hand-built records, a stub notifier. No chat text, no real sends.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {Store} from '../server/store.ts';
import {
  checkSales,loadWatchInput,runSalesWatch,maybeRunSalesWatch,dayOf,
  WATCH_KIND,MAX_JOBS_PER_CREATOR,BRAIN_LAST_N,STUCK_MIN_TURNS,WATCH_EVERY_MS,FIRST_RUN_DELAY_MS,type Alarm,
} from '../server/sales-watch.ts';

const H=3_600_000,MIN=60_000;
const NOW=Date.UTC(2026,10,25,15,0,0);// Nov 25 2026, 16:00 Berlin
const UNSURE='Latest fan turn is unclassified or uncertain; no paid offer';

let seq=0;const uid=(p:string)=>`${p}-${++seq}`;
function creator(store:Store,id='c1',aiPaused=false){store.put('creator',id,{id,name:'Model One',platform:'Stacked',revision:1,config:{aiPaused}},id);return id;}
// Live records keep creator_id empty for conversations, jobs and messages (measured Nov 29); the fixtures do the same.
function conv(store:Store,creatorId='c1',o:{playground?:boolean;paused?:boolean;takeover?:boolean;offers?:unknown[]}={}){
  const id=uid('conv');
  store.put('conversation',id,{id,creatorId,fan:{name:'SECRETFAN',nickname:'SECRETNICK'},state:{offers:o.offers??[]},paused:!!o.paused,takeover:!!o.takeover,
    platform:{kind:'stacked',channelUrl:`ch-${id}`},...(o.playground?{playground:{placeholders:false}}:{})});
  return id;
}
function job(store:Store,conversationId:string,o:{at?:number;kind?:string;status?:string;stage?:string;reasons?:string[];certainty?:'clear'|'uncertain';provider?:string;offer?:unknown}={}){
  const id=uid('job'),at=o.at??NOW-H;
  store.put('job',id,{id,conversationId,kind:o.kind??'reply',status:o.status??'sent',createdAt:at,
    decision:{stage:o.stage??'rapport',reasons:o.reasons??[],...(o.offer?{offer:o.offer}:{})},
    ...(o.certainty?{brain:{output:{certainty:o.certainty},provider:o.provider??'HostA',at,messageId:uid('m')}}:{})});
  return id;
}
function msg(store:Store,conversationId:string,role:'fan'|'ai'|'human',at:number){const id=uid('msg');store.put('message',id,{id,conversationId,role,content:'SECRETTEXT',at,status:role==='fan'?'received':'local_accepted'});}
const rules=(a:Alarm[])=>a.map(x=>x.rule).sort();
const input=(store:Store,id='c1',now=NOW)=>loadWatchInput(store,store.get<any>('creator',id),now);

/** A healthy day: clear readings, turns that end in offers, the AI answering every fan. */
function healthy(store:Store,id='c1'){
  const c=conv(store,id);
  for(let i=0;i<20;i++)job(store,c,{at:NOW-(i+1)*10*MIN,certainty:i<3?'uncertain':'clear',stage:i<12?'offer_ready':'offer',reasons:['Fan: x','Continue conversation without a new offer'],offer:i>=12?{price:15,media:[]}:undefined});
  for(let i=0;i<10;i++){msg(store,c,'fan',NOW-(i+1)*H);msg(store,c,'ai',NOW-(i+1)*H+MIN);}
  return c;
}

test('rule 1 Brain blind: 12 of the last 20 readings uncertain raises it, naming the worst host and its count',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<20;i++)job(s,c,{at:NOW-(i+1)*MIN,certainty:i<12?'uncertain':'clear',provider:i<12?'SiliconFlow':'xAI',stage:'rapport'});
  const a=checkSales(input(s)).filter(x=>x.rule==='brain_blind');
  assert.equal(a.length,1);
  assert.match(a[0].text,/12 of 20/);assert.match(a[0].text,/SiliconFlow/);assert.match(a[0].text,/12 of 12/);
});

test('rule 1 healthy: 5 of 20 uncertain, or fewer than the minimum readings, raises nothing',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<20;i++)job(s,c,{at:NOW-(i+1)*MIN,certainty:i<5?'uncertain':'clear'});
  assert.deepEqual(rules(checkSales(input(s))),[]);
  const t=new Store(':memory:');creator(t);const d=conv(t);
  for(let i=0;i<3;i++)job(t,d,{at:NOW-(i+1)*MIN,certainty:'uncertain'});
  assert.deepEqual(rules(checkSales(input(t))),[]);
});

test('rule 1 window: only the last 20 readings within 24 h count',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<BRAIN_LAST_N;i++)job(s,c,{at:NOW-(i+1)*MIN,certainty:'clear'});
  for(let i=0;i<30;i++)job(s,c,{at:NOW-2*H-i*MIN,certainty:'uncertain'});// older than the last 20
  for(let i=0;i<30;i++)job(s,c,{at:NOW-30*H-i*MIN,certainty:'uncertain'});// older than 24 h
  assert.deepEqual(rules(checkSales(input(s))),[]);
});

test('rule 2 Stuck funnel: 12 offer_ready replies and 0 offers raises it with the count and the top blocking label',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<12;i++)job(s,c,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:['Opening (the Director): x','Fan: SECRETTEXT','Brain: y',UNSURE,'Continue conversation without a new offer: z']});
  const a=checkSales(input(s)).filter(x=>x.rule==='stuck_funnel');
  assert.equal(a.length,1);
  assert.match(a[0].text,/12 /);assert.match(a[0].text,/offer_ready/);assert.ok(a[0].text.includes(UNSURE),a[0].text);
  assert.ok(!a[0].text.includes('SECRETTEXT'));
});

test('rule 2 healthy: one paid offer in the window, or fewer than 10 turns, raises nothing; cancelled turns do not count',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<12;i++)job(s,c,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE]});
  job(s,c,{at:NOW-3*H,stage:'offer',offer:{price:20,media:[]}});
  assert.deepEqual(rules(checkSales(input(s))),[]);
  const t=new Store(':memory:');creator(t);const d=conv(t);
  for(let i=0;i<STUCK_MIN_TURNS-1;i++)job(t,d,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE]});
  for(let i=0;i<10;i++)job(t,d,{at:NOW-(i+1)*11*MIN,stage:'offer_ready',status:'cancelled',reasons:[UNSURE]});
  assert.deepEqual(rules(checkSales(input(t))),[]);
});

test('rule 2: a mass PPV is not her offer',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s,'c1',{offers:[{id:'o',messageId:'m',source:'mass',price:30,sentAt:NOW-H,status:'sent'}]});
  for(let i=0;i<12;i++)job(s,c,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE]});
  assert.deepEqual(rules(checkSales(input(s))),['stuck_funnel']);
});

test('rule 3 Gone quiet: fan messages on open chats and 0 AI replies raises it',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<5;i++)msg(s,c,'fan',NOW-(i+2)*H);
  const a=checkSales(input(s));
  assert.deepEqual(rules(a),['gone_quiet']);assert.match(a[0].text,/5 fan messages/);assert.ok(!a[0].text.includes('SECRET'));
});

test('rule 3 silent cases: AI paused, chat in takeover or paused, AI replied, or the fan wrote a minute ago',()=>{
  const paused=new Store(':memory:');creator(paused,'c1',true);const p=conv(paused);for(let i=0;i<5;i++)msg(paused,p,'fan',NOW-(i+2)*H);
  assert.deepEqual(rules(checkSales(input(paused))),[],'AI paused');
  const tk=new Store(':memory:');creator(tk);const t1=conv(tk,'c1',{takeover:true}),t2=conv(tk,'c1',{paused:true});
  for(let i=0;i<5;i++){msg(tk,t1,'fan',NOW-(i+2)*H);msg(tk,t2,'fan',NOW-(i+2)*H);}
  assert.deepEqual(rules(checkSales(input(tk))),[],'takeover / paused chats');
  const ok=new Store(':memory:');creator(ok);const o=conv(ok);for(let i=0;i<5;i++)msg(ok,o,'fan',NOW-(i+2)*H);msg(ok,o,'ai',NOW-H);
  assert.deepEqual(rules(checkSales(input(ok))),[],'AI replied');
  const fresh=new Store(':memory:');creator(fresh);const f=conv(fresh);msg(fresh,f,'fan',NOW-MIN);
  assert.deepEqual(rules(checkSales(input(fresh))),[],'fan wrote a minute ago');
});

test('playground chats are ignored by all three rules',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s,'c1',{playground:true});
  for(let i=0;i<20;i++)job(s,c,{at:NOW-(i+1)*MIN,certainty:'uncertain',stage:'offer_ready',reasons:[UNSURE]});
  for(let i=0;i<5;i++)msg(s,c,'fan',NOW-(i+2)*H);
  assert.deepEqual(rules(checkSales(input(s))),[]);
});

test('a healthy day raises nothing',()=>{
  const s=new Store(':memory:');creator(s);healthy(s);
  const notes:unknown[]=[];const r=runSalesWatch(s,{now:NOW,notify:n=>notes.push(n),log:()=>{}});
  assert.equal(r.raised.length,0);assert.equal(notes.length,0);assert.equal(s.all('notification').length,0);
});

test('raise: one owner notification record and one push per alarm, no chat data in either',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<12;i++)job(s,c,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE],certainty:'uncertain',provider:'SiliconFlow'});
  const notes:any[]=[];const r=runSalesWatch(s,{now:NOW,notify:n=>notes.push(n),log:()=>{}});
  assert.deepEqual(r.raised.map(x=>x.rule).sort(),['brain_blind','stuck_funnel']);
  const recs=s.all<any>('notification');assert.equal(recs.length,2);assert.equal(notes.length,2);
  assert.ok(recs.every(n=>n.type==='sales_watch'&&n.read===false&&typeof n.reason==='string'));
  assert.ok(!JSON.stringify([recs,notes]).includes('SECRET'),'no fan name or chat text');
});

test('once only: a second run the same day raises nothing, also after a restart; the next day it can raise again',()=>{
  const dir=mkdtempSync(join(tmpdir(),'sales-watch-'));const path=join(dir,'w.sqlite');
  const s=new Store(path);creator(s);const c=conv(s);
  for(let i=0;i<12;i++)job(s,c,{at:NOW-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE]});
  // ROUND2 1129: the jump to the next day is also 22 h without a pass, so the watch's own "Watch silent" alarm raises there too
  // (tests/sales-watch-heartbeat-r2.test.ts); this test counts the sales alarms.
  const notes:{fan:string}[]=[];const run=(st:Store,now:number)=>runSalesWatch(st,{now,notify:n=>notes.push(n),log:()=>{}}).raised.filter(a=>a.rule!=='watch_silent').length;
  assert.equal(run(s,NOW),1);assert.equal(run(s,NOW+H),0);
  s.close();const again=new Store(path);// restart: a new process, same file
  assert.equal(run(again,NOW+2*H),0);
  assert.equal(again.all(WATCH_KIND).length,1);
  for(let i=0;i<12;i++)job(again,c,{at:NOW+24*H-(i+1)*10*MIN,stage:'offer_ready',reasons:[UNSURE]});
  assert.notEqual(dayOf(NOW+24*H),dayOf(NOW));assert.equal(run(again,NOW+24*H),1);
  assert.equal(notes.filter(n=>!/Watch silent/.test(n.fan)).length,2);assert.equal(notes.filter(n=>/Watch silent/.test(n.fan)).length,1);again.close();
});

test('broken records never crash it and raise nothing; an unreadable store gives one log line',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  s.put('job','bad1',{id:'bad1',conversationId:c,kind:'reply',createdAt:NOW-H,decision:null,brain:'x'});
  s.put('job','bad2',{id:'bad2',conversationId:c,createdAt:'yesterday',decision:{reasons:'no'},brain:{output:null}});
  s.put('job','bad3',null);s.put('message','bad4',{conversationId:c,role:'fan',at:'soon'});
  s.put('conversation','bad5',{id:'bad5',creatorId:'c1',state:null,platform:{kind:'telegram'}});
  s.put('creator','c2',{id:'c2'},'c2');s.put('creator','c3',null,'c3');
  const lines:string[]=[];const r=runSalesWatch(s,{now:NOW,notify:()=>{},log:l=>lines.push(l)});
  assert.equal(r.raised.length,0);
  assert.equal(lines.length,0,'odd shapes are skipped quietly');
  // A row that cannot be parsed while one creator's messages are read: that creator is skipped, one log line, no chat data in it.
  const unreadable=Object.create(s,{byConversation:{value:()=>JSON.parse('{SECRETTEXT')}});
  const r2=runSalesWatch(unreadable,{now:NOW,notify:()=>{},log:l=>lines.push(l)});
  assert.equal(r2.raised.length,0);assert.equal(lines.length,1,lines.join('|'));assert.ok(!lines[0].includes('SECRET'),lines[0]);
  const broken={all(){throw new Error('db locked');},get(){throw new Error('db locked');},createdSince(){throw new Error('db locked');},byConversation(){throw new Error('db locked');}} as any;
  const l2:string[]=[];assert.doesNotThrow(()=>runSalesWatch(broken,{now:NOW,log:l=>l2.push(l)}));assert.equal(l2.length,1);
});

test('limits: it reads at most the last 500 jobs per creator',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);
  for(let i=0;i<MAX_JOBS_PER_CREATOR+100;i++)job(s,c,{at:NOW-(i+1)*MIN});
  const inp=input(s);assert.equal(inp.jobs.length,MAX_JOBS_PER_CREATOR);
  assert.ok(Math.min(...inp.jobs.map((j:any)=>j.createdAt))>NOW-(MAX_JOBS_PER_CREATOR+1)*MIN,'kept the newest');
});

test('schedule: the throttled hook runs at most once per interval and a throw stays inside',()=>{
  const s=new Store(':memory:');creator(s);const c=conv(s);for(let i=0;i<5;i++)msg(s,c,'fan',NOW-(i+2)*H);
  const notes:unknown[]=[];const opts=(now:number)=>({now,notify:(n:unknown)=>notes.push(n),log:()=>{}});
  const runs=[0,MIN,FIRST_RUN_DELAY_MS+MIN,FIRST_RUN_DELAY_MS+2*MIN,FIRST_RUN_DELAY_MS+MIN+WATCH_EVERY_MS].map(t=>!!maybeRunSalesWatch(s,opts(NOW+t)));
  assert.deepEqual(runs,[false,false,true,false,true],'waits after start, then once per interval');
  assert.equal(notes.length,1,'the second run the same day raises nothing');
  assert.doesNotThrow(()=>maybeRunSalesWatch({} as any,{now:NOW,log:()=>{}}));
});
