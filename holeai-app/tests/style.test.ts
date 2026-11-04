// She texts like a person (server/texting.ts) and arrives like one: her habits on a finished draft at her measured rates
// (deterministic, never on prices, names or a caption), a busy delay from her schedule, and the "u there?" ping.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {humanize,measureTexting,type TextingProfile} from '../server/texting.ts';
import {busyDelay} from '../server/pipeline.ts';
import {dayKey,herClock} from '../server/life.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job} from '../shared/types.ts';

const her:TextingProfile={lines:500,stretchShare:0.2,noApostropheShare:0.97,lowerIShare:0.8,bubbleWords:6,typoShare:0.03};

test('her habits are measured from her own lines: apostrophes, lowercase i, bubble length, stretched words, slips',()=>{
  const lines=[...Array(20).fill('dont worry im fine'),...Array(10).fill("i'm so tired"),'sooo cute','helloooo','i think so','tierd lol',...Array(5).fill('so tired today')];
  const p=measureTexting(lines);
  assert.ok(p.noApostropheShare>0.6&&p.noApostropheShare<0.8,String(p.noApostropheShare));
  assert.ok(p.lowerIShare>0.9);assert.ok(p.stretchShare>0);assert.ok(p.typoShare>0,'"tierd" next to "tired"');
  assert.equal(measureTexting([]).lines,0);
});

test('applied to a draft: the same seed gives the same result; prices, numbers, names and the PPV caption are never touched',()=>{
  const draft=["I don't know, I'm so tired today. Work was crazy and the boss was really annoying",'hope Matt is ok','its $15 for the set'];
  const a=humanize(draft,her,{seed:'x1',names:['Matt']}),b=humanize(draft,her,{seed:'x1',names:['Matt']});
  assert.deepEqual(a,b);
  assert.ok(a.bubbles.some(x=>/\bdont\b/.test(x)),'her apostrophes go');
  assert.ok(a.bubbles.includes('hope Matt is ok')||a.bubbles.some(x=>x.includes('Matt')),'names stay');
  assert.ok(a.bubbles.includes('its $15 for the set'),'a bubble with a price is untouched');
  const cap=humanize(['ok so','made this one for u'],her,{seed:'x2',protectLast:true});assert.equal(cap.bubbles.at(-1),'made this one for u');
  assert.deepEqual(humanize(draft,{...her,lines:3},{seed:'x1'}).changed,false,'too few of her lines to know her habits');
});

test('one thought per bubble when she texts short; stretched words and slips at about her rate; typos off means none',()=>{
  const long=humanize(['omg that is crazy. i would never do that lol. anyway how was work'],her,{seed:'s',typos:'off'});
  assert.ok(long.bubbles.length>=2,'split into short bubbles');
  let stretched=0,slips=0,fixes=0;
  for(let k=0;k<400;k++){
    const r=humanize(['so this is so cute','i was thinking about dinner tonight'],her,{seed:`r${k}`,typos:'like_her'});
    if(r.bubbles.join(' ').includes('sooo'))stretched++;
    if(['cute','thinking','about','dinner','tonight'].some(w=>!r.bubbles.join(' ').includes(w)))slips++;
    if(r.bubbles.some(b=>b.startsWith('*')))fixes++;
  }
  assert.ok(stretched>40&&stretched<130,`stretched ${stretched} of 400 (her rate 20%)`);
  assert.ok(slips>30&&slips<140,`slips ${slips} of 400`);assert.ok(fixes>0,'sometimes she fixes it: "*word"');
  for(let k=0;k<100;k++){const r=humanize(['i was thinking about dinner tonight'],her,{seed:`o${k}`,typos:'off'});assert.match(r.bubbles.join(' '),/thinking about dinner tonight/);}
});

