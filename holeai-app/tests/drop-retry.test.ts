// Launch QA 2026-10-12 (auto fans, 3 selling chats): Scarlett's free pic never came. Her vault items have raw Stacked file names
// ("RQbxiMe4uW"), the caption check demanded those as words ("rqbxime"), every caption failed, the drop was deferred, and the
// deferred reply still recorded "free teaser sent", so it was never offered again.
import test from 'node:test';
import assert from 'node:assert/strict';
import {itemWords,mediaName,missingItem} from '../server/writer.ts';
import {onDelivered} from '../server/ledger.ts';
import {INITIAL_STATE,type Media} from '../shared/types.ts';

test('a raw vault file name is not a name: no caption has to say "rqbxime"',()=>{
  const items=[{id:'a',name:'RQbxiMe4uW',description:'her in a red bikini by the pool'},{id:'b',name:'HGlyGy4EJv'},{id:'c',name:'ap4d1nSWNB'},{id:'d',name:'Pink lace set'}] as Media[];
  const words=itemWords(items);
  assert.deepEqual([...words].filter(([,id])=>id!=='d'),[],'IDs give no words');
  assert.equal(words.get('pink'),'d','a real name still does');
  assert.equal(missingItem('mm u wanna see what i wore by the pool 😏',['a'],words),false,'her caption passes');
  assert.equal(missingItem('mm u wanna see 😏',['d'],words),true,'a named item still needs its words');
  for(const id of ['RQbxiMe4uW','HGlyGy4EJv','eFDRJKgC5n','4zIri8rQVC','XWHFu9Lyco'])assert.equal(mediaName({id:'x',name:id} as Media),undefined,id);
  assert.equal(mediaName({id:'x',name:'Beach Day'} as Media),'Beach Day');
});

test('a deferred drop is not recorded as her free teaser: it is offered again on his next message',()=>{
  const s=INITIAL_STATE();s.turns=6;
  // The reply went out without the item (the caption checks deferred it): no freebie recorded.
  onDelivered(s,{stage:'tease',beat:'build',freebie:{leadsTo:['m2']},reasons:[]} as any,'msg1',1,[]);
  assert.equal(s.freebie,undefined);
  // With the item it is.
  onDelivered(s,{stage:'tease',beat:'build',freebie:{leadsTo:['m2']},offer:{price:0,media:[{id:'m1'}]},reasons:[]} as any,'msg2',2,[]);
  assert.equal((s.freebie as {mediaId?:string}|undefined)?.mediaId,'m1');
});

// Owner flag 2026-10-12 (free pic): "why would it ask a question during a free pic or PPV, it's supposed to be flirting and heated":
// "flattered / maybe you could explain the plays to me... / so what do u do at the gym today nate". Captions stay AI-written
// (owner's choice); the contract: a free pic is a drop, no question on a drop, and the caption uses a detail of the item.
test('caption contract: a free pic is a drop, no question on it, and it is about the item',async()=>{
  const {sellMomentOf}=await import('../server/moves.ts');
  const {softRules,softProblem,softRepair}=await import('../server/writer.ts');
  const pic={id:'RQbxiMe4uW',name:'RQbxiMe4uW',description:'her in a black lace bra on her bed, soft smile',type:'image'} as Media;
  const decision={stage:'tease',beat:'build',offer:{price:0,media:[pic]},reasons:[]} as any;
  assert.equal(sellMomentOf(decision),'drop');
  const soft=softRules([{id:'f',conversationId:'c',role:'fan',content:'lol i get that. but i bet youd be way better company to watch with',at:1,status:'received'}] as any,decision);
  assert.equal(soft.drop,true);assert.equal(soft.talk?.ask??false,false,'the plan asks nothing');
  const flagged='flattered\n\nmaybe you could explain the plays to me... i get confused\n\nso what do u do at the gym today nate';
  assert.equal(softProblem(flagged,soft),'Asks him something on a drop');
  assert.doesNotMatch(softRepair(flagged,soft),/gym today/,'the question goes');
  assert.equal(softProblem('maybe you could explain the plays to me... i get confused',soft),'Caption is not about what she is sending');
  assert.equal(softProblem('mm thinking about u in my black lace on my bed rn 😏',soft),undefined);
});

