// The script checker (tools/eval/script-check.ts), the mechanics half of QA step 3b: it reads saved steps the way the policy
// will price and sell them, and checks a QA chat against her scripts without printing any script line or chat text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {checkChat,savedSteps} from '../tools/eval/script-check.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type Script,type Template} from '../shared/types.ts';

const creator={id:'chk',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,funnelSteps:[12,18,27].map(priceUsd=>({kind:'ppv' as const,priceUsd}))}} as Creator;
const described:Media={id:'a',name:'Red set',type:'photo',approved:true,heat:1,description:'Red lace set on the bed, soft evening light.'};
const bare:Media={id:'b',type:'photo',approved:true} as Media;
const step=(id:string,price:number,extra:Partial<Template>={}):Template=>({id,name:id,aiMode:true,message:'',price,media:[{id:'a'} as Media],followUps:[],creatorTags:[],...extra});
const script=(templates:Template[]):Script=>({id:'s',accountId:'chk',name:'Test',description:'',active:true,aiMode:true,manualMode:false,templates,rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}});

test('saved steps: Free, her price or Auto (what it comes to), and the problems that stop a script or blind its captions',()=>{
  const ok=savedSteps(creator,script([step('t1',0,{free:true}),step('t2',0,{free:false}),step('t3',30)]),[described]);
  assert.deepEqual(ok.steps.map(s=>s.price),['Free','Auto ($12; big spender $18)','$30']);assert.deepEqual(ok.problems,[]);
  const bad=savedSteps(creator,script([step('PPV 1',0,{media:[]}),step('PPV 2',0,{media:[{id:'b'} as Media],aiMode:false})]),[bare]);
  assert.ok(bad.problems.some(p=>/named PPV but free/.test(p)));assert.ok(bad.problems.some(p=>/fixed but has no message/.test(p)));assert.ok(bad.problems.some(p=>/no description/.test(p)));
  assert.ok(savedSteps(creator,script([step('x',12,{media:[]})]),[]).problems.some(p=>/no step has items/.test(p)));
});

test('a QA chat: steps in order at their prices, a fixed step sent as written, nothing re-sent',()=>{
  const sc=script([step('w',0,{aiMode:false,message:'hey {name} welcome in'}),step('p1',12),step('p2',25,{media:[{id:'c'} as Media]})]);
  const conv={id:'c',creatorId:'chk',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:{...INITIAL_STATE(),offers:[]}} as unknown as Conversation;
  const ai=(id:string,content:string,templateId:string,price:number,media:string,at:number):Message=>({id,conversationId:'c',role:'ai',content,at,status:'sent',jobId:id,offer:{price,media:[{id:media} as Media],scriptId:'s',templateId}});
  const good=checkChat(conv,[ai('1','hey Sam welcome in','w',0,'a',1),ai('2','x','p1',12,'b',2),ai('3','y','p2',25,'c',3)],[sc]);
  assert.deepEqual(good.problems,[]);assert.ok(good.notes.some(n=>/sent as written/.test(n)));
  const bad=checkChat(conv,[ai('1','hey there','w',0,'a',1),ai('3','y','p2',25,'c',3),ai('2','x','p1',12,'c',4)],[sc]);
  assert.ok(bad.problems.some(p=>/not sent as written/.test(p)));assert.ok(bad.problems.some(p=>/step 2 after step 3/.test(p)));assert.ok(bad.problems.some(p=>/already sent went out again/.test(p)));
  assert.ok(!JSON.stringify(bad).includes('hey there'),'chat text is never printed');
});
