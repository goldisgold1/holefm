// PKG5 1130: adding the next model the way Scarlett was added (Vincent approved the mockups, Nov 30). Invented data only; the
// Stacked side is the repo's own mock (tools/stacked-mock.ts), no network.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import {startingSettings,copySetup,setupStatus,PRICE_KEYS} from '../server/setup-copy.ts';
import {ownerExamples} from '../server/qa-feedback.ts';
import {playbookOf} from '../server/playbook.ts';
import {humanExamplesOf} from '../server/chat-loop/human-bank.ts';
import {liveExamplesOf} from '../server/live-learning.ts';
import {definePrompt,replyFan,savePrompt,loadPrompts,ownsPrompts} from '../server/prompts.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

const PROVEN={aggroMult:1.8,replySpeed:'quick',pacing:{rapportTurns:6,firstPpvFloor:10,hotTurns:4,coldThreshold:5},notBuying:{gfeFreeChat:3},whales:{handoffUsd:50},
  negotiation:{enabled:true,maxDiscountPct:40,floorUsd:8},funnelSteps:[{kind:'ppv',priceUsd:25}],rates:{customVideoPerMin:9},
  voiceExamples:['A proven voice line'],bio:'A proven bio',creatorInfo:{age:'22'},systemPrompt:'A proven persona'};
function proven(s:Store,id='scar',fans=3){
  s.put('creator',id,{id,name:'Proven',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,...PROVEN}},id);
  for(let i=0;i<fans;i++)s.put('conversation',`${id}-c${i}`,{id:`${id}-c${i}`,creatorId:id,fan:{name:'f',lists:[]},state:{},platform:{kind:'stacked',fanUserId:`f${i}`,channelUrl:`ch${i}`,creatorUserId:'u',linkedAt:0}},id);
}
async function fixture(){
  const mock=createStackedMock(),store=new Store(':memory:');proven(store);
  const {app}=await createApplication(store,{stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const raw=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  return {store,app,raw,close:async()=>{await app.close();store.close();}};
}

// 1 · A new page starts from the owner's selling settings ------------------------------------------------------------------
test('a new Stacked page in the main workspace starts from the owner\'s selling settings: no prices, no voice, no persona',async()=>{
  const f=await fixture();try{
    const r=await f.raw('GET','/api/stacked/accounts');assert.equal(r.statusCode,200);
    const c=f.store.get<Creator>('creator','st_cr_luna')!.config as any;
    assert.equal(c.aggroMult,1.8);assert.equal(c.replySpeed,'quick');assert.deepEqual(c.pacing,PROVEN.pacing);assert.deepEqual(c.whales,PROVEN.whales);
    for(const k of PRICE_KEYS)assert.equal(c[k],(INITIAL_CONFIG as any)[k],k);
    assert.deepEqual(c.voiceExamples,[]);assert.equal(c.bio,undefined);assert.equal(c.creatorInfo,undefined);assert.equal(c.systemPrompt,undefined);
    assert.equal(f.store.get<any>('meta','setup_base:st_cr_luna').from,'scar');
    const before=JSON.stringify(f.store.get('creator','scar'));await f.raw('GET','/api/stacked/accounts');assert.equal(JSON.stringify(f.store.get('creator','scar')),before,'the proven page is untouched');
  }finally{await f.close();}});
test('a workspace with its own saved base (a creator account) keeps it; prices dropped there too',()=>{const s=new Store(':memory:');try{
  s.put('meta','base_config',{aggroMult:1.4,negotiation:{enabled:true}});const r=startingSettings(s);assert.deepEqual(r.config,{aggroMult:1.4});assert.equal(r.from,undefined);}finally{s.close();}});

// 2 · Copy from another page: Selling, Funnel pacing, Scripts ----------------------------------------------------------------
test('copy selling / pacing copies only those settings; prices, voice and persona never; the source page is untouched',()=>{const s=new Store(':memory:');try{
  proven(s);s.put('creator','nu',{id:'nu',name:'New',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG}},'nu');const src=JSON.stringify(s.get('creator','scar'));
  const a=copySetup(s,'nu','scar','selling',1);assert.deepEqual(a.copied.sort(),['aggroMult','engineMode','notBuying','whales']);
  const b=copySetup(s,'nu','scar','pacing',2);assert.deepEqual(b.copied,['pacing']);
  const c=s.get<any>('creator','nu').config;assert.equal(c.aggroMult,1.8);assert.deepEqual(c.pacing,PROVEN.pacing);
  for(const k of [...PRICE_KEYS,'bio','creatorInfo','systemPrompt'])assert.equal(c[k],(INITIAL_CONFIG as any)[k],k);assert.deepEqual(c.voiceExamples,[]);
  assert.equal(JSON.stringify(s.get('creator','scar')),src);assert.throws(()=>copySetup(s,'nu','nu','selling',3),/another page/);}finally{s.close();}});
test('copy scripts copies the structure only: switched off, every price 0, no media, no captions or follow-ups',()=>{const s=new Store(':memory:');try{
  proven(s);s.put('creator','nu',{id:'nu',name:'New',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG}},'nu');
  s.put('scripts','scar',[{id:'s1',accountId:'scar',name:'Main',description:'d',active:true,aiMode:true,manualMode:false,
    templates:[{id:'t0',name:'free',aiMode:true,message:'A free caption',price:0,media:[{id:'m'}],followUps:[],creatorTags:[]},{id:'t1',name:'ppv',aiMode:true,message:'A caption',price:25,media:[{id:'v'}],followUps:['A follow'],creatorTags:['tag']}],
    rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:['system:all-members']}}],'scar');
  copySetup(s,'nu','scar','scripts',5);const [sc]=s.get<any[]>('scripts','nu')!;
  assert.equal(sc.active,false);assert.equal(sc.accountId,'nu');assert.deepEqual(sc.templates.map((t:any)=>t.price),[0,0]);assert.deepEqual(sc.templates.map((t:any)=>t.free),[true,false]);
  assert.ok(sc.templates.every((t:any)=>!t.media.length&&!t.message&&!t.followUps.length&&!t.creatorTags.length));assert.deepEqual(sc.rules.fanLists,['system:all-members']);
  const st=setupStatus(s,'nu');assert.deepEqual(st.script,{done:false,scripts:1,steps:2,pricesToSet:true});}finally{s.close();}});

