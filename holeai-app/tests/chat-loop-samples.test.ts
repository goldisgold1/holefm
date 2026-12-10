// Chat loop (plan 2026-11-22, Task 2): samples are counts, never weeks; under the count a stat says "still collecting" and has no rate.
import test from 'node:test';
import assert from 'node:assert/strict';
import {N,MARK,stat} from '../server/chat-loop/types.ts';

test('under the count: collecting, no rate',()=>{const s=stat(3,22,N.FIRST_READ,N.FIRST_VERDICT);
  assert.equal(s.state,'collecting');assert.equal(s.rate,undefined);assert.equal(s.text,'still collecting 22/50');});
test('at 50 a read, at 100 a verdict',()=>{assert.equal(stat(6,50,50,100).state,'read');assert.equal(stat(6,50,50,100).rate,0.12);
  assert.equal(stat(12,100,50,100).state,'verdict');});
test('the decided values',()=>{assert.deepEqual([N.TRIAL_REPLIES,N.SETTINGS_OFFERS,N.REPEAT_READ,N.RENEWAL_DUE,N.BLIND_PAIRS],[300,60,30,30,80]);
  assert.deepEqual([MARK.FIRST_PPV,MARK.REPEAT,MARK.WHALE_USD,MARK.PRICE_MIN,MARK.PRICE_MAX],[0.12,0.30,200,10,80]);});
