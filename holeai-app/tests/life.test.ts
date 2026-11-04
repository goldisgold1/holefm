// Her life (server/life.ts): her local clock, today written once a day from her facts and storylines (checked), what she
// may share with one fan and what he already heard, the routes, and the writer's "Her day" block.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {birthdayIn,dayKey,herClock,lifeFor,lifeKey,markTold,mentioned,readDay,type LifeDay,type Storyline} from '../server/life.ts';
import {herDay,softProblem,softRules} from '../server/writer.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

const story=(id:string,extra:Partial<Storyline>={}):Storyline=>({id,title:`thread ${id}`,kind:'studies',about:'',status:'active',source:'owner',beats:[],startedOn:'2026-10-01',...extra});

test('her clock: her time zone, else her quiet-hours offset, else UTC',()=>{
  const noonUtc=Date.UTC(2026,9,11,12,0);
  assert.equal(herClock({timezone:'America/New_York'},noonUtc).hour,8);
  assert.equal(herClock({timezone:'America/New_York'},noonUtc).date,'2026-10-11');
  assert.equal(herClock({quietHours:{tzOffset:9}},noonUtc).hour,21);
  assert.equal(herClock({timezone:'Asia/Tokyo'},Date.UTC(2026,9,11,20,0)).date,'2026-10-12','past midnight in Tokyo');
  assert.equal(herClock({},noonUtc).zoned,false);
});

test('her birthday shows within 14 days, counted on her date',()=>{
  assert.equal(birthdayIn('10-13','2026-10-11'),2);assert.equal(birthdayIn('10/11','2026-10-11'),0);
  assert.equal(birthdayIn('12-25','2026-10-11'),undefined);assert.equal(birthdayIn('01-02','2026-12-30'),3,'across the new year');
  assert.equal(birthdayIn('',undefined as unknown as string),undefined);
});

test('a model day is checked: known mood, sane hours, short notes, beats only for her active storylines',()=>{
  const lines=[story('s1'),story('s2',{status:'ended'})];
  assert.equal(readDay({mood:'ecstatic',schedule:[{from:9,to:12,doing:'class',busy:true}]},lines,'2026-10-11'),undefined,'unknown mood');
  const day=readDay({mood:'tired',schedule:[{from:9,to:12,doing:'online class',busy:true},{from:25,to:3,doing:'x',busy:false}],moments:['made pasta','a storm is coming'],
    beats:[{storylineId:'s1',text:'exam moved to friday'},{storylineId:'s2',text:'ended thread'},{storylineId:'s9',text:'unknown'},{storylineId:'s1',text:'no news'}]},lines,'2026-10-11')!;
  assert.equal(day.schedule.length,1);assert.deepEqual(day.moments.map(m=>m.id),['moment:2026-10-11:0','moment:2026-10-11:1']);
  assert.deepEqual(day.beats.map(b=>b.id),['beat:s1:2026-10-11']);
});

