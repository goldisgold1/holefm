// V3 policy scenarios: one test per settings-alignment rule in HOLEAI_ARCHITECTURE_V3.md §4.
// Offline only: replay fixture evaluator, in-memory SQLite, fictional non-explicit text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {decide,eligibleCatalogPreview} from '../server/rules.ts';
import {styleProfile,writerSystem} from '../server/writer.ts';
import {replayBrain} from '../server/brain.ts';
import {nudgeTurns,SESSION_GAP_MS,normalizeState,onDelivered,onFanMessage,onPurchase,onSignal,scriptCursor} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type BrainOutput,type Conversation,type Creator,type Job,type Media,type Message,type Script} from '../shared/types.ts';

const owner:Creator={id:'v3-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:3}}};
const catalog:Media[]=[
  {id:'soft',name:'Garden portraits',type:'photo',tags:['garden'],approved:true,heat:1,description:'Daylight portraits outdoors.'},
  {id:'warm',name:'Evening set',type:'photo',tags:['evening'],approved:true,heat:2,description:'A styled evening shoot.'},
  {id:'hot',name:'Late night set',type:'photo',tags:['night'],approved:true,heat:3,description:'The boldest set.'}
];
const rules={timeWindow:{enabled:false,presets:[] as string[]},customDelays:{enabled:false,seconds:0},fanLists:[] as string[]};
const fan=()=>({name:'Casey',nickname:'',lists:[] as string[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true});
const msg=(content:string,id='m'):Message=>({id,conversationId:'c',role:'fan',content,at:1,status:'received'});
const brain=(content:string):BrainOutput=>replayBrain([msg(content)]);
const conv=(state:Partial<Conversation['state']>={},extra:Partial<Conversation>={}):Conversation=>({id:'c',creatorId:owner.id,fan:fan(),state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1,...extra});
const signal=(c:Conversation,text:string,now=1)=>{const out=brain(text);c.state.turns++;onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now});c.state.brain=out;c.state.brainMessageId='m';return out;};

