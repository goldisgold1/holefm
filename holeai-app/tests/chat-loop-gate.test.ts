// Chat loop (plan Task 6): a frozen test set of real moments the bot never learned from, plus every flag; a change goes live only
// when it scores at least as well as now and fails no flag case.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {testSet,heldOut,runGate,styleScore} from '../server/chat-loop/gate.ts';

function imp(s:Store,id:string,n:number){const turns=[];for(let i=0;i<n;i++)turns.push({who:i%2?'her':'him',at:i,bubbles:[i%2?`her made up ${i} lol`:`his made up ${i}`]});
  s.put('chat_import',id,{id,importedAt:1,source:'stacked',turns},'m');}

test('a moment from the first 70% of an import is never in the test set',()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);const set=testSet(s,'m').filter(m=>m.source==='real');assert.ok(set.length>0);
  for(const m of set)assert.ok(Number(m.id.split(':').at(-1))>=70,m.id);}finally{s.close();}});

test('the set is frozen: a second testSet() returns the same ids, a new import does not reshuffle it',()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);const a=testSet(s,'m').map(m=>m.id);imp(s,'i2',100);const b=testSet(s,'m').map(m=>m.id);
  assert.deepEqual(b.slice(0,a.length),a);}finally{s.close();}});

test('flags are in the test set',()=>{const s=new Store(':memory:');try{
  imp(s,'i1',40);s.put('qa_feedback','f1',{id:'f1',conversationId:'c',creatorId:'m',jobId:'j',kind:'flag',tags:['Too pushy'],at:1,snapshot:{bubbles:['buy my stuff now']}},'m');
  assert.ok(testSet(s,'m').some(m=>m.source==='flag'&&m.id==='flag:f1'));}finally{s.close();}});

test('heldOut is stable and true for about 20% of ids',()=>{let n=0;for(let i=0;i<1000;i++){if(heldOut(`conv-${i}`))n++;assert.equal(heldOut(`conv-${i}`),heldOut(`conv-${i}`));}
  assert.ok(n>=150&&n<=250,String(n));});

const deps=(score:Record<string,number>,o:{cap?:number;cost?:number}={})=>{let spent=0;return {capUsd:o.cap??0.5,spent:()=>spent,
  reply:async(m:any)=>{spent+=o.cost??0;return [m.id];},judge:async(_m:any,r:string[])=>score[r[0]]??score.default};};

test('a candidate scoring lower than baseline does not pass and is reverted',async()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);let on=false,reverted=false;
  const r=await runGate(s,'m',{kind:'lines',apply:()=>{on=true;},revert:()=>{on=false;reverted=true;}},
    {...deps({}),judge:async()=>on?0.4:0.6});
  assert.equal(r.passed,false);assert.ok(reverted);assert.equal(on,false);}finally{s.close();}});

test('equal score passes and stays applied',async()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);let on=false;const r=await runGate(s,'m',{kind:'lines',apply:()=>{on=true;},revert:()=>{on=false;}},{...deps({}),judge:async()=>0.5});
  assert.equal(r.passed,true);assert.equal(on,true);}finally{s.close();}});

test('a candidate that fails one flag case does not pass; flagsFailed has its id',async()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);s.put('qa_feedback','f1',{id:'f1',conversationId:'c',creatorId:'m',jobId:'j',kind:'flag',tags:[],at:1,snapshot:{bubbles:['x']}},'m');
  let on=false;const r=await runGate(s,'m',{kind:'lines',apply:()=>{on=true;},revert:()=>{on=false;}},
    {...deps({}),judge:async(m:any)=>m.source==='flag'&&on?0:0.5});
  assert.equal(r.passed,false);assert.deepEqual(r.flagsFailed,['flag:f1']);}finally{s.close();}});

test('spend over capUsd stops the run and does not pass',async()=>{const s=new Store(':memory:');try{
  imp(s,'i1',100);const r=await runGate(s,'m',{kind:'lines',apply:()=>{},revert:()=>{}},{...deps({default:0.5},{cap:0.01,cost:0.005})});
  assert.equal(r.passed,false);assert.match(r.reason??'',/budget/);}finally{s.close();}});

test('styleScore: her own style scores higher than a stiff line',()=>{
  const hers=['omg stoppp lol','haha u did not 😭','wait what happened after?'];
  assert.ok(styleScore(['lol nooo way 😭'],hers)>styleScore(['Thank you for your message. Kind regards.'],hers));});