async function app(transport?:typeof fetch){
  const store=new Store(':memory:'),built=await createApplication(store,{transport});await built.app.ready();
  const login=await built.app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const req=(method:string,url:string,payload?:any)=>built.app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const owner:Creator={id:'life-owner',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',creatorInfo:{studies:'nursing student',family:'her mom calls a lot',birthday:new Date(Date.now()+2*86400_000).toISOString().slice(5,10)}}};// always 2 days away (UTC), so the test does not expire
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  return {...built,store,req,owner,close:async()=>{await built.app.close();store.close();}};
}

test('what she may share with one fan: today\'s moments he has not heard, news on threads he knows, her birthday coming up',async()=>{
  const f=await app();
  try{
    const now=f.engine.now(),date=herClock(f.owner.config,now).date;
    f.store.put('life',lifeKey(f.owner.id),{storylines:[story('s1',{title:'nursing exams'}),story('s2',{title:'editing content'})]},f.owner.id);
    const day:LifeDay={date,mood:'tired',schedule:[{from:0,to:24,doing:'studying in bed',busy:false}],moments:[{id:'m1',text:'made pasta at midnight'},{id:'m2',text:'storm coming'}],
      beats:[{storylineId:'s1',id:'beat:s1:today',text:'the exam got moved to friday'},{storylineId:'s2',id:'beat:s2:today',text:'filmed 45 clips'}],source:'model'};
    f.store.put('life_day',dayKey(f.owner.id,date),day,f.owner.id);
    const conv={id:'fan-a',creatorId:f.owner.id};
    let view=lifeFor(f.engine,f.owner,conv,now)!;
    assert.equal(view.now?.doing,'studying in bed');assert.equal(view.mood,'tired');
    assert.ok(view.share.some(s=>/birthday is in 2 days/.test(s.text)));
    assert.deepEqual(view.follow,[],'he has heard nothing yet');
    // He heard about the exams yesterday: today's exam beat is news on a thread he knows, and told moments drop out.
    markTold(f.engine,conv,['beat:s1:yesterday','m1'],now);
    view=lifeFor(f.engine,f.owner,conv,now)!;
    assert.deepEqual(view.follow.map(x=>x.thread),['nursing exams']);
    assert.ok(!view.share.some(s=>s.id==='m1'));assert.deepEqual(view.told,['made pasta at midnight']);
    // Another fan hears it all fresh.
    assert.equal(lifeFor(f.engine,f.owner,{id:'fan-b'},now)!.follow.length,0);
    // The told log: the planned item, or one the reply clearly talked about.
    assert.deepEqual(mentioned(view,['omg the storm is coming here'],undefined),['m2']);
    assert.deepEqual(mentioned(view,['hehe'],'beat:s2:today'),['beat:s2:today']);
    assert.deepEqual(mentioned(view,['hehe ok'],undefined),[]);
    // The writer gets it as her day, with no told item offered again and the hardship rule.
    const text=herDay(view);
    assert.match(text,/right now she is studying in bed/);assert.match(text,/mood today: tired/);assert.match(text,/never repeat/);
    assert.match(text,/never asks him for money/);
  }finally{await f.close();}
});

test('today is written once per her date from a strict model answer; the owner\'s edits win; proposals are never family, health or money',async()=>{
  let calls=0;const kinds:string[]=[];
  const transport=(async(_url:string,init:{body:string})=>{
    calls++;const body=JSON.parse(init.body),name=body.response_format.json_schema.name;
    const content:any=name==='her_day'?{mood:'chill',schedule:[{from:8,to:12,doing:'online class',busy:true},{from:12,to:23,doing:'editing content',busy:false}],moments:['iced coffee again','rainy all day'],beats:[]}
      :{storylines:[{kind:'studies',title:'finals season',about:'exams in two weeks'},{kind:'family',title:'mom drama',about:'x'}]};
    kinds.push(...(name==='storylines'?content.storylines.map((s:any)=>s.kind):[]));
    return new Response(JSON.stringify({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)}}],usage:{prompt_tokens:300,completion_tokens:120,cost:0.0002}}),{status:200});
  }) as unknown as typeof fetch;
  const f=await app(transport);
  try{
    assert.equal((await f.req('POST',`/api/creators/${f.owner.id}/life/regenerate`)).statusCode>=400,true,'nothing without the model connection');
    await f.req('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true}});
    // A page in use: one conversation this week.
    f.store.put('conversation','c1',{id:'c1',creatorId:f.owner.id,fan:{},state:{},updatedAt:f.engine.now()},f.owner.id);
    await f.prepareLives();await f.prepareLives();
    const life=(await f.req('GET',`/api/creators/${f.owner.id}/life`)).json();
    assert.equal(life.today.mood,'chill');assert.equal(life.today.source,'model');assert.equal(calls,1,'once per day, not on every loop');
    // The owner edits today: hers wins, even over "regenerate" later in the day only when asked.
    const edited=(await f.req('PUT',`/api/creators/${f.owner.id}/life/today`,{mood:'tired',moments:['iced coffee again','my cat knocked over my plant']})).json();
    assert.equal(edited.today.source,'owner');assert.equal(edited.today.moments[0].id,life.today.moments[0].id,'an unchanged moment keeps its id (the told log still matches)');
    // Storylines: the owner's own, and AI proposals (family dropped) waiting for approval.
    const saved=(await f.req('PUT',`/api/creators/${f.owner.id}/life`,{storylines:[{title:'money is tight this month',kind:'money',about:'clients late on invoices'}]})).json();
    assert.equal(saved.storylines[0].source,'owner');assert.equal(saved.storylines[0].status,'active');
    const proposed=(await f.req('POST',`/api/creators/${f.owner.id}/life/propose`)).json();
    assert.deepEqual(proposed.storylines.filter((s:any)=>s.status==='proposed').map((s:any)=>s.kind),['studies']);
    assert.ok(kinds.includes('family'),'the model offered family; it was dropped');
    assert.equal((await f.req('PUT',`/api/creators/${f.owner.id}/config`,{timezone:'Mars/Olympus'})).statusCode>=400,true,'unknown time zone');
  }finally{await f.close();}
});

test('the people check knows her family and her storylines: "my mom" passes once a storyline or her facts have her',()=>{
  const decision={stage:'heated',beat:'build' as const,reasons:[]};
  const without=softRules([],decision,{persona:'nursing student'}),withMom=softRules([],decision,{persona:'nursing student her mom calls a lot'});
  assert.equal(softProblem('my mom just called lol',without),'Invents people in her life');
  assert.notEqual(softProblem('my mom just called lol',withMom),'Invents people in her life');
});

test('her time zone comes from the dashboard (Chat behavior) and is kept when quiet hours are switched off',async()=>{
  const f=await app();
  try{
    assert.equal(herClock({herTzOffset:-5},Date.UTC(2026,9,11,12,0)).hour,7);
    await f.req('PUT',`/api/creators/${f.owner.id}/config`,{quietHours:{start:23,end:7,tzOffset:7}});
    await f.req('PUT',`/api/creators/${f.owner.id}/config`,{quietHours:{}});
    const c=f.engine.creator(f.owner.id).config;
    assert.equal(c.herTzOffset,7,'the page cleared quiet hours; her zone stays');
    const life=(await f.req('GET',`/api/creators/${f.owner.id}/life`)).json();
    assert.equal(life.clock.zoned,true);
  }finally{await f.close();}
});
