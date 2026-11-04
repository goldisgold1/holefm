// Fan Center, AI dossier and Custom requests: the retained dashboard reads HoleAI's records, and the writer uses them.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {fanKey} from '../server/crm.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type MemoryFact,type Message} from '../shared/types.ts';

const owner:Creator={id:'crm-owner',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant',restrictions:{customVideos:true}}};
async function fixture(){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  store.put('lists',owner.id,[{id:'w',name:'Whales',type:'custom'}],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Josh',nickname:'',lists:['w'],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:{...INITIAL_STATE(),offers:[{id:'o',messageId:'m-offer',source:'ladder',mediaIds:['a'],price:25,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0,resolvedAt:Date.now()}],purchases:1},
    revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,owner.id);
  return {store,engine,request,conv,close:async()=>{await app.close();store.close();}};
}
const fact=(conv:Conversation,key:string,value:string,accepted=true):MemoryFact=>({id:randomUUID(),conversationId:conv.id,key,value,sourceMessageIds:['m1'],provenance:accepted?'operator':'model_suggestion',accepted,updatedAt:Date.now()});

test('Fan Center lists HoleAI fans with spend, lists and the team note; the note reaches the writer',async()=>{
  const f=await fixture();try{
    let fans=(await f.request('GET',`/api/creators/${owner.id}/fans`)).json();
    assert.equal(fans.fans.length,1);assert.equal(fans.fans[0].id,fanKey(f.conv));assert.equal(fans.fans[0].spend,25);assert.equal(fans.fans[0].ppvCount,1);
    assert.deepEqual(fans.lists,[{id:'w',name:'Whales',type:'custom',count:1}]);
    assert.equal((await f.request('PUT',`/api/creators/${owner.id}/fans/${fanKey(f.conv)}/note`,{note:'Likes being remembered. Birthday in March.'})).json().ok,true);
    fans=(await f.request('GET',`/api/creators/${owner.id}/fans`)).json();assert.equal(fans.fans[0].note,'Likes being remembered. Birthday in March.');
    const conv=f.engine.conversation(f.conv.id),ctx=f.engine.writerContext(conv,owner,owner.config,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},replayBrain([{id:'m',conversationId:conv.id,role:'fan',content:'hey',at:1,status:'received'} as Message]),[],[]);
    assert.match(ctx.system,/Team note about him[^\n]*Birthday in March/);
  }finally{await f.close();}
});

test('AI dossier shows accepted facts only; "do not mention" becomes a hard writer rule',async()=>{
  const f=await fixture();try{
    for(const m of [fact(f.conv,'job','Software sales'),fact(f.conv,'birthday','March 14'),fact(f.conv,'do not mention','his ex; work stress'),fact(f.conv,'age','99',false)])f.store.put('memory',m.id,m,owner.id);
    const dossier=(await f.request('GET',`/api/creators/${owner.id}/fans/${fanKey(f.conv)}/dossier`)).json();
    assert.equal(dossier.empty,false);assert.equal(dossier.job,'Software sales');assert.equal(dossier.birthday,'March 14');
    assert.deepEqual(dossier.doNotMention,['his ex','work stress']);assert.equal(dossier.age,undefined,'an unaccepted guess is never shown as a fact');
    const conv=f.engine.conversation(f.conv.id),memories=f.store.all<MemoryFact>('memory',owner.id);
    const ctx=f.engine.writerContext(conv,owner,owner.config,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},replayBrain([{id:'m',conversationId:conv.id,role:'fan',content:'hey',at:1,status:'received'} as Message]),[],memories);
    assert.match(ctx.system,/Never bring up: his ex; work stress\./);
    assert.equal((await f.request('GET',`/api/creators/${owner.id}/fans/unknown-fan/dossier`)).json().empty,true);
  }finally{await f.close();}
});