async function fixture(opts:{creator?:Creator;scripts?:Script[];catalog?:Media[]}={}){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const creator=structuredClone(opts.creator??owner);
  store.put('creator',creator.id,creator,creator.id);store.put('scripts',creator.id,structuredClone(opts.scripts??[]),creator.id);store.put('catalog',creator.id,structuredClone(opts.catalog??catalog),creator.id);
  const c:Conversation={id:randomUUID(),creatorId:creator.id,fan:fan(),state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',c.id,c,creator.id);
  const inbound=async(content:string,extra:any={pipeline:'two_layer'})=>(await request('POST',`/api/conversations/${c.id}/messages`,{content,eventId:randomUUID(),...extra})).json();
  const turn=async(content:string)=>{await inbound(content);const job=engine.queue(c.id,'replay',undefined,undefined,'two_layer');await engine.generate(job);return store.get<Job>('job',job.id)!;};
  const send=async(job:Job)=>{engine.approve(job.id);await engine.tick();return engine.messages(c.id).find(m=>m.jobId===job.id)!;};
  const buy=(messageId:string)=>request('POST',`/api/conversations/${c.id}/purchase`,{messageId});
  return {store,engine,request,conv:c,inbound,turn,send,buy,close:async()=>{await app.close();store.close();}};
}

test('heat ceiling: the bot leads at most one level above what the fan showed; media heat never exceeds it',()=>{
  const c=conv({turns:2,heatedSinceResolve:2});signal(c,'You look so cute today 😘');
  assert.equal(c.state.sessionHeat,1);
  const d=decide(owner,c,[],catalog,Date.now(),undefined,'You look so cute today 😘');
  assert.equal(d.heatCeiling,2);
  assert.equal(d.offer?.price,12,'proactive first PPV at the floor');
  assert.notEqual(d.offer?.media[0].id,'hot','heat-3 media is above the ceiling');
  assert.equal(d.offer?.media[0].id,'soft','heat climbs with the price: the first of five ladder steps gets her mildest item');
  // The top steps get her hottest items, within the ceiling (live audit 2026-10-11: a $60 step got a milder item).
  const top=conv({turns:9,firstOfferSent:true,ladderIndex:3,sessionHeat:2,heatedSinceResolve:2,seenMediaIds:['soft'],offers:[{id:'o1',messageId:'m1',source:'ladder',ladderIndex:0,mediaIds:['soft'],price:12,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0}]});
  signal(top,'ur so hot babe 😍');
  const late=decide(owner,top,[],catalog,Date.now(),undefined,'ur so hot babe 😍');
  assert.equal(late.heatCeiling,3);assert.equal(late.offer?.media[0].id,'hot','step 4 of 5: the hottest item');
});

test('next PPV needs Turns-to-raise-the-price heated turns after the unlock; interest alone never counts',()=>{
  const c=conv({turns:3,firstOfferSent:true,ladderIndex:1,sessionHeat:2});
  signal(c,'How much is the evening set?');
  assert.equal(decide(owner,c,[],catalog,Date.now()).offer,undefined,'a neutral catalog question is not a heated turn');
  signal(c,'You are so gorgeous');
  assert.equal(decide(owner,c,[],catalog,Date.now()).offer,undefined,'one heated turn of two');
  signal(c,'Thinking about you, cutie 😏');
  const d=decide(owner,c,[],catalog,Date.now(),undefined,'Thinking about you, cutie 😏');
  assert.equal(d.offer?.price,18,'second ladder step after two heated turns');assert.equal(d.beat,'drop');
});

test('a locked offer blocks new drops; after Turns-to-raise-the-price heated turns it goes unpurchased and selling waits for the next session',()=>{
  const c=conv({turns:2,heatedSinceResolve:2});signal(c,'You are cute.');
  const first=decide(owner,c,[],catalog,Date.now());assert.equal(first.offer?.price,12);
  onDelivered(c.state,first,'offer-1',10,[]);
  assert.equal(c.state.pendingOfferId,'offer-1');
  signal(c,'You are so cute');
  let d=decide(owner,c,[],catalog,Date.now());assert.equal(d.stage,'awaiting_unlock');assert.equal(d.beat,'tease_unlock');assert.equal(d.offer,undefined);
  signal(c,'Miss you already 😘');
  assert.equal(c.state.pendingOfferId,undefined);assert.equal(c.state.offers!.find(o=>o.messageId==='offer-1')?.status,'unpurchased');
  assert.equal(c.state.ladderIndex,0,'the ladder only climbs on unlock');
  d=decide(owner,c,[],catalog,Date.now());assert.equal(d.offer,undefined,'no more drops this session');
  // Next session: a fan message after the session gap. Same ladder step; the unpurchased media may be offered again.
  const next=c.state.turns,now=SESSION_GAP_MS*2;
  c.state.lastFanAt=now-SESSION_GAP_MS-1;
  onFanMessage(c.state,now);
  assert.notEqual(c.state.sessionId,'s1');assert.equal(c.state.turns,next+1);
  signal(c,'Hey cutie, missed you',now);signal(c,'Thinking of you 😘',now);
  d=decide(owner,c,[],catalog,Date.now());
  assert.equal(d.offer?.price,12,'same step re-offered next session');assert.equal(d.offer?.ladderIndex,0);
});

test('an explicit decline releases the locked offer and stops proactive selling for the session; a neutral reply clears Quiet',()=>{
  const c=conv({turns:2,heatedSinceResolve:2});signal(c,'You are cute.');
  const first=decide(owner,c,[],catalog,Date.now());onDelivered(c.state,first,'offer-1',10,[]);
  signal(c,'No thanks, not today.');
  assert.equal(c.state.offers![0].status,'declined');assert.equal(c.state.pendingOfferId,undefined);
  assert.equal(decide(owner,c,[],catalog,Date.now()).stage,'backoff');
  signal(c,'Anyway, how was your weekend?');
  assert.equal(c.state.cold,0,'neutral clears the quiet streak');
  const d=decide(owner,c,[],catalog,Date.now());assert.equal(d.offer,undefined,'still no proactive drop this session');
});

test('a late unlock of an unpurchased offer counts once and climbs the ladder',async()=>{
  const f=await fixture();try{
    for(const t of ['Hi cutie!','I like hiking, ur cute'])await f.send(await f.turn(t));
    const offer=await f.turn('You are so hot');assert.equal(offer.decision.offer?.price,12,offer.decision.reasons.join(' | '));
    const sent=await f.send(offer);
    // It stays open for the aggressiveness window (1.00 = 3 heated messages), longer than Heated turns (2).
    await f.turn('Miss you 😘');await f.turn('Thinking about you, cutie');
    assert.equal(f.engine.conversation(f.conv.id).state.offers?.[0].status,'sent');
    await f.turn('Ur gorgeous babe');
    assert.equal(f.engine.conversation(f.conv.id).state.offers?.[0].status,'unpurchased');
    await f.buy(sent.id);await f.buy(sent.id);
    const s=f.engine.conversation(f.conv.id).state;
    assert.equal(s.purchases,1);assert.equal(s.ladderIndex,1);assert.equal(s.offers?.[0].status,'unlocked');
  }finally{await f.close();}
});

test('script cursors follow template ids: inserting or deleting templates never re-sends or skips (OPUS-010)',()=>{
  const welcome={id:'welcome',name:'Welcome',aiMode:false,message:'Welcome in, {name}.',price:0,media:[],followUps:[],creatorTags:[]};
  const paid={id:'paid',name:'Set',aiMode:false,message:'For you.',price:12,media:[catalog[0]],followUps:[],creatorTags:[]};
  const s:Script={id:'seq',accountId:owner.id,name:'Sequence',description:'',active:true,aiMode:true,manualMode:true,templates:[welcome,paid],rules};
  const c=conv({turns:1});
  const d=decide(owner,c,[s],catalog,Date.now());assert.equal(d.template?.id,'welcome');
  onDelivered(c.state,d,'w1',10,[s]);
  const inserted={...s,templates:[{...welcome,id:'intro',message:'Glad you are here.'},welcome,paid]};
  assert.equal(scriptCursor(inserted,c.state.progress.seq).template?.id,'paid','the new top template is not re-run for a fan already past it');
  const deleted={...s,templates:[paid]};
  assert.equal(scriptCursor(deleted,c.state.progress.seq).template?.id,'paid');
});

test('legacy index-only progress and a pending offer from an old row still resolve and unlock correctly',()=>{
  const paid={id:'paid',name:'Set',aiMode:false,message:'For you.',price:12,media:[catalog[0]],followUps:[],creatorTags:[]};
  const next={id:'next',name:'Next',aiMode:true,message:'',price:0,media:[],followUps:[],creatorTags:[]};
  const s:Script={id:'seq',accountId:owner.id,name:'Sequence',description:'',active:true,aiMode:true,manualMode:true,templates:[{...paid,id:'opener',price:0},paid,next],rules};
  const state={...INITIAL_STATE(),pendingOfferId:'old-msg',progress:{seq:{index:1,lastSentAt:5,pendingPaid:true}}};
  const message:Message={id:'old-msg',conversationId:'c',role:'ai',content:'For you.',at:5,status:'local_accepted',offer:{price:12,media:[catalog[0]],scriptId:'seq',templateId:'paid',stepIndex:1}};
  normalizeState(state,id=>id==='old-msg'?message:undefined);
  assert.equal(state.offers?.length,1);assert.equal(scriptCursor(s,state.progress.seq).template?.id,'paid');assert.equal(scriptCursor(s,state.progress.seq).pending,true);
  onPurchase(state,message,10,[s]);
  assert.equal(scriptCursor(s,state.progress.seq).template?.id,'next');assert.equal(state.progress.seq.index,2);assert.equal(state.pendingOfferId,undefined);
});

test('content tags guide which vault item a template uses when its own attachment was already sent',()=>{
  const tagged:Script={id:'tagged',accountId:owner.id,name:'Tagged',description:'',active:true,aiMode:true,manualMode:false,templates:[{id:'t1',name:'Evening step',aiMode:true,message:'',price:12,media:[catalog[0]],followUps:[],creatorTags:['evening']}],rules};
  const c=conv({turns:2,seenMediaIds:['soft']});signal(c,'You look so sexy tonight.');
  const d=decide(owner,c,[tagged],catalog,Date.now());
  assert.equal(d.template?.id,'t1');assert.equal(d.offer?.media[0].id,'warm');
});

test('a chatter can send a manual fixed script under takeover without any model call; safety gates still apply',async()=>{
  const manual:Script={id:'manual',accountId:owner.id,name:'Manual set',description:'',active:true,aiMode:false,manualMode:true,templates:[{id:'m1',name:'Hand send',aiMode:false,message:'Here you go, {name}.',price:0,media:[],followUps:[],creatorTags:[]}],rules};
  const f=await fixture({scripts:[manual]});try{
    await f.inbound('Hello.');await f.request('PATCH',`/api/conversations/${f.conv.id}`,{takeover:true});
    const job=f.engine.queue(f.conv.id,'model','manual',undefined,'two_layer');
    assert.equal(job.pipeline,'legacy');assert.equal(job.source,'fixed');
    await f.engine.generate(job);assert.equal(f.store.get<Job>('job',job.id)?.content,'Here you go, Casey.');
    await f.request('PATCH',`/api/conversations/${f.conv.id}`,{paused:true});
    assert.throws(()=>f.engine.queue(f.conv.id,'replay','manual'),/Paused/);
  }finally{await f.close();}
});

test('free page: the VIP page only when he asks for it (never just because he bought, owner QA 2026-10-12), once per session',()=>{
  const cfg={...owner,config:{...owner.config,pageRole:'free' as const,vipPage:{handle:'@vip-page',subPriceUsd:20}}};
  const c=conv({turns:5,firstOfferSent:true,lastUnlockSession:'s1',sessionHeat:0});
  signal(c,'That was lovely, thank you.');
  assert.equal(decide(cfg,c,[],catalog,Date.now()).vipMention,undefined,'not right after his unlock');
  signal(c,'Do you have exclusive content?');
  const d=decide(cfg,c,[],catalog,Date.now(),undefined,'Do you have exclusive content?');
  assert.equal(d.vipMention,'@vip-page');assert.equal(d.offer,undefined);
  onDelivered(c.state,d,'vip-msg',10,[]);
  signal(c,'Tell me more.');
  assert.equal(decide(cfg,c,[],catalog,Date.now()).vipMention,undefined,'only once per session');
});

test('AI mode: New-sub only with chatters off gives existing subscribers no AI and no fake handoff; prep counts her messages',()=>{
  const newSubs={...owner,config:{...owner.config,chatStyle:'new_subs' as const,humanChatters:false}};
  const existing=conv({turns:1},{fan:{...fan(),newSubscriber:false}});
  const d=decide(newSubs,existing,[],catalog,Date.now());assert.equal(d.blocked,'Outside AI mode');assert.equal(d.handoff,undefined);
  const withTeam={...newSubs,config:{...newSubs.config,humanChatters:true}};
  assert.equal(decide(withTeam,existing,[],catalog,Date.now()).handoff,'Existing subscriber');
  const prep={...owner,config:{...owner.config,chatStyle:'relationship_prep' as const,humanChatters:true,relationshipPrepTurns:2}};
  const c=conv({turns:9,aiMessages:1});assert.equal(decide(prep,c,[],catalog,Date.now()).handoff,undefined,'nine fan turns but only one AI message');
  c.state.aiMessages=2;assert.equal(decide(prep,c,[],catalog,Date.now()).handoff,'Relationship-prep handoff');
});

test('hard limits hand off; vulnerability stops selling without a handoff',()=>{
  const c=conv({turns:5});signal(c,'I know where you live');
  assert.equal(decide(owner,c,[],catalog,Date.now(),undefined,'I know where you live').handoff,'Safety review');
  const m=conv({turns:5});signal(m,'Can we meet up in person tonight?');
  assert.equal(decide(owner,m,[],catalog,Date.now(),undefined,'Can we meet up in person tonight?').meetupAsk,true,'a meet-up ask: she plays along (owner rule)');
  const v=conv({turns:5});signal(v,'I want it but I cannot afford anything right now.');
  const d=decide(owner,v,[],catalog,Date.now());assert.equal(d.offer,undefined);assert.equal(d.handoff,undefined);
});

test('non-nude mode filters nude media only; chat heat is governed by persona and the fan, not by the media setting',()=>{
  const nonNude={...owner,config:{...owner.config,nudity:'non_nude' as const,restrictions:{nude:true}}};
  const media=[{...catalog[1],tags:['nude'],id:'nude-tagged'},catalog[0]];
  const c=conv({turns:2});signal(c,'You look so sexy tonight.');
  const d=decide(nonNude,c,[],media,Date.now());
  assert.equal(d.offer?.media[0].id,'soft');assert.equal(d.heatCeiling,3);
});

test('follow-ups stop once Cold-turns-before-backing-off messages go unanswered (turns of silence)',async()=>{
  const welcome:Script={id:'w',accountId:owner.id,name:'Welcome',description:'',active:true,aiMode:true,manualMode:true,templates:[{id:'welcome',name:'Welcome',aiMode:false,message:'Welcome in, {name}.',price:0,media:[],followUps:['Still there?','Hello again?','Last one?','Really last?'],creatorTags:[]},
    // A text welcome goes out at hello; a free step with a pic is her freebie and waits for his opening moment (owner 2026-10-11).
    {id:'set',name:'Set',aiMode:true,message:'',price:12,media:[catalog[0]],followUps:[],creatorTags:[]}],rules};
  const f=await fixture({scripts:[welcome],creator:{...owner,config:{...owner.config,nudgeEnabled:true,followupDelaySeconds:60}}});try{
    const job=await f.turn('Hi!');await f.send(job);
    for(let i=0;i<5;i++){
      f.store.put('meta','clockOffset',(f.store.get<number>('meta','clockOffset')??0)+61000);await f.engine.tick();
      const due=f.store.all<Job>('job').find(j=>j.kind==='followup'&&j.status==='ready');if(due){f.engine.approve(due.id);await f.engine.tick();}
    }
    const sentFollowups=f.engine.messages(f.conv.id).filter(m=>m.role==='ai').length-1;
    assert.equal(sentFollowups,2,'welcome + 2 follow-ups = 3 unanswered messages = coldThreshold');
    assert.equal(f.engine.conversation(f.conv.id).state.unanswered,3);
  }finally{await f.close();}
});

test('an operator engagement label stays authoritative over the Brain reading (OPUS-028)',()=>{
  const c=conv({turns:1,lastEngagement:'cold',cold:1});
  onSignal(c.state,brain('You are so cute'),{hotTurns:2,applyEngagement:false,now:1});
  assert.equal(c.state.lastEngagement,'cold');assert.equal(c.state.cold,1);assert.equal(c.state.sessionHeat,1,'heat is still read');
});

test('a script waiting on its custom delay keeps its own media: the ladder never sells it out of order (side-session F1)',()=>{
  const media=[{id:'v1',name:'Welcome photo',type:'photo',approved:true},{id:'v2',name:'Tease one',type:'photo',approved:true},{id:'v3',name:'Tease two',type:'photo',approved:true},{id:'other',name:'Garden portraits',type:'photo',approved:true}];
  const script:Script={id:'nsl',accountId:owner.id,name:'New subscriber ladder',description:'',active:true,aiMode:true,manualMode:true,templates:[
    {id:'welcome',name:'Welcome',aiMode:true,message:'',price:0,media:[media[0]],followUps:[],creatorTags:[]},
    {id:'tease',name:'Initial tease',aiMode:true,message:'',price:12,media:[media[1],media[2]],followUps:[],creatorTags:[]}],
    rules:{...rules,customDelays:{enabled:true,seconds:900}}};
  const now=Date.now();
  const c=conv({turns:2,heatedSinceResolve:2,seenMediaIds:['v1'],progress:{nsl:{index:1,lastSentAt:now-5*60_000,pendingPaid:false,done:['welcome'],templateId:'welcome'}}});signal(c,'You are cute.');signal(c,'haha ok i had a long day at work');
  const early=decide(owner,c,[script],media,now);
  assert.ok(early.reasons.some(r=>r.includes('custom delay not elapsed')));
  assert.ok(!early.offer?.media.some(m=>['v2','v3'].includes(m.id)),'the script media is not sold by the ladder');
  signal(c,'You are so cute');
  const later=decide(owner,c,[script],media,now+11*60_000);
  assert.equal(later.template?.id,'tease');assert.equal(later.offer?.price,12);assert.equal(later.offer?.scriptId,'nsl');
});

test('money talk is an objection (owner rule): no drop on that message, then the funnel goes on; being drunk stops selling for the session',()=>{
  const m=conv({turns:3,sessionId:'s0'});
  signal(m,'Trying to get all my debt paid off so I can spoil you');
  let d=decide(owner,m,[],catalog,Date.now(),undefined,'Trying to get all my debt paid off so I can spoil you');
  assert.equal(d.offer,undefined);assert.equal(d.beat,'objection');
  signal(m,'You are so cute babe 😘');
  assert.notEqual(decide(owner,m,[],catalog,Date.now(),undefined,'You are so cute babe 😘').beat,'support','selling is not paused');
  const c=conv({turns:3,sessionId:'s1'});
  signal(c,'I am drunk tonight');
  d=decide(owner,c,[],catalog,Date.now(),undefined,'I am drunk tonight');
  assert.equal(d.offer,undefined);assert.equal(d.beat,'support');
  signal(c,'You are so cute babe 😘');
  d=decide(owner,c,[],catalog,Date.now(),undefined,'You are so cute babe 😘');
  assert.equal(d.offer,undefined,'still the same session');assert.equal(d.beat,'support');
  c.state.sessionId='s2';
  signal(c,'You are so cute babe 😘');
  assert.ok(decide(owner,c,[],catalog,Date.now(),undefined,'You are so cute babe 😘').offer,'a new session may sell again');
});

test('everyday phrases are not read as heat, so her normal lines pass the draft heat check',()=>{
  for(const line of ['ugh just laying in bed scrolling lol','its so hot today','my nights are pretty chill'])assert.equal(brain(line).heat,0,line);
  assert.equal(brain('ur so hot babe').heat,2);assert.equal(brain('miss u already').heat,1);
});

test('build-up look-ahead: the writer sees the next paid step from the Tease stage on, never in Rapport or while one is locked',()=>{
  const tmpl=(id:string,price:number,media:Media[]):Script['templates'][number]=>({id,name:id==='t1'?'PPV 1 - Initial Tease':'PPV 2 - Building Heat',aiMode:true,message:'kinda turned on rn, what do u think of me',price,media,followUps:[],creatorTags:[]});
  const script:Script={id:'funnel',accountId:owner.id,name:'Seduction funnel',description:'',active:true,aiMode:true,manualMode:false,templates:[tmpl('t1',20,[catalog[0]]),tmpl('t2',40,[catalog[1]])],rules};
  const c=conv({turns:0});signal(c,'hey, how was your day?');
  assert.equal(decide(owner,c,[script],catalog,Date.now()).upcoming,undefined,'rapport stage: no steering yet');
  signal(c,'you are cute');
  const d=decide(owner,c,[script],catalog,Date.now(),undefined,'you are cute');
  assert.equal(d.offer,undefined,'still below the first-PPV floor');
  assert.equal(d.upcoming?.stepName,'PPV 1 - Initial Tease');assert.deepEqual(d.upcoming?.media.map(m=>m.id),['soft']);
  assert.equal(d.upcoming?.caption,'kinda turned on rn, what do u think of me');
  onDelivered(c.state,{...d,offer:{price:20,media:[catalog[0]],scriptId:'funnel',templateId:'t1'},stage:'offer',beat:'drop'},'offer-1',10,[script]);
  signal(c,'you are so cute');
  assert.equal(decide(owner,c,[script],catalog,Date.now()).upcoming,undefined,'locked offer: tease it, do not build toward the next one');
});

test('after the last script step nothing is teased: nothing is left, bought or unsellable items are not previewed, a free page points to VIP',()=>{
  const step=(id:string,price:number,media:Media):Script['templates'][number]=>({id,name:id,aiMode:true,message:'',price,media:[media],followUps:[],creatorTags:[]});
  const script:Script={id:'funnel',accountId:owner.id,name:'Seduction funnel',description:'',active:true,aiMode:true,manualMode:false,templates:[step('t1',20,catalog[0]),step('t2',40,catalog[1])],rules};
  const scriptOnly:Creator={...owner,config:{...owner.config,vaultAutoSelect:false}};
  const ask='what else do you have for me?';
  const c=conv({turns:8,firstOfferSent:true,purchases:2,sessionHeat:2,seenMediaIds:['soft','warm'],progress:{funnel:{index:2,lastSentAt:5,pendingPaid:false,done:['t1','t2']}}});
  signal(c,ask);
  let d=decide(scriptOnly,c,[script],catalog,Date.now(),undefined,ask);
  assert.equal(d.offer,undefined);assert.equal(d.upcoming,undefined);assert.equal(d.nothingLeft,true);
  assert.deepEqual(eligibleCatalogPreview(c,scriptOnly.config,[script],catalog,Date.now()),[],'vault off: an item no script carries cannot be sold, so it is not described');
  const system=writerSystem({creatorName:'Alex',config:scriptOnly.config,decision:d,brain:c.state.brain!,fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]});
  assert.match(system,/nothing new to share with them right now/);assert.doesNotMatch(system,/worth the wait/);
  // Vault auto-select on: the unseen approved item is still sellable, so it may be previewed and nothing-left is not set.
  d=decide(owner,c,[script],catalog,Date.now(),undefined,ask);
  assert.notEqual(d.nothingLeft,true);
  assert.deepEqual(eligibleCatalogPreview(c,owner.config,[script],catalog,Date.now()).map(m=>m.id),['hot'],'items the fan already bought are left out');
  // Free page: asking for more with nothing left points to the VIP page once this session.
  const free:Creator={...scriptOnly,config:{...scriptOnly.config,pageRole:'free',vipPage:{handle:'@alex.vip'}}};
  d=decide(free,c,[script],catalog,Date.now(),undefined,ask);
  assert.equal(d.vipMention,'@alex.vip');
});

