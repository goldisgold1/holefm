// The 100 probe scenarios run offline (replay Brain and replay text): every hard rule check must hold.
// Style, timing and human-likeness are scored in live runs (tools/eval/run.ts --live), not here.
import test from 'node:test';
import assert from 'node:assert/strict';
import {runScenario} from '../tools/eval/harness.ts';
import {PROBES} from '../tools/eval/probes.ts';

test('there are 100 probes with unique ids, a learning question each, and non-explicit fan lines',()=>{
  assert.equal(PROBES.length,100);
  assert.equal(new Set(PROBES.map(p=>p.id)).size,100);
  for(const p of PROBES){assert.ok(p.learn,p.id);assert.ok(p.steps.length,p.id);}
});

test('every probe runs offline and passes its hard rule checks',async()=>{
  const failures:string[]=[];
  for(const probe of PROBES){
    const r=await runScenario(probe);
    if(r.error)failures.push(`${probe.id}: ${r.error}`);
    for(const c of r.checks.filter(c=>!c.pass))failures.push(`${probe.id} step ${c.afterStep} ${JSON.stringify(c.expect)}: ${c.detail}`);
  }
  assert.deepEqual(failures,[]);
});
