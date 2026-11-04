// QA 2026-10-13: the server read every job and every message to find the few it needed (98% CPU at 2,776 jobs, so a 2 s AI answer
// waited ~30 s). Active jobs, one chat's messages, today's costs and the total now come straight from SQLite through indexes.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';

test('indexed reads return the same rows as filtering everything',()=>{
  const s=new Store(':memory:');try{
    const now=Date.now(),day=Date.parse(new Date().toISOString().slice(0,10));
    for(let i=0;i<50;i++)s.put('job',`j${i}`,{id:`j${i}`,conversationId:i%2?'a':'b',status:i<3?'pending':i<5?'scheduled':'sent',cost:0.01,createdAt:i<10?now:day-86_400_000},'c1');
    s.put('usage','u1',{cost:0.5,createdAt:now},'c1');
    for(let i=0;i<20;i++)s.put('message',`m${i}`,{id:`m${i}`,conversationId:i%4?'a':'b',role:'ai',content:`hi ${i}`,at:i},'c1');
    assert.deepEqual(s.byStatus<any>('job',['pending','scheduled']).map(j=>j.id).sort(),['j0','j1','j2','j3','j4']);
    assert.deepEqual(s.byConversation<any>('message','b').map(m=>m.id).sort(),s.all<any>('message').filter(m=>m.conversationId==='b').map(m=>m.id).sort());
    assert.equal(Math.round(s.sumOf(['job','usage'],'cost')*100),100,'50 × 1¢ + 50¢');
    assert.equal(s.createdSince<any>(['job','usage'],day).length,11,"today's 10 jobs and the usage row");
    assert.equal(s.latest<any>('message','c1',5).length,5);
    assert.deepEqual(s.byStatus('job',[]),[]);
  }finally{s.close();}
});