async function app(){
  const store=new Store(':memory:'),built=await createApplication(store);await built.app.ready();
  const owner:Creator={id:'tx',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',humanChatters:false,texting:{busyMaxMinutes:10,pingMinutes:3},nudgeEnabled:false}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'auto',paused:false,takeover:false,updatedAt:1};
  store.put('conversation',conv.id,conv,owner.id);
  return {...built,store,owner,conv,close:async()=>{await built.app.close();store.close();}};
}
const job=(f:any,content:string,decision:any={stage:'rapport',beat:'warm_up',reasons:[]}):Job=>({id:randomUUID(),conversationId:f.conv.id,status:'queued',kind:'reply',source:'model',replySource:'model',content,decision,conversationRevision:f.engine.conversation(f.conv.id).revision,creatorRevision:1,controlEpoch:1,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()});

test('busy: when her day says she is busy, the first reply waits a few minutes (within the cap), never on a money moment',async()=>{
  const f=await app();try{
    const date=herClock(f.owner.config,f.engine.now()).date;
    f.store.put('life_day',dayKey(f.owner.id,date),{date,mood:'tired',schedule:[{from:0,to:24,doing:'online class',busy:true}],moments:[],beats:[],source:'owner'},f.owner.id);
    const conv=f.engine.conversation(f.conv.id),wait=busyDelay(f.engine,f.owner,conv,job(f,'hey'));
    assert.ok(wait>=3*60_000&&wait<=10*60_000,String(wait));
    assert.equal(busyDelay(f.engine,f.owner,conv,job(f,'for u',{stage:'offer',beat:'drop',reasons:[],offer:{price:12,media:[]}})),0,'a PPV goes right away');
    assert.equal(busyDelay(f.engine,{...f.owner,config:{...f.owner.config,texting:{busyMaxMinutes:0}}},conv,job(f,'hey')),0,'switched off');
    assert.equal(busyDelay(f.engine,f.owner,{...conv,playground:{placeholders:true}},job(f,'hey')),0,'never in the Playground');
  }finally{await f.close();}
});

test('"u there?": 2–3 minutes after he stops answering mid-chat (owner), cancelled when he answers; off when Texting turns it off',async()=>{
  const f=await app();try{
    f.engine.deliver(job(f,'omg same\n\nwhat did u eat today?'));
    const ping=f.store.all<Job>('job').find(j=>j.kind==='ping')!;
    const after=ping.dueAt-f.engine.now();assert.equal(ping.status,'scheduled');assert.ok(after>=3*60_000&&after<4*60_000,'the set minutes, plus up to a minute');
    assert.equal(ping.decision.ping,true);
    // He answers: the conversation changed, so the ping is cancelled when it comes due.
    const c=f.engine.conversation(f.conv.id);c.revision++;f.store.put('conversation',c.id,c,f.owner.id);
    f.store.put('meta','clockOffset',4*60_000);await f.engine.tick();
    assert.equal(f.store.get<Job>('job',ping.id)!.status,'cancelled');
    f.engine.deliver(job(f,'lol same'));
    assert.equal(f.store.all<Job>('job').filter(j=>j.kind==='ping'&&j.status==='scheduled').length,1,'mid-chat, even without a question');
    const off=f.engine.creator(f.owner.id);off.config={...off.config,texting:{...off.config.texting,pingMinutes:null}};f.store.put('creator',off.id,off,off.id);
    for(const j of f.store.all<Job>('job').filter(j=>j.kind==='ping'))f.store.remove('job',j.id);
    f.engine.deliver(job(f,'haha ok'));
    assert.equal(f.store.all<Job>('job').filter(j=>j.kind==='ping').length,0,'switched off: no ping');
  }finally{await f.close();}
});

test('the plan\'s shape is kept by code when measured from her chats: no question when it said none, not many more bubbles than she sends',async()=>{
  const {keepShape}=await import('../server/texting.ts');
  const shape={ask:false,bubbles:1,enforceAsk:true,enforceBubbles:true};
  // One bubble planned: one bubble; a short opener joins the next one (human test round 6: the bot sent one bubble 9% of the
  // time against her 28%, because one extra was let through).
  assert.deepEqual(keepShape(['omg same','long day here too. what did u eat?'],shape),['omg same long day here too'],'joined, the question still dropped (none planned)');
  assert.deepEqual(keepShape(['what did u eat?'],shape),['what did u eat?'],'never the whole reply');
  assert.deepEqual(keepShape(['ugh that sounds rough','im in bed already lol','b'],{...shape,enforceAsk:false}),['ugh that sounds rough im in bed already lol b'],'a short reply is joined, nothing cut');
  const long=['so i finally finished that whole season last night with my roommate and honestly the ending completely wrecked me','like i was not ready at all','anyway what about u'];
  assert.deepEqual(keepShape(long,{...shape,enforceAsk:false}),[long[0],long.slice(1).join(' ')],'a long one keeps two bubbles, nothing cut');
  assert.deepEqual(keepShape(['a','b','c','d'],{...shape,bubbles:2}),['a','b c d'],'more than planned: the extra bubbles join her last one while it stays short');
  assert.deepEqual(keepShape(['a','b','c','d?'],{...shape,enforceAsk:false,enforceBubbles:false}),['a','b','c','d?'],'not measured: nothing enforced');
});

test('the Director samples her bubble count from her own mix (about 4 in 10 of her turns are one bubble)',async()=>{
  const {planTalk}=await import('../server/talk.ts');
  const mix=[0.39,0.33,0.16,0.07,0.05];let ones=0,total=0;
  for(let k=0;k<300;k++){const p=planTalk({beat:'build',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:8,fanText:'long shift today at the site',
    director:{tier:'new',style:'neutral',sessionFlirts:0,probes:0,turnsSinceProbe:99,rapportDone:false,seed:`b${k}`,bubbleMix:mix,askRate:0.15}})!;
    if(p.bubbles===1)ones++;total+=p.bubbles;assert.equal(p.enforce?.bubbles,true);}
  assert.ok(ones>80&&ones<170,`one bubble in ${ones} of 300`);assert.ok(total/300<2.6,`average ${(total/300).toFixed(2)}`);
});

test('her emoji rate is measured from her real chats too',()=>{
  const p=measureTexting([...Array(19).fill('lol ok'),'aww 🥰']);
  assert.equal(p.emojiShare,0.05);
});

test('the shape trim never leaves a stub ("lol" / "sooo"): a reply that would be cut to a few words stays whole',async()=>{
  const {keepShape}=await import('../server/texting.ts');
  const shape={ask:false,bubbles:2,enforceAsk:true,enforceBubbles:true};
  assert.deepEqual(keepShape(['lol','sooo','what should i call u?'],shape),['lol','sooo what should i call u?'],'nothing cut: the extra bubble joins the last');
  assert.deepEqual(keepShape(['omg that shift sounds brutal','did u eat yet?'],shape),['omg that shift sounds brutal']);
});

test('the shape trim never leaves a stub ("lol" / "sooo"): a reply that would be cut to a few words stays whole',async()=>{
  const {keepShape}=await import('../server/texting.ts');
  const shape={ask:false,bubbles:2,enforceAsk:true,enforceBubbles:true};
  assert.deepEqual(keepShape(['lol','sooo','what should i call u?'],shape),['lol','sooo what should i call u?'],'nothing cut: the extra bubble joins the last');
  assert.deepEqual(keepShape(['omg that shift sounds brutal','did u eat yet?'],shape),['omg that shift sounds brutal']);
});

test('a bubble that only repeats his last message goes; the rest of her reply stays (full-PPV run: "magical id say yes" echoed)',async()=>{
  const {dropEcho}=await import('../server/texting.ts');
  assert.deepEqual(dropEcho(['magical id say yes','lol glad you liked it'],'magical id say yes'),['lol glad you liked it']);
  assert.deepEqual(dropEcho(['aint mad at it huh','ur trouble'],'aint mad at it'),['aint mad at it huh','ur trouble'],'a playful echo with her twist stays');
  assert.deepEqual(dropEcho(['lol'],'lol'),['lol'],'never the whole reply');
  assert.deepEqual(dropEcho(['ok','same'],'ok'),['ok','same'],'short messages are not echoes');
});
