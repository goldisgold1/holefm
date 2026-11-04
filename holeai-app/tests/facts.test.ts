// The facts engine (server/facts.ts): facts in three layers, ticked per fan when she tells him (her reply, the team, or the
// model reading what she said about herself), switched off for one fan, facts for him only, promotion to her persona, the
// writer's view, and how many fans each fact was told to.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {factsFor,factStats,herFactItems,readSaid,writerFacts} from '../server/facts.ts';
import {herFacts} from '../server/writer.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type Message} from '../shared/types.ts';

async function fixture(said?:{text:string;factId:string}[]){
  const transport=(async(_u:string,init:{body:string})=>{
    const name=JSON.parse(init.body).response_format?.json_schema?.name;
    const content=name==='her_said'?{said:said??[]}:name==='creator_brain'?undefined:{bubbles:['im a nursing student lol','so tired of studying']};
    return new Response(JSON.stringify({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:50,completion_tokens:20,cost:0.00001}}),{status:200});
  }) as unknown as typeof fetch;
  const store=new Store(':memory:'),built=await createApplication(store,{transport});await built.app.ready();
  const login=await built.app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const req=(method:string,url:string,payload?:any)=>built.app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const owner:Creator={id:'facts-owner',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant',creatorInfo:{studies:'nursing student, second year',pets:'a grey cat called mochi',never:'talks about her ex'},moreFacts:[{id:'m1',text:'she has a moon tattoo on her hip'}]}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv=(id:string):Conversation=>{const c:Conversation={id,creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};store.put('conversation',id,c,owner.id);return c;};
  return {...built,store,req,owner,conv,close:async()=>{await built.app.close();store.close();}};
}

test('her facts are the filled fields (never is a rule, not a fact) and More facts; the writer can leave some out for one fan',()=>{
  const items=herFactItems({creatorInfo:{studies:'nursing',never:'her ex',age:''},moreFacts:[{id:'x',text:'moon tattoo'}]});
  assert.deepEqual(items.map(i=>i.id),['fact:studies','fact:x']);
  assert.match(herFacts({studies:'nursing',pets:'a cat'},[{text:'moon tattoo'}],['pets']),/nursing.*moon tattoo/);
  assert.doesNotMatch(herFacts({studies:'nursing',pets:'a cat'},[],['pets']),/a cat/);
});

test('a delivered reply ticks the facts it talked about, for that fan only',async()=>{
  const f=await fixture();
  try{
    const a=f.conv('fan-a');f.conv('fan-b');
    const job:Job={id:randomUUID(),conversationId:a.id,status:'queued',kind:'reply',source:'model',replySource:'fixed',content:'omg im a nursing student\n\nsecond year is killing me',decision:{stage:'rapport',reasons:[]},conversationRevision:1,creatorRevision:1,controlEpoch:1,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};
    f.store.put('job',job.id,job,f.owner.id);f.engine.deliver(job);
    const told=factsFor(f.engine,f.owner,a,f.engine.now()).filter(x=>x.told).map(x=>x.id);
    assert.deepEqual(told,['fact:studies']);
    assert.equal(factsFor(f.engine,f.owner,{id:'fan-b'},f.engine.now()).filter(x=>x.told).length,0,'fan B heard nothing');
    assert.deepEqual(writerFacts(f.engine,f.owner,a,f.engine.now()).toldHer,['nursing student, second year']);
  }finally{await f.close();}
});

