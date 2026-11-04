// Second thoughts (owner 2026-10-12: "after every turn, even if the fan doesn't reply yet, it thinks if it should say something
// more; it doesn't have to if we said enough, but if it should, it adds to the previous lines, at any stage"). Her chats: a
// bubble 10 s or more after the rest in 26% of her replies, ~15 s later; fewer after her question or a long reply; more when flirty.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {secondThought} from '../server/director.ts';
import {chatHeat} from '../server/playbook.ts';
import {softRules} from '../server/writer.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job} from '../shared/types.ts';

test('the Director adds a second thought at her rates: less after her question or a long reply, more when he is flirty, ~15 s later',()=>{
  const rate=(o:{bubbles:number;asked:boolean;heat:number})=>{let n=0,ms:number[]=[];for(let k=0;k<4000;k++){const t=secondThought({...o,seed:`s${k}`});if(t){n++;ms.push(t.ms);}}return {p:n/4000,ms};};
  const one=rate({bubbles:1,asked:false,heat:0}),asked=rate({bubbles:1,asked:true,heat:0}),long=rate({bubbles:3,asked:false,heat:0}),hot=rate({bubbles:1,asked:false,heat:2});
  assert.ok(Math.abs(one.p-0.31)<0.04,`after one bubble ~31% (${one.p})`);
  assert.ok(asked.p<one.p*0.6,'after her own question she mostly waits for him');
  assert.ok(long.p<one.p,'after a long reply less often');
  assert.ok(hot.p>one.p,'more often when he is flirty');
  assert.ok(one.ms.every(x=>x>=11000&&x<=21000),'about 15 s later');
});

test('her chats\' heat labels: sexting words are explicit, casual swearing is not',()=>{
  assert.equal(chatHeat('suck on it hardd'),3);assert.equal(chatHeat('im so wet for u'),3);assert.equal(chatHeat('ride u slow'),3);
  assert.ok(chatHeat('ugh work sucks today')<3);assert.ok(chatHeat('im fucked lol forgot my keys')<3);assert.equal(chatHeat('that lingerie tho'),2);
});

const owner:Creator={id:'st',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:4,firstPpvFloor:18,hotTurns:3,coldThreshold:9}}};
const LINES=["omg stop ur funny","wait really","thats so cute","hehe ok i see u","tell me more","no way lol","ur so sweet","mm i like that","okay now im curious","lol same"];let n=0;
async function setup(after?:string[]){
  const writes:string[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body),name=body.response_format?.json_schema?.name;
    if(name==='creator_writer')writes.push(String(options.body));
    const content=name==='creator_brain'?JSON.stringify(replayBrain(JSON.parse(body.messages[1].content).history.map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'})))):JSON.stringify({bubbles:[`${LINES[n%LINES.length]} ${['hehe','lol','omg','tbh','fr','ngl','haha','mm'][Math.floor(n++/LINES.length)%8]}`],afterthought:name==='creator_writer'?after?.[0]??'':''});
    return Response.json({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.0001}});}) as typeof fetch;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Jo',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1};
  store.put('conversation',conv.id,conv,owner.id);
  await request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:5,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture-provider']}});
  const pass=async(ms:number)=>{store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+ms);await engine.tick();};
  const say=async(text:string)=>{await request('POST',`/api/conversations/${conv.id}/messages`,{content:text,eventId:randomUUID(),pipeline:'two_layer'});const job=engine.queue(conv.id,'model');await engine.generate(job);const g=store.get<Job>('job',job.id)!;if(g.status!=='ready')throw new Error(`reply ${g.status}: ${g.error} | ${(g.calls??[]).map(c=>c.role+':'+(c.error??'ok')).join(',')}`);engine.approve(job.id);await engine.tick();return job;};
  // One sexting reply whose writer wrote a second thought with it (the writer decides; owner 2026-10-13).
  // (A fixture reply that reads as a question, "wait really", is never followed by one: the lock; the next reply is tried.)
  const untilThought=async()=>{for(let k=0;k<6;k++){await say(['mm u make me so hard','i want u so bad rn','ur so sexy babe'][k%3]);const t=store.all<Job>('job').find(j=>j.conversationId===conv.id&&j.kind==='addon'&&j.status==='scheduled');if(t)return t;}throw new Error('no second thought scheduled');};
  return {store,engine,conv,pass,say,untilThought,writes,next:()=>after?.shift(),close:async()=>{await app.close();store.close();}};
}