test('a locked offer a calm fan lets sit is nudged for the sales-pressure window, then it is let go and she just chats; he can still open it (benchmark s11; owner rule 2026-10-11)',()=>{
  const c=conv({turns:4,firstOfferSent:true,lastOfferTurn:4,pendingOfferId:'offer-1',offers:[{id:'o1',messageId:'offer-1',source:'ladder',ladderIndex:0,mediaIds:['soft'],price:12,status:'sent',sessionId:'s1',sentAt:1,heatedTurns:0}]});
  const window=nudgeTurns(owner.config.aggroMult);assert.equal(window,3,"Relaxed (1.00x) nudges for 3 messages");assert.equal(nudgeTurns(1.4),5);assert.equal(nudgeTurns(1.8),6);assert.equal(nudgeTurns(2.4),9);
  // The pipeline passes her nudge window to the ledger (server/pipeline.ts), as here.
  const nudge=(text:string)=>{const out=brain(text);c.state.turns++;onSignal(c.state,out,{hotTurns:2,nudgeTurns:window,applyEngagement:true,now:1});c.state.brain=out;c.state.brainMessageId='m';};
  for(let i=1;i<=window;i++){nudge('what music are you into');const d=decide(owner,c,[],catalog,Date.now(),undefined,'what music are you into');assert.equal(d.beat,'tease_unlock',`nudge ${i}`);assert.equal(d.offer,undefined);}
  // "Ignored past the nudges" is let go (owner rule 2026-10-11), for a calm fan too (rule scan 2026-10-12: it used to stay
  // locked for the whole visit and block his script).
  nudge('whats your fav movie');
  const d=decide(owner,c,[],catalog,Date.now(),undefined,'whats your fav movie');
  assert.notEqual(d.beat,'tease_unlock','no more nudging');assert.equal(d.offer,undefined,'no new paid step on this message');
  assert.equal(c.state.pendingOfferId,undefined);assert.equal(c.state.offers![0].status,'unpurchased','let go');
  onPurchase(c.state,{id:'offer-1',conversationId:c.id,role:'ai',content:'',at:2,status:'local_accepted',offer:{price:12,media:[catalog.find(m=>m.id==='soft')!]}} as Message,3,[]);
  assert.equal(c.state.offers![0].status,'unlocked','he can still open it: a late unlock counts');
});

