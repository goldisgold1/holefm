// Owner QA on her replies (owner 2026-10-12): 👍 / 🚩 saved with a snapshot of what was behind the reply, and the hover card's
// turn and stage for each reply. His messages until she replies are one turn.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type QaFeedback,type ReplyInfo} from '../shared/types.ts';

test('a flag keeps the reply, his turn, the decision and the whole Playground chat; a like is one tap; both can be removed',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=async(method:string,url:string,payload?:object)=>{const r=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload?{payload}:{})});assert.ok(r.statusCode<400,`${url}: ${r.body}`);return r.json();};
    const owner:Creator={id:'qa',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Josh',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1,playground:{placeholders:true}};
    store.put('conversation',conv.id,conv,owner.id);
    const reply=async()=>{const job=engine.queue(conv.id,'replay');await engine.generate(job);engine.approve(job.id);await engine.tick();return store.get<Job>('job',job.id)!;};
    for(const t of ['hey','u there'])await request('POST',`/api/conversations/${conv.id}/messages`,{content:t,eventId:randomUUID()});
    const first=await reply();
    await request('POST',`/api/conversations/${conv.id}/messages`,{content:'how was ur day',eventId:randomUUID()});
    const second=await reply();
    const detail=await request('GET',`/api/conversations/${conv.id}`);
    const info=detail.replies as Record<string,ReplyInfo>;
    assert.equal(info[first.id].turn,1,'"hey" + "u there" is one turn');assert.equal(info[second.id].turn,2);assert.ok(info[first.id].stage);
    const flag:QaFeedback=await request('POST',`/api/conversations/${conv.id}/feedback`,{jobId:second.id,kind:'flag',tags:['Off topic'],note:'jumped topics',better:'it was chill hbu'});
    assert.equal(flag.snapshot.turn,2);assert.equal(flag.source,'playground');assert.deepEqual(flag.tags,['Off topic']);assert.equal(flag.better,'it was chill hbu');
    assert.equal(flag.snapshot.chat[0].text,'hey','the whole Playground chat');assert.ok(flag.snapshot.bubbles.length>=1);assert.ok(flag.snapshot.reasons.length>0);
    await request('POST',`/api/conversations/${conv.id}/feedback`,{jobId:first.id,kind:'like'});
    assert.equal((await request('GET',`/api/conversations/${conv.id}`)).feedback.length,2);
    assert.equal((await request('GET','/api/feedback')).length,2);
    await request('DELETE',`/api/conversations/${conv.id}/feedback/${first.id}`);
    const left=(await request('GET',`/api/conversations/${conv.id}`)).feedback as QaFeedback[];
    assert.deepEqual(left.map(f=>f.kind),['flag']);
    const bad=await app.inject({method:'POST',url:`/api/conversations/${conv.id}/feedback`,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},payload:{jobId:'nope',kind:'like'}});
    assert.ok(bad.statusCode>=400,'a reply from another chat is refused');
  }finally{await app.close();store.close();}
});

test('"what I would send" becomes her example for that moment, first in line; notes to us are left out; a liked reply is next',async()=>{
  const {ownerExamples}=await import('../server/qa-feedback.ts');
  const {pickPlay}=await import('../server/playbook.ts');
  const store=new Store(':memory:');
  const snap={turn:2,bubbles:['aww thanks baby u know how to make a girl smile'],stage:'rapport',beat:'warm_up',move:'dig',brain:{intent:'casual',heat:1},reasons:[],
    chat:[{role:'fan' as const,text:'Hey'},{role:'her' as const,text:'heyy'},{role:'fan' as const,text:'ur so hot i found u on instagram'},{role:'her' as const,text:'aww thanks baby u know how to make a girl smile'}],settings:{}};
  store.put('qa_feedback','f1',{id:'f1',conversationId:'c',creatorId:'qa',jobId:'f1',kind:'flag',tags:['Other'],at:1,snapshot:snap,
    better:'The reply are good but need a follow up questions\nfor example:\nglad ur here now with me hehe\nso tell me wat r u here for?'},'qa');
  store.put('qa_feedback','f2',{id:'f2',conversationId:'c',creatorId:'qa',jobId:'f2',kind:'like',tags:[],at:2,snapshot:{...snap,bubbles:['omg stop ur sweet']}},'qa');
  const mine=ownerExamples(store,'qa');store.close();
  assert.deepEqual(mine[0].her,['glad ur here now with me hehe','so tell me wat r u here for?'],'only the lines to him');
  assert.deepEqual(mine[0].fan,['ur so hot i found u on instagram'],'his turn before the reply');assert.equal(mine[0].worked,1);
  const bank=[...mine,...Array.from({length:40},(_,k)=>({step:mine[0].step,move:'dig' as const,heat:0,fan:['x'],her:[`line ${k}`],worked:0.9,chat:`c${k}`}))];
  for(const seed of ['a','b','c']){const picked=pickPlay(bank,{step:mine[0].step,move:'dig',ceiling:3,seed,fanText:'omg ur hot, found u on instagram'});assert.equal(picked[0].chat,'owner:f1');assert.equal(picked[1].chat,'liked:f2');assert.equal(picked.length,3);}
});