test('he stays quiet: ~15 s later she adds one bubble continuing her reply; no second one in a row',async()=>{
  const f=await setup(['and im still thinking about it']);try{
    const t=await f.untilThought();assert.ok(t.dueAt-f.engine.now()<=18000,'about 10 s');assert.equal(t.decision.addon,true);assert.equal(t.decision.addonText,'and im still thinking about it');
    await f.pass(25000);
    const job=f.store.all<Job>('job').find(j=>j.conversationId===f.conv.id&&j.kind==='addon'&&j.status!=='scheduled'&&j.status!=='superseded')!;
    assert.ok(job,'her second thought is on its way');
    const writes=f.writes.length;await f.engine.generate(job);f.engine.approve(job.id);await f.engine.tick();
    assert.equal(f.writes.length,writes,'no writer call: she wrote it with her reply');
    const sent=f.engine.messages(f.conv.id).filter(m=>m.jobId===job.id);
    assert.equal(sent.length,1,'one bubble');assert.equal(f.store.get<Job>('job',job.id)!.decision.offer,undefined,'nothing offered');
    assert.ok(!f.store.all<Job>('job').some(j=>j.conversationId===f.conv.id&&j.kind==='addon'&&j.status==='scheduled'),'never a second one in a row');
  }finally{await f.close();}
});

test('he writes first: her second thought is dropped and she just answers him',async()=>{
  const f=await setup(['and im still thinking about it']);try{
    const t=await f.untilThought();
    await f.say('wait what do u mean');
    await f.pass(25000);
    assert.equal(f.store.get<Job>('job',t.id)!.status,'cancelled');
  }finally{await f.close();}
});

test('Persona → Texting: rarely, like her, chatty; a caption never says she made it for him',async()=>{
  const p=(level:number)=>{let n=0;for(let k=0;k<4000;k++)if(secondThought({bubbles:1,asked:false,heat:0,seed:`l${k}`,level}))n++;return n/4000;};
  assert.ok(p(0.5)<p(1)&&p(1)<p(1.6),'rarely < like her < chatty');
  const {LIVE_FILMING}=await import('../server/writer.ts');
  assert.ok(LIVE_FILMING.test('made this just for you… want a peek? 😈'));assert.ok(LIVE_FILMING.test('made this little video just for u... wanna see?'));assert.ok(LIVE_FILMING.test('made a vid for u'));assert.ok(LIVE_FILMING.test('u gonna see what i made for u or what? 😏'));assert.ok(!LIVE_FILMING.test('omg u make me so wet… wait till u see this'));
});

test('captions never narrate the delivery or claim she made it for him (caption test 2026-10-12)',async()=>{
  const {NARRATES_DELIVERY,LIVE_FILMING}=await import('../server/writer.ts');
  for(const t of ['just sent u a little peek','here\'s what i was wearing this morning','here\'s a little shower clip for u'])assert.ok(NARRATES_DELIVERY.test(t),t);
  assert.ok(LIVE_FILMING.test('made u a little video of me stretching'));assert.ok(!NARRATES_DELIVERY.test('red lace against my skin, fairy lights on my thighs'));
});

// Owner QA 2026-10-12 (screenshot): her second thought came out as a normal turn: "nice texas is huge right" / "what do u actually
// do for fun…?" / "i'm about to head to my morning classes soon": three bubbles, a second question while hers was open, a new
// topic. A second thought has its own locked plan and shape: one bubble, no question.
test('a second thought is locked: its own plan (no react, no question), one bubble, never a question',async()=>{
  const plan=softRules([{id:'f',conversationId:'c',role:'fan',content:'I live in texas',at:1,status:'received'},{id:'a',conversationId:'c',role:'ai',content:'thats a whole different vibe\n\nwhats the best thing about living there?',at:2,status:'sent',jobId:'j'}] as any,{stage:'rapport',beat:'warm_up',addon:true,reasons:[]} as any);
  assert.equal(plan.talk?.move,undefined,'no lead move: not a turn of its own');assert.equal(plan.talk?.ask,false);
  assert.equal(plan.mustAsk,false);assert.equal(plan.noQuestion,true);assert.match(plan.talk!.line,/yours is still open/);
  const f=await setup(['and the beach is literally 5 mins from me. what do u do for fun?']);try{
    await f.untilThought();await f.pass(25000);
    const job=f.store.all<Job>('job').find(j=>j.conversationId===f.conv.id&&j.kind==='addon'&&j.status==='pending')!;
    await f.engine.generate(job);
    const done=f.store.get<Job>('job',job.id)!;
    assert.equal(done.status,'cancelled','a question in it: dropped whole (cutting it out left fragments, test round 2026-10-13)');assert.match(done.error??'',/had a question/);
  }finally{await f.close();}
  const g=await setup(['what about u?']);try{
    await g.untilThought();await g.pass(25000);
    const job=g.store.all<Job>('job').find(j=>j.conversationId===g.conv.id&&j.kind==='addon'&&j.status==='pending')!;
    await g.engine.generate(job);
    const done=g.store.get<Job>('job',job.id)!;
    assert.equal(done.status,'cancelled','only a question: she adds nothing');assert.match(done.error??'',/had a question/);
  }finally{await g.close();}
});