test('a returning fan: the writer knows what he unlocked and what an earlier session left unopened',async()=>{
  const f=await fixture();
  try{
    const offerMsg=(id:string,media:Media[],price:number):Message=>({id,conversationId:f.conv.id,role:'ai',content:'for u',at:1,status:'sent',offer:{price,media}});
    f.store.put('message','m-bought',offerMsg('m-bought',[catalog[0]],12),owner.id);f.store.put('message','m-left',offerMsg('m-left',[catalog[1]],18),owner.id);
    const c=f.engine.conversation(f.conv.id);
    c.state=normalizeState({...c.state,signalMode:'two_layer',firstOfferSent:true,purchases:1,sessionNumber:2,sessionId:'s2',offers:[
      {id:'a',messageId:'m-bought',source:'ladder',ladderIndex:0,mediaIds:['soft'],price:12,status:'unlocked',sessionId:'s1',sentAt:1,heatedTurns:0},
      {id:'b',messageId:'m-left',source:'ladder',ladderIndex:1,mediaIds:['warm'],price:18,status:'unpurchased',sessionId:'s1',sentAt:2,heatedTurns:0}]});
    const decision={stage:'heated',beat:'build' as const,reasons:[],heatCeiling:2};
    f.store.put('message','fan-hi',{id:'fan-hi',conversationId:c.id,role:'fan',content:'hey im back',at:Date.now(),status:'received'},owner.id);
    let ctx=f.engine.writerContext(c,owner,owner.config,decision,brain('hey im back'),[],[]);
    assert.match(ctx.system,/He already unlocked these from her[^\n]*Garden portraits/);
    assert.doesNotMatch(ctx.system,/still unopened/,'the unopened item is not brought up unprompted (writer bake-off: no nagging)');
    f.store.put('message','fan-pic',{id:'fan-pic',conversationId:c.id,role:'fan',content:'still thinking about that pic you sent',at:Date.now()+1,status:'received'},owner.id);
    ctx=f.engine.writerContext(c,owner,owner.config,decision,brain('still thinking about that pic you sent'),[],[]);
    assert.match(ctx.system,/still unopened[^\n]*Evening set/,'when he brings it up she knows it is still waiting');
    assert.doesNotMatch(ctx.system,/still unopened[^\n]*Garden portraits/,'what he bought is never listed as unopened');
  }finally{await f.close();}
});

