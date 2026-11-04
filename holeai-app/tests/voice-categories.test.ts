// Persona → Voice lines by moment: the chat's moment picks which of her lines the writer sees as "fan → her" examples;
// every line has a moment (her label, a label from before the moments, or the auto-sort); the lines are never changed.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {pickVoice,voiceFor} from '../server/writer.ts';
import {voiceLevelOf} from '../shared/types.ts';
import {classifyLine,momentsFor,sortVoice} from '../server/voice.ts';
import {INITIAL_CONFIG,INITIAL_STATE,VOICE_MOMENTS,type BrainOutput,type Conversation,type Creator,type Decision,type Heat,type Message,type VoiceCategory} from '../shared/types.ts';

// Test lines only (not anyone's real voice lines).
const lines=['heyy cutie 🥰 welcome','stoppp ur gonna make me blush 🙈 u always this smooth?','just lying in bed bored… entertain me? 😏','omg thank u babe u spoil me','ur loss babe 😝 it was sooo good','nice try babe, no discounts 🙈','did u even open what i sent? 👀','gn babe sweet dreams 😘','im a nursing student, second year','mmm i want u so bad rn','haha ur trouble 😏','long day? come here and tell me about it'];
const brain=(heat:Heat,patch:Partial<BrainOutput>={}):BrainOutput=>({...replayBrain([{id:'m',conversationId:'c',role:'fan',content:'hey',at:1,status:'received'} as Message]),heat,...patch});
const decision=(patch:Partial<Decision>={}):Decision=>({stage:'tease',beat:'build',reasons:[],heatCeiling:2,...patch});

test('the moment of the chat: the selling plan first, then what he said, then how hot it is',()=>{
  const mid={herReplies:3};
  assert.deepEqual(momentsFor(decision({stage:'offer',beat:'drop',offer:{price:12,media:[]}}),brain(1),'show me',mid),['drop','heated']);
  assert.deepEqual(momentsFor(decision({beat:'payoff'}),brain(1),'omg',mid),['after_buy','flirty']);
  assert.deepEqual(momentsFor(decision({beat:'tease_unlock',push:true}),brain(1),'haha',mid),['nudge','pout']);
  assert.deepEqual(momentsFor(decision({beat:'aftercare'}),brain(0,{intent:'decline'}),'nah not today',mid),['pout','flirty']);
  assert.deepEqual(momentsFor(decision(),brain(0),'can u do it for $5?',mid),['saying_no','flirty']);
  assert.deepEqual(momentsFor(decision(),brain(0),'add me on snap',mid),['saying_no','flirty']);
  assert.deepEqual(momentsFor(decision({meetupAsk:true}),brain(0),'lets grab coffee',mid),['saying_no','flirty']);
  assert.deepEqual(momentsFor(decision({beat:'support'}),brain(0,{vulnerability:'distress'}),'rough day honestly',mid),['support','his_day']);
  assert.deepEqual(momentsFor(decision(),brain(0),'gotta sleep gn',mid),['goodnight','flirty']);
  assert.deepEqual(momentsFor(decision(),brain(0),'hey im back',{returning:true,herReplies:5}),['welcome_back','greeting']);
  assert.deepEqual(momentsFor(decision({stage:'rapport',beat:'warm_up'}),brain(0),'hey',{herReplies:0}),['greeting','her_questions']);
  assert.deepEqual(momentsFor(decision(),brain(1),"you're hottt",mid),['compliment','flirty']);
  assert.deepEqual(momentsFor(decision(),brain(0),'what are u up to?',mid),['wyd','her_questions']);
  assert.deepEqual(momentsFor(decision(),brain(0),'tell me about u',mid),['about_her','her_questions']);
  assert.deepEqual(momentsFor(decision(),brain(2),'what are u wearing',mid),['heated','explicit']);
  assert.deepEqual(momentsFor(decision(),brain(3),'…',mid),['explicit','heated']);
  assert.deepEqual(momentsFor(decision(),brain(1),'u make me smile',mid),['flirty','compliment']);
  assert.deepEqual(momentsFor(decision(),brain(0),'lol',mid),['dry_fan','her_questions']);
  assert.deepEqual(momentsFor(decision(),brain(0),'long day at work',mid),['his_day','her_questions']);
});

