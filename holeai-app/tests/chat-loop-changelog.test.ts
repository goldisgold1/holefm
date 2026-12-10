// Chat loop (plan Task 3): which version of each variable was live each day; every change the loop makes can be removed.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {recordChange,changesSince,liveVersions,undoChange} from '../server/chat-loop/changelog.ts';
import {LIVE_KIND,liveExamples} from '../server/live-learning.ts';

const LINE='made up line for the changelog test';
const ex=(key:string)=>({live:true,key,at:1,step:'rapport',heat:0,fan:['hey'],her:[LINE],worked:0.8,chat:'t'});

test('recordChange then changesSince returns it',()=>{const s=new Store(':memory:');try{
  const c=recordChange(s,{at:1000,creatorId:'m',kind:'line_added',variable:'bank:rapport',by:'loop',reason:'gate passed'});
  assert.deepEqual(changesSince(s,'m',0).map(x=>x.id),[c.id]);assert.equal(changesSince(s,'other',0).length,0);}finally{s.close();}});

test('liveVersions at a day between two changes returns the first one\'s to',()=>{const s=new Store(':memory:');try{
  recordChange(s,{at:1000,creatorId:'m',kind:'prompt_adopted',variable:'prompt:writer.reply',from:'aaa',to:'bbb',by:'loop',reason:'x'});
  recordChange(s,{at:5000,creatorId:'m',kind:'prompt_adopted',variable:'prompt:writer.reply',from:'bbb',to:'ccc',by:'loop',reason:'y'});
  assert.equal(liveVersions(s,'m',3000)['prompt:writer.reply'],'bbb');assert.equal(liveVersions(s,'m',9000)['prompt:writer.reply'],'ccc');
  assert.equal(liveVersions(s,'m',500)['prompt:writer.reply'],undefined);}finally{s.close();}});

test('undoChange of line_added removes the example and sets undoneAt',()=>{const s=new Store(':memory:');try{
  s.put(LIVE_KIND,'m',{examples:[ex('k1'),ex('k2')]},'m');
  const c=recordChange(s,{at:1000,creatorId:'m',kind:'line_added',variable:'bank:rapport',by:'loop',reason:'x',undo:{type:'remove_line',ref:`${LIVE_KIND}:k1`}});
  const u=undoChange(s,c.id,2000);assert.ok(u.undoneAt);assert.deepEqual(liveExamples(s,'m').map(e=>e.key),['k2']);
  assert.ok(changesSince(s,'m',0).some(x=>x.kind==='line_removed'&&x.by==='owner'),'the reverse is recorded');}finally{s.close();}});

test('undoChange twice throws Already undone',()=>{const s=new Store(':memory:');try{
  s.put(LIVE_KIND,'m',{examples:[ex('k1')]},'m');
  const c=recordChange(s,{at:1000,creatorId:'m',kind:'line_added',variable:'bank:rapport',by:'loop',reason:'x',undo:{type:'remove_line',ref:`${LIVE_KIND}:k1`}});
  undoChange(s,c.id,2000);assert.throws(()=>undoChange(s,c.id,3000),/Already undone/);}finally{s.close();}});

test('a Change never contains the line text',()=>{const s=new Store(':memory:');try{
  s.put(LIVE_KIND,'m',{examples:[ex('k1')]},'m');
  const c=recordChange(s,{at:1000,creatorId:'m',kind:'line_added',variable:'bank:rapport',by:'loop',reason:'gate passed',undo:{type:'remove_line',ref:`${LIVE_KIND}:k1`}});
  assert.ok(!JSON.stringify(c).includes(LINE));assert.ok(!JSON.stringify(changesSince(s,'m',0)).includes(LINE));}finally{s.close();}});
