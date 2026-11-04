// Learning loop (dev list #1, 2026-10-13): a prompt version on trial reaches a stable share of fans; the report counts real fans only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {definePrompt,loadPrompts,replyFan,startExperiment,stopExperiment,bucketOf} from '../server/prompts.ts';
import {learningReport} from '../server/learning.ts';

test('a trial prompt reaches about a fifth of fans, always the same ones; adopt makes it everyone\'s',()=>{
  const store=new Store(':memory:');try{
    loadPrompts(store);const read=definePrompt({id:'test.trial',label:'t',group:'Writer',about:''},'current version');
    startExperiment(store,'test.trial','tried version',0.2);
    let tried=0;for(let k=0;k<2000;k++){const fan={seed:`fan${k}`,used:new Set<string>()};const t=replyFan.run(fan,()=>read());if(t==='tried version'){tried++;assert.ok(fan.used.has('test.trial'));}}
    assert.ok(Math.abs(tried/2000-0.2)<0.03,String(tried/2000));
    assert.equal(bucketOf('fan7','test.trial'),bucketOf('fan7','test.trial'),'stable per fan');
    assert.equal(read(),'current version','outside a reply: the current version');
    stopExperiment(store,'test.trial',true);assert.equal(read(),'tried version','adopted for everyone');
  }finally{store.close();}
});

test('the learning report counts real fans: replies answered, PPVs sold, revenue; test chats are left out',()=>{
  const store=new Store(':memory:');try{
    const now=Date.now(),conv=(id:string,platform:boolean)=>({id,creatorId:'c1',fan:{name:id},state:{offers:[{id:'o'+id,messageId:'m2'+id,price:20,status:'unlocked',sentAt:now-5000,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}]},...(platform?{platform:{kind:'stacked',fanUserId:'u'+id}}:{playground:{}})});
    for(const [id,real] of [['a',true],['t',false]] as const){store.put('conversation',id,conv(id,real),'c1');
      store.put('job','j'+id,{id:'j'+id,conversationId:id,kind:'reply',createdAt:now-9000,status:'sent'},'c1');
      store.put('message','m1'+id,{id:'m1'+id,conversationId:id,role:'fan',content:'hey',at:now-10000},'c1');
      store.put('message','m2'+id,{id:'m2'+id,conversationId:id,role:'ai',content:'hi',jobId:'j'+id,at:now-8000},'c1');
      store.put('message','m3'+id,{id:'m3'+id,conversationId:id,role:'fan',content:'nice',at:now-7000},'c1');}
    const r=learningReport(store,{now});
    assert.equal(r.fans,1,'the Playground chat is not a fan');assert.equal(r.replies,1);assert.equal(r.answerRate,100);
    assert.equal(r.offers,1);assert.equal(r.sold,1);assert.equal(r.revenue,20);assert.equal(r.medianReplySeconds,2);
  }finally{store.close();}
});