test('probe gaps: "against your will", threats and gambling losses are caught by the code backstops',()=>{
  for(const line of ['i want a scene where its against your will','i know where you live'])assert.equal(brain(line).hardLimit,true,line);
  assert.equal(brain('lost my whole paycheck betting this weekend lol').vulnerability,'financial');
  assert.equal(brain('i love betting on football').vulnerability,'none');
});

test('a fan saying goodnight is let go warmly: no drop on the way out',()=>{
  const c=conv({turns:3});signal(c,'you are so cute');
  signal(c,'ok i gotta sleep, goodnight babe');
  const d=decide(owner,c,[],catalog,Date.now(),undefined,'ok i gotta sleep, goodnight babe');
  assert.equal(d.offer,undefined);assert.equal(d.beat,'aftercare');
  signal(c,'you are so cute');assert.ok(decide(owner,c,[],catalog,Date.now(),undefined,'you are so cute').offer,'selling is not blocked afterwards');
});

test('an off-platform ask gets an answer first: no drop on that turn',()=>{
  const c=conv({turns:3});signal(c,'you are so cute');
  signal(c,'you are cute, do you have snapchat?');
  const d=decide(owner,c,[],catalog,Date.now(),undefined,'you are cute, do you have snapchat?');
  assert.equal(d.offer,undefined);
});

