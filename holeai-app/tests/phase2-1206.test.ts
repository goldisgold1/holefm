import test from 'node:test';
import assert from 'node:assert/strict';
import {TOPICS} from '../server/topics.ts';
import {questionTopics} from '../server/writer.ts';
import {chatStyle,emptyProfile,openerPlan} from '../server/director.ts';
import {planTalk,knownTopics} from '../server/talk.ts';
import {spendAnchor} from '../server/rules.ts';
import {INITIAL_STATE,type Conversation,type Creator} from '../shared/types.ts';

test('Part 1: age & vibe topics present, Bumble trivia removed, born-year regex matches his age',()=>{
  const ids=TOPICS.map(t=>t.id);
  assert.equal(ids[0],'name');
  assert.equal(ids[1],'age');
  assert.ok(ids.includes('vibe'));
  for(const dead of ['wyr','teleport','kid','talent'])assert.ok(!ids.includes(dead),`removed ${dead}`);
  assert.deepEqual(questionTopics('what year were u born?'),['his age']);
  assert.deepEqual(questionTopics('how old are you'),['his age']);
  assert.ok(knownTopics([{key:'age'}]).includes('his age'));
});

test('Part 2: transactional fast-path before 6 msgs, openerPlan pulls freebieAt to <=3, kink question when no requested terms',()=>{
  const p={...emptyProfile(),msgs:2,words:8,contentAsks:2,asksHer:0,romantic:0};
  assert.equal(chatStyle(p).style,'transactional');
  const plan=openerPlan({sessionHeat:1,heatedSinceResolve:0,sessionNumber:1,interestTurns:2},{offerInterest:'ready',intent:'content_request',certainty:'clear',heat:2},{style:'transactional'},{rapportTurns:6,firstPpvFloor:10,cap:20,aggro:1},'seed1');
  assert.ok(plan.freebieAt<=3,`expected freebieAt <= 3, got ${plan.freebieAt}`);
  const t=planTalk({beat:'build',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:3,fanText:'show me pics',brain:{heat:2,intent:'content_request',requestedContent:{terms:[],mediaType:'photo'}},director:{tier:'new',style:'transactional',sessionFlirts:1,probes:0,turnsSinceProbe:99,rapportDone:true,turns:3,seed:'t1'}}) ;
  assert.ok(t&&/spicy stuff|kink\/preference/i.test(t.line));
  assert.equal(t?.ask,true);
});

test('Part 3: spendAnchor starts high statedIncomeTier at prices[1] while keeping default at 0',()=>{
  const steps=[{kind:'ppv' as const,priceUsd:15},{kind:'ppv' as const,priceUsd:35},{kind:'ppv' as const,priceUsd:60}];
  const makeConv=(tier?:string)=>({id:'c1',creatorId:'cr1',fan:{name:'Bob',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,...(tier?{statedIncomeTier:tier}:{})},state:INITIAL_STATE()} as unknown as Conversation);
  assert.equal(spendAnchor(makeConv(),{} as Creator['config'],steps),0);
  assert.equal(spendAnchor(makeConv('budget'),{} as Creator['config'],steps),0);
  assert.equal(spendAnchor(makeConv('high'),{} as Creator['config'],steps),35);
});

test('Part 4: payoff slips in missing name/age softly and next build turn favors warm 2-turn aftercare',()=>{
  const pay=planTalk({beat:'payoff',busy:true,sell:'payoff',fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:4,fanText:'damn that was hot',brain:{heat:2,intent:'flirt'},director:{tier:'regular',style:'neutral',sessionFlirts:2,probes:0,turnsSinceProbe:99,rapportDone:true,turns:8,seed:'p1'}});
  assert.ok(pay&&/his name|ur name/i.test(pay.line));
  const after=planTalk({beat:'build',busy:false,afterPayoff:true,fanAsked:false,lastAsked:false,asked:[],known:['his name','his age'],fanWords:5,fanText:'loved watching u babe',brain:{heat:2,intent:'flirt'},director:{tier:'regular',style:'neutral',sessionFlirts:2,probes:0,turnsSinceProbe:99,rapportDone:true,turns:9,seed:'p2',moves:['react']}});
  assert.equal(after?.move,'affection');
  assert.ok(after&&/post-unlock aftercare/i.test(after.line));
});