test('every line gets a moment: her label wins, old labels are read as their moment, the rest are sorted by their words',()=>{
  assert.equal(classifyLine('heyy cutie 🥰 welcome'),'greeting');assert.equal(classifyLine('gn babe sweet dreams 😘'),'goodnight');
  assert.equal(classifyLine('nice try babe, no discounts 🙈'),'saying_no');assert.equal(classifyLine('did u even open what i sent? 👀'),'nudge');
  assert.equal(classifyLine('omg thank u babe u spoil me'),'after_buy');assert.equal(classifyLine('mmm i want u so bad rn'),'heated');
  assert.equal(classifyLine('just lying in bed bored… entertain me? 😏'),'wyd');assert.equal(classifyLine('im a nursing student, second year'),'about_her');
  const sorted=sortVoice(lines,{'ur loss babe 😝 it was sooo good':'pouting','long day? come here and tell me about it':'small_talk','stoppp ur gonna make me blush 🙈 u always this smooth?':'flirty','mmm i want u so bad rn':'heated','haha ur trouble 😏':'flirty'});
  assert.equal(Object.keys(sorted).length,lines.length,'every line has a moment');
  assert.equal(sorted['ur loss babe 😝 it was sooo good'],'pout','an old "pouting" label is a pout');
  assert.equal(sorted['long day? come here and tell me about it'],'his_day','old "small talk" is sorted among the small-talk moments');
  assert.equal(sorted['stoppp ur gonna make me blush 🙈 u always this smooth?'],'compliment','a flirty line answering a compliment is a compliment');
  assert.equal(sorted['mmm i want u so bad rn'],'heated','her own label stays');assert.equal(sorted['haha ur trouble 😏'],'flirty');
  assert.equal(sorted['heyy cutie 🥰 welcome'],'greeting','an unlabelled line is sorted by its words');
  assert.equal(sortVoice(['fuck me harder babe'],{'fuck me harder babe':'heated'})['fuck me harder babe'],'explicit','an explicit "heated" line is explicit');
  assert.equal(sortVoice(['ur loss, the pics are still waiting tho 👀'],{'ur loss, the pics are still waiting tho 👀':'pouting'})['ur loss, the pics are still waiting tho 👀'],'nudge');
});

test('the writer sees her lines for the moment as "fan → her" examples, then the rest of her style; lines kept for one moment stay there',()=>{
  const cats=sortVoice(lines);
  const compliment=pickVoice(lines,1,{categories:cats,moment:['compliment','flirty']});
  assert.equal(compliment.examples[0].her,'stoppp ur gonna make me blush 🙈 u always this smooth?');
  assert.ok(VOICE_MOMENTS.compliment.fan.includes(compliment.examples[0].fan),'shown with a compliment from a fan');
  assert.ok(compliment.examples.some(e=>e.moment==='flirty'),'and the next closest moment');
  assert.ok(!compliment.style.includes('nice try babe, no discounts 🙈'),'a "saying no" line is not a general style example');
  assert.ok(!compliment.style.includes('omg thank u babe u spoil me'),'nor an "after he buys" line');
  assert.ok(compliment.examples.length+compliment.style.length<=12);
  const no=pickVoice(lines,0,{categories:cats,moment:['saying_no','flirty']});
  assert.equal(no.examples[0].her,'nice try babe, no discounts 🙈');
  // Rotation: a long chat does not lean on the same lines every time.
  const many=Array.from({length:8},(_,i)=>`flirty line ${i} 😏`),manyCats=Object.fromEntries(many.map(l=>[l,'flirty' as VoiceCategory]));
  assert.notDeepEqual(pickVoice(many,1,{categories:manyCats,moment:['flirty'],seed:0}).examples.map(e=>e.her),pickVoice(many,1,{categories:manyCats,moment:['flirty'],seed:3}).examples.map(e=>e.her));
  assert.equal(voiceFor(lines,2,{categories:cats,moment:['heated','explicit']}).length<=12,true);
});

test('saving labels: old labels are read as moments, unknown ones are refused, other settings never wipe them; the writer shows the examples',async()=>{
  const store=new Store(':memory:');
  const owner:Creator={id:'voice-owner',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,voiceExamples:lines,voiceCategories:{'ur loss babe 😝 it was sooo good':'pouting'} as any}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const {app,engine}=await createApplication(store);await app.ready();
  try{
    // At start every line got a moment (labels only; the lines are untouched).
    const started=engine.creator(owner.id).config;
    assert.deepEqual(started.voiceExamples,lines,'the lines are never changed');
    assert.equal(Object.keys(started.voiceCategories??{}).length,lines.length);assert.equal(started.voiceCategories!['ur loss babe 😝 it was sooo good'],'pout');
    assert.ok(store.all<any>('audit').some(a=>a.action==='voice_lines_sorted'),'the auto-sort is recorded (counts only)');
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    assert.equal((await request('PUT',`/api/creators/${owner.id}/config`,{voiceCategories:{'haha ur trouble 😏':'small_talk'}})).statusCode,200,'an old label still saves');
    assert.equal(engine.creator(owner.id).config.voiceCategories!['haha ur trouble 😏'],'his_day','…read as a small-talk moment');
    assert.equal((await request('PUT',`/api/creators/${owner.id}/config`,{voiceCategories:{'haha ur trouble 😏':'spicy'}})).statusCode,400,'unknown moments are refused');
    assert.equal((await request('PUT',`/api/creators/${owner.id}/config`,{voiceCategories:{'haha ur trouble 😏':'compliment'}})).statusCode,200);
    assert.equal((await request('PUT',`/api/creators/${owner.id}/config`,{creatorName:'Luna Rose'})).statusCode,200);
    const saved=(await request('GET',`/api/creators/${owner.id}/config`)).json().config;
    assert.equal(saved.voiceCategories['haha ur trouble 😏'],'compliment');assert.equal(Object.keys(saved.voiceCategories).length,lines.length);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Josh',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
    store.put('conversation',conv.id,conv,owner.id);
    const creator=engine.creator(owner.id),ctx=engine.writerContext(engine.conversation(conv.id),creator,creator.config,decision({beat:'payoff'}),brain(1),[],[]);
    assert.deepEqual(ctx.moment,['after_buy','flirty']);
    assert.match(ctx.system,/Her own replies at moments like this one \(fan → her\)[^\n]*her: "omg thank u babe u spoil me"/);
    assert.doesNotMatch(/How she really texts[^\n]*/.exec(ctx.system)?.[0]??'',/no discounts/,'a "saying no" line is not shown after a buy');
  }finally{await app.close();store.close();}
});

