// Chat loop (plan Task 7): the bot's best replies join its examples by themselves once they pass the gate (Vincent vetoes on the
// weekly page instead of approving each one); the bot's own lines stay under half of the bank; overused lines retire.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {autoAdd,botShare,overused,retire} from '../server/chat-loop/auto-add.ts';
import {LIVE_KIND,liveExamples} from '../server/live-learning.ts';
import {learningCycle,weekStart} from '../server/learn-cycle.ts';

const now=Date.now(),t0=Math.max(weekStart(now)+1000,now-3_600_000);
function reply(s:Store,id:string,line:string,answer='not much just chilling at home after work, u?'){
  s.put('conversation',id,{id,creatorId:'m',fan:{name:id},state:{turns:3,offers:[]},platform:{kind:'stacked',linkedAt:1}},'m');
  s.put('message',`${id}-f1`,{id:`${id}-f1`,conversationId:id,role:'fan',content:'hey whats up',at:t0,status:'received'},'m');
  s.put('job',`${id}-j`,{id:`${id}-j`,conversationId:id,kind:'reply',status:'sent',createdAt:t0+1000,decision:{stage:'rapport',beat:'rapport'}},'m');
  s.put('message',`${id}-a1`,{id:`${id}-a1`,conversationId:id,role:'ai',content:line,at:t0+2000,status:'sent',jobId:`${id}-j`,platformStatus:'sent'},'m');
  s.put('message',`${id}-f2`,{id:`${id}-f2`,conversationId:id,role:'fan',content:answer,at:t0+60_000,status:'received'},'m');
}
const hers=(s:Store,n:number)=>s.put('playbook','m',{key:'k',examples:Array.from({length:n},(_,i)=>({step:'rapport',heat:0,fan:['hi'],her:[`her own ${i}`],worked:0.5})),shapes:{}},'m');
const pass=async()=>({passed:true,score:1,baseline:0.5,n:30,flagsFailed:[]});
const fail=async()=>({passed:false,score:0.2,baseline:0.5,n:30,flagsFailed:[]});

test('a passing batch is added and each line has a Change with an undo',async()=>{const s=new Store(':memory:');try{
  hers(s,50);reply(s,'a','omg hii just got back from the gym lol what are u up to');
  const r=await autoAdd(s,'m',now,pass);assert.equal(r.added,1);assert.equal(liveExamples(s,'m').length,1);
  const ch=s.all<any>('chat_change','m');assert.equal(ch.length,1);assert.equal(ch[0].kind,'line_added');assert.equal(ch[0].undo.type,'remove_line');
  assert.equal((await autoAdd(s,'m',now,pass)).added,0,'nothing twice');}finally{s.close();}});

test('a failing gate adds nothing',async()=>{const s=new Store(':memory:');try{
  hers(s,50);reply(s,'a','omg hii just got back from the gym lol what are u up to');
  assert.equal((await autoAdd(s,'m',now,fail)).added,0);assert.equal(liveExamples(s,'m').length,0);}finally{s.close();}});

test('no add when the bot share would pass 50%',async()=>{const s=new Store(':memory:');try{
  hers(s,51);s.put(LIVE_KIND,'m',{examples:Array.from({length:49},(_,i)=>({live:true,key:`k${i}`,at:1,step:'rapport',heat:0,fan:['x'],her:[`bot line number ${i} here`],worked:0.7}))},'m');
  reply(s,'a','omg hii just got back from the gym lol what are u up to');reply(s,'b','heyy what are u doing tonight cutie','nothing much just bored lol wbu');
  reply(s,'c','aww thats so sweet of u to say','haha i mean it tho, u seem fun');
  const r=await autoAdd(s,'m',now,pass);assert.equal(r.added+r.blocked,3);assert.ok(r.added<=2);
  assert.ok(botShare(s,'m').share<=0.5);}finally{s.close();}});

test('a near-duplicate of a bank line is skipped',async()=>{const s=new Store(':memory:');try{
  hers(s,50);s.put(LIVE_KIND,'m',{examples:[{live:true,key:'k',at:1,step:'rapport',heat:0,fan:['x'],her:['omg hii just got back from the gym lol what are u up to'],worked:0.7}]},'m');
  reply(s,'a','omg hii just got back from the gym haha what are u up to');assert.equal((await autoAdd(s,'m',now,pass)).added,0);}finally{s.close();}});

test('overused is not on record yet, and retire never touches her lines',()=>{const s=new Store(':memory:');try{
  hers(s,5);assert.deepEqual(overused(s,'m',now),[]);assert.equal(retire(s,'m',now),0);assert.equal((s.get<any>('playbook','m')).examples.length,5);}finally{s.close();}});

test('learningCycle no longer creates learn_queue rows',()=>{const s=new Store(':memory:');try{
  s.put('creator','m',{id:'m',name:'M',platform:'stacked',config:{},revision:1},'m');reply(s,'a','omg hii just got back from the gym lol what are u up to');
  learningCycle(s,now,false);assert.equal(s.all('learn_queue').length,0);}finally{s.close();}});