test('Custom requests: the team logs one, the writer knows it is open, a finished one drops out; statuses are validated',async()=>{
  const f=await fixture();try{
    const made=(await f.request('POST',`/api/creators/${owner.id}/customs`,{fanId:fanKey(f.conv),type:'video',priceUsd:120,request:'5 min video in the red outfit'})).json();
    assert.equal(made.ok,true);assert.equal(made.custom.status,'pending_payment');
    const brain=replayBrain([{id:'m',conversationId:f.conv.id,role:'fan',content:'so hows my video coming',at:1,status:'received'} as Message]);
    let ctx=f.engine.writerContext(f.engine.conversation(f.conv.id),owner,owner.config,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},brain,[],[]);
    assert.match(ctx.system,/open custom request[^\n]*red outfit[^\n]*never promise a date, a price or a delivery time/);
    assert.equal((await f.request('PATCH',`/api/customs/${made.custom.id}`,{status:'delivered'})).json().ok,true);
    ctx=f.engine.writerContext(f.engine.conversation(f.conv.id),owner,owner.config,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},brain,[],[]);
    assert.doesNotMatch(ctx.system,/open custom request/);
    assert.equal((await f.request('PATCH',`/api/customs/${made.custom.id}`,{status:'shipped'})).statusCode,400);
    assert.equal((await f.request('GET',`/api/creators/${owner.id}/customs`)).json()[0].status,'delivered');
  }finally{await f.close();}
});

test('when the AI says yes to a switched-on custom, the request lands on the Custom requests page once',async()=>{
  const f=await fixture();try{
    const conv=f.engine.conversation(f.conv.id);
    f.store.put('message','fan-1',{id:'fan-1',conversationId:conv.id,role:'fan',content:'can you make me a custom video?',at:Date.now(),status:'received'},owner.id);
    f.engine.notify(conv,{type:'service',reason:'customVideos requested',serviceType:'customVideos',ratePerMin:10});
    f.engine.notify(conv,{type:'service',reason:'customVideos requested',serviceType:'customVideos',ratePerMin:10});
    const customs=(await f.request('GET',`/api/creators/${owner.id}/customs`)).json();
    assert.equal(customs.length,1,'logged once per fan message');
    assert.equal(customs[0].type,'video');assert.equal(customs[0].source,'ai');assert.match(customs[0].request,/custom video\?.*\$10\/min/);
  }finally{await f.close();}
});

test('memory decided by the Brain: what he states is remembered at once (sensitive ones with care); minors, inferred traits and team facts never',async()=>{
  const {autoRemember,careFact}=await import('../server/memory.ts');
  const cfg={...INITIAL_CONFIG};
  assert.equal(autoRemember(cfg,{key:'job',value:'electrician'},[]),true);
  assert.equal(autoRemember(cfg,{key:'Favourite food',value:'pizza'},[]),true);
  assert.equal(autoRemember(cfg,{key:'brother',value:'plays hockey in college'},[]),true,'any stated fact, not only the basics');
  assert.equal(autoRemember(cfg,{key:'age',value:'28'},[]),true);
  assert.equal(autoRemember(cfg,{key:'age',value:'17'},[]),false,'never an under-18 age');
  const hospital={key:'job',value:'off work, in the hospital since monday'};
  assert.equal(autoRemember(cfg,hospital,[]),true,'remembered…');assert.equal(careFact(hospital),true,'…with care');
  assert.equal(careFact({key:'job',value:'electrician'}),false);
  assert.equal(autoRemember(cfg,{key:'personality',value:'shy'},[]),false,'not a plain stated fact');
  assert.equal(autoRemember({...cfg,autoRememberBasics:false},{key:'job',value:'electrician'},[]),false,'switched off');
  const team={id:'t',conversationId:'c',key:'Age',value:'29',sourceMessageIds:['m'],provenance:'operator' as const,accepted:true,updatedAt:1};
  assert.equal(autoRemember(cfg,{key:'age',value:'28'},[team]),false,'a team fact is never silently replaced');
});
