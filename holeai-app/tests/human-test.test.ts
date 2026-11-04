// The human test (tools/eval/human-test.ts): cuts from the held-out tail only, her reply never in the context, her earlier
// turns seeded as her own lines, no offer at a cut, and the same seed gives the same cards.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {HOLDOUT,cutsOf,page,seedCut} from '../tools/eval/human-test.ts';
import {INITIAL_CONFIG,type Creator,type Job,type Message} from '../shared/types.ts';
import type {ChatTurn} from '../server/chats.ts';

const turns:ChatTurn[]=Array.from({length:60},(_,i)=>({who:i%2?'her':'him',at:1_700_000_000_000+i*60_000,bubbles:i%2?[`her line ${i}`,`more ${i}`]:[`his line ${i}`]}));

test('cuts: only in the held-out tail, right after his turn, and her reply is never in the context',()=>{
  const cuts=cutsOf(turns,{count:10,context:24,seed:1});
  assert.ok(cuts.length>0);
  for(const c of cuts){
    assert.ok(c.index>=Math.floor(turns.length*HOLDOUT));
    assert.equal(c.her.who,'her');assert.equal(c.fan.who,'him');
    assert.ok(![...c.context,c.fan].some(t=>t===c.her),'her reply is not shown before it is asked for');
    assert.ok(c.context.length<=24);
  }
  assert.deepEqual(cutsOf(turns,{count:10,context:24,seed:1}).map(c=>c.index),cuts.map(c=>c.index),'same seed, same cuts');
  const stickerOnly=[...turns.slice(0,59),{who:'her' as const,at:9e12,bubbles:['[sticker]']}];
  assert.ok(!cutsOf(stickerOnly,{count:30,context:24,seed:1}).some(c=>c.index===59),'a sticker-only reply is not a cut');
});

test('seeding: her earlier turns are her own lines, his go through the normal path; the cut gets a reply and no offer',async()=>{
  const store=new Store(':memory:'),built=await createApplication(store),{app,engine}=built;await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=async(method:string,url:string,payload?:unknown)=>(await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})})).json();
    const creator:Creator={id:'ht',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant'}};
    store.put('creator',creator.id,creator,creator.id);store.put('scripts',creator.id,[],creator.id);store.put('catalog',creator.id,[],creator.id);
    const cut=cutsOf(turns,{count:1,context:6,seed:3})[0];
    const conv=await seedCut(built,store,creator.id,cut,engine.now(),request);
    const msgs=engine.messages(conv.id);
    assert.equal(msgs.filter(m=>m.role==='ai').length,cut.context.filter(t=>t.who==='her').reduce((n,t)=>n+t.bubbles.length,0));
    assert.equal(msgs.at(-1)!.role,'fan');assert.equal(msgs.at(-1)!.signalApplied,false,'the last turn is read by the Brain in the pipeline');
    assert.ok(msgs.filter(m=>m.role==='fan').slice(0,-1).every(m=>m.signalApplied),'earlier turns already read');
    assert.equal(engine.conversation(conv.id).takeover,false,'her seeded lines are not a person taking over');
    const job=engine.queue(conv.id,'replay',undefined,undefined,'two_layer');await engine.generate(job);
    const done=store.get<Job>('job',job.id)!;assert.equal(done.status,'ready');assert.equal(done.decision.offer,undefined);
  }finally{await app.close();store.close();}
});

test('the page escapes text and keeps picks in the browser',()=>{
  const html=page([{id:'c1',context:[{who:'him',bubbles:['<b>hi</b>']}],a:['x'],b:['y']}],'s');
  assert.ok(html.includes('&lt;b&gt;hi&lt;/b&gt;')&&!html.includes('<b>hi</b>'));
  assert.match(html,/localStorage/);assert.match(html,/Download results/);
});
