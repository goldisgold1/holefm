// Chat loop (plan Task 12): the weekly review data, the owner-only routes, and that approving applies nothing by itself.
import test from 'node:test';
import assert from 'node:assert/strict';
import Fastify from 'fastify';
import {Store} from '../server/store.ts';
import {weekly,decide,markReviewed,oldQueueStep} from '../server/chat-loop/weekly.ts';
import {chatLoopRoutes} from '../server/chat-loop/routes.ts';
import {propose,openProposals} from '../server/chat-loop/proposals.ts';
import {recordChange} from '../server/chat-loop/changelog.ts';
import {writeSummary} from '../server/chat-loop/summary.ts';
import {LIVE_KIND,liveExamples} from '../server/live-learning.ts';
import '../server/chat-loop/cycle.ts';

const D=86_400_000,NOW=Date.UTC(2026,10,18,12),TEXT='a made up line nobody should see in the weekly json';
function setup(){
  const s=new Store(':memory:');s.put('creator','m',{id:'m',name:'Scarlett',platform:'stacked',config:{aggroMult:1},revision:1},'m');
  for(let i=0;i<8;i++){const id=`c${i}`;s.put('conversation',id,{id,creatorId:'m',fan:{name:'x'},state:{offers:[{id:`o${i}`,messageId:`${id}-a`,price:10+i,status:'unpurchased',sentAt:NOW-20*D}]},platform:{kind:'stacked',linkedAt:0}},'m');
    s.put('message',`${id}-f`,{id:`${id}-f`,conversationId:id,role:'fan',content:TEXT,at:NOW-20*D,status:'received'},'m');
    s.put('message',`${id}-a`,{id:`${id}-a`,conversationId:id,role:'ai',content:TEXT,at:NOW-8*D+i,status:'sent',jobId:`j${i}`},'m');}
  for(let i=0;i<5;i++)propose(s,{creatorId:'m',kind:'guard',title:`p${i}`,why:'w',evidence:'e',at:NOW+i});
  s.put('user','own',{id:'own',role:'owner'});s.put('user','mem',{id:'mem',role:'member'});
  return s;
}

test('weekly returns at most 3 proposals and at most 5 lost chats, and no message text',async()=>{const s=setup();try{
  const {lostChats}=await import('../server/chat-loop/doctor.ts');lostChats(s,'m',NOW);
  const w=weekly(s,'m',NOW);assert.ok(w.proposals.length<=3);assert.ok(w.lost.length<=5&&w.lost.length>0);assert.ok(!JSON.stringify(w).includes(TEXT));}finally{s.close();}});

test('approving a guard proposal records human_approved and changes no config',async()=>{const s=setup();try{
  const [p]=openProposals(s,'m');await decide(s,p.id,true,NOW);
  assert.deepEqual(s.get<any>('creator','m').config,{aggroMult:1});assert.ok(s.all<any>('chat_change','m').some(c=>c.kind==='human_approved'));}finally{s.close();}});

test('a $95 price can only be a proposal; approving it applies nothing',async()=>{const s=setup();try{
  const p=propose(s,{creatorId:'m',kind:'price',title:'Price $95 for the drop step',why:'',evidence:''});await decide(s,p.id,true,NOW);
  assert.deepEqual(s.get<any>('creator','m').config,{aggroMult:1});}finally{s.close();}});

test('markReviewed clears reviewDue; next Monday it is due again',()=>{const s=setup();try{
  assert.equal(writeSummary(s,'m',NOW).loop.reviewDue,true);markReviewed(s,'m',NOW);assert.equal(writeSummary(s,'m',NOW+D).loop.reviewDue,false);
  assert.equal(writeSummary(s,'m',NOW+7*D).loop.reviewDue,true);}finally{s.close();}});

test('the old queue becomes one proposal; approved, its lines go through the gate into the bank',async()=>{const s=setup();try{
  s.put('playbook','m',{key:'k',examples:Array.from({length:20},(_,i)=>({step:'chat',heat:0,fan:['hi'],her:[`her own line ${i} lol`],worked:0.5})),shapes:{}},'m');
  s.put('learn_queue','q1',{id:'q1',jobId:'jq1',conversationId:'c0',creatorId:'m',step:'rapport',fan:['hey'],her:['omg hii what u up to lol'],score:0.8,at:NOW,heat:0,liked:false,week:0,status:'pending'},'m');
  weekly(s,'m',NOW);weekly(s,'m',NOW);const oq=openProposals(s,'m').filter(p=>p.kind==='old_queue');assert.equal(oq.length,1);
  await decide(s,oq[0].id,true,NOW);assert.ok(liveExamples(s,'m').some(e=>e.key==='queue:jq1'));assert.equal(s.get<any>('learn_queue','q1').status,'approved');}finally{s.close();}});

