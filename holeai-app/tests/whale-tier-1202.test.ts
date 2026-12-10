// G04 (Vincent Nov 7 "Yes, fix all"; R-WHALE: "Whale = a fan who has spent over $200, or is on the Whales list. One number
// everywhere (HoleAI chat code ...)"). A fast spender under $200 is a LIKELY whale, never tier 'whale': he keeps the 'likely' flag
// (a chatter hand-off on "hand off likely whales" still works), but the whale-only selling paths (second price step start, 3 sales
// tries, the cold-whale hand-off, the auto Whales list) need $200+ or the team's Whales list. Prices themselves are unchanged.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {fanTier,handoffDue,readFan,whaleBriefing,AUTO_LIST} from '../server/director.ts';
import {spendAnchor} from '../server/rules.ts';
import {normalizeState} from '../server/ledger.ts';
import {INITIAL_STATE,type Conversation,type Creator,type OfferRecord} from '../shared/types.ts';

const H=3_600_000,M=60_000;
const offer=(extra:Partial<OfferRecord>={}):OfferRecord=>({id:randomUUID(),messageId:randomUUID(),source:'ladder',mediaIds:['m'],price:20,status:'sent',sessionId:'s1',sentAt:0,heatedTurns:0,...extra});
const bought=(sentAt:number,openedAfter:number,extra:Partial<OfferRecord>={})=>offer({status:'unlocked',sentAt,resolvedAt:sentAt+openedAfter,...extra});
const state=(extra:Partial<Conversation['state']>={})=>normalizeState({...INITIAL_STATE(),signalMode:'two_layer',...extra});
const fastState=()=>state({purchases:2,offers:[bought(0,3*M),bought(H,3*M)]});

test('R-WHALE: a fast spender under $200 is a likely whale, tiered by what he bought (never tier whale)',()=>{
  const t=fanTier(fastState(),{});
  assert.equal(t.tier,'regular');assert.equal(t.likely,true);assert.match(t.why,/likely whale/);
  assert.equal(readFan(fastState(),{lists:[]}).tier,'regular');
});
test('R-WHALE: over $200 spent, or the team Whales list, is a whale (unchanged)',()=>{
  assert.equal(fanTier(state(),{spentUsd:250}).tier,'whale');
  assert.equal(fanTier(fastState(),{spentUsd:250}).tier,'whale');
  assert.equal(readFan(state(),{lists:['l1'],listNames:['Whales']}).tier,'whale');
});
test('R-WHALE: a fast spender under $200 is not written to the auto Whales list (his auto tier is regular)',()=>{
  const r=readFan(fastState(),{lists:[]});assert.notEqual(AUTO_LIST[r.tier],'Whales');
});
test('R-WHALE: the cold-whale hand-off needs a real whale; "hand off likely whales" still hands a fast spender to a chatter',()=>{
  const cold={...fastState(),noBuySessions:2};
  assert.equal(handoffDue(cold,{},{whales:{}},0).due,false,'a fast spender under $200 is not a cold whale');
  assert.equal(handoffDue({...state(),noBuySessions:2},{spentUsd:250},{whales:{}},0).due,true,'a $250 fan 2 sessions without buying is');
  assert.equal(handoffDue(fastState(),{},{whales:{handoffFast:true}},0).due,true,'the owner switch for likely whales still works');
});
test('R-WHALE: a fast spender under $200 starts the price ladder where his spend puts him, not at the whale second step',()=>{
  const steps=[{kind:'ppv' as const,priceUsd:10},{kind:'ppv' as const,priceUsd:25},{kind:'ppv' as const,priceUsd:40}];
  const conv=(fan:{spentUsd?:number},s=fastState())=>({id:'c',creatorId:'x',fan:{name:'F',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,...fan},state:s} as unknown as Conversation);
  assert.equal(spendAnchor(conv({}),{} as Creator['config'],steps),0,'fast spender, $40 spent: bottom step');
  assert.equal(spendAnchor(conv({spentUsd:250}),{} as Creator['config'],steps),25,'a $250 whale: second step (prices unchanged)');
});
test('the hand-off briefing says "likely whale" for a fast spender, never plain "Regular (likely)"',()=>{
  const text=whaleBriefing({state:fastState(),fan:{nickname:'M',lists:[]}},{} as Creator['config'],[],'likely whale');
  assert.match(text,/Regular \(likely whale\)/);
});
