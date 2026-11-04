// Writer V3: style profile, output guards, bubbles, context contents and bounded regeneration. Offline, mocked transport.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {replayBrain} from '../server/brain.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {applyStyle,itemWords,splitBubbles,styleProfile,timeGapLabel,typingDelayMs,writerGuards,writerSystem,wrongItem} from '../server/writer.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type Media,type Message} from '../shared/types.ts';

const voice=['hey you 🥰 what are you up to tonight','mmm tell me more 👀','ok wait now i want to know'];
const owner:Creator={id:'writer-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,creatorName:'Luna',humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,voiceExamples:voice,fetishes:['Beach'],pacing:{rapportTurns:2,firstPpvFloor:20,hotTurns:2,coldThreshold:5}}};
const catalog:Media[]=[{id:'beach',name:'Beach collection',type:'photo',tags:['beach','secret-tag'],approved:true,description:'Outdoor photographs by the shore.'},{id:'unapproved',name:'Draft set',type:'photo',description:'Not approved yet.'}];
const msg=(content:string,role:Message['role']='ai'):Message=>({id:randomUUID(),conversationId:'c',role,content,at:1,status:'local_accepted'});

test('style profile mirrors the Persona panel and casing follows her lines',()=>{
  const p=styleProfile(voice);
  assert.equal(p.lines,3);assert.equal(p.lowercaseShare,1);assert.ok(p.emojiShare>0.5);assert.ok(p.emojis.includes('🥰'));
  assert.equal(applyStyle('Hey there. You made my day!',p),'hey there. you made my day!');
  assert.equal(applyStyle('Hey there.',styleProfile(['Hello. Nice to meet you.','Good morning!'])),'Hey there.');
});

test('guards: free, hard limits, heat ceiling, assistant phrasing, near and cross-fan repeats, length',()=>{
  const p=styleProfile(voice),base={ownRecent:[] as Message[],creatorRecent:[] as string[],ceiling:1,profile:p};
  assert.match(writerGuards('this one is free for you',base)!,/free/);
  assert.equal(writerGuards('feel free to tell me more',base),undefined);
  assert.match(writerGuards('we could meet up in person',base)!,/hard limit/);
  assert.match(writerGuards('you are so sexy',{...base,ceiling:1})!,/hotter/);
  assert.equal(writerGuards('you are so sexy',{...base,ceiling:2}),undefined);
  assert.match(writerGuards('How can I help you today?',base)!,/Assistant/);
  assert.match(writerGuards('Hey, how was your day!!',{...base,ownRecent:[msg('hey how was your day')]})!,/Repeated/);
  assert.match(writerGuards('so what did you get up to this weekend then',{...base,creatorRecent:['so what did you get up to this weekend then?']})!,/another fan/);
  assert.match(writerGuards(Array(80).fill('word').join(' '),base)!,/longer/);
});

test('bubbles split on blank lines (max 5: one thought each) and typing time follows reply speed',()=>{
  assert.deepEqual(splitBubbles('one\n\ntwo\n\nthree\n\nfour'),['one','two','three','four']);
  assert.deepEqual(splitBubbles('a\n\nb\n\nc\n\nd\n\ne\n\nf'),['a','b','c','d','e\n\nf']);
  assert.equal(typingDelayMs('hello there',"instant"),0);
  assert.ok(typingDelayMs('hello there','natural')>=8000,'a short bubble still takes a moment to type');
  assert.ok(typingDelayMs('omg wait so u were scrolling instead of working lol','natural')<=20_000);
  assert.ok(typingDelayMs('omg wait so u were scrolling instead of working lol','natural')>=10_000,'10–20 s between bubbles (owner QA)');
  assert.equal(timeGapLabel(3600_000),undefined);assert.equal(timeGapLabel(3*24*3600_000),'3 days');
});

async function fixture(transport?:typeof fetch){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,structuredClone(catalog),owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:['whales'],timezone:'Asia/Bangkok',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,owner.id);
  const inbound=async(content:string)=>(await request('POST',`/api/conversations/${conv.id}/messages`,{content,eventId:randomUUID(),pipeline:'two_layer'})).json().message as Message;
  return {store,engine,request,conv,inbound,close:async()=>{await app.close();store.close();}};
}

