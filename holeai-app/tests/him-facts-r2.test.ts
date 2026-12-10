// ROUND2 1129 (FACTS ABOUT HIM): 4 memory facts on 9 Stacked chats (220 of his messages): 1 name and 3 inside jokes. His facts reach
// her through memory (server/notes.ts on every message of his, plus the Brain's suggestions) -> engine.directorFor -> himFacts
// (the Director's callback) and engine.context (the writer). Root cause, MEASURED: the notes taker matched 0 of his 220 Stacked
// messages (it knows a fixed job list, US states and "-ing" hobbies only), and the Brain suggested 1 fact in 119 readings.
// Now the notes taker also keeps where he works, where he lives, what he likes, what he bought and what he asked for, in his own
// words, capped per fan, under 'noted:' keys (they never move the rapport count, so when she starts teasing/selling is unchanged).
// Invented lines only; stubbed models; no network.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import * as NT from '../server/notes.ts';
const {noteFacts,takeNotes}=NT;
// The names the fix exports (fallbacks = the intended values, so the RED run on old code fails on behaviour, not on an import).
const X=NT as Record<string,any>,NOTED_ITEMS_MAX:number=X.NOTED_ITEMS_MAX??5,NOTED_KEYS:string[]=X.NOTED_KEYS??['noted: workplace','noted: home','noted: likes','noted: purchase','noted: request','noted: asked to see'];
import {knowsHim} from '../server/director.ts';
import {planTalk} from '../server/talk.ts';
import {validateBrain,replayBrain} from '../server/brain.ts';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../server/pipeline.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Job,type MemoryFact,type Message} from '../shared/types.ts';

const kv=(t:string)=>noteFacts(t).map(n=>`${n.key}=${n.value}`);

test('what he says about himself is noted in his own words: where he works, where he lives, what he likes, bought and asked for',()=>{
  assert.deepEqual(kv('i work at the shipyard downtown'),['noted: workplace=the shipyard downtown']);
  assert.deepEqual(kv('i live in a small town outside reno lol'),['noted: home=a small town outside reno']);
  assert.deepEqual(kv('i really love the cowboys'),['noted: likes=the cowboys']);
  assert.deepEqual(kv('my favorite food is tacos'),['noted: likes=favorite food is tacos']);
  assert.deepEqual(kv('i just bought a new truck!'),['noted: purchase=a new truck']);
  assert.deepEqual(kv('can you recommend a good show?'),['noted: request=recommend a good show']);
  for(const t of ['i work at the shipyard downtown','i live in a small town outside reno lol','i really love the cowboys','my favorite food is tacos','i just bought a new truck!','can you recommend a good show?'])
    for(const n of noteFacts(t))assert.ok(t.toLowerCase().includes(n.value),`never invented: "${n.value}" is his own words`);
});

test('things about her, filler and the old notes stay as they were (nothing invented, nothing doubled)',()=>{
  for(const t of ['i love ur body','i like that','i love talking to u','i bought ur ppv','i got the pic u sent','im from work rn','i live in my head lol','i like u','i do love u','im good',
    'can u tell me more','can you?','i love it','i love how u look'])assert.deepEqual(noteFacts(t),[],t);
  // "can u ..." about her or her body is not his fact; a sexual ask is kept only for the writer, with care (never a callback).
  for(const t of ['can you see my new car','can you be my girl tonight','i like in this pic how ur hair looks'])assert.deepEqual(noteFacts(t),[],t);
  assert.deepEqual(kv('can u make me cum really hard'),['noted: asked to see=make me cum really hard']);
  // The old notes win on their own subjects (no second copy under a noted key).
  assert.deepEqual(kv('im from texas'),['city=Texas']);assert.deepEqual(kv('but i like fishing on weekend'),['hobbies=fishing']);
  assert.deepEqual(kv('i work in constructions'),['job=construction']);
});

test('per fan: at most the noted keys, each list at most NOTED_ITEMS_MAX items of at most 60 characters; sources are his messages',()=>{
  const store=new Store(':memory:');
  const conv={id:'c-cap',creatorId:'cr'} as Conversation;
  const lines=Array.from({length:40},(_,k)=>[`i really love team number ${k}`,`i just bought a new thing number ${k}`,`can you recommend show number ${k}?`,`i work at the place number ${k}`][k%4]);
  lines.forEach((t,k)=>takeNotes(store,conv,t,`m${k}`,1000+k));
  const mine=store.all<MemoryFact>('memory','cr').filter(m=>m.key.startsWith('noted:'));
  assert.ok(mine.length<=NOTED_KEYS.length,`${mine.length} noted facts`);
  for(const m of mine){
    const items=m.value.split(/\s*;\s*/);assert.ok(items.length<=NOTED_ITEMS_MAX,`${m.key}: ${items.length} items`);
    for(const i of items)assert.ok(i.length<=60);
    assert.ok(m.sourceMessageIds.length>=1&&m.sourceMessageIds.length<=8&&m.sourceMessageIds.every(id=>/^m\d+$/.test(id)));
    assert.equal(m.accepted,true);assert.equal(m.provenance,'auto_basic');
  }
  assert.equal(mine.find(m=>m.key==='noted: workplace')?.value,'the place number 39','one workplace: the newest');
});

