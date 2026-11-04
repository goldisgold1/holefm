// Her notes on him, every message (server/notes.ts; owner 2026-10-12: "take notes of him every turn"; the Dan chat stayed in rapport
// because she had noted nothing).
import test from 'node:test';
import assert from 'node:assert/strict';
import {noteFacts} from '../server/notes.ts';
import {knowsHim,rapportNeed} from '../server/director.ts';

const keys=(t:string)=>noteFacts(t).map(n=>`${n.key}:${n.value}`);
test('the plain facts he states are noted: job, where he is from, hobbies, name, age, pets',()=>{
  assert.deepEqual(keys('i work in constructions'),['job:construction'],'his own words (Dan chat)');
  assert.deepEqual(keys('i do construction'),['job:construction']);
  assert.deepEqual(keys('im from texas'),['city:Texas']);
  assert.deepEqual(keys('but i like fishing on weekend'),['hobbies:fishing']);
  assert.deepEqual(keys('the name is Ryan'),['name:Ryan']);assert.deepEqual(keys('my name is mike'),['name:Mike']);
  assert.deepEqual(keys("i'm 27 btw"),['age:27']);assert.deepEqual(keys('my dog max is sleeping'),['pets:dog Max']);
  assert.deepEqual(keys("i'm a nurse"),['job:nurse']);
});
test('what is not a fact about him stays out',()=>{
  for(const t of ['im good','i like that','i love talking to u','im in bed','im 5 mins away','im so tired','i do love u','i like u','im Good thanks',
    // QA 6 re-run: a pet name he asks for or a time is not his name.
    'can you at least call me daddy?','call me later','call me baby','call me sometime'])assert.deepEqual(noteFacts(t),[],t);
  assert.deepEqual(noteFacts('call me Mike'),[{key:'name',value:'Mike'}],'a real name still counts');
});
test('she knows him once she has 3 things (each hobby counts, up to two; never his name); Aggressiveness moves the bar',()=>{
  assert.equal(knowsHim([{key:'name',value:'Ryan'},{key:'job',value:'construction'}]),1);
  assert.equal(knowsHim([{key:'job',value:'construction'},{key:'city',value:'Texas'},{key:'hobbies',value:'fishing, hunting'}]),4);
  assert.equal(rapportNeed(1),3);assert.equal(rapportNeed(1.6),2);assert.equal(rapportNeed(0.5),4);
});

test('his messages through the API are noted at once, and the Why panel progress counts them toward her rapport goal',async()=>{
  const {randomUUID}=await import('node:crypto');const {Store}=await import('../server/store.ts');const {createApplication}=await import('../server/app.ts');
  const {INITIAL_CONFIG,INITIAL_STATE}=await import('../shared/types.ts');
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=async(method:string,url:string,payload?:object)=>(await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload?{payload}:{})})).json();
    const owner={id:'nt',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv={id:randomUUID(),creatorId:owner.id,fan:{name:'Dan',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1,playground:{placeholders:true}};
    store.put('conversation',conv.id,conv,owner.id);
    for(const t of ['hey','i work in constructions','im from texas','but i like fishing on weekend'])await request('POST',`/api/conversations/${conv.id}/messages`,{content:t,eventId:randomUUID()});
    const detail=await request('GET',`/api/conversations/${conv.id}`);
    const facts=(detail.memory as any[]).filter(m=>m.accepted).map(m=>`${m.key}:${m.value}`).sort();
    assert.deepEqual(facts,['city:Texas','hobbies:fishing','job:construction']);
    assert.equal(detail.progress.knows,3);assert.equal(detail.progress.need,3,'3 at 1.00× Aggressiveness');
  }finally{await app.close();store.close();}
});

test('one subject counts once: "job" and "job detail" are one thing she knows (QA 2026-10-12)',()=>{
  assert.equal(knowsHim([{key:'job',value:'engineer'},{key:'job detail',value:'gives direction on site'},{key:'city',value:'Texas'}]),2);
  assert.equal(knowsHim([{key:'work',value:'engineer'},{key:'location',value:'Texas'},{key:'hobby',value:'fishing'}]),3);
});

test('QA 6 re-run: one event once ("class" and "class in the morning" are the same), different events stay apart',async()=>{
  const {sameEvent}=await import('../server/pipeline.ts');
  assert.ok(sameEvent('event:class','event:class-in-the-morning'));
  assert.ok(sameEvent('event:job-interview-friday','event:job-interview'));
  assert.ok(!sameEvent('event:class','event:gym'));
  assert.ok(!sameEvent('event:moms-birthday','event:his-birthday-party'));
});