// Owner flag 60 (2026-10-12): "it's replying to itself on second thought": "i feel u, i gave up after like 20 mins hehe".
test('a second thought never replies to herself: an echo-reaction opener goes, the thought stays',async()=>{
  const f=await setup(['i feel u, i gave up after like 20 mins hehe']);try{
    await f.untilThought();await f.pass(25000);
    const job=f.store.all<Job>('job').find(j=>j.conversationId===f.conv.id&&j.kind==='addon'&&j.status==='pending')!;
    await f.engine.generate(job);
    assert.equal(f.store.get<Job>('job',job.id)!.content,'i gave up after like 20 mins hehe');
  }finally{await f.close();}
});

// Owner flags 2026-10-12 (auto fans): three second thoughts after her own question answered it herself ("what kinda construction
// you do?" → "mostly building houses") or pulled the chat off it. After her question there is no second thought.
test('no second thought after her question: she waits for his answer',()=>{
  for(let k=0;k<2000;k++)assert.equal(secondThought({bubbles:1,asked:true,heat:2,seed:`q${k}`,level:2}),undefined);
  let n=0;for(let k=0;k<2000;k++)if(secondThought({bubbles:1,asked:false,heat:0,seed:`q${k}`}))n++;
  assert.ok(n>400&&n<850,'still about a quarter to a third when she asked nothing');
});

// Owner 2026-10-12: second thoughts only while sexting (17 flagged in rapport and tease).
// Owner 2026-10-13 (Alex: "lol maybe goon a little / jk" → "lol u got me blushing 😳" and nothing; "like a brain decide it… dont
// ground it in Math"): the writer decides with her reply; an empty afterthought means none, never a dice roll.
test('the writer decides: a second thought she wrote is scheduled, none when she leaves it empty',async()=>{
  const f=await setup(['careful or i might give u a reason to 😏','']);try{
    await f.say('lol maybe goon a little jk');
    const add=f.store.all<Job>('job').filter(j=>j.conversationId===f.conv.id&&j.kind==='addon');
    assert.equal(add.length,1,'rapport, his flirt, her flat reply: she adds the next step');assert.equal(add[0].decision.addonText,'careful or i might give u a reason to 😏');
    f.next();await f.say('haha ok');
    assert.equal(f.store.all<Job>('job').filter(j=>j.conversationId===f.conv.id&&j.kind==='addon'&&j.status==='scheduled').length,0,'she left it empty: none (and his message cancelled the first)');
  }finally{await f.close();}
});

// Owner 2026-10-13 (Alex: "lol maybe goon a little / jk" → "lol u got me blushing 😳" and nothing): a flat reply always gets a second
// thought that takes the next step; second thoughts are back in rapport (not only sexting) but stay on the subject.
test('outside sexting a second thought never brings up her pics or videos',async()=>{
  const {offSubjectThought}=await import('../server/pipeline.ts');
  const m=(content:string,role:'fan'|'ai')=>({id:content,conversationId:'c',role,content,at:1,status:'received'}) as any;
  const chat=[m('i play fifa mostly','fan'),m('fifa huh i suck at it lol','ai')];
  assert.equal(offSubjectThought('she just knocked over my water glass 😒',chat,1),undefined,'a small new detail of hers is fine (owner liked it)');
  assert.equal(offSubjectThought('my little video is just waiting for u',chat,1),'a second thought about her pics or videos');
  assert.equal(offSubjectThought('my little video is just waiting for u',chat,3),undefined,'sexting keeps its own rules');
});
