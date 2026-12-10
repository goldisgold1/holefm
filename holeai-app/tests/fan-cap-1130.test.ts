// PKG3 1130: the per-fan safety cap. Invented data only; the pipeline is driven with a stub engine (no model call, no send).
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {FAN_CAP_DEFAULTS,fanCapOf,fanCapHit} from '../server/fan-cap.ts';
import {generatePipeline} from '../server/pipeline.ts';

const H=3_600_000,NOW=Date.UTC(2026,10,30,12);
let n=0;const m=(role:'fan'|'ai',at:number)=>({id:`m${++n}`,conversationId:'c',role,content:'x',at,status:'sent',...(role==='ai'?{jobId:`j${n}`}:{})}) as any;
const cap={...FAN_CAP_DEFAULTS};

test('defaults (labelled GUESS) and the setting: off only when enabled is false; numbers clamped',()=>{
  assert.deepEqual(fanCapOf({} as any),{perHour:40,perDay:150,run:8});assert.equal(fanCapOf({fanCap:{enabled:false}} as any),undefined);
  assert.deepEqual(fanCapOf({fanCap:{perHour:10,perDay:0,run:3}} as any),{perHour:10,perDay:1,run:3});});

test('the busiest real day on record passes: 99 bubbles, 32 in an hour, at most 5 in a row, all replies to him',()=>{
  const msgs:any[]=[];for(let i=0;i<57;i++){const t=NOW-20*H+i*20*60_000;msgs.push(m('fan',t));msgs.push(m('ai',t+30_000));if(i%4===0)msgs.push(m('ai',t+45_000));}
  assert.equal(fanCapHit(msgs,NOW,cap),undefined);});

test('holds on 8 in a row without his message, on 40 in an hour, on 150 in a day',()=>{
  const run=[m('fan',NOW-2*H),...Array.from({length:8},(_,i)=>m('ai',NOW-H+i*60_000))];assert.match(fanCapHit(run,NOW,cap)!,/in a row/);
  const hour:any[]=[];for(let i=0;i<40;i++){hour.push(m('fan',NOW-50*60_000+i*60_000));hour.push(m('ai',NOW-50*60_000+i*60_000+10_000));}assert.match(fanCapHit(hour,NOW,cap)!,/last hour/);
  const day:any[]=[];for(let i=0;i<150;i++){day.push(m('fan',NOW-23*H+i*9*60_000));day.push(m('ai',NOW-23*H+i*9*60_000+10_000));}assert.match(fanCapHit(day,NOW,cap)!,/24 h/);
  const failed=Array.from({length:8},(_,i)=>({...m('ai',NOW-H+i*60_000),platformStatus:'failed'}));assert.equal(fanCapHit([m('fan',NOW-2*H),...failed],NOW,cap),undefined);});

function stubEngine(s:Store,msgs:any[],config:any={},playground=false){
  const conv={id:'c',creatorId:'cr',fan:{name:'f',lists:[]},state:{},platform:{kind:'stacked',fanUserId:'f',channelUrl:'ch',creatorUserId:'u',linkedAt:0},...(playground?{playground:{placeholders:false}}:{})};
  const notes:any[]=[];
  return {notes,engine:{store:s,now:()=>NOW,conversation:()=>conv,creatorFor:()=>({id:'cr',config}),messages:()=>msgs,notify:(_c:any,x:any)=>notes.push(x)} as any};
}
test('over the cap the pipeline holds the reply for a person, sends nothing, and raises ONE team notice per fan per day',async()=>{const s=new Store(':memory:');try{
  const msgs=[m('fan',NOW-2*H),...Array.from({length:8},(_,i)=>m('ai',NOW-H+i*60_000))];const {engine,notes}=stubEngine(s,msgs);
  for(const id of ['j1x','j2x']){const job:any={id,conversationId:'c',status:'pending',kind:'checkin',decision:{reasons:[]},content:''};s.put('job',id,job,'cr');await generatePipeline(engine,job);
    assert.equal(s.get<any>('job',id).status,'needs_review');assert.match(s.get<any>('job',id).error,/Per-fan safety cap/);assert.equal(s.get<any>('job',id).content,'');}
  assert.equal(notes.length,1);assert.equal(notes[0].type,'reply_review');}finally{s.close();}});

test('switched off, or in Playground, the cap never holds (the pipeline goes on to its normal work)',async()=>{
  for(const [cfg,pg] of [[{fanCap:{enabled:false}},false],[{},true]] as const){const s=new Store(':memory:');try{
    const msgs=[m('fan',NOW-2*H),...Array.from({length:8},(_,i)=>m('ai',NOW-H+i*60_000))];const {engine,notes}=stubEngine(s,msgs,cfg,pg);
    const job:any={id:'jz',conversationId:'c',status:'pending',kind:'checkin',decision:{reasons:[]},content:''};s.put('job','jz',job,'cr');
    await generatePipeline(engine,job).catch(()=>{/* the stub engine cannot do the normal work; reaching it is the point */});
    assert.notEqual(s.get<any>('job','jz').status,'needs_review');assert.equal(notes.length,0);}finally{s.close();}}});