test('what she says about herself: a known fact is ticked, a new one becomes a fact for him (so she stays consistent)',async()=>{
  const f=await fixture([{text:'she has a cat called mochi',factId:'fact:pets'},{text:'she grew up in ohio',factId:''}]);
  try{
    await f.req('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true}});
    const a=f.conv('fan-a');
    assert.deepEqual(await readSaid(f.engine,f.owner,a,['lol ok'],undefined,f.engine.now()),{told:[],added:[]},'no self-talk: no model call');
    const out=await readSaid(f.engine,f.owner,a,['my cat mochi says hi','i grew up in ohio lol'],'m1',f.engine.now());
    assert.deepEqual(out.told,['fact:pets']);assert.equal(out.added.length,1);
    const rows=factsFor(f.engine,f.owner,a,f.engine.now());
    const ohio=rows.find(r=>r.layer==='fan')!;assert.equal(ohio.text,'she grew up in ohio');assert.ok(ohio.told,'she said it, so he heard it');
    assert.deepEqual(writerFacts(f.engine,f.owner,a,f.engine.now()).forHim,['she grew up in ohio']);
  }finally{await f.close();}
});

test('routes: the team ticks, unticks, switches a fact off for him, adds one for him, and promotes one to her persona',async()=>{
  const f=await fixture();
  try{
    const a=f.conv('fan-a'),url=(x='')=>`/api/conversations/${a.id}/facts${x}`;
    let rows=(await f.req('GET',url())).json().facts;
    assert.deepEqual(rows.map((r:any)=>r.id),['fact:studies','fact:pets','fact:m1']);
    rows=(await f.req('PUT',url('/fact:pets'),{told:true})).json().facts;assert.equal(rows.find((r:any)=>r.id==='fact:pets').told.by,'team');
    rows=(await f.req('PUT',url('/fact:pets'),{told:false})).json().facts;assert.equal(rows.find((r:any)=>r.id==='fact:pets').told,null);
    rows=(await f.req('PUT',url('/fact:m1'),{off:true})).json().facts;assert.equal(rows.find((r:any)=>r.id==='fact:m1').off,true);
    assert.deepEqual(writerFacts(f.engine,f.owner,a,f.engine.now()).off,['m1']);
    rows=(await f.req('POST',url(),{text:'she calls him cowboy'})).json().facts;
    const mine=rows.find((r:any)=>r.layer==='fan');assert.equal(mine.source,'For him only');
    assert.equal((await f.req('POST',url(`/${mine.id}/promote`))).statusCode,400,'only something she told him is promoted');
    await readSaid(f.engine,f.owner,a,['i grew up in ohio'],undefined,f.engine.now()).catch(()=>{});
    // A fact she said (added directly here, without a model) promoted to her persona.
    const {addFanFact}=await import('../server/facts.ts');const said=addFanFact(f.engine,a,'she grew up in ohio','said',f.engine.now());
    rows=(await f.req('POST',url(`/${said.id}/promote`))).json().facts;
    assert.ok(f.engine.creator(f.owner.id).config.moreFacts!.some(m=>m.text==='she grew up in ohio'));
    assert.ok(rows.some((r:any)=>r.layer==='her'&&r.text==='she grew up in ohio'&&r.told),'now one of her facts, already told to him');
  }finally{await f.close();}
});

test('stats: how many fans each fact was told to, out of the fans she wrote to, by fan type',async()=>{
  const f=await fixture();
  try{
    for(const id of ['a','b','c']){const c=f.conv(id);const m:Message={id:`m-${id}`,conversationId:c.id,role:'ai',content:'hi',at:1,status:'local_accepted'};f.store.put('message',m.id,m,f.owner.id);}
    f.conv('silent');
    await f.req('PUT','/api/conversations/a/facts/fact:studies',{told:true});await f.req('PUT','/api/conversations/b/facts/fact:studies',{told:true});
    const b=f.engine.conversation('b');b.fan={...b.fan,spentUsd:300};f.store.put('conversation','b',b,f.owner.id);
    const stats=factStats(f.engine,f.owner);
    assert.equal(stats.fans,3,'fans she has written to');
    const studies=stats.facts.find(x=>x.id==='fact:studies')!;assert.equal(studies.fans,2);assert.equal(studies.types.whale,1);
    assert.equal((await f.req('GET',`/api/creators/${f.owner.id}/facts/stats`)).json().facts.length,3);
  }finally{await f.close();}
});