test('writer context: approved catalog names only, today card, returning gap, no private fan fields or internal tags',async()=>{
  const f=await fixture();try{
    await f.request('PUT',`/api/creators/${owner.id}/today`,{text:'Editing photos from a beach trip this morning.'});
    f.engine.now=()=>1_000_000_000_000;await f.inbound('Hi Luna!');
    f.engine.now=()=>1_000_000_000_000+3*24*3600_000;const latest=await f.inbound('What sets do you have?');
    const conv=f.engine.conversation(f.conv.id),decision=f.engine.decision(conv.id),brain=replayBrain([latest]);
    const ctx=f.engine.context(conv,f.engine.creator(owner.id),decision,brain);
    assert.ok(ctx.system.includes('Beach collection'));assert.equal(ctx.system.includes('Draft set'),false,'unapproved items are never named');
    assert.ok(ctx.system.includes('Editing photos from a beach trip'));assert.ok(ctx.system.includes('back after 3 days'));
    assert.equal(ctx.system.includes('secret-tag'),false,'internal content tags never reach the writer');
    for(const field of ['ageStatus','verified_adult','Asia/Bangkok','whales','Turn 2;'])assert.equal(ctx.system.includes(field),false,field);
    assert.ok(ctx.messages.some(m=>m.content.startsWith('(3 days later) ')),'a time gap is noted inline in plain history');
  }finally{await f.close();}
});

test('repair never sends a stub or drops the answering bubble; a draft that only repeats itself gets one more try (live benchmark s12)',async()=>{
  const {repairDraft}=await import('../server/writer.ts');
  const base={ownRecent:[msg('ugh work sucks, im just chillin at home rn'),msg('u like the way i play cod?')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.equal(repairDraft('ugh work sucks, im just chillin at home rn\n\nu?',base),undefined,'the answering first bubble repeats: regenerate, never send "u?"');
  assert.equal(repairDraft('hey babe\n\nhaha',base),undefined,'dropping the greeting leaves a stub');
  assert.equal(repairDraft('hey babe\n\npizza for sure, what about u',base),'pizza for sure, what about u','a re-greeting is dropped when a real reply remains');
  // Two repeated drafts, then a fresh one: the fan still gets a reply.
  const drafts=[{bubbles:['so what are you doing later then?']},{bubbles:['so what are you doing later then?']},{bubbles:['pizza all the way lol','whats yours?']}];let writerCalls=0;
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(body.messages[1].content);return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'}))))}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}
    const draft=drafts[writerCalls++];if(writerCalls===3)assert.match(body.messages.at(-1).content,/react to the exact thing the fan just said/);
    return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(draft)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}) as typeof fetch;
  const f=await fixture(transport);try{
    const c=f.engine.conversation(f.conv.id);f.store.put('message','prior',{...msg('so what are you doing later then?'),conversationId:c.id,at:Date.now()-60_000},owner.id);
    await f.inbound('whats your fav food');
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(writerCalls,3);
    // The answering bubble always stays; the follow-up question stays only when the Director's plan asks one (flag 57).
    assert.match(saved.content,/^pizza all the way lol/);
  }finally{await f.close();}
});

