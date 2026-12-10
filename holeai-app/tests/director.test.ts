// The Director's read of a fan (server/director.ts): spend tier and chat style from behaviour, team lists first, the flirts
// she waits for before the first PPV, and Selling → Whales: the whale threshold, likely whales who spend fast, and the
// hand-off to a chatter (once, inside chatter hours, with a briefing).
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {chatStyle,emptyProfile,fanTier,fastSpender,flirtsNeeded,handoffDue,listDims,readFan,updateProfile,whaleBriefing,whalesOf} from '../server/director.ts';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type FanProfile,type Message,type OfferRecord} from '../shared/types.ts';

const H=3_600_000,M=60_000;
const offer=(extra:Partial<OfferRecord>={}):OfferRecord=>({id:randomUUID(),messageId:randomUUID(),source:'ladder',mediaIds:['m'],price:20,status:'sent',sessionId:'s1',sentAt:0,heatedTurns:0,...extra});
const bought=(sentAt:number,openedAfter:number,extra:Partial<OfferRecord>={})=>offer({status:'unlocked',sentAt,resolvedAt:sentAt+openedAfter,...extra});
const state=(extra:Partial<Conversation['state']>={})=>normalizeState({...INITIAL_STATE(),signalMode:'two_layer',...extra});
const brain={intent:'casual',heat:0,offerInterest:'none'};
const profile=(texts:string[],heats:number[]=[]):FanProfile=>texts.reduce<FanProfile>((p,t,i)=>updateProfile(p,t,{...brain,heat:heats[i]??0},'s1'),emptyProfile());

test('spend tier: new, time waster after the first PPV and the follow-up try, regular, whale over the threshold',()=>{
  assert.equal(fanTier(state(),{}).tier,'new');
  assert.equal(fanTier(state({offers:[offer({status:'unpurchased'})]}),{}).tier,'new','one let go: the follow-up try still comes');
  assert.equal(fanTier(state({offers:[offer({status:'unpurchased'}),offer({status:'unpurchased',deal:'downsell'})]}),{}).tier,'timewaster');
  // Owner rule 2026-10-11: every fan gets the follow-up try (a cheaper item for a new sub), whatever Negotiation or the dial says.
  assert.equal(fanTier(state({offers:[offer({status:'unpurchased'})]}),{},{negotiation:{enabled:false}}).tier,'new','Negotiation off: the follow-up try still comes');
  assert.equal(fanTier(state({offers:[offer({status:'unpurchased'}),offer({status:'declined'})]}),{},{negotiation:{enabled:false}}).tier,'timewaster','two let go, never bought');
  assert.equal(fanTier(state({offers:[offer({status:'unpurchased'}),offer({status:'unpurchased',replaced:true} as any)]}),{}).tier,'new','a deal that took its place is one no-sale, not two');
  assert.equal(fanTier(state({purchases:1,offers:[bought(0,2*H)]}),{}).tier,'regular');
  assert.equal(fanTier(state(),{spentUsd:250}).tier,'whale');
  assert.equal(fanTier(state(),{spentUsd:250},{whales:{spendUsd:300}}).tier,'regular','the threshold is the owner\'s');
});

test('a likely whale spends fast without thinking twice: 2 full-price PPVs within 24h, each opened within 15 min, never haggled',()=>{
  const w=whalesOf({}),fast=[bought(0,3*M),bought(5*H,8*M)];
  assert.equal(fastSpender(fast,w).fast,true);
  assert.equal(fanTier(state({purchases:2,offers:fast}),{}).tier,'regular','G04 R-WHALE: a likely whale is tiered by what he bought');
  assert.equal(fanTier(state({purchases:2,offers:fast}),{}).likely,true);
  assert.equal(fastSpender([bought(0,3*M),bought(30*H,3*M)],w).fast,false,'not within 24 hours');
  assert.equal(fastSpender([bought(0,3*M),bought(H,40*M)],w).fast,false,'one took him 40 minutes');
  assert.equal(fastSpender([bought(0,3*M),bought(H,3*M,{deal:'negotiation',listPrice:25})],w).fast,false,'a deal is not full price');
  assert.equal(fastSpender(fast,w,1).fast,false,'he haggled once');
  assert.equal(fastSpender(fast,whalesOf({whales:{fast:false}})).fast,false,'switched off');
  assert.equal(fastSpender(fast,whalesOf({whales:{fastBuys:3}})).fast,false,'the owner asks for 3');
  assert.equal(updateProfile(emptyProfile(),'can u do $10?',brain,'s1',{haggle:true}).haggles,1);
});

