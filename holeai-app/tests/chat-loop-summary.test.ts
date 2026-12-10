// Chat loop (plan Task 4): the summary row hole.fm reads holds counts only, never a message.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {writeSummary} from '../server/chat-loop/summary.ts';

const LINE='a made up line nobody should ever see in the summary';
test('summary JSON contains no message text and says collecting below the counts',()=>{const s=new Store(':memory:');try{
  const t=Date.UTC(2026,9,1);
  s.put('conversation','a',{id:'a',creatorId:'m',fan:{name:'Fan'},state:{offers:[]},takeover:false,platform:{kind:'telegram',linkedAt:0}},'m');
  s.put('message','a1',{id:'a1',conversationId:'a',role:'fan',content:LINE,at:t,status:'received'},'m');
  s.put('message','a2',{id:'a2',conversationId:'a',role:'ai',content:LINE,at:t+1000,status:'sent',jobId:'j'},'m');
  const sum=writeSummary(s,'m',t+5000);
  assert.ok(!JSON.stringify(sum).includes(LINE));assert.ok(!JSON.stringify(s.get('meta','chat_loop_summary:m')).includes(LINE));
  assert.equal(sum.v,1);assert.equal(sum.fans.chatted,0);assert.equal(sum.other.telegram.chatted,1);// CHATLEARN PKG 1129: a Telegram chat is kept apart, never judgedassert.equal(sum.firstPpv.state,'collecting');assert.equal(sum.readable.telegram,1);
  assert.equal(sum.loop.reviewDue,true);}finally{s.close();}});
