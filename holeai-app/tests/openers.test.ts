// The opener check's rules (tools/eval/openers.ts): what counts as a bare hello, and what is wrong with her first reply.
import test from 'node:test';
import assert from 'node:assert/strict';
import {openerKind,openerProblems} from '../tools/eval/openers.ts';
import type {TurnRecord} from '../tools/eval/harness.ts';

const turn=(x:Partial<TurnRecord>):TurnRecord=>({step:1,kind:'fan',bubbles:['heyy','hows ur night going'],rejections:[],cost:0,status:'sent',...x});
test('a bare hello, a burst of hellos, a question and a flirt are told apart',()=>{
  assert.equal(openerKind(['Hey']),'hello');assert.equal(openerKind(['hey babe 😘']),'hello');assert.equal(openerKind(['hi','hello?']),'hello');
  assert.equal(openerKind(['hey how are you?']),'question');
});
test('on a hello: no story about her day, no new topic, no photo or PPV, two bubbles at most',()=>{
  assert.deepEqual(openerProblems('hello',['Hey'],turn({})),[]);
  assert.ok(openerProblems('hello',['Hey'],turn({move:'her_life'})).some(p=>/story about her day/.test(p)));
  assert.ok(openerProblems('hello',['Hey'],turn({bubbles:['hey','just got back from the gym','so tired lol']})).length>=2);
  assert.ok(openerProblems('hello',['Hey'],turn({offer:{price:0,mediaIds:['x'],origin:'life'}})).some(p=>/photo from her day/.test(p)));
  assert.ok(openerProblems('hello',['Hey'],turn({offer:{price:18,mediaIds:['x']}})).some(p=>/sold/.test(p)));
  assert.deepEqual(openerProblems('hello',['hey wyd'],turn({move:'her_life',bubbles:['heyy','just chilling in bed hbu']})),[],'he asked what she is up to');
});