test('her own QA line goes first only when he says something like what she answered (never copied onto a different message)',async()=>{
  const {pickPlay}=await import('../server/playbook.ts');
  const mine={step:'rapport' as const,move:'dig' as const,heat:0,fan:['foundd u on IG lol , was scrolling','ur hot'],her:['ohhhh u were scrollin instead of workin'],worked:1,chat:'owner:x'};
  const bank=[mine,...Array.from({length:40},(_,k)=>({step:'rapport' as const,move:'dig' as const,heat:0,fan:['x'],her:[`line ${k}`],worked:0.9,chat:`c${k}`}))];
  assert.equal(pickPlay(bank,{step:'rapport',move:'dig',ceiling:3,seed:'a',fanText:'saw u on ig while scrolling lol'})[0].chat,'owner:x');
  assert.ok(pickPlay(bank,{step:'rapport',move:'dig',ceiling:3,seed:'a',fanText:'i work in construction, long day'})[0].chat!=='owner:x','a different message: not forced first');
});

test('his QA counts for every creator he runs, hers first; a line naming another creator\'s private details stays with her (owner 2026-10-12: "yes update that widely")',async()=>{
  const {ownerExamples}=await import('../server/qa-feedback.ts');
  const store=new Store(':memory:');
  store.put('creator','luna',{id:'luna',name:'Luna Rose',platform:'Local',revision:1,config:{vipPage:{handle:'@miavale'}}},'luna');
  store.put('creator','scar',{id:'scar',name:'Scarlett Rose',platform:'Stacked',revision:1,config:{}},'scar');
  const snap=(her:string)=>({turn:2,bubbles:[her],stage:'rapport',beat:'warm_up',move:'dig',brain:{intent:'casual',heat:1},reasons:[],chat:[{role:'fan' as const,text:'hey'},{role:'her' as const,text:her}],settings:{}});
  const put=(id:string,creatorId:string,kind:'flag'|'like',her:string,better?:string)=>store.put('qa_feedback',id,{id,conversationId:'c',creatorId,jobId:id,kind,tags:[],at:1,snapshot:snap(her),...(better?{better}:{})},creatorId);
  put('a','luna','flag','x','glad ur here hehe');put('b','luna','like','omg stop ur sweet');put('c','luna','like','come see me on @miavale babe');put('d','scar','like','heyy cutie');
  const forScarlett=ownerExamples(store,'scar'),forLuna=ownerExamples(store,'luna');store.close();
  assert.deepEqual(forScarlett.map(e=>e.chat).sort(),['liked:b','liked:d','owner:a'],'Luna\'s QA counts for Scarlett, without the line with Luna\'s VIP handle');
  assert.equal(forScarlett.find(e=>e.chat==='owner:a')!.worked,0.98,'her own come first: another creator\'s line ranks just below');
  assert.equal(forScarlett.find(e=>e.chat==='liked:d')!.worked,0.95);
  assert.ok(forLuna.some(e=>e.chat==='liked:d'),'and the other way round');assert.ok(forLuna.some(e=>e.chat==='liked:c'),'her own private line stays hers');
});
