// The Learning Loop's weekly cycle (server/learn-cycle.ts): real fans only, flagged replies out, her best lines wait for approval
// (never a near-duplicate), approved lines join her examples, trials roll back on their own, versions can be undone, and her own
// lines stay at least 70% of what the writer is shown.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {decideQueue,nearDuplicate,queueOf,refreshQueue,scoreReplies,autoRollout,undoVersion,weekStart} from '../server/learn-cycle.ts';
import {liveExamples} from '../server/live-learning.ts';
import {definePrompt,loadPrompts,startExperiment,experimentsNow,savePrompt,listPrompts} from '../server/prompts.ts';
import {pickPlay,type PlayExample} from '../server/playbook.ts';

const conv=(id:string,o:{real?:boolean}={})=>({id,creatorId:'c1',fan:{name:id},state:{turns:3,offers:[]},...(o.real===false?{playground:{placeholders:false}}:{platform:{kind:'stacked',linkedAt:1}})});
function chat(store:Store,id:string,t0:number,reply:string,answer?:string,o:{real?:boolean;flag?:boolean}={}){
  store.put('conversation',id,conv(id,o),'c1');
  store.put('message',`${id}-f1`,{id:`${id}-f1`,conversationId:id,role:'fan',content:'hey whats up',at:t0,status:'received'},'c1');
  store.put('job',`${id}-j`,{id:`${id}-j`,conversationId:id,kind:'reply',status:'sent',createdAt:t0+1000,decision:{stage:'rapport',beat:'rapport'}},'c1');
  store.put('message',`${id}-a1`,{id:`${id}-a1`,conversationId:id,role:'ai',content:reply,at:t0+2000,status:'sent',jobId:`${id}-j`,platformStatus:'sent'},'c1');
  if(answer)store.put('message',`${id}-f2`,{id:`${id}-f2`,conversationId:id,role:'fan',content:answer,at:t0+60_000,status:'received'},'c1');
  if(o.flag)store.put('qa_feedback',`${id}-fb`,{id:`${id}-fb`,conversationId:id,creatorId:'c1',jobId:`${id}-j`,kind:'flag',tags:['Too pushy'],at:t0+70_000},'c1');
}

test('the week: replies to real fans are scored on what followed; flagged and Playground replies are left out; her best lines wait for approval',()=>{
  const store=new Store(':memory:');try{
    const now=Date.now(),t0=Math.max(weekStart(now)+1000,now-3_600_000);
    chat(store,'a',t0,'omg hii, just got back from the gym lol what are u up to','not much just chilling at home after work, u?');
    chat(store,'b',t0,'omg hii, just got back from the gym haha what are u up to','lol nothing much');
    chat(store,'c',t0,'heyy what r u doing tonight','working sadly',{flag:true});
    chat(store,'d',t0,'test line in a test chat','nice',{real:false});
    chat(store,'e',t0,'u there?');
    const scored=scoreReplies(store,'c1',weekStart(now),now+1);
    assert.deepEqual(scored.map(s=>s.conversationId).sort(),['a','b','e'],'flagged and Playground replies are out');
    assert.ok(scored.find(s=>s.conversationId==='a')!.score>scored.find(s=>s.conversationId==='e')!.score,'an answered reply scores higher than silence');
    assert.equal(refreshQueue(store,'c1',now+1),1,'the near-duplicate of the best line is not queued');
    const [q]=queueOf(store,'c1');assert.equal(q.conversationId,'a');assert.equal(q.status,'pending');
    decideQueue(store,q.id,true);
    const kept=liveExamples(store,'c1');assert.equal(kept.length,1);assert.equal(kept[0].her[0],'omg hii, just got back from the gym lol what are u up to');
    assert.equal(refreshQueue(store,'c1',now+1),0,'nothing twice');
    assert.equal(nearDuplicate('omg hii what are u up to','omg hii what r u up to tonight'),true);
  }finally{store.close();}
});

test('a trial without enough replies in 21 days rolls back on its own; a kept change can be undone',()=>{
  const store=new Store(':memory:');try{
    loadPrompts(store);const read=definePrompt({id:'test.cycle',label:'Cycle test',group:'Writer',about:''},'current');
    startExperiment(store,'test.cycle','tried');
    const later=Date.now()+22*86_400_000,[v]=autoRollout(store,later);
    assert.equal(v.action,'rolled_back');assert.match(v.reason,/Not enough/);assert.equal(experimentsNow()['test.cycle'],undefined);assert.equal(read(),'current');
    savePrompt(store,'test.cycle','kept version');
    store.put('learning_version','v1',{id:'v1',at:Date.now(),promptId:'test.cycle',label:'Cycle test',action:'adopted',reason:'better',previous:null});
    undoVersion(store,'v1');assert.equal(listPrompts().find(p=>p.id==='test.cycle')!.edited,false,'back to the default');
  }finally{store.close();}
});

test('the writer is shown her own lines at least 70% of the time; the bot\'s learned lines only fill in',()=>{
  const ex=(her:string,live:boolean,worked:number):PlayExample=>({step:'rapport',heat:0,fan:['hey'],her:[her],worked,chat:her,...(live?{live:true}:{})} as PlayExample);
  const bank=[ex('h1',false,0.5),ex('h2',false,0.5),ex('h3',false,0.5),ex('l1',true,0.9),ex('l2',true,0.9),ex('l3',true,0.9)];
  for(const seed of ['a','b','c','d']){const p=pickPlay(bank,{step:'rapport',ceiling:3,seed});assert.equal(p.length,3);assert.equal(p.filter(e=>(e as any).live).length,0,seed);}
  const few=[ex('h1',false,0.5),ex('l1',true,0.9),ex('l2',true,0.9),ex('l3',true,0.9)];
  const p=pickPlay(few,{step:'rapport',ceiling:3,seed:'x'});assert.equal(p.length,3);assert.equal(p.filter(e=>!(e as any).live).length,1,'she has one line: it is shown, the rest fill in');
});