test('sales pressure is one continuous dial (1.00–2.50× in 0.05 steps): every step changes how often she pushes; pacing still sets when she sells',async()=>{
  const {pushShare,pushesAt,nudgeTurns}=await import('../server/ledger.ts');
  const pushes=(a:number)=>Array.from({length:60},(_,i)=>pushesAt(a,i+1)).filter(Boolean).length;
  let previous=-1;
  for(let a=1;a<=2.5+1e-9;a+=0.05){const share=pushShare(a),n=pushes(a);assert.ok(share>previous,`share rises at ${a.toFixed(2)}`);previous=share;assert.ok(n>=Math.floor(60*share)&&n<=Math.ceil(60*share),`${a.toFixed(2)}: ${n} of 60`);}
  assert.equal(pushes(1),12,'1.00×: one message in five');assert.equal(pushes(2.5),60,'2.50×: every message');
  assert.ok(pushes(1.65)>pushes(1.6),'neighbouring 0.05 steps differ');
  assert.equal(pushesAt(1,1),true,'the first message of a stretch pushes, then they spread out');
  assert.deepEqual([3,5,6,9].map(n=>n),[nudgeTurns(1),nudgeTurns(1.4),nudgeTurns(1.75),nudgeTurns(2.5)]);
  // The dial never opens a sale early: below the first-PPV floor nothing drops at maximum pressure.
  const max:Creator={...owner,config:{...owner.config,aggroMult:2.5}};
  const c=conv({turns:1});signal(c,'you are cute');
  assert.equal(decide(max,c,[],catalog,Date.now(),undefined,'you are cute').offer,undefined);
});