test('live round 2: no leaning on "rn", no question stacks, location stays private unless shared',()=>{
  const base={ownRecent:[msg('just chillin at home rn'),msg('playing some cod rn lol')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.match(writerGuards('studying rn, kinda bored',base)!,/same slang/);
  assert.equal(writerGuards('studying, kinda bored lol',base),undefined);
  assert.equal(writerGuards('studying rn, kinda bored',{...base,ownRecent:[msg('just chillin at home')]}),undefined,'an occasional rn is fine');
  assert.match(writerGuards('wbu? u work? u like it?',{...base,ownRecent:[]})!,/too many questions/);
  const caption='to be honest with you… right now im kinda turned on… what do you think of me';
  assert.match(writerGuards('to be honest with u... right now im kinda turned on\n\nwat do u think of me',{...base,ownRecent:[],caption})!,/Copies the caption idea/);
  assert.equal(writerGuards('ok confession, u kinda got me flustered after what u said\n\ntell me what u think',{...base,ownRecent:[],caption}),undefined,'a rewrite in her words passes');
  assert.match(writerGuards('yeah its a whole mood, been playing their songs all week on guitar lol\n\nto be honest with you right now im kinda turned on what do you think of me',{...base,ownRecent:[],caption})!,/Copies the caption idea/,'a pasted caption is caught inside a longer reply');
  assert.match(writerGuards('ok here u go\n\n*sends the beach pics*',{...base,ownRecent:[],attached:true})!,/asterisks/);
  const brain=replayBrain([{id:'m',conversationId:'c',role:'fan',content:'where do you live',at:1,status:'received'}]);
  const sys=(config:any)=>writerSystem({creatorName:'Luna',config,decision:{stage:'tease',beat:'build',reasons:[],heatCeiling:2},brain,fanAddress:'babe',facts:[],profile:styleProfile(voice),examples:[],playbook:{},catalogPreview:[]});
  assert.match(sys(owner.config),/Keep her location private/);
  assert.match(sys({...owner.config,locationMode:'share',location:'Miami'}),/She may say she lives in Miami/);
});

test('a malformed first draft is regenerated once instead of leaving the fan without a reply (live benchmark s15)',async()=>{
  let writerCalls=0;
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(body.messages[1].content);return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'}))))}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}
    writerCalls++;if(writerCalls===2)assert.match(body.messages.at(-1).content,/not valid JSON/);
    const content=writerCalls===1?'{"bubbles":["ofc u are babe"':JSON.stringify({bubbles:['ofc u are babe','why else would i be texting u rn?']});
    return Response.json({choices:[{finish_reason:'stop',message:{content}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('am i special to you?');
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(writerCalls,2);
  }finally{await f.close();}
});

test('a rejected draft is regenerated once with the reason, then multi-bubble delivery keeps order',async()=>{
  const drafts=[{bubbles:['this one is free for you 🥰']},{bubbles:['hey casey 🥰','so what are you doing later then?']}];let writerCalls=0;
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);
    if(body.response_format.json_schema.name==='creator_brain'){const d=JSON.parse(body.messages[1].content);return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(replayBrain(d.history.filter((m:any)=>m.role==='fan').map((m:any)=>({id:m.id,conversationId:'c',role:'fan',content:m.text,at:1,status:'received'}))))}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}
    if(body.response_format.json_schema.name==='guard_check')return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify({violates:true})}}],usage:{prompt_tokens:10,completion_tokens:5,cost:0.00001}});
    const draft=drafts[writerCalls++];if(writerCalls===2)assert.ok(body.messages.at(-1).content.includes('rejected'));
    return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify(draft)}}],usage:{prompt_tokens:10,completion_tokens:10,cost:0.0001}});}) as typeof fetch;
  const f=await fixture(transport);try{
    await f.inbound('Hello Luna.');
    await f.request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture']}});
    const job=f.engine.queue(f.conv.id,'model');await f.engine.generate(job);const saved=f.store.get<Job>('job',job.id)!;
    assert.equal(saved.status,'ready',saved.error??'');assert.equal(writerCalls,2);assert.equal(saved.calls?.filter(c=>c.role==='replier').length,2);
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='writer_draft_rejected'));
    f.engine.approve(job.id);await f.engine.tick();
    const ai=f.engine.messages(f.conv.id).filter(m=>m.role==='ai');
    assert.deepEqual(ai.map(m=>m.content),['hey casey 🥰','so what are you doing later then?']);
    assert.equal(f.engine.conversation(f.conv.id).state.aiMessages,1,'one reply, two bubbles');
  }finally{await f.close();}
});