// 4 · The Voice checklist's three new items ----------------------------------------------------------------------------------
test('checklist numbers: selling (and where it came from), script, her own real lines; counts only',()=>{const s=new Store(':memory:');try{
  proven(s);s.put('creator','nu',{id:'nu',name:'New',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG}},'nu');
  let st=setupStatus(s,'nu');assert.equal(st.selling.done,false);assert.equal(st.script.scripts,0);assert.deepEqual(st.chats,{done:false,lines:0,imported:0});
  copySetup(s,'nu','scar','selling',1);s.put('human_examples','nu',{examples:[{her:['x']},{her:['y']}]},'nu');
  st=setupStatus(s,'nu');assert.deepEqual(st.selling,{done:true,from:'Proven'});assert.deepEqual(st.chats,{done:true,lines:2,imported:0});}finally{s.close();}});

// 2 · Routes: who may copy ------------------------------------------------------------------------------------------------------
test('setup routes: the owner can copy and read the checklist; nothing leaves but names and counts',async()=>{
  const f=await fixture();try{
    await f.raw('GET','/api/stacked/accounts');
    const pages=(await f.raw('GET','/api/setup/pages')).json().pages;assert.ok(pages.some((p:any)=>p.id==='scar'));
    const r=await f.raw('POST','/api/setup/st_cr_luna/copy',{from:'scar',part:'pacing'});assert.equal(r.statusCode,200,r.body);
    const st=(await f.raw('GET','/api/setup/st_cr_luna/status')).json();assert.equal(st.selling.from,'Proven');
    assert.equal((await f.raw('POST','/api/setup/st_cr_luna/copy',{from:'scar',part:'prices'})).statusCode>=400,true);
    assert.ok(!JSON.stringify(st).includes('A proven'));
  }finally{await f.close();}});