test('her own questions: a card of her own, sorted from her lines, shown as "her own question to him"',()=>{
  assert.equal(classifyLine('so what do u do for fun 👀?'),'her_questions');assert.equal(classifyLine('u from around here?'),'her_questions');
  assert.equal(classifyLine('stoppp ur gonna make me blush 🙈 u always this smooth?'),'compliment','a compliment answer stays a compliment');
  const qs=['so what do u do for fun 👀?','u from around here?'],cats=Object.fromEntries(qs.map(q=>[q,'her_questions' as VoiceCategory]));
  const p=pickVoice(qs,0,{categories:cats,moment:['his_day','her_questions']});
  assert.deepEqual(p.examples.map(e=>[e.moment,e.fan]),[['her_questions',''],['her_questions','']],'no fan message: she starts');
});

test('selling lines are written per Aggressiveness level; the page level leads, then lines for any level, then the nearest levels',()=>{
  assert.deepEqual([1,1.2,1.25,1.7,1.75,2.2,2.25,2.5].map(voiceLevelOf),['relaxed','relaxed','balanced','balanced','assertive','assertive','max','max'],'the dashboard cut-offs');
  const lines=['no rush babe its there whenever u want 😘','u really gonna leave me hanging? open it 😤','did u see what i left u 👀','hmm still waiting on u 👀'];
  const cats=Object.fromEntries(lines.map(l=>[l,'nudge' as VoiceCategory]));
  const levels={[lines[0]]:'relaxed' as const,[lines[1]]:'max' as const,[lines[3]]:'balanced' as const};
  const at=(aggro:number)=>pickVoice(lines,1,{categories:cats,levels,aggro,moment:['nudge','pout']}).examples.map(e=>e.her);
  assert.deepEqual(at(1),[lines[0],lines[2],lines[3],lines[1]],'Relaxed: her Relaxed line, any-level, then Balanced, Max last');
  assert.deepEqual(at(2.5),[lines[1],lines[2],lines[3],lines[0]],'Max: her Max line first');
  assert.deepEqual(at(1.5),[lines[3],lines[2],lines[0],lines[1]],'Balanced: Balanced, any-level, then the neighbours');
  const flirty=['a 😏','b 😘'];
  assert.deepEqual(pickVoice(flirty,1,{categories:{[flirty[0]]:'flirty',[flirty[1]]:'flirty'},levels:{[flirty[1]]:'max'},aggro:2.5,moment:['flirty']}).examples.map(e=>e.her),flirty,'levels only reorder selling moments');
});

test('level tags save with the lines; a tag for a line that is gone is dropped; only the four levels',async()=>{
  const store=new Store(':memory:'),owner:Creator={id:'level-owner',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,voiceExamples:['no rush babe 😘','open it 😤']}};
  store.put('creator',owner.id,owner,owner.id);
  const {app,engine}=await createApplication(store);await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const put=(payload:any)=>app.inject({method:'PUT',url:`/api/creators/${owner.id}/config`,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},payload});
    assert.equal((await put({voiceExamples:['no rush babe 😘','open it 😤'],voiceCategories:{'no rush babe 😘':'nudge','open it 😤':'nudge'},voiceLevels:{'no rush babe 😘':'relaxed','open it 😤':'max','gone line':'balanced'}})).statusCode,200);
    assert.deepEqual(engine.creator(owner.id).config.voiceLevels,{'no rush babe 😘':'relaxed','open it 😤':'max'});
    assert.equal((await put({voiceLevels:{'open it 😤':'spicy'}})).statusCode,400);
    const moments=(await app.inject({method:'GET',url:`/api/voice-moments?creatorId=${owner.id}`,headers:{host:'127.0.0.1',cookie}})).json();
    assert.equal(moments.level,'relaxed');assert.deepEqual(moments.levels.map((l:any)=>l.id),['relaxed','balanced','assertive','max']);
    assert.equal(moments.stages.find((st:any)=>st.id==='rapport').moments.includes('her_questions'),true);
  }finally{await app.close();store.close();}
});
