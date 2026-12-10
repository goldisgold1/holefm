// The Learning Loop's weekly cycle (server/learn-cycle.ts): real fans only, flagged replies out, her best lines wait for approval
// (never a near-duplicate), approved lines join her examples, trials roll back on their own, versions can be undone, and her own
// lines stay at least 70% of what the writer is shown.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {decideQueue,nearDuplicate,queueOf,refreshQueue,scoreReplies,autoRollout,undoVersion,weekStart} from '../server/learn-cycle.ts';
import {liveExamples} from '../server/live-learning.ts';
import {definePrompt,loadPrompts,startExperiment,stopExperiment,experimentsNow,savePrompt,listPrompts} from '../server/prompts.ts';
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

// chat-loop-1122: trials are decided by counts (300 replies a group, sale rate only at 60 offers a group), never by the calendar.
function arm(store:Store,id:string,n:number,o:{answered:number;tried:boolean;offers?:number;sold?:number}){
  const t0=Date.now()+60_000;
  for(let i=0;i<n;i++){const c=`${id}${o.tried?'t':'r'}${i}`,offers=i<(o.offers??0)?[{id:`o${c}`,messageId:`${c}-a`,price:10,status:i<(o.sold??0)?'unlocked':'sent',sentAt:t0+i,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}]:[];
    store.put('conversation',c,{id:c,creatorId:'c1',fan:{name:c},state:{turns:3,offers},platform:{kind:'stacked',linkedAt:1}},'c1');
    store.put('job',`${c}-j`,{id:`${c}-j`,conversationId:c,kind:'reply',status:'sent',createdAt:t0+i,variants:o.tried?[id]:[]},'c1');
    store.put('message',`${c}-a`,{id:`${c}-a`,conversationId:c,role:'ai',content:'x',at:t0+i,status:'sent',jobId:`${c}-j`,platformStatus:'sent'},'c1');
    if(i<o.answered)store.put('message',`${c}-f`,{id:`${c}-f`,conversationId:c,role:'fan',content:'y',at:t0+i+60_000,status:'received'},'c1');}
}
test('no decision under 300 replies a group, even 60 days later',()=>{
  const store=new Store(':memory:');try{
    loadPrompts(store);definePrompt({id:'test.c1',label:'C1',group:'Writer',about:''},'current');startExperiment(store,'test.c1','tried');
    arm(store,'test.c1',299,{answered:200,tried:true});arm(store,'test.c1',400,{answered:100,tried:false});
    assert.equal(autoRollout(store,Date.now()+60*86_400_000).length,0);assert.ok(experimentsNow()['test.c1'],'still running');
    stopExperiment(store,'test.c1');}finally{store.close();}
});
test('300/300 and not worse: adopted, answer rate alone while sale rate is still collecting; a Change is recorded',()=>{
  const store=new Store(':memory:');try{
    store.put('creator','c1',{id:'c1',name:'M',platform:'stacked',config:{},revision:1},'c1');
    loadPrompts(store);definePrompt({id:'test.c2',label:'C2',group:'Writer',about:''},'current');startExperiment(store,'test.c2','tried');
    arm(store,'test.c2',300,{answered:200,tried:true,offers:10,sold:1});arm(store,'test.c2',300,{answered:150,tried:false,offers:10,sold:5});
    const [v]=autoRollout(store,Date.now()+86_400_000);assert.equal(v.action,'adopted');assert.match(v.reason,/sale rate still collecting 10\/60/);
    assert.ok(store.all<any>('chat_change','c1').some(c=>c.kind==='prompt_adopted'&&c.undo?.type==='restore_prompt'));}finally{store.close();}
});
test('300/300 with 60+ offers each and worse on sales: rolled back',()=>{
  const store=new Store(':memory:');try{
    loadPrompts(store);const read=definePrompt({id:'test.c3',label:'C3',group:'Writer',about:''},'current');startExperiment(store,'test.c3','tried');
    arm(store,'test.c3',300,{answered:200,tried:true,offers:60,sold:5});arm(store,'test.c3',300,{answered:150,tried:false,offers:60,sold:20});
    const [v]=autoRollout(store,Date.now()+86_400_000);assert.equal(v.action,'rolled_back');assert.equal(read(),'current');}finally{store.close();}
});
test('the default trial share is 10%',()=>{
  const store=new Store(':memory:');try{loadPrompts(store);definePrompt({id:'test.c4',label:'C4',group:'Writer',about:''},'current');
    startExperiment(store,'test.c4','tried');assert.equal(experimentsNow()['test.c4'].share,0.1);stopExperiment(store,'test.c4');}finally{store.close();}
});
test('a kept change can be undone',()=>{
  const store=new Store(':memory:');try{
    loadPrompts(store);definePrompt({id:'test.cycle',label:'Cycle test',group:'Writer',about:''},'current');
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
