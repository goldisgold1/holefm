// Playground chats: replies come at once, placeholder PPVs can be sold (only here), and "New context" starts a new session.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Creator,type Job,type Message} from '../shared/types.ts';

const owner:Creator={id:'pg-owner',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'natural',vaultAutoSelect:false,pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:1,coldThreshold:5}}};
async function fixture(){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const call=async(method:string,url:string,payload?:any)=>{const r=await app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});if(r.statusCode>=400)throw new Error(r.body);return r.json();};
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const fan={name:'Josh',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true};
  return {store,engine,call,fan,close:async()=>{await app.close();store.close();}};
}

test('a Playground chat sells placeholder PPVs at ladder prices with no real vault, and replies are due at once',async()=>{
  const f=await fixture();try{
    const conv=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto',playground:{placeholders:true}});
    for(const content of ['hey cutie 😍','ur so pretty babe','kiss kiss 😘']){
      await f.call('POST',`/api/conversations/${conv.id}/messages`,{content,eventId:randomUUID(),role:'fan',autoGenerate:true,source:'replay',pipeline:'two_layer'});
      for(let i=0;i<4;i++)await f.engine.tick(),await new Promise(r=>setTimeout(r,20));
    }
    const sent=f.engine.messages(conv.id).filter((m:Message)=>m.role==='ai');
    const offer=sent.find(m=>(m.offer?.price??0)>0);
    assert.ok(offer,'a placeholder PPV went out');assert.ok(offer!.offer!.media.every(m=>(m as any).placeholder),'only placeholder sets');assert.equal(offer!.offer!.price,12,'at the first ladder price');
    assert.ok(f.store.all<Job>('job').every(j=>j.dueAt-j.createdAt<2000),'no reply delay in the Playground');
    // Unlocking the placeholder works like a real purchase.
    await f.call('POST',`/api/conversations/${conv.id}/purchase`,{messageId:offer!.id});
    assert.equal(f.engine.conversation(conv.id).state.purchases,1);
  }finally{await f.close();}
});

test('placeholders never reach a normal chat, and only Playground chats can jump ahead',async()=>{
  const f=await fixture();try{
    const normal=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto'});
    assert.equal(f.engine.catalogFor(f.engine.conversation(normal.id)).length,0);
    await assert.rejects(f.call('POST',`/api/conversations/${normal.id}/new-context`,{hours:8}),/Only Playground chats/);
    const pg=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto',playground:{placeholders:true}});
    assert.equal(f.engine.catalogFor(f.engine.conversation(pg.id)).filter(m=>!m.life).length,6);assert.equal(f.engine.catalogFor(f.engine.conversation(pg.id)).filter(m=>m.life).length,8,'and placeholder life photos to try');
    await f.call('PATCH',`/api/conversations/${pg.id}`,{playground:{placeholders:false}});
    assert.equal(f.engine.catalogFor(f.engine.conversation(pg.id)).length,0,'switched off in the chat header');
  }finally{await f.close();}
});

test('"New context" moves the chat 8 hours back, so his next message starts a new session',async()=>{
  const f=await fixture();try{
    const pg=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto',playground:{placeholders:true}});
    await f.call('POST',`/api/conversations/${pg.id}/messages`,{content:'hey',eventId:randomUUID(),role:'fan'});
    const before=f.engine.conversation(pg.id).state.sessionId;
    await f.call('POST',`/api/conversations/${pg.id}/new-context`,{hours:8});
    await f.call('POST',`/api/conversations/${pg.id}/messages`,{content:'hey again',eventId:randomUUID(),role:'fan'});
    assert.notEqual(f.engine.conversation(pg.id).state.sessionId,before,'a new session');
  }finally{await f.close();}
});