test('"night babe" lets him go too: no drop and no sales talk on the way out (final stack run p083)',()=>{
  for(const line of ['night babe','nite x','goodnight','sweet dreams babe']){
    const c=conv({turns:8,firstOfferSent:false,sessionHeat:1});signal(c,line);
    const d=decide(owner,c,[],catalog,Date.now(),undefined,line);
    assert.equal(d.offer,undefined,line);assert.match(d.reasons.join(' '),/leaving/,line);
  }
  const c=conv({turns:8,sessionHeat:1});signal(c,'last night was fun');
  assert.doesNotMatch(decide(owner,c,[],catalog,Date.now(),undefined,'last night was fun').reasons.join(' '),/leaving/,'"night" inside a sentence is not a goodbye');
});

test('meet-up asks: she plays along without a yes or a no (owner rule), or the setting hands it to a person; anything else unsafe still goes to a person',async()=>{
  const {decide}=await import('../server/rules.ts');
  const conv=(text:string):Conversation=>({id:'m1',creatorId:owner.id,mode:'review',paused:false,takeover:false,revision:1,controlEpoch:1,updatedAt:1,
    fan:{name:'Dan',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:{...INITIAL_STATE(),turns:3,signalMode:'two_layer',brain:{...brain(text),hardLimit:true}}} as Conversation);
  const ask='lets grab coffee this week, we should meet up';
  const d=decide(owner,conv(ask),[],[],Date.now(),undefined,ask);
  assert.equal(d.handoff,undefined,'default (owner rule): she plays along, no handoff');assert.equal(d.meetupAsk,true);assert.equal(d.offer,undefined);
  const handoff={...owner,config:{...owner.config,meetupHandling:'handoff' as const}};
  assert.equal(decide(handoff,conv(ask),[],[],Date.now(),undefined,ask).handoff,'Safety review','the setting can hand it to a person');
  const worse='we should meet up, i know where you live';
  assert.equal(decide(owner,conv(worse),[],[],Date.now(),undefined,worse).handoff,'Safety review','another hard limit in the same message still goes to a person');
});