const hersBank=(s:Store,n=20)=>s.put('playbook','m',{key:'k',examples:Array.from({length:n},(_,i)=>({step:'chat',heat:0,fan:['hi'],her:[`her own line ${i} lol`],worked:0.5})),shapes:{}},'m');
const q=(s:Store,id:string,line:string,extra:Record<string,unknown>={})=>s.put('learn_queue',id,{id,jobId:`j${id}`,conversationId:'c0',creatorId:'m',step:'rapport',fan:['hey'],her:[line],score:0.8,at:NOW,heat:0,liked:false,week:0,status:'pending',...extra},'m');

test('old queue: a line close to a flagged reply is dropped on its own; the rest are added ("add the ones that pass")',async()=>{const s=setup();try{
  hersBank(s);s.put('qa_feedback','fl',{id:'fl',conversationId:'c0',creatorId:'m',jobId:'jx',kind:'flag',tags:[],at:1,snapshot:{bubbles:['buy my new set right now babe']}},'m');
  q(s,'q1','omg hii what u up to lol');q(s,'q2','buy my new set right now babe');q(s,'q3','haha stoppp ur funny');
  weekly(s,'m',NOW);const [oq]=openProposals(s,'m').filter(p=>p.kind==='old_queue');await decide(s,oq.id,true,NOW);
  const keys=liveExamples(s,'m').map(e=>e.key);assert.ok(keys.includes('queue:jq1')&&keys.includes('queue:jq3'));assert.ok(!keys.includes('queue:jq2'));
  assert.equal(s.get<any>('learn_queue','q2').status,'skipped');}finally{s.close();}});

test('an approval the old all-or-nothing gate skipped is run once more by the cycle',async()=>{const s=setup();try{
  hersBank(s);const p=propose(s,{creatorId:'m',kind:'old_queue',title:'old',why:'',evidence:'',at:NOW});
  s.put('chat_proposal',p.id,{...p,status:'approved',decidedAt:NOW},'m');
  q(s,'q1','omg hii what u up to lol',{status:'skipped',decidedAt:NOW});q(s,'q9','older skip',{status:'skipped',decidedAt:NOW-D});
  await oldQueueStep(s,'m',NOW+1);assert.ok(liveExamples(s,'m').some(e=>e.key==='queue:jq1'));assert.ok(!liveExamples(s,'m').some(e=>e.key==='queue:jq9'));
  await oldQueueStep(s,'m',NOW+2);assert.equal(liveExamples(s,'m').filter(e=>e.key==='queue:jq1').length,1,'once per proposal');}finally{s.close();}});

async function appWith(s:Store){const app=Fastify();chatLoopRoutes(s,app as any,(req:any)=>({id:String(req.headers['x-user']??'')}));await app.ready();return app;}
const ROUTES:[string,string,object?][]=[['GET','/api/chat-loop/review'],['GET','/api/chat-loop/weekly'],['GET','/api/chat-loop/pairs'],['POST','/api/chat-loop/pairs/x',{pick:'a'}],
  ['POST','/api/chat-loop/changes/x/undo',{}],['POST','/api/chat-loop/proposals/x',{approve:true}],['POST','/api/chat-loop/reviewed',{creator:'m'}],['GET','/api/chat-loop/lost/c0'],['POST','/api/chat-loop/run',{}]];

test('a member gets 403 on every route',async()=>{const s=setup();const app=await appWith(s);try{
  for(const [method,url,payload] of ROUTES){const r=await app.inject({method:method as any,url,headers:{'x-user':'mem'},...(payload?{payload}:{})});assert.equal(r.statusCode,403,url);}}finally{await app.close();s.close();}});

test('owner: weekly works, pairs never carry "human", undo removes the line',async()=>{const s=setup();const app=await appWith(s);try{
  s.put('chat_pair','m:p1',{id:'m:p1',creatorId:'m',momentId:'p1',source:'draft',a:['x'],b:['y'],human:'a',madeAt:1},'m');
  const w=await app.inject({method:'GET',url:'/api/chat-loop/weekly',headers:{'x-user':'own'}});assert.equal(w.statusCode,200);assert.equal(w.json().creatorId,'m');
  const p=await app.inject({method:'GET',url:'/api/chat-loop/pairs?n=5',headers:{'x-user':'own'}});assert.ok(!p.body.includes('"human"'));
  s.put(LIVE_KIND,'m',{examples:[{live:true,key:'k1',at:1,step:'rapport',heat:0,fan:['x'],her:['y'],worked:0.7}]},'m');
  const c=recordChange(s,{at:NOW,creatorId:'m',kind:'line_added',variable:'bank:rapport',by:'loop',reason:'x',undo:{type:'remove_line',ref:`${LIVE_KIND}:k1`}});
  const u=await app.inject({method:'POST',url:`/api/chat-loop/changes/${c.id}/undo`,headers:{'x-user':'own'},payload:{}});assert.equal(u.statusCode,200);
  assert.ok(u.json().undoneAt);assert.equal(liveExamples(s,'m').length,0);
  const page=await app.inject({method:'GET',url:'/api/chat-loop/review',headers:{'x-user':'own'}});assert.match(page.body,/Chat review/);
  assert.match(String(page.headers['content-security-policy']),/frame-ancestors 'self' https:\/\/self\.holeacquisition\.com/);}finally{await app.close();s.close();}});
