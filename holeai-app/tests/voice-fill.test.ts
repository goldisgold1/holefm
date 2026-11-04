// Voice fill (tools/eval/voice-fill.ts): her thin moments get her own lines from her real chats; the same filters as "Learn from
// her chats", never a line she already has, the funnel step deciding the moment where it can.
import test from 'node:test';
import assert from 'node:assert/strict';
import {candidatesFor} from '../tools/eval/voice-fill.ts';

test('candidates: one line each, sorted into moments by her funnel step; links, prices, "free" and lines she has are left out',()=>{
  const ex=(step:string,her:string,worked=1,fan=['hey'])=>({step,fan,her:[her],worked});
  const pool=candidatesFor([
    ex('haggle','hmm i can do a lil less just for u'),ex('opener','heyy welcome in cutie'),ex('payoff','omg did u like it'),
    ex('drop','only $20 babe'),ex('rapport','check my link https://x.co'),ex('nudge','its free for u'),ex('opener','already mine'),
    {step:'heated',fan:['x'],her:['two','bubbles'],worked:1},
  ],['already mine']);
  assert.deepEqual(pool.get('negotiate')?.map(c=>c.text),['hmm i can do a lil less just for u'],'her haggle turn is a negotiating line');
  assert.deepEqual(pool.get('greeting')?.map(c=>c.text),['heyy welcome in cutie'],'not the line she already has');
  assert.deepEqual(pool.get('after_buy')?.map(c=>c.text),['omg did u like it']);
  assert.equal(pool.get('drop'),undefined,'a price is never a voice line');assert.equal(pool.get('nudge'),undefined,'"free" is never one either');
  assert.ok(![...pool.values()].flat().some(c=>/https|two/.test(c.text)),'no links; only single-message turns');
});