// 5 · Example isolation: two models, no line crosses ----------------------------------------------------------------------------
test('isolation: no liked or corrected line, bank line, live line, voice line or writer-prompt edit of model A reaches model B',()=>{const s=new Store(':memory:');try{
  proven(s,'scar',3);s.put('creator','bea',{id:'bea',name:'Bea',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG}},'bea');
  s.put('qa_feedback','q1',{id:'q1',creatorId:'scar',conversationId:'scar-c0',jobId:'j',kind:'like',tags:[],at:1,snapshot:{bubbles:['A liked line'],chat:[{role:'fan',text:'hi'},{role:'her',text:'A liked line'}],stage:'rapport',turn:1}},'scar');
  s.put('qa_feedback','q2',{id:'q2',creatorId:'demo',conversationId:'x',jobId:'k',kind:'like',tags:[],at:1,snapshot:{bubbles:['A demo line'],chat:[{role:'fan',text:'hi'},{role:'her',text:'A demo line'}],stage:'rapport',turn:1}},'demo');
  s.put('human_examples','scar',{examples:[{key:'human:1',step:'chat',heat:0,fan:['hi'],her:['A human line'],worked:1,at:1,afterAiSale:false,platform:'stacked'}]},'scar');
  s.put('live_examples','scar',{examples:[{live:true,key:'k',step:'chat',heat:0,fan:['hi'],her:['A live line'],worked:1,at:1,chat:'c'}]},'scar');
  const bankOf=(id:string)=>JSON.stringify([...ownerExamples(s,id),...playbookOf(s,id),...humanExamplesOf(s,id),...liveExamplesOf(s,id),s.get<any>('creator',id).config.voiceExamples??[]]);
  const b=bankOf('bea');for(const line of ['A liked line','A demo line','A human line','A live line','A proven voice line'])assert.ok(!b.includes(line),line);
  const a=bankOf('scar');assert.match(a,/A liked line/);assert.ok(!a.includes('A demo line'),'the demo account\'s lines no longer reach Scarlett');
  const read=definePrompt({id:'pkg5.test',label:'t',group:'t',about:'t'},'DEFAULT');savePrompt(s,'pkg5.test','SCARLETT EDIT');loadPrompts(s);
  assert.equal(ownsPrompts(s,'scar'),true);assert.equal(ownsPrompts(s,'bea'),false);
  assert.equal(replyFan.run({seed:'x',used:new Set(),ownPrompts:ownsPrompts(s,'scar')},()=>read()),'SCARLETT EDIT');
  assert.equal(replyFan.run({seed:'x',used:new Set(),ownPrompts:ownsPrompts(s,'bea')},()=>read()),'DEFAULT');
  assert.equal(read(),'SCARLETT EDIT','outside a reply (Settings, tests) the edit shows as before');}finally{s.close();}});
test('a creator account\'s workspace without its own prompt edits keeps the shared base for every model (as before)',()=>{const s=new Store(':memory:');try{
  proven(s,'t1',2);proven(s,'t2',1);assert.equal(ownsPrompts(s,'t2'),true);}finally{s.close();}});

test('a reply is written with this model\'s own prompt scope (pipeline replyContext)',async()=>{const s=new Store(':memory:');try{
  const {replyContext}=await import('../server/pipeline.ts');proven(s,'scar',3);s.put('meta','prompt_overrides',{'writer.role':{text:'EDIT',updatedAt:1}});
  const eng={store:s} as any;assert.equal(replyContext(eng,{creatorId:'scar',fan:{name:'f'},platform:{fanUserId:'f1'}}).ownPrompts,true);
  assert.equal(replyContext(eng,{creatorId:'bea',fan:{name:'f'},platform:{fanUserId:'f2'}}).ownPrompts,false);}finally{s.close();}});
test('setup routes refuse a chatter and anyone signed out; owner, COO and manager may',async()=>{const s=new Store(':memory:');try{
  const Fastify=(await import('fastify')).default,{setupRoutes}=await import('../server/setup-routes.ts');proven(s);
  for(const [id,role] of [['o','owner'],['k','coo'],['m','manager'],['c','chatter']])s.put('user',id,{id,role});
  const app=Fastify();setupRoutes(s,app,(req:any)=>req.headers['x-u']?{id:String(req.headers['x-u'])}:undefined);
  const code=async(u?:string)=>(await app.inject({method:'GET',url:'/api/setup/pages',headers:u?{'x-u':u}:{}})).statusCode;
  assert.equal(await code('o'),200);assert.equal(await code('k'),200);assert.equal(await code('m'),200);assert.equal(await code('c'),403);assert.equal(await code(),403);
  await app.close();}finally{s.close();}});