// Test round 1 (2026-10-13), the auto fans' worst lines: a raw vault file name in her text, "u begging is so cute", "ready for
// round 2" before they had finished anything.
test('round 1: no file name ever reaches a fan; no "begging"; "round 2" only after they finished',async()=>{
  const {stripFileNames,softProblem,softRepair}=await import('../server/writer.ts');
  assert.equal(stripFileNames("HGlyGy4EJv: i'm so wet thinking about u watching me pull them off",['HGlyGy4EJv','Beach day']),"i'm so wet thinking about u watching me pull them off");
  assert.equal(stripFileNames('mm the beach day set is my fav',['HGlyGy4EJv','Beach day']),'mm the beach day set is my fav','a real name stays');
  const soft=(sextAct?:string)=>({sextAct,recentOpeners:[],askedTopics:[],catalog:[],lockedWords:[]} as any);
  assert.equal(softProblem('u begging is so cute\n\nalready pulled these shorts down too',soft('undressing')),'Judges him');
  assert.equal(softRepair('u begging is so cute\n\nalready pulled these shorts down too',soft('undressing')),'already pulled these shorts down too');
  assert.equal(softProblem('i bet ur rock hard, ready for round 2',soft('oral')),'Round 2 without a sex scene');
  assert.equal(softProblem('mm that was so good, ready for round 2? 😈',soft('finish')),undefined,'after they finished it fits');
});

// Test round 2 (2026-10-13): a free-pic caption offered a custom ("i can wear something u like") while her customs are off.
test('customs off: she never offers to wear or make what he picks',async()=>{
  const {softProblem,softRepair}=await import('../server/writer.ts');
  const soft={noCustoms:true,recentOpeners:[],askedTopics:[],catalog:[],lockedWords:[]} as any;
  const flagged='i can wear something u like or play with my guitar for u\n\njust for u since ur a loyal sub hehe';
  assert.equal(softProblem(flagged,soft),'Offers a custom');
  assert.equal(softRepair(flagged,soft),'just for u since ur a loyal sub hehe');
  assert.equal(softProblem(flagged,{...soft,noCustoms:false}),undefined,'customs on: allowed');
  assert.equal(softProblem('i love what u like lol',soft),undefined);
});

// Round 3 (2026-10-13): "scrolling" in 6 of 8 chats (owner flags ×5) and a tip he only claimed got thanked.
test('round 3: no "scrolling" unless he said it; no thanks for a tip that never came',async()=>{
  const {softProblem,softRepair}=await import('../server/writer.ts');
  const soft=(x:any={})=>({recentOpeners:[],askedTopics:[],catalog:[],lockedWords:[],hisWords:'hey cutie kevin',...x}) as any;
  assert.equal(softProblem('lol same just chillin\n\nor are u just scrolling like me rn',soft()),'Brings up scrolling he never mentioned');
  assert.equal(softRepair('kevin i like that name 😊\n\nor are u just scrolling like me rn',soft()),'kevin i like that name 😊');
  assert.equal(softProblem('lol scrolling is a whole mood',soft({hisWords:'im just scrolling'})),undefined,'he said it first');
  assert.equal(softProblem("damn\n\nu weren't lying about that tip\n\nur making it hard to behave over here babe",soft()),'Thanks a tip that never came');
  assert.equal(softRepair("damn\n\nu weren't lying about that tip\n\nur making it hard to behave over here babe",soft()),'damn\n\nur making it hard to behave over here babe');
  assert.equal(softProblem('omg thank u for the tip baby',soft({tipped:true})),undefined,'a real tip');
});

// Round 3 (2026-10-13): "ur pussy looks so good…" → "glad u like what u see / had me blushing when i took it tbh / tried learning a
// song on guitar today and gave up lol". While he is sexual, nothing from her day.
test('while he is sexual, her day and hobbies stay out',async()=>{
  const {softRules,softProblem,softRepair}=await import('../server/writer.ts');
  const msgs=[{id:'f',conversationId:'c',role:'fan',content:'ur pussy looks so good i wanna eat it before i fill it',at:1,status:'received'}] as any;
  const soft=softRules(msgs,{stage:'tease',beat:'build',reasons:[]} as any,{brain:{heat:3},life:{share:[{id:'g',text:'gave up on learning a guitar song'}],follow:[],told:[]}});
  const flagged='glad u like what u see 😉\n\nhad me blushing when i took it tbh\n\ntried learning a song on guitar today and gave up lol';
  assert.equal(softProblem(flagged,soft),'Talks about her day while he is sexual');
  assert.equal(softRepair(flagged,soft),'glad u like what u see 😉\n\nhad me blushing when i took it tbh');
  const calm=softRules([{id:'f',conversationId:'c',role:'fan',content:'what u up to',at:1,status:'received'}] as any,{stage:'rapport',beat:'warm_up',reasons:[]} as any,{brain:{heat:0},life:{share:[{id:'g',text:'gave up on learning a guitar song'}],follow:[],told:[]}});
  assert.notEqual(softProblem('tried learning a song on guitar today lol what u up to?',calm),'Talks about her day while he is sexual','calm chat: fine');
});