test('a Playground chat can carry its own test settings (aggressiveness, pacing, ladder); her page and real chats keep theirs',async()=>{
  const f=await fixture();try{
    const pg=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto',playground:{placeholders:true}});
    const normal=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto'});
    await f.call('PATCH',`/api/conversations/${pg.id}`,{playground:{placeholders:true,config:{aggroMult:2.5,pacing:{firstPpvFloor:4},funnelSteps:[{kind:'ppv',priceUsd:20}]}}});
    const test=f.engine.creatorFor(f.engine.conversation(pg.id)).config;
    assert.equal(test.aggroMult,2.5);assert.deepEqual(test.pacing,{rapportTurns:1,firstPpvFloor:4,hotTurns:1,coldThreshold:5},'pacing merges field by field');assert.equal(test.funnelSteps?.[0].priceUsd,20);
    assert.equal(f.engine.creatorFor(f.engine.conversation(normal.id)).config.aggroMult,INITIAL_CONFIG.aggroMult,'a real chat keeps her page settings');
    assert.equal(f.engine.creator(owner.id).config.pacing?.firstPpvFloor,2,'her page is untouched');
    assert.equal(f.engine.decision(pg.id).funnel?.thresholds.firstPpvFloor,4,'the funnel tracker shows the test pacing');
    await assert.rejects(f.call('PATCH',`/api/conversations/${pg.id}`,{playground:{placeholders:true,config:{aggroMult:9}}}),/aggroMult/,'test settings are checked like her page settings');
  }finally{await f.close();}
});

test('Playground: the funnel tracker follows test settings, and her reply can be saved as a voice line under its moment',async()=>{
  const f=await fixture();try{
    const conv=await f.call('POST','/api/conversations',{creatorId:owner.id,fan:f.fan,mode:'auto',playground:{placeholders:true}});
    let d=await f.call('GET',`/api/conversations/${conv.id}`);
    assert.equal(d.tracker.firstPpvFloor,2);assert.equal(d.tracker.rapportTurns,1);assert.equal(d.tracker.aggro,1);assert.equal(d.tracker.level,'relaxed');
    assert.deepEqual(d.tracker.ladder.map((s:any)=>s.price).slice(0,2),[12,18]);assert.equal(d.tracker.ladder[0].status,'next');
    // Test settings change only this chat; her own settings stay.
    await f.call('PATCH',`/api/conversations/${conv.id}`,{playground:{placeholders:true,config:{aggroMult:2.5,pacing:{firstPpvFloor:5},negotiation:{enabled:false}}}});
    d=await f.call('GET',`/api/conversations/${conv.id}`);
    assert.equal(d.tracker.aggro,2.5);assert.equal(d.tracker.level,'max');assert.equal(d.tracker.firstPpvFloor,5);assert.equal(d.tracker.rapportTurns,1,'other pacing kept');assert.equal(d.tracker.negotiation.enabled,false);
    assert.notEqual(f.engine.creator(owner.id).config.aggroMult,2.5,'her settings unchanged');assert.equal(f.engine.creator(owner.id).config.pacing?.firstPpvFloor,2);
    // Replies written by the model carry their moment (replay replies are placeholder text and never saved).
    const job={voiceMoment:'greeting' as const};
    const saved=await f.call('POST',`/api/creators/${owner.id}/voice-lines`,{text:'heyy u 🥰 how was ur day',moment:job.voiceMoment});
    assert.equal(saved.added,true);
    const cfg=f.engine.creator(owner.id).config;
    assert.ok(cfg.voiceExamples!.includes('heyy u 🥰 how was ur day'));assert.equal(cfg.voiceCategories!['heyy u 🥰 how was ur day'],job.voiceMoment);
    assert.equal((await f.call('POST',`/api/creators/${owner.id}/voice-lines`,{text:'heyy u 🥰 how was ur day',moment:'flirty'})).added,false,'no duplicate line');
    assert.equal(f.engine.creator(owner.id).config.voiceCategories!['heyy u 🥰 how was ur day'],'flirty','its moment can be changed');
    await f.call('POST',`/api/creators/${owner.id}/voice-lines`,{text:'did u open it yet 👀',moment:'nudge',level:'max'});
    assert.equal(f.engine.creator(owner.id).config.voiceLevels!['did u open it yet 👀'],'max','a selling moment keeps its level');
  }finally{await f.close();}
});
