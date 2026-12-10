// Chat loop (plan Task 10): blind pairs, the judge's calibration, style against hers, "are you a bot" rate.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,readdirSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {Store} from '../server/store.ts';
import {nextPairs,answerPair,blindStat,judgeCalibration,styleStats,within,botAsks,pairsFromDrafts,importInbox} from '../server/chat-loop/human-score.ts';

function pairs(s:Store,n:number){for(let i=0;i<n;i++)s.put('chat_pair',`m:p${i}`,{id:`m:p${i}`,creatorId:'m',momentId:`p${i}`,source:'test',a:['hers lol'],b:['Bot line.'],human:'a',madeAt:i},'m');}

test('nextPairs never includes the key "human"',()=>{const s=new Store(':memory:');try{pairs(s,3);
  const p=nextPairs(s,'m',20);assert.equal(p.length,3);for(const x of p)assert.ok(!('human' in x));}finally{s.close();}});
test('answerPair twice throws',()=>{const s=new Store(':memory:');try{pairs(s,1);
  assert.equal(answerPair(s,'m:p0','a',1).correct,true);assert.throws(()=>answerPair(s,'m:p0','b',2),/Already answered/);}finally{s.close();}});
test('blindStat under 80 answers is collecting n/80; 48 right of 80 is 0.6 read',()=>{const s=new Store(':memory:');try{pairs(s,80);
  for(let i=0;i<10;i++)answerPair(s,`m:p${i}`,'a',i);assert.equal(blindStat(s,'m').text,'still collecting 10/80');
  for(let i=10;i<80;i++)answerPair(s,`m:p${i}`,i<48?'a':'b',i);const b=blindStat(s,'m');assert.equal(b.state,'read');assert.equal(b.rate,0.6);}finally{s.close();}});
test('the judge is not calibrated at 99 labels; 41 of 50 held out agree -> calibrated, 39 -> not',()=>{
  for(const [agreeN,want] of [[41,true],[39,false]] as const){const s=new Store(':memory:');try{
    for(let i=0;i<100;i++){const ownerPick=i>=50&&i-50<agreeN?'a':'b';
      s.put('chat_pair',`m:q${i}`,{id:`m:q${i}`,creatorId:'m',momentId:`q${i}`,source:'test',a:['x'],b:['y'],human:'a',madeAt:i,owner:{pick:ownerPick,at:i},judge:{pick:'a',at:i}},'m');
      if(i===98)assert.equal(judgeCalibration(s,'m').calibrated,false,'99 labels');}
    assert.equal(judgeCalibration(s,'m').calibrated,want,String(agreeN));}finally{s.close();}}
});
test('styleStats is null under 300 bubbles; within: 16% off is not ok, 14% is',()=>{const s=new Store(':memory:');try{
  assert.equal(styleStats(s,'m'),null);assert.equal(within(1,1.16),false);assert.equal(within(1,1.14),true);assert.equal(within(10,8.6),true);}finally{s.close();}});
test('botAsks per1000 is null under 1,000 fan messages; 3 asks in 2,000 is 1.5',()=>{
  const s=new Store(':memory:');try{s.put('conversation','c',{id:'c',creatorId:'m',fan:{name:'x'},state:{offers:[]},platform:{kind:'stacked',linkedAt:0}},'m');
    for(let i=0;i<2000;i++)s.put('message',`m${i}`,{id:`m${i}`,conversationId:'c',role:'fan',content:i<3?'wait are u a bot?':'hey',at:i,status:'received'},'m');
    assert.equal(botAsks(s,'m',0).per1000,1.5);}finally{s.close();}
  const t=new Store(':memory:');try{t.put('conversation','c',{id:'c',creatorId:'m',fan:{name:'x'},state:{offers:[]},platform:{kind:'stacked',linkedAt:0}},'m');
    t.put('message','m1',{id:'m1',conversationId:'c',role:'fan',content:'are you real',at:1,status:'received'},'m');assert.equal(botAsks(t,'m',0).per1000,null);}finally{t.close();}
});
test('drafts and the inbox become pairs once',()=>{const s=new Store(':memory:');try{
  s.put('chat_pair_draft','d1',{id:'d1',bot:['Hello there.'],human:['heyy']},'m');assert.equal(pairsFromDrafts(s,'m',1),1);assert.equal(pairsFromDrafts(s,'m',2),0);
  const dir=mkdtempSync(join(tmpdir(),'lp-'));writeFileSync(join(dir,'run1.json'),JSON.stringify({creatorId:'m',pairs:[{momentId:'x:1',human:['omg'],bot:['Hi.']}]}));
  assert.equal(importInbox(s,3,dir),1);assert.equal(readdirSync(dir).filter(f=>f.endsWith('.json')).length,0);assert.equal(importInbox(s,4,dir),0);}finally{s.close();}});