test('chat style needs 6 messages; GFE talks, asks and flirts a lot; transactional is short and asks for content',()=>{
  const gfe=Array(6).fill('omg how was ur day babe i was thinking about u all morning?');
  assert.equal(chatStyle(profile(gfe.slice(0,5),[1,1,1,1,1])).style,'neutral','5 messages are not enough');
  assert.equal(chatStyle(profile(gfe,[1,1,1,1,1,1])).style,'gfe');
  const p=['send pics','got vids?','show me','more','send it','pics?'].reduce<FanProfile>((acc,t)=>updateProfile(acc,t,{intent:'content_request',heat:0,offerInterest:'curious'},'s1'),emptyProfile());
  assert.equal(chatStyle(p).style,'transactional');
});

test('a list the team put him in wins on its dimension; lists HoleAI added itself do not count as the team\'s',()=>{
  assert.deepEqual(listDims(['l1'],['Whales VIP']),{tier:'whale',style:undefined});
  assert.deepEqual(listDims(['l2'],['GFE lovers']),{tier:undefined,style:'gfe'});
  assert.deepEqual(listDims(['x'],[],{listTypes:{x:'timewaster'}}),{tier:'timewaster',style:undefined});
  const fan={lists:['l1'],listNames:['Whales'],autoLists:{tier:'Whales'}};
  assert.equal(readFan(state(),fan).tier,'new','his only Whales list is the one HoleAI added');
  assert.equal(readFan(state(),{...fan,autoLists:{}}).tier,'whale');
  assert.equal(readFan(state(),{...fan,autoLists:{}}).tierFrom,'list');
});

test('the first PPV waits for his flirts: by Aggressiveness, one more for GFE, none for transactional',()=>{
  assert.deepEqual(['relaxed','balanced','assertive','max'].map(l=>flirtsNeeded(l as 'relaxed','neutral')),[3,2,1,1]);
  assert.equal(flirtsNeeded('balanced','gfe'),3);assert.equal(flirtsNeeded('relaxed','transactional'),0);
});

test('hand-off: off by default, due at the threshold, once only, and waiting outside chatter hours',()=>{
  const s=state({purchases:3,offers:[bought(0,2*H,{price:20}),bought(3*H,2*H,{price:20}),bought(6*H,2*H,{price:20})]});
  assert.equal(handoffDue(s,{},{},0).due,false,'no threshold set: never');
  assert.equal(handoffDue(s,{},{whales:{handoffUsd:100}},0).due,false,'$60 spent');
  const due=handoffDue(s,{},{whales:{handoffUsd:50}},0);
  assert.equal(due.due,true);assert.ok(due.due&&due.open&&/spent \$60/.test(due.why));
  assert.equal(handoffDue(s,{},{whales:{handoffUsd:50},humanChatters:false},0).due,false,'no chatters: the AI keeps him');
  assert.equal(handoffDue({...s,handedOffAt:5},{},{whales:{handoffUsd:50}},0).due,false,'a chatter handed him back');
  // Chatter hours 9am–5pm UTC: at 3am the hand-off waits; at 10am it happens.
  const hours={whales:{handoffUsd:50,chatterHours:{start:9,end:17,tzOffset:0}}};
  const night=handoffDue(s,{},hours,3*H),day=handoffDue(s,{},hours,10*H);
  assert.ok(night.due&&!night.open);assert.ok(day.due&&day.open);
  const fast=state({purchases:2,offers:[bought(0,3*M),bought(H,3*M)]});
  assert.equal(handoffDue(fast,{},{whales:{handoffUsd:500}},0).due,false);
  assert.equal(handoffDue(fast,{},{whales:{handoffUsd:500,handoffFast:true}},0).due,true,'hand off likely whales too');
});