test('noted facts never move the rapport count (when she opens the flirt and starts selling is unchanged)',()=>{
  const before=[{key:'job',value:'nurse'},{key:'city',value:'Texas'}];
  const after=[...before,{key:'noted: likes',value:'the cowboys; tacos'},{key:'noted: workplace',value:'the hospital'},{key:'noted: purchase',value:'a new truck'},{key:'noted: home',value:'reno'},{key:'noted: request',value:'recommend a show'}];
  assert.equal(knowsHim(after),knowsHim(before));
});

test('a Brain memory suggestion that also cites her line keeps his source; one citing only her lines is dropped (never her words as his fact)',()=>{
  const fan:Message={id:'f1',conversationId:'c',role:'fan',content:'i work nights at the airport',at:1,status:'received'} as Message;
  const her:Message={id:'h1',conversationId:'c',role:'ai',content:'what do u do',at:0,status:'local_accepted'} as Message;
  const base=replayBrain([her,fan]);
  const out=validateBrain({...base,memorySuggestions:[{key:'job',value:'nights at the airport',sourceMessageIds:['h1','f1']},{key:'mood',value:'curious',sourceMessageIds:['h1']}]},[her,fan]);
  assert.deepEqual(out.memorySuggestions,[{key:'job',value:'nights at the airport',sourceMessageIds:['f1']}]);
});

test('end to end: his facts from the chat reach the Director\'s callback and the writer; a request for her pics is kept for the writer only',async()=>{
  const writerBodies:string[]=[];
  const transport=(async(_url:any,init:any)=>{const b=JSON.parse(init.body),name=b.response_format?.json_schema?.name;
    if(name==='creator_writer')writerBodies.push(JSON.stringify(b.messages));
    const content=name==='creator_brain'?JSON.stringify(replayBrain(JSON.parse(b.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:m.role,content:m.text,at:1,status:'received'})))):JSON.stringify({bubbles:['hey u','how was ur day'],afterthought:''});
    return Response.json({provider:'fixture',choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  try{
    store.put('secret','provider',{...DEFAULT_WRITER,key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK});
    const owner={id:'hf',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true},state:{...INITIAL_STATE(),signalMode:'two_layer' as const},revision:1,controlEpoch:1,mode:'review' as const,paused:false,takeover:false,updatedAt:1};
    store.put('conversation',conv.id,conv,owner.id);
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    for(const t of ['i work at the shipyard downtown','can u send me a pic of ur feet','i just bought a new truck'])
      await app.inject({method:'POST',url:`/api/conversations/${conv.id}/messages`,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},payload:{content:t,eventId:randomUUID()}});
    const memories=store.byConversation<MemoryFact>('memory',conv.id);
    assert.deepEqual(memories.filter(m=>m.key.startsWith('noted:')).map(m=>m.key).sort(),['noted: asked to see','noted: purchase','noted: workplace']);
    assert.equal(memories.find(m=>m.key==='noted: asked to see')?.care,true,'a request for her pics: care (she never brings it up herself; the funnel owns selling)');
    const d=engine.directorFor(engine.conversation(conv.id),engine.creator(owner.id),memories,true);
    assert.deepEqual((d.himFacts??[]).map(f=>f.value).sort(),['he bought a new truck','he works at the shipyard downtown'],'the Director sees his facts (with what they are), not the pic request');
    const p=planTalk({beat:'warm_up',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:4,fanText:'back from work finally',brain:{heat:0,intent:'casual',mood:'neutral',points:[],details:[]} as any,director:{...d,moves:['react']}})!;
    assert.ok(p.callback?.startsWith('noted:'),`a callback to what he told her (move ${p.move})`);
    assert.ok(['the shipyard downtown','a new truck'].some(v=>p.line.includes(v)),'the callback names his fact');
    const job=engine.queue(conv.id,'model');await engine.generate(job);const done=store.get<Job>('job',job.id)!;
    assert.equal(done.status,'ready',done.error??'');
    assert.ok(writerBodies.some(b=>b.includes('the shipyard downtown')&&b.includes('a new truck')),'the writer gets his facts');
  }finally{await app.close();store.close();}
});
