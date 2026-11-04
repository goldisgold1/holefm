// A turn is his messages until she answers (owner 2026-10-12: "make it count turns, not messages"). Her data groups his
// consecutive messages into one turn (1.56 a turn), and every pacing setting counts these turns.
import test from 'node:test';
import assert from 'node:assert/strict';
import {SESSION_GAP_MS,normalizeState,onDelivered,onFanMessage,onMassPpv,onOutbound} from '../server/ledger.ts';
import {INITIAL_STATE} from '../shared/types.ts';

const MIN=60_000;
test('his burst of messages is one turn; her reply, a person, a mass message or a new session start the next',()=>{
  const s=normalizeState({...INITIAL_STATE(),turns:0});
  onFanMessage(s,1);onFanMessage(s,2);onFanMessage(s,3);
  assert.equal(s.turns,1,'"hey" "u there" "how was ur day" before she answers is one turn');
  onDelivered(s,{stage:'rapport',reasons:[]} as any,'r1',4,[]);onFanMessage(s,5);
  assert.equal(s.turns,2,'after her reply');
  onFanMessage(s,6);assert.equal(s.turns,2);
  onOutbound(s);onFanMessage(s,7);assert.equal(s.turns,3,'after a person replied');
  onMassPpv(s,'mass1',{price:10,mediaIds:['x']},8);onFanMessage(s,9);assert.equal(s.turns,4,'after a mass message');
  s.replied=true;onFanMessage(s,10);assert.equal(s.turns,5,'after her side of synced history');
  onFanMessage(s,11+SESSION_GAP_MS+MIN);assert.equal(s.turns,6,'a new session');
});