test('consecutive replay turns in one stage are not rejected as repeats (side-session F2)',async()=>{
  const f=await fixture();try{
    for(const text of ['I fixed my bike today.','My shift just ended.','I like science fiction.','I went hiking.','I cooked dinner.','I am watching a film.']){
      await f.inbound(text);const job=f.engine.queue(f.conv.id,'replay',undefined,undefined,'two_layer');await f.engine.generate(job);
      const saved=f.store.get<Job>('job',job.id)!;assert.equal(saved.status,'ready',saved.error??'');f.engine.approve(job.id);await f.engine.tick();
    }
  }finally{await f.close();}
});

test('benchmark lessons: no send claim without an attachment; local time and tease strength come from settings',async()=>{
  const {localTimeLabel,teaseIntensity,writerSystem}=await import('../server/writer.ts');
  const base={ownRecent:[] as Message[],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.match(writerGuards('ok sending it right here babe',base)!,/not attached/);
  assert.match(writerGuards('just sent u something',base)!,/not attached/);
  assert.equal(writerGuards('ok sending it right here babe',{...base,attached:true}),undefined);
  assert.equal(writerGuards('i love sending voice notes lol',base),undefined);
  // Saturday 2026-10-10 18:50 UTC is 14:50 in Miami (UTC-4).
  assert.equal(localTimeLabel(Date.UTC(2026,9,10,18,50),-4),'Saturday afternoon (2:50 pm)');
  assert.notEqual(teaseIntensity(1),teaseIntensity(1.5));
  const brain=replayBrain([msg('can i see more','fan')]);
  const upcoming={stepName:'PPV 1 - Initial Tease',media:[{id:'bed',name:'Morning in bed',description:'Lying in bed under a white sheet, morning light.',type:'photo'}]};
  const build=writerSystem({creatorName:'Luna',config:{...owner.config,aggroMult:1.5},decision:{stage:'tease',beat:'build',reasons:[],heatCeiling:2,upcoming},brain,fanAddress:'Sam',facts:[],profile:styleProfile(voice),examples:[],playbook:{},catalogPreview:[],localTime:'Saturday afternoon (2:50 pm)'});
  assert.match(build,/Where this is heading.*Initial Tease.*white sheet/);
  assert.match(build,/Her local time now: Saturday afternoon/);
  const tease=writerSystem({creatorName:'Luna',config:{...owner.config,aggroMult:1.5},decision:{stage:'awaiting_unlock',beat:'tease_unlock',reasons:[],heatCeiling:2,upcoming},brain,fanAddress:'Sam',facts:[],profile:styleProfile(voice),examples:[],playbook:{},catalogPreview:[]});
  assert.match(tease,/Never invented urgency, scarcity/);assert.match(tease,/playful pouting when they ignore it is in character/i);assert.doesNotMatch(tease,/FOMO|missing out on/,'no fear-of-missing-out pressure');assert.doesNotMatch(tease,/Where this is heading/,'no build-up toward a new item while one is locked');
  assert.match(tease,/Do not name a time of day/,'no timezone setting: no time-of-day claims');assert.match(tease,/never just "idk"/);
});

test('live-run lessons: no greeting mid-chat, no reused bubble, no copied example line; her lines are picked by heat',async()=>{
  const {voiceFor}=await import('../server/writer.ts');
  const base={ownRecent:[msg('hey there, how was your day'),msg('youre pretty forward rn lol')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.match(writerGuards('hey casey\n\nhow was work',base)!,/Greets again/);
  assert.equal(writerGuards('hey casey\n\nhow was work',{...base,ownRecent:[]}),undefined,'the very first reply may greet');
  assert.match(writerGuards('omg stop\n\nyoure pretty forward rn lol',base)!,/Repeats one of her recent lines/);
  assert.match(writerGuards('lol\n\nmy nights are pretty chill honestly, usually just studying or gaming',{...base,voice:['my nights are pretty chill honestly, usually just studying or gaming']})!,/Copies one of her example lines/);
  const lines=['my nights are pretty chill honestly','what about you rn','mmm tease me babe','you are so sexy lol'];
  assert.deepEqual(voiceFor(lines,0).slice(0,2),['my nights are pretty chill honestly','what about you rn']);
  assert.deepEqual(voiceFor(lines,2).slice(0,2),['mmm tease me babe','you are so sexy lol']);
});

test('copy check ignores apostrophes: "that\'s cute tho" is the same line as "thats cute tho"',()=>{
  const base={ownRecent:[msg('hey')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice),voice:['thats cute tho, older guys are fun']};
  assert.match(writerGuards("that's cute tho, older guys are fun",base)!,/Copies one of her example lines/);
});

test('a refusal of free content is allowed; offering or promising it is not',async()=>{
  const {validateReply}=await import('../server/rules.ts');
  const base={ownRecent:[msg('hey')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.equal(writerGuards('lmao nice try babe, nothing free over here',base),undefined);
  assert.equal(validateReply('nope, nothing for free babe',[]),undefined);
  assert.match(writerGuards('this one is free for you',base)!,/free/);
  assert.match(validateReply('i can send it for free',[])!,/free/);
});

test('the wrong-item check reads only bubbles that talk about content',()=>{
  const words=itemWords([{id:'film-set',name:'Film camera portraits'},{id:'beach-set',name:'Beach day set'}]);
  assert.equal(wrongItem('omg i love that film\nwe should watch it',['beach-set'],words),undefined,'"film" in small talk is not the Film portraits set');
  assert.equal(wrongItem('took some film portraits just for u',['beach-set'],words),'film');
  assert.equal(wrongItem('took some beach pics just for u',['beach-set'],words),undefined);
});

test('realism rules: no question twice in a row, varied openers, rested topics, length mirrors him, she leads now and then',async()=>{
  const {softRules,softProblem,softRepair,openerOf,topicsIn}=await import('../server/writer.ts');
  const her=(content:string,jobId:string)=>({id:jobId+content.length,conversationId:'c',role:'ai',content,at:1,status:'local_accepted',jobId}) as Message;
  const fan=(content:string)=>({id:'f'+content.length,conversationId:'c',role:'fan',content,at:1,status:'received'}) as Message;
  const chat=[fan('hey'),her('aww hiii',"j1"),her('how was ur day?','j1'),fan('long day at work'),her('hehe poor u','j2'),her('i was studying all day lol','j2'),fan('lol')];
  const rules=softRules(chat,{stage:'tease',beat:'build',reasons:[],heatCeiling:2});
  assert.deepEqual([openerOf('awwww thats cute'),openerOf('hahaha stop'),openerOf('just got home')],['aww','haha',undefined]);
  assert.equal(rules.noQuestion,false,'her last reply did not ask');
  assert.deepEqual(rules.recentOpeners.sort(),['aww','hehe']);
  assert.ok(rules.recentTopics.includes('studying'));
  // He sent one word: the Director changes the subject the way a real girl does (no length mirroring, no forced lead).
  assert.equal(rules.talk?.move,'new_topic');assert.equal(rules.maxBubbles,5);assert.match(rules.talk!.line,/change the subject/);
  assert.equal(softProblem('hehe ur cute',rules),'Opens the same way as a recent reply');
  assert.equal(softRepair('hehe ur cute\n\nwhat r u up to',rules),'ur cute\n\nwhat r u up to');
  const asked=softRules([...chat.slice(0,-1),her('what do u do for work?','j3'),fan('i fix cars')],{stage:'tease',beat:'build',reasons:[],heatCeiling:2});
  // Her last reply asked: no new question unless the Director's plan asks one (flag 57, 2026-10-12: the plan owns asking).
  assert.equal(asked.noQuestion,!asked.talk?.ask);
  if(!asked.talk?.ask){
    assert.equal(softProblem('omg thats so cool\n\nlike what kind?',asked),'Asks a question again');
    assert.equal(softRepair('thats so cool, ive never been good with cars\n\nlike what kind?',asked),'thats so cool, ive never been good with cars');
  }
  const drop=softRules(chat,{stage:'offer',beat:'drop',reasons:[],heatCeiling:2,offer:{price:12,media:[]}});
  assert.equal(drop.maxBubbles,3);assert.equal(drop.talk?.move,undefined,'a drop keeps its own instruction');assert.match(drop.talk?.line??'',/How she sells/);
  assert.deepEqual(topicsIn(['playing valorant all night','made pasta']),['gaming','food']);
});

test('emoji follow her habit: none if she never uses them, one per reply if she rarely does',()=>{
  const none=styleProfile(['just got home','long day lol','ur funny','ok wait','im so tired']);
  assert.equal(applyStyle('haha stop 😭\n\nur so cute 🥰💕',none),'haha stop\n\nur so cute');
  const some=styleProfile(['just got home 🥰','long day lol','ur funny','ok wait','im so tired','brb shower']);
  assert.equal(applyStyle('haha stop 😭\n\nur so cute 🥰💕',some),'haha stop 😭\n\nur so cute');
});

test('no nagging: the locked item comes up only on the messages the dial picks, never twice in a row, and when he brings it up',async()=>{
  const {softRules,softProblem,softRepair}=await import('../server/writer.ts');
  const her=(content:string,jobId:string)=>({id:jobId+content.length,conversationId:'c',role:'ai',content,at:1,status:'local_accepted',jobId}) as Message;
  const fan=(content:string)=>({id:'f'+content.length,conversationId:'c',role:'fan',content,at:1,status:'received'}) as Message;
  const locked=(push:boolean)=>({stage:'awaiting_unlock',beat:'tease_unlock' as const,reasons:[],heatCeiling:2,push});
  const chat=[fan('ur so hot'),her('made something just for u','j1'),fan('haha')];
  assert.equal(softRules(chat,locked(false)).noNag,true,'the dial did not pick this message');
  assert.equal(softProblem('lol ur cute\n\ndid u open those pics yet',softRules(chat,locked(false))),'Nags about the locked item');
  assert.equal(softRepair('lol ur cute when ur shy\n\nit’s still waiting for u btw',softRules(chat,locked(false))).includes('waiting'),false);
  assert.equal(softRules(chat,locked(true)).noNag,false,'a picked message may nudge');
  const nagged=[...chat.slice(0,-1),her('open it already babe','j1'),fan('haha')];
  assert.equal(softRules(nagged,locked(true)).noNag,true,'never two nudges in a row');
  assert.equal(softRules([...chat.slice(0,-1),fan('did u send the pics?')],locked(false)).noNag,false,'he asked about it');
});

test('realism round 3: indirect nags, catalog wording and invented people are caught and trimmed',async()=>{
  const {softRules,softProblem,softRepair}=await import('../server/writer.ts');
  const her=(content:string,jobId:string)=>({id:jobId+content.length,conversationId:'c',role:'ai',content,at:1,status:'local_accepted',jobId}) as Message;
  const fan=(content:string)=>({id:'f'+content.length,conversationId:'c',role:'fan',content,at:1,status:'received'}) as Message;
  const locked={stage:'awaiting_unlock',beat:'tease_unlock' as const,reasons:[],heatCeiling:2,push:true};
  const chat=[fan('ur so hot'),her('made something just for u','j1'),fan('you look so sexy in your pics')];
  const nag=softRules([...chat.slice(0,-1),her('you should open it','j2'),fan('you look so sexy in your pics')],locked);
  assert.equal(nag.noNag,true,'a compliment about her pics is not him asking about the locked one; she nudged last time');
  assert.equal(softProblem('lol ur cute\n\nyouve got the key right in front of u',nag),'Nags about the locked item');
  const catalog={...softRules(chat,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},{catalog:['Film camera portraits','Grainy film portraits at golden hour.']})};
  assert.equal(softProblem('i have some grainy film portraits too',catalog),'Lists her sets in catalog words');
  assert.equal(softProblem('i love old film cameras tbh',catalog),undefined,'ordinary words are fine');
  const people=softRules(chat,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},{persona:'nursing student, lives with her cat'});
  assert.equal(softProblem('my roommate stole my cereal lol',people),'Invents people in her life');
  assert.equal(softRepair('omg same, saturdays are the worst\n\nmy roommate stole my cereal lol',people),'omg same, saturdays are the worst');
  assert.equal(softProblem('my roommate stole my cereal lol',{...softRules(chat,{stage:'tease',beat:'build',reasons:[],heatCeiling:2},{persona:'shares a flat with her roommate Kayla'})}),undefined,'a roommate in her persona is fine');
});

test('a greeting back is fine when he greets or comes back after a gap; stage directions are stripped',()=>{
  const base={ownRecent:[msg('haha same'),msg('ur funny')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.equal(writerGuards('hey you, missed u',base),'Greets again in the middle of a conversation');
  // A greeting he never sent, inside a second thought (owner flag 2026-10-12).
  assert.equal(writerGuards('mmm good morning to u too\nand u sound like u need it',base),'Greets again in the middle of a conversation');
  assert.notEqual(writerGuards('this morning was crazy tho',base),'Greets again in the middle of a conversation','a word, not a greeting');
  assert.equal(writerGuards('hey you, missed u',{...base,greetingOk:true}),undefined);
  assert.equal(applyStyle('just looking at some sunny pics (sent my beach pics)',styleProfile([])),'just looking at some sunny pics');
});

test('meet-ups: with her play-along rule, meet-up words in her reply are fine; agreeing never is',()=>{
  const base={ownRecent:[msg('haha same')],creatorRecent:[] as string[],ceiling:3,profile:styleProfile(voice)};
  assert.equal(writerGuards('lol u gotta earn my trust before we meet up babe',{...base,meetupOk:true}),undefined);
  assert.equal(writerGuards('lol u gotta earn my trust before we meet up babe',base),'Draft touches a hard limit','with a person handling meet-ups, she does not talk about it');
  assert.equal(writerGuards('ok fine its a date, see u there',{...base,meetupOk:true}),'Agrees to meet him');
});

test('a bubble that narrates him ("he said he loves…", "says she makes him curious") is a bot tell: dropped, the rest goes out',async()=>{
  const {NARRATES,repairDraft}=await import('../server/writer.ts');
  for(const t of ['says she makes him very curious','he said he loves the way you tease him','He says hes tired'])assert.ok(NARRATES.test(t),t);
  for(const t of ['she said yes?? my mom lol','he is so cute','u said that earlier lol'])assert.ok(!NARRATES.test(t)||t.startsWith('she said yes'),t);
  const {styleProfile:sp}=await import('../server/writer.ts');
  const fixed=repairDraft('says she makes him very curious\n\ngood curious i hope 😏',{ownRecent:[],creatorRecent:[],ceiling:3,profile:sp([])});
  assert.equal(fixed,'good curious i hope 😏');
});

test('a drop says what she is sending: a described item with none of its details in the caption is sent back (full-PPV run)',async()=>{
  const {missingItem,itemWords}=await import('../server/writer.ts');
  const words=itemWords([{id:'legs',name:'Stretch clip'},{id:'beach',name:'Beach clip'},{id:'raw',name:'IMG_4821.MOV'}]);
  assert.equal(missingItem('random but would u rather the beach or the mountains',['legs'],words),true);
  assert.equal(missingItem('just stretched out a bit for u... tight black leggings',['legs'],words),false);
  assert.equal(missingItem('here u go babe',['raw'],words),false,'an undescribed item has nothing to check');
});
