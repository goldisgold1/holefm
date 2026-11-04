// Follow-ups when he goes quiet (server/followups.ts, owner 2026-10-11): "u there?" 2–3 minutes after he stops answering; if he
// asked her to wait, she checks back when that time is up; never a goodbye; nothing inside her quiet hours.
import test from 'node:test';
import assert from 'node:assert/strict';
import {afterQuietHours,GOODBYE,inQuietHours,pingDelayMs,waitMinutes} from '../server/followups.ts';

test('he asks her to wait: how long, from his own words',()=>{
  assert.equal(waitMinutes('give me 15 mins'),15);
  assert.equal(waitMinutes('brb'),10);
  assert.equal(waitMinutes('one sec'),5);
  assert.equal(waitMinutes('busy for a few hours, talk soon'),180);
  assert.equal(waitMinutes('back in an hour'),60);
  assert.equal(waitMinutes('ill text u after work'),240);
  assert.equal(waitMinutes('haha ur so cute'),undefined);
  assert.equal(waitMinutes('i worked 10 hours today'),undefined,'telling her about his day is not asking her to wait');
});

test('a goodbye is never pinged; "u there?" comes 2–3 minutes after her reply',()=>{
  for(const t of ['gn babe','gotta go','ttyl','going to bed'])assert.ok(GOODBYE.test(t),t);
  assert.ok(!GOODBYE.test('what are u up to'));
  for(let seed=0;seed<200;seed+=7){const ms=pingDelayMs(2,seed);assert.ok(ms>=120_000&&ms<180_000,String(ms));}
});

test('nothing inside her quiet hours: a check-back due then waits until they end',()=>{
  const cfg={quietHours:{start:1,end:9,tzOffset:0}},at=(h:number)=>Date.UTC(2026,9,12,h,0);
  assert.equal(inQuietHours(cfg,at(3)),true);assert.equal(inQuietHours(cfg,at(12)),false);
  assert.equal(new Date(afterQuietHours(cfg,at(3))).getUTCHours(),9);
  assert.equal(afterQuietHours(cfg,at(12)),at(12),'outside quiet hours: as is');
  assert.equal(inQuietHours({},at(3)),false,'no quiet hours set');
});