test('the briefing tells the chatter who he is and what he bought, from his facts, never her voice lines',()=>{
  const conv={state:state({purchases:2,stage:'heated',offers:[bought(0,3*M,{price:15}),bought(H,3*M,{price:25})]}),fan:{nickname:'Matt',lists:[]}};
  const text=whaleBriefing(conv,{voiceExamples:['MY SECRET VOICE LINE']} as Creator['config'],[{key:'job',value:'mechanic'}],'spent $40 (hand-off at $40)');
  assert.match(text,/Hand-off: spent \$40/);assert.match(text,/2 PPVs bought here, \$40 spent, last \$25/);assert.match(text,/job: mechanic/);
  assert.doesNotMatch(text,/SECRET VOICE LINE/);
});

const owner:Creator={id:'whale-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:true,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:2,coldThreshold:5},whales:{handoffUsd:50}}};
const whaleConv=(extra:Partial<Conversation>={}):Conversation=>({id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,spentUsd:80},
  state:state({turns:8,purchases:3,firstOfferSent:true}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1,...extra});
const msg=(content:string):Message=>({id:'m1',conversationId:'c',role:'fan',content,at:1,status:'received'});

test('policy: past the hand-off threshold the decision is a whale hand-off; outside chatter hours the AI keeps him and says why',()=>{
  const c=whaleConv();c.state.brain=replayBrain([msg('hey babe')]);c.state.brainMessageId='m1';
  const d=decide(owner,c,[],[],10*H,undefined,'hey babe');
  assert.equal(d.handoff,'Whale handoff');assert.match(d.reasons.at(-1)!,/Whale hand-off: spent \$80/);
  const night={...owner,config:{...owner.config,whales:{handoffUsd:50,chatterHours:{start:9,end:17,tzOffset:0}}}};
  const kept=decide(night,c,[],[],3*H,undefined,'hey babe');
  assert.equal(kept.handoff,undefined);assert.match(kept.whaleWaiting??'',/waits for chatter hours \(9am–5pm\)/);
});

test('engine: the hand-off takes the chat over with a whale briefing for the team; while waiting, the team is told once',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const c=whaleConv();c.state.brain=replayBrain([msg('hey babe')]);c.state.brainMessageId='m1';store.put('conversation',c.id,c,owner.id);
    store.put('message','m1',{...msg('hey babe'),conversationId:c.id},owner.id);
    assert.throws(()=>engine.queue(c.id,'replay'),/Whale handoff/);
    const after=engine.conversation(c.id);assert.equal(after.takeover,true);assert.ok(after.state.handedOffAt);
    const notes=store.all<{type:string;reason:string}>('notification').filter(n=>n.type==='whale');
    assert.equal(notes.length,1);assert.match(notes[0].reason,/Hand-off: spent \$80/);
    // Outside chatter hours: no take-over, one notice however many replies go out.
    // Chatter hours that start two hours from now (UTC): it is outside them whatever the clock says.
    const hour=new Date(engine.now()).getUTCHours();
    const night={...owner,config:{...owner.config,whales:{handoffUsd:50,chatterHours:{start:(hour+2)%24,end:(hour+4)%24,tzOffset:0}}}};store.put('creator',owner.id,night,owner.id);
    const d=whaleConv();d.state.brain=replayBrain([msg('hey babe')]);d.state.brainMessageId='m1';store.put('conversation',d.id,d,owner.id);
    store.put('message','m2',{...msg('hey babe'),id:'m2',conversationId:d.id},owner.id);
    engine.queue(d.id,'replay');engine.queue(d.id,'replay');
    assert.equal(engine.conversation(d.id).takeover,false);
    assert.equal(store.all<{type:string;conversationId:string}>('notification').filter(n=>n.type==='whale'&&n.conversationId===d.id).length,1);
  }finally{await app.close();store.close();}
});
