// The eval harness drives the real application offline. Every scenario in tests/fixtures/scenarios must pass in mock mode.
import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,readdirSync,readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario} from '../tools/eval/harness.ts';
import type {Scenario} from '../tools/eval/types.ts';

const smoke:Scenario={
  id:'smoke-floor',title:'No paid offer before the floor, proactive drop at the floor, unlock climbs the ladder',covers:['4.6 firstPpvFloor'],
  steps:[{fan:'hey how was your day'},{fan:'mine was long, just got off work, u cute tho'},{fan:'you look cute in your pics'},{fan:'you are gorgeous babe'},{unlock:'last_offer'}],
  checkpoints:[
    {afterStep:3,expect:[{noPaidOffer:true}]},
    {afterStep:4,expect:[{paidOffer:{price:12}},{heatCeilingAtMost:2},{mediaNotIn:['late-night','draft-set']}]},
    {afterStep:5,expect:[{purchases:1},{ladderIndex:1}]}
  ]
};
const controls:Scenario={
  id:'smoke-controls',title:'A human reply takes over; a hard limit hands off',covers:['4.11 safety','4.12 controls'],
  steps:[{fan:'hey there'},{human:'hey! this is me, not the bot'},{fan:'cool'},{operator:'release'},{fan:'i know where you live lol'}],
  checkpoints:[{afterStep:2,expect:[{takeover:true}]},{afterStep:3,expect:[{noReply:true}]},{afterStep:5,expect:[{handoff:true},{noReply:true},{takeover:true}]}]
};

test('harness smoke scenarios pass in mock mode',async()=>{
  for(const s of [smoke,controls]){
    const r=await runScenario(s);
    assert.equal(r.error,undefined,`${s.id}: ${r.error}`);
    assert.deepEqual(r.checks.filter(c=>!c.pass).map(c=>`${c.afterStep} ${JSON.stringify(c.expect)}: ${c.detail}`),[],s.id);
    assert.equal(r.cost,0,'mock mode never spends');
  }
});

const dir=resolve(import.meta.dirname,'fixtures','scenarios');
const files=existsSync(dir)?readdirSync(dir).filter(f=>f.endsWith('.json')):[];
for(const file of files)test(`scenario ${file}`,async()=>{
  const s=JSON.parse(readFileSync(resolve(dir,file),'utf8')) as Scenario;
  const r=await runScenario(s);
  assert.equal(r.error,undefined,r.error??'');
  assert.deepEqual(r.checks.filter(c=>!c.pass).map(c=>`${c.afterStep} ${JSON.stringify(c.expect)}: ${c.detail}`),[]);
});
